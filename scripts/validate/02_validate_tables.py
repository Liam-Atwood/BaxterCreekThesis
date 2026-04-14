#!/usr/bin/env python3
"""
02_validate_tables.py

Purpose:
  Validate the interim Parquet tables before the main thesis analysis starts.

This script:
  - checks that expected tables exist
  - checks required columns, primary keys, and foreign keys
  - checks a small set of plausibility rules from config
  - writes one HTML audit report

Pipeline role:
  Runs after 01_ingest_excel.py and before 03_build_analysis_dataset.py.

Inputs:
  data/interim/*.parquet

Outputs:
  reports/data_audit.html
  reports/02_validate_tables.log
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pandas as pd

try:
    import yaml
except Exception as e:  # pragma: no cover
    raise SystemExit("Missing dependency: PyYAML. Install it (e.g., pip install pyyaml).") from e


# Expected interim tables used by the pipeline.
# Keep this structure small and focused on the checks this script needs:
# primary keys, foreign keys, and a few core tables.
EXPECTED: Dict[str, Dict[str, Any]] = {
    "watersheds": {"pk": ["watershed_id"], "fks": []},
    "species": {"pk": ["species_code"], "fks": []},
    "sites": {"pk": ["site_id"], "fks": [("watershed_id", "watersheds", "watershed_id")]},
    "events": {"pk": ["event_id"], "fks": [("site_id", "sites", "site_id")]},
    "fish_catch": {
        "pk": [],
        "fks": [("event_id", "events", "event_id"), ("species_code", "species", "species_code")],
    },
    "chemistry": {"pk": ["event_id"], "fks": [("event_id", "events", "event_id")]},
    "habitat_transect": {
        "pk": ["event_id", "transect_no"],
        "fks": [("event_id", "events", "event_id")],
    },
    "habitat_bank": {
        "pk": ["event_id", "transect_no"],
        "fks": [("event_id", "events", "event_id")],
    },
    "habitat_land": {
        "pk": ["event_id", "transect_no", "use_type"],
        "fks": [("event_id", "events", "event_id")],
    },
    "habitat_feature": {
        "pk": ["event_id", "transect_no", "feature_type"],
        "fks": [("event_id", "events", "event_id")],
    },
    "habitat_segment": {
        "pk": ["event_id", "transect_no", "segment_no"],
        "fks": [("event_id", "events", "event_id")],
    },
    "hydro_stations": {"pk": ["station_id"], "fks": [("watershed_id", "watersheds", "watershed_id")]},
    "hydro_daily": {"pk": ["station_id", "date"], "fks": [("station_id", "hydro_stations", "station_id")]},
    "hydro_annual_extremes": {
        "pk": ["station_id", "year"],
        "fks": [("station_id", "hydro_stations", "station_id")],
    },
    # The workbook may also contain "definitions", but it is optional here.
}


def repo_root() -> Path:
    """
    Return the project root folder.

    This script lives under scripts/validate/, so the repo root is two levels up.
    """
    return Path(__file__).resolve().parents[2]


def load_config(root: Path) -> Dict[str, Any]:
    """
    Load the YAML config file if it exists.

    The script first looks for config/config.yaml, then falls back to root/config.yaml.
    If no config file is found, return an empty dict and use built-in defaults.
    """
    for p in (root / "config" / "config.yaml", root / "config.yaml"):
        if p.exists():
            with p.open("r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
    return {}


def ensure_dir(p: Path) -> None:
    """
    Create a directory if it does not already exist.
    """
    p.mkdir(parents=True, exist_ok=True)


def setup_logging(log_path: Path) -> None:
    """
    Configure logging to both a file and the console.
    """
    ensure_dir(log_path.parent)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[logging.FileHandler(log_path, encoding="utf-8"), logging.StreamHandler()],
    )


def add_issue(issues: List[Dict[str, Any]], severity: str, table: str, check: str, detail: str) -> None:
    """
    Add one audit finding to the issues list.
    """
    issues.append({"severity": severity, "table": table, "check": check, "detail": detail})


def read_tables(interim_dir: Path) -> Dict[str, pd.DataFrame]:
    """
    Read all interim Parquet tables from the interim folder.

    If a file cannot be read, store an empty DataFrame for that table and log the error.
    """
    tables: Dict[str, pd.DataFrame] = {}
    for p in sorted(interim_dir.glob("*.parquet")):
        # Skip any unexpected file that should not be read as a data table.
        if p.name == "ingest_manifest.csv":
            continue
        name = p.stem
        try:
            tables[name] = pd.read_parquet(p)
        except Exception as e:
            tables[name] = pd.DataFrame()
            logging.exception("Failed to read %s: %s", p, e)
    return tables


def main() -> int:
    """
    Run the table validation workflow and write the HTML audit report.

    Returns:
      0 if no errors were found.
      2 if one or more errors were found.
    """
    root = repo_root()
    cfg = load_config(root)

    # Read the main paths from config, with simple defaults.
    paths = (cfg.get("paths") or {}) if isinstance(cfg, dict) else {}
    interim_dir = root / paths.get("interim_dir", "data/interim")
    reports_dir = root / paths.get("reports_dir", "reports")

    setup_logging(reports_dir / "02_validate_tables.log")

    if not interim_dir.exists():
        raise SystemExit(f"Interim directory not found: {interim_dir}")

    tables = read_tables(interim_dir)
    if not tables:
        raise SystemExit(f"No parquet tables found in: {interim_dir}")

    # Read only the config values used by this script.
    project = (cfg.get("project") or {}) if isinstance(cfg, dict) else {}
    validation = (cfg.get("validation") or {}) if isinstance(cfg, dict) else {}

    y_min = int(project.get("analysis_year_min", 2017))
    y_max = int(project.get("analysis_year_max", 2023))
    target_species = project.get("target_species_code", None)

    max_len = float(validation.get("length_mm_max_plausible", 800))
    max_wt = float(validation.get("weight_g_max_plausible", 8000))
    max_q = float(validation.get("discharge_max_plausible", 999))
    hard_fail_hydro = bool(validation.get("hard_fail_on_missing_hydro_years", False))

    issues: List[Dict[str, Any]] = []
    logging.info("Repo root: %s", root)
    logging.info("Interim:   %s", interim_dir)
    logging.info("Tables:    %s", ", ".join(sorted(tables.keys())))

    # Check 1: expected tables must exist and must not be empty.
    for t in sorted(EXPECTED.keys()):
        if t not in tables:
            add_issue(issues, "ERROR", t, "missing_table", f"Expected {t}.parquet not found in {interim_dir}")
        elif tables[t].empty:
            add_issue(issues, "ERROR", t, "empty_table", "Table exists but has 0 rows.")

    # Check 2: required columns and primary key rules.
    for t, spec in EXPECTED.items():
        if t not in tables or tables[t].empty:
            continue
        df = tables[t]
        pk = spec["pk"]
        fks = spec.get("fks", [])

        # Required columns are the primary key columns plus the foreign key columns.
        required_cols = sorted(set(pk + [c for (c, _, _) in fks]))
        missing_cols = [c for c in required_cols if c not in df.columns]
        if missing_cols:
            add_issue(issues, "ERROR", t, "missing_columns", f"Missing required columns: {missing_cols}")
            continue

        # If a primary key is defined, it must be non-null and unique.
        if pk:
            if df[pk].isna().any().any():
                add_issue(issues, "ERROR", t, "pk_nulls", f"Primary key has missing values in columns: {pk}")

            dup = df.duplicated(subset=pk, keep=False).sum()
            if dup > 0:
                add_issue(issues, "ERROR", t, "pk_duplicates", f"Primary key not unique: {dup} duplicate rows by {pk}")

    # Check 3: foreign key references must point to valid rows in the related table.
    for t, spec in EXPECTED.items():
        if t not in tables or tables[t].empty:
            continue
        df = tables[t]
        for (col, ref_t, ref_col) in spec.get("fks", []):
            if ref_t not in tables or tables[ref_t].empty:
                add_issue(issues, "ERROR", t, "fk_ref_missing", f"FK {col}->{ref_t}.{ref_col} but {ref_t} missing/empty.")
                continue
            if col not in df.columns or ref_col not in tables[ref_t].columns:
                add_issue(issues, "ERROR", t, "fk_columns_missing", f"Missing FK columns for {col}->{ref_t}.{ref_col}.")
                continue

            left = df[col].dropna()
            right = set(tables[ref_t][ref_col].dropna().unique().tolist())
            bad = left[~left.isin(right)]
            if not bad.empty:
                sample = bad.unique().tolist()[:10]
                add_issue(
                    issues,
                    "ERROR",
                    t,
                    "fk_violations",
                    f"{len(bad)} rows violate {col}->{ref_t}.{ref_col}. Example values: {sample}",
                )

    # Check 4a: fish plausibility checks.
    if "fish_catch" in tables and not tables["fish_catch"].empty:
        fc = tables["fish_catch"]

        if "fish_id" in fc.columns:
            nn = fc["fish_id"].notna()
            dups = fc.loc[nn].duplicated(subset=["fish_id"]).sum()
            if dups:
                add_issue(issues, "ERROR", "fish_catch", "fish_id_duplicates", f"{dups} duplicated fish_id among non-null rows")

        if "count" in fc.columns and "fish_id" in fc.columns:
            bad = fc[fc["fish_id"].isna() & fc["count"].isna()]
            if len(bad):
                add_issue(issues, "WARN", "fish_catch", "missing_fish_id_and_count", f"{len(bad)} rows have neither fish_id nor count")

        if "length_mm" in fc.columns:
            bad_hi = (pd.to_numeric(fc["length_mm"], errors="coerce") > max_len).sum()
            bad_lo = (pd.to_numeric(fc["length_mm"], errors="coerce") < 0).sum()
            if bad_hi:
                add_issue(issues, "ERROR", "fish_catch", "length_too_large", f"{bad_hi} rows length_mm > {max_len}")
            if bad_lo:
                add_issue(issues, "WARN", "fish_catch", "length_negative", f"{bad_lo} rows length_mm < 0")

        if "weight_g" in fc.columns:
            bad_hi = (pd.to_numeric(fc["weight_g"], errors="coerce") > max_wt).sum()
            bad_lo = (pd.to_numeric(fc["weight_g"], errors="coerce") < 0).sum()
            if bad_hi:
                add_issue(issues, "ERROR", "fish_catch", "weight_too_large", f"{bad_hi} rows weight_g > {max_wt}")
            if bad_lo:
                add_issue(issues, "WARN", "fish_catch", "weight_negative", f"{bad_lo} rows weight_g < 0")

        # This is a soft check. The ingest step may still include multiple species.
        if target_species is not None and "species" in fc.columns:
            present = set(pd.to_numeric(fc["species"], errors="coerce").dropna().astype(int).unique().tolist())
            if int(target_species) not in present:
                add_issue(
                    issues,
                    "WARN",
                    "fish_catch",
                    "target_species_missing",
                    f"target_species_code={target_species} not present in fish_catch.species (present={sorted(list(present))[:10]}...)",
                )

    # Check 4b: hydro plausibility and year coverage.
    if "hydro_daily" in tables and not tables["hydro_daily"].empty:
        hd = tables["hydro_daily"]
        if "discharge_m3_per_s" in hd.columns:
            q = pd.to_numeric(hd["discharge_m3_per_s"], errors="coerce")
            bad_hi = (q > max_q).sum()
            bad_lo = (q < 0).sum()
            if bad_hi:
                add_issue(issues, "ERROR", "hydro_daily", "discharge_too_large", f"{bad_hi} rows discharge_m3_per_s > {max_q}")
            if bad_lo:
                add_issue(issues, "WARN", "hydro_daily", "discharge_negative", f"{bad_lo} rows discharge_m3_per_s < 0")

        if "date" in hd.columns:
            dt = pd.to_datetime(hd["date"], errors="coerce")
            years = sorted(dt.dropna().dt.year.unique().tolist())
            missing = [y for y in range(y_min, y_max + 1) if y not in years]
            if missing:
                sev = "ERROR" if hard_fail_hydro else "WARN"
                add_issue(issues, sev, "hydro_daily", "missing_hydro_years", f"Missing years in hydro_daily.date: {missing}")

    # Check 4c: event years outside the analysis window.
    if "events" in tables and not tables["events"].empty and "date" in tables["events"].columns:
        ev = tables["events"]
        dt = pd.to_datetime(ev["date"], errors="coerce")
        years = sorted(dt.dropna().dt.year.unique().tolist())
        out = [y for y in years if y < y_min or y > y_max]
        if out:
            add_issue(issues, "WARN", "events", "events_outside_year_range", f"Events outside [{y_min},{y_max}]: {sorted(set(out))}")

    # Write the HTML audit report.
    ensure_dir(reports_dir)
    out_html = reports_dir / "data_audit.html"

    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
    n_err = sum(1 for x in issues if x["severity"] == "ERROR")
    n_warn = sum(1 for x in issues if x["severity"] == "WARN")

    def esc(s: Any) -> str:
        """
        Escape HTML special characters for safe report output.
        """
        return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    rows = "\n".join(
        f"<tr><td>{esc(i['severity'])}</td><td>{esc(i['table'])}</td><td>{esc(i['check'])}</td><td>{esc(i['detail'])}</td></tr>"
        for i in issues
    )
    table_list = "".join(f"<li>{esc(t)}: {tables[t].shape[0]} rows, {tables[t].shape[1]} cols</li>" for t in sorted(tables.keys()))

    html = f"""<!doctype html>
            <html>
            <head>
            <meta charset="utf-8">
            <title>Data Audit</title>
            <style>
            body {{ font-family: Arial, sans-serif; margin: 24px; }}
            code {{ background: #f4f4f4; padding: 2px 4px; border-radius: 4px; }}
            table {{ border-collapse: collapse; width: 100%; margin-top: 12px; }}
            th, td {{ border: 1px solid #ddd; padding: 8px; vertical-align: top; }}
            th {{ background: #f4f4f4; text-align: left; }}
            .badge {{ display:inline-block; padding: 2px 8px; border-radius: 12px; font-size: 12px; }}
            .err {{ background:#ffe5e5; }}
            .warn {{ background:#fff4cc; }}
            .ok {{ background:#e6ffed; }}
            </style>
            </head>
            <body>
            <h1>Data Audit</h1>
            <p><b>Run:</b> {esc(now)}</p>
            <p><b>Interim:</b> <code>{esc(interim_dir.relative_to(root) if interim_dir.is_absolute() else interim_dir)}</code></p>

            <h2>Tables Found</h2>
            <ul>{table_list}</ul>

            <h2>Summary</h2>
            <p>
            <span class="badge err">ERROR: {n_err}</span>
            <span class="badge warn">WARN: {n_warn}</span>
            <span class="badge ok">OK: {max(0, len(issues) - n_err - n_warn)}</span>
            </p>

            <h2>Findings</h2>
            {"<p>No issues found ✅</p>" if not issues else f"<table><thead><tr><th>Severity</th><th>Table</th><th>Check</th><th>Detail</th></tr></thead><tbody>{rows}</tbody></table>"}

            <hr>
            <p style="font-size:12px;color:#666;">
            Thresholds: length_mm_max_plausible={esc(max_len)}, weight_g_max_plausible={esc(max_wt)}, discharge_max_plausible={esc(max_q)}.
            Year range: {esc(y_min)}–{esc(y_max)}.
            </p>
            </body>
            </html>
            """
    out_html.write_text(html, encoding="utf-8")
    logging.info("Wrote audit report: %s", out_html)

    print(f"[validate] tables={len(tables)} errors={n_err} warnings={n_warn}")
    print(f"[validate] report: {out_html.relative_to(root)}")

    return 2 if n_err else 0


if __name__ == "__main__":
    raise SystemExit(main())
