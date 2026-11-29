"""
CMS Nursing Home (Oct 2024) -- initial exploratory data analysis.

Produces, for every dataset in the Data folder:
  * missing values (true blanks AND placeholder tokens such as 'Not Available')
  * duplicates (full-row and on the proposed grain, plus blank-key rows)
  * outliers (IQR fences on numeric measure columns, out-of-range dates)
  * referential-integrity (orphan) checks on the join keys
and writes CSV tables, PNG charts and a Markdown report to an output folder.

Usage (Windows example):
    python nh_eda.py "C:\\Users\\aaron\\DataEngAca\\Healthcare_Metrics_Project\\Data" --out eda_out

Everything is read as text first (dtype=str) so CCNs, ZIPs, tag numbers and
county codes keep their leading zeros; numbers are cast per column afterwards.
"""
from __future__ import annotations

import argparse
import fnmatch
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# --------------------------------------------------------------------------- #
# Configuration (taken from the profiling run)
# --------------------------------------------------------------------------- #
CCN = "CMS Certification Number (CCN)"

DATASETS = {
    # name: (filename glob, proposed grain)
    "Provider_Information": ("NH_ProviderInfo_*.csv", [CCN]),
    "State_US_Averages": ("NH_StateUSAverages_*.csv", ["State or Nation"]),
    "Data_Collection_Intervals": ("NH_DataCollectionIntervals_*.csv", ["Measure Code"]),
    "Inspection_Dates": ("NH_SurveyDates_*.csv", [CCN, "Survey Date", "Type of Survey"]),
    "Fire_Safety_Deficiencies": ("NH_FireSafetyCitations_*.csv",
        [CCN, "Survey Date", "Deficiency Prefix", "Deficiency Tag Number",
         "Standard Deficiency", "Complaint Deficiency"]),
    "Health_Deficiencies": ("NH_HealthCitations_*.csv",
        [CCN, "Survey Date", "Deficiency Prefix", "Deficiency Tag Number",
         "Standard Deficiency", "Complaint Deficiency"]),
    "Citation_Code_Look_up": ("NH_CitationDescriptions_*.csv",
        ["Deficiency Prefix", "Deficiency Tag Number"]),
    "State_Cut_Points": ("NH_HlthInspecCutpointsState_*.csv", ["State"]),
    "Survey_Summary": ("NH_SurveySummary_*.csv", [CCN, "Inspection Cycle"]),
    "MDS_Quality_Measures": ("NH_QualityMsr_MDS_*.csv", [CCN, "Measure Code"]),
    "Claims_Quality_Measures": ("NH_QualityMsr_Claims_*.csv", [CCN, "Measure Code"]),
    "Ownership": ("NH_Ownership_*.csv",
        [CCN, "Owner Name", "Role played by Owner or Manager in Facility"]),
    "Penalties": ("NH_Penalties_*.csv", [CCN, "Penalty Date", "Penalty Type"]),
    "Covid_Vax_Provider": ("NH_CovidVaxProvider_*.csv", [CCN]),
    "Covid_Vax_Averages": ("NH_CovidVaxAverages_*.csv", ["State"]),
    "SNF_QRP_National": ("Skilled_Nursing_Facility_Quality_Reporting_Program_National_Data_*.csv",
        ["Measure Code"]),
    "SNF_QRP_Provider": ("Skilled_Nursing_Facility_Quality_Reporting_Program_Provider_Data_*.csv",
        [CCN, "Measure Code"]),
    "SNF_QRP_Swing_Beds": ("Swing_Bed_SNF_data_*.csv", [CCN, "Measure Code"]),
    "SNF_VBP_Facility": ("FY_2024_SNF_VBP_Facility_Performance.csv", [CCN]),
    "SNF_VBP_Aggregate": ("FY_2024_SNF_VBP_Aggregate_Performance.csv", []),
}

