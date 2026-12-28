# Running the Linux pipeline on Windows

Use Docker Desktop with its WSL 2 backend and Linux containers. Run the commands
below from the directory containing Dockerfile and docker-compose.yml. No host
conda environment is needed. The supplied environment has linux-64 build pins,
so Compose explicitly targets linux/amd64.

## Configure data paths

Copy the template in PowerShell:

```powershell
Copy-Item .env.example .env
```

Edit .env to point to existing Windows directories, using forward slashes:

```dotenv
DATABASES_HOST_DIR=C:/MPDS/databases
REFERENCE_HOST_DIR=C:/MPDS/reference
OUTPUT_HOST_DIR=C:/MPDS/output
NUM_WORKERS=4
PHASE_1_TO_5=true
PHASE_6_TO_9=true
```

Create these directories before running. The database directory must contain one
subdirectory per database, with its CSV, SDF, ZIP, etc. inside that subdirectory.
Keep database, reference, and output directories separate. Paths with spaces can
be quoted as a complete value, e.g. DATABASES_HOST_DIR="C:/My Data/databases".

The database mount is writable because the existing pipeline decompresses into
it and preprocesses SDF files in place. Use working copies of your source data.
The reference mount is read-only. Results and extracted tables persist in the
output directory after the container exits.

An empty reference directory can be used for an initial library build; supply
the existing reference files when comparing against a previous library.
Set PHASE_6_TO_9=false to run extraction and deduplication only; Compose still
requires the reference directory to exist. Full execution includes phase 9,
which downloads cluster information from the URL configured in the existing
pipeline and requires network access to that site.

## Build and run

```powershell
docker compose config
docker compose build
docker compose run --rm pipeline
```

The build installs the existing mpds_cl_and_pipeline_env_linux.yml into the
image's base conda environment. It does not change that file. A build-time import
check covers RDKit, Open Babel, pandas, and the full pipeline entry point.
The environment includes historical package builds and some unpinned pip
dependencies; successful rebuilding depends on those packages remaining
available and compatible. The original environment specification is preserved;
unpinned dependencies may resolve differently when the image is built.

For extraction only without changing .env:

```powershell
docker compose run --rm pipeline python /app/docker/run_pipeline.py --phase_6_to_9 false
```

To see launcher arguments:

Phase controls match the function: `--phase_1_to_5`, `--phase_6_to_9`, and
`--phase_1` through `--phase_5`, each followed by `true` or `false`.
All default to true, matching the function defaults. Command-line values override
the corresponding uppercase environment variables. `--phases` is no longer used.
For only phases 2 and 3, leave their flags enabled and run:

```powershell
docker compose run --rm pipeline python /app/docker/run_pipeline.py --phase_1 false --phase_4 false --phase_5 false --phase_6_to_9 false
```

Skipped phases must already have produced the required intermediate files.
The group flag `phase_1_to_5=false` disables phases 1–5 regardless of their
individual flags, just as in the Python function. Phases 6–9 remain grouped.

```powershell
docker compose run --rm pipeline python /app/docker/run_pipeline.py --help
```

Increase NUM_WORKERS only within the CPU and memory allocated to Docker Desktop.
On Linux, make mounted directories writable by the image's default mambauser
(UID 57439), or set an appropriate runtime user through a local Compose override.

## Build on Linux and transfer to Windows

```bash
docker compose build
docker save -o mpds-cl-pipeline.tar mpds-cl-pipeline:local
```

Copy the archive, docker-compose.yml, and .env.example to Windows. Configure .env
there, then run:

```powershell
docker load -i mpds-cl-pipeline.tar
docker compose run --rm --no-build pipeline
```

The transferred image must be Linux amd64, matching the platform in Compose.
The image contains code and dependencies; input data and model weights are not
included. Optional AI ID selection can be configured through MODEL_* variables;
see [the resolver instructions](mpds_cl_and_pipeline/id_resolver/README.md).
The model service itself is not included in Compose.
