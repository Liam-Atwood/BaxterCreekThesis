#!/usr/bin/env python3
"""
30_baseflow_model.py

Purpose:
    Build the annual year × reach analysis table and fit simple baseflow
    models for juvenile abundance indices.

What this script does:
    1. Builds annual metrics from event, age, and baseflow tables.
    2. Chooses one annual or window-based baseflow predictor.
    3. Fits small OLS models for the configured response.
    4. Writes model results, optional window metadata, and scatter plots.

This step is intentionally simple. It builds transparent year-level outputs
for reporting and dashboard use rather than complex causal models.

Inputs:
    data/processed/brown_trout_events.parquet
    data/processed/baseflow_annual.parquet (optional)
    data/processed/baseflow_windows.parquet (optional)
    results/tables/n_at_age_anchored.parquet (optional)
    results/tables/n_at_age_host.parquet (optional)
    config/config.yaml

Outputs:
    results/tables/annual_metrics_year_reach.parquet
    results/tables/baseflow_models.csv
    results/tables/baseflow_windows_used.csv
    results/figures/baseflow_scatter_age0.png
    results/figures/baseflow_scatter_age1.png
    reports/30_baseflow_model.log
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd

try:
    import yaml
except Exception as e:  # pragma: no cover
    raise SystemExit("Missing dependency: PyYAML (pip install pyyaml).") from e

try:
    import matplotlib.pyplot as plt
except Exception as e:  # pragma: no cover
    raise SystemExit("Missing dependency: matplotlib (pip install matplotlib).") from e

try:
    from scipy.stats import t as t_dist
except Exception:  # pragma: no cover
    t_dist = None


# Shared helpers
def repo_root() -> Path:
    """Return the repository root folder."""
    return Path(__file__).resolve().parents[2]


def load_config(root: Path) -> Dict[str, Any]:
    """Load the project config from the standard config locations."""
    for p in (root / "config" / "config.yaml", root / "config.yaml"):
        if p.exists():
            with p.open("r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
    return {}


def ensure_dir(p: Path) -> None:
    """Create a directory if it does not already exist."""
    p.mkdir(parents=True, exist_ok=True)


def setup_logging(log_path: Path) -> None:
    """Set up file and console logging for this script."""
    ensure_dir(log_path.parent)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[logging.FileHandler(log_path, encoding="utf-8"), logging.StreamHandler()],
    )


def first_existing(*paths: Path) -> Optional[Path]:
    """Return the first path that exists, or None if none exist."""
    for p in paths:
        if p.exists():
            return p
    return None


def clean_metric_name(metric: str) -> str:
    """Clean a baseflow metric name for stable output column names."""
    m = str(metric)
    for prefix in ("annual_", "yearly_"):
        if m.startswith(prefix):
            m = m[len(prefix) :]
    for suf in ("_m3_per_s",):
        if m.endswith(suf):
            m = m[: -len(suf)]
    return m


def safe_log(x: pd.Series) -> pd.Series:
    """Apply log(x) and keep missing values for non-positive inputs."""
    z = pd.to_numeric(x, errors="coerce")
    z = z.where(z > 0)
    return np.log(z)


def as_series(x: Any, name: str = "value") -> pd.Series:
    """Return x as a 1D pandas Series."""
    if isinstance(x, pd.Series):
        return x
    if isinstance(x, pd.DataFrame):
        if x.shape[1] == 0:
            return pd.Series(pd.NA, index=x.index, name=name)
        if x.shape[1] > 1:
            logging.warning("Expected 1D series for '%s' but got %d columns; using the first column.", name, x.shape[1])
        s = x.iloc[:, 0]
        s.name = name
        return s
    # Handle arrays or lists.
    try:
        return pd.Series(x, name=name)
    except Exception:
        return pd.Series(pd.NA, name=name)


def tcrit(n: int) -> float:
    """Return a simple 95% critical value for small-sample intervals."""
    if t_dist is None or n <= 3:
        return 1.96
    return float(t_dist.ppf(0.975, df=n - 3))  # conservative default when multiple predictors possible


# Annual metrics builders
def read_parquet_if_exists(path: Path) -> Optional[pd.DataFrame]:
    """Read a parquet file if it exists, otherwise return None."""
    if not path.exists():
        return None
    return pd.read_parquet(path)


def build_event_metrics(events: pd.DataFrame) -> pd.DataFrame:
    """Build year × reach effort and total-count metrics from event data."""
    need = {"year", "reach"}
    if not need.issubset(set(events.columns)):
        raise SystemExit(f"brown_trout_events.parquet missing required columns: {sorted(need)}")

    x = events.copy()
    x["year"] = pd.to_numeric(x["year"], errors="coerce").astype("Int64")
    x = x.dropna(subset=["year"]).copy()
    x["year"] = x["year"].astype(int)

    if "shocker_seconds" in x.columns:
        x["shocker_seconds"] = pd.to_numeric(x["shocker_seconds"], errors="coerce")
    else:
        x["shocker_seconds"] = pd.NA

    if "n_total_trout" in x.columns:
        x["n_total_trout"] = pd.to_numeric(x["n_total_trout"], errors="coerce")
    else:
        # Fall back for older builds that do not include n_total_trout.
        n_meas = pd.to_numeric(x.get("n_measured"), errors="coerce").fillna(0)
        n_cnt = pd.to_numeric(x.get("n_counted"), errors="coerce").fillna(0)
        x["n_total_trout"] = n_meas + n_cnt

    # Keep only Backpack fish-sampling events so effort and event counts stay meaningful.
    if "method" in x.columns:
        m = x["method"].astype(str).str.strip().str.lower()
        x = x[m == "backpack"].copy()

    out = (
        x.groupby(["year", "reach"], dropna=False)
        .agg(
            shocker_seconds=("shocker_seconds", lambda s: s.sum(min_count=1)),
            N_total=("n_total_trout", "sum"),
            n_events=("reach", "size"),
        )
        .reset_index()
    )
    out["shocker_seconds"] = pd.to_numeric(out["shocker_seconds"], errors="coerce")
    out["N_total"] = pd.to_numeric(out["N_total"], errors="coerce")
    return out


def build_juvenile_metrics(n_at_age_anchored: Optional[pd.DataFrame]) -> pd.DataFrame:
    """Build year × reach juvenile counts and anchored status fields."""
    cols = ["year", "reach", "N_age0_anchored", "N_age1_anchored", "anchored_status", "anchored_reason"]
    if n_at_age_anchored is None or n_at_age_anchored.empty:
        return pd.DataFrame(columns=cols)

    d = n_at_age_anchored.copy()
    for c in ("year", "age", "n"):
        if c not in d.columns:
            return pd.DataFrame(columns=cols)

    d["year"] = pd.to_numeric(d["year"], errors="coerce").astype("Int64")
    d["age"] = pd.to_numeric(d["age"], errors="coerce").astype("Int64")
    d["n"] = pd.to_numeric(d["n"], errors="coerce")
    d = d.dropna(subset=["year", "reach"]).copy()
    d["year"] = d["year"].astype(int)

    # Status and reason repeat across ages, so keep one row per year × reach.
    s = (
        d[["year", "reach", "status", "reason"]]
        .drop_duplicates(subset=["year", "reach"])
        .rename(columns={"status": "anchored_status", "reason": "anchored_reason"})
    )

    # Sum age-0 and age-1 counts separately.
    a0 = d[d["age"] == 0].groupby(["year", "reach"], dropna=False)["n"].sum(min_count=1).rename("N_age0_anchored")
    a1 = d[d["age"] == 1].groupby(["year", "reach"], dropna=False)["n"].sum(min_count=1).rename("N_age1_anchored")
    out = pd.concat([a0, a1], axis=1).reset_index()

    out = out.merge(s, on=["year", "reach"], how="left")
    return out[cols]


def build_age2plus_metrics(n_at_age_host: Optional[pd.DataFrame]) -> pd.DataFrame:
    """Build year × reach age-2+ host counts and host status fields."""
    cols = ["year", "reach", "N_age2plus_host", "host_status", "host_reason"]
    if n_at_age_host is None or n_at_age_host.empty:
        return pd.DataFrame(columns=cols)

    d = n_at_age_host.copy()
    for c in ("year", "age", "n"):
        if c not in d.columns:
            return pd.DataFrame(columns=cols)

    d["year"] = pd.to_numeric(d["year"], errors="coerce").astype("Int64")
    d["age"] = pd.to_numeric(d["age"], errors="coerce").astype("Int64")
    d["n"] = pd.to_numeric(d["n"], errors="coerce")
    d = d.dropna(subset=["year", "reach"]).copy()
    d["year"] = d["year"].astype(int)

    # Sum ages 2 and older.
    x = d[d["age"].notna() & (d["age"] >= 2)].copy()
    a2p = x.groupby(["year", "reach"], dropna=False)["n"].sum(min_count=1).rename("N_age2plus_host").reset_index()

    # Keep one host status row per year × reach.
    s = (
        d[["year", "reach", "status", "reason"]]
        .drop_duplicates(subset=["year", "reach"])
        .rename(columns={"status": "host_status", "reason": "host_reason"})
    )
    out = a2p.merge(s, on=["year", "reach"], how="left")
    for c in cols:
        if c not in out.columns:
            out[c] = pd.NA
    return out[cols]


def add_proportions(df: pd.DataFrame) -> pd.DataFrame:
    """Add age-based proportion columns using N_total as the denominator."""
    x = df.copy()
    N = pd.to_numeric(x.get("N_total"), errors="coerce")
    for col, out_col in [
        ("N_age0_anchored", "prop_age0_anchored"),
        ("N_age1_anchored", "prop_age1_anchored"),
        ("N_age2plus_host", "prop_age2plus_host"),
    ]:
        v = pd.to_numeric(x.get(col), errors="coerce")
        p = v / N
        p = p.where(N > 0)
        x[out_col] = p
    return x


def build_baseflow_annual(baseflow_annual: Optional[pd.DataFrame]) -> Tuple[pd.DataFrame, str]:
    """Build a year-level annual baseflow table and return its main column name."""
    if baseflow_annual is None or baseflow_annual.empty:
        return pd.DataFrame(columns=["year", "baseflow_annual"]), "baseflow_annual"

    d = baseflow_annual.copy()
    if "year" not in d.columns or "baseflow" not in d.columns:
        return pd.DataFrame(columns=["year", "baseflow_annual"]), "baseflow_annual"

    d["year"] = pd.to_numeric(d["year"], errors="coerce").astype("Int64")
    d["baseflow"] = pd.to_numeric(d["baseflow"], errors="coerce")
    d = d.dropna(subset=["year"]).copy()
    d["year"] = d["year"].astype(int)

    metric = str(d["metric"].dropna().iloc[0]) if "metric" in d.columns and d["metric"].notna().any() else "baseflow"
    label = clean_metric_name(metric)
    col = f"baseflow_{label}"

    out = d[["year", "baseflow"]].rename(columns={"baseflow": "baseflow_annual"}).copy()
    out[col] = out["baseflow_annual"]
    if "station_id" in d.columns:
        out["station_id"] = d["station_id"].astype(str)
    out["baseflow_metric"] = metric
    return out, col


def build_baseflow_windows_wide(baseflow_windows: Optional[pd.DataFrame]) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Build wide year-level window metrics and the matching metadata table."""
    if baseflow_windows is None or baseflow_windows.empty:
        return pd.DataFrame(columns=["year"]), pd.DataFrame()

    d = baseflow_windows.copy()
    if "year" not in d.columns or "window_name" not in d.columns:
        return pd.DataFrame(columns=["year"]), pd.DataFrame()

    d["year"] = pd.to_numeric(d["year"], errors="coerce").astype("Int64")
    d = d.dropna(subset=["year", "window_name"]).copy()
    d["year"] = d["year"].astype(int)

    meta_cols = {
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
    }
    metric_cols = [c for c in d.columns if c not in meta_cols]
    # Keep only numeric metric columns.
    metric_cols2 = []
    for c in metric_cols:
        v = pd.to_numeric(d[c], errors="coerce")
        if v.notna().any():
            metric_cols2.append(c)

    if not metric_cols2:
        return pd.DataFrame(columns=["year"]), d[list(meta_cols.intersection(set(d.columns)))].copy()

    # Reshape from long to wide.
    long = []
    for c in metric_cols2:
        tmp = d[["year", "window_name", c]].copy()
        tmp = tmp.rename(columns={c: "value"})
        tmp["metric"] = c
        long.append(tmp)
    long = pd.concat(long, ignore_index=True)

    wide = long.pivot_table(index="year", columns=["window_name", "metric"], values="value", aggfunc="first")
    wide.columns = [f"bf_{w}_{m}" for (w, m) in wide.columns.to_list()]
    wide = wide.reset_index()

    meta = d[[c for c in meta_cols if c in d.columns]].copy()
    return wide, meta