# (child, child cols, parent, parent cols)
RELATIONSHIPS = [
    ("Inspection_Dates", [CCN], "Provider_Information", [CCN]),
    ("Fire_Safety_Deficiencies", [CCN], "Provider_Information", [CCN]),
    ("Health_Deficiencies", [CCN], "Provider_Information", [CCN]),
    ("Survey_Summary", [CCN], "Provider_Information", [CCN]),
    ("MDS_Quality_Measures", [CCN], "Provider_Information", [CCN]),
    ("Claims_Quality_Measures", [CCN], "Provider_Information", [CCN]),
    ("Ownership", [CCN], "Provider_Information", [CCN]),
    ("Penalties", [CCN], "Provider_Information", [CCN]),
    ("Covid_Vax_Provider", [CCN], "Provider_Information", [CCN]),
    ("SNF_QRP_Provider", [CCN], "Provider_Information", [CCN]),
    ("SNF_QRP_Swing_Beds", [CCN], "Provider_Information", [CCN]),
    ("SNF_VBP_Facility", [CCN], "Provider_Information", [CCN]),
    ("Health_Deficiencies", ["Deficiency Prefix", "Deficiency Tag Number"],
        "Citation_Code_Look_up", ["Deficiency Prefix", "Deficiency Tag Number"]),
    ("Fire_Safety_Deficiencies", ["Deficiency Prefix", "Deficiency Tag Number"],
        "Citation_Code_Look_up", ["Deficiency Prefix", "Deficiency Tag Number"]),
    ("Health_Deficiencies", [CCN, "Survey Date"], "Inspection_Dates", [CCN, "Survey Date"]),
    ("Fire_Safety_Deficiencies", [CCN, "Survey Date"], "Inspection_Dates", [CCN, "Survey Date"]),
    ("Penalties", [CCN, "Penalty Date"], "Inspection_Dates", [CCN, "Survey Date"]),
    ("MDS_Quality_Measures", ["Measure Code"], "Data_Collection_Intervals", ["Measure Code"]),
    ("Claims_Quality_Measures", ["Measure Code"], "Data_Collection_Intervals", ["Measure Code"]),
    ("Provider_Information", ["State"], "State_US_Averages", ["State or Nation"]),
    ("Provider_Information", ["State"], "State_Cut_Points", ["State"]),
    ("Provider_Information", ["State"], "Covid_Vax_Averages", ["State"]),
]

PLACEHOLDERS = {"not available", "n/a", "na", "none", "null", "-", "--", ".",
                "not applicable", "unknown", "to be added after the end of fy 2024"}

# Columns that look numeric but are identifiers/codes -> never outlier-tested.
ID_LIKE = re.compile(
    r"(ccn|certification number|zip|telephone|phone|county code|tag number|fips|"
    r"footnote|latitude|longitude|location|measure code|cycle|year|quarter|"
    r"rating cycle|processing date|^state)", re.I)

MIN_DATE, MAX_DATE = pd.Timestamp("1990-01-01"), pd.Timestamp("2024-12-31")

# Chart styling (single-series charts use one hue; text stays in text inks)
BLUE, GRAY, INK, INK2 = "#257de0", "#c9c9c9", "#191919", "#666666"
plt.rcParams.update({
    "figure.dpi": 120, "savefig.bbox": "tight", "font.size": 9,
    "axes.edgecolor": GRAY, "axes.labelcolor": INK2, "xtick.color": INK2,
    "ytick.color": INK2, "axes.titlecolor": INK, "axes.titlesize": 11,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": "#ececec", "grid.linewidth": 0.6,
    "axes.axisbelow": True,
})


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #
def find_file(folder: Path, pattern: str) -> Path | None:
    hits = sorted(p for p in folder.iterdir() if fnmatch.fnmatch(p.name, pattern))
    return hits[-1] if hits else None


def load_all(folder: Path) -> dict[str, pd.DataFrame]:
    frames = {}
    for name, (pattern, _) in DATASETS.items():
        path = find_file(folder, pattern)
        if path is None:
            print(f"  [skip] {name}: no file matching {pattern}")
            continue
        df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8",
                         encoding_errors="replace", low_memory=False)
        df.columns = [c.strip() for c in df.columns]
        df = df.apply(lambda s: s.str.strip())
        frames[name] = df
        print(f"  [load] {name:<28} {len(df):>9,} rows  {df.shape[1]:>3} cols  <- {path.name}")
    return frames


