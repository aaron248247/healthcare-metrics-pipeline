"""
Build contracts.json (expected header per dataset) from your local CMS CSVs.

    python build_contracts.py "C:\\Users\\aaron\\DataEngAca\\Healthcare_Metrics_Project\\Data\\Nursing_Home_Raw_CSV"

Writes contracts.json next to this script; it is packaged with the Lambda.
Re-run it when CMS changes a file layout on purpose.
"""
import csv
import json
import sys
from pathlib import Path

from lambda_function import classify

folder = Path(sys.argv[1])
contracts, unknown = {}, []
for p in sorted(folder.glob("*.csv")):
    cls = classify(p.name)
    if cls is None:
        unknown.append(p.name)
        continue
    with p.open(newline="", encoding="utf-8-sig") as fh:
        contracts[cls[0]] = next(csv.reader(fh))

out = Path(__file__).with_name("contracts.json")
out.write_text(json.dumps(contracts, indent=2))
print(f"Wrote {len(contracts)} dataset contracts to {out}")
if unknown:
    print("No pattern for:", unknown)