# OLS helpers
def ols_fit(y: np.ndarray, X: np.ndarray) -> Dict[str, Any]:
    """Fit a small OLS model and return coefficient summaries."""
    n = int(X.shape[0])
    p = int(X.shape[1])
    if n <= p:
        return {"ok": False, "reason": "not_enough_rows"}

    # Solve beta = (X'X)^-1 X'y.
    XtX = X.T @ X
    if np.linalg.matrix_rank(XtX) < p:
        return {"ok": False, "reason": "singular_design_matrix"}

    beta = np.linalg.inv(XtX) @ (X.T @ y)
    yhat = X @ beta
    resid = y - yhat

    dof = n - p
    s2 = float((resid**2).sum() / dof) if dof > 0 else np.nan
    cov = s2 * np.linalg.inv(XtX)
    se = np.sqrt(np.diag(cov))

    # Compute p-values from the t distribution when available.
    tvals = beta / se
    if t_dist is not None and dof > 0:
        pvals = 2.0 * (1.0 - t_dist.cdf(np.abs(tvals), df=dof))
        tc = float(t_dist.ppf(0.975, df=dof))
    else:
        # Fall back to a normal approximation if scipy is not available.
        pvals = 2.0 * (1.0 - 0.5 * (1.0 + np.math.erf(np.abs(tvals) / np.sqrt(2))))
        tc = 1.96

    ci_low = beta - tc * se
    ci_high = beta + tc * se

    ss_tot = float(((y - y.mean()) ** 2).sum())
    ss_res = float((resid**2).sum())
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 0 else np.nan

    return {
        "ok": True,
        "n": n,
        "p": p,
        "dof": int(dof),
        "beta": beta,
        "se": se,
        "t": tvals,
        "pval": pvals,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "r2": float(r2),
    }


