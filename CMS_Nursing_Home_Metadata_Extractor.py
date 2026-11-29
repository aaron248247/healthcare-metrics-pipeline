"""Extract the CMS Nursing Home Data Dictionary into CSV and an existing DuckDB.

Install: pip install pymupdf duckdb
First run: python Setup_Healthcare_Folders.py
Then: python CMS_Nursing_Home_Metadata_Extractor.py
Default database: Database/Exploration.duckdb
Override: --database path/to/Exploration.duckdb

This parser targets the structure of the CMS October 2024 dictionary used in
this project. It detects page tables by their headers, rather than page numbers.
Document table 21 is intentionally shared by two Table 1 dataset listings.
Always check extraction_log.txt and compare catalog columns against actual CSVs.
"""

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pymupdf

# In this dictionary edition, variable-definition Table 21 covers both the
# SNF QRP provider and swing-bed CSVs. This is a documented association,
# NOT a general rule for arbitrary PDFs.
SHARED_DEFINITION_SECTIONS = {21: 2}

# Explicit schema for the METADATA catalog. Order matters: parents first.
# Each entry: (table, source CSV, [(column, type, column constraint)], [table constraints])
METADATA_SCHEMA = [
    ("TABLES", "table_mapping.csv", [
        ("table_id",        "INTEGER", "PRIMARY KEY"),
        ("table_name",      "VARCHAR", "NOT NULL"),
        ("pdc_table_title", "VARCHAR", "NOT NULL"),
        ("file_name",       "VARCHAR", "NOT NULL UNIQUE"),
        ("description",     "VARCHAR", ""),
        ("source_page",     "INTEGER", ""),
    ], []),
    ("COLUMNS", "column_metadata.csv", [
        ("table_id",              "INTEGER", "NOT NULL"),
        ("table_name",            "VARCHAR", "NOT NULL"),
        ("document_table_number", "INTEGER", "NOT NULL"),
        ("column_position",       "INTEGER", "NOT NULL"),
        ("column_name",           "VARCHAR", "NOT NULL"),
        ("description",           "VARCHAR", ""),
        ("variable_type",         "VARCHAR", ""),
        ("source_page",           "INTEGER", ""),
        ("physical_row",          "INTEGER", ""),
    ], [
        "PRIMARY KEY (table_id, column_position)",
        "FOREIGN KEY (table_id) REFERENCES METADATA.TABLES (table_id)",
    ]),
    ("SECTION_MAPPING", "section_mapping.csv", [
        ("table_id",               "INTEGER", "PRIMARY KEY"),
        ("table_name",             "VARCHAR", "NOT NULL"),
        ("file_name",              "VARCHAR", "NOT NULL"),
        ("document_table_number",  "INTEGER", "NOT NULL"),
        ("document_section_title", "VARCHAR", ""),
        ("mapping_method",         "VARCHAR", ""),
        ("review_status",          "VARCHAR", ""),
    ], [
        "FOREIGN KEY (table_id) REFERENCES METADATA.TABLES (table_id)",
    ]),
]

def clean(text):
    return " ".join((text or "").split())


def cell_text(page, box):
    if box is None:
        return ""
    return clean(page.get_text("text", clip=pymupdf.Rect(box)))


def row_text(page, row):
    return [cell_text(page, box) for box in row.cells]


def normalized_header(value):
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def detect_kind(headers):
    h = [normalized_header(x) for x in headers]
    if len(h) != 3:
        return None
    if h[0] == "pdctabletitle" and h[1] == "pdcfilename" and h[2] == "filedescription":
        return "dataset"
    if (h[0].startswith("variablename") and h[1] == "description"
            and h[2].startswith("variabletype")):
        return "columns"
    return None


def section_from_heading(text):
    match = re.match(r"^Table\s+(\d+)\s*[.:]\s*(.+)$", text, re.I)
    if not match:
        return None
    return int(match.group(1)), clean(match.group(2))


def canonical_name(text):
    text = re.sub(r"[^\w]+", "_", clean(text), flags=re.UNICODE)
    return re.sub(r"_+", "_", text).strip("_")


def compact_filename(text):
    # The PDF can wrap a CSV filename over two lines.
    return re.sub(r"\s+", "", text or "")


