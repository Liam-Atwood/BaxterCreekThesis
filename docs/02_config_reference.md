# Baxter Creek Config Reference

## Purpose

This document explains every config setting supported by the current codebase.

It includes:
- keys that are already in `config/config.yaml`
- optional keys supported by the scripts but not currently listed
- a few important notes where code fallbacks matter

## Main file

Project settings live in:

```text
config/config.yaml
```

Most scripts read only the sections they need. If a key is missing, the script usually falls back to a built-in default.

## Important notes before editing

- Keep `baseflow_model.predictor_source` **explicitly set**. The workflow and modelling script use different fallbacks if it is missing.
- `paths.raw_dir` is supported by `01_ingest_excel.py`, but the Snakemake workflow still assumes raw Excel files are in `data/raw/`.
- `baseflow.allow_alternatives` is kept as a reference list for supported annual metrics. The main pipeline does not use it directly.
- Some older keys are still accepted as backward-compatible aliases.

## Section summary

| Section | Main scripts |
|---|---|
| `project` | validate, build, explore, age mixture, catch curve, ML, report, dashboard |
| `sites` | build, explore, dashboard |
| `paths` | ingest, validate, build, explore, age mixture, catch curve, baseflow, ML, report, dashboard, workflow |
| `validation` | validate |
| `age_mixture` | age mixture |
| `catch_curve` | catch curve |
| `natural_mortality_M` | catch curve |
| `baseflow` | build, explore, baseflow |
| `baseflow_model` | baseflow, report, workflow |
| `ml` | ML, workflow |
| `report` | report |

## `project`

| Key | What it controls | Current / default | Notes |
|---|---|---|---|
| `project.target_species_code` | Species code kept for the Brown Trout analysis. | Current: `78` | Used when building the processed Brown Trout dataset. Also checked in validation and used in some dashboard fallback summaries. |
| `project.analysis_year_min` | First analysis year kept in the project window. | Current: `2017` | Used in validation, dataset building, summaries, age mixture, and reporting. |
| `project.analysis_year_max` | Last analysis year kept in the project window. | Current: `2023` | Used with `analysis_year_min`. |
| `project.random_seed` | Reproducibility seed. | Current: `123` | Used in age mixture, catch curve bootstrapping, and ML. |

## `sites`

| Key | What it controls | Current / default | Notes |
|---|---|---|---|
| `sites.zion_line_site_ids` | Site IDs treated as the Zion Line reach. | Current: `[BAX_UNK, BAX04, BAX05]` | Used to label events and fish by reach. |
| `sites.non_zion_site_ids` | Optional explicit site IDs treated as non-Zion. | Current: `[]` | If left empty, all other sites are treated as non-Zion. |

## `paths`

| Key | What it controls | Current / default | Notes |
|---|---|---|---|
| `paths.raw_dir` | Raw workbook directory. | Optional; script default: `data/raw` | Supported by `01_ingest_excel.py` only. The Snakefile still assumes `data/raw`. |
| `paths.interim_dir` | Normalized interim tables. | Current: `data/interim` | Used by ingest, validate, and dashboard fallback reads. |
| `paths.processed_dir` | Processed analysis-ready datasets. | Current: `data/processed` | Used by build, explore, age mixture, baseflow, and dashboard. |
| `paths.results_tables` | Result tables folder. | Current: `results/tables` | Used by most analysis, report, and dashboard steps. |
| `paths.results_figures` | Result figures folder. | Current: `results/figures` | Used by explore, age mixture, baseflow, ML, report, and dashboard. |
| `paths.results_models` | Saved ML model folder. | Current: `results/models` | Used by ML and the workflow. |
| `paths.reports_dir` | Reports and log folder. | Current: `reports` | Used by most scripts and the workflow. |

## `validation`

| Key | What it controls | Current / default | Notes |
|---|---|---|---|
| `validation.length_mm_max_plausible` | Maximum plausible fish length. | Current: `600` | Values above this are flagged in validation. |
| `validation.weight_g_max_plausible` | Maximum plausible fish weight. | Current: `8000` | Values above this are flagged in validation. |
| `validation.discharge_max_plausible` | Maximum plausible daily discharge. | Current: `999` | Used in hydro plausibility checks. |
| `validation.hard_fail_on_missing_hydro_years` | Whether missing hydro years become errors instead of warnings. | Current: `false` | A stricter validation option. |

## `age_mixture`

### Current keys