def response_series(df: pd.DataFrame, key: str) -> pd.Series:
    """Map a configured response name to a column in the annual metrics table."""
    k = str(key)
    if k == "recruitment_index_age0":
        return pd.to_numeric(df.get("N_age0_anchored"), errors="coerce")
    if k == "recruitment_index_age1":
        return pd.to_numeric(df.get("N_age1_anchored"), errors="coerce")
    if k == "prop_age0_anchored":
        return pd.to_numeric(df.get("prop_age0_anchored"), errors="coerce")
    if k == "prop_age1_anchored":
        return pd.to_numeric(df.get("prop_age1_anchored"), errors="coerce")
    # Fall back to a direct column lookup.
    return pd.to_numeric(df.get(k), errors="coerce")


def pick_window_metric(cfg: Dict[str, Any], window_name: str) -> Optional[str]:
    """Choose the default metric for a named baseflow window."""
    base_cfg = cfg.get("baseflow", {}) or {}
    windows = base_cfg.get("windows", []) or []
    for w in windows:
        if str((w or {}).get("name")) == str(window_name):
            mets = (w or {}).get("metrics", [])
            if isinstance(mets, list) and mets:
                return str(mets[0])
    return None


def get_predictor(
    cfg: Dict[str, Any],
    annual_metrics: pd.DataFrame,
    baseflow_annual_col: str,
) -> Tuple[pd.Series, Dict[str, Any]]:
    """Build the configured predictor series and record how it was chosen."""
    bm = cfg.get("baseflow_model", {}) or {}
    predictor_source = str(bm.get("predictor_source", "annual")).lower()
    log_x = bool(bm.get("log_transform_baseflow", False))

    meta = {
        "predictor_source": predictor_source,
        "window_name": "",
        "predictor_metric": "",
        "predictor_col": "",
        "log_transform_baseflow": log_x,
    }

    if predictor_source == "window":
        window_name = str(bm.get("window_name", "")).strip()
        if not window_name:
            return pd.Series(pd.NA, index=annual_metrics.index), {**meta, "status": "SKIP", "reason": "missing_window_name"}
        metric = str(bm.get("predictor_metric", "")).strip() or (pick_window_metric(cfg, window_name) or "")
        if not metric:
            return pd.Series(pd.NA, index=annual_metrics.index), {**meta, "status": "SKIP", "reason": "missing_window_metric"}

        col = f"bf_{window_name}_{metric}"
        if col not in annual_metrics.columns:
            return pd.Series(pd.NA, index=annual_metrics.index), {
                **meta,
                "window_name": window_name,
                "predictor_metric": metric,
                "predictor_col": col,
                "status": "SKIP",
                "reason": "window_predictor_column_missing",
            }

        x = as_series(annual_metrics[col], name=col)
        x = pd.to_numeric(x, errors="coerce")
        if log_x:
            x = safe_log(x)
        return x, {**meta, "window_name": window_name, "predictor_metric": metric, "predictor_col": col, "status": "OK", "reason": ""}

    # Use the annual baseflow column.
    col = baseflow_annual_col if baseflow_annual_col in annual_metrics.columns else "baseflow_annual"
    x = as_series(annual_metrics.get(col), name=col)
    x = pd.to_numeric(x, errors="coerce")
    if log_x:
        x = safe_log(x)
    return x, {**meta, "predictor_col": col, "status": "OK", "reason": ""}


