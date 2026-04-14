# Baxter Creek Project Overview

## Purpose

This repository contains the full analysis workflow for the Baxter Creek Brown Trout thesis project.

The project has two main goals:
- estimate what the monitoring data can say about angling effects on Brown Trout in the Zion Line reach of Baxter Creek in the MPFRA
- test whether annual baseflow is related to Brown Trout abundance or recruitment in the MPFRA

The repository is also designed to produce clear, reusable outputs for stakeholders through a reproducible pipeline and a read-only dashboard.

## Main research questions

1. What is the impact of recreational angling on Brown Trout in the Zion Line reach?
2. Does annual baseflow have any effect on Brown Trout abundance or recruitment?

## What this project produces

The pipeline is built to produce five main kinds of outputs:
- cleaned and normalized data tables
- analysis-ready Brown Trout and baseflow datasets
- age-structure outputs from length-frequency modelling
- mortality, baseflow, and optional ML results
- a final report and dashboard-ready tables/figures

## Main tools used

- **Python** for all scripts
- **Snakemake** to run the pipeline in order
- **Docker** for a reproducible end-to-end run
- **Streamlit** for the dashboard

## Repository structure

The working repository includes:

```text
Baxter-Creek-Working/
├── baxter_dashboard.py
├── config/
│   └── config.yaml
├── data/
│   ├── raw/
│   │   └── baxter_creek_data.xlsx
│   └── reference/
│       └── host_age_key.csv
├── scripts/
│   ├── ingest/
│   │   └── 01_ingest_excel.py
│   ├── validate/
│   │   └── 02_validate_tables.py
│   ├── build/
│   │   └── 03_build_analysis_dataset.py
│   ├── analysis/
│   │   ├── 00_explore_summaries.py
│   │   ├── 10_age_mixture.py
│   │   ├── 20_catch_curve.py
│   │   ├── 30_baseflow_model.py
│   │   └── 40_ml_predict.py
│   └── report/
│       └── 90_build_report.py
├── workflow/
│   └── Snakefile
├── Dockerfile
├── requirements.txt
└── requirements-docker.txt
```

During a run, the workflow also creates:
- `data/interim/`
- `data/processed/`
- `results/tables/`
- `results/figures/`
- `results/models/`
- `reports/`

## Main data sources

The project mainly uses two inputs:
- `data/raw/baxter_creek_data.xlsx` for field, fish, habitat, chemistry, and hydro data
- `data/reference/host_age_key.csv` for the host length-to-age reference used in age anchoring and adult age summaries

The raw Excel workbook contains these source sheets:
- definitions
- watersheds
- sites
- events
- fish_catch
- hydro_stations
- hydro_daily
- hydro_annual_extremes
- habitat_transect
- habitat_segment
- habitat_bank
- habitat_feature
- habitat_land
- chemistry
- species

## Core analysis logic

The project follows a simple pipeline:
1. read the raw workbook
2. normalize sheets into interim tables
3. validate the tables and write an audit report
4. build processed analysis datasets
5. generate standard exploratory summaries
6. infer age structure from length data
7. estimate mortality only where catch-curve guards are met
8. test baseflow relationships with annual fish metrics
9. run a small optional ML prediction step
10. build a final report and dashboard outputs

## Locked interpretation rules

These rules should stay consistent across the code, docs, report, and dashboard.

- **Juvenile ages (age-0 and age-1)** come from the mixture + anchoring workflow.
- **Older ages (age-2+)** come from the host age key, not from mixture outputs alone.
- **Mixture age classes above age-1** are not treated as strong biological ages unless the data clearly support that.
- **Catch-curve mortality** is only reported where the data meet the configured feasibility rules.
- **Baseflow analysis** is mainly interpreted through juvenile metrics because those are the most defensible age-based outputs.
- **ML results** are exploratory and predictive only. They are not causal evidence.

## Important design rules

The repository is built around a few fixed rules:
- raw files are read-only
- settings live in `config/config.yaml`
- scripts should write outputs instead of silently failing
- guarded methods should skip unsupported cases and record the reason
- the dashboard reads outputs only and does not run the models itself

## What this project does well

This workflow is designed to be:
- reproducible
- simple to rerun
- clear about what is supported by the data
- useful for both thesis writing and stakeholder communication

## Main limits to keep in mind

This project does **not** assume that every method will work in every year or group.

Important limits include:
- age separation from length data is strongest for juveniles, not older fish
- catch-curve feasibility is limited by age coverage and sample support
- baseflow inference is based on a short annual time series
- ML is included as a conservative signal-check, not a proof of mechanism

## In practice

A normal full run should produce:
- interim and processed datasets
- result tables and figures
- a data audit report
- an analysis report
- a dashboard that displays the saved outputs

This makes the project suitable for thesis reporting, method review, and stakeholder presentation.