| Key | What it controls | Current / default | Notes |
|---|---|---|---|
| `age_mixture.enabled` | Turns the age-mixture step on or off. | Current: `true` | If `false`, the script exits cleanly. |
| `age_mixture.mode` | Primary fitting mode. | Current: `by_year` | Supported values: `by_year`, `by_year_reach`, `pool_all_years`. |
| `age_mixture.pool_split_by_reach` | Whether pooled fits stay split by reach. | Current: `true` | Used only with `pool_all_years` or pooled diagnostics. |
| `age_mixture.diagnostics` | Extra diagnostic runs beyond the main pipeline output. | Current: `[]` | Current code supports `pool_stable_years`. |
| `age_mixture.stable_years` | Years used by the `pool_stable_years` diagnostic. | Current: `[2021, 2022, 2023]` | Ignored unless that diagnostic is requested. |
| `age_mixture.k_min` | Minimum number of Gaussian components tested. | Current: `1` | Lower bound for BIC search. |
| `age_mixture.k_max` | Maximum number of Gaussian components tested. | Current: `6` | Upper bound for BIC search. |
| `age_mixture.min_n_per_group` | Minimum fish per fit group. | Current: `20`; code default: `60` | If omitted, the script becomes much stricter. |
| `age_mixture.require_stable_k` | Whether the best `k` must beat the second-best BIC by a margin. | Current: `true`; code default: `false` | Used with `min_delta_bic`. |
| `age_mixture.min_delta_bic` | Minimum BIC gap needed when `require_stable_k=true`. | Current: `4`; code default: `10.0` | Smaller values are less strict. |
| `age_mixture.output_weak_years` | Keep unstable fits as `WEAK` instead of skipping them. | Current: `true`; code default: `false` | Helps preserve diagnostic output. |
| `age_mixture.anchor_to_host_key` | Whether mixture classes are anchored to the host age key. | Current: `true` | Main switch for the juvenile anchored workflow. |
| `age_mixture.anchor_min_majority` | Minimum within-component host-age agreement needed to assign an anchored age. | Current: `0.6` | Lower values make anchoring easier. |
| `age_mixture.low_conf_threshold` | Fish-level confidence cutoff used when writing low-confidence outputs. | Current: `0.6` | Used in the low-confidence table. |
| `age_mixture.host_age_key_path` | Path to the host age-key CSV. | Current: `data/reference/host_age_key.csv` | Can be relative to repo root or absolute. |

### Optional supported keys

| Key | What it controls | Default if omitted | Notes |
|---|---|---|---|
| `age_mixture.group_level` | Older fallback for choosing fit groups. | `year` | Legacy fallback only. `year` maps to `by_year`; anything else maps to `by_year_reach`. |
| `age_mixture.min_component_separation_mm` | Minimum spacing between component means in mm. | `0` | If set above 0, groups with very close components are skipped. |
| `age_mixture.anchor_labels_to_host_key` | Backward-compatible alias for `anchor_to_host_key`. | `false` | Use `anchor_to_host_key` in new configs. |

## `catch_curve`

### Current keys

| Key | What it controls | Current / default | Notes |
|---|---|---|---|
| `catch_curve.enabled` | Turns the catch-curve step on or off. | Current: `true` | If `false`, the script exits cleanly. |
| `catch_curve.age_source` | Which age assignment source is used for catch curves. | Current: `host` | Supported values: `mixture`, `anchored`, `host`. |
| `catch_curve.recruited_age_min` | Lower recruited age in the primary fit window. | Current: `2` | Used in the main catch-curve fit. |
| `catch_curve.recruited_age_max` | Upper recruited age in the primary fit window. | Current: `4` | Used in the main catch-curve fit. |
| `catch_curve.min_nonzero_ages` | Minimum number of ages with non-zero counts in the fit. | Current: `3` | A main feasibility guard. |
| `catch_curve.require_consecutive_ages` | Whether fit ages must be consecutive. | Current: `true` | Automatically relaxed if `allow_gaps=true`. |
| `catch_curve.min_total_n_in_fit` | Minimum total fish count inside the fitted age range. | Current: `15` | A main feasibility guard. |
| `catch_curve.min_n_per_age` | Minimum fish per age used in the fit. | Current: `1`; code default: `3` | Current config is more permissive than the script fallback. |
| `catch_curve.allow_gaps` | Whether missing ages inside the fit window are allowed. | Current: `false` | Intended as an exploratory option. |
| `catch_curve.plus_group_age` | Optional top age used to collapse older fish into a plus group. | Current: `null` | Leave `null` to use raw ages. |
| `catch_curve.sensitivity_ranges` | Alternative age windows written to the sensitivity table. | Current: two ranges | Each item needs `recruited_age_min` and `recruited_age_max`. |

### Optional supported keys

| Key | What it controls | Default if omitted | Notes |
|---|---|---|---|
| `catch_curve.group_level` | Grouping level for model runs. | `year_reach` | Supported values: `year_reach`, `year`. |
| `catch_curve.bootstrap.enabled` | Turns bootstrap confidence intervals on or off. | `false` | If `false`, no bootstrap CI is written. |
| `catch_curve.bootstrap.n_boot` | Number of bootstrap resamples. | `500` | Used only when bootstrap is enabled. |