def filter_reach(df: pd.DataFrame, reach: str) -> pd.DataFrame:
    """Return the modelling table for one reach or for the all-reaches aggregate."""
    r = str(reach).strip().lower()
    if r in ("all", "mpfra", "*"):
        # Sum counts and effort by year, then recompute proportions.
        x = df.copy()
        keep_num_sum = [
            "shocker_seconds",
            "N_total",
            "N_age0_anchored",
            "N_age1_anchored",
            "N_age2plus_host",
            "n_events",
        ]
        sum_cols = [c for c in keep_num_sum if c in x.columns]
        base_cols = ["year"] + [c for c in x.columns if c.startswith("baseflow_") or c.startswith("bf_") or c in ("baseflow_metric", "station_id")]
        base_cols = list(dict.fromkeys(base_cols))  # unique order-preserving

        g = x.groupby("year", dropna=False)[sum_cols].sum(min_count=1).reset_index()
        b = x[base_cols].drop_duplicates(subset=["year"])
        out = g.merge(b, on="year", how="left")
        out["reach"] = "all"
        out = add_proportions(out)
        return out.sort_values("year").reset_index(drop=True)

    # Filter to one reach.
    out = df[df["reach"].astype(str).str.lower() == r].copy()
    return out.sort_values("year").reset_index(drop=True)


