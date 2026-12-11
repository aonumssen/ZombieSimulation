"""Compare worker counts without crowding the main simulation file."""

import csv
import json
import math
import os
import platform
import sys
from dataclasses import asdict
from pathlib import Path

from simulation import Config, fresh_seed, run_simulation


def benchmark(args):
    destination = Path(args.results)
    destination.mkdir(parents=True, exist_ok=True)
    records = []
    benchmark_seed = args.seed if args.seed is not None else fresh_seed()
    for population in args.sizes:
        side = math.ceil(math.sqrt(population*4))  # Keep density close to 0.25.
        for repeat in range(args.repeats):
            reference = None
            # Start with a different worker count each trial to make the timing fairer.
            order = args.worker_counts[repeat % len(args.worker_counts):] + args.worker_counts[:repeat % len(args.worker_counts)]
            for workers in order:
                zombies = max(1, population//20)
                settings = {key: getattr(args, key) for key in asdict(Config())
                            if getattr(args, key) is not None}
                settings.update(humans=population-zombies, zombies=zombies,
                                width=side, height=side, seed=benchmark_seed+repeat, workers=workers)
                config = Config(**settings)
                result = run_simulation(config, args.db, quiet=True)
                signature = (result["digest"], result["trace_digest"])
                if reference is None:
                    reference = signature
                if signature != reference:
                    raise AssertionError("Process counts produced different simulation results.")
                result.update(population=population, repeat=repeat+1, verified=True)
                records.append(result)
                # Save each finished trial in case a longer experiment is interrupted.
                with open(destination/"runs.csv", "w", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(records[0]))
                    writer.writeheader()
                    writer.writerows(records)
                print(f"{population:>7,} agents | trial {repeat+1} | {workers} process(es) | "
                      f"{result['wall_s']:.3f}s | identical outcomes", flush=True)
    metadata = dict(python=sys.version, platform=platform.platform(),
                    logical_cpus=os.cpu_count(), command=sys.argv,
                    ticks=args.ticks, repeats=args.repeats,
                    timing="Wall includes allocation, process startup/shutdown, simulation, SQLite writes and mapped-file cleanup; excludes CSV export and final run-metadata update.",
                    runs=records)
    (destination/"runs.json").write_text(json.dumps(metadata, indent=2)+"\n", encoding="utf-8")