# --------------------------------------------------------------------------- #
# Missing values
# --------------------------------------------------------------------------- #
def missing_profile(name: str, df: pd.DataFrame) -> pd.DataFrame:
    n = len(df)
    rows = []
    for col in df.columns:
        s = df[col]
        blank = int((s == "").sum())
        placeholder = int(s.str.lower().isin(PLACEHOLDERS).sum())
        total = blank + placeholder
        rows.append({
            "dataset": name, "column": col, "rows": n,
            "blank": blank, "placeholder": placeholder, "missing_total": total,
            "missing_pct": round(100 * total / n, 2) if n else 0.0,
        })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Duplicates
# --------------------------------------------------------------------------- #
def duplicate_profile(name: str, df: pd.DataFrame, grain: list[str]):
    full_dupes = int(df.duplicated(keep="first").sum())
    rec = {"dataset": name, "rows": len(df), "full_row_duplicates": full_dupes,
           "grain": " + ".join(grain) if grain else "(none)",
           "grain_dup_groups": None, "grain_dup_rows": None, "blank_key_rows": None}
    examples = pd.DataFrame()
    present = [g for g in grain if g in df.columns]
    if grain and len(present) == len(grain):
        blank_key = (df[grain] == "").any(axis=1)
        rec["blank_key_rows"] = int(blank_key.sum())
        keyed = df[~blank_key]
        dup_mask = keyed.duplicated(subset=grain, keep=False)
        rec["grain_dup_rows"] = int(dup_mask.sum())
        rec["grain_dup_groups"] = int(keyed[dup_mask].groupby(grain).ngroups) if dup_mask.any() else 0
        if dup_mask.any():
            examples = keyed[dup_mask].sort_values(grain).head(20).assign(dataset=name)
    elif grain:
        rec["grain"] += f"  [missing cols: {set(grain) - set(present)}]"
    return rec, examples


# --------------------------------------------------------------------------- #
# Outliers
# --------------------------------------------------------------------------- #
def to_number(s: pd.Series) -> pd.Series:
    cleaned = s.str.replace(r"[$,%]", "", regex=True)
    cleaned = cleaned.where(~cleaned.str.lower().isin(PLACEHOLDERS | {""}))
    return pd.to_numeric(cleaned, errors="coerce")


def numeric_columns(df: pd.DataFrame, min_parse=0.95) -> dict[str, pd.Series]:
    out = {}
    for col in df.columns:
        if ID_LIKE.search(col) or "date" in col.lower():
            continue
        s = df[col]
        nonmissing = s[(s != "") & ~s.str.lower().isin(PLACEHOLDERS)]
        if len(nonmissing) < 10:
            continue
        num = to_number(s)
        if num.notna().sum() / len(nonmissing) >= min_parse and num.nunique() > 2:
            out[col] = num
    return out


def fence_basis(v: pd.Series) -> tuple[pd.Series, bool]:
    """Zero-inflated measures (e.g. fines: most facilities have none) get their
    IQR fences from the non-zero values, otherwise every non-zero is 'an outlier'."""
    zero_inflated = (v == 0).mean() > 0.5 and (v > 0).sum() >= 10
    return (v[v > 0] if zero_inflated else v), zero_inflated