def run_one_model(
    df: pd.DataFrame,
    response_key: str,
    predictor: pd.Series,
    predictor_meta: Dict[str, Any],
    lag_years: int,
    effort_mode: str,
    effort_col: str,
    log1p_response: bool,
    min_years: int,
) -> Dict[str, Any]:
    """Fit one OLS model row using the selected response, predictor, lag,
    and effort rule."""
    out = {
        "status": "OK",
        "reason": "",
        "response": str(response_key),
        "lag_years": int(lag_years),
        "effort_mode": str(effort_mode),
        "effort_column": str(effort_col),
        **{k: predictor_meta.get(k, "") for k in ["predictor_source", "window_name", "predictor_metric", "predictor_col", "log_transform_baseflow"]},
    }

    if predictor_meta.get("status") != "OK":
        return {**out, "status": "SKIP", "reason": str(predictor_meta.get("reason", "bad_predictor"))}

    y = as_series(response_series(df, response_key), name="y")

    # Prepare effort values.
    effort = pd.to_numeric(df.get(effort_col), errors="coerce") if effort_col in df.columns else pd.Series(pd.NA, index=df.index)
    mode = str(effort_mode).lower()

    # Apply the predictor lag for cohort alignment.
    x = as_series(predictor, name="x").copy()
    if lag_years > 0:
        # Shift inside each reach group.
        x = x.groupby(df["reach"]).shift(lag_years)

    # Apply the response transform if requested.
    y2 = y.copy()
    if log1p_response:
        y2 = np.log1p(pd.to_numeric(y2, errors="coerce"))

    # In CPUE mode, divide the response by effort.
    cov_eff = None
    if mode == "cpue":
        y2 = y2 / effort
    elif mode in ("covariate", "offset"):
        cov_eff = safe_log(effort)

    # Build the modelling frame.
    model = pd.DataFrame(index=df.index)
    model["year"] = df["year"]
    model["reach"] = df["reach"]
    model["y"] = pd.to_numeric(as_series(y2, name="y"), errors="coerce")
    model["x"] = pd.to_numeric(as_series(x, name="x"), errors="coerce")
    model["log_effort"] = pd.to_numeric(as_series(cov_eff, name="log_effort"), errors="coerce") if cov_eff is not None else pd.NA

    need = ["y", "x"] + (["log_effort"] if cov_eff is not None else [])
    model = model.dropna(subset=need).copy()

    if len(model) < int(min_years):
        return {**out, "status": "SKIP", "reason": f"min_years ({len(model)}<{min_years})"}

    # Build the design matrix.
    X_cols = ["x"] + (["log_effort"] if cov_eff is not None else [])
    X = np.column_stack([np.ones(len(model))] + [model[c].to_numpy(dtype=float) for c in X_cols])
    yv = model["y"].to_numpy(dtype=float)

    fit = ols_fit(yv, X)
    if not fit.get("ok", False):
        return {**out, "status": "SKIP", "reason": str(fit.get("reason", "fit_failed"))}

    # The first non-intercept term is the baseflow coefficient.
    beta = fit["beta"]
    se = fit["se"]
    pval = fit["pval"]
    ci_lo = fit["ci_low"]
    ci_hi = fit["ci_high"]

    out.update(
        {
            "n_years": int(fit["n"]),
            "r2": float(fit["r2"]),
            "coef_baseflow": float(beta[1]),
            "se_baseflow": float(se[1]),
            "p_baseflow": float(pval[1]),
            "ci_low_baseflow": float(ci_lo[1]),
            "ci_high_baseflow": float(ci_hi[1]),
        }
    )

    # Add the optional effort term when present.
    if len(beta) > 2:
        out.update(
            {
                "coef_log_effort": float(beta[2]),
                "se_log_effort": float(se[2]),
                "p_log_effort": float(pval[2]),
                "ci_low_log_effort": float(ci_lo[2]),
                "ci_high_log_effort": float(ci_hi[2]),
            }
        )

    # Keep the years used for quick auditing.
    out["years_used"] = ",".join(model["year"].astype(int).astype(str).tolist())
    return out


