# 01_ingest_excel.py

## Purpose

Read raw Excel workbook(s), export each sheet as a normalized Parquet table in `data/interim/`, and write an ingest manifest.

This is the pipeline entry point.

## Where it sits in the pipeline

This script runs first.

It does **not** clean the data for analysis or check thesis-specific rules. It only:
- reads workbook sheets
- standardizes table and column names
- applies light dtype parsing
- writes stable interim files for later steps

The next script, `02_validate_tables.py`, does the main validation.

## Inputs

- `data/raw/*.xlsx`
- `config/config.yaml` (optional, for path settings)

The script reads every `.xlsx` file in the raw-data folder, except temporary Excel lock files starting with `~$`.

## Config used

Only the `paths` section is used here.

| Key | Use |
|---|---|
| `paths.raw_dir` | Folder containing raw Excel files. |
| `paths.interim_dir` | Folder where interim Parquet tables and the manifest are written. |
| `paths.reports_dir` | Folder where the log file is written. |

If these keys are missing, the script falls back to:
- `data/raw`
- `data/interim`
- `reports`

## Main steps

### 1. Find the repo and load config
The script finds the repo root from its own file location, then loads `config/config.yaml` if it exists.

### 2. Find workbook files
It scans the raw-data folder for `.xlsx` files and stops with an error if none are found.

### 3. Read all sheets from each workbook
Each workbook is opened with `pandas.read_excel(..., sheet_name=None)`, so every sheet becomes a table.

### 4. Standardize table and column names
Sheet names and column names are converted to safe lowercase snake-case style names.

Examples:
- spaces become `_`
- non-alphanumeric characters are removed or replaced
- repeated underscores are collapsed

If there is:
- **one workbook**: output tables are named from the sheet name
- **more than one workbook**: output tables are prefixed with the workbook stem to avoid name collisions

### 5. Apply light dtype standardization
The script tries to make tables easier to use downstream without doing heavy cleaning.

Rules:
- date/time-like columns are parsed to datetime when parsing works for a meaningful share of non-missing values
- other object columns are tested for numeric conversion
- blank strings are converted to missing values
- everything else is left as-is

Important thresholds in the current code:
- date parsing is accepted when at least **70%** of non-missing values parse
- numeric parsing is accepted when at least **85%** of non-missing values parse

Integer-like numeric columns are stored as nullable `Int64`. Other numeric columns are stored as `float64`.

### 6. Write interim Parquet files
Each cleaned sheet is written to `data/interim/` as a Parquet file.

Writes use a temporary file first, then replace the final file. This reduces the chance of leaving a partial file behind if the write is interrupted.

### 7. Write the ingest manifest
After all sheets are written, the script creates `ingest_manifest.csv` with one row per exported table.

The manifest records:
- run time in UTC
- workbook name
- workbook SHA-256 hash
- source sheet name
- output table name
- output file path
- row count
- column count

## Important guards / failure points

The script stops early if:
- the raw-data folder does not exist
- no `.xlsx` files are found
- required Python dependencies are missing

## Outputs

### Main outputs
- `data/interim/*.parquet`
- `data/interim/ingest_manifest.csv`

### Log output
- `reports/01_ingest_excel.log`
