"""Nursing Home Staffing & Facility Metrics dashboard.

Reads the dbt METRICS layer in HC_METRICS. Runs unchanged in two places:
  * Streamlit in Snowflake: uses the app's active Snowpark session.
  * Locally: `streamlit run streamlit_app.py` with a [connections.snowflake]
    block in .streamlit/secrets.toml (never committed).
"""
import altair as alt
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Nursing Home Metrics", layout="wide")

SCHEMA = "HC_METRICS.METRICS"

# Colors (validated reference palette): first three categorical slots,
# one sequential blue, and a blue <-> red diverging pair with a gray midpoint.
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
GRAY = "#8a8a8a"
DIVERGING = ["#ec4647", "#efefef", "#257de0"]  # worse -> neutral -> better

# US Census regions; DC is in the South, territories get their own group.
_CENSUS = {
    "Northeast": "CT ME MA NH RI VT NJ NY PA",
    "Midwest": "IL IN MI OH WI IA KS MN MO NE ND SD",
    "South": "DE DC FL GA MD NC SC VA WV AL KY MS TN AR LA OK TX",
    "West": "AZ CO ID MT NV NM UT WY AK CA HI OR WA",
    "Territories": "PR GU VI MP AS",
}
REGION = {st_: region for region, codes in _CENSUS.items() for st_ in codes.split()}
REGION_ORDER = list(_CENSUS)
TOP_N = 10


# ---------------------------------------------------------------- data access
def _session():
    try:
        from snowflake.snowpark.context import get_active_session
        return get_active_session()
    except Exception:
        return st.connection("snowflake").session()


@st.cache_data(ttl=3600, show_spinner="Loading metrics...")
def load(table: str) -> pd.DataFrame:
    df = _session().sql(f"select * from {SCHEMA}.{table}").to_pandas()
    df.columns = [c.lower() for c in df.columns]
    # Snowflake NUMBER columns can arrive as Decimal objects; make them floats.
    for c in df.columns:
        if df[c].dtype == object:
            conv = pd.to_numeric(df[c], errors="coerce")
            if conv.notna().sum() == df[c].notna().sum() and df[c].notna().any():
                df[c] = conv.astype(float)
    return df


def wavg(df: pd.DataFrame, value: str, weight: str) -> float:
    """Weighted average that ignores rows missing either value or weight."""
    m = df[value].notna() & df[weight].notna()
    w = df.loc[m, weight].sum()
    return float((df.loc[m, value] * df.loc[m, weight]).sum() / w) if w else float("nan")


def fmt(x, pattern="{:,.2f}"):
    return "n/a" if pd.isna(x) else pattern.format(x)


fac = load("MET_FACILITY_SNAPSHOT")
state_all = load("MET_STATE_SNAPSHOT")
rankings = load("MET_FACILITY_RANKINGS")
bands = load("MET_STAFFING_VS_OCCUPANCY")
corrs = load("MET_CORRELATIONS")
for _df in (fac, state_all):
    _df["region"] = _df["state"].map(REGION).fillna("Territories")

# ---------------------------------------------------------------- filters
st.sidebar.title("Filters")
snapshots = sorted(fac["snapshot"].dropna().unique(), reverse=True)
snap = st.sidebar.selectbox("CMS release (snapshot)", snapshots)
sel_regions = st.sidebar.multiselect("Regions", REGION_ORDER, help="Leave empty for all regions")
state_opts = sorted(fac.loc[fac["region"].isin(sel_regions or REGION_ORDER), "state"].dropna().unique())
sel_states = st.sidebar.multiselect("States", state_opts, help="Leave empty for all states in view")
show_all = st.sidebar.toggle(
    "Show every state in state charts", value=False,
    help=f"Off: state charts show the highest and lowest {TOP_N} states only",
)
sel_owner = st.sidebar.multiselect(
    "Ownership type", sorted(fac["ownership_type"].dropna().unique()),
    help="Applies to headline numbers and facility-level charts",
)
st.sidebar.caption(
    "State charts come from the dbt state rollup and include all ownership types. "
    "Staffing and turnover are weighted by residents, readmissions by Medicare stays."
)

