# 30_baseflow_model.py

## Purpose

Build the annual year × reach analysis table and test whether baseflow helps explain juvenile abundance indices.

This script does two main jobs:
- builds `annual_metrics_year_reach.parquet`
- fits small linear models and writes baseflow-effect results

It is the main inference step for the baseflow research question.

## Where it sits in the pipeline

This script runs after:
- `03_build_analysis_dataset.py`
- `10_age_mixture.py`

Its outputs are used by:
- `90_build_report.py`
- `baxter_dashboard.py`

## Inputs

### Required input
- `data/processed/brown_trout_events.parquet`
- `config/config.yaml`

### Optional processed inputs
- `data/processed/baseflow_annual.parquet`
- `data/processed/baseflow_windows.parquet`

### Optional age-count inputs
- `results/tables/n_at_age_anchored.parquet`
- `results/tables/n_at_age_host.parquet`

The script can still build the annual backbone table if some optional inputs are missing. Missing pieces are left empty.

## Config used

### `paths`
| Key | Use |
|---|---|
| `paths.processed_dir` | Folder containing processed input tables. |
| `paths.results_tables` | Folder for annual metrics and model results. |
| `paths.results_figures` | Folder for scatter plots. |
| `paths.reports_dir` | Folder for the log file. |

### `baseflow`
| Key | Use |
|---|---|
| `baseflow.windows[].name` | Used when the model chooses a window-based predictor and `predictor_metric` is not set directly. |
| `baseflow.windows[].metrics` | Provides the default window metric choice when needed. |

### `baseflow_model`
| Key | Use |
|---|---|
| `baseflow_model.reach` | Reach to model, or `all` to aggregate across reaches. |
| `baseflow_model.response` | Response variable to model. Common choices are age-0 or age-1 recruitment indices. |
| `baseflow_model.lag_years` | Year lag applied to the predictor for the primary model. |
| `baseflow_model.predictor_source` | Use `annual` or `window` baseflow predictors. |
| `baseflow_model.window_name` | Window name used when `predictor_source=window`. |
| `baseflow_model.predictor_metric` | Specific window metric to use. If missing, the script uses the first metric listed for that window in config. |
| `baseflow_model.log_transform_baseflow` | Applies `log(x)` to the predictor. |
| `baseflow_model.effort_mode` | How effort is handled: `covariate`, `cpue`, or `offset`. |
| `baseflow_model.effort_column` | Effort field used by the chosen effort mode. |
| `baseflow_model.log1p_response` | Applies `log1p(y)` to the response before modelling. |
| `baseflow_model.min_years` | Minimum number of usable years required to fit a model. |

## Main steps

### 1. Build event-level annual metrics
The script reads `brown_trout_events.parquet` and builds one row per year × reach.

It calculates:
- `shocker_seconds`
- `N_total`
- `n_events`

Only `Backpack` sampling events are kept so effort and event counts stay meaningful.

### 2. Add juvenile and adult age metrics
If the age-mixture outputs exist, the script adds:
- `N_age0_anchored`
- `N_age1_anchored`
- `N_age2plus_host`
- upstream status/reason fields

Juvenile counts come from the anchored table. Age-2+ counts come from the host table.

### 3. Add proportions
The script divides age-based counts by `N_total` to create:
- `prop_age0_anchored`
- `prop_age1_anchored`
- `prop_age2plus_host`

These are convenience response options for later modelling.

### 4. Add annual and windowed baseflow predictors
If available, the script merges:
- annual baseflow by year
- wide window-metric columns such as `bf_<window>_<metric>`

It also keeps window metadata so the exact window used can be exported later.

### 5. Write the annual backbone table
The merged year × reach table is written to:
- `results/tables/annual_metrics_year_reach.parquet`

This is the main table used for the baseflow analysis, reporting, and dashboard summaries.

### 6. Build the modelling dataset for one reach or all reaches
The script then filters the annual table to the configured reach.

If `reach=all`, it aggregates counts and effort by year and then recomputes the proportion fields.

### 7. Choose predictor and response
The script selects:
- one predictor series from annual or window baseflow
- one response series from the configured response name
- an optional year lag
- an effort treatment rule
- an optional log transform for the predictor and/or response

### 8. Fit simple OLS models
The primary model is fitted first.

The script also makes sure standard age-0 and age-1 fits exist in the output table, even if one of them was not chosen as the primary response.

The fitted model is a small ordinary least squares regression with:
- intercept
- baseflow predictor
- optional log-effort term

For each successful fit, the script writes:
- coefficient
- standard error
- confidence interval
- p-value
- `R^2`
- years used

### 9. Write plots
The script writes simple scatter plots for:
- age-0 vs baseflow
- age-1 vs baseflow with a 1-year lag

Each point is labeled by year.

## Important guards / skip logic

### Hard failure
The script stops if:
- `brown_trout_events.parquet` is missing

### Optional-input behavior
If the age-count or baseflow tables are missing, the script does not fail immediately.

Instead, it builds whatever parts of the annual table it can and leaves the missing fields empty.

### Predictor skip rules
A model is skipped when:
- `predictor_source=window` but `window_name` is missing
- the chosen window metric is missing
- the expected window column does not exist
- the predictor becomes unusable after numeric conversion or log transform

### Minimum-years rule
A model is skipped when the number of usable rows is below `baseflow_model.min_years`.

### Linear-model skip rules
A model is skipped when:
- there are not enough rows for the design matrix
- the design matrix is singular
- required response/predictor/effort values are missing after filtering

## Outputs

### Main table
- `results/tables/annual_metrics_year_reach.parquet`

### Model results
- `results/tables/baseflow_models.csv`

### Optional metadata table
- `results/tables/baseflow_windows_used.csv`

This is written only when a window predictor is used and matching window metadata are available.

### Figures
- `results/figures/baseflow_scatter_age0.png`
- `results/figures/baseflow_scatter_age1.png`

### Log output
- `reports/30_baseflow_model.log`
