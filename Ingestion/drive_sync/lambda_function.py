"""
drive_sync planner -- decide which CMS Nursing Home CSVs in a Google Drive folder need copying to S3.

Runs daily (EventBridge Scheduler). For every CSV in the Drive folder:
  1. map the file name to a dataset + snapshot  -> versioned key
        raw/source=cms_nh/dataset=<d>/snapshot=<s>/<stem>__<md5[:8]>.csv
  2. skip it if that exact version is already in S3 (or under the older un-suffixed key)
  3. read only the first 64 KB (HTTP Range) and check the header against contracts.json;
     a failing file goes to quarantine/<date>/ with a .reason.txt
  4. create one job row in DynamoDB (conditional put: once per file version) and send one
     SQS message. copier.py then copies the file in parts, resuming across invocations,
     so no file is limited by Lambda's 15-minute timeout.
  5. one manifest per run is written to manifests/run=<timestamp>.jsonl

Environment variables
  BUCKET            S3 bucket name, e.g. hc-metrics-lake
  DRIVE_FOLDER_ID   the id at the end of the Drive folder URL
  JOBS_TABLE        DynamoDB table, e.g. drive_sync_jobs
  COPY_QUEUE_URL    SQS queue the copier reads, e.g. .../drive-sync-copy
  RAW_PREFIX        optional, default raw/source=cms_nh
"""
from __future__ import annotations

import csv
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import boto3

log = logging.getLogger()
log.setLevel(logging.INFO)

DRIVE_SCOPE = ["https://www.googleapis.com/auth/drive.readonly"]
DRIVE_API = "https://www.googleapis.com/drive/v3/files"
RAW_PREFIX = os.environ.get("RAW_PREFIX", "raw/source=cms_nh")
PEEK_BYTES = 64 * 1024        # enough to read the header row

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


FISCAL_YEAR = re.compile(r"\bfy ?\d{4}\b")


def normalise(cols: list[str]) -> list[str]:
    """Lower-case, collapse spaces, drop a BOM, and mask fiscal years ('FY 2023' -> 'fy ####').
    CMS VBP headers name the program year, so they change every year without the columns
    changing; masking lets a new year pass while a real rename or reorder still fails."""
    out = []
    for c in cols:
        c = re.sub(r"\s+", " ", c.replace("﻿", "")).strip().lower()
        out.append(FISCAL_YEAR.sub("fy ####", c))
    return out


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
    if not missing and not extra:
        first = next(i for i, (g, w) in enumerate(zip(got, want)) if g != w)
        return f"columns reordered: position {first + 1} is '{got[first]}', expected '{want[first]}'"
    return f"header mismatch: missing={missing[:5]} extra={extra[:5]} (got {len(got)} cols, want {len(want)})"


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
# Planner handler
# --------------------------------------------------------------------------- #
STALE_SECONDS = 30 * 60       # a job not updated for 30 min with no copier on it gets re-sent


def read_range(session, file_id: str, start: int, end: int) -> bytes:
    """Bytes start..end (inclusive) of a Drive file, via an HTTP Range request."""
    r = session.get(f"{DRIVE_API}/{file_id}", params={"alt": "media", "supportsAllDrives": "true"},
                    headers={"Range": f"bytes={start}-{end}"}, timeout=300)
    r.raise_for_status()
    return r.content


def jobs_table():
    return boto3.resource("dynamodb").Table(os.environ["JOBS_TABLE"])


