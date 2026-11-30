"""
drive_sync -- copy new or changed CMS Nursing Home CSVs from a Google Drive folder to S3.

Runs daily (EventBridge Scheduler). For every CSV in the Drive folder:
  1. map the file name to a dataset + snapshot  -> versioned key
        raw/source=cms_nh/dataset=<d>/snapshot=<s>/<stem>__<md5[:8]>.csv
     The md5 suffix makes every file version its own S3 object: raw/ is never overwritten.
     A re-issued file with the same name but new contents lands beside the original.
  2. skip it if that exact version is already in S3 (or, for files landed before versioned
     names were introduced, if the old un-suffixed key holds the same Drive md5)
  3. otherwise stream it Drive -> S3 (multipart, never held in memory), checking on the way:
       - the header row matches the dataset's contract (contracts.json)
       - the bytes' md5 matches Drive's md5Checksum
  4. files that fail a check go to quarantine/<date>/ with a .reason.txt beside them
  5. one manifest per run is written to manifests/run=<timestamp>.jsonl

Environment variables
  BUCKET            S3 bucket name, e.g. hc-metrics-lake
  DRIVE_FOLDER_ID   the id at the end of the Drive folder URL
  SECRET_ID         Secrets Manager secret holding the service-account JSON key
  GOOGLE_KEY_FILE   (local testing only) path to the key JSON instead of SECRET_ID
  RAW_PREFIX        optional, default raw/source=cms_nh
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import boto3
from boto3.s3.transfer import TransferConfig

log = logging.getLogger()
log.setLevel(logging.INFO)

DRIVE_SCOPE = ["https://www.googleapis.com/auth/drive.readonly"]
DRIVE_API = "https://www.googleapis.com/drive/v3/files"
RAW_PREFIX = os.environ.get("RAW_PREFIX", "raw/source=cms_nh")
SAFETY_MS = 90_000            # stop starting new files when < 90 s of Lambda time remains
PEEK_BYTES = 64 * 1024        # enough to read the header row
CHUNK = 8 * 1024 * 1024

MONTHS = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}

# dataset slug -> file-name regex. Group 'mon'+'yr' = MonYYYY, group 'ymd' = YYYYMMDD, 'fy' = fiscal year.
DATASETS = {
    "provider_info":            r"^NH_ProviderInfo_(?P<mon>[A-Z][a-z]{2})(?P<yr>\d{4})\.csv$",
    "state_us_averages":        r"^NH_StateUSAverages_(?P<mon>[A-Z][a-z]{2})(?P<yr>\d{4})\.csv$",
    "data_collection_intervals":r"^NH_DataCollectionIntervals_(?P<mon>[A-Z][a-z]{2})(?P<yr>\d{4})\.csv$",
    "survey_dates":             r"^NH_SurveyDates_(?P<mon>[A-Z][a-z]{2})(?P<yr>\d{4})\.csv$",
    "fire_safety_citations":    r"^NH_FireSafetyCitations_(?P<mon>[A-Z][a-z]{2})(?P<yr>\d{4})\.csv$",
    "health_citations":         r"^NH_HealthCitations_(?P<mon>[A-Z][a-z]{2})(?P<yr>\d{4})\.csv$",
    "citation_descriptions":    r"^NH_CitationDescriptions_(?P<mon>[A-Z][a-z]{2})(?P<yr>\d{4})\.csv$",
    "state_cut_points":         r"^NH_HlthInspecCutpointsState_(?P<mon>[A-Z][a-z]{2})(?P<yr>\d{4})\.csv$",
    "survey_summary":           r"^NH_SurveySummary_(?P<mon>[A-Z][a-z]{2})(?P<yr>\d{4})\.csv$",
    "quality_msr_mds":          r"^NH_QualityMsr_MDS_(?P<mon>[A-Z][a-z]{2})(?P<yr>\d{4})\.csv$",
    "quality_msr_claims":       r"^NH_QualityMsr_Claims_(?P<mon>[A-Z][a-z]{2})(?P<yr>\d{4})\.csv$",
    "ownership":                r"^NH_Ownership_(?P<mon>[A-Z][a-z]{2})(?P<yr>\d{4})\.csv$",
    "penalties":                r"^NH_Penalties_(?P<mon>[A-Z][a-z]{2})(?P<yr>\d{4})\.csv$",
    "covid_vax_provider":       r"^NH_CovidVaxProvider_(?P<ymd>\d{8})\.csv$",
    "covid_vax_averages":       r"^NH_CovidVaxAverages_(?P<ymd>\d{8})\.csv$",
    "snf_qrp_national":         r"^Skilled_Nursing_Facility_Quality_Reporting_Program_National_Data_(?P<mon>[A-Z][a-z]{2})(?P<yr>\d{4})\.csv$",
    "snf_qrp_provider":         r"^Skilled_Nursing_Facility_Quality_Reporting_Program_Provider_Data_(?P<mon>[A-Z][a-z]{2})(?P<yr>\d{4})\.csv$",
    "snf_qrp_swing_beds":       r"^Swing_Bed_SNF_data_(?P<mon>[A-Z][a-z]{2})(?P<yr>\d{4})\.csv$",
    "snf_vbp_facility":         r"^FY_(?P<fy>\d{4})_SNF_VBP_Facility_Performance\.csv$",
    "snf_vbp_aggregate":        r"^FY_(?P<fy>\d{4})_SNF_VBP_Aggregate_Performance\.csv$",
}
_COMPILED = {k: re.compile(v) for k, v in DATASETS.items()}


# --------------------------------------------------------------------------- #
# Pure helpers (unit-tested)
# --------------------------------------------------------------------------- #
def classify(file_name: str) -> tuple[str, str] | None:
    """File name -> (dataset, snapshot) or None if it is not a known CMS file."""
    for dataset, rx in _COMPILED.items():
        m = rx.match(file_name)
        if not m:
            continue
        g = m.groupdict()
        if g.get("mon"):
            if g["mon"] not in MONTHS:
                return None
            return dataset, f"{g['yr']}-{MONTHS[g['mon']]:02d}"
        if g.get("ymd"):
            return dataset, f"{g['ymd'][:4]}-{g['ymd'][4:6]}-{g['ymd'][6:]}"
        return dataset, f"FY{g['fy']}"
    return None


def raw_key(dataset: str, snapshot: str, file_name: str, md5: str | None = None) -> str:
    """Versioned key: <stem>__<first 8 of md5><ext>. Without md5, the legacy un-suffixed key."""
    folder = f"{RAW_PREFIX}/dataset={dataset}/snapshot={snapshot}"
    if not md5:
        return f"{folder}/{file_name}"
    stem, dot, ext = file_name.rpartition(".")
    return f"{folder}/{stem}__{md5[:8]}{dot}{ext}" if dot else f"{folder}/{file_name}__{md5[:8]}"


def normalise(cols: list[str]) -> list[str]:
    return [re.sub(r"\s+", " ", c.replace("﻿", "")).strip().lower() for c in cols]


def header_problem(peek: bytes, expected: list[str] | None) -> str | None:
    """Return a reason string if the header is unacceptable, else None."""
    try:
        text = peek.decode("utf-8")
    except UnicodeDecodeError as e:
        # the peek may cut a multi-byte character at its end; retry without the last 3 bytes
        try:
            text = peek[:-3].decode("utf-8")
        except UnicodeDecodeError:
            return f"not UTF-8: {e}"
    lines = text.splitlines()
    if len(lines) < 2:
        return "no data rows after the header"
    header = next(csv.reader([lines[0]]))
    if expected is None:
        return None                         # no contract yet for this dataset -> accept
    got, want = normalise(header), normalise(expected)
    if got == want:
        return None
    missing = [c for c in want if c not in got]
    extra = [c for c in got if c not in want]
    return f"header mismatch: missing={missing[:5]} extra={extra[:5]} (got {len(got)} cols, want {len(want)})"


class HashingReader(io.RawIOBase):
    """File-like wrapper: replays `head`, then reads from `stream`, hashing and counting lines."""

    def __init__(self, head: bytes, stream):
        self._head, self._stream = head, stream
        self.md5, self.bytes, self.lines = hashlib.md5(), 0, 0

    def readable(self):
        return True

    def read(self, n: int = -1) -> bytes:
        if self._head:
            out = self._head if n < 0 else self._head[:n]
            self._head = self._head[len(out):]
        else:
            out = self._stream.read() if n < 0 else self._stream.read(n)
        if out:
            self.md5.update(out)
            self.bytes += len(out)
            self.lines += out.count(b"\n")
        return out

    def readinto(self, b):
        data = self.read(len(b))
        b[:len(data)] = data
        return len(data)


# --------------------------------------------------------------------------- #
# Google Drive
# --------------------------------------------------------------------------- #
def drive_session():
    """Three ways to authenticate, first match wins:
    1. Workload Identity Federation (keyless): wif-config.json packaged next to this file,
       or a path in GOOGLE_CRED_CONFIG. The Lambda's own AWS role is exchanged for a
       short-lived Google token; no key or secret is stored anywhere.
    2. GOOGLE_KEY_FILE: path to a service-account JSON key (local testing).
    3. SECRET_ID: service-account JSON key stored in AWS Secrets Manager.
    """
    from google.auth import aws
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account

    cfg = os.environ.get("GOOGLE_CRED_CONFIG") or str(Path(__file__).with_name("wif-config.json"))
    if Path(cfg).exists():
        # On Lambda, google-auth reads the role's temporary keys and region from the
        # AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_SESSION_TOKEN / AWS_REGION env vars.
        creds = aws.Credentials.from_info(json.loads(Path(cfg).read_text()), scopes=DRIVE_SCOPE)
        return AuthorizedSession(creds)

    if os.environ.get("GOOGLE_KEY_FILE"):
        info = json.loads(Path(os.environ["GOOGLE_KEY_FILE"]).read_text())
    else:
        sm = boto3.client("secretsmanager")
        info = json.loads(sm.get_secret_value(SecretId=os.environ["SECRET_ID"])["SecretString"])
    creds = service_account.Credentials.from_service_account_info(info, scopes=DRIVE_SCOPE)
    return AuthorizedSession(creds)


def list_folder(session, folder_id: str) -> list[dict]:
    files, token = [], None
    q = f"'{folder_id}' in parents and trashed = false"
    while True:
        params = {"q": q, "pageSize": 1000,
                  "fields": "nextPageToken, files(id, name, md5Checksum, modifiedTime, size, mimeType)",
                  "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}
        if token:
            params["pageToken"] = token
        r = session.get(DRIVE_API, params=params, timeout=60)
        r.raise_for_status()
        body = r.json()
        files += body.get("files", [])
        token = body.get("nextPageToken")
        if not token:
            return [f for f in files if f["name"].lower().endswith(".csv")]


def open_download(session, file_id: str):
    r = session.get(f"{DRIVE_API}/{file_id}", params={"alt": "media", "supportsAllDrives": "true"},
                    stream=True, timeout=300)
    r.raise_for_status()
    r.raw.decode_content = True
    return r


# --------------------------------------------------------------------------- #
# S3 helpers
# --------------------------------------------------------------------------- #
def existing_md5(s3, bucket: str, key: str) -> str | None:
    try:
        return s3.head_object(Bucket=bucket, Key=key)["Metadata"].get("drive-md5")
    except s3.exceptions.ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
            return None
        raise


def quarantine(s3, bucket: str, today: str, f: dict, reason: str, body: bytes | None = None):
    base = f"quarantine/{today}/{f['name']}"
    if body is not None:
        s3.put_object(Bucket=bucket, Key=base, Body=body)
    s3.put_object(Bucket=bucket, Key=base + ".reason.txt",
                  Body=f"{reason}\ndrive_id={f['id']} md5={f.get('md5Checksum')}\n".encode())


def load_contracts() -> dict[str, list[str]]:
    p = Path(__file__).with_name("contracts.json")
    return json.loads(p.read_text()) if p.exists() else {}


# --------------------------------------------------------------------------- #
# Handler
# --------------------------------------------------------------------------- #
def handler(event, context, session=None, s3=None):
    bucket, folder = os.environ["BUCKET"], os.environ["DRIVE_FOLDER_ID"]
    s3 = s3 or boto3.client("s3")
    session = session or drive_session()
    contracts = load_contracts()
    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    cfg = TransferConfig(multipart_chunksize=CHUNK, multipart_threshold=CHUNK, max_concurrency=4)

    results, errors, contract_failures = [], 0, 0
    for f in sorted(list_folder(session, folder), key=lambda x: x["name"]):
        if context and context.get_remaining_time_in_millis() < SAFETY_MS:
            log.warning("Stopping early to stay inside the Lambda timeout; next run continues.")
            break
        rec = {"file": f["name"], "drive_id": f["id"], "md5": f.get("md5Checksum"),
               "modified": f.get("modifiedTime")}
        try:
            cls = classify(f["name"])
            if cls is None:
                quarantine(s3, bucket, today, f, "unknown file name: no dataset pattern matches")
                results.append({**rec, "status": "QUARANTINED", "reason": "unknown name"})
                continue
            dataset, snapshot = cls
            md5 = f.get("md5Checksum")
            key = raw_key(dataset, snapshot, f["name"], md5)
            legacy_key = raw_key(dataset, snapshot, f["name"])
            rec.update(dataset=dataset, snapshot=snapshot, key=key)

            # Already landed? This exact version, or the same content under the pre-versioning name.
            if md5 and (existing_md5(s3, bucket, key) == md5 or existing_md5(s3, bucket, legacy_key) == md5):
                results.append({**rec, "status": "SKIPPED"})
                continue

            resp = open_download(session, f["id"])
            head = resp.raw.read(PEEK_BYTES)
            problem = header_problem(head, contracts.get(dataset))
            reader = HashingReader(head, resp.raw)
            if problem:
                # keep the rejected file itself for inspection, next to its reason
                s3.upload_fileobj(reader, bucket, f"quarantine/{today}/{f['name']}", Config=cfg)
                resp.close()
                quarantine(s3, bucket, today, f, problem)
                contract_failures += 1
                results.append({**rec, "status": "QUARANTINED", "reason": problem})
                continue

            meta = {"drive-id": f["id"], "drive-md5": f.get("md5Checksum") or "",
                    "drive-modified": f.get("modifiedTime") or "", "dataset": dataset, "snapshot": snapshot}
            s3.upload_fileobj(reader, bucket, key, ExtraArgs={"Metadata": meta}, Config=cfg)
            resp.close()

            got_md5 = reader.md5.hexdigest()
            if f.get("md5Checksum") and got_md5 != f["md5Checksum"]:
                s3.delete_object(Bucket=bucket, Key=key)     # versioning keeps a delete marker
                raise IOError(f"md5 mismatch after copy: drive={f['md5Checksum']} s3={got_md5}")

            results.append({**rec, "status": "LANDED", "bytes": reader.bytes,
                            "rows": max(reader.lines - 1, 0)})
            log.info("Landed %s (%s bytes)", key, reader.bytes)
        except Exception as e:  # keep going with the other files, fail the run at the end
            errors += 1
            log.exception("Failed on %s", f["name"])
            results.append({**rec, "status": "ERROR", "reason": str(e)[:500]})

    manifest = "\n".join(json.dumps(r, default=str) for r in results) + "\n"
    s3.put_object(Bucket=bucket, Key=f"manifests/run={now.strftime('%Y%m%dT%H%M%SZ')}.jsonl",
                  Body=manifest.encode())

    summary = {s: sum(1 for r in results if r["status"] == s)
               for s in ("LANDED", "SKIPPED", "QUARANTINED", "ERROR")}
    log.info("Summary: %s", summary)
    if errors or contract_failures:
        # Raising makes the invocation count as an error, which triggers the CloudWatch alarm.
        # (Files with unknown names are quarantined but do not fail the run.)
        raise RuntimeError(f"{errors} error(s), {contract_failures} header-contract failure(s); "
                           f"see manifest and logs. Summary: {summary}")
    return summary