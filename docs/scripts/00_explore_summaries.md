# 00_explore_summaries.py

## Purpose

Create a small set of exploratory tables and figures from the processed Brown Trout data.

This script is a descriptive step. It helps with quick checks, dashboard display, and simple year-by-year context before the main analysis results are interpreted.

## Where it sits in the pipeline

This script runs after `03_build_analysis_dataset.py`.

It reads processed analysis tables and writes exploratory outputs to `results/`.

## Inputs

### Preferred processed inputs
- `data/processed/analysis_master.parquet`
- `data/processed/brown_trout_events.parquet`
- `data/processed/brown_trout_fish.parquet`
- `data/processed/baseflow_annual.parquet`

### Fallback input
- `data/interim/hydro_daily.parquet` (used only if `baseflow_annual.parquet` is missing)

### Other input
- `config/config.yaml`

## Config used

### `paths`
| Key | Use |
|---|---|
| `paths.interim_dir` | Folder used for the hydro-daily fallback input. |
| `paths.processed_dir` | Folder containing the processed analysis tables. |
| `paths.results_tables` | Folder where exploratory tables are written. |
| `paths.results_figures` | Folder where exploratory figures are written. |
| `paths.reports_dir` | Folder where the log file is written. |

### `project`
| Key | Use |
|---|---|
| `project.analysis_year_min` | Lower year bound for summaries. |
| `project.analysis_year_max` | Upper year bound for summaries. |
| `project.target_species_code` | Species code filter, when a species column is present. |

### `sites`
| Key | Use |
|---|---|
| `sites.zion_line_site_ids` | Site IDs treated as Zion Line. |
| `sites.non_zion_site_ids` | Optional site IDs treated as non-Zion. |

### `baseflow`
| Key | Use |
|---|---|
| `baseflow.metric` | Annual baseflow metric to read or compute. |

If these settings are missing, the script uses built-in defaults.

## Main steps

### 1. Load config and set paths
The script finds the repo root, loads config, creates output folders, and starts logging.

### 2. Load processed tables
The script tries to read the processed events, fish, master, and annual baseflow tables.

If `brown_trout_events` or `brown_trout_fish` is missing, it can fall back to `analysis_master`.

### 3. Build event summaries by year and reach
From the events table, the script:
- finds a usable date/year column
- assigns years
- assigns reach labels from site IDs
- keeps only years inside the analysis window
- counts sampling events by year and reach

It writes:
- `explore_events_by_year.parquet`
- `explore_sampling_events_per_year.png`

### 4. Build fish summaries by year and reach
From the fish table, the script:
- finds usable year, site, species, count, and length columns
- filters to the target species when possible
- keeps only years inside the analysis window
- assigns reach labels
- counts observed fish by year and reach

If a count column exists, that column is used. Otherwise, each row counts as one observation.

It writes:
- `explore_fish_by_year.parquet`
- `explore_brown_trout_counts_per_year.png`

### 5. Build annual length summaries
If a usable length column exists, the script calculates yearly length summaries by reach:
- `n`
- `mean`
- `median`
- `sd`
- `p10`
- `p90`
- `min`
- `max`

It also makes one boxplot figure per reach found in the filtered fish data.

It writes:
- `explore_length_summary.parquet`
- `explore_length_boxplot_<reach>.png`

### 6. Build annual baseflow summary
If `baseflow_annual.parquet` exists, the script reads it and selects the requested metric.

If it does not exist, the script tries to compute the annual metric from `hydro_daily.parquet`.

Supported fallback metrics are:
- annual minimum daily discharge
- `p10`
- `seven_day_min`

It writes:
- `explore_baseflow_annual.parquet`
- `explore_baseflow_timeseries.png`

### 7. Write a status table
At the end, the script writes one status table showing which inputs and outputs were:
- `OK`
- `FALLBACK`
- `MISSING`
- `SKIP`

This makes it easier to see what the script used during the run.

## Important guards / skip logic

### The script is permissive
This step is meant to be helpful, not strict.

If some optional inputs are missing, the script still tries to produce whatever summaries it can.

### Fallback behavior
- missing event table → may use `analysis_master`
- missing fish table → may use `analysis_master`
- missing annual baseflow table → may compute from `hydro_daily`

### Skip behavior
Some outputs are skipped when the needed columns do not exist.

Examples:
- no usable event year/date column → event summary cannot be built
- no usable fish length column → length summary cannot be built
- no usable baseflow year/metric columns → baseflow summary cannot be built

The status table records these cases instead of failing silently.

## Outputs

### Tables
- `results/tables/explore_status.parquet`
- `results/tables/explore_events_by_year.parquet`
- `results/tables/explore_fish_by_year.parquet`
- `results/tables/explore_length_summary.parquet`
- `results/tables/explore_baseflow_annual.parquet`

### Figures
- `results/figures/explore_sampling_events_per_year.png`
- `results/figures/explore_brown_trout_counts_per_year.png`
- `results/figures/explore_baseflow_timeseries.png`
- `results/figures/explore_length_boxplot_<reach>.png`

### Log output
- `reports/00_explore_summaries.log`