def make_scatter(
    df: pd.DataFrame,
    x: pd.Series,
    y: pd.Series,
    title: str,
    xlabel: str,
    ylabel: str,
    out_path: Path,
) -> None:
    """Write a simple scatter plot with an optional fitted line."""
    d = pd.DataFrame({"year": df["year"], "x": pd.to_numeric(x, errors="coerce"), "y": pd.to_numeric(y, errors="coerce")}).dropna()
    if d.empty:
        logging.warning("No data for plot: %s", out_path.name)
        return

    # Fit a simple line on the plotted scale.
    X = np.column_stack([np.ones(len(d)), d["x"].to_numpy(dtype=float)])
    fit = ols_fit(d["y"].to_numpy(dtype=float), X)

    fig, ax = plt.subplots(figsize=(7.5, 4.8))
    ax.scatter(d["x"], d["y"])

    # Label each point by year.
    for _, r in d.iterrows():
        ax.text(float(r["x"]), float(r["y"]), str(int(r["year"])), fontsize=8, alpha=0.8)

    if fit.get("ok", False):
        xs = np.linspace(float(d["x"].min()), float(d["x"].max()), 100)
        ys = fit["beta"][0] + fit["beta"][1] * xs
        ax.plot(xs, ys, linewidth=1.5)

    ax.set_title(title)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    fig.tight_layout()

    ensure_dir(out_path.parent)
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


