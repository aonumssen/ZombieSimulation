#!/usr/bin/env python3
"""Stage 2: autonomous agents, parallel processing, and SQLite records."""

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
    """Plan the next positions for this batch of agents."""
    agents, grid, span, settings, tick = job
    moved = []
    for i in range(*span):
        x, y, kind = agents[i]
        if kind != REMOVED:
            radius = 4 if kind == HUMAN else 7
            target = min(nearby(agents, grid, i, radius, 1-kind), default=-1,
                         key=lambda j: ((agents[j][0]-x)**2 + (agents[j][1]-y)**2, j))
            rng = random.Random(settings.seed + 2*(tick*len(agents)+i))
            if target != -1 and rng.random() < 0.80:
                tx, ty, _ = agents[target]
                direction = -1 if kind == HUMAN else 1
                x += direction * ((tx > x) - (tx < x))
                y += direction * ((ty > y) - (ty < y))
            else:
                dx, dy = rng.choice(MOVES)
                x, y = x+dx, y+dy
        moved.append((max(0, min(settings.width-1, x)), max(0, min(settings.height-1, y)), kind))
    return moved


def encounter_batch(job):
    """Plan encounters before changing anyone's kind."""
    agents, grid, span, settings, tick = job
    proposals = []
    for human in range(*span):
        if agents[human][2] != HUMAN:
            continue
        contacts = sorted(nearby(agents, grid, human, 1, ZOMBIE))
        if contacts:
            rng = random.Random(settings.seed + 2*(tick*len(agents)+human) + 1)
            zombie = rng.choice(contacts)
            if rng.random() < settings.defense:
                proposals.append((human, zombie, "defense"))
            elif rng.random() < settings.infection:
                proposals.append((human, zombie, "infection"))
    return proposals


def resolve_events(agents, proposals, seed, tick):
    random.Random(seed + tick).shuffle(proposals)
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


def run_simulation(config, db_path="stage2.sqlite3", quiet=False, csv_path=None):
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
    tick = 0
    try:
        db.executescript(SCHEMA)
        run_id = db.execute("INSERT INTO runs(started_utc,settings) VALUES (?,?)",
                           (datetime.now(timezone.utc).isoformat(), json.dumps(asdict(config)))).lastrowid
        save_snapshot(db, run_id, 0, agents)
        db.execute("INSERT INTO population VALUES (?,?,?,?,?)", (run_id, *history[0]))
        db.commit()
        if config.workers > 1:
            pool = ProcessPoolExecutor(config.workers, mp_context=mp.get_context("spawn"))
        if not quiet:
            print(f"Run {run_id}: {len(agents):,} agents, {config.workers} process(es), seed {config.seed}")
            print(" tick | humans | zombies | removed", flush=True)
            print(f"{0:5} | {history[0][1]:6} | {history[0][2]:7} | {history[0][3]:7}")
        while outcome(history[-1][1:], tick, config.ticks) == "Running":
            tick += 1
            agents = calculate(move_batch, agents, spans, config, tick, pool)
            proposals = calculate(encounter_batch, agents, spans, config, tick, pool)
            events = resolve_events(agents, proposals, config.seed, tick)
            event_log.extend(events)
            history.append((tick, *counts(agents)))
            with db:
                db.execute("INSERT INTO population VALUES (?,?,?,?,?)", (run_id, *history[-1]))
                db.executemany("INSERT INTO events VALUES (?,?,?,?,?)",
                               ((run_id, *event) for event in events))
            if not quiet and (tick % 10 == 0 or outcome(history[-1][1:], tick, config.ticks) != "Running"):
                print(f"{tick:5} | {history[-1][1]:6} | {history[-1][2]:7} | {history[-1][3]:7}", flush=True)
        if pool:
            pool.shutdown()
            pool = None
        if tick:
            save_snapshot(db, run_id, tick, agents)
        db.commit()
        result = dict(run_id=run_id, **asdict(config), end_tick=tick,
                      human=history[-1][1], zombie=history[-1][2], removed=history[-1][3],
                      status=outcome(history[-1][1:], tick, config.ticks),
                      digest=checksum(agents), trace_digest=checksum([history, event_log]),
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
                    timing="Wall includes initialization, workers, simulation, and SQLite; excludes CSV export and the final metadata update.",
                    runs=records)
    (destination/"runs.json").write_text(json.dumps(metadata, indent=2)+"\n", encoding="utf-8")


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
    print("All checks passed: neighbor searches, movement, encounters, processes, database, stopping, and validation.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name, value in asdict(Config()).items():
        parser.add_argument("--" + name, type=type(value), default=value)
    parser.add_argument("--db", default="stage2.sqlite3")
    parser.add_argument("--csv", help="Optional population history export")
    parser.add_argument("--test", action="store_true", help="Run correctness checks")
    parser.add_argument("--benchmark", action="store_true", help="Compare process counts")
    parser.add_argument("--sizes", type=int, nargs="+", default=[1000, 10000, 50000])
    parser.add_argument("--worker-counts", type=int, nargs="+", default=[1, 2, 4])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--results", default="stage2_results")
    args = parser.parse_args()
    try:
        if args.test:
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
