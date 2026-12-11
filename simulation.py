#!/usr/bin/env python3
"""Zombie simulation: AI decision-making, human roles, parallel agents, and SQLite."""

import argparse
from array import array
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
import csv
import hashlib
import json
import math
import multiprocessing as mp
import mmap
import os
from pathlib import Path
import random
import sqlite3
import tempfile
from time import perf_counter

HUMAN, ZOMBIE, REMOVED = 0, 1, 2
NAMES = ("human", "zombie", "removed")
CIVILIAN, FIGHTER, DOCTOR = 0, 1, 2
ROLES = ("civilian", "fighter", "doctor")
WANDER, RETREAT, ATTACK, SEEK_DOCTOR, TREAT, PROTECT, FOLLOW, GROUP, CHASE, INACTIVE = range(10)
ACTIONS = ("wander", "retreat", "attack", "seek_doctor", "treat", "protect",
           "follow_fighter", "join_group", "chase", "inactive")
MAX_HEALTH, BITE_DAMAGE, HEALING = 100, 35, 25
STATUS_TEXT = {"Contained": "Humans win", "Overrun": "Zombies win",
               "Time limit": "Time limit (no winner)"}
MOVES = [(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1)]
CELL = 7  # The largest detection radius.
WORLD = None


def fresh_seed():
    return random.SystemRandom().randrange(2**63)


@dataclass(frozen=True)
class Config:
    humans: int = 9500
    zombies: int = 500
    ticks: int = 500
    width: int = 200
    height: int = 200
    infection: float | None = None
    defense: float = 0.10
    seed: int = field(default_factory=fresh_seed)
    workers: int = min(4, os.cpu_count() or 1)
    fighter_fraction: float = 0.20
    doctor_fraction: float = 0.10
    fighter_defense: float = 0.20
    decision_mode: str = "adaptive"

    def __post_init__(self):
        if self.infection is None:
            # Outbreak severity varies by seed; explicit --infection fixes it.
            chance = random.Random(self.seed ^ 0x5A17).uniform(0.35, 0.95)
            object.__setattr__(self, "infection", round(chance, 3))

    def validate(self):
        if min(self.humans, self.zombies) < 0 or self.humans + self.zombies < 1:
            raise ValueError("Choose at least one agent and no negative populations.")
        if min(self.ticks, self.width, self.height, self.workers) < 1:
            raise ValueError("Ticks, dimensions, and workers must be positive.")
        if not 0 <= self.infection <= 1 or not 0 <= self.defense <= 1:
            raise ValueError("Infection and defense must be between 0 and 1.")
        if (not 0 <= self.fighter_fraction <= 1 or not 0 <= self.doctor_fraction <= 1
                or self.fighter_fraction + self.doctor_fraction > 1):
            raise ValueError("Role fractions must be between 0 and 1 and total at most 1.")
        if not 0 <= self.fighter_defense <= 1:
            raise ValueError("Fighter defense must be between 0 and 1.")
        if self.decision_mode not in ("adaptive", "basic"):
            raise ValueError("Decision mode must be adaptive or basic.")