f = fac[fac["snapshot"] == snap]
if sel_regions:
    f = f[f["region"].isin(sel_regions)]
if sel_states:
    f = f[f["state"].isin(sel_states)]
if sel_owner:
    f = f[f["ownership_type"].isin(sel_owner)]

s = state_all[(state_all["snapshot"] == snap) & (state_all["state"] != "US TOTAL")]
if sel_regions:
    s = s[s["region"].isin(sel_regions)]
if sel_states:
    s = s[s["state"].isin(sel_states)]
us = state_all[(state_all["snapshot"] == snap) & (state_all["state"] == "US TOTAL")]

# ---------------------------------------------------------------- header + KPIs
st.title("Nursing Home Staffing & Facility Metrics")
st.caption(f"CMS Nursing Home Care Compare, release {snap} · {len(f):,} facilities in view")

beds_ok = f["certified_beds"] > 0
occupancy = f.loc[beds_ok, "avg_residents_per_day"].sum() / f.loc[beds_ok, "certified_beds"].sum() \
    if beds_ok.any() else float("nan")

k = st.columns(6)
k[0].metric("Facilities", f"{len(f):,}")
k[1].metric("Residents per day", fmt(f["avg_residents_per_day"].sum(), "{:,.0f}"))
k[2].metric("Occupancy", fmt(occupancy, "{:.1%}"))
k[3].metric("Nurse hours / resident / day", fmt(wavg(f, "total_nurse_hprd", "avg_residents_per_day")))
k[4].metric("30-day readmission", fmt(wavg(f, "readmission_rate_pct", "medicare_stays"), "{:.1f}%"))
k[5].metric("Nursing turnover", fmt(wavg(f, "total_nurse_turnover_pct", "avg_residents_per_day"), "{:.1f}%"))

tabs = st.tabs(["Regions", "Staffing", "Facilities", "Quality", "State heatmap", "Trends", "Data coverage"])

def states_for(metric: str) -> pd.DataFrame:
    """Highest and lowest TOP_N states on a metric, or all states when asked (or when few)."""
    d = s.dropna(subset=[metric]).sort_values(metric, ascending=False)
    if show_all or len(d) <= 2 * TOP_N:
        return d
    return pd.concat([d.head(TOP_N), d.tail(TOP_N)])


def state_height(d: pd.DataFrame) -> int:
    return max(220, 24 * len(d))


def view_note(d: pd.DataFrame) -> None:
    if len(d) < len(s):
        st.caption(f"Highest and lowest {TOP_N} of {len(s)} states. "
                   "Turn on 'Show every state' in the sidebar for the full list.")



