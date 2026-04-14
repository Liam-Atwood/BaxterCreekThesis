# 03_build_analysis_dataset.py

## Purpose

Build the main analysis-ready datasets from the validated interim tables.

This script is the point where the project stops working with raw workbook-style tables and starts working with Brown Trout analysis tables.

It does five main jobs:
- filters fish records to the target species
- adds year and reach labels
- keeps only individual measured-fish records for age/length analysis
- builds annual and windowed baseflow tables
- writes one joined master table for downstream analysis

## Where it sits in the pipeline

This script runs after `02_validate_tables.py` and before the analysis scripts.

It is the bridge between:
- **interim data** (`data/interim/`)
- **processed analysis data** (`data/processed/`)

Downstream scripts use these outputs as their starting point:
- `00_explore_summaries.py`
- `10_age_mixture.py`
- `30_baseflow_model.py`

## Inputs

### Required interim tables
- `events.parquet`
- `sites.parquet`
- `fish_catch.parquet`

### Optional hydro tables
- `hydro_annual_extremes.parquet` (preferred annual baseflow source)
- `hydro_daily.parquet` (fallback for annual baseflow and required for baseflow windows)
- `hydro_stations.parquet` (optional, improves station selection)

### Other input
- `config/config.yaml`

## Config used

### `paths`
| Key | Use |
|---|---|
| `paths.interim_dir` | Folder containing interim Parquet inputs. |
| `paths.processed_dir` | Folder where processed outputs are written. |
| `paths.reports_dir` | Folder where the log file is written. |

### `project`
| Key | Use |
|---|---|
| `project.analysis_year_min` | Lower year bound for events and baseflow series. |
| `project.analysis_year_max` | Upper year bound for events and baseflow series. |
| `project.target_species_code` | Species code used to keep only Brown Trout records. |

### `sites`
| Key | Use |
|---|---|
| `sites.zion_line_site_ids` | Site IDs labeled as `zion_line`. |
| `sites.non_zion_site_ids` | Optional site IDs labeled as `non_zion`. |

### `baseflow`
| Key | Use |
|---|---|
| `baseflow.metric` | Annual baseflow metric to use or compute. |
| `baseflow.max_missing_frac` | Optional maximum missing daily-data fraction allowed when filling or building metrics. Default: `0.10`. |
| `baseflow.phenology.emergence_method` | How emergence dates are defined for windowed metrics. |
| `baseflow.phenology.fixed_mmdd` | Fixed emergence date used for all years when `fixed_mmdd` mode is selected. |
| `baseflow.phenology.per_year_table_path` | Optional CSV path for year-specific emergence dates. |
| `baseflow.windows` | List of baseflow windows to calculate from daily hydro data. |

## Main steps

### 1. Load config and read interim tables
The script finds the repo root, loads config, and reads the required interim tables.

It stops immediately if `events`, `sites`, or `fish_catch` are missing.

### 2. Build event table with year and reach
The script:
- parses event dates
- keeps only events inside the analysis year range
- joins site information onto events
- labels each event as `zion_line`, `non_zion`, or `other`

Reach labels come from the site ID lists in config.

### 3. Build Brown Trout fish table
The fish table is filtered to the target species code, then joined to event metadata.

Important rules:
- fish rows must link to an in-range event
- only rows with a measured `length_mm` are kept for the fish-level analysis table
- count-only rows are excluded from `brown_trout_fish.parquet`

This gives one clean fish-level table for length- and age-based analysis.

### 4. Create a stable `fish_id`
Downstream scripts need a unique fish identifier.

If `fish_id` is missing or blank, the script builds one from:
- `event_id`
- row index

If duplicate `fish_id` values still exist, the script adds a duplicate suffix so joins do not fail silently later.

### 5. Build event-level Brown Trout summaries
The script also builds a simpler event table for quick summaries and plots.

For each event, it records:
- measured fish count
- count-only fish total
- total Brown Trout count
- effort fields if present

This output is mainly for yearly summaries, effort summaries, and dashboard/report use.

### 6. Build annual baseflow series
The script creates `baseflow_annual.parquet`.

Annual baseflow logic is:
1. use `hydro_annual_extremes.parquet` if available and compatible
2. otherwise compute the requested metric from `hydro_daily.parquet`
3. choose one hydro station with the best year coverage
4. if annual data have missing years/values, try to fill them from daily data

Supported annual metric patterns in the code include:
- annual minimum daily discharge
- annual 10th percentile flow (`p10`)
- annual 7-day minimum flow

### 7. Build baseflow windows
If daily hydro data are available, the script creates `baseflow_windows.parquet`.

For each configured year-window combination, it:
- sets an emergence date
- defines the window start and end dates
- checks data coverage inside the window
- calculates the requested low-flow metrics
- records status and reason fields

This is the main source for pre-emergence low-flow predictors used later in the baseflow analysis.

### 8. Build the master joined table
Finally, the script joins fish-level Brown Trout data to annual baseflow by year and writes `analysis_master.parquet`.

## Important guards / skip logic

### Hard failure points
The script stops if:
- the interim folder does not exist
- `events.parquet`, `sites.parquet`, or `fish_catch.parquet` are missing
- required columns such as `event_id`, `site_id`, `date`, or species fields are missing from key tables

### Conservative filtering rules
The script drops:
- events with invalid dates
- events outside the analysis year range
- fish rows not linked to an in-range event
- fish rows without measured `length_mm` from the fish-level output

### Hydro behavior
Hydro data are handled conservatively:
- annual extremes are preferred over recomputing from daily data
- one station is selected to keep the annual series consistent
- daily backfilling is only used when coverage is good enough
- baseflow windows are left empty if daily hydro data are unavailable or missing required columns

### Window skip behavior
For each baseflow window, the script records `status` and `reason`.

A window is marked `SKIP` when missing daily-data coverage is above the allowed threshold.

## Outputs

### Main outputs
- `data/processed/brown_trout_fish.parquet`
- `data/processed/brown_trout_events.parquet`
- `data/processed/baseflow_annual.parquet`
- `data/processed/baseflow_windows.parquet`
- `data/processed/analysis_master.parquet`

### Log output
- `reports/03_build_analysis_dataset.log`
