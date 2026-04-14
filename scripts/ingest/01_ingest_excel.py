#!/usr/bin/env python3
"""
01_ingest_excel.py

Purpose:
  Read raw Excel workbook(s), export each sheet as a normalized Parquet table,
  and write an ingest manifest.

  This is the first step in the pipeline. It does light standardization only.
  More detailed validation happens in 02_validate_tables.py.

Run:
  python scripts/ingest/01_ingest_excel.py

Inputs:
  data/raw/*.xlsx
  config/config.yaml (optional)

Outputs:
  data/interim/<table>.parquet
  data/interim/ingest_manifest.csv
  reports/01_ingest_excel.log
"""

from __future__ import annotations

import csv
import hashlib
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pandas as pd

try:
    import yaml  # PyYAML
except Exception as e:  # pragma: no cover
    raise SystemExit(
        "Missing dependency: PyYAML. Install it (e.g., pip install pyyaml) and re-run."
    ) from e


def repo_root() -> Path:
    """Return the repository root based on this script location."""
    return Path(__file__).resolve().parents[2]


def load_config(cfg_path: Path) -> Dict[str, Any]:
    """Load YAML config if it exists, else return an empty dict."""
    if not cfg_path.exists():
        return {}
    with cfg_path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def ensure_dir(p: Path) -> None:
    """Create a directory if it does not already exist."""
    p.mkdir(parents=True, exist_ok=True)


def sha256_file(path: Path) -> str:
    """Return the SHA-256 hash for a file."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_name(s: str) -> str:
    """Convert a string to a safe lowercase snake-case name."""
    s = s.strip().lower()
    s = re.sub(r"\s+", "_", s)
    s = re.sub(r"[^a-z0-9_]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s or "table"


def clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with standardized column names."""
    df = df.copy()
    df.columns = [safe_name(str(c)) for c in df.columns]
    return df


def standardize_dtypes(df: pd.DataFrame) -> pd.DataFrame:
    """
    Apply light dtype standardization.

    Rules:
      - try datetime parsing for date/time-like columns
      - try numeric parsing when most non-missing values convert cleanly
      - keep other columns as cleaned objects
    """
    df = df.copy()

    for col in df.columns:
        s = df[col]

        # Leave numeric and datetime columns unchanged.
        if pd.api.types.is_datetime64_any_dtype(s) or pd.api.types.is_numeric_dtype(s):
            continue

        # For object columns, first convert blank strings to missing values.
        if pd.api.types.is_object_dtype(s):
            s2 = s.replace(r"^\s*$", pd.NA, regex=True)

            # Try datetime parsing for date/time-like column names.
            if any(k in col for k in ("date", "time", "_dt", "_datetime")):
                dt = pd.to_datetime(s2, errors="coerce", utc=False)
                non_missing = s2.notna().sum()
                if non_missing > 0 and dt.notna().sum() >= 0.7 * non_missing:
                    df[col] = dt
                    continue

            # Try numeric parsing when most non-missing values convert.
            num = pd.to_numeric(s2, errors="coerce")
            non_missing = s2.notna().sum()
            if non_missing > 0 and num.notna().sum() >= 0.85 * non_missing:
                # Store integer-like values as nullable Int64.
                if (num.dropna() % 1 == 0).all():
                    df[col] = num.round().astype("Int64")
                else:
                    df[col] = num.astype("float64")
                continue

            # Keep the cleaned object column if parsing was not strong enough.
            df[col] = s2
    return df


def atomic_write_parquet(df: pd.DataFrame, out_path: Path) -> None:
    """Write a Parquet file through a temporary file, then replace the target."""
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(out_path)


def setup_logging(log_path: Path) -> None:
    """Configure file and console logging for this script."""
    ensure_dir(log_path.parent)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[logging.FileHandler(log_path, encoding="utf-8"), logging.StreamHandler()],
    )


def main() -> int:
    """Run the Excel ingest step and write interim tables plus a manifest."""
    # Resolve paths from config, with project defaults as fallback.
    root = repo_root()
    cfg = load_config(root / "config" / "config.yaml")
    paths = (cfg.get("paths") or {}) if isinstance(cfg, dict) else {}

    raw_dir = root / paths.get("raw_dir", "data/raw")
    interim_dir = root / paths.get("interim_dir", "data/interim")
    reports_dir = root / paths.get("reports_dir", "reports")

    setup_logging(reports_dir / "01_ingest_excel.log")

    # Stop early if the raw-data folder or workbooks are missing.
    if not raw_dir.exists():
        raise SystemExit(f"Raw directory not found: {raw_dir}")

    xlsx_files = sorted(
        p for p in raw_dir.glob("*.xlsx") if not p.name.startswith("~$")
    )
    if not xlsx_files:
        raise SystemExit(f"No .xlsx files found in {raw_dir}")

    ensure_dir(interim_dir)

    # Record one run timestamp for all manifest rows from this run.
    run_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")

    manifest_rows: List[Dict[str, Any]] = []
    total_tables = 0

    logging.info("Repo root: %s", root)
    logging.info("Raw dir:   %s", raw_dir)
    logging.info("Interim:   %s", interim_dir)
    logging.info("Found %d workbook(s).", len(xlsx_files))

    # Read each workbook, export every sheet, and record one manifest row per sheet.
    for wb in xlsx_files:
        wb_hash = sha256_file(wb)
        logging.info("Reading workbook: %s (sha256=%s)", wb.name, wb_hash[:12])

        sheets: Dict[str, pd.DataFrame] = pd.read_excel(
            wb, sheet_name=None, engine="openpyxl"
        )

        for sheet_name, df in sheets.items():
            total_tables += 1

            # With one workbook, use the sheet name.
            # With multiple workbooks, prefix with the workbook stem to avoid collisions.
            table_name = sheet_name if len(xlsx_files) == 1 else f"{wb.stem}__{sheet_name}"
            table_slug = safe_name(table_name)

            df2 = clean_columns(df)
            df2 = standardize_dtypes(df2)

            out_path = interim_dir / f"{table_slug}.parquet"
            atomic_write_parquet(df2, out_path)

            manifest_rows.append(
                {
                    "run_utc": run_utc,
                    "workbook": wb.name,
                    "workbook_sha256": wb_hash,
                    "sheet": sheet_name,
                    "table": table_slug,
                    "out_parquet": str(out_path.relative_to(root)),
                    "n_rows": int(df2.shape[0]),
                    "n_cols": int(df2.shape[1]),
                }
            )

            logging.info("Wrote %-35s rows=%d cols=%d", out_path.name, df2.shape[0], df2.shape[1])

    # Write the ingest manifest after all sheets have been exported.
    manifest_path = interim_dir / "ingest_manifest.csv"
    with manifest_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(manifest_rows[0].keys()))
        w.writeheader()
        w.writerows(manifest_rows)

    logging.info("Manifest: %s", manifest_path)
    logging.info("Done. workbooks=%d tables=%d", len(xlsx_files), total_tables)

    print(f"[ingest] workbooks={len(xlsx_files)} tables={total_tables}")
    print(f"[ingest] wrote: {interim_dir.relative_to(root)}/*.parquet")
    print(f"[ingest] manifest: {manifest_path.relative_to(root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
