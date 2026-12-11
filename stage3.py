#!/usr/bin/env python3
"""Stage 3: parallel event processing for the Zombie Simulation.

Run:        python3 stage3.py
Test:       python3 stage3.py --test
Experiment: python3 stage3.py --benchmark --ticks 30
Read this explanation and proposal: python3 stage3.py --explain
Python 3.10+; standard library only. All agents act automatically.

DESIGN AND ALGORITHM
Stage 3 keeps Stage 2's movement, infection, defense, and SQLite records.
It adds parallel resolution of independent encounter groups, phase timings,
and tests against a sequential reference. A tick has three barriers:
1. Build a spatial grid from the current population. Divide agent IDs into
   batches. Workers read that snapshot and calculate destinations. Collect
   every result before replacing the positions together (first barrier).
2. Rebuild the grid. Workers propose at most one encounter per human using
   the new positions and unchanged types (second barrier). A human defends
   with probability defense; otherwise infection succeeds with probability
   infection. Removed zombies cannot act; new zombies act next tick.
3. Sort proposals by human ID and shuffle with seed + tick to set priority.
   Group proposals by their original zombie. All encounters with one zombie
   must stay together: an earlier defense cancels later encounters with it.
   Distribute whole groups across worker batches. Each worker processes its
   groups in priority order and returns accepted events (third barrier).
4. The parent orders accepted events by their original priority, commits
   their changes, and saves population counts and accepted events to SQLite.

Why the grouping is safe: each proposing human belongs to exactly one
zombie group. At the encounter snapshot, humans and zombies are disjoint
sets. Therefore different groups share no agent whose state they can change
or depend on. Their updates commute. Only the parent mutates live state and
writes SQLite, so no locks or concurrent database writes are needed. Within
a group, the first successful defense removes the zombie; preceding infection
events still count. Keeping the original priority also preserves log order.
The one-process baseline instead resolves the shuffled list directly, making
the parallel grouping testable against a different, simple algorithm.

Parallelism techniques: process-based data parallelism, task batching,
snapshot isolation, barrier synchronization, and conflict partitioning.
ProcessPoolExecutor uses separate Python processes for CPU work. The pool
is reused across ticks; explicit spawn and the main guard support macOS and
Windows. Each agent's random stream depends on seed, tick, and agent ID,
never on task scheduling. Grid searches include neighboring cells so agents
can interact across batch and grid boundaries. One process means no pool.
Reference: https://docs.python.org/3/library/concurrent.futures.html

Cost and limits: at bounded local density, grid building and planning take
roughly O(N + K), where K is the number of nearby candidates examined.
Ordering E proposals takes O(E log E); group resolution visits O(E) events.
Dense clusters can make K quadratic. Each planning task receives the whole
snapshot and grid, costing about O(P*N) copying per phase for P workers.
Barriers, serial commits, database writes, and process startup limit speedup.
One heavily contested zombie cannot be split among workers. Parallel work
may be slower; timing results must decide, not the number of processes.

EXPERIMENT METHOD
The default benchmark uses 1,000, 10,000, and 50,000 agents, 30 ticks when
invoked as above, and 1, 2, and 4 processes, with three seeds (42, 43, 44).
World area is approximately 4*N cells to hold initial density near constant;
5% start as zombies. Worker order rotates each trial. Matching seeds use
identical initial states and random streams. Compare SHA-256 of the complete
final state AND the population/event trace for every process count. Record
each trial, final counts, phase timings, Python/platform, and parameters.
Wall time includes initialization, SQLite, startup, computation, and pool
shutdown; excludes the final run metadata update and optional CSV export.
The printed summary uses median wall times, speedup = serial/parallel,
and efficiency = speedup/processes. Raw trials go to runs.csv and runs.json.
These are performance experiments on a fictional model, not health forecasts.

RECORDED RESULTS
27 runs completed on macOS 26.1 arm64, Python 3.15.0, 8 logical CPUs.
Each ran 30 ticks. All final-state and population/event-trace hashes matched
across process counts for every population/seed pair. Median wall times:
Agents       1 process     2 processes    4 processes    4-process speedup
 1,000         0.389 s        0.334 s        0.271 s          1.44x
10,000         4.289 s        2.480 s        1.607 s          2.67x
50,000        25.400 s       13.700 s        8.858 s          2.87x
At 50,000 agents, four-process efficiency was 71.68%. With seed 42 the
final counts were 2,785 humans, 38,143 zombies, and 9,072 removed, with
53,787 accepted events. Every tested process count produced those counts.
Four processes were fastest among the settings tested. The gain is below
linear speedup because planning copies, barriers, commits, and SQLite remain
costs. Phase times describe where elapsed time goes; they do not isolate
causal overheads. The experiment compares the whole pipeline, so the speedup
cannot be attributed specifically to parallel conflict resolution. Other
hardware, densities, seeds, or longer runs may produce different timings.
Tests also passed for boundary searches, movement, conflicting encounters,
probability extremes, three seeds with 1/2/4 processes, SQLite integrity,
event/population accounting, CSV output, stopping, and invalid settings.
Repeat the benchmark command to generate raw trials, hashes, settings, and
phase timings in stage3_results/runs.csv and stage3_results/runs.json.

FORMAL PROPOSAL: REPRODUCIBLE PARALLEL OUTBREAK MODELING
Proposed concentrations: parallel computing and mathematical modeling.
Problem: larger populations require more event calculations, but conflicting
updates can change outcomes. I want to find when conflict grouping becomes
faster than sequential processing while preserving the exact same simulation,
and then study how the defense parameter affects containment in this model.
Research questions: (1) At what population/density does multiprocessing break
even? (2) How much time is spent planning, resolving conflicts, and recording
data? (3) How do defense and infection probabilities affect containment time
and the fraction of humans remaining at a fixed tick limit?
Hypotheses: copying and startup dominate smaller runs; larger runs may benefit
from more processes. Higher defense should generally preserve more humans,
but the strength of that effect and sampling uncertainty must be measured.
Study plan: week 1, verify deterministic conflict rules with boundary cases
and complete serial/parallel state and trace comparisons. Week 2, run the
benchmark above, then repeat at 1, 4, and 16 agents per cell with the same
populations and seeds to expose contention and uneven work. Compare median
time, speedup, efficiency, and phase timings; retain every raw result.
Week 3, use 10,000 agents, 100 ticks, and 20 paired seeds per setting for
defense {0, .10, .25, .50} and infection {.35, .55, .75}, with 5% initial
zombies. Report containment frequency, humans remaining/N, and mean/stdev;
use paired bootstrap 95% intervals for changes in survivor fraction relative
to defense .10 at the same infection setting. Report containment times only
for contained runs and list uncontained runs separately as censored at 100.
Keep seed, initial density, movement, and tick limit fixed across each pair.
Success criteria: zero correctness mismatches, population conservation, valid
database records, reproducible commands and raw data, and an evidence-based
choice of process count even if the sequential baseline wins. Deliverables:
this implementation, test output, benchmark records, and a concise analysis.
The additional density and parameter sweeps are proposed future work, not
experiments claimed as completed in this Stage 3 submission.
"""

