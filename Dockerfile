# The supplied environment contains linux-64 (x86-64) builds.
# Build with --platform linux/amd64 when not using Compose.
FROM mambaorg/micromamba:2.10.0

COPY --chown=$MAMBA_USER:$MAMBA_USER mpds_cl_and_pipeline_env_linux.yml /tmp/environment.yml
RUN micromamba install --yes --name base --file /tmp/environment.yml && \
    micromamba clean --all --yes

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MPLCONFIGDIR=/tmp/matplotlib

WORKDIR /app
COPY --chown=$MAMBA_USER:$MAMBA_USER mpds_cl_and_pipeline/ /app/mpds_cl_and_pipeline/
COPY --chown=$MAMBA_USER:$MAMBA_USER docker/run_pipeline.py /app/docker/run_pipeline.py
COPY --chown=$MAMBA_USER:$MAMBA_USER tests/ /app/tests/

# Catch missing dependencies and binary incompatibilities while building.
ARG MAMBA_DOCKERFILE_ACTIVATE=1
RUN python -c "from rdkit import Chem; from openbabel import pybel; import pandas; from mpds_cl_and_pipeline.cl_pipeline_phase_1_to_9 import run_phase_1_to_9; assert Chem.MolFromSmiles('CCO') is not None"

# Retain the base image's entrypoint, which activates the conda environment.
CMD ["python", "/app/docker/run_pipeline.py"]
