# Data Inputs and Tables

## Purpose

This file is a quick reference for the main project data files and tables.

It explains:
- the raw inputs
- the reference inputs
- the interim tables written by ingest
- the processed tables used by the main analyses
- the results tables written by each analysis step
- which outputs are read by the report and dashboard

Use this document to see **where each table comes from**, **what it is for**, and **where it is used next**.

---

## Data flow at a glance

`data/raw` → `data/interim` → `data/processed` → `results/tables` + `results/figures` → `reports` + dashboard

In simple terms:
- raw Excel files are read once
- each sheet is exported to an interim Parquet table
- the core analysis-ready tables are built from the interim tables
- analysis scripts write result tables and figures
- the report and dashboard read those outputs without re-running the analyses

---

## 1) Raw input files

### Main raw workbook
- `data/raw/baxter_creek_data.xlsx`

This is the main project workbook. It is treated as the source data file for ingest.

Workbook sheets:
- `definitions`
- `watersheds`
- `sites`
- `events`
- `fish_catch`
- `hydro_stations`
- `hydro_daily`
- `hydro_annual_extremes`
- `habitat_transect`
- `habitat_segment`
- `habitat_bank`
- `habitat_feature`
- `habitat_land`
- `chemistry`
- `species`

### What is used in the current core pipeline
Most of the current thesis pipeline depends mainly on:
- `sites`
- `events`
- `fish_catch`
- `hydro_stations` (optional but helpful)
- `hydro_annual_extremes` (preferred for annual baseflow)
- `hydro_daily` (fallback for annual baseflow; also used for biologically timed windows)
- `species` and `watersheds` are useful context tables

The habitat and chemistry sheets are still ingested and preserved, but they are **not** central to the current core analysis steps.

---

## 2) Reference input files

### Host age key
- `data/reference/host_age_key.csv`

Purpose:
- provides host age bands used to interpret older fish
- supports age-mixture anchoring
- supports host-based age summaries for age-2+

This file is especially important for:
- `10_age_mixture.py`
- `30_baseflow_model.py`
- dashboard interpretation of juvenile vs adult age metrics

### Other reference-style inputs
The current code also allows other reference inputs through config, such as an optional per-year emergence date table for baseflow windows. These are supported by the code, but they are not part of the current default repo input set.

---

## 3) Interim tables (`data/interim/`)

`01_ingest_excel.py` writes one Parquet table per workbook sheet, plus an ingest manifest.

### Core interim tables used downstream
- `events.parquet`  
  Sampling events table. Main event keys, dates, methods, and effort.

- `sites.parquet`  
  Site table. Used to attach site metadata and define reach labels.

- `fish_catch.parquet`  
  Fish capture table. Main biological input for species filtering, length-based work, and event summaries.

- `hydro_stations.parquet`  
  Hydro station metadata. Used to help choose the best station for the study watershed.

- `hydro_daily.parquet`  
  Daily hydro series. Used as fallback for annual baseflow and as the source for windowed baseflow metrics.

- `hydro_annual_extremes.parquet`  
  Preferred annual hydro summary table. Used first when building annual baseflow.

### Other interim tables kept for completeness
- `definitions.parquet`
- `watersheds.parquet`
- `habitat_transect.parquet`
- `habitat_segment.parquet`
- `habitat_bank.parquet`
- `habitat_feature.parquet`
- `habitat_land.parquet`
- `chemistry.parquet`
- `species.parquet`

These are preserved because they are part of the raw workbook and may support later extension, checking, or context, even if they are not central to the current thesis pipeline.

### Ingest tracking file
- `ingest_manifest.csv`  
  Records what was ingested and written. This supports reproducibility and basic traceability.

---

## 4) Processed tables (`data/processed/`)

`03_build_analysis_dataset.py` creates the main analysis-ready tables.

### `brown_trout_fish.parquet`
Fish-level Brown Trout table.

Main role:
- filtered to the target species
- keeps individual fish records with measured length
- attaches event/year/reach context
- serves as the main input for age-mixture analysis

Typical contents:
- fish ID
- event ID
- site ID
- date / year
- reach
- length
- selected weight/comment fields when available

Used by:
- `10_age_mixture.py`
- `00_explore_summaries.py`
- dashboard

### `brown_trout_events.parquet`
Event-level Brown Trout summary table.

Main role:
- one row per sampling event
- adds year and reach labels
- stores simple effort and Brown Trout count summaries

Typical contents:
- event ID
- site ID
- date / year
- reach
- method
- shocker effort
- measured / counted / total trout summaries

Used by:
- `00_explore_summaries.py`
- `30_baseflow_model.py`
- dashboard

### `baseflow_annual.parquet`
Annual baseflow table.

Main role:
- one annual baseflow value per year for the selected hydro station
- uses `hydro_annual_extremes` when possible
- can fall back to `hydro_daily` if needed

