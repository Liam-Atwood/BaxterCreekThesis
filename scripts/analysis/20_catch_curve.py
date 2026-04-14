#!/usr/bin/env python3
"""20_catch_curve.py

Purpose:
    Estimate total mortality (Z) from catch curves using age counts from the
    age-mixture step.

What this script does:
    1. Checks whether each catch curve is feasible.
    2. Fits the main catch curve and writes Z.
    3. Writes sensitivity results for alternate age windows.
    4. Writes truncation and fishing-mortality support tables.

This is a conservative step. If the fitted ages are not defensible, the script
writes WEAK or SKIP results instead of forcing an estimate.

Inputs:
    results/tables/n_at_age.parquet or .csv
    results/tables/age_assignments.parquet or .csv
    config/config.yaml

Outputs:
    results/tables/mortality_Z.parquet
    results/tables/catch_curve_sensitivity.parquet
    results/tables/fishing_mortality_F_sensitivity.csv
    results/tables/truncation_metrics.parquet
    reports/20_catch_curve.log
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd

try:
    import yaml
except Exception as e:  # pragma: no cover
    raise SystemExit("Missing dependency: PyYAML (pip install pyyaml)") from e

try:
    from scipy.stats import t as t_dist
except Exception:  # pragma: no cover
    t_dist = None


def repo_root() -> Path:
    """Return the repository root folder."""
    return Path(__file__).resolve().parents[2]



def load_config(root: Path) -> dict:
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



def atomic_write_parquet(df: pd.DataFrame, out_path: Path) -> None:
    """Write a parquet file through a temporary file, then replace the target."""
    ensure_dir(out_path.parent)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(out_path)



def first_existing(*paths: Path) -> Path | None:
    """Return the first path that exists, or None if none exist."""
    for p in paths:
        if p.exists():
            return p
    return None



def tcrit(n_points: int) -> float:
    """Return the 95% t critical value for the fitted number of age points."""
    if t_dist is None or n_points <= 2:
        return 1.96
    return float(t_dist.ppf(0.975, df=n_points - 2))



def fit_catch_curve(d: pd.DataFrame, amin: int, amax: int, guards: dict) -> dict:
    """Fit one catch curve for a selected age window.

    The fit uses ln(N_age) ~ age after applying the configured feasibility
    guards. If the fit is not defensible, the function returns SKIP with a
    reason instead of forcing a result.
    """
    min_nonzero = int(guards["min_nonzero_ages"])
    consec = bool(guards["require_consecutive_ages"])
    min_total = int(guards["min_total_n_in_fit"])
    min_per_age = int(guards["min_n_per_age"])

    x = d.copy()
    x["age"] = pd.to_numeric(x["age"], errors="coerce")
    x["n"] = pd.to_numeric(x["n"], errors="coerce")
    x = x.dropna(subset=["age", "n"])
    x = x[(x["age"] >= amin) & (x["age"] <= amax) & (x["n"] >= min_per_age)]
    if x.empty:
        return {"status": "SKIP", "reason": "no_data_in_age_range"}

    x = x.groupby("age", as_index=False)["n"].sum()
    ages = np.sort(x["age"].astype(int).to_numpy())

    if len(ages) < min_nonzero:
        return {"status": "SKIP", "reason": f"min_nonzero_ages ({len(ages)}<{min_nonzero})"}
    if consec and int(ages.max() - ages.min() + 1) != int(len(ages)):
        return {"status": "SKIP", "reason": "non_consecutive_ages"}

    n_total = float(x["n"].sum())
    if n_total < min_total:
        return {"status": "SKIP", "reason": f"min_total_n_in_fit ({int(n_total)}<{min_total})"}

    X = ages.astype(float)
    Y = np.log(x["n"].to_numpy(dtype=float))
    n_points = int(len(X))
    if n_points < 3:
        return {"status": "SKIP", "reason": "need_at_least_3_ages"}

    xb = float(X.mean())
    ssx = float(((X - xb) ** 2).sum())
    if ssx <= 0:
        return {"status": "SKIP", "reason": "zero_age_variance"}

    slope = float(((X - xb) * (Y - float(Y.mean()))).sum() / ssx)
    intercept = float(Y.mean() - slope * xb)

    resid = Y - (intercept + slope * X)
    mse = float((resid**2).sum() / (n_points - 2))
    se_slope = float(np.sqrt(mse / ssx))

    Z = -slope
    tc = tcrit(n_points)
    return {
        "status": "OK",
        "reason": "",
        "Z": float(Z),
        "Z_ci_low": float(Z - tc * se_slope),
        "Z_ci_high": float(Z + tc * se_slope),
        "ages_used": ages.tolist(),
        "n_total_used": int(n_total),
        "n_points": n_points,
    }



def bootstrap_ci(fish_ages: np.ndarray, ages_used: list[int], min_n_per_age: int, n_boot: int, seed: int) -> dict:
    """Build an optional bootstrap confidence interval for a fitted curve.

    The bootstrap resamples fish-level ages inside the ages used by the fitted
    curve. If too few bootstrap fits succeed, the function returns a skip
    reason and the main script keeps the regression-based interval.
    """
    if fish_ages.size == 0 or len(ages_used) < 3:
        return {"ok": False, "reason": "no_fish"}

    ages_used = list(map(int, ages_used))
    fish_fit = fish_ages[np.isin(fish_ages, ages_used)]
    if fish_fit.size == 0:
        return {"ok": False, "reason": "no_fish_in_ages_used"}

    idx = {a: i for i, a in enumerate(ages_used)}
    rng = np.random.default_rng(seed)
    n_draw = int(fish_fit.size)

    z = []
    for _ in range(int(n_boot)):
        samp = rng.choice(fish_fit, size=n_draw, replace=True)
        c = np.zeros(len(ages_used), dtype=int)
        for a in samp:
            c[idx[int(a)]] += 1
        if c.min() < min_n_per_age:
            continue
        X = np.array(ages_used, float)
        Y = np.log(c.astype(float))
        xb = float(X.mean())
        ssx = float(((X - xb) ** 2).sum())
        if ssx <= 0:
            continue
        slope = float(((X - xb) * (Y - float(Y.mean()))).sum() / ssx)
        z.append(-slope)

    if len(z) < max(30, int(0.2 * n_boot)):
        return {"ok": False, "reason": f"too_few_successful_bootstraps ({len(z)})"}

    z = np.array(z, float)
    return {
        "ok": True,
        "boot_n": int(len(z)),
        "ci_low": float(np.quantile(z, 0.025)),
        "ci_high": float(np.quantile(z, 0.975)),
    }



def main() -> int:
    """Run the catch-curve step and write all mortality support outputs."""
    root = repo_root()
    cfg = load_config(root)

    # Read basic paths from config.
    paths = cfg.get("paths", {}) or {}
    results_tables = root / paths.get("results_tables", "results/tables")
    reports_dir = root / paths.get("reports_dir", "reports")

    setup_logging(reports_dir / "20_catch_curve.log")
    logging.info("Starting catch curves")

    # Read catch-curve settings and stop early if this step is disabled.
    cc = cfg.get("catch_curve", {}) or {}
    if not bool(cc.get("enabled", True)):
        print("[catch_curve] disabled in config")
        return 0

    project = cfg.get("project", {}) or {}
    seed = int(project.get("random_seed", 123))

    # Choose the grouping level and the main recruited-age window.
    group_level = str(cc.get("group_level", "year_reach")).lower()
    group_cols = ["year", "reach"] if group_level == "year_reach" else ["year"]

    amin0 = int(cc.get("recruited_age_min", 2))
    amax0 = int(cc.get("recruited_age_max", 5))

    # Choose which age source will be used for the fit.
    age_source = str(cc.get("age_source", "mixture")).lower()

    # Read optional exploratory settings.
    allow_gaps = bool(cc.get("allow_gaps", False))
    plus_group_age = cc.get("plus_group_age", None)

    # Normalize the plus-group value before using it.
    if isinstance(plus_group_age, str) and plus_group_age.strip() == "":
        plus_group_age = None
    if pd.isna(plus_group_age):
        plus_group_age = None
    else:
        plus_group_age = int(plus_group_age)

    run_note = "gaps_allowed_exploratory" if allow_gaps else ""
    age_scale = f"plus_group_{plus_group_age}" if plus_group_age is not None else "raw"

    # Build the fit guards from config.
    guards = {
        "min_nonzero_ages": int(cc.get("min_nonzero_ages", 3)),
        "require_consecutive_ages": bool(cc.get("require_consecutive_ages", True)),
        "min_total_n_in_fit": int(cc.get("min_total_n_in_fit", 15)),
        "min_n_per_age": int(cc.get("min_n_per_age", 3)),
    }

    if allow_gaps:
        guards["require_consecutive_ages"] = False

    # Read sensitivity windows. If none are provided, use the main window.
    ranges = cc.get("sensitivity_ranges") or []
    if not isinstance(ranges, list) or not ranges:
        ranges = [{"recruited_age_min": amin0, "recruited_age_max": amax0}]

    # Read optional bootstrap settings.
    boot = cc.get("bootstrap", {}) or {}
    boot_enabled = bool(boot.get("enabled", False))
    n_boot = int(boot.get("n_boot", 500))

    # Read optional natural mortality values used for F = Z - M support output.
    M_vals = (cfg.get("natural_mortality_M", {}) or {}).get("values", [])
    if not isinstance(M_vals, list):
        M_vals = []

    # Load the main age-count and fish-level age tables.
    in_na = first_existing(results_tables / "n_at_age.parquet", results_tables / "n_at_age.csv")
    in_aa = first_existing(results_tables / "age_assignments.parquet", results_tables / "age_assignments.csv")
    if in_na is None or in_aa is None:
        raise SystemExit("Missing mixture outputs. Run 10_age_mixture.py first.")

    n_at_age = pd.read_parquet(in_na) if in_na.suffix == ".parquet" else pd.read_csv(in_na)
    age_assign = pd.read_parquet(in_aa) if in_aa.suffix == ".parquet" else pd.read_csv(in_aa)

    # Switch to host or anchored ages if requested.
    # If a matching n-at-age table is missing, rebuild counts from age_assignments.
    if age_source in {"host", "anchored"}:
        alt = None
        if age_source == "host":
            alt = first_existing(results_tables / "n_at_age_host.parquet", results_tables / "n_at_age_host.csv")
            age_col = "age_host"
        else:
            alt = first_existing(results_tables / "n_at_age_anchored.parquet", results_tables / "n_at_age_anchored.csv")
            age_col = "age_anchored"

        if alt is not None:
            n_at_age = pd.read_parquet(alt) if alt.suffix == ".parquet" else pd.read_csv(alt)
        else:
            if age_col not in age_assign.columns:
                raise SystemExit(f"Requested age_source='{age_source}' but '{age_col}' not found in age_assignments")
            tmp = age_assign.copy()
            tmp["age"] = pd.to_numeric(tmp[age_col], errors="coerce").astype("Int64")
            tmp = tmp.dropna(subset=["age"])
            n_at_age = (
                tmp.groupby(["year", "reach", "age"], dropna=False)
                .size()
                .reset_index(name="n")
            )
            n_at_age["status"] = "OK"
            n_at_age["reason"] = f"age_source={age_source}"

    # Standardize year and reach fields so grouping is consistent.
    for df in (n_at_age, age_assign):
        if "year" in df.columns:
            df["year"] = pd.to_numeric(df["year"], errors="coerce").astype("Int64")
        if "reach" not in df.columns:
            df["reach"] = "all"

    groups = age_assign[group_cols].drop_duplicates().dropna().copy()

    # Collect output rows in memory, then write once at the end.
    z_rows, sens_rows, trunc_rows, F_rows = [], [], [], []

    # Build truncation support metrics for every group.
    # This table is written even when no catch curve is feasible.
    for _, r in groups.iterrows():
        key = {c: r[c] for c in group_cols}
        g = age_assign
        for c in group_cols:
            g = g[g[c] == key[c]]

        L = pd.to_numeric(g.get("length_mm"), errors="coerce").dropna().to_numpy(float)

        # For mixture ages, only use fish from usable mixture rows.
        # For host or anchored ages, use all fish with that age column.
        ok = g[g.get("status").isin(["OK", "WEAK"])].copy() if age_source == "mixture" else g.copy()
        if age_source == "host" and "age_host" in ok.columns:
            A_raw = pd.to_numeric(ok.get("age_host"), errors="coerce").dropna().to_numpy(int)
        elif age_source == "anchored" and "age_anchored" in ok.columns:
            A_raw = pd.to_numeric(ok.get("age_anchored"), errors="coerce").dropna().to_numpy(int)
        else:
            A_raw = pd.to_numeric(ok.get("age_class"), errors="coerce").dropna().to_numpy(int)

        A_fit = A_raw.copy()
        if plus_group_age is not None and len(A_fit):
            A_fit = np.minimum(A_fit, plus_group_age)

        trunc_rows.append(
            {
                **key,
                "n_fish_total": int(len(L)),
                "max_length_mm": float(np.nanmax(L)) if len(L) else np.nan,
                "p90_length_mm": float(np.nanpercentile(L, 90)) if len(L) else np.nan,
                "n_fish_with_age": int(len(A_raw)),
                "max_age": int(A_raw.max()) if len(A_raw) else np.nan,
                "prop_age_ge_recruited_max": float((A_raw >= amax0).mean()) if len(A_raw) else np.nan,
                "max_age_for_fit": int(A_fit.max()) if len(A_fit) else np.nan,
                "age_scale": age_scale,
            }
        )

    # Fit catch curves group by group.
    for _, r in groups.iterrows():
        key = {c: r[c] for c in group_cols}

        g_na = n_at_age
        for c in group_cols:
            g_na = g_na[g_na[c] == key[c]]

        # Carry forward the upstream mixture status.
        # Weak or skipped age structure should not be promoted here.
        mix_status = str(g_na["status"].iloc[0]) if (not g_na.empty and "status" in g_na.columns) else "SKIP"
        mix_reason = str(g_na.get("reason", "").iloc[0]) if (not g_na.empty and "reason" in g_na.columns) else "missing_n_at_age"
        k_selected = g_na["k_selected"].iloc[0] if (not g_na.empty and "k_selected" in g_na.columns) else np.nan

        if mix_status == "WEAK":
            prefix = "age_mixture" if age_source == "mixture" else age_source
            reason = f"{prefix}_{mix_reason}" if mix_reason else f"{prefix}_weak"
            logging.info("Group %s | WEAK | %s", key, reason)
            z_rows.append({**key, "recruited_age_min": amin0, "recruited_age_max": amax0, "Z": np.nan, "Z_ci_low": np.nan, "Z_ci_high": np.nan,
                           "ages_used": "", "includes_age1": False, "n_points": 0, "n_total_used": 0, "k_selected": k_selected,
                           "age_scale": age_scale, "note": run_note, "status": "WEAK", "reason": reason})
            for rr in ranges:
                sens_rows.append({**key, "recruited_age_min": int(rr.get("recruited_age_min", amin0)), "recruited_age_max": int(rr.get("recruited_age_max", amax0)),
                                  "Z": np.nan, "includes_age1": False, "status": "WEAK", "reason": reason, "n_points": 0, "n_total_used": 0,
                                  "age_scale": age_scale, "note": run_note})
            continue

        if mix_status != "OK":
            prefix = "age_mixture" if age_source == "mixture" else age_source
            reason = f"{prefix}_{mix_reason}" if mix_reason else f"{prefix}_not_ok"
            logging.info("Group %s | SKIP | %s", key, reason)
            z_rows.append({**key, "recruited_age_min": amin0, "recruited_age_max": amax0, "Z": np.nan, "Z_ci_low": np.nan, "Z_ci_high": np.nan,
                           "ages_used": "", "includes_age1": False, "n_points": 0, "n_total_used": 0, "k_selected": k_selected,
                           "age_scale": age_scale, "note": run_note, "status": "SKIP", "reason": reason})
            for rr in ranges:
                sens_rows.append({**key, "recruited_age_min": int(rr.get("recruited_age_min", amin0)), "recruited_age_max": int(rr.get("recruited_age_max", amax0)),
                                  "Z": np.nan, "includes_age1": False, "status": "SKIP", "reason": reason, "n_points": 0, "n_total_used": 0,
                                  "age_scale": age_scale, "note": run_note})
            continue

        # Apply optional plus-grouping on the fitted age axis.
        g_fit = g_na.copy()
        if plus_group_age is not None and "age" in g_fit.columns:
            g_fit["age"] = pd.to_numeric(g_fit["age"], errors="coerce")
            g_fit.loc[g_fit["age"] >= plus_group_age, "age"] = plus_group_age

        # Run all sensitivity windows first.
        z_ok = []
        for rr in ranges:
            amin = int(rr.get("recruited_age_min", amin0))
            amax = int(rr.get("recruited_age_max", amax0))
            fit = fit_catch_curve(g_fit, amin, amax, guards)
            ages_used = fit.get("ages_used", []) or []
            includes_age1 = bool(1 in set(map(int, ages_used))) if fit.get("status") == "OK" else False

            sens_rows.append({**key, "recruited_age_min": amin, "recruited_age_max": amax, "Z": fit.get("Z", np.nan),
                              "status": fit.get("status", "SKIP"), "reason": fit.get("reason", ""),
                              "includes_age1": includes_age1,
                              "n_points": fit.get("n_points", 0), "n_total_used": fit.get("n_total_used", 0),
                              "age_scale": age_scale, "note": run_note})

            if fit.get("status") == "OK":
                z_ok.append(float(fit["Z"]))

        # Run the primary catch curve.
        fit = fit_catch_curve(g_fit, amin0, amax0, guards)
        if fit.get("status") != "OK":
            logging.info("Group %s | SKIP | %s", key, fit.get("reason", "catch_curve_failed"))
            z_rows.append({**key, "recruited_age_min": amin0, "recruited_age_max": amax0, "Z": np.nan, "Z_ci_low": np.nan, "Z_ci_high": np.nan,
                           "ages_used": "", "includes_age1": False, "n_points": 0, "n_total_used": 0, "k_selected": k_selected,
                           "Z_sd_sensitivity": float(np.std(z_ok, ddof=1)) if len(z_ok) >= 2 else np.nan,
                           "Z_range_sensitivity": float(max(z_ok) - min(z_ok)) if len(z_ok) >= 2 else np.nan,
                           "age_scale": age_scale, "note": run_note,
                           "status": "SKIP", "reason": fit.get("reason", "catch_curve_failed")})
            continue

        # Start with the regression-based interval.
        # Replace it with a bootstrap interval only if bootstrap succeeds.
        ci_low, ci_high, ci_method, note = float(fit["Z_ci_low"]), float(fit["Z_ci_high"]), "regression", ""
        if boot_enabled:
            g = age_assign
            for c in group_cols:
                g = g[g[c] == key[c]]
            ok = g[g.get("status") == "OK"].copy() if age_source == "mixture" else g.copy()
            if age_source == "host" and "age_host" in ok.columns:
                fish_ages = pd.to_numeric(ok.get("age_host"), errors="coerce").dropna().to_numpy(int)
            elif age_source == "anchored" and "age_anchored" in ok.columns:
                fish_ages = pd.to_numeric(ok.get("age_anchored"), errors="coerce").dropna().to_numpy(int)
            else:
                fish_ages = pd.to_numeric(ok.get("age_class"), errors="coerce").dropna().to_numpy(int)

            if plus_group_age is not None and len(fish_ages):
                fish_ages = np.minimum(fish_ages, plus_group_age)
            b = bootstrap_ci(fish_ages, fit["ages_used"], guards["min_n_per_age"], n_boot, seed + int(key.get("year", 0)) + 1000)
            if b.get("ok"):
                ci_low, ci_high, ci_method, note = float(b["ci_low"]), float(b["ci_high"]), "bootstrap", f"boot_n={b.get('boot_n')}"
            else:
                note = f"boot_skip={b.get('reason')}"

        ages_used = fit.get("ages_used", []) or []
        includes_age1 = bool(1 in set(map(int, ages_used)))

        z_rows.append({**key, "recruited_age_min": amin0, "recruited_age_max": amax0,
                       "Z": float(fit["Z"]), "Z_ci_low": ci_low, "Z_ci_high": ci_high, "ci_method": ci_method,
                       "ages_used": ",".join(map(str, fit["ages_used"])), "includes_age1": includes_age1,
                       "n_points": int(fit["n_points"]), "n_total_used": int(fit["n_total_used"]),
                       "k_selected": k_selected,
                       "Z_sd_sensitivity": float(np.std(z_ok, ddof=1)) if len(z_ok) >= 2 else np.nan,
                       "Z_range_sensitivity": float(max(z_ok) - min(z_ok)) if len(z_ok) >= 2 else np.nan,
                       "age_scale": age_scale, "note": run_note, "status": "OK", "reason": note})

        # Write simple F = Z - M support results for each provided M value.
        for M in M_vals:
            try:
                Mv = float(M)
            except Exception:
                continue
            F_rows.append({**key, "Z": float(fit["Z"]), "M": Mv, "F": float(fit["Z"]) - Mv})

        logging.info("Group %s | Z=%s | OK", key, float(fit["Z"]))

    # Write final outputs.
    ensure_dir(results_tables)
    atomic_write_parquet(pd.DataFrame(z_rows), results_tables / "mortality_Z.parquet")
    atomic_write_parquet(pd.DataFrame(sens_rows), results_tables / "catch_curve_sensitivity.parquet")
    atomic_write_parquet(pd.DataFrame(trunc_rows), results_tables / "truncation_metrics.parquet")
    pd.DataFrame(F_rows, columns=[*group_cols, "Z", "M", "F"]).to_csv(
        results_tables / "fishing_mortality_F_sensitivity.csv",
        index=False,
    )

    # Print a short run summary.
    out = pd.DataFrame(z_rows)
    ok = int((out.get("status") == "OK").sum()) if not out.empty else 0
    skip = int((out.get("status") != "OK").sum()) if not out.empty else 0

    print(f"[catch_curve] groups_ok={ok} groups_skip={skip}")
    print(f"[catch_curve] wrote: {results_tables.relative_to(root)}/mortality_Z.parquet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
