# Baxter Creek Pipeline Architecture

## Purpose

This document explains how the Baxter Creek workflow is organized, how data move through the pipeline, and why each step exists.

The pipeline is designed to be:
- reproducible
- easy to rerun
- clear about dependencies
- conservative when the data do not support a method

## High-level flow

```text
Raw workbook + reference files
        ↓
01_ingest_excel.py
        ↓
Interim tables
        ↓
02_validate_tables.py
        ↓
Data audit report
        ↓
03_build_analysis_dataset.py
        ↓
Processed analysis datasets
        ↓
00_explore_summaries.py
10_age_mixture.py
20_catch_curve.py
30_baseflow_model.py
40_ml_predict.py
        ↓
90_build_report.py
        ↓
Final report + dashboard outputs
```

## Main architecture rules

The whole workflow follows a few simple rules:
- **config-first**: scripts read settings from `config/config.yaml`
- **raw-data safe**: files in `data/raw/` are not edited
- **step-by-step outputs**: each stage writes files for the next stage
- **guarded analysis**: unsupported groups are skipped with a reason
- **read-only dashboard**: the dashboard displays saved outputs only

## Repository layout

### Core source files

```text
config/config.yaml           main project settings
workflow/Snakefile           workflow order and file dependencies
Dockerfile                   reproducible runtime and build
baxter_dashboard.py          read-only stakeholder dashboard
```

### Pipeline scripts

```text
scripts/ingest/01_ingest_excel.py
scripts/validate/02_validate_tables.py
scripts/build/03_build_analysis_dataset.py
scripts/analysis/00_explore_summaries.py
scripts/analysis/10_age_mixture.py
scripts/analysis/20_catch_curve.py
scripts/analysis/30_baseflow_model.py
scripts/analysis/40_ml_predict.py
scripts/report/90_build_report.py
```

### Data and outputs

```text
data/raw/                    original inputs
 data/reference/             fixed reference files
 data/interim/               normalized workbook tables
 data/processed/             analysis-ready datasets
 results/tables/             main result tables
 results/figures/            figures for report/dashboard
 results/models/             saved ML models
 reports/                    audit report, final report, logs
```

## Step-by-step pipeline

## 1. Ingest raw workbook

**Script:** `scripts/ingest/01_ingest_excel.py`

**Role:**
- reads the raw Excel workbook
- standardizes sheet and column names
- applies light dtype cleaning
- writes one interim Parquet table per sheet
- writes an ingest manifest

**Main output:**
- `data/interim/*.parquet`
- `data/interim/ingest_manifest.csv`

**Why this step exists:**
It turns one complex workbook into stable tables that later scripts can read consistently.

## 2. Validate interim tables

**Script:** `scripts/validate/02_validate_tables.py`

**Role:**
- checks required columns
- checks basic key relationships
- checks simple plausibility limits from config
- writes an audit report

**Main output:**
- `reports/data_audit.html`

**Why this step exists:**
It catches obvious data problems before the analysis scripts run.

## 3. Build processed analysis datasets

**Script:** `scripts/build/03_build_analysis_dataset.py`

**Role:**
- filters the project to the target species and analysis years
- builds Brown Trout fish and event tables
- builds annual baseflow summaries
- builds configured pre-emergence window metrics
- creates one analysis-ready master dataset

**Main output:**
- `data/processed/brown_trout_fish.parquet`
- `data/processed/brown_trout_events.parquet`
- `data/processed/baseflow_annual.parquet`
- `data/processed/baseflow_windows.parquet`
- `data/processed/analysis_master.parquet`

**Why this step exists:**
It creates the clean, analysis-ready tables used by the main modelling scripts.

## 4. Generate exploratory summaries

**Script:** `scripts/analysis/00_explore_summaries.py`

**Role:**
- builds simple yearly summaries
- creates standard plots for events, fish counts, lengths, and baseflow

**Main output:**
- exploratory tables in `results/tables/`
- exploratory figures in `results/figures/`

**Why this step exists:**
It provides quick context and visual checks before or alongside the main analyses.

## 5. Estimate age structure

**Script:** `scripts/analysis/10_age_mixture.py`

**Role:**
- fits mixture models to Brown Trout lengths
- chooses the number of components by BIC
- anchors components to the host age key when allowed
- writes fish-level and grouped age outputs
- records weak or low-confidence cases

**Main output:**
- `results/tables/age_assignments.parquet`
- `results/tables/age_mixture_summary.parquet`
- `results/tables/n_at_age.parquet`
- `results/tables/n_at_age_anchored.parquet`
- `results/tables/n_at_age_host.parquet`
- other mixture diagnostic tables and figures