# ================================================================ Regions
with tabs[0]:
    st.subheader("Regional overview")
    st.caption("US Census regions, computed from the facilities in view (all filters apply). "
               "Dashed line: all facilities in view.")
    g = f.groupby("region")
    reg = pd.DataFrame({
        "facilities": g.size(),
        "occupancy_rate": g.apply(lambda x: x.loc[x["certified_beds"] > 0, "avg_residents_per_day"].sum()
                                  / x.loc[x["certified_beds"] > 0, "certified_beds"].sum()),
        "total_nurse_hprd": g.apply(lambda x: wavg(x, "total_nurse_hprd", "avg_residents_per_day")),
        "rn_hprd": g.apply(lambda x: wavg(x, "rn_hprd", "avg_residents_per_day")),
        "readmission_rate_pct": g.apply(lambda x: wavg(x, "readmission_rate_pct", "medicare_stays")),
        "total_nurse_turnover_pct": g.apply(lambda x: wavg(x, "total_nurse_turnover_pct", "avg_residents_per_day")),
    }).reset_index()
    overall = {
        "occupancy_rate": occupancy,
        "total_nurse_hprd": wavg(f, "total_nurse_hprd", "avg_residents_per_day"),
        "rn_hprd": wavg(f, "rn_hprd", "avg_residents_per_day"),
        "readmission_rate_pct": wavg(f, "readmission_rate_pct", "medicare_stays"),
        "total_nurse_turnover_pct": wavg(f, "total_nurse_turnover_pct", "avg_residents_per_day"),
    }

    def region_chart(col, title, fmt_, zero=True):
        bars = alt.Chart(reg).mark_bar(color=BLUE, cornerRadiusEnd=2).encode(
            y=alt.Y("region:N", sort=REGION_ORDER, title=None),
            x=alt.X(f"{col}:Q", title=title, scale=alt.Scale(zero=zero),
                    axis=alt.Axis(format="%") if fmt_ == ".1%" else alt.Axis()),
            tooltip=["region", alt.Tooltip("facilities:Q", format=","), alt.Tooltip(f"{col}:Q", format=fmt_)],
        )
        if zero is False:
            bars = alt.Chart(reg).mark_circle(color=BLUE, size=110, opacity=1).encode(
                y=alt.Y("region:N", sort=REGION_ORDER, title=None),
                x=alt.X(f"{col}:Q", title=title, scale=alt.Scale(zero=False, padding=12)),
                tooltip=["region", alt.Tooltip("facilities:Q", format=","), alt.Tooltip(f"{col}:Q", format=fmt_)],
            )
        ref = alt.Chart(pd.DataFrame({"x": [overall[col]]})).mark_rule(
            color=GRAY, strokeDash=[4, 4]).encode(x="x:Q")
        return (bars + ref).properties(height=180)

    r1, r2 = st.columns(2)
    r1.altair_chart(region_chart("total_nurse_hprd", "Nurse hours per resident per day", ".2f"),
                    use_container_width=True)
    r2.altair_chart(region_chart("occupancy_rate", "Occupancy", ".1%"), use_container_width=True)
    r3, r4 = st.columns(2)
    r3.altair_chart(region_chart("readmission_rate_pct", "30-day readmission rate (%)", ".2f", zero=False),
                    use_container_width=True)
    r4.altair_chart(region_chart("total_nurse_turnover_pct", "Nursing staff turnover (%)", ".1f"),
                    use_container_width=True)
    st.caption("Readmission rates differ by fractions of a point, so that chart uses dots on a "
               "zoomed axis instead of bars from zero.")

