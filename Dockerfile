# Purpose:
#   Build one simple, reproducible runtime for the Baxter Creek project.
#
# What this image does:
#   - creates a clean Python environment
#   - runs the Snakemake pipeline during the image build
#   - starts the Streamlit dashboard when the container runs
#
# Important:
#   This is a built dashboard runtime, not a live development container.
#   Analysis outputs are created at build time and then read by the dashboard.

FROM python:3.12-slim

# Set the main project folder inside the container.
WORKDIR /project

# Set runtime options used by Python, matplotlib, and Streamlit.
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV MPLBACKEND=Agg
ENV STREAMLIT_SERVER_HEADLESS=true
ENV STREAMLIT_BROWSER_GATHER_USAGE_STATS=false

# Install the small system package needed by the project runtime.
RUN apt-get update \
    && apt-get install -y --no-install-recommends bash \
    && rm -rf /var/lib/apt/lists/*

# Copy dependency lists first so package installation can be cached.
COPY requirements.txt requirements-docker.txt /tmp/

# Install the Python packages needed for the pipeline and dashboard.
RUN python -m pip install --upgrade pip \
    && pip install -r /tmp/requirements-docker.txt

# Copy the full project into the image.
COPY . /project

# Run the full pipeline during the image build.
# This writes the analysis outputs into the image before the container starts.
RUN snakemake -s workflow/Snakefile -j1 --printshellcmds

# Expose the Streamlit dashboard port.
EXPOSE 8501

# Start the read-only dashboard.
# The dashboard reads outputs that were already built into the image.
CMD ["streamlit", "run", "baxter_dashboard.py", "--server.address=0.0.0.0", "--server.port=8501"]