**Why this step exists:**
It provides the project’s main age-structure information from length-frequency data.

## 6. Estimate mortality where feasible

**Script:** `scripts/analysis/20_catch_curve.py`

**Role:**
- builds catch curves from numbers-at-age
- estimates total mortality `Z`
- applies strict feasibility rules before fitting
- writes sensitivity outputs for alternative age windows
- computes fishing mortality `F = Z - M` across an `M` sensitivity grid

**Main output:**
- `results/tables/mortality_Z.parquet`
- `results/tables/catch_curve_sensitivity.parquet`
- `results/tables/truncation_metrics.parquet`
- `results/tables/fishing_mortality_F_sensitivity.csv`

**Why this step exists:**
It supports the angling question, but only in groups where the age data are strong enough for a defensible catch curve.

## 7. Build annual metrics and test baseflow relationships

**Script:** `scripts/analysis/30_baseflow_model.py`

**Role:**
- builds the core year × reach annual metrics table
- combines juvenile counts, adult host-age counts, effort, and baseflow
- selects the configured baseflow predictor
- fits simple regression models for juvenile response variables
- writes model summaries and scatter plots

**Main output:**
- `results/tables/annual_metrics_year_reach.parquet`
- `results/tables/baseflow_models.csv`
- `results/tables/baseflow_windows_used.csv` when window predictors are used
- `results/figures/baseflow_scatter_age0.png`
- `results/figures/baseflow_scatter_age1.png`

**Why this step exists:**
It is the main analysis step for the baseflow research question.

## 8. Run optional ML prediction

**Script:** `scripts/analysis/40_ml_predict.py`

**Role:**
- reads the annual metrics table
- builds a small feature set from baseflow and effort
- evaluates simple models with time-aware splits
- saves predictions, metrics, coefficients, and model files

**Main output:**
- `results/tables/ml_predictions.parquet`
- `results/tables/ml_metrics.parquet`
- `results/tables/ml_coefficients.parquet`
- `results/models/*.joblib`
- ML comparison figures

**Why this step exists:**
It adds a conservative forecasting-style check, not a causal analysis.

## 9. Build final report

**Script:** `scripts/report/90_build_report.py`

**Role:**
- reads outputs from earlier analysis steps
- creates summary text, tables, and supporting figures
- writes the final markdown and HTML report

**Main output:**
- `reports/analysis_report.md`
- `reports/analysis_report.html`
- selected report figures

**Why this step exists:**
It creates one simple reporting layer without re-running the analysis logic.

## Workflow control with Snakemake

The file `workflow/Snakefile` is the pipeline controller.

It defines:
- the order of the steps
- which outputs each rule must create
- which files each rule depends on
- whether ML outputs are included in the final target set
- where log files are written

In practice, this means:
- steps run in the correct order
- later steps wait for earlier outputs
- missing outputs cause the rule to rerun
- the full pipeline can be rebuilt from the repo state and raw inputs

## Runtime with Docker

The `Dockerfile` creates a reproducible environment for the whole project.

It does four main things:
1. installs Python and required packages
2. copies the repository into the image
3. runs Snakemake during the image build to generate outputs
4. starts the Streamlit dashboard when the container launches

This means the dashboard container is built with the analysis outputs already included.

## Config as the single control point

Most project behavior is controlled from `config/config.yaml`.

Important config sections include:
- `project`
- `sites`
- `paths`
- `validation`
- `age_mixture`
- `catch_curve`
- `natural_mortality_M`
- `baseflow`
- `baseflow_model`
- `ml`
- `report`

This keeps the scripts simpler and makes reruns easier to manage.

## How the dashboard fits in

`baxter_dashboard.py` is outside the Snakemake rule list, but it is part of the full architecture.

It reads saved outputs from:
- `results/tables/`
- `results/figures/`
- `reports/`
- selected processed/interim tables when needed

It does **not** rerun analysis scripts or change project settings.

## Final interpretation path

The architecture is not just technical. It also supports the final thesis logic:
- exploratory summaries give context
- age mixture provides juvenile age information
- host-age summaries support adult structure and mortality work
- catch curves are guarded and limited to supported cases
- baseflow modelling focuses on the strongest annual juvenile metrics
- ML stays optional and exploratory
- the report and dashboard present saved results in a simple form

## In one sentence

The Baxter Creek pipeline is a config-driven, guarded workflow that turns one raw workbook into validated datasets, analysis outputs, a final report, and a stakeholder-facing dashboard.