# ================================================================ Staffing
with tabs[1]:
    st.subheader("Nurse-to-resident ratio by state")
    st.caption("Hours per resident per day (HPRD), split by staff type. Sorted by total.")
    sm = states_for("total_nurse_hprd")
    mix = sm.melt(
        id_vars=["state", "total_nurse_hprd"],
        value_vars=["rn_hprd", "lpn_hprd", "aide_hprd"],
        var_name="staff_type", value_name="hprd",
    )
    mix["stack_order"] = mix["staff_type"].map({"rn_hprd": 0, "lpn_hprd": 1, "aide_hprd": 2})
    mix["staff_type"] = mix["staff_type"].map(
        {"rn_hprd": "RN", "lpn_hprd": "LPN", "aide_hprd": "Nurse aide"}
    )
    st.altair_chart(
        alt.Chart(mix).mark_bar(cornerRadiusEnd=2).encode(
            y=alt.Y("state:N", sort=alt.EncodingSortField("total_nurse_hprd", order="descending"), title=None, axis=alt.Axis(labelOverlap=False)),
            x=alt.X("sum(hprd):Q", title="Hours per resident per day"),
            color=alt.Color("staff_type:N", title="Staff type",
                            scale=alt.Scale(domain=["RN", "LPN", "Nurse aide"], range=[BLUE, ORANGE, AQUA])),
            order=alt.Order("stack_order:Q"),
            tooltip=["state", "staff_type", alt.Tooltip("hprd:Q", format=".2f"),
                     alt.Tooltip("total_nurse_hprd:Q", title="Total HPRD", format=".2f")],
        ).properties(height=state_height(sm)),
        use_container_width=True,
    )
    view_note(sm)

    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Staffing vs resident acuity")
        st.caption("Reported ÷ case-mix-expected nurse hours. Below 1.0 = fewer hours than acuity calls for.")
        sa = states_for("staffing_to_acuity_ratio")
        base = alt.Chart(sa).encode(
            y=alt.Y("state:N", sort="-x", title=None, axis=alt.Axis(labelOverlap=False)),
        )
        bars = base.mark_circle(color=BLUE, size=90, opacity=1).encode(
            x=alt.X("staffing_to_acuity_ratio:Q", title="Staffing-to-acuity ratio",
                    scale=alt.Scale(zero=False)),
            tooltip=["state", alt.Tooltip("staffing_to_acuity_ratio:Q", format=".3f")],
        )
        rule = alt.Chart(pd.DataFrame({"x": [1.0]})).mark_rule(color=GRAY, strokeDash=[4, 4]).encode(x="x:Q")
        st.altair_chart((bars + rule).properties(height=state_height(sa)), use_container_width=True)
        view_note(sa)
    with c2:
        st.subheader("Nursing staff turnover by state")
        st.caption("Share of nursing staff who left in the year, weighted by residents.")
        stn = states_for("total_nurse_turnover_pct")
        st.altair_chart(
            alt.Chart(stn).mark_bar(color=BLUE, cornerRadiusEnd=2).encode(
                y=alt.Y("state:N", sort="-x", title=None, axis=alt.Axis(labelOverlap=False)),
                x=alt.X("total_nurse_turnover_pct:Q", title="Total nursing turnover (%)"),
                tooltip=["state",
                         alt.Tooltip("total_nurse_turnover_pct:Q", title="Total turnover %", format=".1f"),
                         alt.Tooltip("rn_turnover_pct:Q", title="RN turnover %", format=".1f"),
                         alt.Tooltip("administrators_left:Q", title="Administrators who left", format=",.0f")],
            ).properties(height=state_height(stn)),
            use_container_width=True,
        )
        view_note(stn)

    c3, c4 = st.columns(2)
    with c3:
        st.subheader("Distribution of facility staffing")
        hist = f.dropna(subset=["total_nurse_hprd"])
        hist = hist[hist["total_nurse_hprd"] < 10]  # a handful of reporting outliers
        median = hist["total_nurse_hprd"].median()
        h = alt.Chart(hist).mark_bar(color=BLUE).encode(
            x=alt.X("total_nurse_hprd:Q", bin=alt.Bin(step=0.25), title="Total nurse HPRD"),
            y=alt.Y("count():Q", title="Facilities"),
            tooltip=[alt.Tooltip("count():Q", title="Facilities")],
        )
        m = alt.Chart(pd.DataFrame({"x": [median]})).mark_rule(color=GRAY, strokeDash=[4, 4]).encode(
            x="x:Q", tooltip=[alt.Tooltip("x:Q", title="Median", format=".2f")]
        )
        st.altair_chart((h + m).properties(height=280), use_container_width=True)
        st.caption(f"Median {fmt(median)} HPRD (dashed line). Facilities at 10+ HPRD are left out of the plot.")
    with c4:
        st.subheader("Staffing by ownership type")
        has = f["total_nurse_hprd"].notna() & f["avg_residents_per_day"].notna()
        own = (
            f.assign(
                hours=(f["total_nurse_hprd"] * f["avg_residents_per_day"]).where(has),
                res=f["avg_residents_per_day"].where(has),
            )
            .groupby("ownership_type", as_index=False)
            .agg(hours=("hours", "sum"), res=("res", "sum"), facilities=("ccn", "count"))
        )
        own["hprd"] = own["hours"] / own["res"].where(own["res"] > 0)
        st.altair_chart(
            alt.Chart(own).mark_bar(color=BLUE, cornerRadiusEnd=2).encode(
                y=alt.Y("ownership_type:N", sort="-x", title=None),
                x=alt.X("hprd:Q", title="Total nurse HPRD (resident-weighted)"),
                tooltip=["ownership_type", alt.Tooltip("hprd:Q", format=".2f"),
                         alt.Tooltip("facilities:Q", format=",")],
            ).properties(height=280),
            use_container_width=True,
        )

