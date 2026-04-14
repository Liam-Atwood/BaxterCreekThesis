#!/usr/bin/env python3
"""
Read-only Streamlit dashboard for the Baxter Creek brown trout thesis.

Run:
  streamlit run baxter_dashboard.py

This file:
- reads saved pipeline outputs
- keeps the dashboard small and focused
- shows missing outputs clearly
- keeps the locked project interpretation visible
"""


from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterable, Optional

import numpy as np
import pandas as pd
import streamlit as st

try:
    import altair as alt
except Exception:  # pragma: no cover
    alt = None

try:
    import pydeck as pdk
except Exception:  # pragma: no cover
    pdk = None

try:
    import yaml
except Exception as e:  # pragma: no cover
    raise SystemExit("Missing dependency: PyYAML. Install it with `pip install pyyaml`.") from e


# -----------------------------------------------------------------------------
# Helper functions
# -----------------------------------------------------------------------------


def find_repo_root() -> Path:
    """Find the project root from the script location or current working directory."""
    candidates = [Path(__file__).resolve().parent, Path.cwd()]
    for start in candidates:
        for p in [start, *start.parents]:
            if (p / "config" / "config.yaml").exists():
                return p
            if (p / "workflow" / "Snakefile").exists():
                return p
    return Path.cwd()



