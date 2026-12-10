#!/usr/bin/env python3
"""Run a complete experiment without a server and save its data and visual replay."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path

from stage1 import csv_data
from simulation import Config, Simulation
from simulation.replay import export_replay

SCENARIOS = {
    "baseline": {},
    "spread": {"infection_probability": 0.85, "defense_probability": 0.01},
    "defense": {"infection_probability": 0.45, "defense_probability": 0.35},
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIOS, default="baseline")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path, default=Path("output"))
    args = parser.parse_args()
    try:
        simulation = Simulation(Config(seed=args.seed, **SCENARIOS[args.scenario]))
    except ValueError as error:
        parser.error(str(error))
    args.output.mkdir(parents=True, exist_ok=True)
    export_replay(simulation, args.output / "replay.html")
    (args.output / "population.csv").write_text(csv_data(simulation), encoding="utf-8")
    (args.output / "summary.json").write_text(json.dumps({
        "config": asdict(simulation.config), "status": simulation.status,
        "final": simulation.counts(),
    }, indent=2) + "\n", encoding="utf-8")
    print(f"Result: {simulation.status} at tick {simulation.tick}")
    print(json.dumps(simulation.counts()))
    print(f"Open {(args.output / 'replay.html').resolve()} to watch the recorded simulation.")


if __name__ == "__main__":
    main()