Typical contents:
- year
- station ID
- metric name
- annual baseflow value

Used by:
- `03_build_analysis_dataset.py` join step
- `00_explore_summaries.py`
- `30_baseflow_model.py`
- dashboard (through later outputs)

### `baseflow_windows.parquet`
Biologically timed windowed baseflow table.

Main role:
- stores pre-defined low-flow windows tied to emergence timing
- supports the main baseflow inference model when `predictor_source: window`

Typical contents:
- year
- window name
- window settings
- one or more baseflow metrics for that window
- selected station metadata when available

Used by:
- `30_baseflow_model.py`

### `analysis_master.parquet`
Fish-level master table for the main analysis flow.

Main role:
- joins Brown Trout fish records to annual baseflow by year
- gives one convenient analysis-ready table for age work and simple summaries

Typical contents:
- fish-level Brown Trout fields
- annual baseflow fields joined by year

Used by:
- `10_age_mixture.py` (preferred input)
- `00_explore_summaries.py`

---

## 5) Validation output

`02_validate_tables.py` checks interim tables and writes:

- `reports/data_audit.html`

This is not a data table used by later analyses, but it is an important project output because it documents:
- missing required columns
- key/integrity issues
- plausibility issues
- overall audit status

It is also included in the final workflow and dashboard file status view.

---

## 6) Exploratory result tables (`results/tables/`)

`00_explore_summaries.py` writes simple context tables.

### `explore_status.parquet`
Status table showing which exploratory outputs were created and which were skipped.

### `explore_events_by_year.parquet`
Annual sampling-event counts, typically split by reach grouping.

### `explore_fish_by_year.parquet`
Annual Brown Trout counts or measured-fish totals by reach grouping.

### `explore_length_summary.parquet`
Simple annual length summaries such as mean, median, and spread by reach grouping.

### `explore_baseflow_annual.parquet`
Annual baseflow series for plotting in the exploratory section.

These tables are mainly for:
- quick context checks
- simple figures
- dashboard overview/context pages

---

## 7) Age-mixture result tables (`results/tables/`)

`10_age_mixture.py` writes the main age-structure outputs.

### `age_assignments.parquet`
Fish-level age output table.

Main role:
- stores mixture-based age class results for each fish
- stores anchored age labels where available
- stores host age label where available
- stores fit status and confidence-style fields

Used by:
- `20_catch_curve.py`
- `90_build_report.py`
- dashboard

### `age_mixture_summary.parquet`
Group-level summary of each mixture fit.

Main role:
- one row per fitted group (for example, year or year × reach depending on mode)
- records selected `k`, fit status, and skip/weak reasons

Used by:
- `90_build_report.py`
- dashboard

### `age_mixture_bic.parquet`
BIC table across candidate mixture sizes.

Main role:
- supports model-selection transparency
- helps show why a given `k` was selected or flagged as weak

### `age_mixture_components.parquet`
Component-level summary table.

Main role:
- records component means, spread, weights, boundaries, and host/anchor comparisons
- useful for defensibility and interpretation

Used by:
- dashboard

### `n_at_age.parquet`
Mixture age counts by year × reach.

Main role:
- counts fish by mixture age class
- includes status/reason columns for downstream guard logic

Used by:
- `20_catch_curve.py`
- dashboard

### `n_at_age_anchored.parquet`
Anchored age counts by year × reach.

Main role:
- counts fish by anchored age labels
- primary juvenile age table for downstream use

Used by:
- `30_baseflow_model.py`
- dashboard

### `n_at_age_host.parquet`
Host age counts by year × reach.

Main role:
- counts fish using the host age key
- especially important for older fish / age-2+

Used by:
- `20_catch_curve.py` when `age_source: host`
- `30_baseflow_model.py`
- dashboard

### `age_crosstab_class_vs_host.parquet`
Cross-tab comparing raw mixture classes to host ages.

### `age_crosstab_anchored_vs_host.parquet`
Cross-tab comparing anchored ages to host ages.

### `age_mixture_low_confidence.parquet`
Low-confidence summary by group.

Main role:
- shows how many fish had low assignment confidence
- helps judge whether a fit should be interpreted carefully

---

## 8) Catch-curve result tables (`results/tables/`)

`20_catch_curve.py` writes mortality outputs.

### `mortality_Z.parquet`
Main catch-curve results table.

Main role:
- stores estimated total mortality `Z`
- includes interval/support information and fit status

Used by:
- `90_build_report.py`
- dashboard

### `catch_curve_sensitivity.parquet`
Sensitivity table for alternate recruited-age ranges.

Main role:
- shows how stable the mortality result is to defensible age-range changes

Used by:
- `90_build_report.py`
- dashboard

### `truncation_metrics.parquet`
Feasibility/support table for catch-curve fitting.