def load_config(root: Path) -> Dict[str, Any]:
    """Load the project config from the standard config locations."""
    for p in (root / "config" / "config.yaml", root / "config.yaml"):
        if p.exists():
            with p.open("r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
    return {}


ROOT = find_repo_root()
CFG = load_config(ROOT)
PATHS = CFG.get("paths", {}) if isinstance(CFG, dict) else {}

RESULTS_TABLES = ROOT / PATHS.get("results_tables", "results/tables")
RESULTS_FIGURES = ROOT / PATHS.get("results_figures", "results/figures")
REPORTS_DIR = ROOT / PATHS.get("reports_dir", "reports")
INTERIM_DIR = ROOT / PATHS.get("interim_dir", "data/interim")
PROCESSED_DIR = ROOT / PATHS.get("processed_dir", "data/processed")

st.set_page_config(
    page_title="Baxter Creek Brown Trout Dashboard",
    page_icon="🐟",
    layout="wide",
)


REACH_LABELS = {
    "zion": "Zion Line",
    "zion_line": "Zion Line",
    "other": "Other reaches",
    "non_zion": "Non-Zion",
    "all": "All reaches pooled",
}

REACH_COLORS = {
    "Zion Line": [228, 87, 46, 180],
    "Other reaches": [58, 122, 254, 180],
    "Non-Zion": [58, 122, 254, 180],
    "All reaches pooled": [88, 88, 88, 180],
    "Unknown": [120, 120, 120, 180],
}

FIGURE_FILES = {
    "Age mixture assignments": RESULTS_FIGURES / "age_mixture_assignments.png",
    "Juvenile report figure": RESULTS_FIGURES / "report_juvenile_indices.png",
    "Catch-curve feasibility": RESULTS_FIGURES / "catch_curve_feasibility_heatmap.png",
    "Baseflow scatter (age-0)": RESULTS_FIGURES / "baseflow_scatter_age0.png",
    "Baseflow scatter (age-1)": RESULTS_FIGURES / "baseflow_scatter_age1.png",
    "Explore sampling events": RESULTS_FIGURES / "explore_sampling_events_per_year.png",
    "Explore fish counts": RESULTS_FIGURES / "explore_brown_trout_counts_per_year.png",
    "Explore length boxplot (Zion Line)": RESULTS_FIGURES / "explore_length_boxplot_zion_line.png",
    "Explore length boxplot (Other)": RESULTS_FIGURES / "explore_length_boxplot_other.png",
    "ML predicted vs observed (age-0)": RESULTS_FIGURES / "ml_pred_vs_obs__age0.png",
    "ML predicted vs observed (age-1 lag1)": RESULTS_FIGURES / "ml_pred_vs_obs__age1_lag1.png",
}

AGE_METRIC_LABELS = {
    "N_total": "N total",
    "N_age0_anchored": "Age-0 anchored",
    "N_age1_anchored": "Age-1 anchored",
    "N_age2plus_host": "Age-2+ host",
}

HOW_TO_READ_MD = """
This dashboard is a simple summary of the finished project pipeline. It does **not** run new analyses.

- **Juvenile ages (age-0 and age-1)** come from the mixture + anchoring workflow.
- **Adult ages (age-2+)** come from the reference age key.
- **Mortality (Z)** should be read together with feasibility flags and sensitivity windows.
- **Baseflow** effects focus on juvenile responses.
- **ML** is exploratory.
"""

GLOSSARY_MD = """
**Glossary**

- **N_total**: Total Brown Trout count or index in a year × reach summary.
- **N_age0_anchored**: Age-0 (young-of-year) Brown Trout count or index from the anchored juvenile age workflow.
- **N_age1_anchored**: Age-1 Brown Trout count or index from the anchored juvenile age workflow.
- **N_age2plus_host**: Age-2+ Brown Trout count or index based on the reference age key used for older fish.
- **baseflow_annual**: Annual baseflow summary for that year.
- **bf_... variables**: Baseflow predictors from biologically timed windows used in the baseflow models.
- **Z**: Total mortality estimate from the catch-curve step.
"""


# -----------------------------------------------------------------------------
# Data loading and formatting
# -----------------------------------------------------------------------------


def get_cfg_value(cfg: Dict[str, Any], path: str, default: Any = "NA") -> Any:
    """Read a nested config value using dot notation."""
    cur: Any = cfg
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def show_section_config(keys: list[str], title: str = "Settings used in this section") -> None:
    """Show a small dropdown with the config values used in this section."""
    rows = {key: get_cfg_value(CFG, key) for key in keys}
    with st.expander(title, expanded=False):
        st.code(yaml.safe_dump(rows, sort_keys=False), language="yaml")


def pretty_reach(x: Any) -> str:
    """Convert an internal reach label to a display label."""
    s = str(x)
    return REACH_LABELS.get(s.lower(), s if s and s != "nan" else "Unknown")



def fmt_int(x: Any) -> str:
    """Format a value as an integer string or return NA."""
    v = pd.to_numeric(pd.Series([x]), errors="coerce").iloc[0]
    return "NA" if pd.isna(v) else f"{int(v):,}"



def fmt_num(x: Any, digits: int = 3) -> str:
    """Format a value with fixed decimals or return NA."""
    v = pd.to_numeric(pd.Series([x]), errors="coerce").iloc[0]
    return "NA" if pd.isna(v) else f"{float(v):.{digits}f}"



def available_path(stem: Path) -> Optional[Path]:
    """Return the first existing file for a stem across supported suffixes."""
    suffixes = [".parquet", ".csv", ".html", ".md", ".txt"]
    for suf in suffixes:
        p = stem.with_suffix(suf)
        if p.exists():
            return p
    return None


@st.cache_data(show_spinner=False)
def read_table(stem: str, folder: Path) -> Optional[pd.DataFrame]:
    """Read a table from parquet or csv when a matching file exists."""
    p = available_path(folder / stem)
    if p is None:
        return None
    if p.suffix == ".parquet":
        return pd.read_parquet(p)
    if p.suffix == ".csv":
        return pd.read_csv(p)
    return None


@st.cache_data(show_spinner=False)
def load_all_tables() -> Dict[str, Optional[pd.DataFrame]]:
    """Load the dashboard tables with safe missing-file handling."""
    return {
        "annual_metrics": read_table("annual_metrics_year_reach", RESULTS_TABLES),
        "baseflow_models": read_table("baseflow_models", RESULTS_TABLES),
        "mortality_Z": read_table("mortality_Z", RESULTS_TABLES),
        "catch_curve_sensitivity": read_table("catch_curve_sensitivity", RESULTS_TABLES),
        "truncation_metrics": read_table("truncation_metrics", RESULTS_TABLES),
        "fishing_mortality_F": read_table("fishing_mortality_F_sensitivity", RESULTS_TABLES),
        "age_mixture_summary": read_table("age_mixture_summary", RESULTS_TABLES),
        "n_at_age_anchored": read_table("n_at_age_anchored", RESULTS_TABLES),
        "n_at_age_host": read_table("n_at_age_host", RESULTS_TABLES),
        "baseflow_windows_used": read_table("baseflow_windows_used", RESULTS_TABLES),
        "ml_metrics": read_table("ml_metrics", RESULTS_TABLES),
        "ml_predictions": read_table("ml_predictions", RESULTS_TABLES),
        "ml_coefficients": read_table("ml_coefficients", RESULTS_TABLES),
        "explore_events_by_year": read_table("explore_events_by_year", RESULTS_TABLES),
        "explore_fish_by_year": read_table("explore_fish_by_year", RESULTS_TABLES),
        "explore_length_summary": read_table("explore_length_summary", RESULTS_TABLES),
        "explore_baseflow_annual": read_table("explore_baseflow_annual", RESULTS_TABLES),
        "explore_status": read_table("explore_status", RESULTS_TABLES),
        "sites": read_table("sites", INTERIM_DIR),
        "events": read_table("events", INTERIM_DIR),
        "fish_catch": read_table("fish_catch", INTERIM_DIR),
        "brown_trout_events": read_table("brown_trout_events", PROCESSED_DIR),
        "brown_trout_fish": read_table("brown_trout_fish", PROCESSED_DIR),
    }


DATA = load_all_tables()



def add_year_col(df: pd.DataFrame, source_col: str = "date", out_col: str = "year") -> pd.DataFrame:
    """Add a year column from a date column when needed."""
    out = df.copy()
    if source_col in out.columns and out_col not in out.columns:
        out[source_col] = pd.to_datetime(out[source_col], errors="coerce")
        out[out_col] = out[source_col].dt.year
    return out



def standardize_reach_col(df: Optional[pd.DataFrame]) -> Optional[pd.DataFrame]:
    """Standardize reach labels for display and filtering."""
    if df is None or df.empty:
        return df
    out = df.copy()
    if "reach" in out.columns:
        out["reach"] = out["reach"].map(pretty_reach)
    return out



def filter_year_reach(df: Optional[pd.DataFrame], year_range: tuple[int, int], reaches: Iterable[str]) -> Optional[pd.DataFrame]:
    """Filter a table by year range and selected reaches."""
    if df is None or df.empty:
        return df
    out = df.copy()
    if "year" in out.columns:
        out["year"] = pd.to_numeric(out["year"], errors="coerce")
        out = out[out["year"].between(year_range[0], year_range[1], inclusive="both")]
    if "reach" in out.columns:
        out["reach"] = out["reach"].map(pretty_reach)
        out = out[out["reach"].isin(list(reaches))]
    return out



def keep_ok_rows(df: Optional[pd.DataFrame]) -> Optional[pd.DataFrame]:
    """Keep only OK rows when a status column is present."""
    if df is None or df.empty or "status" not in df.columns:
        return df
    return df[df["status"].astype(str) == "OK"]



def choose_existing_cols(df: pd.DataFrame, wanted: list[str]) -> list[str]:
    """Return the columns from wanted that are present in df."""
    return [c for c in wanted if c in df.columns]



def choose_baseflow_col(df: Optional[pd.DataFrame]) -> Optional[str]:
    """Choose one baseflow column for simple live charts."""
    if df is None or df.empty:
        return None
    if "baseflow_annual" in df.columns:
        return "baseflow_annual"
    bf_cols = [c for c in df.columns if c.startswith("bf_")]
    return bf_cols[0] if bf_cols else None



def nice_predictor_label(col: Optional[str]) -> str:
    """Convert a baseflow predictor name to a display label."""
    if not col:
        return "Not available"
    if col == "baseflow_annual":
        return "Annual baseflow"
    if col.startswith("bf_"):
        return col.replace("bf_", "").replace("_", " ")
    return col.replace("_", " ")



def file_status_table(data: Dict[str, Optional[pd.DataFrame]]) -> pd.DataFrame:
    """Build a simple file-availability summary for the dashboard."""
    rows = []
    for name, df in data.items():
        if name in {"sites", "events", "fish_catch", "brown_trout_events", "brown_trout_fish"}:
            group = "site context"
        elif name.startswith("explore"):
            group = "explore"
        elif name.startswith("ml"):
            group = "ml"
        else:
            group = "core results"
        rows.append(
            {
                "group": group,
                "item": name,
                "present": df is not None,
                "rows": 0 if df is None else len(df),
            }
        )
    return pd.DataFrame(rows).sort_values(["group", "item"]).reset_index(drop=True)



def available_report_rows() -> pd.DataFrame:
    """Build a small summary of report files present in the current run."""
    rows = []
    for stem in ["analysis_report", "data_audit"]:
        p = available_path(REPORTS_DIR / stem)
        rows.append(
            {
                "report": stem,
                "present": p is not None,
                "path": "" if p is None else str(p.relative_to(ROOT)),
            }
        )
    return pd.DataFrame(rows)


FILE_STATUS = file_status_table(DATA)
REPORT_STATUS = available_report_rows()


# -----------------------------------------------------------------------------
# Site summary helpers
# -----------------------------------------------------------------------------


def classify_reach(site_id: Any, zion_ids: set[str], non_zion_ids: set[str]) -> str:
    """Classify a site ID into Zion Line, non-Zion, or other."""
    s = "" if site_id is None else str(site_id)
    if s in zion_ids:
        return "zion_line"
    if non_zion_ids and s in non_zion_ids:
        return "non_zion"
    return "other"



def build_site_summary(data: Dict[str, Optional[pd.DataFrame]], cfg: Dict[str, Any]) -> pd.DataFrame:
    """Build a site summary table for the study-area view."""
    sites = data.get("sites")
    if sites is None or sites.empty or "site_id" not in sites.columns:
        return pd.DataFrame()

    sites_cfg = cfg.get("sites", {}) if isinstance(cfg, dict) else {}
    zion_ids = set(sites_cfg.get("zion_line_site_ids", []) or [])
    non_zion_ids = set(sites_cfg.get("non_zion_site_ids", []) or [])

    out = sites.copy()
    out["site_id"] = out["site_id"].astype(str)
    out["reach"] = out["site_id"].apply(lambda x: classify_reach(x, zion_ids, non_zion_ids))
    out["reach_label"] = out["reach"].map(pretty_reach)

    if "watershed_id" not in out.columns:
        out["watershed_id"] = "Unknown"
    if "lat" not in out.columns:
        out["lat"] = np.nan
    if "long" not in out.columns:
        out["long"] = np.nan

    out["lat"] = pd.to_numeric(out["lat"], errors="coerce")
    out["long"] = pd.to_numeric(out["long"], errors="coerce")

    events = data.get("events")
    if events is not None and not events.empty and {"site_id", "date"}.issubset(events.columns):
        ev = add_year_col(events, source_col="date", out_col="year")
        ev["site_id"] = ev["site_id"].astype(str)
        ev_summary = (
            ev.groupby("site_id", as_index=False)
            .agg(
                n_events=("site_id", "size"),
                first_year=("year", "min"),
                last_year=("year", "max"),
            )
        )
        out = out.merge(ev_summary, on="site_id", how="left")
    else:
        out["n_events"] = np.nan
        out["first_year"] = np.nan
        out["last_year"] = np.nan

    fish = data.get("fish_catch")
    if fish is not None and not fish.empty and events is not None and not events.empty:
        if {"event_id"}.issubset(fish.columns) and {"event_id", "site_id", "date"}.issubset(events.columns):
            fc = fish.copy()
            if "species_code" in fc.columns:
                target = CFG.get("project", {}).get("target_species_code", 78)
                fc["species_code"] = pd.to_numeric(fc["species_code"], errors="coerce")
                fc = fc[fc["species_code"] == int(target)]
            ev = add_year_col(events, source_col="date", out_col="year")
            ev["site_id"] = ev["site_id"].astype(str)
            merged = fc.merge(ev[[c for c in ["event_id", "site_id", "year"] if c in ev.columns]], on="event_id", how="left")
            fish_summary = merged.groupby("site_id", as_index=False).agg(n_brown_trout_obs=("event_id", "size"))
            out = out.merge(fish_summary, on="site_id", how="left")
        else:
            out["n_brown_trout_obs"] = np.nan
    else:
        out["n_brown_trout_obs"] = np.nan

    return out.sort_values(["reach_label", "site_id"]).reset_index(drop=True)


SITE_SUMMARY = build_site_summary(DATA, CFG)



def filter_site_summary(df: pd.DataFrame, year_range: tuple[int, int], reaches: Iterable[str]) -> pd.DataFrame:
    """Filter the site summary for the current dashboard view."""
    if df.empty:
        return df
    out = df.copy()
    out = out[out["reach_label"].isin(list(reaches))]
    if "first_year" in out.columns:
        keep_year = out["first_year"].isna() | (out["first_year"] <= year_range[1])
        if "last_year" in out.columns:
            keep_year &= out["last_year"].isna() | (out["last_year"] >= year_range[0])
        out = out[keep_year]
    if "n_brown_trout_obs" in out.columns:
        out = out[out["n_brown_trout_obs"].fillna(0) > 0]
    return out.reset_index(drop=True)


# -----------------------------------------------------------------------------
# Chart helpers
# -----------------------------------------------------------------------------


def show_missing(name: str) -> None:
    """Show a standard message when a table or figure is missing."""
    st.info(f"{name} is not available for this run.")



def altair_available() -> bool:
    """Check whether Altair is available for chart views."""
    if alt is None:
        st.warning("Altair is not installed in this environment, so charts cannot be drawn.")
        return False
    return True



def draw_line_chart(
    df: pd.DataFrame,
    x: str,
    y: str,
    color: str,
    title: str,
    tooltip: list[str],
    point: bool = True,
    x_type: str = "Q",
) -> None:
    """Draw a simple line chart or fall back to a table."""
    if df.empty:
        st.info("No rows available for this view.")
        return
    if not altair_available():
        st.dataframe(df, use_container_width=True, hide_index=True)
        return
    chart = (
        alt.Chart(df)
        .mark_line(point=point)
        .encode(
            x=alt.X(f"{x}:{x_type}", title=x.replace("_", " ")),
            y=alt.Y(f"{y}:Q", title=y.replace("_", " ")),
            color=alt.Color(f"{color}:N", title=color.replace("_", " ")),
            tooltip=tooltip,
        )
        .properties(height=320, title=title)
    )
    st.altair_chart(chart, use_container_width=True)



def draw_scatter(
    df: pd.DataFrame,
    x: str,
    y: str,
    color: str,
    title: str,
    tooltip: list[str],
    size: Optional[str] = None,
    x_type: str = "Q",
) -> None:
    """Draw a scatter plot or fall back to a table."""
    if df.empty:
        st.info("No rows available for this view.")
        return
    if not altair_available():
        st.dataframe(df, use_container_width=True, hide_index=True)
        return
    enc = {
        "x": alt.X(f"{x}:{x_type}", title=x.replace("_", " ")),
        "y": alt.Y(f"{y}:Q", title=y.replace("_", " ")),
        "color": alt.Color(f"{color}:N", title=color.replace("_", " ")),
        "tooltip": tooltip,
    }
    if size and size in df.columns:
        enc["size"] = alt.Size(f"{size}:Q")
    chart = alt.Chart(df).mark_circle(opacity=0.8).encode(**enc).properties(height=320, title=title)
    st.altair_chart(chart, use_container_width=True)



def draw_age_index_chart(df: Optional[pd.DataFrame]) -> None:
    """Draw the main annual age-index chart with clear legends."""
    if df is None or df.empty:
        show_missing("annual age metrics")
        return

    metric_cols = [c for c in ["N_age0_anchored", "N_age1_anchored", "N_age2plus_host"] if c in df.columns]
    if not metric_cols:
        show_missing("annual age metrics")
        return

    plot_df = df.melt(
        id_vars=choose_existing_cols(df, ["year", "reach"]),
        value_vars=metric_cols,
        var_name="metric",
        value_name="value",
    ).dropna(subset=["value"])
    if plot_df.empty:
        st.info("No rows available for this view.")
        return

    plot_df["metric_label"] = plot_df["metric"].map(AGE_METRIC_LABELS).fillna(plot_df["metric"])

    # add separate helper fields so shape legend is not merged/suppressed
    plot_df["reach_shape"] = plot_df["reach"].astype(str)
    plot_df["reach_dash"] = plot_df["reach"].astype(str)

    reach_order = plot_df["reach_shape"].dropna().drop_duplicates().tolist()
    shape_values = ["circle", "triangle-up", "square", "diamond", "cross"]
    shape_range = shape_values[: max(1, min(len(reach_order), len(shape_values)))]
    if len(shape_range) < len(reach_order):
        reach_order = reach_order[: len(shape_range)]
        plot_df = plot_df[plot_df["reach_shape"].isin(reach_order)]

    if not altair_available():
        st.dataframe(plot_df, use_container_width=True, hide_index=True)
        return

    base = alt.Chart(plot_df).encode(
        x=alt.X("year:O", title="year"),
        y=alt.Y("value:Q", title="count"),
        color=alt.Color("metric_label:N", title="metric"),
        tooltip=["year", "reach", "metric_label", "value"],
    )

    line = base.mark_line().encode(
        strokeDash=alt.StrokeDash("reach_dash:N", legend=None),
    )

    points = base.mark_point(filled=True, size=85).encode(
        shape=alt.Shape(
            "reach_shape:N",
            legend=alt.Legend(title="reach"),
            scale=alt.Scale(domain=reach_order, range=shape_range),
        )
    )

    chart = (line + points).properties(height=360, title="Annual age indices by year and reach")
    st.altair_chart(chart, use_container_width=True)



def draw_pred_vs_obs_chart(df: pd.DataFrame) -> None:
    """Draw a simple predicted-vs-observed chart for the ML appendix."""
    if df.empty:
        st.info("No rows available for this view.")
        return

    needed = {"observed", "predicted", "model"}
    if not needed.issubset(df.columns):
        st.dataframe(df, use_container_width=True, hide_index=True)
        return

    if not altair_available():
        st.dataframe(df, use_container_width=True, hide_index=True)
        return

    plot_df = df.dropna(subset=["observed", "predicted"]).copy()
    if plot_df.empty:
        st.info("No rows available for this view.")
        return

    lo = float(min(plot_df["observed"].min(), plot_df["predicted"].min()))
    hi = float(max(plot_df["observed"].max(), plot_df["predicted"].max()))

    points = (
        alt.Chart(plot_df)
        .mark_circle(size=90, opacity=0.8)
        .encode(
            x=alt.X("observed:Q", title="observed", scale=alt.Scale(domain=[lo, hi])),
            y=alt.Y("predicted:Q", title="predicted", scale=alt.Scale(domain=[lo, hi])),
            color=alt.Color("model:N", title="model"),
            shape=alt.Shape("target:N", title="target") if "target" in plot_df.columns else alt.value("circle"),
            tooltip=choose_existing_cols(
                plot_df, ["year", "reach", "target", "model", "observed", "predicted", "fold"]
            ),
        )
    )

    ref_df = pd.DataFrame({"x": [lo, hi], "y": [lo, hi]})
    ref_line = (
        alt.Chart(ref_df)
        .mark_line(strokeDash=[6, 6], opacity=0.7)
        .encode(
            x="x:Q",
            y="y:Q",
        )
    )

    chart = (
        (ref_line + points)
        .properties(height=320, title="Predicted vs observed")
    )

    st.altair_chart(chart, use_container_width=True)


# -----------------------------------------------------------------------------
# Sidebar controls
# -----------------------------------------------------------------------------

annual = standardize_reach_col(DATA.get("annual_metrics"))
if annual is not None and not annual.empty and "year" in annual.columns:
    annual["year"] = pd.to_numeric(annual["year"], errors="coerce")

site_years: list[int] = []
if DATA.get("events") is not None and not DATA["events"].empty and "date" in DATA["events"].columns:
    ev_tmp = add_year_col(DATA["events"], source_col="date", out_col="year")
    site_years = pd.to_numeric(ev_tmp["year"], errors="coerce").dropna().astype(int).tolist()

available_years: list[int] = []
if annual is not None and not annual.empty and "year" in annual.columns:
    available_years += pd.to_numeric(annual["year"], errors="coerce").dropna().astype(int).tolist()
available_years += site_years
available_years = sorted(set(available_years))
if not available_years:
    available_years = list(range(2017, 2024))

all_reaches: list[str] = []
if annual is not None and not annual.empty and "reach" in annual.columns:
    all_reaches += annual["reach"].dropna().astype(str).tolist()
if not SITE_SUMMARY.empty and "reach_label" in SITE_SUMMARY.columns:
    all_reaches += SITE_SUMMARY["reach_label"].dropna().astype(str).tolist()
all_reaches = sorted(set(all_reaches)) or ["Zion Line", "Other reaches"]

st.sidebar.title("Filters")

year_range = st.sidebar.slider(
    "Year range",
    min_value=int(min(available_years)),
    max_value=int(max(available_years)),
    value=(int(min(available_years)), int(max(available_years))),
)

selected_reaches = st.sidebar.multiselect(
    "Reach",
    options=all_reaches,
    default=all_reaches,
    help="The main comparison is usually Zion Line vs other reaches.",
)
if not selected_reaches:
    selected_reaches = all_reaches

show_exploratory = st.sidebar.checkbox(
    "Show exploratory / appendix content",
    value=False,
    help="Includes sensitivity tables, ML outputs, and extra appendix detail.",
)

st.sidebar.markdown("---")
st.sidebar.caption(
    "Main questions:\n 1) Angling effects on Brown Trout in Zion Line. \n"
    "2) Baseflow effects on Brown Trout abundance / recruitment."
)


# -----------------------------------------------------------------------------
# Filtered tables
# -----------------------------------------------------------------------------

annual_f = filter_year_reach(annual, year_range, selected_reaches)
age_mix_summary_f = filter_year_reach(standardize_reach_col(DATA.get("age_mixture_summary")), year_range, selected_reaches)
n_at_age_anchored_f = filter_year_reach(standardize_reach_col(DATA.get("n_at_age_anchored")), year_range, selected_reaches)
n_at_age_host_f = filter_year_reach(standardize_reach_col(DATA.get("n_at_age_host")), year_range, selected_reaches)
mortality_f = filter_year_reach(standardize_reach_col(DATA.get("mortality_Z")), year_range, selected_reaches)
sensitivity_f = filter_year_reach(standardize_reach_col(DATA.get("catch_curve_sensitivity")), year_range, selected_reaches)
truncation_f = filter_year_reach(standardize_reach_col(DATA.get("truncation_metrics")), year_range, selected_reaches)
baseflow_models_f = filter_year_reach(standardize_reach_col(DATA.get("baseflow_models")), year_range, selected_reaches)
explore_events_f = filter_year_reach(standardize_reach_col(DATA.get("explore_events_by_year")), year_range, selected_reaches)
explore_fish_f = filter_year_reach(standardize_reach_col(DATA.get("explore_fish_by_year")), year_range, selected_reaches)
explore_length_f = filter_year_reach(standardize_reach_col(DATA.get("explore_length_summary")), year_range, selected_reaches)
explore_baseflow_annual_f = DATA.get("explore_baseflow_annual")
if explore_baseflow_annual_f is not None and not explore_baseflow_annual_f.empty and "year" in explore_baseflow_annual_f.columns:
    explore_baseflow_annual_f = explore_baseflow_annual_f.copy()
    explore_baseflow_annual_f["year"] = pd.to_numeric(explore_baseflow_annual_f["year"], errors="coerce")
    explore_baseflow_annual_f = explore_baseflow_annual_f[
        explore_baseflow_annual_f["year"].between(year_range[0], year_range[1])
    ]

baseflow_windows_used_f = DATA.get("baseflow_windows_used")
if baseflow_windows_used_f is not None and not baseflow_windows_used_f.empty and "year" in baseflow_windows_used_f.columns:
    baseflow_windows_used_f = baseflow_windows_used_f.copy()
    baseflow_windows_used_f["year"] = pd.to_numeric(baseflow_windows_used_f["year"], errors="coerce")
    baseflow_windows_used_f = baseflow_windows_used_f[
        baseflow_windows_used_f["year"].between(year_range[0], year_range[1])
    ]

ml_metrics_f = DATA.get("ml_metrics")
ml_predictions_f = DATA.get("ml_predictions")
ml_coefficients_f = DATA.get("ml_coefficients")
if ml_predictions_f is not None and not ml_predictions_f.empty:
    ml_predictions_f = filter_year_reach(standardize_reach_col(ml_predictions_f), year_range, selected_reaches)

preferred_baseflow_col = choose_baseflow_col(annual_f)
site_map_f = filter_site_summary(SITE_SUMMARY, year_range, selected_reaches)


# -----------------------------------------------------------------------------
# Page title and summary
# -----------------------------------------------------------------------------

st.title("🐟 Baxter Creek Brown Trout Dashboard")
st.caption(
    "Angler Harvest and Baseflow Effects on Brown Trout in Baxter Creek (MPFRA). "
    "This dashboard summarizes the final pipeline outputs."
)

st.markdown(
    """
    This dashboard displays the following:
    1. **Study area and sampling context**
    2. **Age assignments**
    3. **Angling evidence**
    4. **Baseflow evidence**
    5. **ML exploration**
    """
)

with st.expander("How to read this dashboard", expanded=False):
    st.markdown(HOW_TO_READ_MD)
    st.markdown(GLOSSARY_MD)

metric_cols = st.columns(5)
metric_cols[0].metric("Years", f"{year_range[0]}–{year_range[1]}")
metric_cols[1].metric("Reach rows", fmt_int(0 if annual_f is None else len(annual_f)))
metric_cols[2].metric(
    "Total Brown Trout",
    fmt_int(annual_f["N_total"].sum() if annual_f is not None and "N_total" in annual_f.columns else np.nan),
)
metric_cols[3].metric(
    "Primary Z fits",
    fmt_int((keep_ok_rows(mortality_f)["Z"].notna().sum()) if keep_ok_rows(mortality_f) is not None and "Z" in keep_ok_rows(mortality_f).columns else np.nan),
)
metric_cols[4].metric(
    "Baseflow model rows",
    fmt_int(0 if baseflow_models_f is None else len(baseflow_models_f)),
)


overview_tab, study_tab, age_tab, angling_tab, baseflow_tab, ml_tab, appendix_tab = st.tabs(
    [
        "Overview",
        "Study Area",
        "Age Assignments",
        "Angling Evidence",
        "Baseflow Evidence",
        "ML Exploration",
        "Appendix",
    ]
)


# -----------------------------------------------------------------------------
# Overview tab
# -----------------------------------------------------------------------------

with overview_tab:

    top_cols = st.columns([1.1, 0.9])
    with top_cols[0]:
        st.subheader("Project summary")
        show_section_config(
            [
                "project.analysis_year_min",
                "project.analysis_year_max",
                "project.target_species_code",
            ]
        )
        st.markdown(
            """
            - The main spatial comparison is **Zion Line vs other reaches**.
            - **Juvenile ages** are the strongest age output in this project.
            - **Adult ages** should be read from the reference age key, not from mixture-only age labels.
            - **Catch-curve mortality** is data-limited and only available for a small subset of groups.
            - **Baseflow** results should be read cautiously because the time series is short.
            """
        )
        if annual_f is None or annual_f.empty:
            show_missing("annual_metrics_year_reach")
        else:
            show_cols = choose_existing_cols(
                annual_f,
                [
                    "year",
                    "reach",
                    "n_events",
                    "N_total",
                    "N_age0_anchored",
                    "N_age1_anchored",
                    "N_age2plus_host",
                    preferred_baseflow_col or "",
                ],
            )
            st.dataframe(
                annual_f[show_cols].sort_values(choose_existing_cols(annual_f, ["year", "reach"])),
                use_container_width=True,
                hide_index=True,
            )

    with top_cols[1]:
        st.subheader("Available outputs")
        present_only = FILE_STATUS[FILE_STATUS["present"]].copy()
        st.dataframe(present_only, use_container_width=True, hide_index=True)
        if REPORT_STATUS["present"].any():
            st.markdown("**Reports present in this run**")
            st.dataframe(REPORT_STATUS[REPORT_STATUS["present"]], use_container_width=True, hide_index=True)

    st.subheader("Annual Brown Trout total by year and reach")
    if annual_f is not None and not annual_f.empty and {"year", "reach", "N_total"}.issubset(annual_f.columns):
        draw_line_chart(
            annual_f.dropna(subset=["N_total"]),
            x="year",
            y="N_total",
            color="reach",
            title="Annual Brown Trout total / index",
            tooltip=choose_existing_cols(annual_f, ["year", "reach", "N_total", "n_events"]),
            x_type="O",
        )
    else:
        show_missing("annual total metrics")


# -----------------------------------------------------------------------------
# Study area tab
# -----------------------------------------------------------------------------

with study_tab:
    st.caption("Study area and sampling context. Only sites with Brown Trout observed > 0 are shown on the map.")
    show_section_config(
        [
            "sites.zion_line_site_ids",
            "sites.non_zion_site_ids",
        ]
    )

    st.subheader("Site map")
    if site_map_f.empty:
        show_missing("site context tables (sites / events / fish_catch)")
    else:
        mapped = site_map_f.dropna(subset=["lat", "long"]).copy() if {"lat", "long"}.issubset(site_map_f.columns) else pd.DataFrame()
        unmapped_n = 0 if mapped.empty else len(site_map_f) - len(mapped)

        if mapped.empty:
            st.info("No mapped sites are available for the current filters.")
        else:
            if pdk is not None:
                mapped["color"] = mapped["reach_label"].map(lambda x: REACH_COLORS.get(x, REACH_COLORS["Unknown"]))
                mapped["radius"] = mapped["n_events"].fillna(1).clip(lower=1) * 80
                layer = pdk.Layer(
                    "ScatterplotLayer",
                    data=mapped,
                    get_position="[long, lat]",
                    get_fill_color="color",
                    get_radius="radius",
                    pickable=True,
                )
                view_state = pdk.ViewState(
                    latitude=float(mapped["lat"].mean()),
                    longitude=float(mapped["long"].mean()),
                    zoom=11,
                    pitch=0,
                )
                tooltip = {
                    "html": "<b>Site:</b> {site_id}<br/><b>Reach:</b> {reach_label}<br/><b>Events:</b> {n_events}<br/><b>Brown trout obs:</b> {n_brown_trout_obs}<br/><b>Years:</b> {first_year}–{last_year}",
                    "style": {"backgroundColor": "steelblue", "color": "white"},
                }
                st.pydeck_chart(
                    pdk.Deck(layers=[layer], initial_view_state=view_state, tooltip=tooltip),
                    use_container_width=True,
                )
            else:
                st.map(mapped.rename(columns={"lat": "latitude", "long": "longitude"})[["latitude", "longitude"]])
            if unmapped_n > 0:
                st.caption(f"{unmapped_n} site(s) have no coordinates and cannot be shown on the map.")

    sampling_cols = st.columns(2)
    with sampling_cols[0]:
        st.subheader("Sampling events per year")
        if explore_events_f is not None and not explore_events_f.empty and {"year", "reach", "n_events"}.issubset(explore_events_f.columns):
            draw_line_chart(
                explore_events_f,
                x="year",
                y="n_events",
                color="reach",
                title="Sampling events per year",
                tooltip=choose_existing_cols(explore_events_f, ["year", "reach", "n_events"]),
                x_type="O",
            )
        elif FIGURE_FILES["Explore sampling events"].exists():
            st.image(str(FIGURE_FILES["Explore sampling events"]), caption="Sampling events per year")
        else:
            show_missing("explore_events_by_year")

    with sampling_cols[1]:
        st.subheader("Observed Brown Trout counts per year")
        if explore_fish_f is not None and not explore_fish_f.empty and {"year", "reach", "n_fish_obs"}.issubset(explore_fish_f.columns):
            draw_line_chart(
                explore_fish_f,
                x="year",
                y="n_fish_obs",
                color="reach",
                title="Observed Brown Trout counts per year",
                tooltip=choose_existing_cols(explore_fish_f, ["year", "reach", "n_fish_obs"]),
                x_type="O",
            )
        elif FIGURE_FILES["Explore fish counts"].exists():
            st.image(str(FIGURE_FILES["Explore fish counts"]), caption="Observed Brown Trout counts per year")
        else:
            show_missing("explore_fish_by_year")


# -----------------------------------------------------------------------------
# Age assignments tab
# -----------------------------------------------------------------------------

with age_tab:
    st.caption("This section shows the age-assignment outputs used by the rest of the dashboard.")
    st.caption("Juvenile ages come from anchored ages. Age-2+ comes from the host age key.")
    show_section_config(
        [
            "age_mixture.mode",
            "age_mixture.k_min",
            "age_mixture.k_max",
            "age_mixture.min_delta_bic",
            "age_mixture.anchor_to_host_key",
            "age_mixture.anchor_min_majority",
            "age_mixture.host_age_key_path",
        ]
    )

    age_cols = st.columns([1.25, 0.95])
    with age_cols[0]:
        st.subheader("Annual age indices")
        draw_age_index_chart(annual_f)

    with age_cols[1]:
        st.subheader("Age-mixture summary")
        if age_mix_summary_f is None or age_mix_summary_f.empty:
            show_missing("age_mixture_summary")
        else:
            mix_show = age_mix_summary_f[choose_existing_cols(age_mix_summary_f, ["year", "reach", "n", "k_selected", "delta_bic", "status", "reason"])]
            st.dataframe(
                mix_show.sort_values(choose_existing_cols(mix_show, ["year", "reach"])),
                use_container_width=True,
                hide_index=True,
            )

    figure_cols = st.columns(2)
    with figure_cols[0]:
        if FIGURE_FILES["Age mixture assignments"].exists():
            st.image(str(FIGURE_FILES["Age mixture assignments"]), caption="Age mixture assignments")
        else:
            show_missing("age_mixture_assignments.png")
    with figure_cols[1]:
        if FIGURE_FILES["Juvenile report figure"].exists():
            st.image(str(FIGURE_FILES["Juvenile report figure"]), caption="Juvenile report figure")

    st.subheader("Length distributions by year")
    box_cols = st.columns(2)
    with box_cols[0]:
        if FIGURE_FILES["Explore length boxplot (Zion Line)"].exists():
            st.image(str(FIGURE_FILES["Explore length boxplot (Zion Line)"]), caption="Length distributions by year (Zion Line)")
        else:
            show_missing("explore_length_boxplot_zion_line.png")
    with box_cols[1]:
        if FIGURE_FILES["Explore length boxplot (Other)"].exists():
            st.image(str(FIGURE_FILES["Explore length boxplot (Other)"]), caption="Length distributions by year (Other reaches)")
        else:
            show_missing("explore_length_boxplot_other.png")

    if explore_length_f is not None and not explore_length_f.empty:
        with st.expander("Length summary table", expanded=False):
            st.dataframe(explore_length_f, use_container_width=True, hide_index=True)

    with st.expander("Detailed age tables", expanded=False):
        if n_at_age_anchored_f is not None and not n_at_age_anchored_f.empty:
            st.markdown("**Anchored numbers-at-age**")
            st.dataframe(n_at_age_anchored_f, use_container_width=True, hide_index=True)
        else:
            show_missing("n_at_age_anchored")

        if n_at_age_host_f is not None and not n_at_age_host_f.empty:
            st.markdown("**Host numbers-at-age**")
            st.dataframe(n_at_age_host_f, use_container_width=True, hide_index=True)
        else:
            show_missing("n_at_age_host")


# -----------------------------------------------------------------------------
# Angling evidence tab
# -----------------------------------------------------------------------------

with angling_tab:
    st.caption("This section follows the angling question and focuses on mortality outputs.")
    st.caption("Use the Age Assignments tab to see the age inputs that support these results.")
    show_section_config(
        [
            "catch_curve.age_source",
            "catch_curve.recruited_age_min",
            "catch_curve.recruited_age_max",
            "catch_curve.min_nonzero_ages",
            "catch_curve.min_total_n_in_fit",
            "catch_curve.min_n_per_age",
            "catch_curve.require_consecutive_ages",
            "catch_curve.sensitivity_ranges",
            "natural_mortality_M.values",
        ]
    )


    st.subheader("Mortality (Z)")
    st.caption("Primary mortality results should be read from host ages and strict feasibility guards.")
    mort_cols = st.columns([1.15, 0.85])

    with mort_cols[0]:
        ok_mortality = keep_ok_rows(mortality_f)
        if ok_mortality is not None and not ok_mortality.empty and {"year", "reach", "Z"}.issubset(ok_mortality.columns):
            draw_line_chart(
                ok_mortality.dropna(subset=["Z"]),
                x="year",
                y="Z",
                color="reach",
                title="Primary catch-curve Z estimates",
                tooltip=choose_existing_cols(ok_mortality, ["year", "reach", "Z", "Z_ci_low", "Z_ci_high", "ages_used", "n_total_used"]),
                x_type="O",
            )
        else:
            st.info("No OK Z fits are available for the current filters.")

    with mort_cols[1]:
        if FIGURE_FILES["Catch-curve feasibility"].exists():
            st.image(str(FIGURE_FILES["Catch-curve feasibility"]), caption="Catch-curve feasibility")
        else:
            show_missing("catch_curve_feasibility_heatmap.png")

    if mortality_f is None or mortality_f.empty:
        show_missing("mortality_Z")
    else:
        mort_show = mortality_f[choose_existing_cols(mortality_f, ["year", "reach", "status", "reason", "Z", "Z_ci_low", "Z_ci_high", "ages_used", "n_total_used"])]
        st.dataframe(
            mort_show.sort_values(choose_existing_cols(mort_show, ["year", "reach"])),
            use_container_width=True,
            hide_index=True,
        )

    if show_exploratory:
        with st.expander("Sensitivity and appendix detail", expanded=False):
            if sensitivity_f is not None and not sensitivity_f.empty:
                sens = sensitivity_f.copy()
                if {"recruited_age_min", "recruited_age_max"}.issubset(sens.columns):
                    sens["window"] = sens["recruited_age_min"].astype("Int64").astype(str) + "–" + sens["recruited_age_max"].astype("Int64").astype(str)
                if {"year", "Z", "window"}.issubset(sens.columns):
                    draw_scatter(
                        sens.dropna(subset=["Z"]),
                        x="year",
                        y="Z",
                        color="window",
                        title="Sensitivity Z by recruited-age window",
                        tooltip=choose_existing_cols(sens, ["year", "reach", "window", "Z", "status", "reason"]),
                        x_type="O",
                    )
                st.dataframe(sens, use_container_width=True, hide_index=True)
            else:
                show_missing("catch_curve_sensitivity")

            if truncation_f is not None and not truncation_f.empty:
                st.markdown("**Truncation / feasibility context**")
                st.dataframe(truncation_f, use_container_width=True, hide_index=True)

            fishing_f = DATA.get("fishing_mortality_F")
            if fishing_f is not None and not fishing_f.empty:
                fishing_f = filter_year_reach(standardize_reach_col(fishing_f), year_range, selected_reaches)
                st.markdown("**Fishing mortality sensitivity (F = Z − M)**")
                st.dataframe(fishing_f, use_container_width=True, hide_index=True)


# -----------------------------------------------------------------------------
# Baseflow evidence tab
# -----------------------------------------------------------------------------

with baseflow_tab:

    st.caption("This section follows the baseflow question and emphasizes juvenile responses.")
    st.caption(
        "The time series is short, so these results should be read as cautious evidence rather than strong causal proof."
    )

    show_section_config(
        [
            "baseflow_model.response",
            "baseflow_model.predictor_source",
            "baseflow_model.window_name",
            "baseflow_model.predictor_metric",
            "baseflow_model.lag_years",
            "baseflow_model.effort_mode",
            "baseflow.phenology.fixed_mmdd",
        ]
    )

    figure_cols = st.columns(2)
    used_static = False
    with figure_cols[0]:
        st.subheader("Age-0 response")
        if FIGURE_FILES["Baseflow scatter (age-0)"].exists():
            st.image(str(FIGURE_FILES["Baseflow scatter (age-0)"]), caption="Baseflow scatter: age-0")
            used_static = True
        elif annual_f is not None and not annual_f.empty and preferred_baseflow_col and {preferred_baseflow_col, "N_age0_anchored"}.issubset(annual_f.columns):
            draw_scatter(
                annual_f.dropna(subset=[preferred_baseflow_col, "N_age0_anchored"]),
                x=preferred_baseflow_col,
                y="N_age0_anchored",
                color="reach",
                title=f"Age-0 vs {nice_predictor_label(preferred_baseflow_col)}",
                tooltip=choose_existing_cols(annual_f, ["year", "reach", preferred_baseflow_col, "N_age0_anchored", "n_events"]),
            )
        else:
            show_missing("baseflow age-0 panel")

    with figure_cols[1]:
        st.subheader("Age-1 response")
        if FIGURE_FILES["Baseflow scatter (age-1)"].exists():
            st.image(str(FIGURE_FILES["Baseflow scatter (age-1)"]), caption="Baseflow scatter: age-1")
            used_static = True
        elif annual_f is not None and not annual_f.empty and preferred_baseflow_col and {preferred_baseflow_col, "N_age1_anchored"}.issubset(annual_f.columns):
            draw_scatter(
                annual_f.dropna(subset=[preferred_baseflow_col, "N_age1_anchored"]),
                x=preferred_baseflow_col,
                y="N_age1_anchored",
                color="reach",
                title=f"Age-1 vs {nice_predictor_label(preferred_baseflow_col)}",
                tooltip=choose_existing_cols(annual_f, ["year", "reach", preferred_baseflow_col, "N_age1_anchored", "n_events"]),
            )
        else:
            show_missing("baseflow age-1 panel")

    if not used_static and preferred_baseflow_col:
        st.caption(f"Simple live charts are using **{nice_predictor_label(preferred_baseflow_col)}**.")

    st.subheader("Baseflow model results")
    if baseflow_models_f is None or baseflow_models_f.empty:
        show_missing("baseflow_models")
    else:
        st.dataframe(baseflow_models_f, use_container_width=True, hide_index=True)

    if show_exploratory:
        with st.expander("Baseflow appendix detail", expanded=False):
            if baseflow_windows_used_f is not None and not baseflow_windows_used_f.empty:
                st.markdown("**Window metadata used in this run**")
                st.dataframe(baseflow_windows_used_f, use_container_width=True, hide_index=True)

            if explore_baseflow_annual_f is not None and not explore_baseflow_annual_f.empty:
                val_cols = [c for c in explore_baseflow_annual_f.columns if c not in {"year", "station_id"}]
                if val_cols:
                    bfa = explore_baseflow_annual_f.rename(columns={val_cols[0]: "value"}).copy()
                    bfa["group"] = bfa["station_id"].astype(str) if "station_id" in bfa.columns else "baseflow"
                    draw_line_chart(
                        bfa,
                        x="year",
                        y="value",
                        color="group",
                        title="Annual baseflow time series",
                        tooltip=choose_existing_cols(bfa, ["year", "group", "value"]),
                        x_type="O",
                    )
                st.dataframe(explore_baseflow_annual_f, use_container_width=True, hide_index=True)


# -----------------------------------------------------------------------------
# ML exploration tab
# -----------------------------------------------------------------------------

with ml_tab:
    st.caption("This section shows the ML prediction outputs from the pipeline.")
    st.caption("These results are exploratory and should not be interpreted as causal evidence.")
    show_section_config(
        [
            "ml.enabled",
            "ml.min_years_required",
            "ml.model",
            "ml.time_split_year",
        ]
    )

    ml_cols = st.columns([1.1, 0.9])
    with ml_cols[0]:
        st.subheader("ML model performance")
        if ml_metrics_f is not None and not ml_metrics_f.empty:
            st.dataframe(ml_metrics_f, use_container_width=True, hide_index=True)
        else:
            show_missing("ml_metrics")

    with ml_cols[1]:
        st.subheader("Predicted vs observed")
        if ml_predictions_f is not None and not ml_predictions_f.empty:
            draw_pred_vs_obs_chart(ml_predictions_f)
        else:
            show_missing("ml_predictions")

    if ml_predictions_f is not None and not ml_predictions_f.empty:
        st.dataframe(ml_predictions_f, use_container_width=True, hide_index=True)

    if ml_coefficients_f is not None and not ml_coefficients_f.empty:
        with st.expander("Coefficient table", expanded=False):
            st.dataframe(ml_coefficients_f, use_container_width=True, hide_index=True)

    ml_fig_cols = st.columns(2)
    with ml_fig_cols[0]:
        if FIGURE_FILES["ML predicted vs observed (age-0)"].exists():
            st.image(str(FIGURE_FILES["ML predicted vs observed (age-0)"]), caption="ML predicted vs observed: age-0")
    with ml_fig_cols[1]:
        if FIGURE_FILES["ML predicted vs observed (age-1 lag1)"].exists():
            st.image(str(FIGURE_FILES["ML predicted vs observed (age-1 lag1)"]), caption="ML predicted vs observed: age-1 lag1")


# -----------------------------------------------------------------------------
# Appendix tab
# -----------------------------------------------------------------------------

with appendix_tab:

    with st.expander("Full config snapshot", expanded=False):
        st.code(yaml.safe_dump(CFG, sort_keys=False), language="yaml")

    with st.expander("Detailed annual metrics table", expanded=False):
        if annual_f is None or annual_f.empty:
            show_missing("annual_metrics_year_reach")
        else:
            st.dataframe(annual_f, use_container_width=True, hide_index=True)

    with st.expander("File availability", expanded=False):
        st.dataframe(FILE_STATUS, use_container_width=True, hide_index=True)
        fig_rows = pd.DataFrame(
            [
                {
                    "figure": name,
                    "present": path.exists(),
                    "path": str(path.relative_to(ROOT)) if path.exists() else str(path),
                }
                for name, path in FIGURE_FILES.items()
            ]
        )
        st.dataframe(fig_rows, use_container_width=True, hide_index=True)
        if DATA.get("explore_status") is not None and not DATA["explore_status"].empty:
            st.markdown("**Explore-step status**")
            st.dataframe(DATA["explore_status"], use_container_width=True, hide_index=True)