class World:
    """Keep agent data in shared memory so workers can read the same state."""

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
            self.file.truncate((10*self.n + cells) * array("i").itemsize)
        else:
            self.file = open(name, "r+b")
        self.path = name
        self.memory = mmap.mmap(self.file.fileno(), 0, access=mmap.ACCESS_WRITE)
        self.buffer = memoryview(self.memory).cast("i")
        self.parts = [self.buffer[j*self.n:(j+1)*self.n] for j in range(10)]
        (self.x, self.y, self.kind, self.nx, self.ny, self.target, self.link,
         self.role, self.health, self.action) = self.parts
        self.head = self.buffer[10*self.n:]
        if create:
            rng = random.Random(config.seed)
            for i in range(self.n):
                self.x[i], self.y[i] = rng.randrange(config.width), rng.randrange(config.height)
                self.kind[i] = HUMAN if i < config.humans else ZOMBIE
                self.health[i] = MAX_HEALTH if i < config.humans else 0
            humans = list(range(config.humans))
            rng.shuffle(humans)
            fighters = int(config.humans * config.fighter_fraction)
            doctors = int(config.humans * config.doctor_fraction)
            for i in humans[:fighters]:
                self.role[i] = FIGHTER
            for i in humans[fighters:fighters+doctors]:
                self.role[i] = DOCTOR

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

    def human_counts(self):
        counts = [0, 0, 0, 0]  # Civilians, fighters, doctors, and injured humans.
        for i in range(self.n):
            if self.kind[i] == HUMAN:
                counts[self.role[i]] += 1
                counts[3] += self.health[i] < MAX_HEALTH
        return tuple(counts)

    def distance(self, i, j):
        return max(abs(self.x[i]-self.x[j]), abs(self.y[i]-self.y[j]))

    def closest(self, i, candidates):
        return min(candidates, default=-1, key=lambda j: (
            (self.x[j]-self.x[i])**2 + (self.y[j]-self.y[i])**2, j))

    def patient(self, doctor, radius, threats=()):
        """Prioritize urgency, with a penalty for zombies near the patient."""
        return min((j for j in self.nearby(doctor, radius, HUMAN)
                    if j != doctor and 0 < self.health[j] < MAX_HEALTH), default=-1,
                   key=lambda j: (self.health[j] + 40*sum(self.distance(j, z) <= 2 for z in threats),
                                  (self.x[j]-self.x[doctor])**2 + (self.y[j]-self.y[doctor])**2, j))

    def decide(self, i):
        """A decision tree using only this tick's local, unchanged snapshot."""
        if self.kind[i] == REMOVED:
            return INACTIVE, -1
        if self.kind[i] == ZOMBIE:
            target = self.closest(i, self.nearby(i, 7, HUMAN))
            return (CHASE, target) if target != -1 else (WANDER, -1)
        role = self.role[i]
        if self.config.decision_mode == "basic":
            if role == DOCTOR:
                patient = self.patient(i, 7)
                if patient != -1:
                    return TREAT, patient
            enemy = self.closest(i, self.nearby(i, 7 if role == FIGHTER else 4, ZOMBIE))
            if enemy == -1:
                return WANDER, -1
            return (ATTACK if role == FIGHTER else RETREAT), enemy

        threats = list(self.nearby(i, 4 if role == CIVILIAN else 7, ZOMBIE))
        enemy = self.closest(i, threats)
        allies = [j for j in self.nearby(i, 7, HUMAN) if j != i]
        doctors = [j for j in allies if self.role[j] == DOCTOR
                   and all(self.distance(j, z) > 1 for z in threats)]
        doctor = self.closest(i, doctors)
        # Immediate danger takes priority over following someone or giving aid.
        if enemy != -1 and role != FIGHTER and self.distance(i, enemy) <= 2:
            return RETREAT, enemy
        if self.health[i] <= 65 and doctor != -1 and (enemy == -1 or self.distance(i, enemy) > 1):
            return SEEK_DOCTOR, doctor
        if role == FIGHTER:
            support = 1 + sum(self.role[j] == FIGHTER and self.health[j] > BITE_DAMAGE
                              and self.distance(i, j) <= 3 for j in allies)
            outnumbered = sum(self.distance(i, z) <= 3 for z in threats) > support
            if enemy != -1:
                if self.health[i] <= BITE_DAMAGE or outnumbered:
                    return RETREAT, enemy
                return ATTACK, enemy
            protected = self.closest(i, (j for j in allies if self.role[j] != FIGHTER))
            return (PROTECT, protected) if protected != -1 else (WANDER, -1)
        if role == DOCTOR:
            patient = self.patient(i, 7, threats)
            if patient != -1:
                return TREAT, patient
        if enemy != -1:
            return RETREAT, enemy
        fighter = self.closest(i, (j for j in allies if self.role[j] == FIGHTER
                                  and self.health[j] > BITE_DAMAGE))
        if fighter != -1:
            return FOLLOW, fighter
        group = self.closest(i, allies)
        return (GROUP, group) if group != -1 else (WANDER, -1)

    def status(self, tick):
        humans, zombies, _ = self.counts()
        if humans == 0:
            return "Overrun"
        if zombies == 0:
            return "Contained"
        return "Time limit" if tick >= self.config.ticks else "Running"

    def digest(self):
        # Explicit JSON avoids dependence on native integer byte order.
        state = zip(self.x, self.y, self.kind, self.role, self.health, self.action)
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


def plan_actions(span):
    """Each worker chooses actions and targets for its own agents."""
    world = WORLD
    for i in range(*span):
        world.action[i], world.target[i] = world.decide(i)