def handler(event, context, session=None, s3=None, table=None, sqs=None):
    """Plan the copies: one DynamoDB job + one SQS message per new file. The copier does the bytes."""
    bucket, folder = os.environ["BUCKET"], os.environ["DRIVE_FOLDER_ID"]
    queue_url = os.environ["COPY_QUEUE_URL"]
    s3 = s3 or boto3.client("s3")
    table = table or jobs_table()
    sqs = sqs or boto3.client("sqs")
    session = session or drive_session()
    conditional_failed = table.meta.client.exceptions.ConditionalCheckFailedException
    contracts = load_contracts()
    now = datetime.now(timezone.utc)
    today, now_iso = now.strftime("%Y-%m-%d"), now.isoformat()

    results, errors, contract_failures = [], 0, 0
    for f in sorted(list_folder(session, folder), key=lambda x: x["name"]):
        rec = {"file": f["name"], "drive_id": f["id"], "md5": f.get("md5Checksum"),
               "modified": f.get("modifiedTime")}
        try:
            cls = classify(f["name"])
            if cls is None:
                quarantine(s3, bucket, today, f, "unknown file name: no dataset pattern matches")
                results.append({**rec, "status": "QUARANTINED", "reason": "unknown name"})
                continue
            dataset, snapshot = cls
            md5, size = f.get("md5Checksum"), int(f.get("size") or 0)
            if not md5:
                raise ValueError("Drive returned no md5Checksum; cannot version or verify this file")
            key = raw_key(dataset, snapshot, f["name"], md5)
            rec.update(dataset=dataset, snapshot=snapshot, key=key, bytes=size)

            # 1. Already landed? This exact version, or the same content under the pre-versioning name.
            if existing_md5(s3, bucket, key) == md5 or existing_md5(s3, bucket, raw_key(dataset, snapshot, f["name"])) == md5:
                results.append({**rec, "status": "SKIPPED"})
                continue

            # 2. Header contract, from the first 64 KB only (an HTTP Range request).
            head = read_range(session, f["id"], 0, min(PEEK_BYTES, max(size, 1)) - 1)
            problem = header_problem(head, contracts.get(dataset))
            if problem:
                quarantine(s3, bucket, today, f, problem, body=head)   # keeps the header sample
                contract_failures += 1
                results.append({**rec, "status": "QUARANTINED", "reason": problem})
                continue

            # 3. Create the job, exactly once. The job id is the idempotency key:
            #    the same file version always maps to the same row.
            job_id = f"{f['id']}#{md5}"
            job = {"job_id": job_id, "status": "QUEUED", "drive_id": f["id"], "file_name": f["name"],
                   "md5": md5, "size": size, "dataset": dataset, "snapshot": snapshot,
                   "s3_key": key, "drive_modified": f.get("modifiedTime") or "",
                   "next_part": 1, "next_byte": 0, "lines": 0,
                   "created_at": now_iso, "updated_at": now_iso}
            try:
                table.put_item(Item=job, ConditionExpression="attribute_not_exists(job_id)")
                status = "QUEUED"
            except conditional_failed:
                # Seen before. Re-send only if it looks abandoned (e.g. a crash between put and send);
                # the copier is idempotent, so a duplicate message is harmless.
                old = table.get_item(Key={"job_id": job_id}, ConsistentRead=True)["Item"]
                age = (now - datetime.fromisoformat(old["updated_at"])).total_seconds()
                if old["status"] == "COMPLETE" or age < STALE_SECONDS:
                    results.append({**rec, "status": f"JOB_{old['status']}"})
                    continue
                status = "REQUEUED"
            sqs.send_message(QueueUrl=queue_url, MessageBody=json.dumps({"job_id": job_id}))
            results.append({**rec, "status": status, "job_id": job_id})
            log.info("%s %s -> %s", status, f["name"], key)
        except Exception as e:  # keep going with the other files, fail the run at the end
            errors += 1
            log.exception("Failed on %s", f["name"])
            results.append({**rec, "status": "ERROR", "reason": str(e)[:500]})

    manifest = "\n".join(json.dumps(r, default=str) for r in results) + "\n"
    s3.put_object(Bucket=bucket, Key=f"manifests/run={now.strftime('%Y%m%dT%H%M%SZ')}.jsonl",
                  Body=manifest.encode())

    summary = {}
    for r in results:
        summary[r["status"]] = summary.get(r["status"], 0) + 1
    log.info("Summary: %s", summary)
    if errors or contract_failures:
        # Raising makes the invocation count as an error, which triggers the CloudWatch alarm.
        raise RuntimeError(f"{errors} error(s), {contract_failures} header-contract failure(s); "
                           f"see manifest and logs. Summary: {summary}")
    return summary