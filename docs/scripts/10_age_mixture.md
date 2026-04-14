# 10_age_mixture.py

## Purpose

Infer Brown Trout age structure from length-frequency data using simple mixture models.

This script is the main age-assignment step. It produces:
- mixture-based age classes (`age_class`)
- optional anchored ages tied to the host age key (`age_anchored`)
- optional direct host-key ages (`age_host`)
- yearly age-count tables used by later scripts

## Where it sits in the pipeline

This script runs after `03_build_analysis_dataset.py` and before:
- `20_catch_curve.py`
- `30_baseflow_model.py`
- `90_build_report.py`
- `baxter_dashboard.py`

It reads processed fish lengths and turns them into age-related outputs for later mortality, baseflow, reporting, and dashboard steps.

## Inputs

### Main inputs
- `data/processed/analysis_master.parquet` (preferred)
- `data/processed/brown_trout_fish.parquet` (fallback)
- `config/config.yaml`

### Optional input
- host age key CSV from `age_mixture.host_age_key_path`

### Required columns
The processed input must include:
- `fish_id`
- `year`
- `length_mm`

If `reach` is missing, the script creates one group called `all`.

## Config used

### `paths`
| Key | Use |
|---|---|
| `paths.processed_dir` | Folder containing processed fish data. |
| `paths.results_tables` | Folder for age-mixture output tables. |
| `paths.results_figures` | Folder for age-mixture figures. |
| `paths.reports_dir` | Folder for the log file. |

### `project`
| Key | Use |
|---|---|
| `project.analysis_year_min` | Lower year bound. |
| `project.analysis_year_max` | Upper year bound. |
| `project.random_seed` | Random seed for model fitting. |

### `age_mixture`
| Key | Use |
|---|---|
| `age_mixture.enabled` | Turns the script on or off. |
| `age_mixture.mode` | Main run mode: `by_year`, `by_year_reach`, or `pool_all_years`. |
| `age_mixture.group_level` | Legacy fallback used only if `mode` is missing. |
| `age_mixture.pool_split_by_reach` | In pooled mode, fit one model per reach instead of one model for all fish. |
| `age_mixture.diagnostics` | Optional extra diagnostic runs that write tagged outputs. |
| `age_mixture.stable_years` | Year list used by the `pool_stable_years` diagnostic. |
| `age_mixture.k_min` | Minimum number of mixture components to test. |
| `age_mixture.k_max` | Maximum number of mixture components to test. |
| `age_mixture.min_n_per_group` | Minimum fish per fitted group. |
| `age_mixture.require_stable_k` | Require clearer BIC support for the selected `K`. |
| `age_mixture.min_delta_bic` | Minimum gap between best and second-best BIC when stability is required. |
| `age_mixture.min_component_separation_mm` | Optional minimum distance between adjacent component means. |
| `age_mixture.output_weak_years` | Keep unstable groups as `WEAK` instead of skipping them. |
| `age_mixture.low_conf_threshold` | Threshold for low-confidence assignment summaries. |
| `age_mixture.host_age_key_path` | Path to the host age-length key CSV. |
| `age_mixture.anchor_to_host_key` | Map mixture components to host ages when possible. |
| `age_mixture.anchor_labels_to_host_key` | Legacy alias for host-key anchoring. |
| `age_mixture.anchor_min_majority` | Minimum within-component majority needed to keep an anchored age label. |

## Main steps

### 1. Load config and processed fish data
The script finds the repo root, loads config, starts logging, and reads the processed fish table.

It keeps only fish with:
- valid `year`
- valid positive `length_mm`
- years inside the analysis window

### 2. Choose the run mode
The script chooses one main fitting structure:
- `by_year` = one fit per year
- `by_year_reach` = one fit per year and reach
- `pool_all_years` = one pooled fit, optionally split by reach

The main run writes the standard pipeline outputs.

### 3. Fit candidate mixture models
For each fitted group, the script:
- log-transforms `length_mm`
- fits `GaussianMixture` models for `K = k_min ... k_max`
- uses tied covariance as a simple equal-variance baseline
- chooses the best `K` by lowest BIC

The fitted components are later ordered by mean length.

### 4. Apply fit guards
Before keeping a result, the script checks:
- minimum sample size
- whether model fitting succeeded
- optional BIC stability
- optional minimum separation between adjacent component means

Groups that fail are marked `SKIP` or `WEAK`.

### 5. Assign fish to components
For groups that pass, each fish is assigned to the most likely component.

The script stores:
- `age_class` = component rank after ordering by mean length
- `p_age` = highest posterior probability
- `k_selected` = selected number of components

This keeps the raw mixture result separate from any host-key labeling.

### 6. Add host-key age information
If a host age key is available, the script can create two extra age views.

#### Direct host-key age
`age_host` is assigned directly from the host length bands.

#### Anchored age
If host-key anchoring is enabled, the script checks each mixture component against the host ages inside that component.

A component keeps an anchored age only when the dominant host age reaches `anchor_min_majority`.

The script stores:
- `age_anchored`
- `anchor_purity`

### 7. Build output tables
The script writes:
- fish-level assignments
- group-level fit summaries
- BIC results
- counts at age for downstream use
- optional comparison tables when the host key is available

For skipped groups, the script still writes placeholder rows in the age-count tables so downstream steps can see the skip status clearly.

### 8. Write a simple diagnostic figure
If there are usable fitted groups, the script writes one length-frequency figure by year with fish colored by assigned age class.

If a host key exists, the figure also overlays the host age bands.

### 9. Run optional diagnostics
If `age_mixture.diagnostics` includes `pool_stable_years`, the script runs an extra pooled fit on `stable_years` and writes tagged outputs instead of overwriting the primary outputs.

## Important guards / skip logic

### Hard failures
The script stops if:
- no processed input exists
- the processed table is missing required columns
- no valid fish remain after filtering

### Group-level skip rules
A group is marked `SKIP` when:
- `n < min_n_per_group`
- model fitting fails
- component separation fails, when that rule is enabled
- `require_stable_k = true` and BIC support is too weak, unless weak output is allowed

### Weak-output rule
If `output_weak_years = true`, a group with weak BIC support is kept as `WEAK` instead of being removed.

### Host-key behavior
If the host key path is missing or the file is not found, the script logs a warning and continues without host-key outputs.

If anchoring is enabled but a component does not reach `anchor_min_majority`, that component gets no anchored age.

## Outputs

### Main tables
- `results/tables/age_assignments.parquet`
- `results/tables/n_at_age.parquet`
- `results/tables/age_mixture_summary.parquet`
- `results/tables/age_mixture_bic.parquet`

### Optional tables
- `results/tables/age_mixture_components.parquet`
- `results/tables/n_at_age_anchored.parquet`
- `results/tables/n_at_age_host.parquet`
- `results/tables/age_crosstab_class_vs_host.parquet`
- `results/tables/age_crosstab_anchored_vs_host.parquet`
- `results/tables/age_mixture_low_confidence.parquet`

### Figure
- `results/figures/age_mixture_assignments.png`

### Log output
- `reports/10_age_mixture.log`

### Tagged diagnostic outputs
Optional diagnostic runs write the same file types with a `__tag` suffix before the extension.

## Downstream use

### Catch curve
`20_catch_curve.py` can use:
- `n_at_age`
- `n_at_age_anchored`
- `n_at_age_host`
- or fish-level assignments rebuilt from `age_assignments`

### Baseflow model
`30_baseflow_model.py` uses:
- `n_at_age_anchored` for juvenile metrics
- `n_at_age_host` for age-2+ metrics

This matches the current project direction: mixture-based juveniles, host-key adults.
