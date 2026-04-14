# 90_build_report.py

## Purpose

Build the final report from pipeline outputs that already exist.

This script is a **report assembly** step, not a new analysis step. It reads the main tables produced earlier in the pipeline, writes short text summaries, optionally creates a few report-specific figures, and saves the report in both Markdown and HTML.

## Where it sits in the pipeline

This script runs after:
- `10_age_mixture.py`
- `20_catch_curve.py`
- `30_baseflow_model.py`
- `40_ml_predict.py` (optional)

Its outputs are used for:
- final written reporting
- sharing results outside the dashboard

## Inputs

### Main input folder
- `results/tables/`
- `config/config.yaml`

### Tables read when present
- `age_assignments.parquet` or `.csv`
- `age_mixture_summary.parquet` or `.csv`
- `mortality_Z.parquet` or `.csv`
- `catch_curve_sensitivity.parquet` or `.csv`
- `annual_metrics_year_reach.parquet` or `.csv`
- `baseflow_models.csv`
- `ml_metrics.parquet` or `.csv` (only when the ML section is enabled)

### Existing figures reused when present
- `results/figures/age_mixture_assignments.png`
- `results/figures/baseflow_scatter_age0.png`
- `results/figures/baseflow_scatter_age1.png`
- `results/figures/ml_pred_vs_obs__age0.png`
- `results/figures/ml_pred_vs_obs__age1_lag1.png`

## Config used

### `paths`
| Key | Use |
|---|---|
| `paths.results_tables` | Folder containing the report input tables. |
| `paths.results_figures` | Folder containing existing figures and new report figures. |
| `paths.reports_dir` | Folder for the Markdown report, HTML report, and log file. |

### `project`
| Key | Use |
|---|---|
| `project.analysis_year_min` | Added to the report scope summary. |
| `project.analysis_year_max` | Added to the report scope summary. |

### `baseflow_model`
| Key | Use |
|---|---|
| `baseflow_model.response` | Helps choose the primary baseflow row to describe in the report text. |
| `baseflow_model.lag_years` | Used with `response` when picking the primary baseflow row. |

### `report`
| Key | Use |
|---|---|
| `report.title` | Title shown in the Markdown and HTML report. |
| `report.output_basename` | Base name for the report files. |
| `report.make_juvenile_plot` | Turns the report-specific juvenile figure on or off. |
| `report.make_catch_curve_feasibility_heatmap` | Turns the report-specific feasibility heatmap on or off. |
| `report.include_ml_section` | Includes or hides the ML summary section. |

## Main steps

### 1. Load config and available output tables
The script reads the configured output folders and then tries to load the main analysis tables.

It is intentionally tolerant of missing files. If a table is missing, the report still builds and explains that the section was not available.

### 2. Build two report-specific figures
If the needed inputs exist, the script creates:
- `report_juvenile_indices.png`
- `catch_curve_feasibility_heatmap.png`

The juvenile figure plots annual age-0, age-1, and age-2+ counts by reach.

The feasibility heatmap converts catch-curve status values into a small year × reach display.

### 3. Reuse existing pipeline figures
The script then checks for a small list of already-built figures and adds them to the report when present.

This lets the report show earlier pipeline visuals without recreating them.

### 4. Build a scope summary
Using the config and annual table, the script writes a short scope block with:
- analysis year range
- number of annual rows
- fish records available to the report step
- reach labels present

### 5. Build section summaries
The script creates one short text summary for each major topic:
- age structure
- mortality
- baseflow models
- ML predictive check

These summaries are built from helper functions that read the available tables and format a few key values.

### 6. Build small report tables
For sections that have usable data, the script also builds small tables for the HTML report, such as:
- anchored age counts
- primary mortality rows
- age-1 sensitivity mortality rows
- baseflow model rows
- ML metrics rows

The Markdown version stays mostly text-first, while the HTML version includes these tables directly.

### 7. Add a short “quick read” list
The script builds a small takeaway list from the available outputs.

This list is intentionally conservative. It only states patterns supported by the tables that were successfully loaded.

### 8. Write Markdown and HTML reports
The final outputs are:
- `reports/<basename>.md`
- `reports/<basename>.html`

Both files are written atomically so partially written report files are not left behind.

## Important guards / skip logic

### Hard failures
The script stops only when required Python dependencies are missing, such as:
- `PyYAML`
- `matplotlib`

### Missing-table behavior
If a table is missing, the script does **not** fail.

Instead, it writes a report section that says that output was not found or not run.

### Figure guards
The report-specific figures are skipped when their needed columns are missing.

Examples:
- the juvenile plot is skipped if the annual table has no usable `year` / `reach` columns or no matching age-index columns
- the feasibility heatmap is skipped if the mortality table has no usable `year` / `reach` / `status` columns

### ML section guard
If `report.include_ml_section = false`, the ML section is replaced with a short note and no ML table is shown.

### Baseflow primary-row selection
The report tries to describe the config-selected baseflow model first.

If that exact row is not present, it falls back to the first `OK` row, or the first row available.

## Outputs

### Main report files
- `reports/analysis_report.md` (or another configured basename)
- `reports/analysis_report.html` (or another configured basename)

### Report-specific figures
- `results/figures/report_juvenile_indices.png`
- `results/figures/catch_curve_feasibility_heatmap.png`

### Log output
- `reports/90_build_report.log`