def plan_moves(job):
    """Plan each agent's next position without moving it yet."""
    span, tick = job
    world, settings = WORLD, WORLD.config
    for i in range(*span):
        x, y = world.x[i], world.y[i]
        if world.kind[i] != REMOVED:
            rng = random.Random(settings.seed + 2*(tick*world.n+i))
            target = world.target[i]
            if target != -1 and rng.random() < 0.80:
                holding = (settings.decision_mode == "adaptive" and world.action[i] in
                           (SEEK_DOCTOR, TREAT, PROTECT, FOLLOW, GROUP) and world.distance(i, target) <= 1)
                if not holding:
                    direction = -1 if world.action[i] == RETREAT else 1
                    x += direction * ((world.x[target] > x) - (world.x[target] < x))
                    y += direction * ((world.y[target] > y) - (world.y[target] < y))
            else:
                dx, dy = rng.choice(MOVES)
                x, y = x+dx, y+dy
        world.nx[i] = max(0, min(settings.width-1, x))
        world.ny[i] = max(0, min(settings.height-1, y))


def plan_encounters(job):
    """Plan encounters from the positions after movement."""
    span, tick = job
    world, settings = WORLD, WORLD.config
    proposals = []
    for human in range(*span):
        if world.kind[human] != HUMAN:
            continue
        nearby = sorted(world.nearby(human, 1, ZOMBIE))
        if nearby:
            rng = random.Random(settings.seed + 2*(tick*world.n+human) + 1)
            zombie = rng.choice(nearby)
            fighter = world.role[human] == FIGHTER
            if rng.random() < (settings.fighter_defense if fighter else settings.defense):
                proposals.append((human, zombie, "fight" if fighter and world.action[human] == ATTACK else "defense"))
            elif rng.random() < settings.infection:
                proposals.append((human, zombie, "injury"))
        if world.role[human] == DOCTOR:
            threats = list(world.nearby(human, 7, ZOMBIE)) if settings.decision_mode == "adaptive" else ()
            patient = world.patient(human, 1, threats)
            if patient != -1:
                proposals.append((human, patient, "heal"))
    return proposals


def apply_events(world, proposals, tick):
    """Apply combat first, then treatment. The parent updates the state."""
    random.Random(world.config.seed + tick).shuffle(proposals)
    events = []
    for human, zombie, event in proposals:
        if event == "heal" or world.kind[human] != HUMAN or world.kind[zombie] != ZOMBIE:
            continue
        attack = event in ("defense", "fight")
        target, actor = (zombie, human) if attack else (human, zombie)
        if attack:
            world.kind[zombie] = REMOVED
        else:
            world.health[human] = max(0, world.health[human] - BITE_DAMAGE)
            if world.health[human] == 0:
                world.kind[human], event = ZOMBIE, "infection"
        events.append((tick, event, actor, target))
    treated = set()
    for doctor, patient, event in proposals:
        if (event == "heal" and world.kind[doctor] == HUMAN
                and world.role[doctor] == DOCTOR and world.kind[patient] == HUMAN
                and patient not in treated and 0 < world.health[patient] < MAX_HEALTH):
            world.health[patient] = min(MAX_HEALTH, world.health[patient] + HEALING)
            treated.add(patient)
            events.append((tick, "heal", doctor, patient))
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
CREATE TABLE IF NOT EXISTS human_status (
    run_id INTEGER REFERENCES runs, tick INTEGER, civilian INTEGER, fighter INTEGER,
    doctor INTEGER, injured INTEGER, PRIMARY KEY(run_id,tick));
CREATE TABLE IF NOT EXISTS decisions (
    run_id INTEGER REFERENCES runs, tick INTEGER, action TEXT, agents INTEGER,
    PRIMARY KEY(run_id,tick,action));
CREATE TABLE IF NOT EXISTS events (
    run_id INTEGER REFERENCES runs, tick INTEGER, kind TEXT,
    actor INTEGER, target INTEGER);
CREATE INDEX IF NOT EXISTS events_by_tick ON events(run_id,tick);
CREATE TABLE IF NOT EXISTS snapshots (
    run_id INTEGER REFERENCES runs, tick INTEGER, agent_id INTEGER,
    x INTEGER, y INTEGER, kind TEXT, role TEXT, health INTEGER,
    PRIMARY KEY(run_id,tick,agent_id));
