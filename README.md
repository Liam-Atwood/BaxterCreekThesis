# Baxter Creek Brown Trout Thesis Project

This repository contains the analysis pipeline and dashboard for a thesis project on Brown Trout in Baxter Creek, with a focus on the Zion Line reach of the Millbrook Provincial Fishing and Recreation Area (MPFRA).

## Main questions

1. What is the impact of recreational angling on Brown Trout in the Zion Line reach?
2. Does baseflow have any effect on Brown Trout abundance or recruitment?

## What is in this repo?

- a **config-driven analysis pipeline** written in Python
- a **Snakemake workflow** to run the full pipeline in order
- a **Docker setup** for a simple, reproducible run
- a **Streamlit dashboard** for viewing the results

## Main folders

```text
Baxter-Creek/
├── baxter_dashboard.py
├── config/
│   └── config.yaml
├── data/
│   ├── raw/
│   ├── interim/
│   ├── processed/
│   └── reference/
├── reports/
├── results/
│   ├── figures/
│   ├── models/
│   └── tables/
├── scripts/
│   ├── analysis/
│   ├── build/
│   ├── ingest/
│   ├── report/
│   └── validate/
├── workflow/
│   └── Snakefile
├── Dockerfile
├── requirements.txt
└── requirements-docker.txt
```

## Quick start with Docker (recommended)

### 1) Build the image

Run this from the repo root:

```bash
docker build -t baxter-creek .
```

### 2) Start the dashboard

This starts a container that stays running and serves the dashboard:

```bash
docker run -d \
  --name baxter-dashboard \
  -p 8501:8501 \
  baxter-creek
```

Open the dashboard at:

```text
http://localhost:8501
```

### 3) Stop the dashboard later

```bash
docker stop baxter-dashboard
docker rm baxter-dashboard
```

## Rebuild after changes

If you change code, config, or raw input files, rebuild the image:

```bash
docker build --no-cache -t baxter-creek .
```

## Change the config and rerun the analysis

All settings are controlled from:

```text
config/config.yaml
```

Simple workflow:

1. Edit `config/config.yaml`
2. Rebuild the Docker image
3. Restart the dashboard container

The project is copied into the image; changes to code, config, or input files require rebuilding the image.

## Run without Docker

This is useful if you want to develop the pipeline or work directly in Python.

### 1) Create a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2) Install packages

For full local use (pipeline + dashboard):

```bash
pip install -r requirements-docker.txt
```

### 3) Run the pipeline locally

Dry-run:

```bash
snakemake -s workflow/Snakefile -n
```

Full run:

```bash
snakemake -s workflow/Snakefile -j1 --printshellcmds
```

### 4) Start the dashboard locally

```bash
streamlit run baxter_dashboard.py
```

## Run scripts one at a time

This is mainly for development and debugging.

```bash
python scripts/ingest/01_ingest_excel.py
python scripts/validate/02_validate_tables.py
python scripts/build/03_build_analysis_dataset.py
python scripts/analysis/00_explore_summaries.py
python scripts/analysis/10_age_mixture.py
python scripts/analysis/20_catch_curve.py
python scripts/analysis/30_baseflow_model.py
python scripts/analysis/40_ml_predict.py
python scripts/report/90_build_report.py
```

## What the pipeline does

1. Reads the raw Excel workbook
2. Builds normalized interim tables
3. Validates the data and creates an audit report
4. Builds processed Brown Trout and baseflow datasets
5. Creates exploratory summaries and figures
6. Estimates age structure from trout length data
7. Runs catch-curve mortality analysis when the data support it
8. Tests baseflow relationships with trout abundance / recruitment indices
9. Runs a small ML prediction step as an exploratory check
10. Builds a final analysis report

## Main outputs

### Data

- `data/interim/` - normalized tables from the raw workbook
- `data/processed/` - processed Brown Trout and baseflow datasets

### Results

- `results/tables/` - age, mortality, baseflow, and ML tables
- `results/figures/` - figures used in the dashboard and report
- `results/models/` - saved ML models

### Reports

- `reports/data_audit.html`
- `reports/analysis_report.html`
- `reports/analysis_report.md`
- `reports/logs/` - Snakemake logs

## Dashboard notes

The dashboard is **read-only**. It is meant to help users explore the outputs, not run the models inside the app.

Important interpretation rules used in the project:

- juvenile ages (age-0 and age-1) come from the anchored age workflow
- adult ages (age-2+) come from the host age key
- mortality results should be read together with feasibility and sensitivity outputs
- ML results are exploratory and should not be treated as causal evidence

## Important notes

- Do **not** edit files in `data/raw/`
- Change settings in `config/config.yaml`, not inside the scripts
- Some analyses are guarded; when the data do not support a method, the pipeline writes a skip / reason instead of forcing a result

## Author

Liam Atwood  
Trent University
