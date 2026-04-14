# 40_ml_predict.py

## Purpose

Run the optional small-sample ML step for recruitment prediction.

This script is a **forecasting / signal-check** step, not a causal analysis. It uses the annual year × reach table from the baseflow step, applies time-aware validation, and compares a small set of pre-declared models.

It writes:
- out-of-sample predictions
- model summary metrics
- simple coefficient tables for linear models
- predicted-vs-observed plots

## Where it sits in the pipeline

This script runs after `30_baseflow_model.py`.

Its outputs are used by:
- `90_build_report.py`
- `baxter_dashboard.py`

This step is optional. If `ml.enabled = false`, the script logs that ML is disabled and exits.

## Inputs

### Main inputs
- `results/tables/annual_metrics_year_reach.parquet` or `.csv`
- `config/config.yaml`

### Required columns
The annual metrics table must include:
- `year`
- `reach`

It also needs the response, effort, and baseflow columns selected by config.

### Named response mapping
The script supports a few response shortcuts:
- `recruitment_index_age0` → `N_age0_anchored`
- `recruitment_index_age1` → `N_age1_anchored`
- `prop_age0_anchored` → `prop_age0_anchored`
- `prop_age1_anchored` → `prop_age1_anchored`

Other response names are read directly as columns from the annual metrics table.

## Config used

### `paths`
| Key | Use |
|---|---|
| `paths.results_tables` | Folder containing the annual metrics input and ML table outputs. |
| `paths.results_figures` | Folder for predicted-vs-observed plots. |
| `paths.results_models` | Folder for optional saved `.joblib` models. |
| `paths.reports_dir` | Folder for the log file. |

### `project`
| Key | Use |
|---|---|
| `project.random_seed` | Seed used by the optional decision tree. |

### `ml`
| Key | Use |
|---|---|
| `ml.enabled` | Turns the ML step on or off. |
| `ml.eval_method` | Time-aware validation method: `rolling_origin` or `loyo`. |
| `ml.min_train_years` | Minimum training years before a test fold is allowed. |
| `ml.targets` | Target list. Each target defines `name`, `response`, `lag_years`, `min_years_required`, and `exploratory`. |
| `ml.min_years_required` | Fallback minimum-years rule if target-specific values are not provided. |
| `ml.effort_column` | Effort column used to build `log_effort`. |
| `ml.include_reach_indicator` | Adds one-hot reach indicators as features. |
| `ml.features.use_annual` | Include annual baseflow as a feature. |
| `ml.features.annual_col` | Annual baseflow column name. |
| `ml.features.use_window` | Include one baseflow-window feature. |
| `ml.features.window_name` | Window name used for the window feature. |
| `ml.features.window_metric` | Metric used for the window feature. |
| `ml.features.include_lagged_target` | Optionally add the previous observed target as a feature. |
| `ml.features.effort_column` | Older nested fallback for the effort column. |
| `ml.models` | Models to evaluate. Supported names are `mean`, `mean_by_reach`, `lin_effort`, `ridge`, and `tree`. |
| `ml.ridge.alpha` | Ridge penalty value. |
| `ml.tree.enabled` | Allows the optional decision tree to run. |
| `ml.tree.max_depth` | Maximum depth for the optional decision tree. |
| `ml.tree.min_improved_folds` | Minimum folds where tree must beat ridge to be kept. |

### Built-in target defaults
If `ml.targets` is missing, the script creates two default targets:
- `age0` using `recruitment_index_age0`
- `age1_lag1` using `recruitment_index_age1` with a 1-year lag and exploratory label

## Main steps

### 1. Load the annual metrics table
The script reads `annual_metrics_year_reach`, checks that `year` and `reach` exist, and standardizes them.

### 2. Build the feature set
The base feature is always `log_effort`.

Depending on config, the script can also add:
- annual baseflow
- one chosen baseflow-window column
- one-hot reach indicators
- a lagged target value from the previous year

Baseflow predictors are lagged **within reach** when `lag_years > 0`.

### 3. Build the target list
The script reads targets from config or falls back to the built-in defaults.

Each target is handled separately so age-0 and age-1 style responses can use different lag and minimum-years rules.

### 4. Make time-aware folds
The script never uses random train/test splits.

It builds either:
- `rolling_origin`: train on earlier years, test on the next year
- `loyo`: leave one year out

### 5. Fit a small set of models
For each target and fold, the script can evaluate:
- overall mean baseline
- mean-by-reach baseline
- linear regression using effort-based features
- ridge regression
- an optional shallow decision tree

Ridge is the main linear ML model.

### 6. Collect out-of-sample predictions
For each fold, the script stores:
- target
- model
- year
- reach
- observed value
- predicted value
- fold label
- validation method

### 7. Summarize model performance
After all folds finish, the script writes one metric row per model using:
- MAE
- RMSE
- number of years
- number of folds
- exploratory label

The optional tree is only kept as `OK` when it beats ridge often enough. Otherwise its metrics row is marked `SKIP`.

### 8. Fit full-data linear models for interpretation
After validation, the script refits:
- `lin_effort`
- `ridge`

on the full usable target dataset and writes their coefficients.

If `joblib` is installed, these fitted models are also saved to `results/models/`.

### 9. Write one plot per target
The script writes a simple predicted-vs-observed scatter plot for the main display model.

By default this is ridge when ridge is included.

## Important guards / skip logic

### Hard failures
The script stops if:
- `annual_metrics_year_reach` is missing
- the annual metrics table does not include `year` and `reach`

### Global skip rule
If `ml.enabled = false`, the script exits without running the ML step.

### Target-level skip rules
A target is marked `SKIP` when:
- usable years are below `min_years_required`
- no valid time-aware folds remain after applying `min_train_years`

### Feature availability behavior
If a configured effort or baseflow column is missing, the script creates an empty column and continues.

Those rows are later dropped when the modelling table is built. This can reduce the usable sample enough to skip a target.

### Tree guard
The optional tree is conservative.

Even if tree predictions are generated during folds, the metrics table marks the tree as `SKIP` unless it improves on ridge in at least `ml.tree.min_improved_folds` folds.

## Outputs

### Main tables
- `results/tables/ml_predictions.parquet`
- `results/tables/ml_metrics.parquet`
- `results/tables/ml_coefficients.parquet`

### Figures
- `results/figures/ml_pred_vs_obs__<target>.png`

### Optional saved models
When `joblib` is available, the script can write:
- `results/models/ml_model__<target>__lin_effort.joblib`
- `results/models/ml_model__<target>__ridge.joblib`

### Log output
- `reports/40_ml_predict.log`
