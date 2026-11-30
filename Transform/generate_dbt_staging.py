"""
Generate dbt sources + staging models for the 20 CMS RAW tables.

    python generate_dbt_staging.py            (uses the default project paths below)

Reads
  Ingestion\\drive_sync\\contracts.json      exact header of every dataset
  Data\\Nursing_Home_Raw_CSV\\*.csv           a sample of rows, to infer each column's type
Writes  Transform\\dbt_generated\\models\\staging\\
  _sources.yml                               the RAW tables, with freshness checks
Needs macros/cms_cleaning.sql in the dbt project (clean_text / clean_number / clean_date).
  stg_<dataset>.sql                          one view per RAW table

Each staging model:
  - renames every column to snake_case (CMS Certification Number (CCN) -> ccn)
  - cleans every column with a macro: clean_text (blanks/'Not Available' -> NULL),
    clean_number or clean_date (TRY_ casts: a bad value becomes NULL instead of failing)
  - keeps identifiers as text: CCN, ZIP, phone, county/FIPS codes, tag numbers
  - keeps only the newest-loaded file per snapshot (a re-issued file supersedes the original)
  - adds snapshot (from the S3 path), _source_file, _row_number, _loaded_at
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent          # this script lives in <project>\Transform
CONTRACTS = PROJECT / "Ingestion" / "drive_sync" / "contracts.json"
DATA = PROJECT / "Data" / "Nursing_Home_Raw_CSV"
OUT = PROJECT / "Transform" / "dbt_generated" / "models" / "staging"
SAMPLE_ROWS = 20000

sys.path.insert(0, str(PROJECT / "Ingestion" / "drive_sync"))
from lambda_function import classify  # noqa: E402  (same file-name rules as the Lambda)

PLACEHOLDERS = ["", "Not Available", "Not Applicable", "N/A", "NA", "--", "."]
# Identifiers that must stay text even when every value is digits (leading zeros, not quantities)
ID_LIKE = re.compile(r"(ccn|certification number|zip|telephone|phone|county|fips|tag number|"
                     r"measure code|footnote)", re.I)
LEADING_ZERO = re.compile(r"^0\d")
DATE_RX = re.compile(r"^\d{4}-\d{2}-\d{2}$|^\d{1,2}/\d{1,2}/\d{4}$")
NUM_RX = re.compile(r"^-?\$?[\d,]*\.?\d+%?$")

# Expected refresh cadence -> dbt source freshness (days)
QUARTERLY = {"quality_msr_mds", "quality_msr_claims", "snf_qrp_national",
             "snf_qrp_provider", "snf_qrp_swing_beds"}
YEARLY = {"snf_vbp_facility", "snf_vbp_aggregate"}


def snake(col: str) -> str:
    special = {"cms certification number (ccn)": "ccn"}
    key = col.strip().lower()
    if key in special:
        return special[key]
    s = re.sub(r"[^0-9a-zA-Z]+", "_", key).strip("_")
    s = re.sub(r"_+", "_", s)
    return f"c_{s}" if s[:1].isdigit() else s


def infer_types(path: Path, cols: list[str]) -> dict[str, str]:
    """'date', 'number' or 'text' per column, from a sample of the local CSV."""
    seen = {c: [] for c in cols}
    with path.open(newline="", encoding="utf-8-sig") as fh:
        rdr = csv.reader(fh)
        header = next(rdr)
        idx = {c: i for i, c in enumerate(header)}
        for n, row in enumerate(rdr):
            if n >= SAMPLE_ROWS:
                break
            for c in cols:
                i = idx.get(c)
                if i is None or i >= len(row):
                    continue
                v = row[i].strip()
                if v not in PLACEHOLDERS:
                    seen[c].append(v)
    types = {}
    for c, vals in seen.items():
        if not vals or ID_LIKE.search(c):
            types[c] = "text"            # known identifier
        elif sum(bool(DATE_RX.match(v)) for v in vals) / len(vals) >= 0.98:
            types[c] = "date"            # checked BEFORE leading zeros: 01/15/2024 is a date, not a code
        elif any(LEADING_ZERO.match(v) for v in vals):
            types[c] = "text"            # digits with leading zeros: a code, not a number
        elif sum(bool(NUM_RX.match(v)) for v in vals) / len(vals) >= 0.98:
            types[c] = "number"
        else:
            types[c] = "text"
    return types


def cast_expr(col: str, typ: str) -> str:
    """One line per column, using the macros in macros/cms_cleaning.sql."""
    quoted = '"' + col.replace('"', '""') + '"'
    jinja_arg = "'" + quoted.replace("\\", "\\\\").replace("'", "\\'") + "'"
    fn = {"date": "clean_date", "number": "clean_number"}.get(typ, "clean_text")
    return "{{ " + fn + "(" + jinja_arg + ") }}"


def main():
    contracts = json.loads(CONTRACTS.read_text(encoding="utf-8"))
    files = {}
    for p in DATA.glob("*.csv"):
        cls = classify(p.name)
        if cls:
            files[cls[0]] = p
    OUT.mkdir(parents=True, exist_ok=True)

    src = ["version: 2", "", "sources:", "  - name: raw", "    database: HC_METRICS", "    schema: RAW",
           "    loaded_at_field: _LOADED_AT", "    tables:"]
    summary = []
    for dataset in sorted(contracts):
        cols = [c for c in contracts[dataset] if c.strip()]
        types = infer_types(files[dataset], cols) if dataset in files else {c: "text" for c in cols}

        # source entry + freshness by cadence
        src.append(f"      - name: {dataset}")
        src.append(f"        identifier: {dataset.upper()}")
        if dataset in YEARLY:
            src.append("        freshness: null")
        else:
            warn, err = (100, 120) if dataset in QUARTERLY else (35, 45)
            src += ["        freshness:",
                    f"          warn_after: {{count: {warn}, period: day}}",
                    f"          error_after: {{count: {err}, period: day}}"]

        # staging model
        used, lines = set(), []
        for c in cols:
            alias = snake(c)
            base, k = alias, 2
            while alias in used:
                alias, k = f"{base}_{k}", k + 1
            used.add(alias)
            lines.append(f"        {cast_expr(c, types[c])} as {alias}")
        lines += ["        regexp_substr(_source_file, 'snapshot=([^/]+)', 1, 1, 'e') as snapshot",
                  "        _source_file", "        _row_number", "        _loaded_at"]
        sql = (f"-- Generated by generate_dbt_staging.py from contracts.json + a sample of the local CSV.\n"
               f"-- Re-generate rather than hand-edit.\n"
               f"with source as (\n\n    select * from {{{{ source('raw', '{dataset}') }}}}\n\n),\n\n"
               f"latest_version as (\n\n"
               f"    -- A re-issued file lands in RAW beside the original (versioned S3 name).\n"
               f"    -- Keep only the newest-loaded file per snapshot; older versions stay in RAW for audit.\n"
               f"    select * from source\n"
               f"    qualify _source_file = first_value(_source_file) over (\n"
               f"        partition by regexp_substr(_source_file, 'snapshot=([^/]+)', 1, 1, 'e')\n"
               f"        order by _loaded_at desc, _source_file desc\n"
               f"    )\n\n),\n\n"
               f"renamed as (\n\n    select\n" + ",\n".join(lines) + "\n    from latest_version\n\n)\n\n"
               f"select * from renamed\n")
        (OUT / f"stg_{dataset}.sql").write_text(sql, encoding="utf-8")
        n_num = sum(t == "number" for t in types.values())
        n_date = sum(t == "date" for t in types.values())
        summary.append(f"  stg_{dataset:<28} {len(cols):>3} cols  ({n_num} number, {n_date} date)")

    (OUT / "_sources.yml").write_text("\n".join(src) + "\n", encoding="utf-8")
    print(f"Wrote _sources.yml and {len(contracts)} staging models to {OUT}")
    print("\n".join(summary))
    missing = sorted(set(contracts) - set(files))
    if missing:
        print("No local CSV found (all columns left as text):", missing)


if __name__ == "__main__":
    main()