# Main runner
def main() -> int:
    """Run the baseflow modelling step and write all outputs."""
    root = repo_root()
    cfg = load_config(root)

    paths = cfg.get("paths", {}) or {}
    processed_dir = root / paths.get("processed_dir", "data/processed")
    results_tables = root / paths.get("results_tables", "results/tables")
    results_figures = root / paths.get("results_figures", "results/figures")
    reports_dir = root / paths.get("reports_dir", "reports")

    setup_logging(reports_dir / "30_baseflow_model.log")
    logging.info("Starting baseflow model")

    bm = cfg.get("baseflow_model", {}) or {}
    base_cfg = cfg.get("baseflow", {}) or {}

    effort_col = str(bm.get("effort_column", "shocker_seconds"))
    effort_mode = str(bm.get("effort_mode", "covariate"))
    reach = str(bm.get("reach", "zion_line"))
    min_years = int(bm.get("min_years", 4))
    log1p_resp = bool(bm.get("log1p_response", False))

    # Read inputs.
    ev_path = processed_dir / "brown_trout_events.parquet"
    if not ev_path.exists():
        raise SystemExit(f"Missing processed input: {ev_path}. Run 03_build_analysis_dataset.py first.")

    events = pd.read_parquet(ev_path)
    event_metrics = build_event_metrics(events)

    n_anchor = read_parquet_if_exists(results_tables / "n_at_age_anchored.parquet")
    n_host = read_parquet_if_exists(results_tables / "n_at_age_host.parquet")

    juv = build_juvenile_metrics(n_anchor)
    a2p = build_age2plus_metrics(n_host)

    annual = event_metrics.merge(juv, on=["year", "reach"], how="left").merge(a2p, on=["year", "reach"], how="left")
    annual = add_proportions(annual)

    bf_annual = read_parquet_if_exists(processed_dir / "baseflow_annual.parquet")
    bf_ann, bf_col = build_baseflow_annual(bf_annual)
    if not bf_ann.empty:
        annual = annual.merge(bf_ann, on="year", how="left")

    bf_win = read_parquet_if_exists(processed_dir / "baseflow_windows.parquet")
    bf_wide, bf_meta = build_baseflow_windows_wide(bf_win)
    if not bf_wide.empty:
        annual = annual.merge(bf_wide, on="year", how="left")

    # Write the annual backbone table.
    ensure_dir(results_tables)
    annual_out_cols = [
        "year",
        "reach",
        "n_events",
        "shocker_seconds",
        "N_total",
        "N_age0_anchored",
        "N_age1_anchored",
        "prop_age0_anchored",
        "prop_age1_anchored",
        "N_age2plus_host",
        "prop_age2plus_host",
        "anchored_status",
        "anchored_reason",
        "host_status",
        "host_reason",
        "baseflow_metric",
        "station_id",
        "baseflow_annual",
    ]
    # Keep the selected annual baseflow column if it exists.
    if bf_col in annual.columns and bf_col not in annual_out_cols:
        annual_out_cols.append(bf_col)

    # Keep all wide window metric columns.
    annual_out_cols += [c for c in annual.columns if c.startswith("bf_")]

    annual_export = annual[[c for c in annual_out_cols if c in annual.columns]].copy()
    annual_export = annual_export.sort_values(["year", "reach"]).reset_index(drop=True)

    annual_export.to_parquet(results_tables / "annual_metrics_year_reach.parquet", index=False)

    logging.info("Wrote annual metrics: rows=%d cols=%d", annual_export.shape[0], annual_export.shape[1])

    # Build the modelling table for the selected reach.
    d = filter_reach(annual_export, reach)

    # Build the predictor series from the modelling table.
    pred, pred_meta = get_predictor(cfg, d, bf_col)

    # Save the metadata rows for the selected window predictor.
    if str(pred_meta.get("predictor_source", "")).lower() == "window" and not bf_meta.empty:
        wn = str(pred_meta.get("window_name", ""))
        if wn:
            used = bf_meta[bf_meta["window_name"].astype(str) == wn].copy() if "window_name" in bf_meta.columns else pd.DataFrame()
            if not used.empty:
                used = used.sort_values(["year", "window_name"]).reset_index(drop=True)
                used.to_csv(results_tables / "baseflow_windows_used.csv", index=False)

    # Run the primary model and the standard age-0 and age-1 models.
    primary_resp = str(bm.get("response", "recruitment_index_age0"))
    primary_lag = int(bm.get("lag_years", 0))

    model_specs = [(primary_resp, primary_lag)]
    if primary_resp != "recruitment_index_age0":
        model_specs.append(("recruitment_index_age0", 0))
    if primary_resp != "recruitment_index_age1":
        # Use a 1-year lag for age-1 by default.
        model_specs.append(("recruitment_index_age1", 1))

    # Remove duplicates while keeping order.
    seen = set()
    uniq_specs = []
    for r, l in model_specs:
        k = (r, int(l))
        if k not in seen:
            uniq_specs.append(k)
            seen.add(k)

    rows = []
    for resp_key, lag in uniq_specs:
        rows.append(
            run_one_model(
                d,
                resp_key,
                pred,
                pred_meta,
                lag_years=int(lag),
                effort_mode=effort_mode,
                effort_col=effort_col,
                log1p_response=log1p_resp,
                min_years=min_years,
            )
        )

    res = pd.DataFrame(rows)
    res.to_csv(results_tables / "baseflow_models.csv", index=False)
    logging.info("Wrote baseflow_models.csv (%d rows)", len(res))

    # Write the standard scatter plots.
    # Use the same predictor settings, with a 1-year lag for age-1.
    x0 = as_series(pred, name="x0").copy()
    x1 = as_series(pred, name="x1").groupby(d["reach"]).shift(1)

    y0 = response_series(d, "recruitment_index_age0")
    y1 = response_series(d, "recruitment_index_age1")

    # In CPUE mode, plot CPUE on the same scale as the model.
    eff = pd.to_numeric(d.get(effort_col), errors="coerce")
    if str(effort_mode).lower() == "cpue":
        y0 = y0 / eff
        y1 = y1 / eff

    if log1p_resp:
        y0 = np.log1p(pd.to_numeric(y0, errors="coerce"))
        y1 = np.log1p(pd.to_numeric(y1, errors="coerce"))

    xlab = pred_meta.get("predictor_col", "baseflow")
    if bool(pred_meta.get("log_transform_baseflow", False)):
        xlab = f"log({xlab})"

    rlab = str(reach)
    if rlab.lower() in ("all", "mpfra", "*"):
        rlab = "all"

    make_scatter(
        d,
        x0,
        y0,
        title=f"Age-0 vs baseflow ({rlab})",
        xlabel=xlab,
        ylabel=("log1p(index)" if log1p_resp else "index"),
        out_path=results_figures / "baseflow_scatter_age0.png",
    )
    make_scatter(
        d,
        x1,
        y1,
        title=f"Age-1 vs baseflow (lag 1; {rlab})",
        xlabel=xlab,
        ylabel=("log1p(index)" if log1p_resp else "index"),
        out_path=results_figures / "baseflow_scatter_age1.png",
    )

    print(f"[baseflow] reach={reach} predictor_source={pred_meta.get('predictor_source')} response={primary_resp}")
    print(f"[baseflow] wrote: {results_tables.relative_to(root)}/annual_metrics_year_reach.parquet")
    print(f"[baseflow] wrote: {results_tables.relative_to(root)}/baseflow_models.csv")
    print(f"[baseflow] wrote: {results_figures.relative_to(root)}/baseflow_scatter_age0.png")
    print(f"[baseflow] wrote: {results_figures.relative_to(root)}/baseflow_scatter_age1.png")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())