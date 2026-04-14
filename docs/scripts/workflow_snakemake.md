# Snakemake Workflow

## Purpose

This document explains what `workflow/Snakefile` does and how it controls the Baxter Creek pipeline.

Use this file when you want to understand:
- the run order
- which files each step depends on
- which outputs each step is expected to create
- how optional ML is handled

## What this file is responsible for

`workflow/Snakefile` does not do the analysis itself.

It:
- loads the project config
- defines shared paths
- defines the expected outputs for each step
- connects each script to its required inputs
- runs the scripts in the correct order
- writes one log file per rule

## Main workflow rules

The workflow follows a few simple rules:
- each step depends on files from the earlier step
- raw inputs are read from `data/raw/`
- processed outputs are written to the standard project folders
- scripts are run through Snakemake, not imported as Python modules
- ML outputs are only added when ML is enabled in the config

## Config values read directly by the Snakefile

The Snakefile reads a small set of settings itself:
- `paths.*` to find the main project folders
- `baseflow_model.predictor_source` to decide whether `baseflow_windows_used.csv` is expected
- `ml.enabled` to decide whether the ML rule and ML outputs are part of the final target set

Most other config settings are used inside the scripts, not inside the Snakefile.

## Script order

The workflow runs these scripts in this order:

1. `scripts/ingest/01_ingest_excel.py`
2. `scripts/validate/02_validate_tables.py`
3. `scripts/build/03_build_analysis_dataset.py`
4. `scripts/analysis/00_explore_summaries.py`
5. `scripts/analysis/10_age_mixture.py`
6. `scripts/analysis/20_catch_curve.py`
7. `scripts/analysis/30_baseflow_model.py`
8. `scripts/analysis/40_ml_predict.py` *(only when enabled)*
9. `scripts/report/90_build_report.py`

## Rule-by-rule summary

### `rule all`

This is the final target rule.

It tells Snakemake which files should exist at the end of a successful run. The target list includes:
- the audit report
- processed datasets
- exploratory outputs
- age-mixture outputs
- catch-curve outputs
- baseflow outputs
- final report outputs
- optional ML outputs when enabled

### `rule ingest`

Runs `01_ingest_excel.py`.

Input:
- raw `.xlsx` files in `data/raw/`
- `config/config.yaml`

Output:
- interim Parquet tables
- `data/interim/ingest_manifest.csv`

Extra check:
- the shell block tests that `ingest_manifest.csv` exists

### `rule validate`

Runs `02_validate_tables.py`.

Input:
- interim outputs from ingest
- `config/config.yaml`

Output:
- `reports/data_audit.html`

Extra check:
- the shell block tests that the audit report exists

### `rule build_analysis_dataset`

Runs `03_build_analysis_dataset.py`.

Input:
- `reports/data_audit.html`
- `config/config.yaml`

Output:
- Brown Trout fish table
- Brown Trout events table
- annual baseflow table
- baseflow window table
- analysis master table

### `rule explore_summaries`

Runs `00_explore_summaries.py`.

Input:
- processed analysis tables
- `config/config.yaml`

Output:
- exploratory summary tables
- exploratory figures

Extra check:
- the shell block tests that `explore_status.parquet` exists

### `rule age_mixture`

Runs `10_age_mixture.py`.

Input:
- processed Brown Trout tables
- `config/config.yaml`

Output:
- fish-level age assignments
- grouped age-mixture tables
- age-count tables
- age diagnostics
- one main mixture figure

### `rule catch_curve`

Runs `20_catch_curve.py`.

Input:
- age-assignment outputs
- age-count outputs
- `config/config.yaml`

Output:
- mortality table
- sensitivity table
- truncation metrics
- fishing-mortality sensitivity CSV

### `rule baseflow_model`

Runs `30_baseflow_model.py`.

Input:
- processed events
- processed annual and window baseflow tables
- anchored and host age-count tables
- `config/config.yaml`

Output:
- annual metrics table
- baseflow model summary CSV
- age-0 and age-1 scatter plots
- optional `baseflow_windows_used.csv` when window predictors are used

### `rule ml_predict`

Runs `40_ml_predict.py`.

Input:
- `results/tables/annual_metrics_year_reach.parquet`
- `config/config.yaml`

Output:
- ML predictions
- ML metrics
- ML coefficients
- prediction plots
- saved model files

Important:
- this rule is still defined in the Snakefile, but its outputs are only added to the final target set when `ml.enabled` is `true`

### `rule build_report`

Runs `90_build_report.py`.

Input:
- audit report
- age-mixture outputs
- catch-curve outputs
- baseflow outputs
- optional ML outputs when enabled

Output:
- `reports/analysis_report.md`
- `reports/analysis_report.html`
- report support figures

## Output groups defined in the Snakefile

The Snakefile keeps output paths in named Python lists. This makes the workflow easier to read and update.

Main groups:
- `INTERIM_OUTPUTS`
- `BUILD_OUTPUTS`
- `EXPLORE_OUTPUTS`
- `MIXTURE_OUTPUTS`
- `CATCH_CURVE_OUTPUTS`
- `BASEFLOW_OUTPUTS`
- `ML_OUTPUTS`
- `REPORT_OUTPUTS`
- `FINAL_TARGETS`
- `REPORT_INPUTS`

This design helps keep file expectations in one place.

## Logging

Each rule writes a separate log file to `reports/logs/`.

Examples:
- `reports/logs/01_ingest.snakemake.log`
- `reports/logs/10_age_mixture.snakemake.log`
- `reports/logs/90_build_report.snakemake.log`

These logs are the first place to check when a rule fails.