## `natural_mortality_M`

| Key | What it controls | Current / default | Notes |
|---|---|---|---|
| `natural_mortality_M.values` | Sensitivity grid of natural mortality values `M`. | Current: `[0.2, 0.3, 0.4]` | Used to write `F = Z - M` sensitivity outputs. |

## `baseflow`

### Current keys

| Key | What it controls | Current / default | Notes |
|---|---|---|---|
| `baseflow.metric` | Annual baseflow metric used when building `baseflow_annual.parquet`. | Current: `annual_min_daily_discharge_m3_per_s`; code default: `min_daily_discharge_m3_per_s` | The script first looks for a matching annual-extremes column, then falls back to daily hydro if needed. |
| `baseflow.allow_alternatives` | Reference list of acceptable annual metric names. | Current: `[p10, seven_day_min]` | Informational in the current pipeline. The main build step does not branch on this list. |
| `baseflow.phenology.emergence_method` | How emergence dates are assigned by year. | Current: `fixed_mmdd` | Supported values: `fixed_mmdd`, `per_year_table`. |
| `baseflow.phenology.fixed_mmdd` | Fixed emergence date used for all years. | Current: `04-15` | Used directly when `emergence_method=fixed_mmdd`, and as a fallback fill when a year table is incomplete. |
| `baseflow.windows[*].name` | Window name used in output columns and model selection. | Current: three named windows | Must stay stable if later scripts refer to the window by name. |
| `baseflow.windows[*].window_len_days` | Length of the window in days. | Current: `30`, `30`, `14` | Used to count backward from the configured end date. |
| `baseflow.windows[*].end_offset_days` | How many days before emergence the window ends. | Current: `28`, `14`, `28` | Example: `28` means the window ends 28 days before emergence. |
| `baseflow.windows[*].metrics` | Window metrics computed for each window. | Current: `seven_day_min`, `p10`, `min_daily` | Supported metric names in current code are `seven_day_min`, `p10`, and `min_daily`. Unrecognized names become NA columns. |

### Optional supported keys

| Key | What it controls | Default if omitted | Notes |
|---|---|---|---|
| `baseflow.max_missing_frac` | Maximum missing-data fraction allowed in annual and windowed baseflow calculations. | `0.10` | If missingness is higher, the annual value is not filled from daily data and window rows are marked `SKIP`. |
| `baseflow.phenology.per_year_table_path` | CSV path for year-specific emergence dates. | none | Used only when `emergence_method=per_year_table`. The CSV should include `year` and either `emergence_date` or `date`. |

## `baseflow_model`

| Key | What it controls | Current / default | Notes |
|---|---|---|---|
| `baseflow_model.response` | Primary response variable for the main fitted model. | Current: `recruitment_index_age0`; script default: `recruitment_index_age0` | Supported named responses include `recruitment_index_age0`, `recruitment_index_age1`, `prop_age0_anchored`, and `prop_age1_anchored`. Direct annual-metrics column names also work. |
| `baseflow_model.lag_years` | Lag applied to the predictor within reach. | Current: `0` | A value of `1` shifts the predictor back one year within each reach. |
| `baseflow_model.predictor_source` | Whether the predictor comes from annual baseflow or a timed window. | Current: `window` | Supported values: `annual`, `window`. Keep this explicit in config. |
| `baseflow_model.window_name` | Selected window when `predictor_source=window`. | Current: `pre_emerg_30_end14` | Must match one of the configured window names. |
| `baseflow_model.predictor_metric` | Selected metric inside the chosen window. | Current: `seven_day_min` | If omitted, the script uses the first metric listed for that window. |
| `baseflow_model.reach` | Reach used for the main model run. | Current: `zion_line` | `all`, `mpfra`, or `*` aggregate across reaches. Otherwise the value should match a reach label in the annual metrics table. |
| `baseflow_model.effort_column` | Annual effort column used in the model. | Current: `shocker_seconds` | Must exist in `annual_metrics_year_reach.parquet` or the effort term becomes missing. |
| `baseflow_model.effort_mode` | How effort enters the model. | Current: `covariate` | `covariate` and `offset` currently behave the same in code. `cpue` divides the response by effort before fitting. |
| `baseflow_model.min_years` | Minimum complete years needed to fit a model. | Current: `4` | If fewer complete years remain, the model is skipped. |
| `baseflow_model.log1p_response` | Whether to apply `log1p()` to the response before fitting. | Current: `false` | A simple response transform option. |
| `baseflow_model.log_transform_baseflow` | Whether to log-transform the predictor before fitting. | Current: `false` | Uses a safe log that returns NA for non-positive values. |

