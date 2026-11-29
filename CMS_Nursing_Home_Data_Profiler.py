"""Profile the CMS Nursing Home CSVs against the extracted data dictionary.

Install: pip install duckdb
Run after CMS_Nursing_Home_Metadata_Extractor.py, from the project root:
    python CMS_Nursing_Home_Data_Profiler.py
Options:
    --data Data            folder holding the CMS CSVs (searched recursively)
    --metadata Metadata    folder holding table_mapping.csv and column_metadata.csv
    --output Profiling     report folder (created if missing)

Works in an in-memory DuckDB, so it never touches or locks Exploration.duckdb.

Outputs (in --output):
    profiling_report.md        human-readable findings, start here
    file_inventory.csv         dictionary file vs file found, rows, encoding
    header_reconciliation.csv  dictionary columns vs actual CSV headers
    column_profile.csv         per-column nulls, distincts, lengths, type conformance
    key_checks.csv             uniqueness of each table's proposed grain
    relationship_checks.csv    referential integrity between files
    consistency_checks.csv     repeated provider attributes vs Provider_Information
"""

import argparse
import csv
import re
from datetime import datetime
from pathlib import Path

import duckdb

# --------------------------------------------------------------------------
# Model assumptions: edit these, not the code below.
# Column names are dictionary names; they are matched to CSV headers after
# normalising (lower-case, letters and digits only).
# --------------------------------------------------------------------------

CCN = "CMS Certification Number (CCN)"

# Proposed grain (candidate key) of each dataset.
GRAINS = {
    "Provider_Information": [CCN],
    "State_US_Averages": ["State or Nation"],
    "Nursing_Home_Data_Collection_Intervals": ["Measure Code"],
    "Inspection_Dates": [CCN, "Survey Date", "Type of Survey"],
    "Fire_Safety_Deficiencies": [CCN, "Survey Date", "Deficiency Prefix",
                                 "Deficiency Tag Number", "Standard Deficiency",
                                 "Complaint Deficiency"],
    "Health_Deficiencies": [CCN, "Survey Date", "Deficiency Prefix",
                            "Deficiency Tag Number", "Standard Deficiency",
                            "Complaint Deficiency"],
    "Citation_Code_Look_up": ["Deficiency Prefix", "Deficiency Tag Number"],
    "State_Level_Health_Inspection_Cut_Points": ["State"],
    "Survey_Summary": [CCN, "Inspection Cycle"],
    "MDS_Quality_Measures": [CCN, "Measure Code"],
    "Medicare_Claims_Quality_Measures": [CCN, "Measure Code"],
    "Ownership": [CCN, "Owner Name", "Role played by Owner or Manager in Facility"],
    "Penalties": [CCN, "Penalty Date", "Penalty Type"],
    "COVID_19_Vaccination_Rates_Provider_Data": [CCN],
    "COVID_19_Vaccination_Rates_State_and_National_Averages": ["State"],
    "Skilled_Nursing_Facility_Quality_Reporting_Program_National_Data": ["Measure Code"],
    "Skilled_Nursing_Facility_Quality_Reporting_Program_Provider_Data": [CCN, "Measure Code"],
    "Skilled_Nursing_Facility_Quality_Reporting_Program_Swing_Beds_Provider_Data": [CCN, "Measure Code"],
    "FY_2024_SNF_VBP_Facility_Level_Dataset": [CCN],
}

PROVIDER = "Provider_Information"