Main role:
- records support, truncation, and other fit-readiness details
- helps explain why some groups were skipped

Used by:
- `90_build_report.py`
- dashboard

### `fishing_mortality_F_sensitivity.csv`
Fishing-mortality sensitivity table based on assumed natural mortality values.

Main role:
- translates `Z` into sensitivity values for `F` under a small grid of `M` values

Used by:
- dashboard

---

## 9) Baseflow-model result tables (`results/tables/`)

`30_baseflow_model.py` writes the annual analysis backbone and the baseflow inference results.

### `annual_metrics_year_reach.parquet`
Main year × reach analysis table.

Main role:
- brings together event summaries, age summaries, and baseflow predictors
- acts as the backbone table for baseflow inference and ML

Typical contents:
- year
- reach
- effort summary
- total fish summary
- juvenile anchored counts/proportions
- older host-age counts/proportions
- annual baseflow
- windowed baseflow predictor columns

Used by:
- `40_ml_predict.py`
- `90_build_report.py`
- dashboard

### `baseflow_models.csv`
Main baseflow model results table.

Main role:
- stores coefficients, uncertainty terms, fit metrics, and model metadata
- supports the thesis question about whether baseflow is associated with Brown Trout abundance/recruitment metrics

Used by:
- `90_build_report.py`
- dashboard

### `baseflow_windows_used.csv`
Optional helper table.

Main role:
- records the exact biologically timed window values actually used in the selected model
- only written when the model is using a window predictor

Used by:
- dashboard

---

## 10) ML result tables (`results/tables/`)

`40_ml_predict.py` writes optional predictive outputs.

### `ml_predictions.parquet`
Fold-level or test-year prediction table.

Main role:
- stores observed vs predicted values for each target and evaluation split

Used by:
- `90_build_report.py`
- dashboard

### `ml_metrics.parquet`
Model performance summary table.

Main role:
- compares simple baselines and declared models under time-aware evaluation

Used by:
- `90_build_report.py`
- dashboard

### `ml_coefficients.parquet`
Coefficient/importance-style table for the fitted linear models.

Main role:
- helps interpret the direction and size of fitted terms in a cautious way

Used by:
- dashboard

---

## 11) Report outputs

`90_build_report.py` reads earlier result tables and writes:

- `reports/analysis_report.md`
- `reports/analysis_report.html`

It also writes report figures to `results/figures/`.

Main table inputs used by the report:
- `age_assignments`
- `age_mixture_summary`
- `mortality_Z`
- `catch_curve_sensitivity`
- `truncation_metrics`
- `annual_metrics_year_reach`
- `baseflow_models`
- `ml_metrics` (optional)
- `ml_predictions` (optional)

The report does **not** rebuild the analysis. It summarizes what earlier steps already produced.

---

## 12) Dashboard data sources

The dashboard reads pipeline outputs and selected context tables.

### Main result tables read by the dashboard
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
- `age_crosstab_class_vs_host`
- `age_crosstab_anchored_vs_host`
- `baseflow_windows_used`
- `ml_metrics`
- `ml_predictions`
- `ml_coefficients`
- `explore_status`
- `explore_events_by_year`
- `explore_fish_by_year`
- `explore_length_summary`
- `explore_baseflow_annual`

### Context tables also read by the dashboard
- `data/interim/sites`
- `data/interim/events`
- `data/interim/fish_catch`
- `data/processed/brown_trout_events`
- `data/processed/brown_trout_fish`

This matches the dashboard design goal: it reads pipeline-produced outputs and a small set of context tables for maps and simple site/event views.

---

## 13) Which tables matter most for the thesis questions

### For age structure and recruitment
Most important tables:
- `brown_trout_fish`
- `analysis_master`
- `age_assignments`
- `age_mixture_summary`
- `n_at_age_anchored`
- `n_at_age_host`

### For catch-curve mortality
Most important tables:
- `n_at_age`
- `n_at_age_host` or `n_at_age_anchored` depending on config
- `mortality_Z`
- `catch_curve_sensitivity`
- `truncation_metrics`

### For baseflow effects
Most important tables:
- `brown_trout_events`
- `baseflow_annual`
- `baseflow_windows`
- `annual_metrics_year_reach`
- `baseflow_models`

### For the optional ML step
Most important tables:
- `annual_metrics_year_reach`
- `ml_predictions`
- `ml_metrics`
- `ml_coefficients`

---

## 14) Practical reading guide

When reading the repo, use this order:

1. `data/raw/baxter_creek_data.xlsx`
2. `data/interim/` core tables
3. `data/processed/` analysis-ready tables
4. `results/tables/annual_metrics_year_reach.parquet`
5. the method-specific result tables:
   - age mixture
   - catch curve
   - baseflow
   - ML
6. `reports/analysis_report.html`
7. the dashboard

This is the simplest path for understanding how raw data becomes final results.
