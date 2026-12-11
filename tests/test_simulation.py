"""Checks for movement, decisions, saving runs, and worker processes."""

import csv
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import simulation as model
from simulation import (
    ATTACK,
    CHASE,
    CIVILIAN,
    Config,
    DOCTOR,
    FIGHTER,
    FOLLOW,
    HUMAN,
    INACTIVE,
    MAX_HEALTH,
    PROTECT,
    REMOVED,
    RETREAT,
    SEEK_DOCTOR,
    TREAT,
    World,
    ZOMBIE,
    apply_events,
    plan_actions,
    population_image,
    plan_encounters,
    plan_moves,
    run_simulation,
    simulation_steps,
)


class Checks(unittest.TestCase):
    def test_grid_against_brute_force(self):
        world = World(Config(100, 30, width=19, height=17))
        try:
            # Include exact distance ties and agents on corners/cell boundaries.
            world.x[0], world.y[0] = 7, 7
            world.x[100], world.y[100] = 6, 7
            world.x[101], world.y[101] = 8, 7
            world.kind[129] = REMOVED
            world.build_grid()
            for i in range(world.n):
                if world.kind[i] == REMOVED:
                    continue
                for radius in (1, 4, 7):
                    expected = {j for j in range(world.n) if world.kind[j] == 1-world.kind[i]
                                and abs(world.x[j]-world.x[i]) <= radius and abs(world.y[j]-world.y[i]) <= radius}
                    self.assertEqual(set(world.nearby(i, radius, 1-world.kind[i])), expected)
        finally:
            world.close(unlink=True)

    def test_process_equivalence_and_database(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder)/"checks.sqlite3")
            for seed in (7, 42, 99):
                settings = Config(180, 20, ticks=15, width=28, height=28, seed=seed, workers=1)
                a = run_simulation(settings, path, quiet=True)
                for workers in (2, 4):
                    b = run_simulation(replace(settings, workers=workers), path, quiet=True)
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
        settings = Config(30, 10, ticks=5, width=12, height=11, workers=1)
        world = World(settings)
        model.WORLD = world
        try:
            world.kind[0] = REMOVED
            origin = (world.x[0], world.y[0])
            for tick in range(1, 6):
                old = list(zip(world.x, world.y))
                world.build_grid()
                plan_actions((0, world.n))
                plan_moves(((0, world.n), tick))
                for i, (x, y) in enumerate(old):
                    self.assertLessEqual(max(abs(world.nx[i]-x), abs(world.ny[i]-y)), 1)
                    self.assertTrue(0 <= world.nx[i] < settings.width and 0 <= world.ny[i] < settings.height)
                world.x[:], world.y[:] = world.nx, world.ny
                self.assertEqual((world.x[0], world.y[0]), origin)
        finally:
            model.WORLD = None
            world.close(unlink=True)

    def test_encounter_rules_and_conflicts(self):
        world = World(Config(2, 1, width=1, height=1, infection=1, defense=1, workers=1,
                         fighter_fraction=0, doctor_fraction=0))
        model.WORLD = world
        try:
            world.build_grid()
            proposals = plan_encounters(((0, 3), 1))
            self.assertEqual(len(proposals), 2)
            events = apply_events(world, proposals, 1)
            self.assertEqual(len(events), 1)  # One zombie can be removed only once.
            self.assertEqual(world.counts(), (2, 0, 1))
            world.kind[2] = ZOMBIE
            world.config = replace(world.config, defense=0)
            world.build_grid()
            for tick in (2, 3):
                events = apply_events(world, plan_encounters(((0, 3), tick)), tick)
                self.assertEqual(world.counts(), (2, 1, 0))
                self.assertEqual(len(events), 2)
            events = apply_events(world, plan_encounters(((0, 3), 4)), 4)
            self.assertEqual(world.counts(), (0, 3, 0))
            self.assertEqual(len(events), 2)
        finally:
            model.WORLD = None
            world.close(unlink=True)

    def test_validation_and_stopping(self):
        for changes in (dict(humans=-1), dict(humans=0, zombies=0), dict(workers=0),
                        dict(ticks=0), dict(width=0), dict(infection=1.01), dict(defense=-0.1),
                        dict(fighter_fraction=-0.1), dict(doctor_fraction=1.1),
                        dict(fighter_fraction=0.8, doctor_fraction=0.3), dict(fighter_defense=1.1),
                        dict(decision_mode="unknown")):
            with self.assertRaises(ValueError):
                replace(Config(), **changes).validate()
        with tempfile.TemporaryDirectory() as folder:
            for humans, zombies, status in ((0, 5, "Overrun"), (5, 0, "Contained")):
                result = run_simulation(Config(humans, zombies, workers=2),
                                        str(Path(folder)/"stops.db"), quiet=True)
                self.assertEqual((result["end_tick"], result["status"]), (0, status))

    def test_roles_and_fighter_behavior(self):
        world = World(Config(10, 1, width=12, height=1, seed=42, fighter_defense=1))
        model.WORLD = world
        try:
            self.assertEqual(world.human_counts(), (7, 2, 1, 0))
            for i in range(1, 10):
                world.x[i] = 11
            world.x[0], world.x[10] = 4, 6
            for role in (CIVILIAN, FIGHTER):
                world.role[0] = role
                world.build_grid()
                plan_actions((0, world.n))
                plan_moves(((0, world.n), 1))
                self.assertEqual(world.nx[0], 3 if role == CIVILIAN else 5)
            world.x[10] = 4
            world.build_grid()
            events = apply_events(world, plan_encounters(((0, 1), 2)), 2)
            self.assertEqual(events, [(2, "fight", 0, 10)])
            self.assertEqual(world.kind[10], REMOVED)
        finally:
            model.WORLD = None
            world.close(unlink=True)

    def test_ai_changes_decisions_with_health_and_support(self):
        world = World(Config(3, 2, width=24, height=8, seed=42))
        try:
            for i, (x, y) in enumerate(((5, 2), (2, 2), (6, 3), (7, 2), (23, 7))):
                world.x[i], world.y[i] = x, y
            world.role[0], world.role[1], world.role[2] = FIGHTER, DOCTOR, CIVILIAN
            world.build_grid()
            self.assertEqual(world.decide(0), (ATTACK, 3))
            world.health[0] = 30
            self.assertEqual(world.decide(0), (SEEK_DOCTOR, 1))
            world.kind[1] = REMOVED
            self.assertEqual(world.decide(0), (RETREAT, 3))
            world.health[0], world.x[4], world.y[4] = 100, 8, 2
            world.build_grid()
            self.assertEqual(world.decide(0), (RETREAT, 3))  # Alone against two zombies.
            world.role[2] = FIGHTER
            self.assertEqual(world.decide(0), (ATTACK, 3))  # Nearby support changes the choice.
            world.x[3], world.x[4], world.kind[1], world.role[2] = 23, 23, HUMAN, CIVILIAN
            world.build_grid()
            self.assertEqual(world.decide(0), (PROTECT, 2))
            self.assertEqual(world.decide(2), (FOLLOW, 0))
            world.health[2] = 65
            self.assertEqual(world.decide(2), (SEEK_DOCTOR, 1))
            self.assertEqual(world.decide(1), (TREAT, 2))
            world.x[3], world.y[3] = 3, 2
            world.build_grid()
            self.assertEqual(world.decide(1), (RETREAT, 3))
            self.assertEqual(world.decide(3), (CHASE, 1))
            world.kind[0] = REMOVED
            self.assertEqual(world.decide(0), (INACTIVE, -1))
        finally:
            world.close(unlink=True)

    def test_ai_doctors_balance_urgency_and_danger(self):
        world = World(Config(3, 2, width=24, height=8, seed=42))
        try:
            for i, (x, y) in enumerate(((2, 2), (6, 2), (2, 5), (7, 2), (6, 3))):
                world.x[i], world.y[i] = x, y
            world.role[0], world.role[1], world.role[2] = DOCTOR, CIVILIAN, CIVILIAN
            world.health[1], world.health[2] = 10, 60
            world.build_grid()
            self.assertEqual(world.decide(0), (TREAT, 2))  # Safer patient is reachable.
            world.config = replace(world.config, decision_mode="basic")
            self.assertEqual(world.decide(0), (TREAT, 1))  # Baseline ignores danger.
            world.config = replace(world.config, decision_mode="adaptive")
            world.x[3] = world.x[4] = 23
            world.build_grid()
            self.assertEqual(world.decide(0), (TREAT, 1))  # Critical patient now has priority.
        finally:
            world.close(unlink=True)

    def test_doctors_prioritize_and_save_patients(self):
        world = World(Config(4, 1, width=12, height=1, seed=42, defense=0, infection=1))
        model.WORLD = world
        try:
            world.role[0] = world.role[1] = DOCTOR
            world.role[2] = world.role[3] = CIVILIAN
            for i, x in enumerate((3, 4, 4, 5, 11)):
                world.x[i] = x
            world.health[2], world.health[3] = 10, 70
            world.build_grid()
            plan_actions((0, world.n))
            self.assertEqual(world.target[0], 2)
            self.assertEqual(world.target[1], 2)
            events = apply_events(world, plan_encounters(((0, world.n), 1)), 1)
            self.assertEqual(world.health[2], 35)  # One treatment per patient per tick.
            self.assertEqual(sum(e[1] == "heal" for e in events), 1)
            world.health[2], world.health[3] = 95, MAX_HEALTH
            apply_events(world, plan_encounters(((0, world.n), 2)), 2)
            self.assertEqual(world.health[2], MAX_HEALTH)
            world.health[2], world.x[4] = 30, 4
            world.build_grid()
            events = apply_events(world, plan_encounters(((0, world.n), 3)), 3)
            self.assertEqual((world.kind[2], world.health[2]), (ZOMBIE, 0))
            self.assertFalse(any(e[1] == "heal" and e[3] == 2 for e in events))
            self.assertEqual(world.patient(0, 1), 1)  # Injured doctor is also eligible.
            world.kind[0], world.health[1] = ZOMBIE, 20
            self.assertEqual(apply_events(world, [(0, 1, "heal")], 4), [])
        finally:
            model.WORLD = None
            world.close(unlink=True)

    def test_saved_health_roles_and_old_database(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder)/"old.sqlite3")
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE snapshots (run_id INTEGER, tick INTEGER, agent_id INTEGER, "
                           "x INTEGER, y INTEGER, kind TEXT, PRIMARY KEY(run_id,tick,agent_id))")
                db.execute("INSERT INTO snapshots VALUES (999,0,0,1,1,'human')")
            config = Config(70, 30, width=12, height=12, ticks=12, workers=1, seed=42)
            result = run_simulation(config, path, quiet=True, csv_path=str(Path(folder)/"counts.csv"))
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute("SELECT role,health FROM snapshots WHERE run_id=999").fetchone(),
                                 (None, None))
                self.assertEqual(db.execute("SELECT COUNT(*) FROM snapshots WHERE run_id=? AND "
                                 "(health IS NULL OR (kind='human' AND role IS NULL))", (result["run_id"],)).fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM human_status h JOIN population p "
                                 "USING(run_id,tick) WHERE h.civilian+h.fighter+h.doctor != p.human "
                                 "OR h.injured>p.human").fetchone()[0], 0)
                rows = db.execute("SELECT SUM(d.agents),p.human FROM decisions d JOIN population p "
                                  "ON d.run_id=p.run_id AND d.tick=p.tick+1 GROUP BY d.run_id,d.tick").fetchall()
                self.assertTrue(rows)
                self.assertTrue(all(planned == living for planned, living in rows))
            with open(Path(folder)/"counts.csv", newline="") as stream:
                records = list(csv.DictReader(stream))
                self.assertEqual(int(records[-1]["doctor"]), result["doctor"])
                self.assertEqual(int(records[-1]["injured"]), result["injured"])

    def test_random_runs_and_explicit_seeds(self):
        self.assertNotEqual(Config().seed, Config().seed)
        self.assertEqual(Config(seed=42).infection, Config(seed=42).infection)
        self.assertEqual(Config(seed=42, infection=0.5).infection, 0.5)
        a, b = World(Config(50, 10)), World(Config(50, 10))
        try:
            self.assertNotEqual(a.digest(), b.digest())
        finally:
            a.close(unlink=True)
            b.close(unlink=True)

    def test_either_side_can_win(self):
        with tempfile.TemporaryDirectory() as folder:
            outcomes = []
            for seed in (0, 1):
                config = Config(190, 10, width=28, height=28, ticks=200, workers=1,
                                seed=seed, infection=0.75, decision_mode="basic")
                result = run_simulation(config, str(Path(folder)/"outcomes.db"), quiet=True)
                outcomes.append(result["status"])
            self.assertEqual(outcomes, ["Contained", "Overrun"])
            for defense, expected in ((0, "Overrun"), (1, "Contained")):
                config = Config(2, 1, width=1, height=1, ticks=5, workers=1, seed=42,
                                infection=1, defense=defense, fighter_fraction=0, doctor_fraction=0)
                result = run_simulation(config, str(Path(folder)/"outcomes.db"), quiet=True)
                self.assertEqual(result["status"], expected)



    def test_stopped_run_and_reset(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder)/"stopped.sqlite3")
            config = Config(50, 5, ticks=20, width=20, height=20, workers=2, seed=42)
            for _ in range(2):
                stream = simulation_steps(config, path, quiet=True)
                world, tick, history = next(stream)
                self.assertEqual(tick, 0)
                next(stream)
                stream.close()
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute("SELECT status,ticks FROM runs ORDER BY run_id").fetchall(),
                                 [("Stopped", 1), ("Stopped", 1)])
                self.assertEqual(db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0], 220)
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_visual_frame_and_headless_agree(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder)/"frames.sqlite3")
            config = Config(80, 10, ticks=8, width=20, height=20, workers=2)
            reference = run_simulation(config, path, quiet=True)
            stream = simulation_steps(config, path, quiet=True)
            ticks = []
            try:
                while True:
                    world, tick, history = next(stream)
                    ticks.append(tick)
                    frame = population_image(world, width=80, height=42)
                    self.assertTrue(frame.startswith(b"P6\n80 42\n255\n"))
                    self.assertEqual(len(frame), len(b"P6\n80 42\n255\n")+80*42*3)
            except StopIteration as done:
                actual = done.value
            finally:
                stream.close()
            self.assertEqual(ticks, list(range(actual["end_tick"]+1)))
            self.assertEqual((actual["digest"], actual["trace_digest"]),
                             (reference["digest"], reference["trace_digest"]))



if __name__ == "__main__":
    unittest.main()
