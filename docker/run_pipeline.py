"""Container launcher; existing pipeline functions are used without modification."""

import argparse
import os
from pathlib import Path


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def boolean(value):
    value = value.strip().lower()
    if value in {"true", "1", "yes"}:
        return True
    if value in {"false", "0", "no"}:
        return False
    raise argparse.ArgumentTypeError("must be true or false")


def main():
    parser = argparse.ArgumentParser(description="Run the MPDS compound library pipeline")
    parser.add_argument("--databases-dir", default=os.getenv("DATABASES_DIR", "/data/databases"))
    parser.add_argument("--ref-dir", default=os.getenv("REF_DIR", "/data/reference"))
    parser.add_argument("--output-dir", default=os.getenv("OUTPUT_DIR", "/data/output"))
    parser.add_argument("--num-workers", type=positive_int, default=os.getenv("NUM_WORKERS", "4"))
    phase_names = ["phase_1_to_5", "phase_6_to_9"] + ["phase_{}".format(i) for i in range(1, 6)]
    for name in phase_names:
        parser.add_argument("--" + name, type=boolean,
                            default=os.getenv(name.upper(), "true"),
                            metavar="true|false")
    args = parser.parse_args()
    phase_options = {name: getattr(args, name) for name in phase_names}
    databases = Path(args.databases_dir).resolve()
    reference = Path(args.ref_dir).resolve()
    output = Path(args.output_dir).resolve()
    if not databases.is_dir():
        parser.error("Database directory does not exist: {}".format(databases))
    if not any(path.is_dir() for path in databases.iterdir()):
        parser.error("Place each database in its own subdirectory of the database directory")
    if args.phase_6_to_9 and not reference.is_dir():
        parser.error("Reference directory does not exist: {}".format(reference))
    if output == databases or databases in output.parents or output in databases.parents:
        parser.error("Database and output directories must be separate and not nested")
    if output == reference or reference in output.parents or output in reference.parents:
        parser.error("Reference and output directories must be separate and not nested")
    output.mkdir(parents=True, exist_ok=True)
    # Legacy output names are relative; direct all of them into the output mount.
    os.chdir(output)

    from mpds_cl_and_pipeline.cl_pipeline_phase_1_to_9 import run_phase_1_to_9

    print("Databases: {}\nReference: {}\nOutput: {}\nPhases: {}\nWorkers: {}".format(
        databases, reference, output, phase_options, args.num_workers), flush=True)
    run_phase_1_to_9(
        databases_dir=str(databases),
        ref_dir=str(reference),
        num_workers=args.num_workers,
        **phase_options,
    )


if __name__ == "__main__":
    main()
