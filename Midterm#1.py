#!/usr/bin/env python3
"""Midterm #1: separating zombie simulation rules from state storage.

DESIGN AND JUSTIFICATION
The simulation needs a current state, regardless of where that state is kept.
State is an immutable snapshot: agents are (x, y, kind) tuples, Config holds
the environment and run settings, and tick records the current simulation time.
Population counts and the outcome are calculated from that snapshot.

StateStore is the common interface. Its load() returns the latest complete
snapshot, or None before initialization. Its save() replaces the complete
snapshot. A save must either succeed completely or leave the old state intact.
Snapshots must remain unchanged after saving or loading. Frozen dataclasses
and nested tuples enforce this rule for states produced by this program.

MemoryStore keeps the snapshot in a Python object. SQLiteStore keeps it in a
SQLite database, encoded as JSON in one checkpoint row. The database stores
the LIVE state after every tick, rather than just logging the final result.
JSON conversion, SQL, transactions, and connection handling belong entirely
to SQLiteStore. A SQLite transaction replaces the whole checkpoint atomically.

Simulation receives a StateStore through its constructor (dependency injection).
It depends on that interface, rather than either concrete storage class
(dependency inversion). Each step loads a snapshot, applies the same movement
and encounter rules, and saves the next snapshot. No storage-specific condition,
SQL statement, or serialization code appears in Simulation. Changing backends
changes the object supplied by main(), without changing the simulation rules.
The storage classes never decide movement, infection, defense, or stopping.

The seed, settings, positions, agent kinds, and tick are all saved. Random choices
use the seed, tick, and agent ID, so a resumed run needs no hidden RNG state.
The demo compares EVERY snapshot across backends, then closes and reopens the
database to verify continuation. This checks more than matching final counts.

This is a single-writer design with one current run per store. Starting a new
SQLite run replaces its checkpoint; --resume continues it. Memory is temporary;
SQLite survives process exit. Full snapshots and JSON keep the design small,
but cost O(number of agents) per load/save. Large deployments could implement
StateStore with another layout. Multiple writers would also need a revision
check or locking across the complete load/compute/save operation; a transaction
on save alone does not prevent two writers from overwriting each other's work.

Run both backends: python3 'Midterm#1.py'
Run checks:        python3 'Midterm#1.py' --test
Save partway:      python3 'Midterm#1.py' --storage sqlite --pause-at 10
Continue:          python3 'Midterm#1.py' --storage sqlite --resume
Uses Python 3.10+ and the standard library. All agents act automatically.
"""

import argparse
from abc import ABC, abstractmethod
from collections import Counter
from contextlib import closing
from dataclasses import asdict, dataclass, replace
import json
from pathlib import Path
import random
import sqlite3
import sys
import tempfile

HUMAN, ZOMBIE, REMOVED = 0, 1, 2
CELL = 7
MOVES = [(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1)]


@dataclass(frozen=True)
class Config:
    humans: int = 180
    zombies: int = 20
    ticks: int = 40
    width: int = 28
    height: int = 28
    infection: float = 0.55
    defense: float = 0.10
    seed: int = 42

    def validate(self):
        if min(self.humans, self.zombies) < 0 or self.humans + self.zombies < 1:
            raise ValueError("Choose at least one agent and no negative populations.")
        if min(self.ticks, self.width, self.height) < 1:
            raise ValueError("Ticks and world dimensions must be positive.")
        if not 0 <= self.infection <= 1 or not 0 <= self.defense <= 1:
            raise ValueError("Infection and defense must be between 0 and 1.")


@dataclass(frozen=True)
class State:
    config: Config
    agents: tuple[tuple[int, int, int], ...]
    tick: int = 0

    def counts(self):
        totals = Counter(kind for _, _, kind in self.agents)
        return tuple(totals[kind] for kind in (HUMAN, ZOMBIE, REMOVED))

    def status(self):
        humans, zombies, _ = self.counts()
        if humans == 0:
            return "Overrun"
        if zombies == 0:
            return "Contained"
        return "Time limit" if self.tick >= self.config.ticks else "Running"