# ================================================================ Facilities
with tabs[2]:
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Occupancy rate by state")
        us_occ = float(us["occupancy_rate"].iloc[0]) if len(us) else None
        so = states_for("occupancy_rate")
        occ = alt.Chart(so).mark_bar(color=BLUE, cornerRadiusEnd=2).encode(
            y=alt.Y("state:N", sort="-x", title=None, axis=alt.Axis(labelOverlap=False)),
            x=alt.X("occupancy_rate:Q", title="Average residents ÷ certified beds", axis=alt.Axis(format="%")),
            tooltip=["state", alt.Tooltip("occupancy_rate:Q", format=".1%"),
                     alt.Tooltip("certified_beds:Q", format=",.0f"),
                     alt.Tooltip("avg_residents_per_day:Q", format=",.0f")],
        )
        layers = occ
        if us_occ is not None:
            layers = occ + alt.Chart(pd.DataFrame({"x": [us_occ]})).mark_rule(
                color=GRAY, strokeDash=[4, 4]).encode(x="x:Q")
        st.altair_chart(layers.properties(height=state_height(so)), use_container_width=True)
        if us_occ is not None:
            st.caption(f"Dashed line: US occupancy {us_occ:.1%}.")
        view_note(so)
    with c2:
        st.subheader("Staffing vs occupancy")
        b = bands[bands["snapshot"] == snap]
        st.altair_chart(
            alt.Chart(b).mark_bar(color=BLUE, cornerRadiusEnd=2).encode(
                x=alt.X("occupancy_band:N", title="Occupancy band", axis=alt.Axis(labelAngle=0)),
                y=alt.Y("total_nurse_hprd:Q", title="Nurse HPRD"),
                tooltip=["occupancy_band", alt.Tooltip("facilities:Q", format=","),
                         alt.Tooltip("total_nurse_hprd:Q", format=".2f"),
                         alt.Tooltip("staffing_to_acuity_ratio:Q", format=".3f"),
                         alt.Tooltip("readmission_rate_pct:Q", title="Readmission %", format=".2f")],
            ).properties(height=260),
            use_container_width=True,
        )
        acu = alt.Chart(b).mark_circle(color=BLUE, size=110, opacity=1).encode(
            x=alt.X("occupancy_band:N", title="Occupancy band", axis=alt.Axis(labelAngle=0)),
            y=alt.Y("staffing_to_acuity_ratio:Q", title="Staffing ÷ acuity",
                    scale=alt.Scale(zero=False, padding=12)),
            tooltip=["occupancy_band", alt.Tooltip("staffing_to_acuity_ratio:Q", format=".3f")],
        )
        one = alt.Chart(pd.DataFrame({"y": [1.0]})).mark_rule(color=GRAY, strokeDash=[4, 4]).encode(y="y:Q")
        st.altair_chart((acu + one).properties(height=220), use_container_width=True)
        st.caption("Staffing levels barely move with occupancy, but homes above 70% full "
                   "staff about 3% below what their residents' acuity calls for.")

    st.subheader("Each facility: staffing vs occupancy")
    pts = f.dropna(subset=["total_nurse_hprd", "occupancy_rate"])
    pts = pts[(pts["total_nurse_hprd"] < 10) & (pts["occupancy_rate"] <= 1.5)]
    st.altair_chart(
        alt.Chart(pts).mark_circle(size=18, opacity=0.35, color=BLUE).encode(
            x=alt.X("occupancy_rate:Q", title="Occupancy", axis=alt.Axis(format="%")),
            y=alt.Y("total_nurse_hprd:Q", title="Total nurse HPRD"),
            tooltip=["provider_name", "state", alt.Tooltip("occupancy_rate:Q", format=".1%"),
                     alt.Tooltip("total_nurse_hprd:Q", format=".2f"),
                     alt.Tooltip("certified_beds:Q", format=",.0f")],
        ).properties(height=360).interactive(),
        use_container_width=True,
    )

    r = rankings[rankings["snapshot"] == snap]
    c3, c4 = st.columns(2)
    with c3:
        st.subheader("Top 10 by patient throughput")
        st.caption("Eligible Medicare stays in the readmission measure window (national).")
        st.dataframe(
            r[r["ranking"] == "top_medicare_throughput"].sort_values("rank_no")[
                ["rank_no", "provider_name", "state", "medicare_stays", "certified_beds", "occupancy_rate"]
            ].rename(columns={"rank_no": "#", "provider_name": "Facility", "state": "State",
                              "medicare_stays": "Medicare stays", "certified_beds": "Beds",
                              "occupancy_rate": "Occupancy"}),
            hide_index=True, use_container_width=True,
            column_config={"Occupancy": st.column_config.NumberColumn(format="%.2f"),
                           "Medicare stays": st.column_config.NumberColumn(format="%d"),
                           "Beds": st.column_config.NumberColumn(format="%d")},
        )
    with c4:
        st.subheader("Lowest staffing vs patient load")
        st.caption("Lowest reported ÷ expected nurse hours, facilities with 20+ residents (national).")
        st.dataframe(
            r[r["ranking"] == "lowest_staffing_to_acuity"].sort_values("rank_no")[
                ["rank_no", "provider_name", "state", "staffing_to_acuity_ratio",
                 "total_nurse_hprd", "avg_residents_per_day"]
            ].rename(columns={"rank_no": "#", "provider_name": "Facility", "state": "State",
                              "staffing_to_acuity_ratio": "Staffing ÷ acuity",
                              "total_nurse_hprd": "Nurse HPRD", "avg_residents_per_day": "Residents/day"}),
            hide_index=True, use_container_width=True,
            column_config={"Staffing ÷ acuity": st.column_config.NumberColumn(format="%.3f"),
                           "Nurse HPRD": st.column_config.NumberColumn(format="%.2f"),
                           "Residents/day": st.column_config.NumberColumn(format="%.0f")},
        )

