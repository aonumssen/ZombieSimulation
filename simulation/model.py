"""A seeded, discrete-time model of a fictional zombie outbreak."""

from dataclasses import asdict, dataclass
import math
import random


@dataclass(frozen=True)
class Config:
    humans: int = 140
    zombies: int = 10
    infection_probability: float = 0.45
    defense_probability: float = 0.05
    incubation_ticks: int = 8
    zombie_lifetime: int = 120
    max_ticks: int = 400
    seed: int = 42
    width: int = 48
    height: int = 30

    def __post_init__(self):
        limits = {
            "humans": (0, 1000), "zombies": (0, 200),
            "incubation_ticks": (1, 100), "zombie_lifetime": (1, 500),
            "max_ticks": (1, 2000), "seed": (0, 2**32 - 1),
            "width": (8, 100), "height": (8, 100),
        }
        for name, (low, high) in limits.items():
            value = getattr(self, name)
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{name} must be an integer from {low} to {high}.")
        if self.humans + self.zombies == 0:
            raise ValueError("Add at least one human or zombie.")
        for name in ("infection_probability", "defense_probability"):
            value = getattr(self, name)
            if (type(value) not in (int, float) or not math.isfinite(value)
                    or not 0 <= value <= 1):
                raise ValueError(f"{name} must be a number from 0 to 1.")


@dataclass
class Agent:
    id: int
    x: int
    y: int
    state: str
    infected_at: int | None = None
    zombie_since: int | None = None


class SpatialIndex:
    """Small buckets keep local perception from scanning the whole population."""

    def __init__(self, agents):
        self.buckets = {}
        for agent in agents:
            key = (agent.x // 4, agent.y // 4)
            self.buckets.setdefault(key, []).append(agent)

    def near(self, x, y, radius):
        found = []
        for bx in range((x - radius) // 4, (x + radius) // 4 + 1):
            for by in range((y - radius) // 4, (y + radius) // 4 + 1):
                for agent in self.buckets.get((bx, by), ()):
                    if max(abs(agent.x - x), abs(agent.y - y)) <= radius:
                        found.append(agent)
        return found


class Simulation:
    def __init__(self, config=None):
        self.config = config or Config()
        self.rng = random.Random(self.config.seed)
        self.tick = 0
        self.agents = []
        self.events = []
        for i in range(self.config.humans + self.config.zombies):
            state = "human" if i < self.config.humans else "zombie"
            self.agents.append(Agent(
                i, self.rng.randrange(self.config.width),
                self.rng.randrange(self.config.height), state,
                zombie_since=0 if state == "zombie" else None,
            ))
        self.history = [self.counts()]

    def counts(self):
        counts = {"tick": self.tick, "human": 0, "infected": 0,
                  "zombie": 0, "removed": 0}
        for agent in self.agents:
            counts[agent.state] += 1
        return counts

    @property
    def status(self):
        counts = self.history[-1]
        if counts["zombie"] + counts["infected"] == 0:
            return "contained"
        if counts["human"] + counts["infected"] == 0:
            return "overrun"
        if self.tick >= self.config.max_ticks:
            return "time_limit"
        return "active"

    def _event(self, kind, count):
        if count:
            self.events.append({"tick": self.tick, "kind": kind, "count": count})
        self.events = self.events[-40:]

    def _moves(self, agent):
        return [(x, y)
                for x in range(max(0, agent.x - 1),
                               min(self.config.width - 1, agent.x + 1) + 1)
                for y in range(max(0, agent.y - 1),
                               min(self.config.height - 1, agent.y + 1) + 1)]

    def _destination(self, agent, humans, zombies):
        moves = self._moves(agent)
        if agent.state == "zombie":
            targets = humans.near(agent.x, agent.y, 7)
            if targets and self.rng.random() < 0.85:
                target = min(targets, key=lambda h: (
                    (h.x - agent.x)**2 + (h.y - agent.y)**2, h.id))
                distances = [((x - target.x)**2 + (y - target.y)**2)
                             for x, y in moves]
                best = min(distances)
                return self.rng.choice([m for m, d in zip(moves, distances) if d == best])
        else:
            threats = zombies.near(agent.x, agent.y, 4)
            if threats and self.rng.random() < 0.75:
                distances = [min((x - z.x)**2 + (y - z.y)**2 for z in threats)
                             for x, y in moves]
                best = max(distances)
                return self.rng.choice([m for m, d in zip(moves, distances) if d == best])
        return self.rng.choice(moves)

    def step(self):
        """Advance one tick. Every move is planned before any move is applied."""
        if self.status != "active":
            return self.history[-1].copy()
        self.tick += 1
        cfg = self.config
        turned = set()
        decayed = 0
        for agent in self.agents:
            if (agent.state == "zombie"
                    and self.tick - agent.zombie_since >= cfg.zombie_lifetime):
                agent.state = "removed"
                decayed += 1
            elif (agent.state == "infected"
                  and self.tick - agent.infected_at >= cfg.incubation_ticks):
                agent.state = "zombie"
                agent.zombie_since = self.tick
                turned.add(agent.id)

        humans = [a for a in self.agents if a.state in ("human", "infected")]
        # Newly converted zombies begin moving and making contact next tick.
        zombies = [a for a in self.agents
                   if a.state == "zombie" and a.id not in turned]
        human_index, zombie_index = SpatialIndex(humans), SpatialIndex(zombies)
        destinations = [(a, self._destination(a, human_index, zombie_index))
                        for a in humans + zombies]
        for agent, (x, y) in destinations:
            agent.x, agent.y = x, y

        contacts = SpatialIndex(zombies)
        susceptible = [a for a in humans if a.state == "human"]
        # Shuffle to avoid giving low agent IDs the first defense attempt every tick.
        self.rng.shuffle(susceptible)
        infections = defenses = 0
        for human in susceptible:
            nearby = [z for z in contacts.near(human.x, human.y, 1)
                      if z.state == "zombie"]
            if not nearby:
                continue
            zombie = self.rng.choice(nearby)
            # One encounter per susceptible human per tick; defense happens first.
            if self.rng.random() < cfg.defense_probability:
                zombie.state = "removed"
                defenses += 1
            elif self.rng.random() < cfg.infection_probability:
                human.state = "infected"
                human.infected_at = self.tick
                infections += 1

        self._event("infected", infections)
        self._event("turned", len(turned))
        self._event("defended", defenses)
        self._event("decayed", decayed)
        self.history.append(self.counts())
        return self.history[-1].copy()

    def run(self):
        while self.status == "active":
            self.step()
        return self.history[-1].copy()

    def snapshot(self):
        return {
            "config": asdict(self.config), "tick": self.tick,
            "status": self.status, "counts": self.history[-1].copy(),
            "history": [row.copy() for row in self.history],
            "agents": [asdict(a) for a in self.agents if a.state != "removed"],
            "events": [event.copy() for event in reversed(self.events)],
        }