# (child table, [child cols], parent table, [parent cols], how to normalise)
# norm: "text" = trim/upper, "int" = numeric (so 0880 = 880), "date" = parsed date
RELATIONSHIPS = [
    *[(t, [CCN], PROVIDER, [CCN], ["text"]) for t in GRAINS
      if CCN in GRAINS[t] and t != PROVIDER],
    ("Health_Deficiencies", ["Deficiency Prefix", "Deficiency Tag Number"],
     "Citation_Code_Look_up", ["Deficiency Prefix", "Deficiency Tag Number"], ["text", "int"]),
    ("Fire_Safety_Deficiencies", ["Deficiency Prefix", "Deficiency Tag Number"],
     "Citation_Code_Look_up", ["Deficiency Prefix", "Deficiency Tag Number"], ["text", "int"]),
    ("Health_Deficiencies", [CCN, "Survey Date"],
     "Inspection_Dates", [CCN, "Survey Date"], ["text", "date"]),
    ("Fire_Safety_Deficiencies", [CCN, "Survey Date"],
     "Inspection_Dates", [CCN, "Survey Date"], ["text", "date"]),
    ("Penalties", [CCN, "Penalty Date"],
     "Inspection_Dates", [CCN, "Survey Date"], ["text", "date"]),
    ("MDS_Quality_Measures", ["Measure Code"],
     "Nursing_Home_Data_Collection_Intervals", ["Measure Code"], ["int"]),
    ("Medicare_Claims_Quality_Measures", ["Measure Code"],
     "Nursing_Home_Data_Collection_Intervals", ["Measure Code"], ["int"]),
    (PROVIDER, ["State"], "State_US_Averages", ["State or Nation"], ["text"]),
    (PROVIDER, ["State"], "State_Level_Health_Inspection_Cut_Points", ["State"], ["text"]),
    (PROVIDER, ["State"], "COVID_19_Vaccination_Rates_State_and_National_Averages", ["State"], ["text"]),
]

# Provider attributes repeated in other files: compared with Provider_Information.
REPEATED_ATTRIBUTES = ["Provider Name", "Provider Address", "City/Town", "State", "ZIP Code"]

DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%Y%m%d", "%m/%d/%y", "%Y-%m-%d %H:%M:%S"]
SENTINELS = ["NOT AVAILABLE", "N/A", "NA", "NULL", "NONE", ".", "-", "--", "NOT APPLICABLE"]
PREVIEW = 5  # example values kept per issue


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def norm(name):
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def q(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def lit(value):
    return "'" + str(value).replace("'", "''") + "'"


def date_expr(col):
    parts = ", ".join(f"try_strptime(trim({col}), {lit(f)})" for f in DATE_FORMATS)
    return f"CAST(coalesce({parts}) AS DATE)"


def num_expr(col):
    return f"try_cast(replace(replace(replace(trim({col}), ',', ''), '$', ''), '%', '') AS DOUBLE)"


def blank(col):
    return f"({col} IS NULL OR trim({col}) = '')"


def key_expr(col, how):
    if how == "int":
        return f"coalesce(CAST(try_cast(trim({col}) AS BIGINT) AS VARCHAR), upper(trim({col})))"
    if how == "date":
        return f"CAST({date_expr(col)} AS VARCHAR)"
    return f"upper(trim({col}))"


def file_name_pattern(listed):
    """Turn a dictionary file name with date placeholders into a regex.

    The dictionary lists names such as NH_ProviderInfo_MonYYYY.csv and
    NH_CovidVaxProvider_YYYYMMDD.csv; CMS releases fill in the date.
    A name without placeholders also matches a different month/date suffix.
    """
    stem, suffix = Path(listed).stem, Path(listed).suffix
    placeholders = {"MonYYYY": r"[A-Za-z]{3}\d{4}", "YYYYMMDD": r"\d{8}",
                    "YYYYMM": r"\d{6}", "YYYY": r"\d{4}"}
    token = re.compile("|".join(placeholders))
    if token.search(stem):
        parts, last = [], 0
        for m in token.finditer(stem):
            parts += [re.escape(stem[last:m.start()]), placeholders[m.group()]]
            last = m.end()
        parts.append(re.escape(stem[last:]))
        body = "".join(parts)
    else:
        body = re.escape(re.sub(r"_(?:[A-Za-z]{3}\d{4}|\d{8})$", "", stem)) \
               + r"(?:_(?:[A-Za-z]{3}\d{4}|\d{8}))?"
    return re.compile(body + re.escape(suffix), re.I)


def release_date(path):
    """Release date from a CMS file name (Oct2024 or 20241027); file time as fallback."""
    m = re.search(r"([A-Za-z]{3})(\d{4})(?!\d)", path.stem)
    if m:
        try:
            return datetime.strptime(m.group(1) + m.group(2), "%b%Y").strftime("%Y%m%d"), 0
        except ValueError:
            pass
    m = re.search(r"(\d{8})(?!\d)", path.stem)
    if m:
        return m.group(1), 0
    return "", path.stat().st_mtime


def write_csv(path, rows, columns):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def read_metadata(folder):
    def load(name):
        path = folder / name
        if not path.is_file():
            raise SystemExit(f"Missing {path}. Run CMS_Nursing_Home_Metadata_Extractor.py first.")
        with path.open(encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))
    tables = load("table_mapping.csv")
    columns = load("column_metadata.csv")
    by_table = {}
    for row in columns:
        by_table.setdefault(row["table_name"], []).append(row)
    for rows in by_table.values():
        rows.sort(key=lambda r: int(r["column_position"]))
    return tables, by_table