# ================================================================ Quality
with tabs[3]:
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("30-day readmission rate by state")
        sr = states_for("readmission_rate_pct")
        st.caption("Risk-standardized potentially preventable readmissions (QRP S_004_01), weighted by stays.")
        st.altair_chart(
            alt.Chart(sr).mark_circle(color=BLUE, size=90, opacity=1).encode(
                y=alt.Y("state:N", sort="-x", title=None, axis=alt.Axis(labelOverlap=False)),
                x=alt.X("readmission_rate_pct:Q", title="Readmission rate (%)", scale=alt.Scale(zero=False)),
                tooltip=["state", alt.Tooltip("readmission_rate_pct:Q", format=".2f"),
                         alt.Tooltip("corr_staffing_readmission:Q", title="r (staffing vs readmission)", format=".3f"),
                         alt.Tooltip("corr_n:Q", title="n", format=",")],
            ).properties(height=state_height(sr)),
            use_container_width=True,
        )
        view_note(sr)
    with c2:
        st.subheader("RN staffing vs readmissions")
        q = f.dropna(subset=["rn_hprd", "readmission_rate_pct"])
        q = q[q["rn_hprd"] < 3]
        sc = alt.Chart(q).mark_circle(size=18, opacity=0.3, color=BLUE).encode(
            x=alt.X("rn_hprd:Q", title="RN hours per resident per day"),
            y=alt.Y("readmission_rate_pct:Q", title="Readmission rate (%)", scale=alt.Scale(zero=False)),
            tooltip=["provider_name", "state", alt.Tooltip("rn_hprd:Q", format=".2f"),
                     alt.Tooltip("readmission_rate_pct:Q", format=".2f")],
        )
        fit = sc.transform_regression("rn_hprd", "readmission_rate_pct").mark_line(color=ORANGE, size=2)
        st.altair_chart((sc + fit).properties(height=360), use_container_width=True)
        st.caption("Orange line: least-squares fit. Facilities at 3+ RN HPRD are left out of the plot.")

        st.subheader("Correlations (national)")
        cz = corrs[corrs["snapshot"] == snap][["pair", "r", "r_squared", "n"]].sort_values("r")
        st.dataframe(cz.rename(columns={"pair": "Pair", "r_squared": "r²"}), hide_index=True,
                     use_container_width=True,
                     column_config={"r": st.column_config.NumberColumn(format="%.3f"),
                                    "r²": st.column_config.NumberColumn(format="%.3f"),
                                    "n": st.column_config.NumberColumn(format="%d")})
        st.caption("More nurse time goes with slightly fewer readmissions, and RN hours show the "
                   "strongest link, but staffing explains only about 1% of the variation. "
                   "These are correlations, not effects.")

