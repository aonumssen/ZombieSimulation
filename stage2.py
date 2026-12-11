#!/usr/bin/env python3
"""Stage 2: an autonomous outbreak simulation with processes and SQLite."""

import argparse
from array import array
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
import csv
import hashlib
import json
import math
import multiprocessing as mp
import mmap
import os
from pathlib import Path
import platform
import random
import sqlite3
import sys
import tempfile
from time import perf_counter
import unittest

HUMAN, ZOMBIE, REMOVED = 0, 1, 2
NAMES = ("human", "zombie", "removed")
MOVES = [(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1)]
CELL = 7  # The largest detection radius.
WORLD = None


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


class World:
    """Seven integer arrays and a linked-cell grid in one shared memory block."""

    def __init__(self, config, name=None):
        self.config = config
        self.n = config.humans + config.zombies
        self.cols = math.ceil(config.width / CELL)
        self.rows = math.ceil(config.height / CELL)
        cells = self.cols * self.rows
        create = name is None
        if create:
            fd, name = tempfile.mkstemp(prefix="zombie-stage2-", suffix=".bin")
            self.file = os.fdopen(fd, "r+b")
            self.file.truncate((7*self.n + cells) * array("i").itemsize)
        else:
            self.file = open(name, "r+b")
        self.path = name
        self.memory = mmap.mmap(self.file.fileno(), 0, access=mmap.ACCESS_WRITE)
        self.buffer = memoryview(self.memory).cast("i")
        self.parts = [self.buffer[j*self.n:(j+1)*self.n] for j in range(7)]
        self.x, self.y, self.kind, self.nx, self.ny, self.target, self.link = self.parts
        self.head = self.buffer[7*self.n:]
        if create:
            rng = random.Random(config.seed)
            for i in range(self.n):
                self.x[i], self.y[i] = rng.randrange(config.width), rng.randrange(config.height)
                self.kind[i] = HUMAN if i < config.humans else ZOMBIE

    def build_grid(self):
        self.head[:] = array("i", [-1]) * len(self.head)
        for i in range(self.n):
            if self.kind[i] != REMOVED:
                cell = (self.y[i] // CELL) * self.cols + self.x[i] // CELL
                self.link[i], self.head[cell] = self.head[cell], i

    def nearby(self, i, radius, enemy):
        x, y = self.x[i], self.y[i]
        for cy in range(max(0, (y-radius)//CELL), min(self.rows-1, (y+radius)//CELL)+1):
            for cx in range(max(0, (x-radius)//CELL), min(self.cols-1, (x+radius)//CELL)+1):
                j = self.head[cy*self.cols + cx]
                while j != -1:
                    if (self.kind[j] == enemy and abs(self.x[j]-x) <= radius
                            and abs(self.y[j]-y) <= radius):
                        yield j
                    j = self.link[j]

    def counts(self):
        counts = Counter(self.kind)
        return tuple(counts[k] for k in (HUMAN, ZOMBIE, REMOVED))

    def status(self, tick):
        humans, zombies, _ = self.counts()
        if humans == 0:
            return "Overrun"
        if zombies == 0:
            return "Contained"
        return "Time limit" if tick >= self.config.ticks else "Running"

    def digest(self):
        # Explicit JSON avoids dependence on native integer byte order.
        state = zip(self.x, self.y, self.kind)
        return hashlib.sha256(json.dumps(list(state), separators=(",", ":")).encode()).hexdigest()

    def close(self, unlink=False):
        for part in self.parts:
            part.release()
        self.head.release()
        self.buffer.release()
        self.memory.close()
        self.file.close()
        if unlink:
            os.unlink(self.path)


def attach_worker(config, name):
    global WORLD
    WORLD = World(config, name)


def find_neighbors(span):
    """Parallel phase 1: nearest opposite-kind agent inside detection range."""
    w = WORLD
    for i in range(*span):
        w.target[i] = -1
        if w.kind[i] != REMOVED:
            radius = 4 if w.kind[i] == HUMAN else 7
            candidates = w.nearby(i, radius, 1-w.kind[i])
            w.target[i] = min(candidates, default=-1, key=lambda j: (
                (w.x[j]-w.x[i])**2 + (w.y[j]-w.y[i])**2, j))


def process_moves(job):
    """Parallel phase 2a: each worker writes only its agents' destinations."""
    span, tick = job
    w, c = WORLD, WORLD.config
    for i in range(*span):
        x, y = w.x[i], w.y[i]
        if w.kind[i] != REMOVED:
            rng = random.Random(c.seed + 2*(tick*w.n+i))
            target = w.target[i]
            if target != -1 and rng.random() < 0.80:
                direction = -1 if w.kind[i] == HUMAN else 1
                x += direction * ((w.x[target] > x) - (w.x[target] < x))
                y += direction * ((w.y[target] > y) - (w.y[target] < y))
            else:
                dx, dy = rng.choice(MOVES)
                x, y = x+dx, y+dy
        w.nx[i] = max(0, min(c.width-1, x))
        w.ny[i] = max(0, min(c.height-1, y))


def process_encounters(job):
    """Parallel phase 2b: find contact neighbors and compute event proposals."""
    span, tick = job
    w, c = WORLD, WORLD.config
    proposals = []
    for human in range(*span):
        if w.kind[human] != HUMAN:
            continue
        nearby = sorted(w.nearby(human, 1, ZOMBIE))
        if nearby:
            rng = random.Random(c.seed + 2*(tick*w.n+human) + 1)
            zombie = rng.choice(nearby)
            if rng.random() < c.defense:
                proposals.append((human, zombie, "defense"))
            elif rng.random() < c.infection:
                proposals.append((human, zombie, "infection"))
    return proposals


def apply_events(world, proposals, tick):
    """Resolve shared targets in a seeded order, with one writer for state."""
    random.Random(world.config.seed + tick).shuffle(proposals)
    events = []
    for human, zombie, event in proposals:
        if world.kind[human] != HUMAN or world.kind[zombie] != ZOMBIE:
            continue
        target = zombie if event == "defense" else human
        actor = human if event == "defense" else zombie
        world.kind[target] = REMOVED if event == "defense" else ZOMBIE
        events.append((tick, event, actor, target))
    return events


SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS runs (
    run_id INTEGER PRIMARY KEY, started_utc TEXT NOT NULL, settings TEXT NOT NULL,
    status TEXT, ticks INTEGER, wall_s REAL, neighbor_s REAL, event_s REAL,
    apply_s REAL, database_s REAL, digest TEXT);
CREATE TABLE IF NOT EXISTS population (
    run_id INTEGER REFERENCES runs, tick INTEGER, human INTEGER, zombie INTEGER,
    removed INTEGER, PRIMARY KEY(run_id,tick));
CREATE TABLE IF NOT EXISTS events (
    run_id INTEGER REFERENCES runs, tick INTEGER, kind TEXT,
    actor INTEGER, target INTEGER);
CREATE INDEX IF NOT EXISTS events_by_tick ON events(run_id,tick);
CREATE TABLE IF NOT EXISTS snapshots (
    run_id INTEGER REFERENCES runs, tick INTEGER, agent_id INTEGER,
    x INTEGER, y INTEGER, kind TEXT, PRIMARY KEY(run_id,tick,agent_id));
"""


def save_snapshot(db, run_id, tick, world):
    db.executemany("INSERT INTO snapshots VALUES (?,?,?,?,?,?)",
                   ((run_id, tick, i, world.x[i], world.y[i], NAMES[world.kind[i]])
                    for i in range(world.n)))


def run_simulation(config, db_path="stage2.sqlite3", quiet=False, csv_path=None):
    global WORLD
    config.validate()
    started = perf_counter()
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    metrics = dict(neighbor_s=0.0, event_s=0.0, apply_s=0.0, database_s=0.0)
    world = World(config)
    WORLD = world
    pool, db = None, None
    history, event_log = [], []
    try:
        t = perf_counter()
        db = sqlite3.connect(path)
        db.executescript(SCHEMA)
        run_id = db.execute("INSERT INTO runs(started_utc,settings) VALUES (?,?)",
                           (datetime.now(timezone.utc).isoformat(),
                            json.dumps(asdict(config), sort_keys=True))).lastrowid
        counts = world.counts()
        history.append((0, *counts))
        db.execute("INSERT INTO population VALUES (?,?,?,?,?)", (run_id, *history[-1]))
        save_snapshot(db, run_id, 0, world)
        db.commit()
        metrics["database_s"] += perf_counter()-t
        if config.workers > 1:
            pool = ProcessPoolExecutor(config.workers, mp_context=mp.get_context("spawn"),
                                       initializer=attach_worker,
                                       initargs=(config, world.path))
        chunk = math.ceil(world.n/config.workers)
        spans = [(start, min(world.n, start+chunk)) for start in range(0, world.n, chunk)]

        def dispatch(function, jobs):
            return list(pool.map(function, jobs)) if pool else [function(job) for job in jobs]

        tick = 0
        if not quiet:
            print(f"Run {run_id}: {world.n:,} agents, {config.workers} process(es), seed {config.seed}")
            print(" tick | humans | zombies | removed", flush=True)
            print(f"{0:5} | {counts[0]:6} | {counts[1]:7} | {counts[2]:7}", flush=True)
        while world.status(tick) == "Running":
            tick += 1
            t = perf_counter()
            world.build_grid()
            dispatch(find_neighbors, spans)
            metrics["neighbor_s"] += perf_counter()-t

            t = perf_counter()
            jobs = [(span, tick) for span in spans]
            dispatch(process_moves, jobs)
            metrics["event_s"] += perf_counter()-t
            t = perf_counter()
            world.x[:], world.y[:] = world.nx, world.ny
            metrics["apply_s"] += perf_counter()-t
            t = perf_counter()
            world.build_grid()
            metrics["neighbor_s"] += perf_counter()-t
            t = perf_counter()
            proposals = [p for batch in dispatch(process_encounters, jobs) for p in batch]
            metrics["event_s"] += perf_counter()-t
            t = perf_counter()
            events = apply_events(world, proposals, tick)
            event_log.extend(events)
            counts = world.counts()
            history.append((tick, *counts))
            metrics["apply_s"] += perf_counter()-t
            t = perf_counter()
            with db:
                db.execute("INSERT INTO population VALUES (?,?,?,?,?)", (run_id, *history[-1]))
                db.executemany("INSERT INTO events VALUES (?,?,?,?,?)",
                               ((run_id, *event) for event in events))
            metrics["database_s"] += perf_counter()-t
            if not quiet and (tick % 10 == 0 or world.status(tick) != "Running"):
                print(f"{tick:5} | {counts[0]:6} | {counts[1]:7} | {counts[2]:7}", flush=True)

        if pool:
            pool.shutdown()
            pool = None
        t = perf_counter()
        if tick:
            save_snapshot(db, run_id, tick, world)
        db.commit()
        metrics["database_s"] += perf_counter()-t
        result = dict(run_id=run_id, **asdict(config), end_tick=tick,
                      human=counts[0], zombie=counts[1], removed=counts[2],
                      status=world.status(tick), digest=world.digest(), **metrics)
        result["trace_digest"] = hashlib.sha256(
            json.dumps([history, event_log], separators=(",", ":")).encode()).hexdigest()
        world.close(unlink=True)
        world = None
        result["wall_s"] = perf_counter()-started
        with db:
            db.execute("""UPDATE runs SET status=?,ticks=?,wall_s=?,neighbor_s=?,event_s=?,
                          apply_s=?,database_s=?,digest=? WHERE run_id=?""",
                       tuple(result[k] for k in ("status", "end_tick", "wall_s", "neighbor_s",
                             "event_s", "apply_s", "database_s", "digest")) + (run_id,))
        if csv_path:
            Path(csv_path).parent.mkdir(parents=True, exist_ok=True)
            with open(csv_path, "w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow(("tick", *NAMES))
                writer.writerows(history)
        if not quiet:
            print(f"{result['status']} after {tick} ticks; {result['wall_s']:.3f} seconds.")
            print(f"Saved run {run_id} to {path}")
        return result
    finally:
        if pool:
            pool.shutdown(wait=True, cancel_futures=True)
        if world:
            world.close(unlink=True)
        if db:
            db.close()
        WORLD = None


def benchmark(args):
    destination = Path(args.results)
    destination.mkdir(parents=True, exist_ok=True)
    records = []
    for population in args.sizes:
        side = math.ceil(math.sqrt(population*4))  # Keep density close to 0.25.
        for repeat in range(args.repeats):
            reference = None
            # Rotate execution order to reduce order/temperature bias.
            order = args.worker_counts[repeat % len(args.worker_counts):] + args.worker_counts[:repeat % len(args.worker_counts)]
            for workers in order:
                zombies = max(1, population//20)
                config = Config(population-zombies, zombies, args.ticks, side, side,
                                args.infection, args.defense, args.seed+repeat, workers)
                result = run_simulation(config, args.db, quiet=True)
                signature = (result["digest"], result["trace_digest"])
                if reference is None:
                    reference = signature
                if signature != reference:
                    raise AssertionError("Process counts produced different simulation results.")
                result.update(population=population, repeat=repeat+1, verified=True)
                records.append(result)
                # Save after each completed experiment so long runs keep their results.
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


class Checks(unittest.TestCase):
    def test_grid_against_brute_force(self):
        w = World(Config(100, 30, width=19, height=17))
        try:
            # Include exact distance ties and agents on corners/cell boundaries.
            w.x[0], w.y[0] = 7, 7
            w.x[100], w.y[100] = 6, 7
            w.x[101], w.y[101] = 8, 7
            w.kind[129] = REMOVED
            w.build_grid()
            for i in range(w.n):
                if w.kind[i] == REMOVED:
                    continue
                for radius in (1, 4, 7):
                    expected = {j for j in range(w.n) if w.kind[j] == 1-w.kind[i]
                                and abs(w.x[j]-w.x[i]) <= radius and abs(w.y[j]-w.y[i]) <= radius}
                    self.assertEqual(set(w.nearby(i, radius, 1-w.kind[i])), expected)
        finally:
            w.close(unlink=True)

    def test_process_equivalence_and_database(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder)/"checks.sqlite3")
            for seed in (7, 42, 99):
                c = Config(180, 20, ticks=15, width=28, height=28, seed=seed, workers=1)
                a = run_simulation(c, path, quiet=True)
                for workers in (2, 4):
                    b = run_simulation(replace(c, workers=workers), path, quiet=True)
                    self.assertEqual((a["digest"], a["trace_digest"]),
                                     (b["digest"], b["trace_digest"]))
                self.assertEqual(a["human"]+a["zombie"]+a["removed"], 200)
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(db.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 9)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0], 3600)
                bad = db.execute("SELECT COUNT(*) FROM population WHERE human+zombie+removed!=200").fetchone()[0]
                self.assertEqual(bad, 0)

    def test_movement_and_removed_agents(self):
        global WORLD
        c = Config(30, 10, ticks=5, width=12, height=11, workers=1)
        w = World(c)
        WORLD = w
        try:
            w.kind[0] = REMOVED
            origin = (w.x[0], w.y[0])
            for tick in range(1, 6):
                old = list(zip(w.x, w.y))
                w.build_grid()
                find_neighbors((0, w.n))
                process_moves(((0, w.n), tick))
                for i, (x, y) in enumerate(old):
                    self.assertLessEqual(max(abs(w.nx[i]-x), abs(w.ny[i]-y)), 1)
                    self.assertTrue(0 <= w.nx[i] < c.width and 0 <= w.ny[i] < c.height)
                w.x[:], w.y[:] = w.nx, w.ny
                self.assertEqual((w.x[0], w.y[0]), origin)
        finally:
            WORLD = None
            w.close(unlink=True)

    def test_encounter_rules_and_conflicts(self):
        global WORLD
        w = World(Config(2, 1, width=1, height=1, infection=1, defense=1, workers=1))
        WORLD = w
        try:
            w.build_grid()
            proposals = process_encounters(((0, 3), 1))
            self.assertEqual(len(proposals), 2)
            events = apply_events(w, proposals, 1)
            self.assertEqual(len(events), 1)  # One zombie can be removed only once.
            self.assertEqual(w.counts(), (2, 0, 1))
            w.kind[2] = ZOMBIE
            w.config = replace(w.config, defense=0)
            w.build_grid()
            events = apply_events(w, process_encounters(((0, 3), 2)), 2)
            self.assertEqual(w.counts(), (0, 3, 0))
            self.assertEqual(len(events), 2)
        finally:
            WORLD = None
            w.close(unlink=True)

    def test_validation_and_stopping(self):
        for changes in (dict(humans=-1), dict(humans=0, zombies=0), dict(workers=0),
                        dict(ticks=0), dict(width=0), dict(infection=1.01), dict(defense=-0.1)):
            with self.assertRaises(ValueError):
                replace(Config(), **changes).validate()
        with tempfile.TemporaryDirectory() as folder:
            for humans, zombies, status in ((0, 5, "Overrun"), (5, 0, "Contained")):
                result = run_simulation(Config(humans, zombies, workers=2),
                                        str(Path(folder)/"stops.db"), quiet=True)
                self.assertEqual((result["end_tick"], result["status"]), (0, status))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--humans", type=int, default=9500)
    parser.add_argument("--zombies", type=int, default=500)
    parser.add_argument("--ticks", type=int, default=100)
    parser.add_argument("--width", type=int, default=200)
    parser.add_argument("--height", type=int, default=200)
    parser.add_argument("--infection", type=float, default=0.55)
    parser.add_argument("--defense", type=float, default=0.10)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--db", default="stage2.sqlite3")
    parser.add_argument("--csv", help="Optional population history export")
    parser.add_argument("--test", action="store_true", help="Run correctness checks")
    parser.add_argument("--benchmark", action="store_true", help="Compare process counts")
    parser.add_argument("--sizes", type=int, nargs="+", default=[1000, 10000, 50000])
    parser.add_argument("--worker-counts", type=int, nargs="+", default=[1, 2, 4])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--results", default="stage2_results")
    args = parser.parse_args()
    if args.test:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Checks)
        return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1
    try:
        if args.benchmark:
            if min(args.sizes + args.worker_counts + [args.repeats]) < 1:
                raise ValueError("Benchmark sizes, worker counts, and repeats must be positive.")
            benchmark(args)
        else:
            config = Config(**{key: getattr(args, key) for key in asdict(Config())})
            run_simulation(config, args.db, csv_path=args.csv)
    except ValueError as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    mp.freeze_support()
    raise SystemExit(main())