def collect(pdf_path):
    datasets = []
    sections = defaultdict(list)
    headings = {}
    diagnostics = []
    stats = Counter()
    seen_files = set()

    with pymupdf.open(pdf_path) as doc:
        stats["pages"] = len(doc)
        for page_number, page in enumerate(doc, start=1):
            found = page.find_tables(strategy="lines_strict").tables
            stats["physical_tables"] += len(found)
            diagnostics.append(f"Page {page_number}: {len(found)} detected table(s)")

            for physical_index, table in enumerate(found, start=1):
                if table.row_count < 2:
                    diagnostics.append(f"  SKIP page {page_number}, physical table {physical_index}: fewer than 2 rows")
                    continue
                first = row_text(page, table.rows[0])
                heading = first[0] if first else ""
                header_index = None
                kind = None
                # Check a small number of top rows for the headings.
                for i in range(min(4, table.row_count)):
                    candidate = detect_kind(row_text(page, table.rows[i]))
                    if candidate:
                        header_index, kind = i, candidate
                        break
                diagnostics.append(
                    f"  Page {page_number}, physical table {physical_index}: "
                    f"{heading!r} [{kind or 'other'}]"
                )
                if kind is None:
                    stats["other_tables"] += 1
                    continue

                if kind == "dataset":
                    stats["dataset_table_parts"] += 1
                    for row_idx in range(header_index + 1, table.row_count):
                        cells = row_text(page, table.rows[row_idx])
                        if len(cells) != 3:
                            continue
                        title, raw_name, description = cells
                        file_name = compact_filename(raw_name)
                        if not re.fullmatch(r"[\w.\-]+\.csv", file_name, re.I):
                            if any(cells):
                                diagnostics.append(f"    Ignore non-file listing page {page_number}, row {row_idx}: {cells!r}")
                            continue
                        if file_name.casefold() in seen_files:
                            raise ValueError(f"Duplicate CSV listing: {file_name} (page {page_number})")
                        seen_files.add(file_name.casefold())
                        datasets.append({
                            "table_id": len(datasets) + 1,
                            "table_name": canonical_name(title),
                            "pdc_table_title": title,
                            "file_name": file_name,
                            "description": description,
                            "source_page": page_number,
                        })
                    continue

                # All column-definition physical tables must identify their
                # numbered logical table in their heading.
                match = section_from_heading(heading)
                if match is None:
                    diagnostics.append(f"    WARNING: column table without numbered title, page {page_number}")
                    continue
                section_id, section_title = match
                previous = headings.get(section_id)
                if previous and previous != section_title:
                    diagnostics.append(f"    WARNING: inconsistent title for Table {section_id}: {previous!r} / {section_title!r}")
                headings.setdefault(section_id, section_title)
                stats["column_table_parts"] += 1

                for row_idx in range(header_index + 1, table.row_count):
                    cells = row_text(page, table.rows[row_idx])
                    if len(cells) != 3:
                        continue
                    name, description, variable_type = cells
                    if not name and not description and not variable_type:
                        continue
                    if not all((name, description, variable_type)):
                        diagnostics.append(f"    WARNING: incomplete column row page {page_number} row {row_idx}: {cells!r}")
                        continue
                    sections[section_id].append({
                        "column_name": name,
                        "description": description,
                        "variable_type": variable_type,
                        "source_page": page_number,
                        "physical_row": row_idx,
                    })

    return datasets, dict(sorted(sections.items())), headings, diagnostics, stats


def associate(datasets, sections, headings):
    """Associate Table 1's ordered CSVs to ordered definition sections.

    Table 21 is explicitly shared by two CSV files in this dictionary edition.
    Preserve the mapping as a separate reviewable CSV instead of hiding it.
    """
    section_ids = sorted(sections)
    expanded = [section_id for section_id in section_ids
                for _ in range(SHARED_DEFINITION_SECTIONS.get(section_id, 1))]
    if len(datasets) != len(expanded):
        raise ValueError(
            f"Cannot safely associate {len(datasets)} listed datasets with "
            f"{len(expanded)} definition associations. Review the PDF and "
            "SHARED_DEFINITION_SECTIONS before proceeding."
        )
    associations = []
    for dataset, section_id in zip(datasets, expanded):
        associations.append({
            "table_id": dataset["table_id"],
            "table_name": dataset["table_name"],
            "file_name": dataset["file_name"],
            "document_table_number": section_id,
            "document_section_title": headings[section_id],
            "mapping_method": "ordered_listing_shared_section_21" if section_id == 21
                              else "ordered_listing",
            "review_status": "REVIEW_REQUIRED",
        })
    return associations


def write_csv(path, records, columns):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)