# ================================================================ State heatmap
with tabs[4]:
    st.subheader("How each state compares")
    st.caption("Each cell is the state's distance from the average state, in standard deviations. "
               "Blue = better, red = worse; for readmissions and turnover, lower is better. "
               "Hover for the actual value.")
    metrics = {
        "total_nurse_hprd": ("Total nurse HPRD", 1),
        "rn_hprd": ("RN HPRD", 1),
        "staffing_to_acuity_ratio": ("Staffing ÷ acuity", 1),
        "occupancy_rate": ("Occupancy", 1),
        "readmission_rate_pct": ("Readmission %", -1),
        "total_nurse_turnover_pct": ("Nursing turnover %", -1),
    }
    long = []
    for col, (label, direction) in metrics.items():
        v = s[col]
        z = (v - v.mean()) / v.std(ddof=0) if v.std(ddof=0) else v * 0
        long.append(pd.DataFrame({"state": s["state"], "region": s["region"], "metric": label,
                                  "value": v, "score": (z * direction).clip(-3, 3)}))
    heat = pd.concat(long, ignore_index=True)
    st.caption("States are grouped by Census region; use the Regions filter to focus on one.")
    # One shared color key, so every region's grid keeps the same width and column alignment.
    st.markdown(
        '<div style="display:flex;align-items:center;gap:8px;font-size:0.85rem">'
        '<span>Worse (−3 SD)</span>'
        f'<div style="width:260px;height:12px;border-radius:2px;'
        f'background:linear-gradient(90deg,{DIVERGING[0]},{DIVERGING[1]},{DIVERGING[2]})"></div>'
        '<span>Better (+3 SD)</span></div>',
        unsafe_allow_html=True,
    )
    present = [r for r in REGION_ORDER if r in set(heat["region"])]
    for region in present:
        hr = heat[heat["region"] == region]
        n_states = hr["state"].nunique()
        st.markdown(f"**{region}** · {n_states} states")
        st.altair_chart(
            alt.Chart(hr).mark_rect(stroke="white", strokeWidth=1).encode(
                x=alt.X("metric:N", sort=[m[0] for m in metrics.values()], title=None,
                        axis=alt.Axis(labelAngle=0, orient="top")),
                y=alt.Y("state:N", title=None, axis=alt.Axis(labelOverlap=False)),
                color=alt.Color("score:Q", scale=alt.Scale(domain=[-3, 0, 3], range=DIVERGING), legend=None),
                tooltip=["state", "metric", alt.Tooltip("value:Q", format=".3f"),
                         alt.Tooltip("score:Q", title="Std. devs (better +)", format=".2f")],
            ).properties(height=max(60, 22 * n_states)),
            use_container_width=True,
        )