def outlier_profile(name: str, df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for col, x in numeric_columns(df).items():
        v = x.dropna()
        basis, zi = fence_basis(v)
        q1, q3 = basis.quantile([0.25, 0.75])
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        lo3, hi3 = q1 - 3 * iqr, q3 + 3 * iqr
        n_out = int(((v < lo) | (v > hi)).sum())
        n_ext = int(((v < lo3) | (v > hi3)).sum())
        rows.append({
            "dataset": name, "column": col, "n": len(v),
            "min": v.min(), "p25": q1, "median": v.median(), "p75": q3, "max": v.max(),
            "mean": round(v.mean(), 4), "std": round(v.std(), 4),
            "skew": round(v.skew(), 2) if len(v) > 2 else np.nan,
            "negatives": int((v < 0).sum()),
            "zero_pct": round(100 * (v == 0).mean(), 2), "fences_on_nonzero": zi,
            "iqr_low": lo, "iqr_high": hi,
            "outliers_1.5iqr": n_out, "outlier_pct": round(100 * n_out / len(v), 2),
            "extreme_3iqr": n_ext,
        })
    return pd.DataFrame(rows)


def date_profile(name: str, df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for col in df.columns:
        if "date" not in col.lower() or "range" in col.lower():
            continue
        raw = df[col]
        present = raw[(raw != "") & ~raw.str.lower().isin(PLACEHOLDERS)]
        d = pd.to_datetime(present, errors="coerce")
        rows.append({
            "dataset": name, "column": col, "non_missing": len(present),
            "unparseable": int(d.isna().sum()),
            "min": d.min(), "max": d.max(),
            "before_1990": int((d < MIN_DATE).sum()),
            "after_snapshot": int((d > MAX_DATE).sum()),
        })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Relationships
# --------------------------------------------------------------------------- #
def norm_key(df: pd.DataFrame, cols: list[str]) -> pd.Series:
    parts = []
    for c in cols:
        s = df[c]
        if "date" in c.lower():
            s = pd.to_datetime(s, errors="coerce").dt.strftime("%Y-%m-%d").fillna("")
        parts.append(s.str.upper())
    return parts[0] if len(parts) == 1 else pd.Series(list(zip(*parts)), index=df.index)


def relationship_profile(frames):
    rows, examples = [], []
    for child, ccols, parent, pcols in RELATIONSHIPS:
        if child not in frames or parent not in frames:
            continue
        c, p = frames[child], frames[parent]
        if not set(ccols) <= set(c.columns) or not set(pcols) <= set(p.columns):
            continue
        ck, pk = norm_key(c, ccols), set(norm_key(p, pcols))
        orphan = ~ck.isin(pk)
        rows.append({
            "child": child, "child_key": " + ".join(ccols),
            "parent": parent, "parent_key": " + ".join(pcols),
            "child_rows": len(c), "orphan_rows": int(orphan.sum()),
            "orphan_pct": round(100 * orphan.mean(), 2),
            "orphan_keys": int(ck[orphan].nunique()),
            "examples": " | ".join(map(str, ck[orphan].drop_duplicates().head(5))),
        })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Charts
# --------------------------------------------------------------------------- #
def chart_missing_hist(miss: pd.DataFrame, fig_dir: Path):
    """Histogram: how many columns fall in each missing-% bucket."""
    fig, ax = plt.subplots(figsize=(7, 3.6))
    bins = [0, 0.001, 1, 5, 10, 25, 50, 75, 99.999, 100]
    labels = ["0%", "<1%", "1–5%", "5–10%", "10–25%", "25–50%", "50–75%", "75–<100%", "100%"]
    counts = pd.cut(miss["missing_pct"], bins=bins, labels=labels,
                    include_lowest=True, right=False).value_counts().reindex(labels, fill_value=0)
    counts.iloc[-1] = int((miss["missing_pct"] >= 100).sum())
    counts.iloc[0] = int((miss["missing_pct"] == 0).sum())
    ax.bar(labels, counts.values, color=BLUE, width=0.7, edgecolor="white", linewidth=2)
    for i, v in enumerate(counts.values):
        if v:
            ax.text(i, v, f"{v}", ha="center", va="bottom", color=INK2, fontsize=8)
    ax.set_title("Columns by share of missing values (all datasets)", loc="left")
    ax.set_ylabel("Number of columns")
    ax.set_xlabel("Missing % (blank + placeholder)")
    ax.grid(axis="x", visible=False)
    fig.savefig(fig_dir / "01_missing_histogram.png"); plt.close(fig)


def chart_missing_by_dataset(miss: pd.DataFrame, fig_dir: Path):
    """Overall cell-level missing % per dataset."""
    g = miss.groupby("dataset").agg(missing=("missing_total", "sum"), rows=("rows", "first"),
                                    cols=("column", "count"))
    g["pct"] = 100 * g["missing"] / (g["rows"] * g["cols"])
    g = g.sort_values("pct")
    fig, ax = plt.subplots(figsize=(7, 0.3 * len(g) + 1))
    ax.barh(g.index, g["pct"], color=BLUE, height=0.65, edgecolor="white", linewidth=2)
    for i, v in enumerate(g["pct"]):
        ax.text(v, i, f" {v:.1f}%", va="center", color=INK2, fontsize=8)
    ax.set_title("Share of missing cells by dataset", loc="left")
    ax.set_xlabel("Missing cells (%)")
    ax.grid(axis="y", visible=False)
    fig.savefig(fig_dir / "02_missing_by_dataset.png"); plt.close(fig)


def chart_top_missing_columns(miss: pd.DataFrame, fig_dir: Path, top=25):
    """Top columns by missing %, split into blank vs placeholder."""
    m = miss[miss["missing_total"] > 0].copy()
    m["label"] = m["dataset"] + " · " + m["column"].str.slice(0, 55)
    m = m.sort_values("missing_pct").tail(top)
    blank_pct = 100 * m["blank"] / m["rows"]
    ph_pct = 100 * m["placeholder"] / m["rows"]
    fig, ax = plt.subplots(figsize=(9, 0.3 * len(m) + 1.2))
    ax.barh(m["label"], blank_pct, color=BLUE, height=0.65, label="Blank",
            edgecolor="white", linewidth=1)
    ax.barh(m["label"], ph_pct, left=blank_pct, color="#f47230", height=0.65,
            label="Placeholder text", edgecolor="white", linewidth=1)
    ax.set_title(f"Top {len(m)} columns by missing %", loc="left")
    ax.set_xlabel("Rows missing (%)")
    ax.set_xlim(0, 105)
    ax.legend(frameon=False, loc="lower right", labelcolor=INK2)
    ax.grid(axis="y", visible=False)
    ax.tick_params(axis="y", labelsize=7)
    fig.savefig(fig_dir / "03_top_missing_columns.png"); plt.close(fig)


def chart_duplicates(dups: pd.DataFrame, fig_dir: Path):
    d = dups.fillna(0)
    d = d[(d["full_row_duplicates"] > 0) | (d["grain_dup_rows"] > 0) | (d["blank_key_rows"] > 0)]
    if d.empty:
        return
    d = d.set_index("dataset")[["full_row_duplicates", "grain_dup_rows", "blank_key_rows"]]
    fig, ax = plt.subplots(figsize=(7, 0.55 * len(d) + 1.2))
    y = np.arange(len(d)); h = 0.26
    colors = [BLUE, "#f47230", "#00b894"]
    names = ["Full-row duplicates", "Rows sharing a grain key", "Rows with a blank key"]
    for i, (col, c, nm) in enumerate(zip(d.columns, colors, names)):
        ax.barh(y + (i - 1) * h, d[col], height=h - 0.03, color=c, label=nm)
        for yy, v in zip(y + (i - 1) * h, d[col]):
            if v:
                ax.text(v, yy, f" {int(v):,}", va="center", fontsize=7, color=INK2)
    ax.set_yticks(y, d.index)
    ax.set_title("Duplicate and blank-key rows", loc="left")
    ax.set_xlabel("Rows")
    ax.legend(frameon=False, labelcolor=INK2, loc="lower right")
    ax.grid(axis="y", visible=False)
    fig.savefig(fig_dir / "04_duplicates.png"); plt.close(fig)


def chart_orphans(rel: pd.DataFrame, fig_dir: Path):
    r = rel.copy()
    r["label"] = r["child"] + " → " + r["parent"] + " (" + r["child_key"].str.replace(CCN, "CCN") + ")"
    r = r.sort_values("orphan_pct")
    fig, ax = plt.subplots(figsize=(9, 0.28 * len(r) + 1.2))
    colors = [BLUE if v > 0 else GRAY for v in r["orphan_pct"]]
    ax.barh(r["label"], r["orphan_pct"], color=colors, height=0.65)
    for i, v in enumerate(r["orphan_pct"]):
        ax.text(v, i, f" {v:.2f}%", va="center", fontsize=7, color=INK2)
    ax.set_title("Orphan rows per relationship (child key with no parent)", loc="left")
    ax.set_xlabel("Child rows without a match (%)")
    ax.set_xlim(0, 110)
    ax.tick_params(axis="y", labelsize=7)
    ax.grid(axis="y", visible=False)
    fig.savefig(fig_dir / "05_orphans.png"); plt.close(fig)


KEY_METRICS = [  # (dataset, substring of column name) -- matched case-insensitively
    ("Provider_Information", "number of certified beds"),
    ("Provider_Information", "average number of residents per day"),
    ("Provider_Information", "reported total nurse staffing hours per resident per day"),
    ("Provider_Information", "total nursing staff turnover"),
    ("Provider_Information", "total weighted health survey score"),
    ("Provider_Information", "total amount of fines in dollars"),
    ("Penalties", "fine amount"),
    ("MDS_Quality_Measures", "four quarter average score"),
    ("Claims_Quality_Measures", "adjusted score"),
]


def chart_outlier_metrics(frames, fig_dir: Path):
    picked = []
    for ds, needle in KEY_METRICS:
        if ds not in frames:
            continue
        cols = [c for c in frames[ds].columns if needle in c.lower()]
        if cols:
            x = to_number(frames[ds][cols[0]]).dropna()
            if len(x) > 10:
                picked.append((ds, cols[0], x))
    if not picked:
        return
    n = len(picked); ncols = 3; nrows = int(np.ceil(n / ncols))
    fig, axes = plt.subplots(nrows, ncols, figsize=(11, 3.1 * nrows))
    axes = np.atleast_1d(axes).ravel()
    for ax, (ds, col, x) in zip(axes, picked):
        basis, _ = fence_basis(x)
        q1, q3 = basis.quantile([.25, .75]); hi = q3 + 1.5 * (q3 - q1); lo = q1 - 1.5 * (q3 - q1)
        skewed = x.min() >= 0 and x.skew() > 3
        data = np.log10(x + 1) if skewed else x
        ax.hist(data, bins=50, color=BLUE, edgecolor="white", linewidth=0.4)
        for fence in (lo, hi):
            f = np.log10(max(fence, 0) + 1) if skewed else fence
            if data.min() <= f <= data.max():
                ax.axvline(f, color="#ec4647", linewidth=1.2, linestyle="--")
        n_out = int(((basis < lo) | (basis > hi)).sum())
        ax.set_title(f"{col[:48]}", loc="left", fontsize=9)
        ax.set_xlabel(("log10(value + 1)" if skewed else "value") + f"   ·  {ds}", fontsize=7)
        ax.text(0.98, 0.95, f"{n_out:,} beyond 1.5×IQR\n({100*n_out/len(x):.1f}%)",
                transform=ax.transAxes, ha="right", va="top", fontsize=7, color=INK2)
    for ax in axes[n:]:
        ax.axis("off")
    fig.suptitle("Key metric distributions (dashed red = 1.5×IQR fences)", x=0.01,
                 ha="left", color=INK, fontsize=11)
    fig.tight_layout()
    fig.savefig(fig_dir / "06_outlier_distributions.png"); plt.close(fig)


# --------------------------------------------------------------------------- #
# Report
# --------------------------------------------------------------------------- #
def md_table(df: pd.DataFrame, max_rows=30) -> str:
    if df.empty:
        return "_none_\n"
    df = df.head(max_rows).copy()
    for c in df.columns:
        if pd.api.types.is_float_dtype(df[c]):
            df[c] = df[c].map(lambda v: "" if pd.isna(v) else f"{v:,.4g}")
    head = "| " + " | ".join(map(str, df.columns)) + " |"
    sep = "| " + " | ".join("---" for _ in df.columns) + " |"
    body = "\n".join("| " + " | ".join(str(v).replace("|", "/") for v in r) + " |"
                     for r in df.itertuples(index=False))
    return f"{head}\n{sep}\n{body}\n"


def write_report(out: Path, frames, miss, dups, outl, dates, rel):
    inv = pd.DataFrame([{"dataset": k, "rows": len(v), "cols": v.shape[1]} for k, v in frames.items()])
    fully_blank = miss[miss["missing_pct"] >= 100][["dataset", "column", "blank", "placeholder"]]
    top_miss = miss[miss["missing_total"] > 0].sort_values("missing_pct", ascending=False)[
        ["dataset", "column", "blank", "placeholder", "missing_pct"]]
    top_out = outl.sort_values("outlier_pct", ascending=False)[
        ["dataset", "column", "n", "median", "p75", "max", "skew", "negatives",
         "outliers_1.5iqr", "outlier_pct", "extreme_3iqr"]]
    bad_dates = dates[(dates["unparseable"] > 0) | (dates["before_1990"] > 0) | (dates["after_snapshot"] > 0)]
    lines = [
        "# CMS Nursing Home data — initial EDA report", "",
        "## 1. Inventory", md_table(inv, 50),
        "## 2. Missing values",
        "Blank = empty string; placeholder = text such as 'Not Available'. "
        "Both should become NULL in the warehouse, with a reason flag kept for placeholders.", "",
        "![](figures/01_missing_histogram.png)", "", "![](figures/02_missing_by_dataset.png)", "",
        "![](figures/03_top_missing_columns.png)", "",
        f"### Columns that are 100% missing ({len(fully_blank)}) — drop candidates",
        md_table(fully_blank, 60),
        "### Top 30 columns by missing %", md_table(top_miss, 30),
        "## 3. Duplicates", "![](figures/04_duplicates.png)", "", md_table(dups, 50),
        "## 4. Outliers",
        "IQR fences on numeric measure columns (identifiers, codes and footnotes excluded). "
        "Outliers are flagged, not removed — many are real (large facilities, big fines).", "",
        "![](figures/06_outlier_distributions.png)", "",
        "### Top 30 columns by outlier share", md_table(top_out, 30),
        "### Date columns with parse or range problems", md_table(bad_dates, 30),
        "## 5. Relationships (orphans)", "![](figures/05_orphans.png)", "",
        md_table(rel, 50),
    ]
    (out / "EDA_report.md").write_text("\n".join(lines), encoding="utf-8")


# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    project_root = Path(__file__).resolve().parent.parent   # ...\Healthcare_Metrics_Project
    ap.add_argument("data_dir", type=Path, nargs="?", default=project_root / "Data")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "eda_out")
    a = ap.parse_args()
    out, fig_dir = a.out, a.out / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    print("Loading ...")
    frames = load_all(a.data_dir)

    print("Profiling ...")
    miss = pd.concat([missing_profile(k, v) for k, v in frames.items()], ignore_index=True)
    dup_recs, dup_ex = [], []
    for k, v in frames.items():
        rec, ex = duplicate_profile(k, v, DATASETS[k][1])
        dup_recs.append(rec); dup_ex.append(ex)
    dups = pd.DataFrame(dup_recs)
    dup_examples = pd.concat([e for e in dup_ex if not e.empty], ignore_index=True) if any(
        not e.empty for e in dup_ex) else pd.DataFrame()
    outl = pd.concat([outlier_profile(k, v) for k, v in frames.items()], ignore_index=True)
    dates = pd.concat([date_profile(k, v) for k, v in frames.items()], ignore_index=True)
    rel = relationship_profile(frames)

    miss.to_csv(out / "missing_values.csv", index=False)
    dups.to_csv(out / "duplicates.csv", index=False)
    dup_examples.to_csv(out / "duplicate_examples.csv", index=False)
    outl.to_csv(out / "outliers.csv", index=False)
    dates.to_csv(out / "date_checks.csv", index=False)
    rel.to_csv(out / "relationships.csv", index=False)

    print("Charting ...")
    chart_missing_hist(miss, fig_dir)
    chart_missing_by_dataset(miss, fig_dir)
    chart_top_missing_columns(miss, fig_dir)
    chart_duplicates(dups, fig_dir)
    chart_orphans(rel, fig_dir)
    chart_outlier_metrics(frames, fig_dir)

    write_report(out, frames, miss, dups, outl, dates, rel)
    print(f"Done -> {out.resolve()}  (EDA_report.md, *.csv, figures/*.png)")


if __name__ == "__main__":
    main()