"""


def prepare_database(db):
    db.executescript(SCHEMA)
    columns = {row[1] for row in db.execute("PRAGMA table_info(snapshots)")}
    for name, data_type in (("role", "TEXT"), ("health", "INTEGER")):
        if name not in columns:
            db.execute(f"ALTER TABLE snapshots ADD COLUMN {name} {data_type}")


def save_snapshot(db, run_id, tick, world):
    db.executemany("INSERT INTO snapshots(run_id,tick,agent_id,x,y,kind,role,health) "
                   "VALUES (?,?,?,?,?,?,?,?)",
                   ((run_id, tick, i, world.x[i], world.y[i], NAMES[world.kind[i]],
                     ROLES[world.role[i]] if world.kind[i] == HUMAN else None, world.health[i])
                    for i in range(world.n)))


def save_population(db, run_id, record):
    db.execute("INSERT INTO population VALUES (?,?,?,?,?)", (run_id, *record[:4]))
    db.execute("INSERT INTO human_status VALUES (?,?,?,?,?,?)",
               (run_id, record[0], *record[4:]))


def print_population(record):
    tick, humans, zombies, removed, civilians, fighters, doctors, injured = record
    print(f"{tick:5} | {humans:6} | {zombies:7} | {removed:7} | "
          f"{fighters:8} | {doctors:7} | {injured:7}", flush=True)


def simulation_steps(config, db_path="simulation.sqlite3", quiet=False, csv_path=None):
    global WORLD
    config.validate()
    started = perf_counter()
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    metrics = dict(neighbor_s=0.0, event_s=0.0, apply_s=0.0, database_s=0.0)
    world = World(config)
    WORLD = world
    pool, db = None, None
    history, event_log, decision_log = [], [], []
    decision_totals = Counter()
    try:
        t = perf_counter()
        db = sqlite3.connect(path)
        prepare_database(db)
        run_id = db.execute("INSERT INTO runs(started_utc,settings) VALUES (?,?)",
                           (datetime.now(timezone.utc).isoformat(),
                            json.dumps(asdict(config), sort_keys=True))).lastrowid
        counts = world.counts()
        history.append((0, *counts, *world.human_counts()))
        save_population(db, run_id, history[-1])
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
            print(f"Bite chance: {config.infection:.1%} | Fighter success: {config.fighter_defense:.1%}")
            print(f"Decision mode: {config.decision_mode}")
            print(" tick | humans | zombies | removed | fighters | doctors | injured", flush=True)
            print_population(history[-1])
        stopped = False
        try:
            yield world, tick, history
            while world.status(tick) == "Running":
                tick += 1
                t = perf_counter()
                world.build_grid()
                dispatch(plan_actions, spans)
                decisions = Counter(ACTIONS[world.action[i]] for i in range(world.n)
                                    if world.kind[i] == HUMAN)
                decision_totals.update(decisions)
                decision_log.append((tick, sorted(decisions.items())))
                metrics["neighbor_s"] += perf_counter()-t
    
                t = perf_counter()
                jobs = [(span, tick) for span in spans]
                dispatch(plan_moves, jobs)
                metrics["event_s"] += perf_counter()-t
                t = perf_counter()
                world.x[:], world.y[:] = world.nx, world.ny
                metrics["apply_s"] += perf_counter()-t
                t = perf_counter()
                world.build_grid()
                metrics["neighbor_s"] += perf_counter()-t
                t = perf_counter()
                proposals = [p for batch in dispatch(plan_encounters, jobs) for p in batch]
                metrics["event_s"] += perf_counter()-t
                t = perf_counter()
                events = apply_events(world, proposals, tick)
                event_log.extend(events)
                counts = world.counts()
                history.append((tick, *counts, *world.human_counts()))
                metrics["apply_s"] += perf_counter()-t
                t = perf_counter()
                with db:
                    save_population(db, run_id, history[-1])
                    db.executemany("INSERT INTO decisions VALUES (?,?,?,?)",
                                   ((run_id, tick, action, total) for action, total in decisions.items()))
                    db.executemany("INSERT INTO events VALUES (?,?,?,?,?)",
                                   ((run_id, *event) for event in events))
                metrics["database_s"] += perf_counter()-t
                if not quiet and (tick % 10 == 0 or world.status(tick) != "Running"):
                    print_population(history[-1])
    
                yield world, tick, history
        except GeneratorExit:
            stopped = True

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
                      status="Stopped" if stopped and world.status(tick) == "Running" else world.status(tick),
                      digest=world.digest(), **metrics)
        result.update(zip((*ROLES, "injured"), history[-1][4:]))
        result["trace_digest"] = hashlib.sha256(
            json.dumps([history, event_log, decision_log], separators=(",", ":")).encode()).hexdigest()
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
                writer.writerow(("tick", *NAMES, *ROLES, "injured"))
                writer.writerows(history)
        if not quiet:
            print(f"{STATUS_TEXT.get(result['status'], result['status'])} after {tick} ticks; "
                  f"{result['wall_s']:.3f} seconds.")
            print("Human decisions: " + ", ".join(f"{action}={count}" for action, count in sorted(decision_totals.items())))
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


def run_simulation(config, db_path="simulation.sqlite3", quiet=False, csv_path=None):
    """Run all ticks in the terminal."""
    steps = simulation_steps(config, db_path, quiet, csv_path)
    try:
        while True:
            next(steps)
    except StopIteration as done:
        return done.value
    finally:
        steps.close()


def population_image(world, width=800, height=420):
    """Build a compact PPM image, including every active agent."""
    pixels = bytearray(bytes((23, 35, 28)) * (width*height))
    human_colors = (bytes((128, 214, 154)), bytes((97, 153, 255)), bytes((90, 225, 230)))
    radius = max(1, min(4, width//world.config.width//3))
    for i in range(world.n):
        kind = world.kind[i]
        if kind == REMOVED:
            continue
        x = min(width-1, int((world.x[i]+0.5)*width/world.config.width))
        y = min(height-1, int((world.y[i]+0.5)*height/world.config.height))
        left, right = max(0, x-radius), min(width, x+radius+1)
        color = bytes((239, 121, 95)) if kind == ZOMBIE else human_colors[world.role[i]]
        if kind == HUMAN and world.health[i] <= BITE_DAMAGE:
            color = bytes((255, 216, 90))
        strip = color * (right-left)
        for row in range(max(0, y-radius), min(height, y+radius+1)):
            offset = (row*width+left)*3
            pixels[offset:offset+len(strip)] = strip
    return f"P6\n{width} {height}\n255\n".encode() + pixels


def show_simulation(config, db_path, csv_path=None, randomize_seed=True, randomize_infection=True):
    """Show the outbreak, counts, and graph with Pause and Reset controls."""
    import tkinter as tk
    from tkinter import messagebox

    window = tk.Tk()
    window.title("Zombie Simulation")
    summary = tk.StringVar(value="Starting simulation...")
    tk.Label(window, textvariable=summary, font=("Arial", 12)).pack(pady=8)
    field = tk.Canvas(window, width=800, height=420, highlightthickness=0)
    field.pack(padx=12)
    image_item = field.create_image(0, 0, anchor="nw")
    chart = tk.Canvas(window, width=800, height=150, bg="#eef3ec", highlightthickness=0)
    chart.pack(padx=12, pady=8)
    controls = tk.Frame(window)
    controls.pack(pady=(0, 10))
    tk.Label(window, text="Green: civilians   Blue: fighters   Cyan: doctors   "
             "Yellow: critical humans   Orange: zombies").pack(pady=(0, 8))
    stream, photo = None, None
    active_config = config
    paused, finished = False, False

    def render(world, tick, history):
        nonlocal photo
        counts = history[-1][1:]
        civilians, fighters, doctors, injured = history[-1][4:]
        status = "Paused" if paused and world.status(tick) == "Running" else world.status(tick)
        status = STATUS_TEXT.get(status, status)
        summary.set(f"Tick {tick} | Humans: {counts[0]} | Zombies: {counts[1]} | "
                    f"Removed: {counts[2]} | {status}\n"
                    f"Civilians: {civilians} | Fighters: {fighters} | Doctors: {doctors} | Injured: {injured}")
        photo = tk.PhotoImage(data=population_image(world), format="PPM")
        field.itemconfig(image_item, image=photo)
        chart.delete("all")
        chart.create_text(12, 12, anchor="w", text="Population: green humans, orange zombies, gray removed")
        chart.create_line(45, 28, 45, 118, 780, 118, fill="#687967")
        chart.create_text(39, 28, anchor="e", text=str(world.n))
        chart.create_text(39, 118, anchor="e", text="0")
        chart.create_text(45, 134, text="0")
        chart.create_text(748, 134, text=f"{config.ticks} ticks")
        for column, color in enumerate(("#49a565", "#e46c50", "#8795a8"), start=1):
            points = []
            for record in history:
                points.extend((45 + 735*record[0]/config.ticks,
                               118 - 90*record[column]/world.n))
            if len(points) >= 4:
                chart.create_line(*points, fill=color, width=2)

    def toggle_pause():
        nonlocal paused
        if not finished:
            paused = not paused
            pause_button.config(text="Resume" if paused else "Pause")
            if paused:
                summary.set(summary.get().replace(" | Running\n", " | Paused\n"))

    def reset():
        nonlocal stream, paused, finished, active_config
        if stream is not None:
            stream.close()  # Save the interrupted run before starting another.
            if randomize_seed:
                active_config = replace(config, seed=fresh_seed(),
                                        infection=None if randomize_infection else config.infection)
        stream = simulation_steps(active_config, db_path, quiet=True, csv_path=csv_path)
        window.title(f"Zombie Simulation — {active_config.decision_mode} AI — "
                     f"Seed {active_config.seed} — Bite chance {active_config.infection:.1%}")
        paused, finished = False, False
        pause_button.config(text="Pause", state="normal")

    def close():
        if stream is not None:
            stream.close()
        window.destroy()

    def update():
        nonlocal finished
        if not paused and not finished:
            try:
                render(*next(stream))
            except StopIteration as done:
                finished = True
                result = done.value
                summary.set(f"Tick {result['end_tick']} | Humans: {result['human']} | "
                            f"Zombies: {result['zombie']} | Removed: {result['removed']} | "
                            f"{STATUS_TEXT.get(result['status'], result['status'])} — saved run {result['run_id']}\n"
                            f"Civilians: {result['civilian']} | Fighters: {result['fighter']} | "
                            f"Doctors: {result['doctor']} | Injured: {result['injured']}")
                pause_button.config(state="disabled")
            except Exception as error:
                finished = True
                pause_button.config(state="disabled")
                summary.set("Simulation stopped after an error.")
                messagebox.showerror("Simulation error", str(error), parent=window)
        window.after(80, update)

    pause_button = tk.Button(controls, text="Pause", command=toggle_pause)
    pause_button.pack(side="left", padx=6)
    tk.Button(controls, text="Reset", command=reset).pack(side="left", padx=6)
    window.protocol("WM_DELETE_WINDOW", close)
    try:
        reset()
        update()
        window.mainloop()
    finally:
        if stream is not None:
            stream.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    defaults = asdict(Config())
    help_text = {"seed": "Repeat a scenario; otherwise use a fresh random seed",
                 "infection": "Bite probability; otherwise choose 0.35 to 0.95 per outbreak",
                 "decision_mode": "adaptive decision trees (default) or basic behavior for comparison"}
    for name, value in defaults.items():
        parser.add_argument("--" + name.replace("_", "-"), type=type(value),
                            default=None if name in ("seed", "infection") else value,
                            help=help_text.get(name))
    parser.add_argument("--db", default="simulation.sqlite3")
    parser.add_argument("--headless", action="store_true", help="Run in the terminal without Tkinter")
    parser.add_argument("--csv", help="Optional population history export")
    parser.add_argument("--test", action="store_true", help="Run correctness checks")
    parser.add_argument("--benchmark", action="store_true", help="Compare process counts")
    parser.add_argument("--sizes", type=int, nargs="+", default=[1000, 10000, 50000])
    parser.add_argument("--worker-counts", type=int, nargs="+", default=[1, 2, 4])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--results", default="simulation_results")
    args = parser.parse_args()
    if args.test:
        import unittest
        from tests.test_simulation import Checks
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Checks)
        return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1
    try:
        if args.benchmark:
            from experiments import benchmark
            if min(args.sizes + args.worker_counts + [args.repeats]) < 1:
                raise ValueError("Benchmark sizes, worker counts, and repeats must be positive.")
            benchmark(args)
        else:
            config = Config(**{key: getattr(args, key) for key in defaults
                               if getattr(args, key) is not None})
            config.validate()
            if args.headless:
                run_simulation(config, args.db, csv_path=args.csv)
            else:
                try:
                    show_simulation(config, args.db, csv_path=args.csv,
                                    randomize_seed=args.seed is None,
                                    randomize_infection=args.infection is None)
                except ImportError:
                    parser.error("The window needs Tkinter. Use --headless for terminal mode.")
    except ValueError as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    mp.freeze_support()
    raise SystemExit(main())
