#!/usr/bin/env python3
"""Stage 1: an autonomous zombie outbreak simulation."""

import argparse
import csv
from dataclasses import dataclass
import random

WIDTH, HEIGHT = 48, 30
COLORS = {"human": "#80d69a", "zombie": "#ef795f", "removed": "#9aa8ba"}
MOVES = [(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1)]


@dataclass
class Agent:
    """One agent's position and current kind."""
    x: int
    y: int
    kind: str


class Simulation:
    def __init__(self, seed=42, humans=100, zombies=8, infection=0.55,
                 defense=0.10, max_ticks=300):
        if humans < 0 or zombies < 0 or not 1 <= humans + zombies <= 1000:
            raise ValueError("Choose 1 to 1000 total agents, with no negative counts.")
        if not 0 <= infection <= 1 or not 0 <= defense <= 1 or max_ticks < 1:
            raise ValueError("Probabilities must be 0 to 1; ticks must be positive.")
        self.settings = dict(seed=seed, humans=humans, zombies=zombies,
                             infection=infection, defense=defense, max_ticks=max_ticks)
        self.rng = random.Random(seed)
        self.tick = 0
        self.agents = [Agent(self.rng.randrange(WIDTH), self.rng.randrange(HEIGHT),
                             "human" if i < humans else "zombie")
                       for i in range(humans + zombies)]
        self.history = [self.counts()]

    def counts(self):
        counts = dict(tick=self.tick, human=0, zombie=0, removed=0)
        for agent in self.agents:
            counts[agent.kind] += 1
        return counts

    @property
    def status(self):
        counts = self.history[-1]
        if counts["human"] == 0:
            return "Overrun"
        if counts["zombie"] == 0:
            return "Contained"
        return "Time limit" if self.tick >= self.settings["max_ticks"] else "Running"

    def step(self):
        if self.status != "Running":
            return
        humans = [a for a in self.agents if a.kind == "human"]
        zombies = [a for a in self.agents if a.kind == "zombie"]
        destinations = []
        for agent in humans + zombies:
            enemies = zombies if agent.kind == "human" else humans
            nearest = min(enemies, key=lambda a: (a.x-agent.x)**2 + (a.y-agent.y)**2)
            radius = 4 if agent.kind == "human" else 7
            nearby = max(abs(nearest.x-agent.x), abs(nearest.y-agent.y)) <= radius
            if nearby and self.rng.random() < 0.80:
                direction = -1 if agent.kind == "human" else 1
                dx = direction * ((nearest.x > agent.x) - (nearest.x < agent.x))
                dy = direction * ((nearest.y > agent.y) - (nearest.y < agent.y))
            else:
                dx, dy = self.rng.choice(MOVES)
            destinations.append((agent, max(0, min(WIDTH-1, agent.x+dx)),
                                 max(0, min(HEIGHT-1, agent.y+dy))))
        # Plan every move first, then apply them together.
        for agent, x, y in destinations:
            agent.x, agent.y = x, y
        self.rng.shuffle(humans)
        for human in humans:
            nearby = [z for z in zombies if z.kind == "zombie"
                      and max(abs(z.x-human.x), abs(z.y-human.y)) <= 1]
            if nearby:
                zombie = self.rng.choice(nearby)
                if self.rng.random() < self.settings["defense"]:
                    zombie.kind = "removed"
                elif self.rng.random() < self.settings["infection"]:
                    human.kind = "zombie"
        # Newly infected agents begin pursuing humans on the next tick.
        self.tick += 1
        self.history.append(self.counts())


def show_simulation(simulation):
    import tkinter as tk

    window = tk.Tk()
    window.title("Zombie Simulation — Stage 1")
    counts = tk.StringVar()
    tk.Label(window, textvariable=counts, font=("Arial", 13)).pack(pady=8)
    field = tk.Canvas(window, width=768, height=480, bg="#17231c", highlightthickness=0)
    field.pack(padx=12)
    chart = tk.Canvas(window, width=768, height=170, bg="#eef3ec", highlightthickness=0)
    chart.pack(padx=12, pady=8)
    controls = tk.Frame(window)
    controls.pack(pady=(0, 10))
    paused = False

    def toggle_pause():
        nonlocal paused
        paused = not paused
        pause_button.config(text="Resume" if paused else "Pause")

    def reset():
        nonlocal paused
        simulation.__init__(**simulation.settings)
        paused = False
        pause_button.config(text="Pause")

    pause_button = tk.Button(controls, text="Pause", command=toggle_pause)
    pause_button.pack(side="left", padx=6)
    tk.Button(controls, text="Reset", command=reset).pack(side="left", padx=6)
    tk.Label(controls, text="Green: humans   Orange: zombies   Gray: removed").pack(side="left", padx=12)

    def update():
        if not paused:
            simulation.step()
        row = simulation.history[-1]
        status = "Paused" if paused and simulation.status == "Running" else simulation.status
        counts.set(f"Tick {simulation.tick} | Humans: {row['human']} | "
                   f"Zombies: {row['zombie']} | Removed: {row['removed']} | {status}")
        field.delete("all")
        for agent in simulation.agents:
            if agent.kind != "removed":
                x, y = agent.x * 16 + 8, agent.y * 16 + 8
                field.create_oval(x-4, y-4, x+4, y+4, fill=COLORS[agent.kind], outline="")
        chart.delete("all")
        chart.create_text(12, 12, anchor="w", text="Population over time")
        total = len(simulation.agents)
        chart.create_line(40, 30, 40, 140, 748, 140, fill="#687967")
        chart.create_text(34, 30, anchor="e", text=str(total))
        chart.create_text(34, 140, anchor="e", text="0")
        chart.create_text(40, 155, text="0")
        chart.create_text(720, 155, text=f"{simulation.settings['max_ticks']} ticks")
        for kind, color in COLORS.items():
            points = []
            for record in simulation.history:
                points.extend((40 + 708 * record["tick"] / simulation.settings["max_ticks"],
                               140 - 110 * record[kind] / total))
            if len(points) >= 4:
                chart.create_line(*points, fill=color, width=2)
        window.after(80, update)

    update()
    window.mainloop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", action="store_true", help="Run in the terminal")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--humans", type=int, default=100)
    parser.add_argument("--zombies", type=int, default=8)
    parser.add_argument("--infection", type=float, default=0.55)
    parser.add_argument("--defense", type=float, default=0.10)
    parser.add_argument("--ticks", type=int, default=300)
    parser.add_argument("--csv", help="Optional output path for population data")
    args = parser.parse_args()
    try:
        simulation = Simulation(args.seed, args.humans, args.zombies,
                                args.infection, args.defense, args.ticks)
    except ValueError as error:
        parser.error(str(error))
    if args.headless:
        print("tick, human, zombie, removed")
        print(", ".join(map(str, simulation.history[0].values())))
        while simulation.status == "Running":
            simulation.step()
            if simulation.tick % 10 == 0 or simulation.status != "Running":
                print(", ".join(map(str, simulation.history[-1].values())))
        print(simulation.status)
    else:
        show_simulation(simulation)
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(simulation.history[0]),
                                    lineterminator="\n")
            writer.writeheader()
            writer.writerows(simulation.history)


if __name__ == "__main__":
    main()