def write_duckdb(output_dir, database_path):
    """Rebuild the METADATA catalog tables, with keys, in an existing database.

    DuckDB's connect() creates a file if it does not exist. Check first so that
    a misspelled database path never silently creates another database.
    """
    if not database_path.is_file():
        raise FileNotFoundError(
            f"Existing DuckDB not found: {database_path}. "
            "Pass --database with its actual path; this script will not create one."
        )

    try:
        import duckdb
    except ImportError as exc:
        raise RuntimeError("Install DuckDB: python -m pip install duckdb") from exc

    with duckdb.connect(str(database_path)) as conn:
        conn.execute("BEGIN TRANSACTION")
        try:
            conn.execute("CREATE SCHEMA IF NOT EXISTS METADATA")

            # Children before parents: DuckDB will not drop a referenced table.
            for table, *_ in reversed(METADATA_SCHEMA):
                conn.execute(f"DROP TABLE IF EXISTS METADATA.{table}")

            # Parents before children: create with constraints, then load.
            for table, filename, columns, table_constraints in METADATA_SCHEMA:
                definitions = [" ".join(filter(None, col)) for col in columns]
                definitions += table_constraints
                conn.execute(
                    f"CREATE TABLE METADATA.{table} (\n    "
                    + ",\n    ".join(definitions) + "\n)"
                )

                # Read every CSV field as text, then cast to the declared type,
                # so DuckDB's type sniffing never overrides the schema.
                names = [name for name, _, _ in columns]
                select = ", ".join(
                    f"CAST(NULLIF(TRIM({name}), '') AS {dtype}) AS {name}"
                    for name, dtype, _ in columns
                )
                source = (output_dir / filename).resolve().as_posix()
                conn.execute(
                    f"INSERT INTO METADATA.{table} ({', '.join(names)}) "
                    f"SELECT {select} FROM read_csv(?, header=true, all_varchar=true)",
                    [source],
                )

            counts = {
                table: conn.execute(f"SELECT COUNT(*) FROM METADATA.{table}").fetchone()[0]
                for table, *_ in METADATA_SCHEMA
            }
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise

    summary = ", ".join(f"{t}={n}" for t, n in counts.items())
    return f"Metadata loaded into existing database: {database_path} ({summary})"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, default=Path("Import/NH_Data_Dictionary.pdf"))
    parser.add_argument("--output", type=Path, default=Path("Metadata"))
    parser.add_argument("--no-duckdb", action="store_true", help="Write CSVs only; do not connect to DuckDB")
    parser.add_argument("--database", type=Path, default=Path("Database/Exploration.duckdb"),
                    help="Path to an EXISTING DuckDB file (default: Database/Exploration.duckdb)")
    args = parser.parse_args()

    if not args.pdf.is_file():
        parser.error(f"PDF not found: {args.pdf}. Run from project root or specify --pdf.")
    if not args.output.is_dir():
        parser.error(
            f"Output folder not found: {args.output}. "
            "Run python Setup_Healthcare_Folders.py first or supply --output."
        )
    if not args.no_duckdb and not args.database.is_file():
        parser.error(
            f"Existing database not found: {args.database}. "
            "Use --database with its correct location; no new database will be created."
        )

    datasets, sections, headings, log, stats = collect(args.pdf)
    if not datasets or not sections:
        raise RuntimeError("No dataset listings or column definitions found. Check the PDF edition.")
    associations = associate(datasets, sections, headings)
    columns = []
    for association in associations:
        section_id = association["document_table_number"]
        for position, record in enumerate(sections[section_id], start=1):
            columns.append({
                "table_id": association["table_id"],
                "table_name": association["table_name"],
                "document_table_number": section_id,
                "column_position": position,
                **record,
            })

    write_csv(args.output / "table_mapping.csv", datasets,
              ["table_id", "table_name", "pdc_table_title", "file_name", "description", "source_page"])
    write_csv(args.output / "column_metadata.csv", columns,
              ["table_id", "table_name", "document_table_number", "column_position",
               "column_name", "description", "variable_type", "source_page", "physical_row"])
    write_csv(args.output / "section_mapping.csv", associations,
              ["table_id", "table_name", "file_name", "document_table_number",
               "document_section_title", "mapping_method", "review_status"])

    stats_summary = {
        "source_pdf": str(args.pdf.resolve()),
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "datasets": len(datasets),
        "definition_sections": len(sections),
        "column_records": len(columns),
        "definition_counts": {str(k): len(v) for k, v in sections.items()},
        **dict(stats),
        "review_note": "All dataset-to-section assignments require review; verify columns against actual CSV headers.",
    }
    (args.output / "extraction_summary.json").write_text(
        json.dumps(stats_summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (args.output / "extraction_log.txt").write_text(
        "\n".join(log + ["", "SUMMARY", json.dumps(stats_summary, indent=2, ensure_ascii=False)]) + "\n",
        encoding="utf-8",
    )

    duckdb_message = "DuckDB update skipped (--no-duckdb)." if args.no_duckdb else write_duckdb(args.output, args.database.resolve())
    print(f"PDF: {args.pdf}")
    print(f"Pages: {stats['pages']} | Physical tables: {stats['physical_tables']}")
    print(f"Datasets: {len(datasets)} | Definition sections: {len(sections)} | Column records: {len(columns)}")
    print(f"Output: {args.output.resolve()}")
    print(duckdb_message)
    print("IMPORTANT: Review section_mapping.csv and reconcile column names with CSV headers.")


if __name__ == "__main__":
    main()
