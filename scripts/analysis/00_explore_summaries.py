#!/usr/bin/env python3
"""00_explore_summaries.py

Purpose:
Build a small set of exploratory tables and figures from the processed Brown
Trout data.

This is a descriptive step. It provides quick checks, simple year-by-year
context, and dashboard-ready outputs before the main analysis results are
interpreted.

Inputs (preferred):
  data/processed/analysis_master.parquet
  data/processed/brown_trout_events.parquet
  data/processed/brown_trout_fish.parquet
  data/processed/baseflow_annual.parquet

Fallback input:
  data/interim/hydro_daily.parquet

Outputs:
  results/tables/explore_*.parquet
  results/figures/explore_*.png
  reports/00_explore_summaries.log
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

import pandas as pd

try:
    import yaml
except Exception as e:  # pragma: no cover
    raise SystemExit("Missing dependency: PyYAML. Install it (e.g., pip install pyyaml).") from e

try:
    import matplotlib.pyplot as plt
except Exception as e:  # pragma: no cover
    raise SystemExit("Missing dependency: matplotlib. Install it (e.g., pip install matplotlib).") from e


# -----------------------------------------------------------------------------
# Path and config helpers
# -----------------------------------------------------------------------------
def repo_root() -> Path:
    """Return the repository root for this script."""
    return Path(__file__).resolve().parents[2]


def load_config(root: Path) -> Dict[str, Any]:
    """Load project config from the standard config locations."""
    for p in (root / "config" / "config.yaml", root / "config.yaml"):
        if p.exists():
            with p.open("r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
    return {}


def ensure_dir(p: Path) -> None:
    """Create a directory if it does not already exist."""
    p.mkdir(parents=True, exist_ok=True)


def setup_logging(log_path: Path) -> None:
    """Set up file and console logging for the run."""
    ensure_dir(log_path.parent)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[logging.FileHandler(log_path, encoding="utf-8"), logging.StreamHandler()],
    )


# -----------------------------------------------------------------------------
# Small utility helpers
# -----------------------------------------------------------------------------
def first_col(df: pd.DataFrame, candidates: Iterable[str]) -> Optional[str]:
    """Return the first matching column name from a candidate list."""
    for c in candidates:
        if c in df.columns:
            return c
    return None


def atomic_write_parquet(df: pd.DataFrame, out_path: Path) -> None:
    """Write a parquet file through a temporary file, then replace the target."""
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(out_path)


def to_year(series: pd.Series) -> pd.Series:
    """Convert a date-like series to calendar year values."""
    dt = pd.to_datetime(series, errors="coerce")
    return dt.dt.year


def classify_reach(site_id: Any, zion_ids: set[str], non_zion_ids: set[str]) -> str:
    """Classify a site ID as Zion or non-Zion."""
    s = "" if site_id is None else str(site_id)
    if s in zion_ids:
        return "zion"
    if non_zion_ids and s in non_zion_ids:
        return "non_zion"
    # If there is no explicit non-Zion list, treat all other sites as non-Zion.
    return "non_zion"


# -----------------------------------------------------------------------------
# Baseflow helper
# -----------------------------------------------------------------------------
def compute_annual_baseflow_from_daily(hydro_daily: pd.DataFrame, metric: str) -> pd.DataFrame:
    """Compute one annual baseflow metric from daily hydro data.

    Supported metrics:
      - annual_min_daily_discharge_m3_per_s
      - p10
      - seven_day_min

    Output columns:
      station_id (if present), year, <metric>
    """
    date_col = first_col(hydro_daily, ["date", "datetime", "dt"])
    q_col = first_col(hydro_daily, ["discharge_m3_per_s", "q", "discharge"])
    if date_col is None or q_col is None:
        return pd.DataFrame()

    df = hydro_daily[[c for c in ["station_id", date_col, q_col] if c in hydro_daily.columns]].copy()
    df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
    df["year"] = df[date_col].dt.year
    df["q"] = pd.to_numeric(df[q_col], errors="coerce")
    df = df.dropna(subset=["year", "q"])

    group_keys = ["year"] + (["station_id"] if "station_id" in df.columns else [])

    if metric == "p10":
        out = df.groupby(group_keys, as_index=False)["q"].quantile(0.10)
        return out.rename(columns={"q": metric})

    if metric == "seven_day_min":
        if "station_id" in df.columns:
            out_rows = []
            for sid, g in df.sort_values(date_col).groupby("station_id"):
                g = g.sort_values(date_col)
                g["q7"] = g["q"].rolling(7, min_periods=7).mean()
                gg = g.dropna(subset=["q7"]).groupby("year", as_index=False)["q7"].min()
                gg["station_id"] = sid
                out_rows.append(gg)
            if not out_rows:
                return pd.DataFrame()
            out = pd.concat(out_rows, ignore_index=True)
            out = out.rename(columns={"q7": metric})
            return out[["station_id", "year", metric]]

        df = df.sort_values(date_col)
        df["q7"] = df["q"].rolling(7, min_periods=7).mean()
        out = df.dropna(subset=["q7"]).groupby("year", as_index=False)["q7"].min()
        return out.rename(columns={"q7": metric})[["year", metric]]

    # Default metric: annual minimum daily discharge.
    out = df.groupby(group_keys, as_index=False)["q"].min().rename(columns={"q": metric})
    cols = (["station_id"] if "station_id" in out.columns else []) + ["year", metric]
    return out[cols]


# -----------------------------------------------------------------------------
# Plot helpers
# -----------------------------------------------------------------------------
def plot_lines_by_group(df: pd.DataFrame, x: str, y: str, group: str, title: str, out_path: Path) -> None:
    """Save a simple line plot split by group."""
    if df.empty:
        return
    ensure_dir(out_path.parent)

    fig = plt.figure()
    ax = fig.add_subplot(111)

    for g, sub in df.sort_values(x).groupby(group):
        ax.plot(sub[x], sub[y], marker="o", label=str(g))

    ax.set_title(title)
    ax.set_xlabel(x)
    ax.set_ylabel(y)
    ax.legend()
    fig.tight_layout()
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


def plot_year_boxplot(lengths: pd.DataFrame, year_col: str, len_col: str, title: str, out_path: Path) -> None:
    """Save one boxplot of lengths split by year."""
    if lengths.empty:
        return
    ensure_dir(out_path.parent)

    years = sorted(pd.to_numeric(lengths[year_col], errors="coerce").dropna().astype(int).unique().tolist())
    data = [
        pd.to_numeric(lengths.loc[lengths[year_col] == y, len_col], errors="coerce").dropna().values
        for y in years
    ]
    if not any(len(x) for x in data):
        return

    fig = plt.figure()
    ax = fig.add_subplot(111)
    ax.boxplot(data, labels=[str(y) for y in years], showfliers=False)
    ax.set_title(title)
    ax.set_xlabel("year")
    ax.set_ylabel(len_col)
    fig.tight_layout()
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


# -----------------------------------------------------------------------------
# Main run
# -----------------------------------------------------------------------------
def main() -> int:
    """Build exploratory tables, figures, and a run-status table."""
    root = repo_root()
    cfg = load_config(root)

    # Read path settings and fall back to standard project folders.
    paths = (cfg.get("paths") or {}) if isinstance(cfg, dict) else {}
    interim_dir = root / paths.get("interim_dir", "data/interim")
    processed_dir = root / paths.get("processed_dir", "data/processed")
    results_tables = root / paths.get("results_tables", "results/tables")
    results_figures = root / paths.get("results_figures", "results/figures")
    reports_dir = root / paths.get("reports_dir", "reports")

    setup_logging(reports_dir / "00_explore_summaries.log")

    # Read analysis settings used by this script.
    project = (cfg.get("project") or {}) if isinstance(cfg, dict) else {}
    sites = (cfg.get("sites") or {}) if isinstance(cfg, dict) else {}
    baseflow_cfg = (cfg.get("baseflow") or {}) if isinstance(cfg, dict) else {}

    y_min = int(project.get("analysis_year_min", 2017))
    y_max = int(project.get("analysis_year_max", 2023))
    target_species = project.get("target_species_code", None)

    zion_ids = set((sites.get("zion_line_site_ids") or []) if isinstance(sites, dict) else [])
    non_zion_ids = set((sites.get("non_zion_site_ids") or []) if isinstance(sites, dict) else [])

    baseflow_metric = str(baseflow_cfg.get("metric", "annual_min_daily_discharge_m3_per_s"))

    ensure_dir(results_tables)
    ensure_dir(results_figures)

    logging.info("Repo root: %s", root)
    logging.info("Processed: %s", processed_dir)
    logging.info("Interim:   %s", interim_dir)

    # Track which inputs and outputs were used, skipped, or filled by fallback.
    status_rows = []

    # -------------------------------------------------------------------------
    # Load inputs
    # -------------------------------------------------------------------------
    master_path = processed_dir / "analysis_master.parquet"
    events_path = processed_dir / "brown_trout_events.parquet"
    fish_path = processed_dir / "brown_trout_fish.parquet"
    baseflow_path = processed_dir / "baseflow_annual.parquet"

    master = pd.read_parquet(master_path) if master_path.exists() else pd.DataFrame()
    status_rows.append(
        {"item": "analysis_master", "status": "OK" if not master.empty else "MISSING", "detail": str(master_path.relative_to(root))}
    )

    events = pd.read_parquet(events_path) if events_path.exists() else pd.DataFrame()
    fish = pd.read_parquet(fish_path) if fish_path.exists() else pd.DataFrame()

    # Use analysis_master as a fallback when dedicated event or fish tables are missing.
    if events.empty and not master.empty:
        events = master.copy()
        status_rows.append({"item": "brown_trout_events", "status": "FALLBACK", "detail": "using analysis_master"})
    elif not events.empty:
        status_rows.append({"item": "brown_trout_events", "status": "OK", "detail": str(events_path.relative_to(root))})
    else:
        status_rows.append({"item": "brown_trout_events", "status": "MISSING", "detail": str(events_path.relative_to(root))})

    if fish.empty and not master.empty:
        fish = master.copy()
        status_rows.append({"item": "brown_trout_fish", "status": "FALLBACK", "detail": "using analysis_master"})
    elif not fish.empty:
        status_rows.append({"item": "brown_trout_fish", "status": "OK", "detail": str(fish_path.relative_to(root))})
    else:
        status_rows.append({"item": "brown_trout_fish", "status": "MISSING", "detail": str(fish_path.relative_to(root))})

    # -------------------------------------------------------------------------
    # Build event summaries by year and reach
    # -------------------------------------------------------------------------
    if not events.empty:
        ev_date = first_col(events, ["date", "event_date", "datetime", "dt"])
        ev_year = first_col(events, ["year"]) or ("year" if ev_date else None)
        site_col = first_col(events, ["site_id", "site", "sitecode", "site_code"])

        ev = events.copy()

        # Create a usable year column from either a year field or a date field.
        if ev_year == "year" and "year" not in ev.columns and ev_date:
            ev["year"] = to_year(ev[ev_date])
        elif ev_year and ev_year != "year":
            ev["year"] = pd.to_numeric(ev[ev_year], errors="coerce")

        # Assign reach labels from configured site IDs when possible.
        if site_col:
            ev["reach"] = ev[site_col].apply(lambda x: classify_reach(x, zion_ids, non_zion_ids))
        else:
            ev["reach"] = "all"

        ev = ev.dropna(subset=["year"])
        ev["year"] = ev["year"].astype(int)
        ev = ev[(ev["year"] >= y_min) & (ev["year"] <= y_max)]

        events_by_year = (
            ev.groupby(["year", "reach"], as_index=False)
            .size()
            .rename(columns={"size": "n_events"})
            .sort_values(["year", "reach"])
        )

        atomic_write_parquet(events_by_year, results_tables / "explore_events_by_year.parquet")
        plot_lines_by_group(
            events_by_year,
            x="year",
            y="n_events",
            group="reach",
            title="Sampling events per year",
            out_path=results_figures / "explore_sampling_events_per_year.png",
        )
        status_rows.append({"item": "events_by_year", "status": "OK", "detail": "explore_events_by_year.parquet"})
    else:
        events_by_year = pd.DataFrame()
        status_rows.append({"item": "events_by_year", "status": "SKIP", "detail": "no events table"})

    # -------------------------------------------------------------------------
    # Build fish summaries by year and reach
    # -------------------------------------------------------------------------
    fish_by_year = pd.DataFrame()
    length_summary = pd.DataFrame()

    if not fish.empty:
        f = fish.copy()

        # Find usable columns. Keep this permissive because source tables may vary.
        f_date = first_col(f, ["date", "event_date", "datetime", "dt"])
        f_year_src = first_col(f, ["year"]) or ("year" if f_date else None)
        f_site = first_col(f, ["site_id", "site", "sitecode", "site_code"])
        f_len = first_col(f, ["length_mm", "length", "fork_length_mm", "total_length_mm"])
        f_count = first_col(f, ["count", "n", "number"])
        f_fish_id = first_col(f, ["fish_id", "id"])
        f_species = first_col(f, ["species_code", "species", "sp_code"])

        # Create a usable year column.
        if "year" not in f.columns:
            if f_year_src == "year" and f_date:
                f["year"] = to_year(f[f_date])
            elif f_year_src and f_year_src != "year":
                f["year"] = pd.to_numeric(f[f_year_src], errors="coerce")
        f = f.dropna(subset=["year"])
        f["year"] = pd.to_numeric(f["year"], errors="coerce").astype("Int64")
        f = f.dropna(subset=["year"])
        f["year"] = f["year"].astype(int)
        f = f[(f["year"] >= y_min) & (f["year"] <= y_max)]

        # Assign reach labels if they are not already present.
        if "reach" not in f.columns:
            if f_site:
                f["reach"] = f[f_site].apply(lambda x: classify_reach(x, zion_ids, non_zion_ids))
            else:
                f["reach"] = "all"

        # Filter to the target species when both a target and species column exist.
        if target_species is not None and f_species:
            sp = pd.to_numeric(f[f_species], errors="coerce")
            f = f.loc[sp == float(target_species)].copy()

        # Use a count field when present. Otherwise treat each row as one observation.
        if f_count:
            n_obs = pd.to_numeric(f[f_count], errors="coerce")
            f["n_obs"] = n_obs.fillna(1).clip(lower=0)
        else:
            f["n_obs"] = 1

        # Track whether a usable length value is available for each row.
        f["has_length"] = False
        if f_len:
            f["length_mm"] = pd.to_numeric(f[f_len], errors="coerce")
            f["has_length"] = f["length_mm"].notna()

        agg = {"n_obs": "sum", "has_length": "sum"}
        if f_fish_id:
            f["_fish_id_nn"] = f[f_fish_id].notna()
            agg["_fish_id_nn"] = "sum"

        fish_by_year = (
            f.groupby(["year", "reach"], as_index=False)
            .agg(agg)
            .rename(columns={"n_obs": "n_fish_obs", "has_length": "n_with_length", "_fish_id_nn": "n_with_fish_id"})
            .sort_values(["year", "reach"])
        )

        atomic_write_parquet(fish_by_year, results_tables / "explore_fish_by_year.parquet")
        plot_lines_by_group(
            fish_by_year,
            x="year",
            y="n_fish_obs",
            group="reach",
            title="Observed Brown Trout counts per year",
            out_path=results_figures / "explore_brown_trout_counts_per_year.png",
        )

        # Build yearly length summaries when a usable length column exists.
        if f_len:
            lf = f.loc[f["has_length"], ["year", "reach", "length_mm"]].copy()

            def p(q: float):
                """Return a quantile function for groupby aggregation."""
                return lambda s: float(s.quantile(q))

            length_summary = (
                lf.groupby(["year", "reach"], as_index=False)["length_mm"]
                .agg(
                    n="size",
                    mean="mean",
                    median="median",
                    sd="std",
                    p10=p(0.10),
                    p90=p(0.90),
                    min="min",
                    max="max",
                )
                .sort_values(["year", "reach"])
            )
            atomic_write_parquet(length_summary, results_tables / "explore_length_summary.parquet")

            # Write one boxplot per observed reach.
            for reach_name in sorted(lf["reach"].unique().tolist()):
                sub = lf[lf["reach"] == reach_name]
                plot_year_boxplot(
                    sub,
                    year_col="year",
                    len_col="length_mm",
                    title=f"Length distributions by year ({reach_name})",
                    out_path=results_figures / f"explore_length_boxplot_{reach_name}.png",
                )

        status_rows.append({"item": "fish_by_year", "status": "OK", "detail": "explore_fish_by_year.parquet"})
        status_rows.append(
            {"item": "length_summary", "status": "OK" if not length_summary.empty else "SKIP", "detail": "explore_length_summary.parquet"}
        )
    else:
        status_rows.append({"item": "fish_by_year", "status": "SKIP", "detail": "no fish table"})
        status_rows.append({"item": "length_summary", "status": "SKIP", "detail": "no fish table"})

    # -------------------------------------------------------------------------
    # Build annual baseflow summary
    # -------------------------------------------------------------------------
    baseflow_annual = pd.DataFrame()

    if baseflow_path.exists():
        bf = pd.read_parquet(baseflow_path)
        y_col = first_col(bf, ["year"])

        if y_col is None:
            status_rows.append({"item": "baseflow_annual", "status": "SKIP", "detail": "baseflow_annual missing year"})
        else:
            # Prefer the configured metric. Otherwise fall back to another usable numeric column.
            if baseflow_metric in bf.columns:
                bf_val = baseflow_metric
            elif "baseflow" in bf.columns:
                bf_val = "baseflow"
            else:
                cand = [c for c in bf.columns if c not in {y_col, "station_id"}]
                bf_val = next((c for c in cand if pd.api.types.is_numeric_dtype(bf[c])), cand[0] if cand else None)

            if bf_val is None:
                status_rows.append({"item": "baseflow_annual", "status": "SKIP", "detail": "no baseflow metric column found"})
            else:
                cols = (["station_id"] if "station_id" in bf.columns else []) + [y_col, bf_val]
                baseflow_annual = bf[cols].copy()
                baseflow_annual = baseflow_annual.rename(columns={y_col: "year", bf_val: baseflow_metric})
                baseflow_annual["year"] = pd.to_numeric(baseflow_annual["year"], errors="coerce")
                baseflow_annual = baseflow_annual.dropna(subset=["year"]).copy()
                baseflow_annual["year"] = baseflow_annual["year"].astype(int)
                baseflow_annual = baseflow_annual[(baseflow_annual["year"] >= y_min) & (baseflow_annual["year"] <= y_max)]

                atomic_write_parquet(baseflow_annual, results_tables / "explore_baseflow_annual.parquet")

                if "station_id" in baseflow_annual.columns:
                    plot_df = baseflow_annual.rename(columns={"station_id": "group", baseflow_metric: "value"})
                else:
                    plot_df = baseflow_annual.assign(group="baseflow").rename(columns={baseflow_metric: "value"})

                plot_lines_by_group(
                    plot_df,
                    x="year",
                    y="value",
                    group="group",
                    title=f"Annual baseflow ({baseflow_metric})",
                    out_path=results_figures / "explore_baseflow_timeseries.png",
                )

                status_rows.append({"item": "baseflow_annual", "status": "OK", "detail": str(baseflow_path.relative_to(root))})
    else:
        # Fall back to hydro_daily when the annual baseflow table is missing.
        hd_path = interim_dir / "hydro_daily.parquet"
        if hd_path.exists():
            hd = pd.read_parquet(hd_path)
            baseflow_annual = compute_annual_baseflow_from_daily(hd, metric=baseflow_metric)

            if baseflow_annual.empty:
                status_rows.append({"item": "baseflow_annual", "status": "SKIP", "detail": "could not compute from hydro_daily"})
            else:
                baseflow_annual = baseflow_annual[(baseflow_annual["year"] >= y_min) & (baseflow_annual["year"] <= y_max)]
                atomic_write_parquet(baseflow_annual, results_tables / "explore_baseflow_annual.parquet")

                if "station_id" in baseflow_annual.columns:
                    plot_df = baseflow_annual.rename(columns={"station_id": "group", baseflow_metric: "value"})
                else:
                    plot_df = baseflow_annual.assign(group="baseflow").rename(columns={baseflow_metric: "value"})

                plot_lines_by_group(
                    plot_df,
                    x="year",
                    y="value",
                    group="group",
                    title=f"Annual baseflow ({baseflow_metric})",
                    out_path=results_figures / "explore_baseflow_timeseries.png",
                )

                status_rows.append({"item": "baseflow_annual", "status": "OK", "detail": "computed from interim/hydro_daily.parquet"})
        else:
            status_rows.append({"item": "baseflow_annual", "status": "SKIP", "detail": "missing baseflow_annual + hydro_daily"})

    # -------------------------------------------------------------------------
    # Write status and print a short run summary
    # -------------------------------------------------------------------------
    status = pd.DataFrame(status_rows)
    atomic_write_parquet(status, results_tables / "explore_status.parquet")

    yrs_ev = sorted(events_by_year["year"].unique().tolist()) if not events_by_year.empty else []
    yrs_fi = sorted(fish_by_year["year"].unique().tolist()) if not fish_by_year.empty else []
    yrs_bf = sorted(baseflow_annual["year"].unique().tolist()) if not baseflow_annual.empty else []

    print(f"[explore] years={y_min}–{y_max} target_species={target_species}")
    print(f"[explore] events_by_year rows={len(events_by_year)} years={yrs_ev}")
    print(f"[explore] fish_by_year   rows={len(fish_by_year)} years={yrs_fi}")
    print(f"[explore] baseflow       rows={len(baseflow_annual)} years={yrs_bf} metric={baseflow_metric}")
    print(f"[explore] wrote tables:  {results_tables.relative_to(root)}")
    print(f"[explore] wrote figures: {results_figures.relative_to(root)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
