#!/usr/bin/env python3
"""Stage 3: automatic zombie simulation with parallel event processing.

Run: python3 stage3.py
Test: python3 stage3.py --test
Experiments: python3 stage3.py --benchmark --ticks 30
Explanation and proposal: python3 stage3.py --explain
Requires Python 3.10+ and only the standard library.

Design: divide agent IDs into batches. Workers read the same spatial grid,
plan movement, then wait before all positions change together. Rebuild the
grid and calculate encounters in parallel. Each human proposes at most once.
Shuffle proposals with a fixed seed and group them by zombie. Different
groups share no agents, so workers can resolve them independently. A defense
stops later encounters with that zombie. The parent commits accepted events
in their original priority order. Newly infected humans act next tick.
Separate processes, batching, snapshots, and barriers prevent update races.
Random streams depend on seed, tick, and agent ID, so worker counts produce
the same results. The one-process reference resolves all proposals directly.
Grid searches examine local opponents, although dense clusters can be costly.
Copying snapshots, barriers, and serial commits limit speedup.
Reference: https://docs.python.org/3/library/concurrent.futures.html

Formal proposal: parallel computing and mathematical modeling.
Problem: determine when parallel event processing saves time without changing
outcomes, and study how defense probability affects survival in this model.
Hypothesis: larger populations benefit more from multiple processes.
Week 1: test conflict handling, boundaries, and serial/parallel equivalence.
Week 2: run 1,000/10,000/50,000 agents for 30 ticks with 1/2/4 processes and
seeds 42-44. Rotate process order, keep 5% initial zombies and area about 4*N,
and compare median wall time, speedup, and final-state/event-trace hashes.
Week 3 (future work): repeat at densities 1 and 4 agents per cell, then test
defense .10/.25/.50 at infection .55, 10,000 agents, and 100 ticks with 20
paired seeds. Keep movement and starting populations fixed. Report means,
standard deviations, paired bootstrap 95% intervals for survivor differences,
and containment frequency; report unfinished containment times separately.
Success means identical states/traces across process counts, conserved total
population, and reproducible measurements. Submit code, test output, and raw
experiment records. This fictional model is not a real outbreak forecast.

Recorded results for this simplified version:
27 runs of 30 ticks on macOS 26.1 arm64, Python 3.15.0, 8 logical CPUs.
Median seconds (1, 2, 4 processes) and four-process speedup:
 1,000 agents:  0.365,  0.311, 0.236; 1.54x
10,000 agents:  4.196,  2.406, 1.513; 2.77x
50,000 agents: 24.810, 13.522, 8.729; 2.84x
All final-state and population/event-trace hashes matched across process
counts for every seed/population pair. Four processes were fastest here;
other machines and densities may differ. The benchmark writes all raw
trials, settings, hashes, and timings to stage3_results/runs.json.
"""

import argparse
import hashlib
import json
import math
import multiprocessing as mp
import os
import platform
import random
import statistics
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from time import perf_counter

HUMAN, ZOMBIE, REMOVED = 0, 1, 2
NAMES = ("human", "zombie", "removed")
MOVES = [(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1)]
CELL = 7  # Largest detection range. Each agent is an (x, y, kind) tuple.


@dataclass(frozen=True)
class Config:
    humans: int = 9500
    zombies: int = 500
    ticks: int = 100
    width: int = 200
    height: int = 200
    infection: float = 0.55
    defense: float = 0.10
    seed: int = 42
    workers: int = min(4, os.cpu_count() or 1)

    def validate(self):
        if min(self.humans, self.zombies) < 0 or self.humans + self.zombies < 1:
            raise ValueError("Choose at least one agent and no negative populations.")
        if min(self.ticks, self.width, self.height, self.workers) < 1:
            raise ValueError("Ticks, dimensions, and workers must be positive.")
        if not 0 <= self.infection <= 1 or not 0 <= self.defense <= 1:
            raise ValueError("Infection and defense must be between 0 and 1.")


