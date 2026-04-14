#!/usr/bin/env python3
"""
40_ml_predict.py

Optional small-sample ML step for recruitment prediction.

Purpose:
  - Run a conservative forecasting / signal-check step.
  - Compare a small set of simple models with time-aware validation.
  - Write prediction, metric, coefficient, and plot outputs.

This script is not a causal analysis.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

try:
    import yaml  # PyYAML
except Exception as e:  # pragma: no cover
    raise SystemExit("Missing dependency: PyYAML. Install it (e.g., pip install pyyaml).") from e

try:
    import matplotlib.pyplot as plt
except Exception as e:  # pragma: no cover
    raise SystemExit("Missing dependency: matplotlib. Install it (e.g., pip install matplotlib).") from e

try:
    from sklearn.linear_model import LinearRegression, Ridge
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.tree import DecisionTreeRegressor
except Exception as e:  # pragma: no cover
    raise SystemExit("Missing dependency: scikit-learn. Install it (e.g., pip install scikit-learn).") from e

try:
    import joblib
except Exception:  # pragma: no cover
    joblib = None


# ----------------------------
# Path, config, and file helpers
# ----------------------------

def repo_root() -> Path:
    """Return the repository root for this project."""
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
    """Configure file and console logging for this script."""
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


def atomic_write_csv(df: pd.DataFrame, out_path: Path) -> None:
    """Write a CSV file through a temporary file for safer output."""
    ensure_dir(out_path.parent)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    df.to_csv(tmp, index=False)
    tmp.replace(out_path)


def atomic_write_parquet(df: pd.DataFrame, out_path: Path) -> None:
    """Write a parquet file through a temporary file for safer output."""
    ensure_dir(out_path.parent)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(out_path)


# ----------------------------
# Simple metric helpers
# ----------------------------

def mae(y: np.ndarray, yhat: np.ndarray) -> float:
    """Return mean absolute error."""
    return float(np.mean(np.abs(y - yhat)))


def rmse(y: np.ndarray, yhat: np.ndarray) -> float:
    """Return root mean squared error."""
    return float(np.sqrt(np.mean((y - yhat) ** 2)))


# ----------------------------
# Target and feature helpers
# ----------------------------

def response_series(df: pd.DataFrame, key: str) -> pd.Series:
    """Map a configured response name to the matching annual-metrics column."""
    k = str(key)
    if k == "recruitment_index_age0":
        return pd.to_numeric(df.get("N_age0_anchored"), errors="coerce")
    if k == "recruitment_index_age1":
        return pd.to_numeric(df.get("N_age1_anchored"), errors="coerce")
    if k == "prop_age0_anchored":
        return pd.to_numeric(df.get("prop_age0_anchored"), errors="coerce")
    if k == "prop_age1_anchored":
        return pd.to_numeric(df.get("prop_age1_anchored"), errors="coerce")
    return pd.to_numeric(df.get(k), errors="coerce")


def apply_lag_within_reach(df: pd.DataFrame, col: str, lag_years: int) -> pd.Series:
    """Lag one column within each reach after sorting by year."""
    if lag_years <= 0 or col not in df.columns:
        return pd.to_numeric(df.get(col), errors="coerce")
    x = df[["year", "reach", col]].copy()
    x["year"] = pd.to_numeric(x["year"], errors="coerce")
    x = x.sort_values(["reach", "year"]).reset_index(drop=True)
    x[col] = pd.to_numeric(x[col], errors="coerce")
    x[col] = x.groupby("reach")[col].shift(lag_years)
    out = df[["year", "reach"]].merge(x, on=["year", "reach"], how="left")[col]
    return out


def pick_window_col(window_name: str, window_metric: str) -> str:
    """Build the annual-metrics column name for one baseflow window feature."""
    return f"bf_{window_name}_{window_metric}"


@dataclass
class TargetSpec:
    """Store config for one ML target."""

    name: str
    response: str
    lag_years: int = 0
    min_years_required: int = 7
    exploratory: bool = False


# ----------------------------
# Simple baseline models
# ----------------------------

class MeanBaseline:
    """Predict the overall training-set mean for every row."""

    def __init__(self) -> None:
        """Initialize baseline state."""
        self.mean_: float = np.nan

    def fit(self, y: np.ndarray) -> "MeanBaseline":
        """Store the overall mean from the training response."""
        self.mean_ = float(np.nanmean(y))
        return self

    def predict(self, n: int) -> np.ndarray:
        """Return the stored mean repeated n times."""
        return np.full(shape=(n,), fill_value=self.mean_, dtype=float)


class MeanByReachBaseline:
    """Predict the training-set mean separately for each reach."""

    def __init__(self) -> None:
        """Initialize baseline state."""
        self.means_: Dict[str, float] = {}
        self.global_mean_: float = np.nan

    def fit(self, reach: pd.Series, y: np.ndarray) -> "MeanByReachBaseline":
        """Store one mean per reach and a global fallback mean."""
        r = reach.astype(str).to_numpy()
        self.global_mean_ = float(np.nanmean(y))
        for rr in np.unique(r):
            yy = y[r == rr]
            self.means_[str(rr)] = float(np.nanmean(yy)) if yy.size else self.global_mean_
        return self

    def predict(self, reach: pd.Series) -> np.ndarray:
        """Predict using the stored reach mean, or the global mean if needed."""
        r = reach.astype(str).to_numpy()
        return np.array([self.means_.get(str(rr), self.global_mean_) for rr in r], dtype=float)


# ----------------------------
# Time-aware fold builder
# ----------------------------

def make_year_folds(years: List[int], method: str, min_train_years: int) -> List[Tuple[List[int], int]]:
    """Build time-aware train/test folds from the usable year list."""
    years = sorted(list(dict.fromkeys(int(y) for y in years)))
    folds: List[Tuple[List[int], int]] = []

    if method == "loyo":
        for y in years:
            train_years = [yy for yy in years if yy != y]
            if len(train_years) >= min_train_years:
                folds.append((train_years, y))
        return folds

    # rolling_origin: train on earlier years and test on the next year
    for i in range(len(years)):
        test_year = years[i]
        train_years = years[:i]
        if len(train_years) >= min_train_years:
            folds.append((train_years, test_year))
    return folds


# ----------------------------
# Main run
# ----------------------------

def main() -> int:
    """Run the optional ML prediction step and write all outputs."""
    root = repo_root()
    cfg = load_config(root)

    paths = (cfg.get("paths") or {}) if isinstance(cfg, dict) else {}
    results_tables = root / paths.get("results_tables", "results/tables")
    results_figures = root / paths.get("results_figures", "results/figures")
    results_models = root / paths.get("results_models", "results/models")
    reports_dir = root / paths.get("reports_dir", "reports")

    setup_logging(reports_dir / "40_ml_predict.log")

    ml_cfg = (cfg.get("ml") or {}) if isinstance(cfg, dict) else {}
    if not bool(ml_cfg.get("enabled", False)):
        logging.info("[ml] disabled in config")
        return 0

    project = (cfg.get("project") or {}) if isinstance(cfg, dict) else {}
    seed = int(project.get("random_seed", 123))

    # Load the annual metrics table built by the baseflow step.
    in_path = first_existing(
        results_tables / "annual_metrics_year_reach.parquet",
        results_tables / "annual_metrics_year_reach.csv",
    )
    if in_path is None:
        raise SystemExit("Missing annual metrics table. Run 30_baseflow_model.py first.")

    annual = pd.read_parquet(in_path) if in_path.suffix == ".parquet" else pd.read_csv(in_path)
    if "year" not in annual.columns or "reach" not in annual.columns:
        raise SystemExit("annual_metrics_year_reach must include 'year' and 'reach' columns.")

    annual["year"] = pd.to_numeric(annual["year"], errors="coerce").astype("Int64")
    annual = annual.dropna(subset=["year", "reach"]).copy()
    annual["year"] = annual["year"].astype(int)
    annual["reach"] = annual["reach"].astype(str)

    # Read feature settings.
    feat_cfg = ml_cfg.get("features", {}) or {}
    effort_col = str(ml_cfg.get("effort_column", feat_cfg.get("effort_column", "shocker_seconds")))
    annual_col = str(feat_cfg.get("annual_col", "baseflow_annual"))

    use_annual = bool(feat_cfg.get("use_annual", True))
    use_window = bool(feat_cfg.get("use_window", False))
    window_name = str(feat_cfg.get("window_name", "")).strip()
    window_metric = str(feat_cfg.get("window_metric", "")).strip()
    include_reach_indicator = bool(ml_cfg.get("include_reach_indicator", True))
    include_lagged_target = bool(feat_cfg.get("include_lagged_target", False))

    # Read target settings, or use conservative defaults.
    targets_cfg = ml_cfg.get("targets", None)
    targets: List[TargetSpec] = []
    if isinstance(targets_cfg, list) and targets_cfg:
        for t in targets_cfg:
            if not isinstance(t, dict):
                continue
            targets.append(
                TargetSpec(
                    name=str(t.get("name", t.get("response", "target"))),
                    response=str(t.get("response", "recruitment_index_age0")),
                    lag_years=int(t.get("lag_years", 0)),
                    min_years_required=int(t.get("min_years_required", ml_cfg.get("min_years_required", 7))),
                    exploratory=bool(t.get("exploratory", False)),
                )
            )
    else:
        targets = [
            TargetSpec(
                name="age0",
                response="recruitment_index_age0",
                lag_years=0,
                min_years_required=int(ml_cfg.get("min_years_required", 7)),
                exploratory=False,
            ),
            TargetSpec(
                name="age1_lag1",
                response="recruitment_index_age1",
                lag_years=1,
                min_years_required=max(6, int(ml_cfg.get("min_years_required", 7)) - 1),
                exploratory=True,
            ),
        ]

    # Read evaluation settings.
    eval_method = str(ml_cfg.get("eval_method", "rolling_origin")).strip().lower()
    if eval_method not in ("rolling_origin", "loyo"):
        eval_method = "rolling_origin"
    min_train_years = int(ml_cfg.get("min_train_years", 3))

    # Read model settings.
    models_list = ml_cfg.get("models", ["mean", "mean_by_reach", "lin_effort", "ridge"])
    if not isinstance(models_list, list) or not models_list:
        models_list = ["mean", "mean_by_reach", "lin_effort", "ridge"]
    models_list = [str(m).strip().lower() for m in models_list]

    ridge_alpha = float((ml_cfg.get("ridge", {}) or {}).get("alpha", 1.0))
    tree_cfg = ml_cfg.get("tree", {}) or {}
    tree_enabled = bool(tree_cfg.get("enabled", False))
    tree_max_depth = int(tree_cfg.get("max_depth", 2))
    tree_min_improved_folds = int(tree_cfg.get("min_improved_folds", 2))

    # ----------------------------
    # Build shared features
    # ----------------------------

    df = annual.copy()

    if effort_col not in df.columns:
        logging.warning("Effort column '%s' not found. Effort features will be NA.", effort_col)
        df[effort_col] = pd.NA
    df["log_effort"] = np.log1p(pd.to_numeric(df[effort_col], errors="coerce"))

    if use_annual:
        if annual_col not in df.columns and "baseflow_annual" in df.columns:
            annual_col = "baseflow_annual"
        if annual_col not in df.columns:
            logging.warning("Annual baseflow column '%s' not found; annual baseflow feature will be NA.", annual_col)
            df[annual_col] = pd.NA

    window_col = ""
    if use_window:
        if not window_name or not window_metric:
            logging.warning("use_window=true but window_name/window_metric missing in config. Window feature will be skipped.")
            use_window = False
        else:
            window_col = pick_window_col(window_name, window_metric)
            if window_col not in df.columns:
                logging.warning("Window baseflow column '%s' not found; window feature will be NA.", window_col)
                df[window_col] = pd.NA

    # Add one-hot reach indicators if requested.
    reach_dummies: List[str] = []
    if include_reach_indicator:
        dums = pd.get_dummies(df["reach"], prefix="reach", drop_first=True)
        for c in dums.columns:
            df[c] = dums[c].astype(float)
        reach_dummies = dums.columns.tolist()

    # Collect outputs across all targets.
    pred_rows: List[Dict[str, Any]] = []
    metric_rows: List[Dict[str, Any]] = []
    coef_rows: List[Dict[str, Any]] = []

    # ----------------------------
    # Run one target at a time
    # ----------------------------

    for tgt in targets:
        logging.info("=== Target: %s (%s) ===", tgt.name, tgt.response)

        y_raw = response_series(df, tgt.response)

        # Build the feature list for this target.
        feature_cols: List[str] = ["log_effort"] + reach_dummies

        if use_annual:
            df[f"{annual_col}__lag{tgt.lag_years}"] = apply_lag_within_reach(df, annual_col, tgt.lag_years)
            feature_cols.append(f"{annual_col}__lag{tgt.lag_years}")
        if use_window:
            df[f"{window_col}__lag{tgt.lag_years}"] = apply_lag_within_reach(df, window_col, tgt.lag_years)
            feature_cols.append(f"{window_col}__lag{tgt.lag_years}")

        # Optionally add the previous observed target value within reach.
        if include_lagged_target:
            lag_target_col = f"{tgt.name}__y_lag1"
            tmp = df[["year", "reach"]].copy()
            tmp["y"] = pd.to_numeric(y_raw, errors="coerce")
            tmp = tmp.sort_values(["reach", "year"]).reset_index(drop=True)
            tmp[lag_target_col] = tmp.groupby("reach")["y"].shift(1)
            df = df.merge(tmp[["year", "reach", lag_target_col]], on=["year", "reach"], how="left")
            feature_cols.append(lag_target_col)

        # Keep only rows with complete response and feature values.
        work = df[["year", "reach"] + feature_cols].copy()
        work["y"] = pd.to_numeric(y_raw, errors="coerce")
        work = work.dropna(subset=["y"] + feature_cols).copy()

        years = sorted(work["year"].unique().tolist())
        n_years = len(years)

        # Skip targets that do not meet the minimum usable-year rule.
        if n_years < tgt.min_years_required:
            msg = f"n_years<{tgt.min_years_required} (have {n_years})"
            logging.info("SKIP target '%s': %s", tgt.name, msg)
            metric_rows.append(
                {
                    "target": tgt.name,
                    "response": tgt.response,
                    "status": "SKIP",
                    "reason": msg,
                    "eval_method": eval_method,
                    "n_years": n_years,
                    "exploratory": tgt.exploratory,
                }
            )
            continue

        folds = make_year_folds(years, eval_method, min_train_years=min_train_years)
        if not folds:
            msg = "no_folds_after_min_train_years"
            logging.info("SKIP target '%s': %s", tgt.name, msg)
            metric_rows.append(
                {
                    "target": tgt.name,
                    "response": tgt.response,
                    "status": "SKIP",
                    "reason": msg,
                    "eval_method": eval_method,
                    "n_years": n_years,
                    "exploratory": tgt.exploratory,
                }
            )
            continue

        model_to_obs: Dict[str, List[float]] = {m: [] for m in models_list}
        model_to_pred: Dict[str, List[float]] = {m: [] for m in models_list}
        tree_fold_improved: List[bool] = []

        for train_years, test_year in folds:
            train = work[work["year"].isin(train_years)].copy()
            test = work[work["year"] == test_year].copy()

            X_train = train[feature_cols].to_numpy(dtype=float)
            y_train = train["y"].to_numpy(dtype=float)
            X_test = test[feature_cols].to_numpy(dtype=float)
            y_test = test["y"].to_numpy(dtype=float)

            fold_id = f"train_{min(train_years)}_{max(train_years)}__test_{test_year}"

            # Overall-mean baseline.
            if "mean" in models_list:
                b = MeanBaseline().fit(y_train)
                yhat = b.predict(len(test))
                model_to_obs["mean"].extend(y_test.tolist())
                model_to_pred["mean"].extend(yhat.tolist())
                for rr, yt, yh in zip(test["reach"], y_test, yhat):
                    pred_rows.append(
                        {
                            "target": tgt.name,
                            "response": tgt.response,
                            "model": "mean",
                            "year": int(test_year),
                            "reach": str(rr),
                            "observed": float(yt),
                            "predicted": float(yh),
                            "fold": fold_id,
                            "eval_method": eval_method,
                            "status": "OK",
                            "reason": "",
                        }
                    )

            # Reach-specific mean baseline.
            if "mean_by_reach" in models_list:
                b = MeanByReachBaseline().fit(train["reach"], y_train)
                yhat = b.predict(test["reach"])
                model_to_obs["mean_by_reach"].extend(y_test.tolist())
                model_to_pred["mean_by_reach"].extend(yhat.tolist())
                for rr, yt, yh in zip(test["reach"], y_test, yhat):
                    pred_rows.append(
                        {
                            "target": tgt.name,
                            "response": tgt.response,
                            "model": "mean_by_reach",
                            "year": int(test_year),
                            "reach": str(rr),
                            "observed": float(yt),
                            "predicted": float(yh),
                            "fold": fold_id,
                            "eval_method": eval_method,
                            "status": "OK",
                            "reason": "",
                        }
                    )

            # Linear model using effort and optional reach indicators.
            if "lin_effort" in models_list:
                lin_cols = ["log_effort"] + reach_dummies
                Xtr = train[lin_cols].to_numpy(dtype=float)
                Xte = test[lin_cols].to_numpy(dtype=float)

                m = Pipeline([("scaler", StandardScaler()), ("model", LinearRegression())])
                m.fit(Xtr, y_train)
                yhat = m.predict(Xte)

                model_to_obs["lin_effort"].extend(y_test.tolist())
                model_to_pred["lin_effort"].extend(yhat.tolist())
                for rr, yt, yh in zip(test["reach"], y_test, yhat):
                    pred_rows.append(
                        {
                            "target": tgt.name,
                            "response": tgt.response,
                            "model": "lin_effort",
                            "year": int(test_year),
                            "reach": str(rr),
                            "observed": float(yt),
                            "predicted": float(yh),
                            "fold": fold_id,
                            "eval_method": eval_method,
                            "status": "OK",
                            "reason": "",
                        }
                    )

            # Ridge is the main linear ML model.
            if "ridge" in models_list:
                m = Pipeline([("scaler", StandardScaler()), ("model", Ridge(alpha=ridge_alpha))])
                m.fit(X_train, y_train)
                yhat = m.predict(X_test)

                model_to_obs["ridge"].extend(y_test.tolist())
                model_to_pred["ridge"].extend(yhat.tolist())
                for rr, yt, yh in zip(test["reach"], y_test, yhat):
                    pred_rows.append(
                        {
                            "target": tgt.name,
                            "response": tgt.response,
                            "model": "ridge",
                            "year": int(test_year),
                            "reach": str(rr),
                            "observed": float(yt),
                            "predicted": float(yh),
                            "fold": fold_id,
                            "eval_method": eval_method,
                            "status": "OK",
                            "reason": "",
                        }
                    )

            # Optional shallow tree with a conservative keep rule.
            if "tree" in models_list and tree_enabled:
                mt = DecisionTreeRegressor(max_depth=tree_max_depth, random_state=seed)
                mt.fit(X_train, y_train)
                yhat_t = mt.predict(X_test)

                model_to_obs["tree"].extend(y_test.tolist())
                model_to_pred["tree"].extend(yhat_t.tolist())

                fold_mae_tree = mae(y_test, yhat_t)
                fold_mae_ridge = np.inf
                if "ridge" in models_list:
                    mr = Pipeline([("scaler", StandardScaler()), ("model", Ridge(alpha=ridge_alpha))])
                    mr.fit(X_train, y_train)
                    yhat_r = mr.predict(X_test)
                    fold_mae_ridge = mae(y_test, yhat_r)

                tree_fold_improved.append(fold_mae_tree + 1e-12 < fold_mae_ridge)

                for rr, yt, yh in zip(test["reach"], y_test, yhat_t):
                    pred_rows.append(
                        {
                            "target": tgt.name,
                            "response": tgt.response,
                            "model": "tree",
                            "year": int(test_year),
                            "reach": str(rr),
                            "observed": float(yt),
                            "predicted": float(yh),
                            "fold": fold_id,
                            "eval_method": eval_method,
                            "status": "OK",
                            "reason": "",
                        }
                    )

        # Summarize performance for each model.
        for mname in models_list:
            if mname == "tree" and tree_enabled:
                n_imp = int(np.sum(tree_fold_improved)) if tree_fold_improved else 0
                if n_imp < tree_min_improved_folds:
                    metric_rows.append(
                        {
                            "target": tgt.name,
                            "response": tgt.response,
                            "model": "tree",
                            "status": "SKIP",
                            "reason": f"tree_not_consistently_better (improved_folds={n_imp}<{tree_min_improved_folds})",
                            "eval_method": eval_method,
                            "n_years": n_years,
                            "n_folds": len(folds),
                            "mae": np.nan,
                            "rmse": np.nan,
                            "exploratory": tgt.exploratory,
                        }
                    )
                    continue

            obs = np.array(model_to_obs.get(mname, []), dtype=float)
            prd = np.array(model_to_pred.get(mname, []), dtype=float)
            if obs.size == 0:
                metric_rows.append(
                    {
                        "target": tgt.name,
                        "response": tgt.response,
                        "model": mname,
                        "status": "SKIP",
                        "reason": "no_predictions",
                        "eval_method": eval_method,
                        "n_years": n_years,
                        "n_folds": len(folds),
                        "mae": np.nan,
                        "rmse": np.nan,
                        "exploratory": tgt.exploratory,
                    }
                )
                continue

            metric_rows.append(
                {
                    "target": tgt.name,
                    "response": tgt.response,
                    "model": mname,
                    "status": "OK",
                    "reason": "",
                    "eval_method": eval_method,
                    "n_years": n_years,
                    "n_folds": len(folds),
                    "mae": mae(obs, prd),
                    "rmse": rmse(obs, prd),
                    "exploratory": tgt.exploratory,
                }
            )

        # Refit the linear models on all usable data for interpretation.
        full = work.copy()
        X_full = full[feature_cols].to_numpy(dtype=float)
        y_full = full["y"].to_numpy(dtype=float)

        if "lin_effort" in models_list:
            lin_cols = ["log_effort"] + reach_dummies
            Xf = full[lin_cols].to_numpy(dtype=float)
            m = Pipeline([("scaler", StandardScaler()), ("model", LinearRegression())])
            m.fit(Xf, y_full)
            coefs = m.named_steps["model"].coef_.reshape(-1)
            intercept = float(m.named_steps["model"].intercept_)
            for fn, cv in zip(lin_cols, coefs):
                coef_rows.append(
                    {
                        "target": tgt.name,
                        "model": "lin_effort",
                        "feature": fn,
                        "coef": float(cv),
                        "intercept": intercept,
                    }
                )

            if joblib is not None:
                ensure_dir(results_models)
                joblib.dump(m, results_models / f"ml_model__{tgt.name}__lin_effort.joblib")

        if "ridge" in models_list:
            m = Pipeline([("scaler", StandardScaler()), ("model", Ridge(alpha=ridge_alpha))])
            m.fit(X_full, y_full)
            coefs = m.named_steps["model"].coef_.reshape(-1)
            intercept = float(m.named_steps["model"].intercept_)
            for fn, cv in zip(feature_cols, coefs):
                coef_rows.append(
                    {
                        "target": tgt.name,
                        "model": "ridge",
                        "feature": fn,
                        "coef": float(cv),
                        "intercept": intercept,
                    }
                )

            if joblib is not None:
                ensure_dir(results_models)
                joblib.dump(m, results_models / f"ml_model__{tgt.name}__ridge.joblib")

        # Write a predicted-vs-observed plot for the display model.
        plot_model = "ridge" if "ridge" in models_list else (models_list[-1] if models_list else "mean")
        pred_df = pd.DataFrame(
            [
                r
                for r in pred_rows
                if r.get("target") == tgt.name and r.get("model") == plot_model and r.get("status") == "OK"
            ]
        )
        if not pred_df.empty:
            fig, ax = plt.subplots(figsize=(6, 6))
            ax.scatter(pred_df["observed"], pred_df["predicted"])

            lo = float(np.nanmin(np.r_[pred_df["observed"].to_numpy(), pred_df["predicted"].to_numpy()]))
            hi = float(np.nanmax(np.r_[pred_df["observed"].to_numpy(), pred_df["predicted"].to_numpy()]))
            ax.plot([lo, hi], [lo, hi], linestyle="--", linewidth=1)

            for _, r in pred_df.iterrows():
                ax.text(float(r["observed"]), float(r["predicted"]), f"{int(r['year'])}-{r['reach']}", fontsize=8, alpha=0.8)

            title = f"ML predicted vs observed ({tgt.name}) — model={plot_model}"
            if tgt.exploratory:
                title += " [exploratory]"
            ax.set_title(title)
            ax.set_xlabel("Observed")
            ax.set_ylabel("Predicted")
            ax.grid(True, alpha=0.25)

            ensure_dir(results_figures)
            fig.tight_layout()
            fig.savefig(results_figures / f"ml_pred_vs_obs__{tgt.name}.png", dpi=200)
            plt.close(fig)

    # ----------------------------
    # Write final outputs
    # ----------------------------

    pred = pd.DataFrame(pred_rows)
    met = pd.DataFrame(metric_rows)
    coefs = pd.DataFrame(coef_rows)

    if pred.empty:
        pred = pd.DataFrame(
            columns=["target", "response", "model", "year", "reach", "observed", "predicted", "fold", "eval_method", "status", "reason"]
        )
    if met.empty:
        met = pd.DataFrame(
            columns=["target", "response", "model", "status", "reason", "eval_method", "n_years", "n_folds", "mae", "rmse", "exploratory"]
        )
    if coefs.empty:
        coefs = pd.DataFrame(columns=["target", "model", "feature", "coef", "intercept"])

    atomic_write_parquet(pred, results_tables / "ml_predictions.parquet")
    atomic_write_parquet(met, results_tables / "ml_metrics.parquet")
    atomic_write_parquet(coefs, results_tables / "ml_coefficients.parquet")

    logging.info("Wrote ML outputs: predictions=%d metrics=%d coeffs=%d", len(pred), len(met), len(coefs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