## `ml`

### Current keys

| Key | What it controls | Current / default | Notes |
|---|---|---|---|
| `ml.enabled` | Turns the ML step on or off. | Current: `true` | Also changes the Snakemake final targets. |
| `ml.eval_method` | Time-aware validation method. | Current: `rolling_origin` | Supported values: `rolling_origin`, `loyo`. |
| `ml.min_train_years` | Minimum number of early years before testing starts. | Current: `3` | Used by the time-aware split logic. |
| `ml.targets[*].name` | Short name used in outputs and saved model file names. | Current: `age0`, `age1_lag1` | One entry per target. |
| `ml.targets[*].response` | Annual response column or named response used for that target. | Current: `recruitment_index_age0`, `recruitment_index_age1` | Must exist in the annual metrics logic for the target to run. |
| `ml.targets[*].lag_years` | Predictor lag used for that target. | Current: `0`, `1` | Applied within reach. |
| `ml.targets[*].min_years_required` | Minimum years required before the target is evaluated. | Current: `7`, `6` | Main sample-size guard for ML. |
| `ml.targets[*].exploratory` | Whether the target should be labelled exploratory. | Current: `false`, `true` | Used in metrics and output labelling. |
| `ml.effort_column` | Effort column used to build `log_effort`. | Current: `shocker_seconds` | Top-level setting is preferred over the nested fallback below. |
| `ml.include_reach_indicator` | Whether reach dummy variables are added as features. | Current: `true` | Adds one-hot reach indicators. |
| `ml.features.use_annual` | Whether annual baseflow is included as a feature. | Current: `true` | Uses `ml.features.annual_col`. |
| `ml.features.annual_col` | Annual baseflow column name. | Current: `baseflow_annual` | If missing but `baseflow_annual` exists, the script falls back to that name. |
| `ml.features.use_window` | Whether one baseflow-window feature is included. | Current: `true` | Uses the selected window column if available. |
| `ml.features.window_name` | Window name used for the optional window feature. | Current: `pre_emerg_30_end28` | Combined with `window_metric` to build the column name. |
| `ml.features.window_metric` | Metric used for the optional window feature. | Current: `seven_day_min` | Produces a feature like `bf_<window_name>_<window_metric>`. |
| `ml.features.include_lagged_target` | Whether the previous observed target is added as a feature. | Current: `false` | A conservative optional feature. |
| `ml.models` | Models evaluated in the ML step. | Current: `mean`, `mean_by_reach`, `lin_effort`, `ridge` | Supported names in current code: `mean`, `mean_by_reach`, `lin_effort`, `ridge`, `tree`. |
| `ml.ridge.alpha` | Ridge penalty strength. | Current: `1.0` | Used only when `ridge` is in `ml.models`. |
| `ml.tree.enabled` | Whether the optional decision tree is allowed to run. | Current: `false` | The tree must also be listed in `ml.models`. |
| `ml.tree.max_depth` | Maximum tree depth. | Current: `2` | Keeps the non-linear model small. |
| `ml.tree.min_improved_folds` | Minimum number of folds where the tree must beat ridge to be kept. | Current: `2` | A guard against unstable tree results. |

### Optional supported keys

| Key | What it controls | Default if omitted | Notes |
|---|---|---|---|
| `ml.min_years_required` | Shared fallback for target minimum years. | `7` | Used only when a target does not provide its own `min_years_required`, or when the target list is omitted entirely. |
| `ml.features.effort_column` | Older nested fallback for the ML effort column. | `shocker_seconds` | Top-level `ml.effort_column` takes priority. |

## `report`

| Key | What it controls | Current / default | Notes |
|---|---|---|---|
| `report.title` | Report title text. | Current: `Baxter Creek Analysis Report` | Used in the markdown and HTML report. |
| `report.output_basename` | Base filename for report outputs. | Current: `analysis_report` | Produces `.md` and `.html` files. |
| `report.make_juvenile_plot` | Whether the report step makes the juvenile indices figure. | Current: `true` | Writes `report_juvenile_indices.png` when possible. |
| `report.make_catch_curve_feasibility_heatmap` | Whether the report step makes the feasibility heatmap. | Current: `true` | Writes `catch_curve_feasibility_heatmap.png` when possible. |
| `report.include_ml_section` | Whether the ML section is included in the report. | Current: `true` | If `false`, the report skips the ML section even if ML outputs exist. |

## Recommended editing rules

- Change settings in `config/config.yaml`, not inside the scripts.
- Keep path names stable unless you are updating the workflow with them.
- Keep window names stable once downstream steps use them.
- Keep `predictor_source`, `window_name`, and `predictor_metric` explicit for reproducibility.
- When testing a new option, document the reason because several keys are methodological, not just technical.