def build_grid(agents):
    grid = {}
    for i, (x, y, kind) in enumerate(agents):
        if kind != REMOVED:
            grid.setdefault((x // CELL, y // CELL), []).append(i)
    return grid


def nearby(agents, grid, i, radius, enemy):
    x, y, _ = agents[i]
    for cy in range((y-radius)//CELL, (y+radius)//CELL + 1):
        for cx in range((x-radius)//CELL, (x+radius)//CELL + 1):
            for j in grid.get((cx, cy), ()):
                ex, ey, kind = agents[j]
                if kind == enemy and abs(ex-x) <= radius and abs(ey-y) <= radius:
                    yield j


def move_batch(job):
    """Find nearby opponents and calculate this batch's next positions."""
    agents, grid, span, c, tick = job
    moved = []
    for i in range(*span):
        x, y, kind = agents[i]
        if kind != REMOVED:
            radius = 4 if kind == HUMAN else 7
            target = min(nearby(agents, grid, i, radius, 1-kind), default=-1,
                         key=lambda j: ((agents[j][0]-x)**2 + (agents[j][1]-y)**2, j))
            rng = random.Random(c.seed + 2*(tick*len(agents)+i))
            if target != -1 and rng.random() < 0.80:
                tx, ty, _ = agents[target]
                direction = -1 if kind == HUMAN else 1
                x += direction * ((tx > x) - (tx < x))
                y += direction * ((ty > y) - (ty < y))
            else:
                dx, dy = rng.choice(MOVES)
                x, y = x+dx, y+dy
        moved.append((max(0, min(c.width-1, x)), max(0, min(c.height-1, y)), kind))
    return moved


def encounter_batch(job):
    """Propose encounters using the same unchanged population snapshot."""
    agents, grid, span, c, tick = job
    proposals = []
    for human in range(*span):
        if agents[human][2] != HUMAN:
            continue
        contacts = sorted(nearby(agents, grid, human, 1, ZOMBIE))
        if contacts:
            rng = random.Random(c.seed + 2*(tick*len(agents)+human) + 1)
            zombie = rng.choice(contacts)
            if rng.random() < c.defense:
                proposals.append((human, zombie, "defense"))
            elif rng.random() < c.infection:
                proposals.append((human, zombie, "infection"))
    return proposals


def resolve_group_batch(groups):
    """Groups have disjoint agents; stop a group's zombie at its first defense."""
    accepted = []
    for group in groups:
        for ranked_event in group:
            accepted.append(ranked_event)
            if ranked_event[3] == "defense":
                break
    return accepted


def resolve_events(agents, proposals, seed, tick, pool=None, workers=1):
    # Canonical order makes random priority independent of batch completion.
    proposals = sorted(proposals)
    random.Random(seed + tick).shuffle(proposals)
    if pool:
        groups = {}
        for priority, (human, zombie, kind) in enumerate(proposals):
            groups.setdefault(zombie, []).append((priority, human, zombie, kind))
        batches = [[] for _ in range(workers)]
        for i, zombie in enumerate(sorted(groups)):
            batches[i % workers].append(groups[zombie])
        accepted = sorted(item for batch in pool.map(resolve_group_batch, batches)
                          for item in batch)
        proposals = [(human, zombie, kind) for _, human, zombie, kind in accepted]
    events = []
    for human, zombie, kind in proposals:
        if agents[human][2] == HUMAN and agents[zombie][2] == ZOMBIE:
            actor, target = (human, zombie) if kind == "defense" else (zombie, human)
            x, y, _ = agents[target]
            agents[target] = (x, y, REMOVED if kind == "defense" else ZOMBIE)
            events.append((tick, kind, actor, target))
    return events


def calculate(function, agents, spans, config, tick, pool):
    grid = build_grid(agents)
    jobs = [(agents, grid, span, config, tick) for span in spans]
    batches = pool.map(function, jobs) if pool else map(function, jobs)
    return [item for batch in batches for item in batch]


def counts(agents):
    totals = Counter(kind for _, _, kind in agents)
    return tuple(totals[k] for k in (HUMAN, ZOMBIE, REMOVED))


def outcome(population, tick, limit):
    if population[0] == 0:
        return "Overrun"
    if population[1] == 0:
        return "Contained"
    return "Time limit" if tick >= limit else "Running"


def checksum(data):
    return hashlib.sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()


def run_simulation(config, quiet=False):
    config.validate()
    started = perf_counter()
    rng = random.Random(config.seed)
    agents = [(rng.randrange(config.width), rng.randrange(config.height),
               HUMAN if i < config.humans else ZOMBIE)
              for i in range(config.humans + config.zombies)]
    chunk = math.ceil(len(agents) / config.workers)
    spans = [(i, min(i + chunk, len(agents))) for i in range(0, len(agents), chunk)]
    history, event_log = [(0, *counts(agents))], []
    tick = 0
    executor = (ProcessPoolExecutor(config.workers, mp_context=mp.get_context("spawn"))
                if config.workers > 1 else nullcontext())
    with executor as pool:
        while outcome(history[-1][1:], tick, config.ticks) == "Running":
            tick += 1
            agents = calculate(move_batch, agents, spans, config, tick, pool)
            proposals = calculate(encounter_batch, agents, spans, config, tick, pool)
            event_log.extend(resolve_events(agents, proposals, config.seed, tick, pool, config.workers))
            history.append((tick, *counts(agents)))
            if not quiet and (tick % 10 == 0 or tick == config.ticks):
                print(f"Tick {tick}: humans={history[-1][1]}, zombies={history[-1][2]}, removed={history[-1][3]}")
    result = dict(**asdict(config), end_tick=tick, human=history[-1][1],
                  zombie=history[-1][2], removed=history[-1][3],
                  status=outcome(history[-1][1:], tick, config.ticks),
                  event_count=len(event_log), digest=checksum(agents),
                  trace_digest=checksum([history, event_log]), wall_s=perf_counter() - started)
    if not quiet:
        print(f"{result['status']} after {tick} ticks in {result['wall_s']:.3f}s.")
        print(f"Final: {result['human']} humans, {result['zombie']} zombies, {result['removed']} removed.")
    return result


def benchmark(config):
    records = []
    destination = Path("stage3_results/runs.json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    report = dict(python=sys.version, platform=platform.platform(), logical_cpus=os.cpu_count(),
                  timing="Wall time includes initialization, worker startup/shutdown, simulation, and hashing; excludes JSON export.",
                  runs=records)
    for population in (1000, 10000, 50000):
        side = math.ceil(math.sqrt(population * 4))
        for trial in range(3):
            reference = None
            order = [1, 2, 4]
            order = order[trial:] + order[:trial]
            for workers in order:
                c = replace(config, humans=population * 19 // 20, zombies=population // 20,
                            width=side, height=side, workers=workers, seed=config.seed + trial)
                result = run_simulation(c, quiet=True)
                signature = (result["digest"], result["trace_digest"])
                if reference is not None and signature != reference:
                    raise AssertionError("Serial and parallel results differ.")
                reference = signature
                records.append(result)
                destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
                print(f"{population:,} agents | trial {trial + 1} | {workers} process(es) | {result['wall_s']:.3f}s | matching results", flush=True)
        times = [statistics.median(r["wall_s"] for r in records
                 if r["humans"] + r["zombies"] == population and r["workers"] == w) for w in (1, 2, 4)]
        print(f"Median seconds: {times[0]:.3f}, {times[1]:.3f}, {times[2]:.3f}; four-process speedup: {times[0]/times[2]:.2f}x", flush=True)
    print(f"All 27 runs matched. Raw results saved to {destination}.")


def run_checks():
    agents = [(6, 7, HUMAN), (7, 7, ZOMBIE), (7, 7, REMOVED)]
    assert list(nearby(agents, build_grid(agents), 0, 1, ZOMBIE)) == [1]
    moved = move_batch((agents, build_grid(agents), (0, 3), Config(width=8, height=8), 1))
    assert moved[-1] == agents[-1] and all(0 <= x < 8 and 0 <= y < 8 for x, y, _ in moved)
    with ProcessPoolExecutor(4, mp_context=mp.get_context("spawn")) as pool:
        for seed in range(5):
            rng = random.Random(seed)
            original = [(0, 0, HUMAN)] * 80 + [(0, 0, ZOMBIE)] * 5
            proposals = [(h, rng.randrange(80, 85), rng.choice(("defense", "infection"))) for h in range(80)]
            serial, parallel = original.copy(), original.copy()
            expected = resolve_events(serial, proposals, seed, 1)
            rng.shuffle(proposals)
            actual = resolve_events(parallel, proposals, seed, 1, pool, 4)
            assert (serial, expected) == (parallel, actual)
    for seed in (7, 42, 99):
        c = Config(humans=180, zombies=20, ticks=15, width=28, height=28, seed=seed, workers=1)
        reference = run_simulation(c, quiet=True)
        for workers in (2, 4):
            result = run_simulation(replace(c, workers=workers), quiet=True)
            assert (result["digest"], result["trace_digest"]) == (reference["digest"], reference["trace_digest"])
            assert result["human"] + result["zombie"] + result["removed"] == 200
    for defense, infection, expected in ((1, 1, (2, 0, 1)), (0, 1, (0, 3, 0)), (0, 0, (2, 1, 0))):
        result = run_simulation(Config(2, 1, ticks=2, width=1, height=1,
                                      defense=defense, infection=infection), quiet=True)
        assert tuple(result[k] for k in NAMES) == expected
    for humans, zombies, status in ((0, 5, "Overrun"), (5, 0, "Contained")):
        result = run_simulation(Config(humans, zombies), quiet=True)
        assert (result["end_tick"], result["status"]) == (0, status)
    print("Tests passed: boundaries, movement, conflicts, probabilities, population conservation, stopping, and 1/2/4-process equivalence.")


def main():
    parser = argparse.ArgumentParser(description="Stage 3: parallel zombie simulation.")
    for name, value in asdict(Config()).items():
        parser.add_argument("--" + name, type=type(value), default=value)
    for flag in ("test", "benchmark", "explain"):
        parser.add_argument("--" + flag, action="store_true")
    args = parser.parse_args()
    try:
        config = Config(**{name: getattr(args, name) for name in asdict(Config())})
        config.validate()
        if args.explain:
            print(__doc__)
        elif args.test:
            run_checks()
        elif args.benchmark:
            benchmark(config)
        else:
            run_simulation(config)
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    mp.freeze_support()
    main()