# ================================================================ Trends
with tabs[5]:
    st.subheader("Trends across CMS releases")
    trend_metrics = {
        "Occupancy": "occupancy_rate",
        "Total nurse HPRD": "total_nurse_hprd",
        "RN HPRD": "rn_hprd",
        "Staffing ÷ acuity": "staffing_to_acuity_ratio",
        "Readmission %": "readmission_rate_pct",
        "Nursing turnover %": "total_nurse_turnover_pct",
    }
    pick = st.selectbox("Metric", list(trend_metrics))
    col = trend_metrics[pick]
    t = state_all[state_all["state"].isin(["US TOTAL"] + sel_states)]
    n_snaps = t["snapshot"].nunique()
    if n_snaps < 2:
        st.info(
            f"Only one CMS release ({snap}) is loaded, so there is no trend yet. "
            "Each monthly release added to the Drive folder flows through the pipeline "
            "and appears here automatically."
        )
    st.altair_chart(
        alt.Chart(t).mark_line(point=alt.OverlayMarkDef(size=60), strokeWidth=2).encode(
            x=alt.X("snapshot:O", title="Release"),
            y=alt.Y(f"{col}:Q", title=pick, scale=alt.Scale(zero=False)),
            color=alt.Color("state:N", title="State",
                            scale=alt.Scale(range=[BLUE, ORANGE, AQUA, GRAY])),
            tooltip=["state", "snapshot", alt.Tooltip(f"{col}:Q", format=".3f")],
        ).properties(height=360),
        use_container_width=True,
    )
    if len(sel_states) > 3:
        st.caption("Showing many states at once; pick up to 3 for readable lines.")

# ================================================================ Data coverage
with tabs[6]:
    st.subheader("What this data can and cannot answer")
    st.markdown("**Answered in this dashboard**")
    st.dataframe(pd.DataFrame([
        ("Staffing", "Nurse-to-resident ratio by facility and state", "Hours per resident per day; no department field"),
        ("Staffing", "Total nurse hours by facility and state", "HPRD × residents = estimated hours per day"),
        ("Facility", "Occupancy / bed utilization", "Residents ÷ certified beds; no department field"),
        ("Facility", "Staffing vs occupancy", "By occupancy band and per facility"),
        ("Facility", "Top 10 by throughput", "Medicare fee-for-service stays only"),
        ("Facility", "Lowest staffing vs patient load", "Reported ÷ acuity-expected hours"),
        ("Quality", "30-day readmission rate", "Risk-standardized; no diagnosis field"),
        ("Quality", "Staffing vs readmission", "Correlation, not an effect"),
        ("Operational", "Nurse attrition", "Annual turnover; trend needs more releases"),
    ], columns=["Category", "Metric", "Notes"]), hide_index=True, use_container_width=True)
    st.markdown("**Not answerable from CMS Nursing Home data**")
    st.dataframe(pd.DataFrame([
        ("Metrics by department", "No department or unit field"),
        ("% overtime, overtime cost", "No overtime or payroll data"),
        ("Shifts per nurse", "No shift or employee-level records"),
        ("Patient satisfaction", "No patient experience survey in these files"),
        ("Average length of stay", "No admission or discharge dates"),
        ("Readmissions by diagnosis", "Measures are published per facility only"),
        ("Complaints per nurse", "No nurse counts"),
        ("Payroll cost, revenue vs payroll", "No financial data"),
        ("Cost per stay in dollars", "Only a relative Medicare spending ratio exists"),
        ("Shift utilization, peak hours", "No time-of-day data"),
        ("Permanent vs contract staff", "No employment-type field"),
    ], columns=["Metric", "Missing data"]), hide_index=True, use_container_width=True)