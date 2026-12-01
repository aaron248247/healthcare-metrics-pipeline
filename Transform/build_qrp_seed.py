"""Extract SNF QRP measure codes from the CMS data dictionary into a dbt seed CSV."""
import argparse
import csv
import re
from pathlib import Path

import pdfplumber

ROW = re.compile(r"^(S_\d{3}_\d{2}(?:_[A-Z0-9_]+)?):?\s*(.*)$")   # code, then rest of line
SKIP = re.compile(r"^(Nursing Home Data Dictionary|Measure Code on|Description$|Table \d+)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", default=r"..\Import\NH_Data_Dictionary.pdf")
    ap.add_argument("--out", default=r"hc_metrics\seeds\snf_qrp_measure_codes.csv")
    ap.add_argument("--dump", help="write the Table 21 text here for inspection")
    a = ap.parse_args()

    with pdfplumber.open(a.pdf) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)

    # Slice out Table 21: from its column header to the next table's title
    start = text.find("Measure Code on Provider Data")
    if start == -1:
        raise SystemExit("Couldn't find 'Measure Code on Provider Data' - run with --dump on the whole PDF")
    section = text[start:]

    if a.dump:
        Path(a.dump).write_text(section, encoding="utf-8")

        codes, current = {}, None
    for line in section.splitlines():
        line = line.strip()
        if line.startswith("Table ") and "Measure Code" not in line:
            break                               # next table started: Table 23 is over
        if not line or SKIP.match(line):
            continue
        m = ROW.match(line)
        if m:                                   # a new code row
            current = m.group(1)
            codes[current] = m.group(2).strip()
        elif current:                           # wrapped description: append
            prev = codes[current]
            sep = "" if prev.endswith("-") else " "      # "risk-" + "standardized"
            codes[current] = (prev + sep + line).strip()
    codes = {c: d.strip(' "') for c, d in codes.items()}

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["measure_code", "measure_description"])
        for code in sorted(codes):
            w.writerow([code, codes[code]])

    parents = sum(1 for c in codes if re.fullmatch(r"S_\d{3}_\d{2}", c))
    empty = [c for c, d in codes.items() if not d]
    print(f"{len(codes)} codes ({parents} parent measures) -> {out}")
    if empty:
        print("codes with no description:", ", ".join(empty))


if __name__ == "__main__":
    main()