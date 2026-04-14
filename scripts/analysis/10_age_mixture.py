#!/usr/bin/env python3
"""
10_age_mixture.py

Purpose:
  Infer Brown Trout age structure from length-frequency data using simple
  mixture models.

This script:
  - fits log-length Gaussian mixture models within each analysis group
  - selects K by BIC
  - assigns fish to mixture-based age classes
  - optionally maps mixture classes to host-key ages
  - writes age tables for later mortality, baseflow, reporting, and dashboard use

Main inputs:
  data/processed/analysis_master.parquet
  data/processed/brown_trout_fish.parquet
  config/config.yaml
  optional host age key CSV

Main outputs:
  results/tables/age_assignments.parquet
  results/tables/n_at_age.parquet
  results/tables/age_mixture_summary.parquet
  results/tables/age_mixture_bic.parquet
  results/figures/age_mixture_assignments.png
  reports/10_age_mixture.log
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

try:
    import yaml  # PyYAML
except Exception as e:  # pragma: no cover
    raise SystemExit("Missing dependency: PyYAML. Install it (e.g., pip install pyyaml).") from e

try:
    from sklearn.mixture import GaussianMixture
except Exception as e:  # pragma: no cover
    raise SystemExit("Missing dependency: scikit-learn. Install it (e.g., pip install scikit-learn).") from e

try:
    import matplotlib.pyplot as plt
except Exception as e:  # pragma: no cover
    raise SystemExit("Missing dependency: matplotlib. Install it (e.g., pip install matplotlib).") from e


def repo_root() -> Path:
    """Return the repository root from this script location."""
    return Path(__file__).resolve().parents[2]


def load_config(root: Path) -> Dict[str, Any]:
    """Load project config from the standard config paths."""
    for p in (root / "config" / "config.yaml", root / "config.yaml"):
        if p.exists():
            with p.open("r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
    return {}


def ensure_dir(p: Path) -> None:
    """Create a directory if it does not already exist."""
    p.mkdir(parents=True, exist_ok=True)


def tagged_path(p: Path, tag: str) -> Path:
    """
    Return a tagged output path.

    If tag is non-empty, insert __{tag} before the file suffix.
    """
    if not tag:
        return p
    return p.with_name(f"{p.stem}__{tag}{p.suffix}")


def setup_logging(log_path: Path) -> None:
    """Set up file and console logging for this script."""
    ensure_dir(log_path.parent)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[logging.FileHandler(log_path, encoding="utf-8"), logging.StreamHandler()],
    )


def atomic_write_parquet(df: pd.DataFrame, out_path: Path) -> None:
    """Write a parquet file using a temporary file first."""
    ensure_dir(out_path.parent)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(out_path)


def first_existing(*paths: Path) -> Optional[Path]:
    """Return the first path that exists, or None if none exist."""
    for p in paths:
        if p.exists():
            return p
    return None


def fit_best_gmm_loglength(x_mm: np.ndarray, k_min: int, k_max: int, seed: int) -> tuple[Optional[GaussianMixture], pd.DataFrame]:
    """Fit candidate log-length mixtures and return the best model and BIC table."""
    x = np.asarray(x_mm, dtype=float)
    x = x[np.isfinite(x) & (x > 0)]
    if x.size == 0:
        return None, pd.DataFrame(columns=["k", "bic"])

    X = np.log(x).reshape(-1, 1)
    rows = []
    models: dict[int, GaussianMixture] = {}

    for k in range(int(k_min), int(k_max) + 1):
        try:
            m = GaussianMixture(
                n_components=int(k),
                covariance_type="tied",  # simple shared-variance baseline
                random_state=int(seed),
                n_init=5,
                max_iter=500,
                reg_covar=1e-6,
            )
            m.fit(X)
            rows.append({"k": int(k), "bic": float(m.bic(X))})
            models[int(k)] = m
        except Exception:
            rows.append({"k": int(k), "bic": np.nan})

    bic = pd.DataFrame(rows).dropna(subset=["bic"]).sort_values("k").reset_index(drop=True)
    if bic.empty:
        return None, pd.DataFrame(rows)

    best_k = int(bic.loc[bic["bic"].idxmin(), "k"])
    return models.get(best_k), bic


def expected_means_mm_log_normal(mu_log: np.ndarray, var_log: float) -> np.ndarray:
    """Return expected component means on the mm scale."""
    return np.exp(mu_log + 0.5 * var_log)


def lognormal_sd_mm(mu_log: float, var_log: float) -> float:
    """Return the lognormal standard deviation on the mm scale."""
    return float(np.sqrt((np.exp(var_log) - 1.0) * np.exp(2.0 * mu_log + var_log)))


def boundary_between_components(mu_i: float, w_i: float, mu_j: float, w_j: float, var_log: float) -> float:
    """Return the mm boundary where two components are equally likely."""
    if mu_j == mu_i:
        return float(np.exp(mu_i))
    logx = (mu_i + mu_j) / 2.0 + (var_log * np.log(max(w_i, 1e-12) / max(w_j, 1e-12))) / (mu_j - mu_i)
    return float(np.exp(logx))


def load_host_age_key(path: Path) -> pd.DataFrame:
    """Load and clean the host age-length key."""
    k = pd.read_csv(path)
    need = {"age", "len_min_mm", "len_max_mm"}
    if not need.issubset(set(k.columns)):
        raise SystemExit(f"Host age key must include columns: {sorted(need)}")
    k = k.copy()
    k["age"] = pd.to_numeric(k["age"], errors="coerce").astype("Int64")
    k["len_min_mm"] = pd.to_numeric(k["len_min_mm"], errors="coerce")
    k["len_max_mm"] = pd.to_numeric(k["len_max_mm"], errors="coerce")
    k = k.dropna(subset=["age", "len_min_mm", "len_max_mm"]).sort_values("age")
    if "age_label" not in k.columns:
        k["age_label"] = k["age"].astype(str)
    return k


def assign_host_age(length_mm: pd.Series, key: pd.DataFrame) -> pd.Series:
    """Assign host-key ages from length bands."""
    out = pd.Series(pd.NA, index=length_mm.index, dtype="Int64")
    L = pd.to_numeric(length_mm, errors="coerce")
    for _, r in key.iterrows():
        a = int(r["age"])
        lo = float(r["len_min_mm"])
        hi = float(r["len_max_mm"])
        m = (L >= lo) & (L < hi)
        out.loc[m] = a
    return out


def overlay_host_age_bands(ax, host_key: pd.DataFrame, x_min: float, x_max: float) -> None:
    """Overlay host age bands on a length plot."""
    if host_key is None or host_key.empty:
        return
    # Draw each band within the plotted x-range.
    for _, r in host_key.iterrows():
        lo = float(r["len_min_mm"])
        hi = float(r["len_max_mm"])
        label = str(r.get("age_label", r.get("age", "")))

        lo_c = max(lo, x_min)
        hi_c = min(hi, x_max)
        if hi_c <= x_min or lo_c >= x_max or hi_c <= lo_c:
            continue

        ax.axvspan(lo_c, hi_c, color="k", alpha=0.04, linewidth=0)  # light band
        mid = (lo_c + hi_c) / 2.0
        ax.text(
            mid,
            0.98,
            f"Age {label}",
            transform=ax.get_xaxis_transform(),
            ha="center",
            va="top",
            fontsize=8,
            alpha=0.65,
        )

    # Draw boundary lines.
    bounds = sorted(set(pd.to_numeric(host_key["len_min_mm"], errors="coerce").dropna().tolist()))
    for b in bounds:
        if x_min < b < x_max:
            ax.axvline(b, color="k", linestyle="--", linewidth=0.8, alpha=0.35)


def build_status_by(summary: pd.DataFrame, combos: pd.DataFrame) -> pd.DataFrame:
    """
    Build a status table for the downstream year x reach layout.

    This handles year-level, year-reach, pooled-by-reach, and fully pooled runs.
    """
    if summary is None or summary.empty:
        return combos.assign(status=pd.NA, reason=pd.NA, k_selected=pd.NA)

    cols = set(summary.columns)
    if {"year", "reach"}.issubset(cols):
        s = summary[["year", "reach", "status", "reason", "k_selected"]].drop_duplicates()
        return combos.merge(s, on=["year", "reach"], how="left")
    if "year" in cols:
        s = summary[["year", "status", "reason", "k_selected"]].drop_duplicates()
        return combos.merge(s, on="year", how="left")
    if "reach" in cols:
        s = summary[["reach", "status", "reason", "k_selected"]].drop_duplicates()
        return combos.merge(s, on="reach", how="left")

    # Single pooled group: copy one status row to all combos.
    row0 = summary.iloc[0]
    return combos.assign(
        status=row0.get("status", pd.NA),
        reason=row0.get("reason", pd.NA),
        k_selected=row0.get("k_selected", pd.NA),
    )


def main() -> int:
    """Run the age-mixture step and write the standard outputs."""
    root = repo_root()
    cfg = load_config(root)

    paths = (cfg.get("paths") or {}) if isinstance(cfg, dict) else {}
    processed_dir = root / paths.get("processed_dir", "data/processed")
    results_tables = root / paths.get("results_tables", "results/tables")
    results_figures = root / paths.get("results_figures", "results/figures")
    reports_dir = root / paths.get("reports_dir", "reports")

    setup_logging(reports_dir / "10_age_mixture.log")

    age_cfg = (cfg.get("age_mixture") or {}) if isinstance(cfg, dict) else {}
    if not bool(age_cfg.get("enabled", True)):
        print("[age_mixture] disabled in config")
        return 0

    project = (cfg.get("project") or {}) if isinstance(cfg, dict) else {}
    seed = int(project.get("random_seed", 123))
    y_min = int(project.get("analysis_year_min", 2017))
    y_max = int(project.get("analysis_year_max", 2023))

    # ----------------------------
    # Choose run mode
    # ----------------------------
    mode = str(age_cfg.get("mode", "")).strip().lower()
    if not mode:
        # Legacy fallback if mode is missing.
        group_level = str(age_cfg.get("group_level", "year")).strip().lower()
        mode = "by_year" if group_level == "year" else "by_year_reach"

    pool_split_by_reach = bool(age_cfg.get("pool_split_by_reach", True))
    diagnostics = age_cfg.get("diagnostics", [])
    diagnostics = diagnostics if isinstance(diagnostics, list) else []
    stable_years = age_cfg.get("stable_years", [])

    k_min = int(age_cfg.get("k_min", 1))
    k_max = int(age_cfg.get("k_max", 6))
    min_n = int(age_cfg.get("min_n_per_group", 60))
    min_sep = float(age_cfg.get("min_component_separation_mm", 0))
    require_stable_k = bool(age_cfg.get("require_stable_k", False))
    min_delta_bic = float(age_cfg.get("min_delta_bic", 10.0))  # optional stability threshold

    output_weak_years = bool(age_cfg.get("output_weak_years", False))
    low_conf_threshold = float(age_cfg.get("low_conf_threshold", 0.6))
    anchor_min_majority = float(age_cfg.get("anchor_min_majority", 0.6))

    host_key_path = age_cfg.get("host_age_key_path")
    anchor_to_host = bool(age_cfg.get("anchor_to_host_key", age_cfg.get("anchor_labels_to_host_key", False)))
    host_key = None
    if host_key_path:
        p_key = (root / str(host_key_path)).resolve() if not str(host_key_path).startswith("/") else Path(str(host_key_path))
        if p_key.exists():
            host_key = load_host_age_key(p_key)
            logging.info("Host age key: %s", p_key)
        else:
            logging.warning("Host age key path not found: %s", p_key)

    in_path = first_existing(
        processed_dir / "analysis_master.parquet",
        processed_dir / "brown_trout_fish.parquet",
    )
    if in_path is None:
        raise SystemExit(f"No processed input found in {processed_dir}. Run 03_build_analysis_dataset.py first.")

    df = pd.read_parquet(in_path)
    need = {"fish_id", "year", "length_mm"}
    if not need.issubset(df.columns):
        raise SystemExit(f"Input {in_path.name} must include columns: {sorted(need)}")

    fish = df[[c for c in ["fish_id", "year", "reach", "length_mm"] if c in df.columns]].copy()
    if "reach" not in fish.columns:
        fish["reach"] = "all"

    fish["year"] = pd.to_numeric(fish["year"], errors="coerce").astype("Int64")
    fish["length_mm"] = pd.to_numeric(fish["length_mm"], errors="coerce")
    fish = fish.dropna(subset=["year", "length_mm"]).copy()
    fish = fish[(fish["year"] >= y_min) & (fish["year"] <= y_max)].copy()
    fish = fish[fish["length_mm"] > 0].copy()

    if fish.empty:
        raise SystemExit("No valid fish length records after filtering.")

    # ----------------------------
    # Run one fitting pass
    # ----------------------------
    def run_one(fish_in: pd.DataFrame, fit_cols: list[str], out_tag: str) -> None:
        """Run one fitting pass for the chosen grouping columns and output tag."""
        fish = fish_in.copy()

        # Initialize output columns.
        fish["age_class"] = pd.NA
        fish["age_anchored"] = pd.NA
        fish["anchor_purity"] = pd.NA
        fish["age_host"] = pd.NA
        fish["p_age"] = pd.NA
        fish["k_selected"] = pd.NA
        fish["status"] = "SKIP"
        fish["reason"] = "not_fit"

        if host_key is not None:
            fish["age_host"] = assign_host_age(fish["length_mm"], host_key)

        bic_rows = []
        sum_rows = []
        comp_rows = []

        for key, g in fish.groupby(fit_cols, dropna=False):
            key = key if isinstance(key, tuple) else (key,)
            key_dict = dict(zip(fit_cols, key))

            x = g["length_mm"].to_numpy(dtype=float)
            n = int(np.isfinite(x).sum())

            status, reason = "OK", ""
            model: Optional[GaussianMixture] = None
            bic = pd.DataFrame(columns=["k", "bic"])
            k_sel: Optional[int] = None
            delta_bic: Optional[float] = None
            min_sep_obs: Optional[float] = None

            if n < min_n:
                status, reason = "SKIP", f"min_n_per_group ({n}<{min_n})"
            else:
                model, bic = fit_best_gmm_loglength(x, k_min, k_max, seed)
                if model is None:
                    status, reason = "SKIP", "fit_failed"
                else:
                    k_sel = int(model.n_components)

                    if require_stable_k and len(bic.dropna()) >= 2:
                        b = bic.sort_values("bic").reset_index(drop=True)
                        delta_bic = float(b.loc[1, "bic"] - b.loc[0, "bic"])  # second-best minus best
                        if delta_bic < min_delta_bic:
                            msg = f"unstable_k (delta_bic={delta_bic:.1f}<{min_delta_bic:.1f})"
                            if output_weak_years:
                                status, reason = "WEAK", msg
                            else:
                                status, reason = "SKIP", msg

                    if status == "OK" and min_sep > 0 and k_sel and k_sel > 1:
                        mu = model.means_.reshape(-1)
                        var = float(np.asarray(model.covariances_).reshape(-1)[0])
                        means_mm = np.sort(expected_means_mm_log_normal(mu, var))
                        diffs = np.diff(means_mm)
                        min_sep_obs = float(np.min(diffs)) if diffs.size else None
                        if diffs.size and np.any(diffs < min_sep):
                            status, reason = "SKIP", f"components_too_close (min_diff={min_sep_obs:.1f}<{min_sep:.1f})"

            if not bic.empty and "bic" in bic.columns:
                for _, r in bic.iterrows():
                    if pd.notna(r.get("bic")):
                        bic_rows.append({**key_dict, "n": n, "k": int(r["k"]), "bic": float(r["bic"])})

            if status in ("OK", "WEAK") and model is not None:
                X = np.log(g["length_mm"].to_numpy(dtype=float)).reshape(-1, 1)
                probs = model.predict_proba(X)
                comp = probs.argmax(axis=1)

                mu = model.means_.reshape(-1)
                var = float(np.asarray(model.covariances_).reshape(-1)[0])
                means_mm = expected_means_mm_log_normal(mu, var)
                order = np.argsort(means_mm)

                # Store age_class as component rank by mean length.
                comp_to_age = {int(c): int(i) for i, c in enumerate(order)}

                age_class_vec = np.array([comp_to_age[int(c)] for c in comp], dtype=int)
                fish.loc[g.index, "age_class"] = age_class_vec
                fish.loc[g.index, "p_age"] = probs.max(axis=1)
                fish.loc[g.index, "k_selected"] = int(model.n_components)
                fish.loc[g.index, "status"] = status
                fish.loc[g.index, "reason"] = "" if status == "OK" else reason

                # Optionally map mixture components to host ages.
                anchor_map: Dict[int, Any] = {}
                anchor_purity_map: Dict[int, Any] = {}
                if anchor_to_host and host_key is not None and fish.loc[g.index, "age_host"].notna().any():
                    tmp = pd.DataFrame({"age_class": age_class_vec, "age_host": fish.loc[g.index, "age_host"]})
                    for a in range(int(model.n_components)):
                        hh = tmp.loc[tmp["age_class"] == a, "age_host"].dropna()
                        if hh.empty:
                            anchor_map[a] = pd.NA
                            anchor_purity_map[a] = pd.NA
                            continue

                        mode_age = hh.mode().iloc[0]
                        purity = float((hh == mode_age).mean())
                        anchor_purity_map[a] = purity
                        anchor_map[a] = int(mode_age) if purity >= anchor_min_majority else pd.NA

                    fish.loc[g.index, "age_anchored"] = pd.array(
                        [anchor_map.get(int(a), pd.NA) for a in age_class_vec],
                        dtype="Int64",
                    )
                    fish.loc[g.index, "anchor_purity"] = [anchor_purity_map.get(int(a), pd.NA) for a in age_class_vec]

                # Build component summary rows.
                mu_o = mu[order]
                w_o = model.weights_.reshape(-1)[order]
                means_o = means_mm[order]
                bounds = []
                for i in range(len(mu_o) - 1):
                    b = boundary_between_components(float(mu_o[i]), float(w_o[i]), float(mu_o[i + 1]), float(w_o[i + 1]), float(var))
                    bounds.append(b)

                for i in range(len(mu_o)):
                    low = 0.0 if i == 0 else float(bounds[i - 1])
                    high = float("inf") if i == len(mu_o) - 1 else float(bounds[i])
                    host_label = None
                    if host_key is not None:
                        hit = host_key[(host_key["len_min_mm"] <= float(means_o[i])) & (float(means_o[i]) < host_key["len_max_mm"])].head(1)
                        host_label = str(hit["age_label"].iloc[0]) if not hit.empty else None

                    comp_rows.append(
                        {
                            **key_dict,
                            "k": int(model.n_components),
                            "component": int(i),
                            "mean_mm": float(means_o[i]),
                            "sd_mm": lognormal_sd_mm(float(mu_o[i]), float(var)),
                            "weight": float(w_o[i]),
                            "boundary_low_mm": low,
                            "boundary_high_mm": high,
                            "host_age_label": host_label,
                            "anchor_age": anchor_map.get(int(i), pd.NA),
                            "anchor_purity": anchor_purity_map.get(int(i), pd.NA),
                        }
                    )
            else:
                fish.loc[g.index, "status"] = status
                fish.loc[g.index, "reason"] = reason
                fish.loc[g.index, "k_selected"] = k_sel

            sum_rows.append(
                {
                    **key_dict,
                    "n": n,
                    "k_selected": k_sel,
                    "delta_bic": delta_bic,
                    "min_sep_obs_mm": min_sep_obs,
                    "status": status,
                    "reason": reason,
                }
            )

            logging.info(
                "Run=%s | Group %s | n=%d | %s %s",
                out_tag or "primary",
                key_dict,
                n,
                status,
                ("(" + reason + ")") if reason else "",
            )

        ensure_dir(results_tables)
        ensure_dir(results_figures)

        cols = [
            "fish_id",
            "year",
            "reach",
            "length_mm",
            "age_class",
            "age_anchored",
            "anchor_purity",
            "p_age",
            "k_selected",
            "status",
            "reason",
        ]
        if "age_host" in fish.columns:
            cols.append("age_host")
        age_assign = fish[cols].copy()
        atomic_write_parquet(age_assign, tagged_path(results_tables / "age_assignments.parquet", out_tag))

        summary = pd.DataFrame(sum_rows)
        atomic_write_parquet(summary, tagged_path(results_tables / "age_mixture_summary.parquet", out_tag))

        bic_all = pd.DataFrame(bic_rows)
        atomic_write_parquet(bic_all, tagged_path(results_tables / "age_mixture_bic.parquet", out_tag))

        # Optional component summary table.
        if comp_rows:
            atomic_write_parquet(pd.DataFrame(comp_rows), tagged_path(results_tables / "age_mixture_components.parquet", out_tag))

        # Build numbers-at-age by year x reach.
        use = age_assign[age_assign["status"].isin(["OK", "WEAK"])].copy()
        n_at_age = (
            use.dropna(subset=["age_class"])  # type: ignore[arg-type]
            .assign(age=lambda d: pd.to_numeric(d["age_class"], errors="coerce").astype("Int64"))
            .groupby(["year", "reach", "age"], dropna=False)
            .size()
            .reset_index(name="n")
        )

        # Attach status and reason by year x reach.
        combos = fish[["year", "reach"]].drop_duplicates()
        status_by = build_status_by(summary, combos)
        n_at_age = n_at_age.merge(status_by, on=["year", "reach"], how="left")

        # Add placeholder rows for skipped combos with no age rows.
        have = set(map(tuple, n_at_age[["year", "reach"]].drop_duplicates().to_numpy().tolist()))
        extra = []
        for _, r in status_by.iterrows():
            k = (int(r["year"]), r["reach"])
            if k not in have and str(r.get("status", "")) != "OK":
                extra.append({"year": k[0], "reach": k[1], "age": pd.NA, "n": pd.NA, **r.drop(["year", "reach"]).to_dict()})

        if extra:
            n_at_age = pd.concat([n_at_age, pd.DataFrame(extra)], ignore_index=True, sort=False)

        n_at_age = n_at_age[["year", "reach", "age", "n", "k_selected", "status", "reason"]]
        atomic_write_parquet(n_at_age, tagged_path(results_tables / "n_at_age.parquet", out_tag))

        # Build numbers-at-age from anchored labels.
        if "age_anchored" in age_assign.columns and age_assign["age_anchored"].notna().any():
            n_at_age_a = (
                use.dropna(subset=["age_anchored"])
                .assign(age=lambda d: pd.to_numeric(d["age_anchored"], errors="coerce").astype("Int64"))
                .groupby(["year", "reach", "age"], dropna=False)
                .size()
                .reset_index(name="n")
            )
            n_at_age_a = n_at_age_a.merge(status_by, on=["year", "reach"], how="left")

            have_a = set(map(tuple, n_at_age_a[["year", "reach"]].drop_duplicates().to_numpy().tolist()))
            extra_a = []
            for _, r in status_by.iterrows():
                k = (int(r["year"]), r["reach"])
                if k not in have_a and str(r.get("status", "")) not in ("OK", "WEAK"):
                    extra_a.append({"year": k[0], "reach": k[1], "age": pd.NA, "n": pd.NA, **r.drop(["year", "reach"]).to_dict()})

            if extra_a:
                n_at_age_a = pd.concat([n_at_age_a, pd.DataFrame(extra_a)], ignore_index=True, sort=False)

            n_at_age_a = n_at_age_a[["year", "reach", "age", "n", "k_selected", "status", "reason"]]
            atomic_write_parquet(n_at_age_a, tagged_path(results_tables / "n_at_age_anchored.parquet", out_tag))

        # Write small diagnostic tables.
        if host_key is not None and fish["age_host"].notna().any():
            c1 = (
                use.dropna(subset=["age_class", "age_host"])
                .assign(age_class=lambda d: pd.to_numeric(d["age_class"], errors="coerce").astype("Int64"))
                .assign(age_host=lambda d: pd.to_numeric(d["age_host"], errors="coerce").astype("Int64"))
                .groupby(["year", "reach", "age_class", "age_host"], dropna=False)
                .size()
                .reset_index(name="n")
            )
            atomic_write_parquet(c1, tagged_path(results_tables / "age_crosstab_class_vs_host.parquet", out_tag))

            if "age_anchored" in use.columns and use["age_anchored"].notna().any():
                c2 = (
                    use.dropna(subset=["age_anchored", "age_host"])
                    .assign(age_anchored=lambda d: pd.to_numeric(d["age_anchored"], errors="coerce").astype("Int64"))
                    .assign(age_host=lambda d: pd.to_numeric(d["age_host"], errors="coerce").astype("Int64"))
                    .groupby(["year", "reach", "age_anchored", "age_host"], dropna=False)
                    .size()
                    .reset_index(name="n")
                )
                atomic_write_parquet(c2, tagged_path(results_tables / "age_crosstab_anchored_vs_host.parquet", out_tag))

        if not use.empty and "p_age" in use.columns:
            p = pd.to_numeric(use["p_age"], errors="coerce")
            low = (p < low_conf_threshold)
            low_tbl = (
                use.assign(low_conf=low)
                .groupby(["year", "reach"], dropna=False)
                .agg(n_total=("fish_id", "size"), n_low_conf=("low_conf", "sum"))
                .reset_index()
            )
            low_tbl["prop_low_conf"] = low_tbl["n_low_conf"] / low_tbl["n_total"]
            atomic_write_parquet(low_tbl, tagged_path(results_tables / "age_mixture_low_confidence.parquet", out_tag))

        # Optionally write numbers-at-age from the host key.
        if host_key is not None and fish["age_host"].notna().any():
            n_host = (
                fish.dropna(subset=["age_host"])
                .assign(age=lambda d: pd.to_numeric(d["age_host"], errors="coerce").astype("Int64"))
                .groupby(["year", "reach", "age"], dropna=False)
                .size()
                .reset_index(name="n")
            )
            n_host["status"] = "OK"
            n_host["reason"] = "host_age_key"
            atomic_write_parquet(
                n_host[["year", "reach", "age", "n", "status", "reason"]],
                tagged_path(results_tables / "n_at_age_host.parquet", out_tag),
            )

        # Write one diagnostic length-frequency figure.
        ok_years = (
            age_assign.loc[age_assign["status"].isin(["OK", "WEAK"]), "year"]
            .dropna()
            .astype(int)
            .sort_values()
            .unique()
            .tolist()
        )
        if ok_years:
            fig_h = max(3.0, 2.2 * len(ok_years))
            fig, axes = plt.subplots(len(ok_years), 1, figsize=(8, fig_h), sharex=True)
            if len(ok_years) == 1:
                axes = [axes]

            for ax, yr in zip(axes, ok_years):
                d = age_assign[(age_assign["status"].isin(["OK", "WEAK"])) & (age_assign["year"] == yr)].copy()
                d = d.dropna(subset=["age_class"])
                if d.empty:
                    ax.set_axis_off()
                    continue

                ages = sorted(pd.to_numeric(d["age_class"], errors="coerce").dropna().astype(int).unique().tolist())
                x = d["length_mm"].to_numpy(dtype=float)
                bins = np.histogram_bin_edges(x, bins=20)

                # Overlay host reference bands if available.
                if host_key is not None:
                    overlay_host_age_bands(ax, host_key, float(np.nanmin(x)), float(np.nanmax(x)))

                age_int = pd.to_numeric(d["age_class"], errors="coerce").astype("Int64")
                for a in ages:
                    xa = d.loc[age_int == a, "length_mm"].to_numpy(dtype=float)
                    ax.hist(xa, bins=bins, alpha=0.6, label=f"age {a}")

                k_sel = d["k_selected"].dropna().astype(int).mode().iloc[0] if d["k_selected"].notna().any() else None
                ax.set_title(f"{yr} (n={len(d)}{', K=' + str(k_sel) if k_sel is not None else ''})")
                ax.set_ylabel("count")
                ax.legend(
                    loc="upper right",
                    bbox_to_anchor=(0.99, 0.9),
                    frameon=True,
                    framealpha=0.85,
                    fontsize=8,
                    ncol=min(4, max(1, len(ages))),
                )

            axes[-1].set_xlabel("length_mm")
            fig.tight_layout()
            fig.savefig(tagged_path(results_figures / "age_mixture_assignments.png", out_tag), dpi=150)
            plt.close(fig)

        ok_groups = int((summary["status"] == "OK").sum()) if not summary.empty else 0
        skip_groups = int((summary["status"] != "OK").sum()) if not summary.empty else 0

        tag_msg = f"__{out_tag}" if out_tag else ""
        print(f"[age_mixture{tag_msg}] input={in_path.relative_to(root)} fish={len(age_assign)}")
        print(f"[age_mixture{tag_msg}] groups_ok={ok_groups} groups_skip={skip_groups}")
        print(f"[age_mixture{tag_msg}] wrote: {tagged_path(results_tables / 'age_assignments.parquet', out_tag).relative_to(root)}")
        print(f"[age_mixture{tag_msg}] wrote: {tagged_path(results_tables / 'n_at_age.parquet', out_tag).relative_to(root)}")
        if ok_years:
            print(f"[age_mixture{tag_msg}] wrote: {tagged_path(results_figures / 'age_mixture_assignments.png', out_tag).relative_to(root)}")

    # ----------------------------
    # Run primary outputs
    # ----------------------------
    fish_base = fish.copy()
    if mode == "by_year":
        run_one(fish_base, ["year"], "")
    elif mode == "by_year_reach":
        run_one(fish_base, ["year", "reach"], "")
    elif mode == "pool_all_years":
        # One pooled fit across all years, with optional reach splits.
        if pool_split_by_reach:
            run_one(fish_base, ["reach"], "")
        else:
            # Fit one fully pooled group using a constant grouping column.
            fish_one = fish_base.copy()
            fish_one["pool_group"] = "pool_all"
            run_one(fish_one, ["pool_group"], "")
    else:
        raise SystemExit(f"Unknown age_mixture.mode: {mode}")

    # ----------------------------
    # Run optional diagnostics
    # ----------------------------
    if "pool_stable_years" in diagnostics and stable_years:
        yrs = sorted([int(y) for y in stable_years])
        tag = f"pool_stable_{yrs[0]}_{yrs[-1]}"
        fish_stable = fish[fish["year"].isin(yrs)].copy()
        if fish_stable.empty:
            logging.warning("Diagnostics pool_stable_years requested but no fish found for years=%s", yrs)
        else:
            if pool_split_by_reach:
                run_one(fish_stable, ["reach"], tag)
            else:
                fish_stable["pool_group"] = tag
                run_one(fish_stable, ["pool_group"], tag)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())