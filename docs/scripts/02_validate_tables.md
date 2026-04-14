# 02_validate_tables.py

## Purpose

Check the interim Parquet tables before the thesis analysis starts.

This script does four things:
- checks that expected tables exist
- checks required columns and simple key rules
- checks a small set of plausibility rules from config
- writes one HTML audit report

It is the main data-audit step of the pipeline.

## Where it sits in the pipeline

This script runs after `01_ingest_excel.py` and before `03_build_analysis_dataset.py`.

It reads the normalized interim tables from ingest and decides whether the pipeline can move on safely.

Unlike ingest, this step is allowed to fail when serious data problems are found.

## Inputs

- `data/interim/*.parquet`
- `config/config.yaml` (optional, for paths and thresholds)

The script expects the main workbook tables to already exist as Parquet files in the interim folder.

## Config used

This script uses only a small part of the config.

### `paths`
| Key | Use |
|---|---|
| `paths.interim_dir` | Folder containing interim Parquet tables. |
| `paths.reports_dir` | Folder where the audit HTML and log file are written. |

### `project`
| Key | Use |
|---|---|
| `project.analysis_year_min` | Lower year bound used in year-coverage checks. |
| `project.analysis_year_max` | Upper year bound used in year-coverage checks. |
| `project.target_species_code` | Soft check that the Brown Trout species code appears in fish data. |

### `validation`
| Key | Use |
|---|---|
| `validation.length_mm_max_plausible` | Maximum plausible fish length. |
| `validation.weight_g_max_plausible` | Maximum plausible fish weight. |
| `validation.discharge_max_plausible` | Maximum plausible daily discharge. |
| `validation.hard_fail_on_missing_hydro_years` | Turns missing hydro years from a warning into an error. |

If these keys are missing, the script uses built-in defaults.

## Main checks

### 1. Expected tables are present
The script checks for the main interim tables used by the project model.

These include:
- `watersheds`
- `species`
- `sites`
- `events`
- `fish_catch`
- `chemistry`
- habitat tables
- `hydro_stations`
- `hydro_daily`
- `hydro_annual_extremes`

The workbook `definitions` sheet is treated as optional and is not required for the analysis pipeline.

Missing or empty expected tables are recorded as **ERRORS**.

### 2. Required columns exist
For each expected table, the script checks the small set of columns needed for:
- primary keys
- foreign keys

### 3. Primary key checks
Where a primary key is defined, the script checks:
- missing values in the key columns
- duplicate rows by that key

These are recorded as **ERRORS**.

### 4. Foreign key checks
The script checks simple referential integrity between related tables.

Examples:
- `sites.watershed_id` must exist in `watersheds`
- `events.site_id` must exist in `sites`
- `fish_catch.event_id` must exist in `events`
- hydro tables must point to valid stations or watersheds

Broken references are recorded as **ERRORS**.

### 5. Fish plausibility checks
If `fish_catch` is present, the script checks a few simple rules:
- duplicated non-null `fish_id`
- rows where both `fish_id` and `count` are missing
- `length_mm` above the plausible maximum
- `length_mm` below zero
- `weight_g` above the plausible maximum
- `weight_g` below zero
- whether the target species code is present in the fish data

Very unlikely values are usually **ERRORS**.
Less severe issues are usually **WARNS**.

### 6. Hydro plausibility and coverage checks
If `hydro_daily` is present, the script checks:
- discharge values above the plausible maximum
- negative discharge values
- missing years inside the project analysis window

Missing hydro years are:
- a **WARN** by default
- an **ERROR** if `hard_fail_on_missing_hydro_years = true`

### 7. Event year-range check
If event dates are available, the script flags event years outside the project analysis window.

This is a **WARN**, not a hard failure.

## Severity and pipeline behavior

The script writes the audit report even if issues are found.

Severity levels:
- **ERROR** = serious problem
- **WARN** = something to review, but not automatically fatal inside the script

Exit code behavior:
- returns `0` when there are no errors
- returns `2` when one or more errors are found

This matters because the workflow treats a non-zero exit code as a failed validation step.

## Outputs

### Main output
- `reports/data_audit.html`

This report includes:
- run time
- interim folder used
- tables found
- counts of errors and warnings
- one findings table with details

### Log output
- `reports/02_validate_tables.log`