class StateStore(ABC):
    """Read and atomically replace one complete, immutable live snapshot."""

    @abstractmethod
    def load(self) -> State | None:
        pass

    @abstractmethod
    def save(self, state: State) -> None:
        pass


class MemoryStore(StateStore):
    def __init__(self):
        self._state = None

    def load(self):
        return self._state

    def save(self, state):
        self._state = state


class SQLiteStore(StateStore):
    """One durable checkpoint; each operation closes its database connection."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS checkpoint (
                id INTEGER PRIMARY KEY CHECK (id = 1), data TEXT NOT NULL)""")

    def load(self):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT data FROM checkpoint WHERE id = 1").fetchone()
        if row is None:
            return None
        data = json.loads(row[0])
        return State(Config(**data["config"]),
                     tuple(tuple(agent) for agent in data["agents"]), data["tick"])

    def save(self, state):
        payload = json.dumps(asdict(state), separators=(",", ":"))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""INSERT INTO checkpoint VALUES (1, ?)
                ON CONFLICT(id) DO UPDATE SET data = excluded.data""", (payload,))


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


class Simulation:
    """Autonomous outbreak rules; the store owns all retained live state."""

    def __init__(self, store: StateStore):
        self.store = store

    def start(self, config):
        config.validate()
        rng = random.Random(config.seed)
        agents = tuple((rng.randrange(config.width), rng.randrange(config.height),
                        HUMAN if i < config.humans else ZOMBIE)
                       for i in range(config.humans + config.zombies))
        self.store.save(State(config, agents))

    def current(self):
        state = self.store.load()
        if state is None:
            raise ValueError("No saved state exists. Start a new simulation first.")
        return state

    def step(self):
        state = self.current()
        if state.status() != "Running":
            return state
        c, agents, tick = state.config, state.agents, state.tick + 1
        grid, moved = build_grid(agents), []
        for i, (x, y, kind) in enumerate(agents):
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

        grid, proposals = build_grid(moved), []
        for human, (_, _, kind) in enumerate(moved):
            if kind != HUMAN:
                continue
            contacts = sorted(nearby(moved, grid, human, 1, ZOMBIE))
            if contacts:
                rng = random.Random(c.seed + 2*(tick*len(agents)+human) + 1)
                zombie = rng.choice(contacts)
                if rng.random() < c.defense:
                    proposals.append((human, zombie, REMOVED))
                elif rng.random() < c.infection:
                    proposals.append((human, zombie, ZOMBIE))
        random.Random(c.seed + tick).shuffle(proposals)
        for human, zombie, result in proposals:
            if moved[human][2] == HUMAN and moved[zombie][2] == ZOMBIE:
                target = zombie if result == REMOVED else human
                x, y, _ = moved[target]
                moved[target] = (x, y, result)
        updated = State(c, tuple(moved), tick)
        self.store.save(updated)
        return updated

    def run(self, stop_at=None):
        state = self.current()
        while state.status() == "Running" and (stop_at is None or state.tick < stop_at):
            state = self.step()
        return state


def show(label, state):
    humans, zombies, removed = state.counts()
    print(f"{label}: tick {state.tick}, {humans} humans, {zombies} zombies, "
          f"{removed} removed; {state.status()}")


def compare_stores(config, path):
    """Compare complete states each tick, then resume through a reopened store."""
    memory, database = Simulation(MemoryStore()), Simulation(SQLiteStore(path))
    memory.start(config)
    database.start(config)
    assert memory.current() == database.current(), "Initial states differ."
    checkpoint = memory.current()
    checked = 1
    while memory.current().status() == "Running":
        left, right = memory.step(), database.step()
        assert left == right, f"Storage changed the state at tick {left.tick}."
        checked += 1
        if left.tick == max(1, config.ticks // 2):
            checkpoint = left
    final = memory.current()
    database.store.save(checkpoint)
    del database
    resumed = Simulation(SQLiteStore(path)).run()
    assert resumed == final, "Resuming changed the outcome."
    return final, checked, checkpoint.tick


def run_checks():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "checks.sqlite3"
        for seed in (7, 42, 99):
            compare_stores(Config(seed=seed), path)
        for store in (MemoryStore(), SQLiteStore(Path(folder) / "empty.sqlite3")):
            assert store.load() is None
            simulation = Simulation(store)
            try:
                simulation.current()
            except ValueError:
                pass
            else:
                raise AssertionError("A missing checkpoint was accepted.")
            for defense, expected in ((0, (0, 3, 0)), (1, (2, 0, 1))):
                simulation.start(Config(2, 1, width=1, height=1, infection=1, defense=defense))
                before = simulation.current()
                assert simulation.step().counts() == expected
                assert before.tick == 0 and before.counts() == (2, 1, 0)
                assert simulation.step().tick == 1  # A finished run cannot advance.
            for humans, zombies, expected in ((0, 5, "Overrun"), (5, 0, "Contained")):
                simulation.start(Config(humans, zombies))
                assert simulation.run().status() == expected and simulation.current().tick == 0
        config = Config(ticks=12)
        simulation = Simulation(MemoryStore())
        simulation.start(config)
        checkpoint = simulation.run(stop_at=5)
        destination = SQLiteStore(path)
        destination.save(checkpoint)
        switched = Simulation(destination).run()
        simulation.start(config)
        assert switched == simulation.run(), "Switching backends changed the outcome."
        for changes in (dict(width=0), dict(ticks=0), dict(humans=-1),
                        dict(humans=0, zombies=0), dict(infection=1.1), dict(defense=-0.1)):
            try:
                replace(Config(), **changes).validate()
            except ValueError:
                continue
            raise AssertionError(f"Invalid settings accepted: {changes}")
    print("All checks passed: complete-state equivalence for 3 seeds, durable resume, "
          "backend switching, snapshots, encounters, stopping, and validation.")


def main():
    parser = argparse.ArgumentParser(description="Midterm #1: interchangeable live-state storage.")
    parser.add_argument("--storage", choices=("both", "memory", "sqlite"), default="both")
    parser.add_argument("--db", default="midterm1.sqlite3")
    parser.add_argument("--resume", action="store_true", help="Continue the saved SQLite run")
    parser.add_argument("--pause-at", type=int, help="Save and stop at this absolute tick")
    parser.add_argument("--test", action="store_true", help="Run correctness checks")
    for name, default in asdict(Config()).items():
        parser.add_argument("--" + name, type=type(default), default=default)
    args = parser.parse_args()
    if args.resume and args.storage != "sqlite":
        parser.error("--resume requires --storage sqlite")
    if args.pause_at is not None and (args.storage == "both" or args.pause_at < 0):
        parser.error("--pause-at requires one backend and a nonnegative tick")
    config_options = {"--" + name for name in asdict(Config())}
    if args.resume and any(arg.split("=", 1)[0] in config_options for arg in sys.argv[1:]):
        parser.error("--resume uses saved settings; omit population and rule options")
    try:
        if args.test:
            run_checks()
            return
        config = Config(**{name: getattr(args, name) for name in asdict(Config())})
        if args.storage == "both":
            config.validate()
            with tempfile.TemporaryDirectory() as folder:
                final, checked, tick = compare_stores(config, Path(folder) / "demo.sqlite3")
            show("Memory", final)
            show("SQLite", final)
            print(f"PASS: all {checked} complete snapshots match.")
            print(f"PASS: reopening SQLite and continuing from tick {tick} matches.")
        else:
            store = MemoryStore() if args.storage == "memory" else SQLiteStore(args.db)
            simulation = Simulation(store)
            if not args.resume:
                simulation.start(config)
            show(args.storage, simulation.run(args.pause_at))
            if args.storage == "sqlite":
                print(f"Checkpoint saved to {store.path}")
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