import argparse
import csv
import hashlib
import json
import math
import multiprocessing as mp
import os
import platform
import random
import sqlite3
import statistics
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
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


SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS runs (
    run_id INTEGER PRIMARY KEY, started_utc TEXT, settings TEXT, status TEXT,
    ticks INTEGER, wall_s REAL, digest TEXT);
CREATE TABLE IF NOT EXISTS population (
    run_id INTEGER REFERENCES runs, tick INTEGER, human INTEGER, zombie INTEGER,
    removed INTEGER, PRIMARY KEY(run_id,tick));
CREATE TABLE IF NOT EXISTS events (
    run_id INTEGER REFERENCES runs, tick INTEGER, kind TEXT, actor INTEGER, target INTEGER);
CREATE INDEX IF NOT EXISTS events_by_tick ON events(run_id,tick);
CREATE TABLE IF NOT EXISTS snapshots (
    run_id INTEGER REFERENCES runs, tick INTEGER, agent_id INTEGER,
    x INTEGER, y INTEGER, kind TEXT, PRIMARY KEY(run_id,tick,agent_id));
"""


def save_snapshot(db, run_id, tick, agents):
    db.executemany("INSERT INTO snapshots VALUES (?,?,?,?,?,?)",
                   ((run_id, tick, i, x, y, NAMES[kind])
                    for i, (x, y, kind) in enumerate(agents)))


def run_simulation(config, db_path="stage3.sqlite3", quiet=False, csv_path=None):
    config.validate()
    started = perf_counter()
    rng = random.Random(config.seed)
    agents = [(rng.randrange(config.width), rng.randrange(config.height),
               HUMAN if i < config.humans else ZOMBIE)
              for i in range(config.humans + config.zombies)]
    chunk = math.ceil(len(agents) / config.workers)
    spans = [(i, min(i+chunk, len(agents))) for i in range(0, len(agents), chunk)]
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    db, pool = sqlite3.connect(db_path), None
    history, event_log = [(0, *counts(agents))], []
    metrics = dict(movement_s=0.0, proposal_s=0.0, resolution_s=0.0, database_s=0.0)
    tick = 0
    try:
        phase = perf_counter()
        db.executescript(SCHEMA)
        run_id = db.execute("INSERT INTO runs(started_utc,settings) VALUES (?,?)",
                           (datetime.now(timezone.utc).isoformat(), json.dumps(asdict(config)))).lastrowid
        save_snapshot(db, run_id, 0, agents)
        db.execute("INSERT INTO population VALUES (?,?,?,?,?)", (run_id, *history[0]))
        db.commit()
        metrics["database_s"] += perf_counter() - phase
        if config.workers > 1:
            pool = ProcessPoolExecutor(config.workers, mp_context=mp.get_context("spawn"))
        if not quiet:
            print(f"Run {run_id}: {len(agents):,} agents, {config.workers} process(es), seed {config.seed}")
            print(" tick | humans | zombies | removed", flush=True)
            print(f"{0:5} | {history[0][1]:6} | {history[0][2]:7} | {history[0][3]:7}")
        while outcome(history[-1][1:], tick, config.ticks) == "Running":
            tick += 1
            phase = perf_counter()
            agents = calculate(move_batch, agents, spans, config, tick, pool)
            metrics["movement_s"] += perf_counter() - phase
            phase = perf_counter()
            proposals = calculate(encounter_batch, agents, spans, config, tick, pool)
            metrics["proposal_s"] += perf_counter() - phase
            phase = perf_counter()
            events = resolve_events(agents, proposals, config.seed, tick, pool, config.workers)
            metrics["resolution_s"] += perf_counter() - phase
            event_log.extend(events)
            history.append((tick, *counts(agents)))
            phase = perf_counter()
            with db:
                db.execute("INSERT INTO population VALUES (?,?,?,?,?)", (run_id, *history[-1]))
                db.executemany("INSERT INTO events VALUES (?,?,?,?,?)",
                               ((run_id, *event) for event in events))
            metrics["database_s"] += perf_counter() - phase
            if not quiet and (tick % 10 == 0 or outcome(history[-1][1:], tick, config.ticks) != "Running"):
                print(f"{tick:5} | {history[-1][1]:6} | {history[-1][2]:7} | {history[-1][3]:7}", flush=True)
        if pool:
            pool.shutdown()
            pool = None
        phase = perf_counter()
        if tick:
            save_snapshot(db, run_id, tick, agents)
        db.commit()
        metrics["database_s"] += perf_counter() - phase
        result = dict(run_id=run_id, **asdict(config), **metrics, end_tick=tick,
                      human=history[-1][1], zombie=history[-1][2], removed=history[-1][3],
                      status=outcome(history[-1][1:], tick, config.ticks),
                      digest=checksum(agents), trace_digest=checksum([history, event_log]),
                      event_count=len(event_log),
                      wall_s=perf_counter()-started)
        with db:
            db.execute("UPDATE runs SET status=?,ticks=?,wall_s=?,digest=? WHERE run_id=?",
                       (result["status"], tick, result["wall_s"], result["digest"], run_id))
        if csv_path:
            Path(csv_path).parent.mkdir(parents=True, exist_ok=True)
            with open(csv_path, "w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow(("tick", *NAMES))
                writer.writerows(history)
        if not quiet:
            print(f"{result['status']} after {tick} ticks; {result['wall_s']:.3f} seconds.\nSaved run {run_id} to {db_path}")
        return result
    finally:
        if pool:
            pool.shutdown(wait=True, cancel_futures=True)
        db.close()


def benchmark(args):
    if min(args.sizes + args.worker_counts + [args.repeats]) < 1:
        raise ValueError("Benchmark sizes, worker counts, and repeats must be positive.")
    if 1 not in args.worker_counts:
        raise ValueError("Include --worker-counts 1 for the sequential reference.")
    destination = Path(args.results)
    destination.mkdir(parents=True, exist_ok=True)
    records = []
    for population in args.sizes:
        side = math.ceil(math.sqrt(population*4))
        for repeat in range(args.repeats):
            reference = None
            order = args.worker_counts[repeat % len(args.worker_counts):] + args.worker_counts[:repeat % len(args.worker_counts)]
            for workers in order:
                zombies = max(1, population//20)
                config = Config(population-zombies, zombies, args.ticks, side, side,
                                args.infection, args.defense, args.seed+repeat, workers)
                result = run_simulation(config, args.db, quiet=True)
                signature = (result["digest"], result["trace_digest"])
                if reference is not None and signature != reference:
                    raise AssertionError("Process counts produced different outcomes.")
                reference = signature
                result.update(population=population, repeat=repeat+1, verified=True)
                records.append(result)
                with open(destination/"runs.csv", "w", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(records[0]))
                    writer.writeheader()
                    writer.writerows(records)
                print(f"{population:>7,} agents | trial {repeat+1} | {workers} process(es) | {result['wall_s']:.3f}s | identical outcomes", flush=True)
    metadata = dict(command=sys.argv, python=sys.version, platform=platform.platform(),
                    logical_cpus=os.cpu_count(), ticks=args.ticks, repeats=args.repeats,
                    timing="Wall includes initialization, workers, simulation, and SQLite; excludes CSV export and the final metadata update. Phase timings are parent wall times including IPC/barrier waits; first movement includes lazy worker startup. Database time covers schema, initial/final snapshots, and per-tick inserts/commits.",
                    runs=records)
    (destination/"runs.json").write_text(json.dumps(metadata, indent=2)+"\n", encoding="utf-8")
    print("\nAgents | processes | median wall seconds | speedup | efficiency")
    for population in args.sizes:
        baseline = statistics.median(r["wall_s"] for r in records
                                     if r["population"] == population and r["workers"] == 1)
        for workers in args.worker_counts:
            elapsed = statistics.median(r["wall_s"] for r in records
                                        if r["population"] == population and r["workers"] == workers)
            speedup = baseline / elapsed
            print(f"{population:6} | {workers:9} | {elapsed:19.3f} | {speedup:7.2f} | {speedup/workers:10.2%}")
    print(f"Raw measurements: {destination/'runs.csv'} and {destination/'runs.json'}")


def run_checks():
    agents = [(0, 0, HUMAN), (7, 7, HUMAN), (6, 7, ZOMBIE), (8, 7, ZOMBIE), (7, 7, REMOVED)]
    grid = build_grid(agents)
    for i, (x, y, kind) in enumerate(agents):
        for radius in (1, 4, 7):
            expected = {j for j, (ex, ey, enemy) in enumerate(agents)
                        if enemy == 1-kind and abs(ex-x) <= radius and abs(ey-y) <= radius}
            assert set(nearby(agents, grid, i, radius, 1-kind)) == expected
    moved = move_batch((agents, grid, (0, len(agents)), Config(width=9, height=8), 1))
    assert moved[-1] == agents[-1]
    assert all(max(abs(x-nx), abs(y-ny)) <= 1 for (x, y, _), (nx, ny, _) in zip(agents, moved))
    assert all(0 <= x < 9 and 0 <= y < 8 for x, y, _ in moved)
    for defense, expected in ((1, (2, 0, 1)), (0, (0, 3, 0))):
        contact = [(0, 0, HUMAN), (0, 0, HUMAN), (0, 0, ZOMBIE)]
        config = Config(2, 1, width=1, height=1, infection=1, defense=defense)
        proposals = encounter_batch((contact, build_grid(contact), (0, 3), config, 1))
        resolve_events(contact, proposals, config.seed, 1)
        assert counts(contact) == expected
    # Real process workers resolve conflicts, including many-to-one encounters.
    with ProcessPoolExecutor(4, mp_context=mp.get_context("spawn")) as pool:
        for seed in range(12):
            rng = random.Random(seed)
            original = [(0, 0, HUMAN)]*80 + [(0, 0, ZOMBIE)]*5
            proposals = [(h, rng.randrange(80, 85), rng.choice(("defense", "infection")))
                         for h in range(80)]
            sequential, parallel = original.copy(), original.copy()
            reference = resolve_events(sequential, proposals, seed, 1)
            rng.shuffle(proposals)  # Collection order must not change priority.
            result = resolve_events(parallel, proposals, seed, 1, pool, 4)
            assert (parallel, result) == (sequential, reference)
            assert original == [(0, 0, HUMAN)]*80 + [(0, 0, ZOMBIE)]*5
            assert len({target for _, kind, _, target in result if kind == "defense"}) == sum(
                kind == "defense" for _, kind, _, _ in result)
        assert resolve_events(original.copy(), [], 42, 1, pool, 4) == []
        single = [(0, 0, HUMAN), (0, 0, ZOMBIE)]
        assert counts(single) == (1, 1, 0)
        for defense, infection, expected in ((0, 0, (1, 1, 0)),
                                               (0, 1, (0, 2, 0)), (1, 1, (1, 0, 1))):
            contact = single.copy()
            c = Config(1, 1, width=1, height=1, defense=defense, infection=infection)
            proposals = encounter_batch((contact, build_grid(contact), (0, 2), c, 1))
            assert len({h for h, _, _ in proposals}) == len(proposals)
            events = resolve_events(contact, proposals, c.seed, 1, pool, 4)
            assert counts(contact) == expected
            assert len(events) <= 1  # A newly infected human does not act again.
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder)/"checks.sqlite3")
        for seed in (7, 42, 99):
            config = Config(180, 20, ticks=15, width=28, height=28, seed=seed, workers=1)
            reference = run_simulation(config, path, quiet=True)
            for workers in (2, 4):
                result = run_simulation(replace(config, workers=workers), path, quiet=True)
                assert (result["digest"], result["trace_digest"]) == (reference["digest"], reference["trace_digest"])
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            assert db.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 9
            assert db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 3600
            assert db.execute("SELECT COUNT(*) FROM population WHERE human+zombie+removed!=200").fetchone()[0] == 0
            for run_id, settings in db.execute("SELECT run_id,settings FROM runs"):
                last = (0, json.loads(settings)["humans"], json.loads(settings)["zombies"], 0)
                for tick, h, z, removed in db.execute(
                        "SELECT tick,human,zombie,removed FROM population WHERE run_id=? ORDER BY tick", (run_id,)):
                    if tick:
                        kinds = Counter(row[0] for row in db.execute(
                            "SELECT kind FROM events WHERE run_id=? AND tick=?", (run_id, tick)))
                        assert (h, z, removed) == (last[1]-kinds["infection"],
                            last[2]+kinds["infection"]-kinds["defense"], last[3]+kinds["defense"])
                    last = (tick, h, z, removed)
        export = Path(folder)/"population.csv"
        result = run_simulation(Config(1, 1, ticks=3, width=1, height=1,
                                      defense=0, infection=0, workers=4), path, quiet=True, csv_path=export)
        assert result["end_tick"] == 3 and result["event_count"] == 0
        assert len(export.read_text().splitlines()) == 5
        for humans, zombies, status in ((0, 5, "Overrun"), (5, 0, "Contained")):
            result = run_simulation(Config(humans, zombies), path, quiet=True)
            assert (result["end_tick"], result["status"]) == (0, status)
    for changes in (dict(humans=-1), dict(humans=0, zombies=0), dict(workers=0), dict(ticks=0),
                    dict(width=0), dict(infection=1.01), dict(defense=-0.1)):
        try:
            replace(Config(), **changes).validate()
        except ValueError:
            continue
        raise AssertionError(f"Invalid settings accepted: {changes}")
    print("All checks passed: neighbor boundaries, movement, conflict groups, probability extremes,\n"
          "serial/parallel state and trace equality (3 seeds, 1/2/4 processes), SQLite integrity,\n"
          "event/population accounting, CSV export, stopping, and input validation.")


def main():
    parser = argparse.ArgumentParser(description="Stage 3: autonomous simulation with parallel event processing.")
    for name, value in asdict(Config()).items():
        parser.add_argument("--" + name, type=type(value), default=value)
    parser.add_argument("--db", default="stage3.sqlite3")
    parser.add_argument("--csv", help="Optional population history export")
    parser.add_argument("--test", action="store_true", help="Run correctness checks")
    parser.add_argument("--benchmark", action="store_true", help="Compare process counts")
    parser.add_argument("--explain", action="store_true", help="Print design, experiment method, and proposal")
    parser.add_argument("--sizes", type=int, nargs="+", default=[1000, 10000, 50000])
    parser.add_argument("--worker-counts", type=int, nargs="+", default=[1, 2, 4])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--results", default="stage3_results")
    args = parser.parse_args()
    try:
        if args.explain:
            print(__doc__)
        elif args.test:
            run_checks()
        elif args.benchmark:
            benchmark(args)
        else:
            config = Config(**{key: getattr(args, key) for key in asdict(Config())})
            run_simulation(config, args.db, csv_path=args.csv)
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    mp.freeze_support()
    main()
