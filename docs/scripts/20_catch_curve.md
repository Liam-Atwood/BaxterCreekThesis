# 20_catch_curve.py

## Purpose

Estimate total mortality (`Z`) from catch curves using age counts from the age-mixture step.

This script does four main things:
- checks whether a catch curve is feasible for each group
- fits the main catch curve and writes `Z`
- writes a sensitivity table for alternate age ranges
- writes simple truncation and fishing-mortality support tables

It is a conservative step. When the fitted ages are not defensible, it writes skip/weak results instead of forcing an estimate.

## Where it sits in the pipeline

This script runs after `10_age_mixture.py` and before:
- `90_build_report.py`
- `baxter_dashboard.py`

It uses age-count outputs from the mixture step to estimate mortality for each year or year-reach group.

## Inputs

### Main inputs
- `results/tables/n_at_age.parquet` or `.csv`
- `results/tables/age_assignments.parquet` or `.csv`
- `config/config.yaml`

### Optional age-count inputs
If a different age source is selected, the script also looks for:
- `results/tables/n_at_age_host.parquet` or `.csv`
- `results/tables/n_at_age_anchored.parquet` or `.csv`

If those tables do not exist, the script can rebuild counts directly from `age_assignments`.

## Config used

### `paths`
| Key | Use |
|---|---|
| `paths.results_tables` | Folder containing age-mixture inputs and catch-curve outputs. |
| `paths.reports_dir` | Folder for the log file. |

### `project`
| Key | Use |
|---|---|
| `project.random_seed` | Seed for optional bootstrap confidence intervals. |

### `catch_curve`
| Key | Use |
|---|---|
| `catch_curve.enabled` | Turns the script on or off. |
| `catch_curve.group_level` | Grouping level: `year_reach` or `year`. |
| `catch_curve.age_source` | Age source for the fit: `mixture`, `host`, or `anchored`. |
| `catch_curve.recruited_age_min` | Lower age in the primary fit window. |
| `catch_curve.recruited_age_max` | Upper age in the primary fit window. |
| `catch_curve.min_nonzero_ages` | Minimum number of ages needed in the fit. |
| `catch_curve.require_consecutive_ages` | Whether ages in the fit must be consecutive. |
| `catch_curve.min_total_n_in_fit` | Minimum total fish count inside the fit window. |
| `catch_curve.min_n_per_age` | Minimum count per age used in the fit. |
| `catch_curve.allow_gaps` | Exploratory option that relaxes the consecutive-age rule. |
| `catch_curve.plus_group_age` | Optional top age used to collapse older ages into a plus group. |
| `catch_curve.sensitivity_ranges` | Extra age windows written to the sensitivity table. |
| `catch_curve.bootstrap.enabled` | Turns bootstrap confidence intervals on or off. |
| `catch_curve.bootstrap.n_boot` | Number of bootstrap resamples. |

### `natural_mortality_M`
| Key | Use |
|---|---|
| `natural_mortality_M.values` | List of `M` values used to write `F = Z - M` sensitivity results. |

## Main steps

### 1. Load the age-count inputs
The script reads the main age-count table and the fish-level age assignments.

By default it uses mixture-based counts. If `age_source` is `host` or `anchored`, it switches to those ages instead.

If the needed host/anchored age-count table is missing, it rebuilds counts directly from `age_assignments`.

### 2. Choose groups and fit settings
The script chooses whether to run by:
- `year_reach`
- `year`

It also sets:
- the main recruited-age window
- the feasibility guards
- any sensitivity windows
- whether a plus-group age should be applied

### 3. Write truncation support metrics
For every group, the script writes a small truncation summary.

This includes values such as:
- total fish count
- maximum and 90th-percentile length
- number of fish with ages
- maximum age
- proportion of fish at or above the upper recruited age
- maximum age used after optional plus-grouping

This table is always written, even if no catch curve is fitted.

### 4. Check mixture status before fitting
For each group, the script checks the status carried from the age-mixture outputs.

If the upstream status is:
- `WEAK` → the group is kept as weak and no `Z` is fitted
- not `OK` → the group is skipped and no `Z` is fitted

This prevents the mortality step from treating weak age structure as a solid input.

### 5. Run sensitivity fits
The script fits any age ranges listed in `sensitivity_ranges`.

For each range, it writes:
- fitted `Z` when feasible
- status and reason when not feasible
- whether age 1 was included
- number of fitted ages
- total fish used in the fit

These results go to the sensitivity table.

### 6. Run the primary catch curve
The main fit uses the primary recruited-age window.

For eligible groups, the script:
- keeps ages inside the fit window
- sums counts by age
- fits `ln(N_age) ~ age`
- sets `Z = -slope`
- writes a confidence interval from the regression standard error

It also records:
- ages used in the fit
- number of age points
- total fish used
- sensitivity spread across successful alternate fits

### 7. Optionally replace the CI with a bootstrap CI
If bootstrap is enabled, the script resamples fish-level ages within the fitted ages and tries to rebuild the fit many times.

If enough bootstrap fits succeed, the output CI is replaced with the bootstrap CI.

If not, the script keeps the regression CI and writes the bootstrap skip reason in the output note.

### 8. Build fishing-mortality sensitivity results
If `natural_mortality_M.values` is provided, the script writes a simple support table with:
- `Z`
- `M`
- `F = Z - M`

This is a sensitivity table, not a separate fitted model.

## Important guards / skip logic

### Hard failure points
The script stops if:
- `n_at_age` is missing
- `age_assignments` is missing
- `age_source=host` but `age_host` is unavailable
- `age_source=anchored` but `age_anchored` is unavailable

### Group-level feasibility rules
A fit is skipped when it fails any of these checks:
- no usable data in the age range
- fewer than `min_nonzero_ages` usable ages
- non-consecutive ages when consecutive ages are required
- total count inside the fit window is below `min_total_n_in_fit`
- fewer than 3 fitted ages
- zero age variance in the fit

### Upstream-status rule
If the age-mixture output for a group is not strong enough, the catch-curve output is not promoted to `OK`.

That means weak or skipped age-structure results stay weak or skipped here too.

### Gap rule
If `allow_gaps=true`, the script automatically turns off the consecutive-age requirement.

This is treated as exploratory and is flagged in the output note.

### Bootstrap fallback rule
If bootstrap is enabled but too few bootstrap fits succeed, the script keeps the regression CI instead of writing an unreliable bootstrap CI.

## Outputs

### Main outputs
- `results/tables/mortality_Z.parquet`
- `results/tables/catch_curve_sensitivity.parquet`
- `results/tables/truncation_metrics.parquet`

### Optional output
- `results/tables/fishing_mortality_F_sensitivity.csv`

This CSV is written only when at least one `M` value is provided.

### Log output
- `reports/20_catch_curve.log`

