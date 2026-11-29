
import csv
import re
from pathlib import Path

import pymupdf

PDF_PATH = Path("Import/NH_Data_Dictionary.pdf")
OUTPUT_PATH = Path("table_mapping.csv")

print(PDF_PATH)


def clean_table_name(value):
    """Replace whitespace, hyphens, and dashes with underscores."""
    value = re.sub(r"[\s\-\u2013\u2014]+", "_", value.strip())
    return re.sub(r"_+", "_", value).strip("_")


def clean_filename(value):
    """Repair filenames broken across multiple lines."""
    return re.sub(r"\s+", "", value or "")


def extract_mapping(pdf_path):
    records = []
    seen = set()

    with pymupdf.open(pdf_path) as document:
        print(f"PDF contains {len(document)} pages.")

        for page_number, page in enumerate(document, start=1):
            text = page.get_text("text")

            # Restrict extraction to pages containing the
            # PDC table headers or title.
            if not (
                "PDC Filename" in text
                and "PDC Table Title" in text
            ):
                continue

            print(f"Checking page {page_number}...")

            tables = page.find_tables(strategy="text")

            print(
                f"Page {page_number}: "
                f"{len(tables.tables)} tables detected"
            )

            for table_index, table in enumerate(tables.tables):
                rows = table.extract()

                print(
                    f"  Table {table_index + 1}: "
                    f"{len(rows)} rows"
                )

                # Display first 5 rows for inspection
                for row in rows[:5]:
                    print(repr(row))

                if not rows:
                    continue

                for row in rows:
                    if len(row) < 2:
                        continue

                    title = (row[0] or "").strip()
                    filename = clean_filename(row[1])

                    # Accept only complete CSV filenames.
                    if not filename.lower().endswith(".csv"):
                        continue

                    if not title or title == "PDC Table Title":
                        continue

                    # Avoid accepting description/header text
                    # as filenames.
                    if not re.fullmatch(
                        r"[A-Za-z0-9_.-]+\.csv",
                        filename,
                        flags=re.IGNORECASE,
                    ):
                        continue

                    table_name = clean_table_name(title)
                    key = (table_name, filename)

                    if key in seen:
                        continue

                    seen.add(key)
                    records.append({
                        "Table Name": table_name,
                        "File Name": filename,
                    })

    return records


def main():
    records = extract_mapping(PDF_PATH)

    with OUTPUT_PATH.open(
        "w", encoding="utf-8-sig", newline=""
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=["Table Name", "File Name"],
        )
        writer.writeheader()
        writer.writerows(records)

    print(f"\nExtracted {len(records)} mappings.")
    print(f"Saved to: {OUTPUT_PATH.resolve()}")

    for record in records:
        print(
            f"{record['Table Name']} -> "
            f"{record['File Name']}"
        )


if __name__ == "__main__":
    main()
