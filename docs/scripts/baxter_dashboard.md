# baxter_dashboard.py

## Purpose

Show the finished Baxter Creek pipeline outputs in a simple, read-only Streamlit dashboard.

This file is built for stakeholders, not for model fitting. It:
- reads saved tables and figures
- applies simple filters
- explains the locked interpretation in plain language
- shows missing or skipped results clearly instead of hiding them

## Where it sits in the pipeline

This file is outside the Snakemake analysis steps, but it sits at the end of the workflow.

It reads outputs written by the pipeline, mainly from:
- `data/interim/`
- `data/processed/`
- `results/tables/`
- `results/figures/`
- `reports/`

It does **not** create new analysis results.

## Inputs

## Main inputs
- `config/config.yaml` or `config.yaml`
- result tables written by the pipeline
- selected figure files from `results/figures/`
- some interim and processed tables for site and sampling context

## Main table groups read

### Core results
- `annual_metrics_year_reach`
- `baseflow_models`
- `mortality_Z`
- `catch_curve_sensitivity`
- `truncation_metrics`
- `fishing_mortality_F_sensitivity`
- `age_mixture_summary`
- `age_mixture_components`
- `n_at_age_anchored`
- `n_at_age_host`
- `age_assignments`
- age cross-tab tables
- `baseflow_windows_used`
- `ml_metrics`
- `ml_predictions`
- `ml_coefficients`

### Explore-step tables
- `explore_status`
- `explore_events_by_year`
- `explore_fish_by_year`
- `explore_length_summary`
- `explore_baseflow_annual`

### Site/context tables
- `sites`
- `events`
- `fish_catch`
- `brown_trout_events`
- `brown_trout_fish`

## Main figure files used
The dashboard also looks for selected saved figures such as:
- age-mixture figures
- catch-curve feasibility figure
- baseflow scatter figures
- exploratory figures
- ML predicted-vs-observed figures

If a figure is missing, the dashboard keeps running.

## Config used

### `paths`
| Key | Use |
|---|---|
| `paths.results_tables` | Folder for result tables. |
| `paths.results_figures` | Folder for saved figures. |
| `paths.reports_dir` | Report folder shown in the final status tab. |
| `paths.interim_dir` | Folder for interim tables used in site/sampling views. |
| `paths.processed_dir` | Folder for processed tables used in site/sampling views. |

### `project`
| Key | Use |
|---|---|
| `project.target_species_code` | Used when rebuilding simple Brown Trout site summaries from `fish_catch`. |

### `sites`
| Key | Use |
|---|---|
| `sites.zion_line_site_ids` | Used to label Zion Line sites on the map and in site summaries. |
| `sites.non_zion_site_ids` | Used to label non-Zion sites when available. |

## Main sections

## 1. Find the repo root and load config
The dashboard tries to locate the project root from:
- the app file location
- the current working directory

It looks for either:
- `config/config.yaml`
- `workflow/Snakefile`

This makes the dashboard easier to run from different working directories.

## 2. Build fixed paths and lookup lists
After config is loaded, the script builds the main folder paths and fixed lookup objects, including:
- reach labels
- reach colors for the map
- known figure file names
- simple glossary text
- sidebar help text
- tab descriptions

## 3. Load tables with safe fallbacks
The dashboard uses helper functions to:
- look for `.parquet`, `.csv`, `.html`, `.md`, or `.txt` versions of a file stem
- read tables when present
- return `None` when a file is missing

Important design choice:
- missing files are treated as an expected case
- the dashboard shows a message instead of crashing

## 4. Build site summary context
The script creates a site summary table from `sites`, `events`, and `fish_catch` when possible.

This summary is used for:
- the site map
- sampling effort context
- simple site-level tables

This step also applies the Zion vs non-Zion site grouping from config.

## 5. Build sidebar filters
The sidebar creates the main user controls:
- year range
- reach selection
- watershed / area selection
- site selection
- whether to show skipped or WEAK results
- whether to show exploratory outputs
- whether to show the site table
- primary age metric
- baseflow predictor to display

Important note:
site filters mainly affect the map and sampling views. Most analysis tables are already summarized at the year × reach level.

## 6. Filter loaded tables
After the sidebar is set, the script builds filtered copies of the loaded tables.

The main helper logic:
- standardizes reach labels
- filters by year and reach
- optionally hides skipped results unless the user asks to show them

## 7. Show dashboard tabs
The dashboard then fills seven tabs.

### Overview
Shows:
- a simple run summary
- main annual metrics table
- module/file availability table
- quick line charts for the selected fish metric and baseflow metric

### Map & Sampling
Shows:
- a site map using `pydeck` when available, otherwise a simple fallback map
- site-level summary table
- exploratory sampling and fish-count views
- optional length summaries and saved exploratory figures

### Age Structure
Shows:
- annual age metrics
- age-mixture summary table
- anchored numbers-at-age view
- host age counts for adult support
- selected saved age figures
- optional age cross-tab table

### Mortality & Angling
Shows:
- primary catch-curve results
- catch-curve feasibility figure
- sensitivity view across recruited-age windows
- truncation/support context
- optional fishing-mortality sensitivity table

### Baseflow & Recruitment
Shows:
- baseflow model table
- scatter view for the selected fish metric vs selected baseflow predictor
- saved baseflow figures
- optional window metadata
- optional annual baseflow time series

### ML Predictive Check
Shows:
- ML metrics table
- predicted-vs-observed view
- optional coefficient table
- saved ML figures

### Files & Status
Shows:
- file availability table
- optional explore-step status table
- figure availability table
- simple current-run notes

## Important guards / missing-data behavior

## Missing table behavior
If a table is missing, the dashboard usually:
- returns `None` during loading
- shows an info message in the relevant section
- keeps the rest of the app running

## Missing figure behavior
If a figure file is missing, that image block is simply skipped.

## Optional-package behavior
The script tries to import:
- `altair`
- `pydeck`
- `yaml`

Behavior:
- if `altair` is missing, chart sections fall back to tables
- if `pydeck` is missing, the map falls back to a basic Streamlit map when possible
- if `yaml` is missing, the script exits because config loading depends on it

## Status filtering
Many result tables include `status`.

When **Show skipped / WEAK results** is off, the dashboard usually keeps only rows with `status = OK`.

## Caching
The dashboard uses `st.cache_data` for table and text loading.

This keeps repeated reads fast without changing the saved outputs.

## Outputs

This script does not write the thesis results.

Its main output is the interactive Streamlit app shown to the user.

The only direct output is the page display built from the saved files.
