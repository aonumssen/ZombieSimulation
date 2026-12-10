import unittest

from simulation import Agent, Config, Simulation
from simulation.model import SpatialIndex


class StillSimulation(Simulation):
    """Freeze movement to isolate encounter and timing rules."""

    def _destination(self, agent, humans, zombies):
        return agent.x, agent.y


def encounter(**settings):
    config = {"humans": 1, "zombies": 1, "infection_probability": 1,
              "defense_probability": 0, "incubation_ticks": 2,
              "zombie_lifetime": 100, "max_ticks": 20}
    config.update(settings)
    sim = StillSimulation(Config(**config))
    for agent in sim.agents:
        agent.x = agent.y = 4
    sim.history = [sim.counts()]
    return sim


class ModelTests(unittest.TestCase):
    def test_initial_population(self):
        sim = Simulation()
        self.assertEqual(sim.counts(), {"tick": 0, "human": 140, "infected": 0,
                                        "zombie": 10, "removed": 0})

    def test_identical_seed_reproduces_positions_events_and_counts(self):
        a, b = Simulation(), Simulation()
        a.run()
        b.run()
        self.assertEqual(a.snapshot(), b.snapshot())

    def test_different_seed_changes_initial_positions(self):
        a = Simulation(Config(seed=1)).snapshot()["agents"]
        b = Simulation(Config(seed=2)).snapshot()["agents"]
        self.assertNotEqual(a, b)

    def test_population_conservation_and_bounds(self):
        for seed in (0, 7, 42):
            sim = Simulation(Config(humans=35, zombies=6, max_ticks=100, seed=seed))
            while sim.status == "active":
                row = sim.step()
                self.assertEqual(sum(row[k] for k in ("human", "infected", "zombie", "removed")), 41)
                self.assertTrue(all(row[k] >= 0 for k in ("human", "infected", "zombie", "removed")))
                for agent in sim.agents:
                    self.assertTrue(0 <= agent.x < sim.config.width)
                    self.assertTrue(0 <= agent.y < sim.config.height)
            self.assertEqual(len(sim.history), sim.tick + 1)

    def test_infection_then_exact_incubation_delay(self):
        sim = encounter()
        self.assertEqual(sim.step()["infected"], 1)
        self.assertEqual(sim.step()["infected"], 1)
        self.assertEqual(sim.step()["zombie"], 2)
        self.assertEqual(sim.status, "overrun")

    def test_newly_turned_zombie_cannot_infect_until_next_tick(self):
        sim = encounter(humans=2, incubation_ticks=1)
        sim.agents[0].state = "infected"
        sim.agents[0].infected_at = 0
        sim.agents[2].state = "removed"
        sim.history = [sim.counts()]
        self.assertEqual(sim.step()["human"], 1)
        self.assertEqual(sim.step()["infected"], 1)

    def test_defense_removes_zombie_before_infection(self):
        sim = encounter(defense_probability=1)
        self.assertEqual(sim.step(), {"tick": 1, "human": 1, "infected": 0,
                                      "zombie": 0, "removed": 1})
        self.assertEqual(sim.status, "contained")

    def test_zero_infection_keeps_humans_susceptible(self):
        sim = encounter(infection_probability=0)
        sim.run()
        self.assertEqual(sim.counts()["human"], 1)
        self.assertEqual(sim.status, "time_limit")

    def test_lifetime_expires_before_contact(self):
        sim = encounter(zombie_lifetime=1)
        sim.step()
        self.assertEqual(sim.counts()["infected"], 0)
        self.assertEqual(sim.counts()["removed"], 1)

    def test_infected_population_prevents_early_containment(self):
        sim = encounter()
        sim.step()
        sim.agents[1].state = "removed"
        sim.history[-1] = sim.counts()
        self.assertEqual(sim.status, "active")
        sim.step()
        sim.step()
        self.assertEqual(sim.counts()["zombie"], 1)

    def test_removed_zombie_cannot_infect_another_human(self):
        sim = encounter(humans=10, defense_probability=1)
        sim.step()
        self.assertEqual(sim.counts()["human"], 10)
        self.assertEqual(sim.counts()["removed"], 1)

    def test_one_encounter_per_human_per_tick(self):
        sim = encounter(zombies=5, defense_probability=1)
        sim.step()
        self.assertEqual(sim.counts()["removed"], 1)
        self.assertEqual(sim.counts()["zombie"], 4)

    def test_distant_zombies_do_not_make_contact(self):
        sim = encounter()
        sim.agents[1].x = 20
        sim.step()
        self.assertEqual(sim.counts()["infected"], 0)

    def test_spatial_index_includes_adjacency_across_bucket_boundary(self):
        a = Agent(0, 4, 3, "human")
        index = SpatialIndex([a])
        self.assertEqual(index.near(3, 4, 1), [a])
        self.assertEqual(index.near(2, 4, 1), [])

    def test_terminal_run_cannot_advance(self):
        sim = Simulation(Config(max_ticks=1))
        sim.step()
        snapshot = sim.snapshot()
        sim.step()
        self.assertEqual(sim.snapshot(), snapshot)

    def test_zero_initial_zombies_is_contained(self):
        sim = Simulation(Config(zombies=0))
        self.assertEqual(sim.status, "contained")
        self.assertEqual(sim.run()["tick"], 0)

    def test_zero_initial_humans_is_overrun(self):
        self.assertEqual(Simulation(Config(humans=0)).status, "overrun")

    def test_invalid_config_rejected(self):
        invalid = [{"humans": -1}, {"humans": True}, {"humans": 1.5},
                   {"zombies": 201}, {"humans": 0, "zombies": 0},
                   {"infection_probability": float("nan")},
                   {"defense_probability": float("inf")},
                   {"defense_probability": True}, {"infection_probability": 1.01},
                   {"incubation_ticks": 0}, {"seed": -1}, {"width": 0}]
        for config in invalid:
            with self.subTest(config=config), self.assertRaises(ValueError):
                Config(**config)

    def test_snapshot_cannot_mutate_history(self):
        sim = Simulation()
        snapshot = sim.snapshot()
        snapshot["history"][0]["human"] = 0
        self.assertEqual(sim.counts()["human"], 140)


if __name__ == "__main__":
    unittest.main()
