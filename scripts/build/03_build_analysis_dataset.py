#!/usr/bin/env python3
"""
03_build_analysis_dataset.py

Purpose:
  Build the main analysis-ready datasets from the validated interim tables.

This script moves the project from interim workbook-style tables to processed
Brown Trout analysis tables. It:
  - filters fish records to the target species
  - adds year and reach labels
  - keeps only measured fish records for fish-level analysis
  - builds annual and windowed baseflow tables
  - writes a joined master table for downstream steps

Run:
  python scripts/build/03_build_analysis_dataset.py

Inputs (from data/interim/, produced by 01_ingest_excel.py):
  - events.parquet
  - sites.parquet
  - fish_catch.parquet
  - hydro_annual_extremes.parquet (preferred) OR hydro_daily.parquet (fallback)
  - hydro_stations.parquet (optional, improves station selection)

Outputs (to data/processed/):
  - brown_trout_fish.parquet
  - brown_trout_events.parquet
  - baseflow_annual.parquet
  - baseflow_windows.parquet
  - analysis_master.parquet

Log:
  - reports/03_build_analysis_dataset.log
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import pandas as pd

try:
    import yaml  # PyYAML
except Exception as e:  # pragma: no cover
    raise SystemExit("Missing dependency: PyYAML. Install it (e.g., pip install pyyaml).") from e


def repo_root() -> Path:
    """
    Purpose:
      Return the repository root from this script location.
    """
    return Path(__file__).resolve().parents[2]


def load_config(root: Path) -> Dict[str, Any]:
    """
    Purpose:
      Load the project config file.

    Notes:
      Prefer config/config.yaml, but allow root/config.yaml as a fallback.
    """
    for p in (root / "config" / "config.yaml", root / "config.yaml"):
        if p.exists():
            with p.open("r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
    return {}


def ensure_dir(p: Path) -> None:
    """
    Purpose:
      Create a directory if it does not already exist.
    """
    p.mkdir(parents=True, exist_ok=True)


def setup_logging(log_path: Path) -> None:
    """
    Purpose:
      Set up file and console logging for this script.
    """
    ensure_dir(log_path.parent)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[logging.FileHandler(log_path, encoding="utf-8"), logging.StreamHandler()],
    )


def atomic_write_parquet(df: pd.DataFrame, out_path: Path) -> None:
    """
    Purpose:
      Write a Parquet file through a temporary file, then replace the target.

    Why:
      This avoids leaving a partially written output if the write is interrupted.
    """
    ensure_dir(out_path.parent)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(out_path)


def read_table(interim_dir: Path, name: str) -> Optional[pd.DataFrame]:
    """
    Purpose:
      Read one interim Parquet table if it exists.

    Returns:
      The table as a DataFrame, or None if the file is missing.
    """
    p = interim_dir / f"{name}.parquet"
    if not p.exists():
        return None
    return pd.read_parquet(p)


def pick_metric_column(df: pd.DataFrame, metric: str) -> Optional[str]:
    """
    Purpose:
      Find the best matching column for a requested baseflow metric.

    Notes:
      This allows small naming differences between config values and table columns.
    """
    if metric in df.columns:
        return metric

    cand = metric
    for prefix in ("annual_", "yearly_"):
        if cand.startswith(prefix):
            cand = cand[len(prefix) :]
    if cand in df.columns:
        return cand

    hits = [c for c in df.columns if c.lower() == cand.lower()]
    if hits:
        return hits[0]

    return None


def choose_station(
    base: pd.DataFrame,
    hydro_stations: Optional[pd.DataFrame],
    watershed_ids: pd.Series,
) -> Tuple[pd.DataFrame, Optional[str]]:
    """
    Purpose:
      Choose one hydro station for the study watershed.

    Rule:
      Use the station with the best year coverage.
      If coverage ties, choose the smallest station_id.
    """
    if base.empty or "station_id" not in base.columns:
        return base, None

    candidate_ids = None
    if hydro_stations is not None and "station_id" in hydro_stations.columns and "watershed_id" in hydro_stations.columns:
        ws = set(watershed_ids.dropna().astype(str).unique().tolist())
        if ws:
            cand = hydro_stations[hydro_stations["watershed_id"].astype(str).isin(ws)]
            if not cand.empty:
                candidate_ids = set(cand["station_id"].astype(str).unique().tolist())

    base2 = base.copy()
    base2["station_id"] = base2["station_id"].astype(str)

    if candidate_ids:
        base2 = base2[base2["station_id"].isin(candidate_ids)]

    if base2.empty:
        return base2, None

    coverage = base2.groupby("station_id")["year"].nunique().sort_values(ascending=False)
    best_station = sorted(coverage[coverage == coverage.iloc[0]].index.tolist())[0]
    return base2[base2["station_id"] == best_station].copy(), best_station


def choose_station_from_daily(
    hydro_daily: pd.DataFrame,
    hydro_stations: Optional[pd.DataFrame],
    watershed_ids: pd.Series,
    y_min: int,
    y_max: int,
) -> Tuple[pd.DataFrame, Optional[str]]:
    """
    Purpose:
      Choose one hydro station from daily flow data.

    Rule:
      Use the same watershed filter and best-coverage rule used for annual data.
    """
    if hydro_daily.empty or "station_id" not in hydro_daily.columns or "date" not in hydro_daily.columns:
        return hydro_daily, None

    hd = hydro_daily.copy()
    hd["date"] = pd.to_datetime(hd["date"], errors="coerce")
    hd = hd.dropna(subset=["date"]).copy()
    hd["year"] = hd["date"].dt.year.astype("Int64")
    hd = hd[(hd["year"] >= y_min) & (hd["year"] <= y_max)].copy()
    if hd.empty:
        return hd, None

    candidate_ids = None
    if hydro_stations is not None and {"station_id", "watershed_id"}.issubset(set(hydro_stations.columns)):
        ws = set(watershed_ids.dropna().astype(str).unique().tolist())
        if ws:
            cand = hydro_stations[hydro_stations["watershed_id"].astype(str).isin(ws)]
            if not cand.empty:
                candidate_ids = set(cand["station_id"].astype(str).unique().tolist())

    hd["station_id"] = hd["station_id"].astype(str)
    if candidate_ids:
        hd = hd[hd["station_id"].isin(candidate_ids)].copy()

    if hd.empty:
        return hd, None

    coverage = hd.groupby("station_id")["year"].nunique().sort_values(ascending=False)
    best_station = sorted(coverage[coverage == coverage.iloc[0]].index.tolist())[0]
    return hd[hd["station_id"] == best_station].copy(), best_station


def compute_baseflow_annual(
    cfg: Dict[str, Any],
    hydro_annual: Optional[pd.DataFrame],
    hydro_daily: Optional[pd.DataFrame],
    hydro_stations: Optional[pd.DataFrame],
    watershed_ids: pd.Series,
    y_min: int,
    y_max: int,
) -> pd.DataFrame:
    """
    Purpose:
      Build the annual baseflow table.

    Order:
      1. Use hydro_annual_extremes if available.
      2. Otherwise compute the metric from hydro_daily.
      3. Choose one station with the best year coverage.
      4. Fill missing annual values from daily data when coverage is good enough.
    """
    base_cfg = (cfg.get("baseflow") or {}) if isinstance(cfg, dict) else {}
    metric = str(base_cfg.get("metric", "min_daily_discharge_m3_per_s"))
    max_missing = float(base_cfg.get("max_missing_frac", 0.10))

    out = pd.DataFrame(columns=["year", "station_id", "metric", "baseflow"])

    # Step 1: prefer precomputed annual hydro summaries.
    if hydro_annual is not None and not hydro_annual.empty:
        if "year" in hydro_annual.columns and "station_id" in hydro_annual.columns:
            col = pick_metric_column(hydro_annual, metric)
            if col is None:
                logging.warning(
                    "Baseflow metric '%s' not found in hydro_annual_extremes; columns=%s",
                    metric,
                    list(hydro_annual.columns),
                )
            else:
                df = hydro_annual[["station_id", "year", col]].copy()
                df["year"] = pd.to_numeric(df["year"], errors="coerce").astype("Int64")
                df["baseflow"] = pd.to_numeric(df[col], errors="coerce")
                out = df[["year", "station_id"]].copy()
                out["metric"] = metric
                out["baseflow"] = df["baseflow"].astype("float64")

    # Step 2: fall back to daily flow if needed.
    if out.empty and hydro_daily is not None and not hydro_daily.empty:
        if {"station_id", "date", "discharge_m3_per_s"}.issubset(set(hydro_daily.columns)):
            hd = hydro_daily.copy()
            hd["date"] = pd.to_datetime(hd["date"], errors="coerce")
            hd = hd.dropna(subset=["date"])
            hd["year"] = hd["date"].dt.year.astype("Int64")
            hd["q"] = pd.to_numeric(hd["discharge_m3_per_s"], errors="coerce")

            m = metric.lower()
            if "seven_day" in m:
                hd = hd.sort_values(["station_id", "date"]).copy()
                hd["q7"] = hd.groupby("station_id")["q"].transform(lambda s: s.rolling(7, min_periods=7).mean())
                agg = hd.groupby(["station_id", "year"], dropna=False)["q7"].min().reset_index()
                out = agg.rename(columns={"q7": "baseflow"})
                out["metric"] = metric
            elif "p10" in m or "percentile_10" in m:
                agg = hd.groupby(["station_id", "year"], dropna=False)["q"].quantile(0.10).reset_index()
                out = agg.rename(columns={"q": "baseflow"})
                out["metric"] = metric
            else:
                agg = hd.groupby(["station_id", "year"], dropna=False)["q"].min().reset_index()
                out = agg.rename(columns={"q": "baseflow"})
                out["metric"] = metric
        else:
            logging.warning("hydro_daily is missing required columns; cannot compute baseflow.")

    # Keep the study year range and choose one station.
    if not out.empty:
        out = out.dropna(subset=["year"]).copy()
        out["year"] = out["year"].astype(int)
        out = out[(out["year"] >= y_min) & (out["year"] <= y_max)].copy()

        out, best_station = choose_station(out, hydro_stations, watershed_ids)
        if best_station:
            logging.info("Selected hydro station_id=%s for baseflow series.", best_station)

        out = out.sort_values("year").reset_index(drop=True)

        # Step 3: if annual data still have missing values, try filling from daily data.
        if (
            hydro_daily is not None
            and not hydro_daily.empty
            and {"station_id", "date", "discharge_m3_per_s"}.issubset(set(hydro_daily.columns))
            and "baseflow" in out.columns
            and out["baseflow"].isna().any()
            and "station_id" in out.columns
            and out["station_id"].notna().any()
        ):
            station_id = str(out["station_id"].dropna().iloc[0])
            years_need = out.loc[out["baseflow"].isna(), "year"].astype(int).unique().tolist()

            hd = hydro_daily.copy()
            hd["date"] = pd.to_datetime(hd["date"], errors="coerce")
            hd = hd.dropna(subset=["date"]).copy()
            hd["station_id"] = hd["station_id"].astype(str)
            hd = hd[hd["station_id"] == station_id].copy()
            hd["year"] = hd["date"].dt.year.astype("Int64")
            hd = hd[hd["year"].isin(years_need)].copy()
            hd["q"] = pd.to_numeric(hd["discharge_m3_per_s"], errors="coerce")

            if not hd.empty:
                m = metric.lower()

                # Expected number of days in each year (365 or 366).
                exp = (
                    hd[["year"]]
                    .drop_duplicates()
                    .assign(
                        n_days_expected=lambda d: d["year"].astype(int).apply(
                            lambda y: pd.Timestamp(year=y, month=12, day=31).dayofyear
                        )
                    )
                )

                # Coverage summary for each year.
                cov = (
                    hd.groupby("year", dropna=False)
                    .agg(
                        n_days_present=("date", lambda s: s.nunique()),
                        n_days_observed=("q", lambda s: s.notna().sum()),
                    )
                    .reset_index()
                )
                cov = cov.merge(exp, on="year", how="left")
                cov["missing_frac"] = 1.0 - (cov["n_days_observed"] / cov["n_days_expected"])

                # Compute the requested annual metric from daily flow.
                if "seven_day" in m:
                    hd = hd.sort_values("date").copy()
                    hd["q7"] = hd.groupby("year")["q"].transform(lambda s: s.rolling(7, min_periods=7).mean())
                    val = hd.groupby("year", dropna=False)["q7"].min().reset_index().rename(columns={"q7": "baseflow_daily"})
                elif "p10" in m or "percentile_10" in m:
                    val = hd.groupby("year", dropna=False)["q"].quantile(0.10).reset_index().rename(columns={"q": "baseflow_daily"})
                else:
                    val = hd.groupby("year", dropna=False)["q"].min().reset_index().rename(columns={"q": "baseflow_daily"})

                fill = cov.merge(val, on="year", how="left")
                fill.loc[fill["missing_frac"] > max_missing, "baseflow_daily"] = pd.NA

                out = out.merge(fill[["year", "baseflow_daily", "missing_frac", "n_days_observed"]], on="year", how="left")
                mask = out["baseflow"].isna() & out["baseflow_daily"].notna()
                if mask.any():
                    out.loc[mask, "baseflow"] = out.loc[mask, "baseflow_daily"]
                    logging.info("Filled %d annual baseflow values from daily (station_id=%s).", int(mask.sum()), station_id)
                out["filled_from_daily"] = mask

    return out


def _parse_emergence_dates(cfg: Dict[str, Any], root: Path, years: list[int]) -> Dict[int, pd.Timestamp]:
    """
    Purpose:
      Return one emergence date for each year.

    Supported modes:
      - fixed_mmdd: use the same month-day in every year
      - per_year_table: read year-specific dates from a CSV table
    """
    base_cfg = (cfg.get("baseflow") or {}) if isinstance(cfg, dict) else {}
    phen = (base_cfg.get("phenology") or {}) if isinstance(base_cfg, dict) else {}
    method = str(phen.get("emergence_method", "fixed_mmdd"))

    out: Dict[int, pd.Timestamp] = {}
    if method == "per_year_table":
        rel = phen.get("per_year_table_path", None)
        if rel:
            p = (root / str(rel)).resolve()
            if p.exists():
                try:
                    df = pd.read_csv(p)
                    if "year" in df.columns:
                        date_col = (
                            "emergence_date"
                            if "emergence_date" in df.columns
                            else ("date" if "date" in df.columns else None)
                        )
                        if date_col:
                            df["year"] = pd.to_numeric(df["year"], errors="coerce").astype("Int64")
                            df["_dt"] = pd.to_datetime(df[date_col], errors="coerce")
                            df = df.dropna(subset=["year", "_dt"]).copy()
                            for y, dt in zip(df["year"].astype(int).tolist(), df["_dt"].tolist()):
                                out[int(y)] = pd.Timestamp(dt).normalize()
                except Exception as e:
                    logging.warning("Failed to read emergence date table '%s': %s", p, e)

    if out:
        # Fill any remaining years with the fixed month-day value.
        fixed = str(phen.get("fixed_mmdd", "04-15"))
        mm, dd = fixed.split("-")
        for y in years:
            if y not in out:
                out[y] = pd.Timestamp(year=y, month=int(mm), day=int(dd))
        return out

    fixed = str(phen.get("fixed_mmdd", "04-15"))
    try:
        mm, dd = fixed.split("-")
        for y in years:
            out[y] = pd.Timestamp(year=y, month=int(mm), day=int(dd))
    except Exception:
        # Final fallback if the config date is malformed.
        for y in years:
            out[y] = pd.Timestamp(year=y, month=4, day=15)
    return out


def compute_baseflow_windows(
    cfg: Dict[str, Any],
    root: Path,
    hydro_daily: Optional[pd.DataFrame],
    hydro_stations: Optional[pd.DataFrame],
    watershed_ids: pd.Series,
    baseflow_annual: pd.DataFrame,
    y_min: int,
    y_max: int,
) -> pd.DataFrame:
    """
    Purpose:
      Build windowed low-flow metrics from daily hydro data.

    Notes:
      Each configured window is checked for coverage before metrics are calculated.
      The output always uses a consistent schema, even when it is empty.
    """
    base_cfg = (cfg.get("baseflow") or {}) if isinstance(cfg, dict) else {}
    windows = base_cfg.get("windows", []) if isinstance(base_cfg, dict) else []

    # Keep a stable schema so downstream steps can rely on these columns.
    base_cols = [
        "year",
        "station_id",
        "window_name",
        "start_date",
        "end_date",
        "emergence_date",
        "window_len_days",
        "end_offset_days",
        "n_days_expected",
        "n_days_present",
        "n_days_observed",
        "missing_frac",
        "status",
        "reason",
    ]

    metric_cols = []
    if isinstance(windows, list):
        for w in windows:
            mets = (w or {}).get("metrics", []) if isinstance(w, dict) else []
            if isinstance(mets, list):
                metric_cols.extend([str(m) for m in mets])
    metric_cols = sorted(set([c for c in metric_cols if c]))

    if not isinstance(windows, list) or len(windows) == 0:
        return pd.DataFrame(columns=base_cols)

    if hydro_daily is None or hydro_daily.empty:
        logging.warning("hydro_daily not available; baseflow_windows will be empty.")
        return pd.DataFrame(columns=base_cols + metric_cols)

    req = {"station_id", "date", "discharge_m3_per_s"}
    if not req.issubset(set(hydro_daily.columns)):
        logging.warning("hydro_daily missing required columns %s; cannot compute baseflow windows.", sorted(req))
        return pd.DataFrame(columns=base_cols + metric_cols)

    # Prefer the same station used for annual baseflow so the hydro summaries match.
    station_id = None
    if (baseflow_annual is not None) and (not baseflow_annual.empty) and ("station_id" in baseflow_annual.columns):
        s = baseflow_annual["station_id"].dropna().astype(str).unique().tolist()
        if len(s) == 1:
            station_id = s[0]

    hd = hydro_daily.copy()
    hd["date"] = pd.to_datetime(hd["date"], errors="coerce")
    hd = hd.dropna(subset=["date"]).copy()
    hd["year"] = hd["date"].dt.year.astype("Int64")
    hd["q"] = pd.to_numeric(hd["discharge_m3_per_s"], errors="coerce")
    hd["station_id"] = hd["station_id"].astype(str)
    hd = hd[(hd["year"] >= y_min) & (hd["year"] <= y_max)].copy()

    if station_id is None:
        hd2, station_id = choose_station_from_daily(hd, hydro_stations, watershed_ids, y_min, y_max)
        if station_id:
            logging.info("Selected hydro station_id=%s for baseflow windows.", station_id)
        hd = hd2
    else:
        hd = hd[hd["station_id"] == station_id].copy()

    if hd.empty or station_id is None:
        return pd.DataFrame(columns=base_cols + metric_cols)

    hd = hd.sort_values(["station_id", "date"]).copy()
    hd["q7"] = hd.groupby("station_id")["q"].transform(lambda s: s.rolling(7, min_periods=7).mean())

    years = list(range(y_min, y_max + 1))
    emergence = _parse_emergence_dates(cfg, root, years)

    rows = []
    max_missing = float(base_cfg.get("max_missing_frac", 0.10))

    for y in years:
        em = emergence.get(y, None)
        if em is None:
            continue

        for w in windows:
            name = str(w.get("name", "window"))
            win_len = int(w.get("window_len_days", 30))
            end_off = int(w.get("end_offset_days", 0))
            metrics = w.get("metrics", ["seven_day_min", "p10", "min_daily"])
            if not isinstance(metrics, list):
                metrics = ["seven_day_min", "p10", "min_daily"]

            end_date = (pd.Timestamp(em) - pd.Timedelta(days=end_off)).normalize()
            start_date = (end_date - pd.Timedelta(days=win_len - 1)).normalize()

            n_expected = win_len
            h = hd[(hd["date"] >= start_date) & (hd["date"] <= end_date)].copy()
            n_present = int(len(h))
            n_observed = int(h["q"].notna().sum())
            missing_frac = 1.0 - (n_observed / n_expected) if n_expected > 0 else 1.0

            status = "OK"
            reason = ""
            if missing_frac > max_missing:
                status = "SKIP"
                reason = "missing_data"

            rec: Dict[str, Any] = {
                "year": y,
                "station_id": station_id,
                "window_name": name,
                "start_date": start_date,
                "end_date": end_date,
                "emergence_date": pd.Timestamp(em).normalize(),
                "window_len_days": win_len,
                "end_offset_days": end_off,
                "n_days_expected": n_expected,
                "n_days_present": n_present,
                "n_days_observed": n_observed,
                "missing_frac": float(missing_frac),
                "status": status,
                "reason": reason,
            }

            # Only calculate metrics when coverage is acceptable.
            if status != "OK" or h.empty:
                for m in metrics:
                    rec[str(m)] = pd.NA
            else:
                q = h["q"].dropna()
                for m in metrics:
                    m2 = str(m)
                    ml = m2.lower()
                    if m2 == "min_daily" or ml == "min":
                        rec[m2] = float(q.min()) if not q.empty else pd.NA
                    elif "p10" in ml or "percentile_10" in ml:
                        rec[m2] = float(q.quantile(0.10)) if not q.empty else pd.NA
                    elif "seven" in ml and "min" in ml:
                        q7 = h["q7"].dropna()
                        rec[m2] = float(q7.min()) if not q7.empty else pd.NA
                    else:
                        rec[m2] = pd.NA

            rows.append(rec)

    out = pd.DataFrame(rows)
    if not out.empty:
        out = out.sort_values(["year", "window_name"]).reset_index(drop=True)
    return out


def main() -> int:
    """
    Purpose:
      Run the full analysis-dataset build step.

    Main tasks:
      - load config and interim tables
      - build event and fish analysis tables
      - build annual and windowed baseflow tables
      - join fish records to annual baseflow
      - write processed outputs
    """
    root = repo_root()
    cfg = load_config(root)

    paths = (cfg.get("paths") or {}) if isinstance(cfg, dict) else {}
    interim_dir = root / paths.get("interim_dir", "data/interim")
    processed_dir = root / paths.get("processed_dir", "data/processed")
    reports_dir = root / paths.get("reports_dir", "reports")

    setup_logging(reports_dir / "03_build_analysis_dataset.log")

    if not interim_dir.exists():
        raise SystemExit(f"Interim directory not found: {interim_dir}")

    project = (cfg.get("project") or {}) if isinstance(cfg, dict) else {}
    sites_cfg = (cfg.get("sites") or {}) if isinstance(cfg, dict) else {}

    y_min = int(project.get("analysis_year_min", 2017))
    y_max = int(project.get("analysis_year_max", 2023))
    target_species = project.get("target_species_code", None)

    zion_ids = set((sites_cfg.get("zion_line_site_ids") or []))
    non_zion_ids = set((sites_cfg.get("non_zion_site_ids") or []))

    # Load the required interim tables.
    events = read_table(interim_dir, "events")
    sites = read_table(interim_dir, "sites")
    fish = read_table(interim_dir, "fish_catch")

    if events is None or sites is None or fish is None:
        missing = [n for n, t in [("events", events), ("sites", sites), ("fish_catch", fish)] if t is None]
        raise SystemExit(f"Missing required interim tables: {missing}. Expected in {interim_dir}.")

    # Load optional hydro tables.
    hydro_annual = read_table(interim_dir, "hydro_annual_extremes")
    hydro_daily = read_table(interim_dir, "hydro_daily")
    hydro_stations = read_table(interim_dir, "hydro_stations")

    # Build the event table, keep study years, and add reach labels.
    ev = events.copy()
    if {"event_id", "site_id", "date"}.difference(set(ev.columns)):
        raise SystemExit("events.parquet must include at least: event_id, site_id, date")

    ev["date"] = pd.to_datetime(ev["date"], errors="coerce")
    ev = ev.dropna(subset=["date"]).copy()
    ev["year"] = ev["date"].dt.year.astype(int)
    ev = ev[(ev["year"] >= y_min) & (ev["year"] <= y_max)].copy()

    st = sites.copy()
    if "site_id" not in st.columns:
        raise SystemExit("sites.parquet must include: site_id")

    evs = ev.merge(st, on="site_id", how="left", suffixes=("", "_site"))
    evs["reach"] = "other"
    evs.loc[evs["site_id"].isin(zion_ids), "reach"] = "zion_line"
    if non_zion_ids:
        evs.loc[evs["site_id"].isin(non_zion_ids), "reach"] = "non_zion"

    # Build the Brown Trout fish table and join event metadata.
    fc = fish.copy()
    if "event_id" not in fc.columns:
        raise SystemExit("fish_catch.parquet must include: event_id")

    sp_col = "species_code" if "species_code" in fc.columns else ("species" if "species" in fc.columns else None)
    if sp_col is None:
        raise SystemExit("fish_catch.parquet must include species_code (preferred) or species")

    if target_species is not None:
        fc[sp_col] = pd.to_numeric(fc[sp_col], errors="coerce")
        fc = fc[fc[sp_col] == int(target_species)].copy()

    keep_evs_cols = [c for c in ["event_id", "site_id", "date", "year", "reach"] if c in evs.columns]
    fc = fc.merge(evs[keep_evs_cols], on="event_id", how="left")

    # Keep fish rows linked to valid in-range events.
    if "year" in fc.columns:
        fc = fc.dropna(subset=["year"]).copy()
        fc["year"] = pd.to_numeric(fc["year"], errors="coerce").astype(int)

    # Keep only individually measured fish for length and age work.
    if "length_mm" in fc.columns:
        fc["length_mm"] = pd.to_numeric(fc["length_mm"], errors="coerce")
        fish_ind = fc.dropna(subset=["length_mm"]).copy()
    else:
        fish_ind = fc.iloc[0:0].copy()

    # Ensure every fish record has a stable unique identifier.
    fish_ind = fish_ind.reset_index(drop=False).rename(columns={"index": "_row"})
    if "fish_id" not in fish_ind.columns:
        fish_ind["fish_id"] = pd.NA

    fish_ind["fish_id"] = fish_ind["fish_id"].astype("string")
    missing = fish_ind["fish_id"].isna() | (fish_ind["fish_id"].str.len() == 0)
    fish_ind.loc[missing, "fish_id"] = (
        fish_ind.loc[missing, "event_id"].astype("string") + "_row" + fish_ind.loc[missing, "_row"].astype("string")
    )

    # Add a suffix when duplicate fish_id values still remain.
    dup_mask = fish_ind.duplicated(subset=["fish_id"], keep=False)
    if dup_mask.any():
        fish_ind["_dup_i"] = fish_ind.groupby("fish_id").cumcount()
        fish_ind.loc[fish_ind["_dup_i"] > 0, "fish_id"] = (
            fish_ind.loc[fish_ind["_dup_i"] > 0, "fish_id"]
            + "_dup"
            + fish_ind.loc[fish_ind["_dup_i"] > 0, "_dup_i"].astype("string")
        )
        fish_ind = fish_ind.drop(columns=["_dup_i"])

    fish_keep = [
        c
        for c in [
            "fish_id",
            "event_id",
            "site_id",
            "date",
            "year",
            "reach",
            "length_mm",
            "weight_g",
            "est_weight_g",
            "comment",
        ]
        if c in fish_ind.columns
    ]
    brown_trout_fish = fish_ind[fish_keep].copy().sort_values(["year", "event_id"]).reset_index(drop=True)

    # Build an event-level summary table for quick plots and summaries.
    fc_all = fc.copy()
    fc_all["_has_len"] = (
        pd.to_numeric(fc_all.get("length_mm"), errors="coerce").notna()
        if "length_mm" in fc_all.columns
        else False
    )
    if "count" in fc_all.columns:
        fc_all["_count"] = pd.to_numeric(fc_all["count"], errors="coerce")
        is_count_row = (~fc_all["_has_len"]) & fc_all["_count"].notna()
    else:
        fc_all["_count"] = pd.NA
        is_count_row = pd.Series([False] * len(fc_all), index=fc_all.index)

    ev_measured = fc_all.groupby("event_id", dropna=False)["_has_len"].sum().rename("n_measured")
    ev_counted = (
        fc_all.loc[is_count_row].groupby("event_id", dropna=False)["_count"].sum(min_count=1).rename("n_counted")
        if is_count_row.any()
        else None
    )

    ev_out = evs.copy()
    ev_out = ev_out.merge(ev_measured.reset_index(), on="event_id", how="left")
    if ev_counted is not None:
        ev_out = ev_out.merge(ev_counted.reset_index(), on="event_id", how="left")
    else:
        ev_out["n_counted"] = pd.NA

    ev_out["n_measured"] = ev_out["n_measured"].fillna(0).astype(int)
    ev_out["n_counted"] = pd.to_numeric(ev_out["n_counted"], errors="coerce").fillna(0).astype(int)
    ev_out["n_total_trout"] = (ev_out["n_measured"] + ev_out["n_counted"]).astype(int)

    event_keep = [
        c
        for c in [
            "event_id",
            "site_id",
            "date",
            "year",
            "reach",
            "method",
            "shocker_seconds",
            "n_measured",
            "n_counted",
            "n_total_trout",
        ]
        if c in ev_out.columns
    ]
    brown_trout_events = ev_out[event_keep].sort_values(["year", "date"]).reset_index(drop=True)

    # Build annual and windowed baseflow tables.
    watershed_ids = evs["watershed_id"] if "watershed_id" in evs.columns else pd.Series([], dtype="object")
    baseflow_annual = compute_baseflow_annual(cfg, hydro_annual, hydro_daily, hydro_stations, watershed_ids, y_min, y_max)
    baseflow_windows = compute_baseflow_windows(
        cfg,
        root,
        hydro_daily,
        hydro_stations,
        watershed_ids,
        baseflow_annual,
        y_min,
        y_max,
    )

    # Join fish-level Brown Trout data to annual baseflow by year.
    bf_cols = [c for c in ["year", "baseflow", "metric", "station_id"] if (not baseflow_annual.empty and c in baseflow_annual.columns)]
    analysis_master = brown_trout_fish.merge(
        baseflow_annual[bf_cols] if bf_cols else pd.DataFrame({"year": [], "baseflow": []}),
        on="year",
        how="left",
    )

    # Write all processed outputs.
    atomic_write_parquet(brown_trout_fish, processed_dir / "brown_trout_fish.parquet")
    atomic_write_parquet(brown_trout_events, processed_dir / "brown_trout_events.parquet")
    atomic_write_parquet(baseflow_annual, processed_dir / "baseflow_annual.parquet")
    atomic_write_parquet(baseflow_windows, processed_dir / "baseflow_windows.parquet")
    atomic_write_parquet(analysis_master, processed_dir / "analysis_master.parquet")

    # Log a simple summary of what was written.
    logging.info("Wrote processed datasets to %s", processed_dir)
    logging.info("brown_trout_fish:   rows=%d cols=%d", brown_trout_fish.shape[0], brown_trout_fish.shape[1])
    logging.info("brown_trout_events: rows=%d cols=%d", brown_trout_events.shape[0], brown_trout_events.shape[1])
    logging.info("baseflow_annual:    rows=%d cols=%d", baseflow_annual.shape[0], baseflow_annual.shape[1])
    logging.info("baseflow_windows:   rows=%d cols=%d", baseflow_windows.shape[0], baseflow_windows.shape[1])

    years = sorted(brown_trout_events["year"].unique().tolist()) if not brown_trout_events.empty else []
    reaches = (
        brown_trout_events["reach"].value_counts().to_dict()
        if (not brown_trout_events.empty and "reach" in brown_trout_events.columns)
        else {}
    )

    print(f"[build] years={years}")
    print(f"[build] events={len(brown_trout_events)} fish={len(brown_trout_fish)} reach_counts={reaches}")
    print(f"[build] wrote: {processed_dir.relative_to(root)}/brown_trout_*.parquet")
    print(f"[build] wrote: {processed_dir.relative_to(root)}/baseflow_annual.parquet")
    print(f"[build] wrote: {processed_dir.relative_to(root)}/baseflow_windows.parquet")
    print(f"[build] wrote: {processed_dir.relative_to(root)}/analysis_master.parquet")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
