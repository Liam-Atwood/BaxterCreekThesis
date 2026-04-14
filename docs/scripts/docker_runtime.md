# Docker Runtime

## Purpose

This document explains what the Docker setup does and how the project runs inside the container.

Use this file when you want to understand:
- what the `Dockerfile` builds
- how the pipeline runs in the image
- how the dashboard starts
- when you need to rebuild the image

## What this setup is responsible for

The Docker setup gives the project one simple, reproducible runtime.

It does three main things:
- creates a clean Python environment
- builds the analysis outputs inside the image
- starts the Streamlit dashboard when the container runs

This means the container is mainly a **built dashboard runtime**, not a development environment.

## Main files

### `Dockerfile`
Defines the image build steps and the default container command.

### `requirements.txt`
Lists the core Python packages used by the analysis scripts.

### `requirements-docker.txt`
Adds the extra packages needed for the full Docker run, including:
- Snakemake
- Streamlit
- dashboard UI packages

### `.dockerignore`
Keeps unnecessary local files out of the Docker build context.

Important exclusions include:
- virtual environments
- editor / Git files
- local output folders such as `data/interim/`, `data/processed/`, `results/`, and `reports/`

## How the image is built

The `Dockerfile` follows this flow:

1. Start from `python:3.12-slim`
2. Set `/project` as the working directory
3. Set a few environment variables for Python, matplotlib, and Streamlit
4. Install `bash`
5. Copy in the requirements files
6. Install Python packages from `requirements-docker.txt`
7. Copy the project into the image
8. Run the Snakemake pipeline inside the image build
9. Expose port `8501`
10. Set the container command to run the dashboard

## Environment settings used in the image

The `Dockerfile` sets these environment variables:

| Variable | Use |
|---|---|
| `PYTHONDONTWRITEBYTECODE=1` | Avoids writing `.pyc` files. |
| `PYTHONUNBUFFERED=1` | Makes logs print immediately. |
| `MPLBACKEND=Agg` | Lets matplotlib save figures without a display. |
| `STREAMLIT_SERVER_HEADLESS=true` | Runs Streamlit in headless server mode. |
| `STREAMLIT_BROWSER_GATHER_USAGE_STATS=false` | Disables Streamlit usage-stat collection. |

## How the pipeline runs in Docker

The pipeline is run during the **image build**, not after the container starts.

This line in the `Dockerfile` does the full run:

```bash
RUN snakemake -s workflow/Snakefile -j1 --printshellcmds
```

So the image already contains the generated pipeline outputs by the time the build finishes.

## How the dashboard runs in Docker

When the container starts, it does **not** rerun the analysis.

It runs this command instead:

```bash
streamlit run baxter_dashboard.py --server.address=0.0.0.0 --server.port=8501
```

The dashboard then reads the outputs that were already built into the image.

## What happens when you rebuild

Because the project files are copied into the image and the pipeline is run during build:
- changing code requires a rebuild
- changing `config/config.yaml` requires a rebuild
- changing raw input files requires a rebuild

The README reflects this intended workflow:
1. edit the project files
2. rebuild the image
3. start a new container

## Basic user workflow

### Build the image

```bash
docker build -t baxter-creek .
```

### Start the dashboard

```bash
docker run -d \
  --name baxter-dashboard \
  -p 8501:8501 \
  baxter-creek
```

### Stop and remove the container

```bash
docker stop baxter-dashboard
docker rm baxter-dashboard
```

### Rebuild after changes

```bash
docker build --no-cache -t baxter-creek .
```

## Important runtime behavior

### Outputs are built into the image
The current setup does not mount local output folders into the container.

Instead, the image is built from raw inputs plus code/config, and the pipeline writes fresh outputs inside the image.

### The dashboard is read-only
The dashboard reads existing outputs. It is not the part that runs the pipeline in Docker.

### Local output folders are ignored during build
`.dockerignore` excludes local `results/`, `reports/`, and processed/interim folders.

This helps make the image build from the project source and raw data, rather than from old local outputs.
