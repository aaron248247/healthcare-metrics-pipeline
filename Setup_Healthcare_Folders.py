"""Extract the CMS Nursing Home Data Dictionary into CSV and optional DuckDB.

Install: pip install pymupdf duckdb
Run from project root: python CMS_Nursing_Home_Metadata_Extractor.py
Or: python CMS_Nursing_Home_Metadata_Extractor.py --pdf Import/NH_Data_Dictionary.pdf --output Metadata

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