# --------------------------------------------------------------------------
# Profiler
# --------------------------------------------------------------------------

class Profiler:
    def __init__(self, data_dir, tables, dictionary):
        self.data_dir = data_dir
        self.tables = tables
        self.dictionary = dictionary
        self.conn = duckdb.connect()  # in-memory only
        self.loaded = {}              # table_name -> {"sql": name, "headers": [...], "map": norm->header}
        self.inventory, self.headers, self.profile = [], [], []
        self.keys, self.relationships, self.consistency = [], [], []
        self.findings = []            # (severity, table, message)

    def finding(self, severity, table, message):
        self.findings.append((severity, table, message))

    def col(self, table, dictionary_name):
        """Actual CSV header for a dictionary column name, or None."""
        info = self.loaded.get(table)
        return info["map"].get(norm(dictionary_name)) if info else None

    # ---- 1. find and load files ---------------------------------------
    def load_files(self):
        on_disk = {p.name.casefold(): p for p in self.data_dir.rglob("*.csv")}
        listed, superseded = set(), set()
        for t in self.tables:
            name, file_name = t["table_name"], t["file_name"]
            listed.add(file_name.casefold())
            path = on_disk.get(file_name.casefold())
            if path is None:
                pattern = file_name_pattern(file_name)
                matches = sorted((p for p in on_disk.values() if pattern.fullmatch(p.name)),
                                 key=release_date)
                if matches:
                    path = matches[-1]
                    if len(matches) > 1:
                        self.finding("MEDIUM", name, f"{len(matches)} files match {file_name}: "
                                     + ", ".join(p.name for p in matches)
                                     + f". Using the latest release, {path.name}; keep one release per folder.")
                        superseded.update(p.name.casefold() for p in matches[:-1])
                    else:
                        self.finding("INFO", name, f"{file_name} matched {path.name}.")
            record = {"table_id": t["table_id"], "table_name": name,
                      "dictionary_file": file_name, "found_file": path.name if path else "",
                      "rows": "", "columns": "", "encoding": "", "error": ""}
            if path is None:
                record["error"] = "file not found"
                self.finding("HIGH", name, f"File {file_name} not found under {self.data_dir}.")
                self.inventory.append(record)
                continue
            sql_name = "t_" + re.sub(r"\W", "_", name).lower()
            strict = "header=true, all_varchar=true, sample_size=-1, delim=',', quote='\"', escape='\"'"
            lenient = strict + ", strict_mode=false, null_padding=true, ignore_errors=true"
            attempts = [("utf-8", strict), ("latin-1", strict), ("utf-8", lenient), ("latin-1", lenient)]
            first_error = ""
            for encoding, options in attempts:
                try:
                    self.conn.execute(
                        f"CREATE OR REPLACE TABLE {sql_name} AS SELECT * FROM read_csv(?, "
                        f"{options}, encoding={lit(encoding)})", [path.as_posix()])
                    record["encoding"] = encoding + (" (lenient)" if options is lenient else "")
                    break
                except duckdb.Error as exc:
                    first_error = first_error or str(exc).splitlines()[0][:200]
            else:
                record["error"] = first_error
                self.finding("HIGH", name, f"Could not read {path.name}: {first_error}")
                self.inventory.append(record)
                continue
            if record["encoding"].startswith("latin-1"):
                self.finding("MEDIUM", name, f"{path.name} is not valid UTF-8; read as latin-1 "
                             "(CMS files are often Windows-1252). Use encoding='latin-1' when loading.")
            if "lenient" in record["encoding"]:
                with path.open("rb") as handle:
                    physical = sum(1 for _ in handle) - 1
                self.finding("HIGH", name, f"{path.name} has malformed rows (strict parse failed: "
                             f"{first_error}). Lenient read kept/padded rows; file has ~{physical:,} "
                             "data lines. Inspect before loading.")
            headers = [r[0] for r in self.conn.execute(f"DESCRIBE {sql_name}").fetchall()]
            record["rows"] = self.conn.execute(f"SELECT count(*) FROM {sql_name}").fetchone()[0]
            record["columns"] = len(headers)
            self.loaded[name] = {"sql": sql_name, "headers": headers,
                                 "map": {norm(h): h for h in headers}}
            self.inventory.append(record)
        for key, path in sorted(on_disk.items()):
            if key in superseded:
                continue
            if key not in listed and path.name not in {r["found_file"] for r in self.inventory}:
                self.inventory.append({"table_name": "(not in dictionary)", "found_file": path.name,
                                       "error": "CSV present but not listed in Table 1"})
                self.finding("LOW", "-", f"{path.name} is in the data folder but not in the dictionary.")

    # ---- 2. headers vs dictionary --------------------------------------
    def reconcile_headers(self):
        for name, info in self.loaded.items():
            expected = self.dictionary.get(name, [])
            exp_norm = [norm(r["column_name"]) for r in expected]
            act_norm = [norm(h) for h in info["headers"]]
            for pos, r in enumerate(expected, start=1):
                n = norm(r["column_name"])
                status = "matched" if n in info["map"] else "MISSING_IN_CSV"
                actual = info["map"].get(n, "")
                if status == "matched" and actual != r["column_name"]:
                    status = "matched_after_normalising"
                if status == "matched" and act_norm.index(n) + 1 != pos:
                    status = "matched_different_position"
                self.headers.append({"table_name": name, "dictionary_column": r["column_name"],
                                     "csv_header": actual, "dictionary_position": pos,
                                     "csv_position": act_norm.index(n) + 1 if n in act_norm else "",
                                     "status": status})
            extra = [h for h in info["headers"] if norm(h) not in exp_norm]
            for h in extra:
                self.headers.append({"table_name": name, "dictionary_column": "", "csv_header": h,
                                     "csv_position": info["headers"].index(h) + 1,
                                     "status": "EXTRA_IN_CSV"})
            missing = [r["column_name"] for r in expected if norm(r["column_name"]) not in info["map"]]
            if missing:
                self.finding("HIGH", name, f"{len(missing)} dictionary column(s) not in CSV: "
                             + "; ".join(missing[:PREVIEW]))
            if extra:
                self.finding("MEDIUM", name, f"{len(extra)} CSV column(s) not in dictionary: "
                             + "; ".join(extra[:PREVIEW]))

    # ---- 3. per-column profile -----------------------------------------
    def profile_columns(self):
        for name, info in self.loaded.items():
            types = {norm(r["column_name"]): r["variable_type"] for r in self.dictionary.get(name, [])}
            tbl = info["sql"]
            rows = self.conn.execute(f"SELECT count(*) FROM {tbl}").fetchone()[0]
            for header in info["headers"]:
                c = q(header)
                dtype = types.get(norm(header), "")
                stats = self.conn.execute(f"""
                    SELECT count(*) FILTER (WHERE {blank(c)}),
                           count(DISTINCT {c}),
                           min(length({c})), max(length({c})),
                           count(*) FILTER (WHERE upper(trim({c})) IN ({", ".join(map(lit, SENTINELS))})),
                           count(*) FILTER (WHERE regexp_matches(trim({c}), '^0[0-9]+$')),
                           count(*) FILTER (WHERE {c} <> trim({c}))
                    FROM {tbl}""").fetchone()
                nulls, distinct, min_len, max_len, sentinel, leading_zero, untrimmed = stats

                bad_expr, rule = None, ""
                t = dtype.lower()
                not_sentinel = f"upper(trim({c})) NOT IN ({', '.join(map(lit, SENTINELS))})"
                if t.startswith("numeric") or t.startswith("dollar"):
                    if "range" in t:
                        rule = "range text (min - max)"
                    else:
                        bad_expr, rule = f"NOT {blank(c)} AND {num_expr(c)} IS NULL", "castable to number"
                elif t == "date":
                    bad_expr, rule = f"NOT {blank(c)} AND {date_expr(c)} IS NULL", "parses as date"
                elif t == "y/n":
                    bad_expr, rule = (f"NOT {blank(c)} AND upper(trim({c})) NOT IN ('Y','N','YES','NO')",
                                      "Y/N value")
                else:
                    m = re.fullmatch(r"text\s*\((\d+)\)", t)
                    if m:
                        bad_expr, rule = f"NOT {blank(c)} AND length(trim({c})) <> {m.group(1)}", \
                                         f"length = {m.group(1)}"
                bad, examples = 0, ""
                if bad_expr:
                    bad_expr += f" AND {not_sentinel}"  # placeholders are reported separately
                    bad = self.conn.execute(f"SELECT count(*) FROM {tbl} WHERE {bad_expr}").fetchone()[0]
                    if bad:
                        ex = self.conn.execute(
                            f"SELECT DISTINCT {c} FROM {tbl} WHERE {bad_expr} LIMIT {PREVIEW}").fetchall()
                        examples = " | ".join(str(e[0]) for e in ex)
                top = self.conn.execute(
                    f"SELECT {c}, count(*) n FROM {tbl} GROUP BY 1 ORDER BY n DESC LIMIT {PREVIEW}").fetchall()
                date_range = ""
                if t == "date":
                    lo, hi = self.conn.execute(
                        f"SELECT min({date_expr(c)}), max({date_expr(c)}) FROM {tbl}").fetchone()
                    date_range = f"{lo} .. {hi}"

                self.profile.append({
                    "table_name": name, "column": header, "dictionary_type": dtype, "rows": rows,
                    "blank": nulls, "blank_pct": round(100 * nulls / rows, 2) if rows else 0,
                    "distinct": distinct, "min_len": min_len, "max_len": max_len,
                    "sentinel_values": sentinel, "leading_zero_values": leading_zero,
                    "untrimmed_values": untrimmed, "type_rule": rule, "type_violations": bad,
                    "violation_examples": examples, "date_range": date_range,
                    "top_values": " | ".join(f"{v[0]} ({v[1]})" for v in top),
                })
                if bad:
                    sev = "HIGH" if bad / max(rows - nulls, 1) > 0.05 else "MEDIUM"
                    self.finding(sev, name, f"{header!r}: {bad:,} value(s) fail '{rule}' "
                                 f"(dictionary type {dtype}). e.g. {examples}")
                if leading_zero and t.startswith("numeric"):
                    self.finding("HIGH", name, f"{header!r} is typed Numeric but {leading_zero:,} value(s) "
                                 "have leading zeros; store as VARCHAR.")
                if rows and nulls == rows:
                    self.finding("MEDIUM", name, f"{header!r} is entirely blank.")
            placeholders = [f"{r['column']} ({r['sentinel_values']:,})" for r in self.profile
                            if r["table_name"] == name and r["sentinel_values"]]
            if placeholders:
                self.finding("LOW", name, f"Placeholder values such as 'Not Available' in "
                             f"{len(placeholders)} column(s); convert to NULL plus a reason flag: "
                             + "; ".join(placeholders[:8]) + (" …" if len(placeholders) > 8 else ""))

    # ---- 4. grain / candidate keys -------------------------------------
    def check_keys(self):
        for name, grain in GRAINS.items():
            if name not in self.loaded:
                continue
            cols = [self.col(name, g) for g in grain]
            if None in cols:
                missing = [g for g, c in zip(grain, cols) if c is None]
                self.keys.append({"table_name": name, "grain": " + ".join(grain),
                                  "status": f"cannot test: missing {missing}"})
                continue
            tbl = self.loaded[name]["sql"]
            key = ", ".join(f"upper(trim({q(c)}))" for c in cols)
            rows, distinct, null_keys = self.conn.execute(f"""
                SELECT count(*), count(DISTINCT ({key})),
                       count(*) FILTER (WHERE {" OR ".join(blank(q(c)) for c in cols)})
                FROM {tbl}""").fetchone()
            dup_groups = self.conn.execute(f"""
                SELECT count(*), coalesce(sum(n), 0) FROM (
                  SELECT count(*) n FROM {tbl} GROUP BY {key} HAVING count(*) > 1)""").fetchone()
            example = ""
            if dup_groups[0]:
                ex = self.conn.execute(f"""
                    SELECT {", ".join(q(c) for c in cols)}, count(*) n FROM {tbl}
                    GROUP BY ALL HAVING count(*) > 1 ORDER BY n DESC LIMIT 3""").fetchall()
                example = " | ".join(str(e) for e in ex)
            unique = dup_groups[0] == 0 and null_keys == 0
            self.keys.append({"table_name": name, "grain": " + ".join(grain), "rows": rows,
                              "distinct_keys": distinct, "blank_key_rows": null_keys,
                              "duplicate_key_groups": dup_groups[0],
                              "rows_in_duplicate_groups": dup_groups[1],
                              "status": "UNIQUE" if unique else "NOT UNIQUE",
                              "examples": example})
            if not unique:
                self.finding("HIGH" if name in (PROVIDER, "Citation_Code_Look_up") else "MEDIUM", name,
                             f"Proposed grain ({' + '.join(grain)}) is not unique: "
                             f"{dup_groups[0]:,} duplicate group(s), {null_keys:,} blank-key row(s). "
                             f"e.g. {example}")

    # ---- 5. relationships ----------------------------------------------
    def check_relationships(self):
        for child, ccols, parent, pcols, hows in RELATIONSHIPS:
            if child not in self.loaded or parent not in self.loaded:
                continue
            ca = [self.col(child, c) for c in ccols]
            pa = [self.col(parent, c) for c in pcols]
            label = f"{child}({', '.join(ccols)}) -> {parent}({', '.join(pcols)})"
            if None in ca or None in pa:
                self.relationships.append({"relationship": label, "status": "cannot test: column missing"})
                continue
            ck = ", ".join(f"{key_expr(q(c), h)} AS k{i}" for i, (c, h) in enumerate(zip(ca, hows)))
            pk = ", ".join(f"{key_expr(q(c), h)} AS k{i}" for i, (c, h) in enumerate(zip(pa, hows)))
            on = " AND ".join(f"c.k{i} = p.k{i}" for i in range(len(ca)))
            not_blank = " AND ".join(f"c.k{i} IS NOT NULL AND c.k{i} <> ''" for i in range(len(ca)))
            sql = f"""
                WITH c AS (SELECT {ck} FROM {self.loaded[child]['sql']}),
                     p AS (SELECT DISTINCT {pk} FROM {self.loaded[parent]['sql']}),
                     j AS (SELECT c.*, (p.k0 IS NOT NULL) AS hit FROM c LEFT JOIN p ON {on}
                           WHERE {not_blank})
                SELECT count(*), count(*) FILTER (WHERE NOT hit),
                       count(DISTINCT ({", ".join(f"k{i}" for i in range(len(ca)))})),
                       count(DISTINCT ({", ".join(f"k{i}" for i in range(len(ca)))})) FILTER (WHERE NOT hit),
                       (SELECT count(*) FROM p)
                FROM j"""
            rows, orphan_rows, keys, orphan_keys, parent_keys = self.conn.execute(sql).fetchone()
            examples = self.conn.execute(f"""
                WITH c AS (SELECT DISTINCT {ck} FROM {self.loaded[child]['sql']}),
                     p AS (SELECT DISTINCT {pk} FROM {self.loaded[parent]['sql']})
                SELECT c.* FROM c ANTI JOIN p ON {on} WHERE {not_blank} LIMIT {PREVIEW}""").fetchall()
            pct = round(100 * orphan_rows / rows, 2) if rows else 0
            self.relationships.append({
                "relationship": label, "child_rows": rows, "orphan_rows": orphan_rows,
                "orphan_pct": pct, "child_keys": keys, "orphan_keys": orphan_keys,
                "parent_keys": parent_keys,
                "status": "OK" if orphan_rows == 0 else "ORPHANS",
                "orphan_examples": " | ".join(str(e if len(e) > 1 else e[0]) for e in examples)})
            if orphan_rows:
                sev = "HIGH" if pct > 1 else "MEDIUM"
                self.finding(sev, child, f"{label}: {orphan_rows:,} row(s) ({pct}%) / {orphan_keys:,} key(s) "
                             f"have no match. e.g. {self.relationships[-1]['orphan_examples']}")

    # ---- 6. repeated provider attributes -------------------------------
    def check_consistency(self):
        if PROVIDER not in self.loaded or not self.col(PROVIDER, CCN):
            return
        p = self.loaded[PROVIDER]
        for name, info in self.loaded.items():
            if name == PROVIDER or not self.col(name, CCN):
                continue
            for attr in REPEATED_ATTRIBUTES:
                ca, pa = self.col(name, attr), self.col(PROVIDER, attr)
                if not ca or not pa:
                    continue
                cmp = lambda x: f"regexp_replace(upper(trim({x})), '\\s+', ' ', 'g')"
                if attr == "ZIP Code":
                    cmp = lambda x: f"lpad(trim({x}), 5, '0')"
                mism, total, ex = self.conn.execute(f"""
                    WITH j AS (
                      SELECT DISTINCT trim(c.{q(self.col(name, CCN))}) ccn,
                             c.{q(ca)} child_val, p.{q(pa)} provider_val
                      FROM {info['sql']} c JOIN {p['sql']} p
                        ON upper(trim(c.{q(self.col(name, CCN))})) = upper(trim(p.{q(self.col(PROVIDER, CCN))})))
                    SELECT count(DISTINCT ccn) FILTER (WHERE {cmp('child_val')} IS DISTINCT FROM {cmp('provider_val')}),
                           count(DISTINCT ccn),
                           string_agg(DISTINCT ccn || ': ' || coalesce(child_val,'∅') || ' ≠ ' || coalesce(provider_val,'∅'), ' | ')
                             FILTER (WHERE {cmp('child_val')} IS DISTINCT FROM {cmp('provider_val')})
                    FROM j""").fetchone()
                self.consistency.append({"table_name": name, "attribute": attr,
                                         "providers_compared": total, "providers_mismatched": mism,
                                         "examples": (ex or "")[:400]})
            diffs = [f"{r['attribute']} ({r['providers_mismatched']:,}/{r['providers_compared']:,})"
                     for r in self.consistency if r["table_name"] == name and r["providers_mismatched"]]
            if diffs:
                self.finding("LOW", name, "Repeated provider attributes differ from Provider_Information: "
                             + "; ".join(diffs) + ". Take them from DIM_PROVIDER only.")

    # ---- 7. snapshot dates ---------------------------------------------
    def processing_dates(self):
        out = {}
        for name in self.loaded:
            c = self.col(name, "Processing Date")
            if c:
                vals = self.conn.execute(
                    f"SELECT DISTINCT {date_expr(q(c))} FROM {self.loaded[name]['sql']} ORDER BY 1").fetchall()
                out[name] = [str(v[0]) for v in vals]
        distinct = {d for v in out.values() for d in v}
        if len(distinct) > 1:
            self.finding("MEDIUM", "-", f"Files carry different Processing Dates ({', '.join(sorted(distinct))}); "
                         "they may not be one consistent snapshot.")
        return out

    # ---- report ---------------------------------------------------------
    def report(self, out_dir, processing):
        order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2, "INFO": 3}
        self.findings.sort(key=lambda f: (order[f[0]], f[1]))
        lines = [f"# CMS Nursing Home data profile",
                 f"Generated {datetime.now():%Y-%m-%d %H:%M} from `{self.data_dir.resolve()}`", ""]

        lines += ["## Files", "", "| # | Dataset | File | Rows | Cols | Note |", "|---|---|---|---:|---:|---|"]
        for r in self.inventory:
            lines.append(f"| {r.get('table_id','')} | {r['table_name']} | {r.get('found_file') or r.get('dictionary_file','')} "
                         f"| {r.get('rows','')!s:} | {r.get('columns','')} | {r.get('error') or r.get('encoding','')} |")

        counts = {s: sum(1 for f in self.findings if f[0] == s) for s in order}
        lines += ["", "## Findings", "",
                  f"{counts['HIGH']} high, {counts['MEDIUM']} medium, {counts['LOW']} low, {counts['INFO']} info.", ""]
        for sev in order:
            items = [f for f in self.findings if f[0] == sev]
            if items:
                lines += [f"### {sev}", ""] + [f"- **{t}**: {m}" for _, t, m in items] + [""]

        lines += ["## Proposed grains (candidate keys)", "", "| Dataset | Grain | Rows | Status | Dup groups |",
                  "|---|---|---:|---|---:|"]
        for k in self.keys:
            lines.append(f"| {k['table_name']} | {k['grain']} | {k.get('rows','')} | {k['status']} "
                         f"| {k.get('duplicate_key_groups','')} |")

        lines += ["", "## Relationships", "", "| Relationship | Child rows | Orphan rows | Orphan % | Status |",
                  "|---|---:|---:|---:|---|"]
        for r in self.relationships:
            lines.append(f"| {r['relationship']} | {r.get('child_rows','')} | {r.get('orphan_rows','')} "
                         f"| {r.get('orphan_pct','')} | {r['status']} |")

        lines += ["", "## Processing dates", ""]
        lines += [f"- {t}: {', '.join(v)}" for t, v in processing.items()] or ["- none found"]
        lines += ["", "Details: column_profile.csv, header_reconciliation.csv, key_checks.csv, "
                  "relationship_checks.csv, consistency_checks.csv.", ""]
        (out_dir / "profiling_report.md").write_text("\n".join(lines), encoding="utf-8")

        write_csv(out_dir / "file_inventory.csv", self.inventory,
                  ["table_id", "table_name", "dictionary_file", "found_file", "rows", "columns", "encoding", "error"])
        write_csv(out_dir / "header_reconciliation.csv", self.headers,
                  ["table_name", "dictionary_column", "csv_header", "dictionary_position", "csv_position", "status"])
        write_csv(out_dir / "column_profile.csv", self.profile, list(self.profile[0]) if self.profile else ["table_name"])
        write_csv(out_dir / "key_checks.csv", self.keys,
                  ["table_name", "grain", "rows", "distinct_keys", "blank_key_rows", "duplicate_key_groups",
                   "rows_in_duplicate_groups", "status", "examples"])
        write_csv(out_dir / "relationship_checks.csv", self.relationships,
                  ["relationship", "child_rows", "orphan_rows", "orphan_pct", "child_keys", "orphan_keys",
                   "parent_keys", "status", "orphan_examples"])
        write_csv(out_dir / "consistency_checks.csv", self.consistency,
                  ["table_name", "attribute", "providers_compared", "providers_mismatched", "examples"])
        return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, default=Path("Data"))
    parser.add_argument("--metadata", type=Path, default=Path("Metadata"))
    parser.add_argument("--output", type=Path, default=Path("Profiling"))
    args = parser.parse_args()

    if not args.data.is_dir():
        parser.error(f"Data folder not found: {args.data}. Run from the project root or pass --data.")
    tables, dictionary = read_metadata(args.metadata)
    args.output.mkdir(parents=True, exist_ok=True)

    p = Profiler(args.data, tables, dictionary)
    steps = [("Loading CSVs", p.load_files), ("Reconciling headers", p.reconcile_headers),
             ("Profiling columns", p.profile_columns), ("Checking grains", p.check_keys),
             ("Checking relationships", p.check_relationships),
             ("Checking repeated provider attributes", p.check_consistency)]
    for label, step in steps:
        print(f"{label}...", flush=True)
        step()
    processing = p.processing_dates()
    counts = p.report(args.output, processing)

    print(f"\nLoaded {len(p.loaded)} of {len(tables)} dictionary datasets.")
    print(f"Findings: {counts['HIGH']} high, {counts['MEDIUM']} medium, {counts['LOW']} low.")
    print(f"Report: {(args.output / 'profiling_report.md').resolve()}")


if __name__ == "__main__":
    main()