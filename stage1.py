#!/usr/bin/env python3
"""Stage 1: an autonomous zombie simulation in one self-contained Python file."""

import argparse
import csv
from dataclasses import asdict, dataclass
from http.client import HTTPResponse
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import math
from pathlib import Path
import random
import re
from statistics import mean
import tempfile
import threading
from types import SimpleNamespace
import unittest
from urllib.parse import urlsplit
import webbrowser

ROOT = Path(__file__).resolve().parent



# Simulation model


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


# Browser interface: the HTML, styles, and JavaScript are embedded here.


WEB_HTML = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="An autonomous agent-based zombie outbreak simulation with reproducible population dynamics.">
  <title>Zombie Simulation | Stage 1</title>
  <link rel="stylesheet" href="/style.css">
  <script src="/app.js" defer></script>
</head>
<body>
  <header class="masthead">
    <div class="identity"><span class="mark" aria-hidden="true">Z</span><div><span class="eyebrow">AUTONOMOUS SYSTEMS / STAGE 01</span><h1>Zombie Simulation</h1></div></div>
    <span class="badge"><span></span> AGENT-BASED MODEL</span>
  </header>
  <main>
    <aside class="panel settings">
      <div class="section-heading"><span class="eyebrow">01 / INITIAL CONDITIONS</span><h2>Set the scenario.</h2><p>Choose the conditions, then observe how the outbreak unfolds.</p></div>
      <form id="settings">
        <fieldset id="fields">
          <label for="preset">Scenario preset</label>
          <select id="preset"><option value="baseline">Baseline outbreak</option><option value="spread">High transmission</option><option value="defense">Stronger defense</option></select>
          <div class="pair">
            <div><label for="humans">Initial humans</label><input id="humans" name="humans" type="number" min="0" max="1000" value="140" required></div>
            <div><label for="zombies">Initial zombies</label><input id="zombies" name="zombies" type="number" min="0" max="200" value="10" required></div>
          </div>
          <label for="infection_probability">Infection chance <output id="infection-value">45%</output></label>
          <input id="infection_probability" name="infection_probability" type="range" min="0" max="1" step="0.01" value="0.45" aria-describedby="infection-help">
          <small id="infection-help">Per encounter after defense fails.</small>
          <label for="defense_probability">Defense chance <output id="defense-value">5%</output></label>
          <input id="defense_probability" name="defense_probability" type="range" min="0" max="1" step="0.01" value="0.05" aria-describedby="defense-help">
          <small id="defense-help">Chance a human removes one nearby zombie.</small>
          <div class="pair">
            <div><label for="incubation_ticks">Incubation</label><input id="incubation_ticks" name="incubation_ticks" type="number" min="1" max="100" value="8" required></div>
            <div><label for="zombie_lifetime">Zombie lifetime</label><input id="zombie_lifetime" name="zombie_lifetime" type="number" min="1" max="500" value="120" required></div>
          </div>
          <div class="pair">
            <div><label for="max_ticks">Tick limit</label><input id="max_ticks" name="max_ticks" type="number" min="1" max="2000" value="400" required></div>
            <div><label for="seed">Random seed</label><input id="seed" name="seed" type="number" min="0" max="4294967295" value="42" required></div>
          </div>
          <p class="hint">Incubation and lifetime are measured in ticks. The same seed and settings reproduce the same run.</p>
          <button type="submit" class="secondary full" id="apply">Apply & reset</button>
        </fieldset>
      </form>
      <p class="observe-note"><strong>Observe the system.</strong><br>All agents act automatically. Controls change the experiment and its playback.</p>
    </aside>
    <section class="workspace" aria-label="Simulation observation">
      <div class="overview"><div><span class="eyebrow">02 / LIVE OBSERVATION</span><h2>A population in motion.</h2></div><span class="status" id="status" role="status">Connecting</span></div>
      <div class="metrics" aria-label="Current population">
        <div class="metric human"><span>HUMANS</span><strong id="human-count">140</strong><small>Susceptible</small></div>
        <div class="metric infected"><span>INFECTED</span><strong id="infected-count">0</strong><small>Incubating</small></div>
        <div class="metric zombie"><span>ZOMBIES</span><strong id="zombie-count">10</strong><small>Active</small></div>
        <div class="metric removed"><span>REMOVED</span><strong id="removed-count">0</strong><small>Defense or decay</small></div>
      </div>
      <div class="panel map-panel">
        <div class="map-title"><span><span class="live-dot"></span> OUTBREAK FIELD</span><span id="tick-label">TICK 000 / 400</span></div>
        <canvas id="world" width="960" height="600" role="img" aria-label="Spatial view of autonomous humans, infected humans, and zombies. Population counts are shown above."></canvas>
        <div class="map-footer"><div class="legend"><span class="human">● Human</span><span class="infected">◆ Infected</span><span class="zombie">■ Zombie</span></div><span id="field-size">48 × 30 cells · shared occupancy</span></div>
      </div>
      <div class="controls">
        <div class="button-group"><button id="toggle" class="primary" disabled>Start simulation</button><button id="step" class="secondary" disabled>Step +1</button><button id="reset" class="secondary" disabled>Reset run</button></div>
        <label for="speed" class="speed-label">Playback <select id="speed"><option value="4">4 ticks / sec</option><option value="12" selected>12 ticks / sec</option><option value="30">30 ticks / sec</option></select></label>
      </div>
      <p id="message" class="message" role="status">Preparing the simulation…</p>
      <div class="analysis-grid">
        <section class="panel chart-panel"><div class="chart-heading"><h3>Population over time</h3><a id="export" href="/api/export.csv" download="population.csv">Export CSV ↗</a></div><canvas id="chart" width="900" height="260" role="img" aria-label="Population history chart. Download the exact data with Export CSV."></canvas><div class="chart-legend legend"><span class="human">● Human</span><span class="infected">● Infected</span><span class="zombie">● Zombie</span><span class="removed">● Removed</span></div></section>
        <section class="panel event-panel"><h3>Event log</h3><ol id="events"><li class="empty">Events will appear as the model advances.</li></ol></section>
      </div>
      <details class="panel rules"><summary>How this model works</summary><p>Each tick, existing zombies age and infected humans may turn. Agents plan their moves from the same positions: humans usually flee nearby zombies, while zombies usually pursue nearby humans. After movement, each susceptible human can have one encounter with an adjacent zombie. Successful defense removes the zombie; otherwise infection may occur. New zombies begin acting on the following tick.</p><p>The run stops when the outbreak is contained, all humans have turned, or the tick limit is reached. Removed zombies stay in the population accounting. This is a fictional model; probabilities and ticks have no real-world medical meaning.</p></details>
    </section>
  </main>
  <footer>STAGE 01 <span>Autonomous behavior. Observable outcomes. Reproducible runs.</span><span>Python · Standard library only</span></footer>
</body>
</html>
"""

WEB_CSS = r""":root{color-scheme:dark;--bg:#101514;--panel:#19201e;--line:#303a35;--text:#eff3e9;--muted:#a2b0a6;--human:#91d5aa;--infected:#efc973;--zombie:#f47c60;--removed:#8394ab;--accent:#d5ed9a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font-family:system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;font-size:14px;line-height:1.5}button,input,select{font:inherit}button,a,input,select,summary{touch-action:manipulation}button:focus-visible,a:focus-visible,input:focus-visible,select:focus-visible,summary:focus-visible{outline:2px solid var(--accent);outline-offset:4px}button{cursor:pointer;white-space:nowrap;transition:background .15s;border-radius:6px;font-weight:600;padding:11px 16px}button:disabled{opacity:.45;cursor:default}.primary{background:var(--accent);border:1px solid var(--accent);color:#192015}.primary:hover:enabled{background:#e6ffae}.secondary{background:#242e28;border:1px solid #465344;color:var(--text)}.secondary:hover:enabled{background:#344032}a{color:var(--accent);text-underline-offset:4px}.masthead{display:flex;justify-content:space-between;align-items:center;max-width:1560px;margin:0 auto;padding:30px 42px 24px;border-bottom:1px solid var(--line)}.identity{display:flex;gap:16px;align-items:center}.mark{display:grid;place-items:center;width:48px;height:48px;background:var(--accent);color:#1a2417;border-radius:10px;font-size:30px;font-weight:900}.eyebrow{font:10px/1.5 ui-monospace,SFMono-Regular,monospace;letter-spacing:1.5px;color:var(--muted)}h1{font-size:25px;letter-spacing:-.7px;margin:0;font-weight:650}h2{font-size:23px;letter-spacing:-.7px;margin:6px 0 8px;font-weight:550}h3{font-size:14px;font-weight:600;margin:0}.badge{font:10px ui-monospace,monospace;letter-spacing:1px;color:var(--muted);border:1px solid var(--line);border-radius:20px;padding:10px 13px}.badge span,.live-dot{display:inline-block;width:6px;height:6px;background:var(--human);border-radius:50%;margin-right:7px}main{max-width:1560px;margin:0 auto;padding:28px 42px 36px;display:grid;grid-template-columns:280px minmax(0,1fr);gap:30px;align-items:start}.panel{border:1px solid var(--line);border-radius:9px;background:var(--panel)}.settings{padding:24px}.section-heading p{color:var(--muted);margin:0 0 22px;font-size:13px}.settings h2{font-size:22px}fieldset{border:0;margin:0;padding:0;min-width:0}label{display:block;color:#c8d2c9;font-size:12px;font-weight:500;margin:17px 0 6px}label:first-child{margin-top:0}input[type=number],select{width:100%;border:1px solid #3b483f;background:#111914;border-radius:5px;color:var(--text);padding:9px 10px;min-height:38px}input[type=range]{width:100%;accent-color:var(--accent);margin:2px 0 0}output{float:right;color:var(--accent);font:12px ui-monospace,monospace}small{color:var(--muted);font-size:10px;line-height:1.5}.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:17px}.pair label{margin-top:0}.hint{font-size:11px;color:var(--muted);margin:15px 0 18px;line-height:1.7}.full{width:100%}.observe-note{margin:22px 0 0;border-top:1px solid var(--line);padding-top:17px;color:var(--muted);font-size:11px;line-height:1.8}.observe-note strong{color:var(--text);font-weight:500}.overview{display:flex;justify-content:space-between;align-items:center;margin-bottom:18px}.overview h2{font-size:26px;margin-bottom:0}.status{font:11px ui-monospace,monospace;color:var(--accent);background:#263026;border:1px solid #40503c;border-radius:5px;padding:7px 10px}.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:18px}.metric{border-left:2px solid currentColor;background:#1a211e;border-radius:0 6px 6px 0;padding:12px 16px}.metric span{font:10px ui-monospace,monospace;letter-spacing:1px}.metric strong{display:block;font-size:32px;font-weight:500;line-height:1.35;font-variant-numeric:tabular-nums}.metric small{font-size:10px}.human{color:var(--human)}.infected{color:var(--infected)}.zombie{color:var(--zombie)}.removed{color:var(--removed)}.map-panel{overflow:hidden;background:#131b17}.map-title{display:flex;justify-content:space-between;padding:12px 17px;border-bottom:1px solid var(--line);color:var(--muted);font:10px ui-monospace,monospace;letter-spacing:1px}#world{display:block;width:100%;height:auto;max-height:470px;object-fit:contain}.map-footer{display:flex;gap:10px;justify-content:space-between;padding:11px 17px;border-top:1px solid var(--line);color:var(--muted);font-size:10px}.legend{display:flex;gap:15px;font-size:10px}.controls{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:16px}.button-group{display:flex;gap:8px}.speed-label{display:flex;align-items:center;gap:9px;margin:0;color:var(--muted);font-size:11px}.speed-label select{width:135px;min-height:42px}.message{color:var(--muted);font-size:12px;margin:12px 0 20px;min-height:18px}.message.error{color:var(--zombie)}.analysis-grid{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(190px,1fr);gap:16px}.chart-panel,.event-panel{padding:17px}.chart-heading{display:flex;justify-content:space-between;align-items:center;gap:10px}.chart-heading a{font-size:11px;text-decoration:none}#chart{display:block;width:100%;height:160px;margin-top:12px}.chart-legend{justify-content:center;flex-wrap:wrap;margin-top:8px}.event-panel ol{list-style:none;padding:0;margin:12px 0 0;height:173px;overflow:auto}.event-panel li{font-size:11px;color:#c3cdc5;padding:6px 0;border-bottom:1px solid #28332c}.event-panel time{color:var(--muted);font:10px ui-monospace,monospace;margin-right:12px}.event-panel li.empty{color:var(--muted);border:0;line-height:1.8}.rules{margin-top:16px;padding:13px 17px;color:var(--muted);font-size:12px}.rules summary{cursor:pointer;color:#cdd7ce}.rules p{line-height:1.8;margin-bottom:0}footer{display:flex;justify-content:space-between;gap:18px;max-width:1476px;border-top:1px solid var(--line);margin:0 auto;padding:20px 0 30px;font:10px/1.6 ui-monospace,monospace;color:var(--muted);letter-spacing:.4px}
@media(min-width:1500px){main{grid-template-columns:300px minmax(0,1fr)}}
@media(max-width:1100px){.masthead{padding:24px}main{padding:24px;grid-template-columns:250px minmax(0,1fr);gap:20px}.settings{padding:18px}.controls{flex-wrap:wrap}.speed-label{margin-left:auto}.metric{padding:10px}.analysis-grid{grid-template-columns:1fr}.event-panel ol{height:110px}footer{margin:0 24px}.map-footer{flex-wrap:wrap}.badge{display:none}}
@media(max-width:750px){.masthead{padding:20px}h1{font-size:22px}.eyebrow{font-size:9px}main{display:flex;flex-direction:column;padding:20px;gap:20px}.settings{width:100%;order:2}.workspace{width:100%;order:1}.overview h2{font-size:23px}.metrics{gap:7px}.metric{padding:9px}.metric strong{font-size:27px}.metric span{font-size:8px}.metric small{font-size:8px}.button-group{flex-wrap:wrap}button{font-size:12px;padding:10px 12px}.speed-label{margin-left:0}.map-footer{font-size:9px}.legend{gap:10px}footer{flex-wrap:wrap;margin:0 20px}footer span:last-child{display:none}}
"""

WEB_JS = r""""use strict";

const $ = (id) => document.getElementById(id);
const colors = { human: "#91d5aa", infected: "#efc973", zombie: "#f47c60", removed: "#8394ab" };
const presets = {
  baseline: { infection_probability: 0.45, defense_probability: 0.05 },
  spread: { infection_probability: 0.85, defense_probability: 0.01 },
  defense: { infection_probability: 0.45, defense_probability: 0.35 },
};
let current = null;
let running = false;
let busy = false;
let timer = null;
const replay = window.SIMULATION_REPLAY || null;
let replayCursor = 0;

async function api(path, body) {
  if (replay) {
    if (path === "/api/reset") replayCursor = 0;
    if (path === "/api/step") replayCursor = Math.min(replay.frames.length - 1, replayCursor + 1);
    const frame = replay.frames[replayCursor];
    return { ...frame, config: replay.config, history: replay.frames.slice(0, replayCursor + 1).map(f => f.counts) };
  }
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The request failed.");
  return data;
}

function message(text, error = false) {
  $("message").textContent = text;
  $("message").classList.toggle("error", error);
}

function percentages() {
  $("infection-value").textContent = `${Math.round(Number($("infection_probability").value) * 100)}%`;
  $("defense-value").textContent = `${Math.round(Number($("defense_probability").value) * 100)}%`;
}

function syncFields(config) {
  for (const [name, value] of Object.entries(config)) {
    const field = $(name);
    if (field) field.value = value;
  }
  percentages();
}

function controls() {
  const finished = current && current.status !== "active";
  $("toggle").textContent = running ? "Pause simulation" : "Start simulation";
  $("toggle").disabled = !current || finished || (busy && !running);
  $("step").disabled = !current || running || busy || finished;
  $("reset").disabled = !current || running || busy;
  $("fields").disabled = !!replay || !current || running || busy;
  $("export").setAttribute("aria-label", `Export population data through tick ${current?.tick || 0}`);
}

function pause() {
  running = false;
  clearTimeout(timer);
  controls();
}

function drawWorld(state) {
  const canvas = $("world"), ctx = canvas.getContext("2d");
  const sx = canvas.width / state.config.width, sy = canvas.height / state.config.height;
  ctx.fillStyle = "#131b17";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.strokeStyle = "#203026";
  ctx.lineWidth = 0.6;
  ctx.beginPath();
  for (let x = 0; x <= state.config.width; x++) { ctx.moveTo(x * sx, 0); ctx.lineTo(x * sx, canvas.height); }
  for (let y = 0; y <= state.config.height; y++) { ctx.moveTo(0, y * sy); ctx.lineTo(canvas.width, y * sy); }
  ctx.stroke();
  // Slight ID-based offsets reveal agents sharing a cell without changing model positions.
  for (const agent of state.agents) {
    const x = (agent.x + 0.5) * sx + ((agent.id % 3) - 1) * 2;
    const y = (agent.y + 0.5) * sy + ((Math.floor(agent.id / 3) % 3) - 1) * 2;
    const radius = Math.max(2, Math.min(sx, sy) * 0.22);
    ctx.fillStyle = colors[agent.state];
    ctx.beginPath();
    if (agent.state === "human") ctx.arc(x, y, radius, 0, Math.PI * 2);
    else if (agent.state === "zombie") ctx.rect(x - radius, y - radius, radius * 2, radius * 2);
    else { ctx.moveTo(x, y - radius - 1); ctx.lineTo(x + radius + 1, y); ctx.lineTo(x, y + radius + 1); ctx.lineTo(x - radius - 1, y); ctx.closePath(); }
    ctx.fill();
  }
}

function drawChart(state) {
  const canvas = $("chart"), ctx = canvas.getContext("2d");
  const pad = { left: 44, right: 16, top: 12, bottom: 32 };
  const w = canvas.width - pad.left - pad.right, h = canvas.height - pad.top - pad.bottom;
  const total = state.config.humans + state.config.zombies;
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.font = "17px monospace";
  ctx.fillStyle = "#a2b0a6";
  ctx.strokeStyle = "#303a35";
  for (let i = 0; i <= 3; i++) {
    const y = pad.top + h * i / 3;
    ctx.beginPath(); ctx.moveTo(pad.left, y); ctx.lineTo(pad.left + w, y); ctx.stroke();
    ctx.fillText(String(Math.round(total * (1 - i / 3))), 0, y + 5);
  }
  ctx.fillText("0", pad.left, canvas.height - 6);
  ctx.textAlign = "right";
  ctx.fillText(`${state.config.max_ticks} ticks`, canvas.width - pad.right, canvas.height - 6);
  ctx.textAlign = "left";
  for (const key of Object.keys(colors)) {
    ctx.beginPath(); ctx.strokeStyle = colors[key]; ctx.lineWidth = 2.8;
    state.history.forEach((row, i) => {
      const x = pad.left + w * row.tick / state.config.max_ticks;
      const y = pad.top + h * (1 - row[key] / total);
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.stroke();
  }
  ctx.lineWidth = 1;
}

function render(state) {
  current = state;
  for (const key of Object.keys(colors)) $(`${key}-count`).textContent = state.counts[key];
  $("tick-label").textContent = `TICK ${String(state.tick).padStart(3, "0")} / ${state.config.max_ticks}`;
  $("field-size").textContent = `${state.config.width} × ${state.config.height} cells · shared occupancy`;
  const labels = { active: running ? "RUNNING" : state.tick ? "PAUSED" : "READY", contained: "CONTAINED", overrun: "OVERRUN", time_limit: "TIME LIMIT" };
  $("status").textContent = labels[state.status];
  drawWorld(state);
  drawChart(state);
  $("events").replaceChildren();
  const words = { infected: "new infection(s)", turned: "infected turned into zombies", defended: "zombie(s) removed by defense", decayed: "zombie(s) decayed" };
  for (const event of state.events.slice(0, 16)) {
    const item = document.createElement("li"), time = document.createElement("time");
    time.textContent = `T${String(event.tick).padStart(3, "0")}`;
    item.append(time, `${event.count} ${words[event.kind]}`);
    $("events").append(item);
  }
  if (!state.events.length) {
    const item = document.createElement("li");
    item.className = "empty"; item.textContent = "Events will appear as the model advances.";
    $("events").append(item);
  }
  if (state.status !== "active") {
    pause();
    message({ contained: "Outbreak contained: no zombies or incubating infections remain.", overrun: "Population overrun: all original humans have turned. The run ends here.", time_limit: "Tick limit reached. Active agents remain; the final outcome is unresolved." }[state.status]);
  } else message(running ? "Agents are acting automatically. Pause to inspect or export this run." : "Ready to observe. Start the simulation or advance one tick at a time.");
  controls();
}

async function step() {
  if (busy || !current || current.status !== "active") return;
  busy = true; controls();
  try { render(await api("/api/step", { count: 1 })); }
  catch (error) { pause(); message(error.message + " Check that the Python server is still running.", true); }
  finally { busy = false; controls(); }
}

async function loop() {
  if (!running) return;
  await step();
  if (running) timer = setTimeout(loop, 1000 / Number($("speed").value));
}

$("toggle").addEventListener("click", () => {
  if (running) { pause(); render(current); }
  else { running = true; render(current); loop(); }
});
$("step").addEventListener("click", step);
$("reset").addEventListener("click", () => reset(current.config));
$("infection_probability").addEventListener("input", percentages);
$("defense_probability").addEventListener("input", percentages);
$("preset").addEventListener("change", () => {
  syncFields({ ...current.config, ...presets[$("preset").value] });
  message("Scenario loaded into settings. Choose Apply & reset to start a new experiment.");
});
$("settings").addEventListener("input", () => {
  message("Settings changed. Choose Apply & reset to use them in a new run.");
});
$("settings").addEventListener("submit", (event) => {
  event.preventDefault();
  const config = { ...current.config };
  for (const [name, value] of new FormData($("settings"))) config[name] = Number(value);
  reset(config);
});

if (replay) {
  document.title = "Zombie Simulation | Saved replay";
  document.querySelector(".section-heading h2").textContent = "Recorded conditions.";
  document.querySelector(".section-heading p").textContent = "A recorded model run. Start the replay to inspect what happened.";
  document.querySelector(".observe-note").textContent = "To run new experiments with different settings, launch python3 stage1.py from the project folder.";
  $("apply").textContent = "Settings fixed in saved replay";
  $("export").addEventListener("click", (event) => {
    event.preventDefault();
    const keys = ["tick", "human", "infected", "zombie", "removed"];
    const rows = [keys.join(","), ...current.history.map(row => keys.map(key => row[key]).join(","))];
    const url = URL.createObjectURL(new Blob([rows.join("\n") + "\n"], { type: "text/csv" }));
    const link = document.createElement("a"); link.href = url; link.download = "population.csv";
    link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
}

async function reset(config) {
  if (busy || running) return;
  busy = true; controls();
  try { const state = await api("/api/reset", config); syncFields(state.config); render(state); }
  catch (error) { message(error.message, true); }
  finally { busy = false; controls(); }
}

api("/api/state").then((state) => { syncFields(state.config); render(state); }).catch((error) => {
  message(error.message + " Start the dashboard with python3 stage1.py.", true);
});
"""


STATIC = {"/": (WEB_HTML, "text/html; charset=utf-8"),
          "/style.css": (WEB_CSS, "text/css; charset=utf-8"),
          "/app.js": (WEB_JS, "text/javascript; charset=utf-8")}


# Local dashboard server and data exports


def csv_data(simulation):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=["tick", "human", "infected", "zombie", "removed"],
                            lineterminator="\n")
    writer.writeheader()
    writer.writerows(simulation.history)
    return buffer.getvalue()


class Dashboard(HTTPServer):
    def __init__(self, address):
        self.simulation = Simulation()
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send(self, payload, content_type="application/json; charset=utf-8", code=200):
        data = payload if isinstance(payload, bytes) else payload.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if content_type.startswith("text/csv"):
            self.send_header("Content-Disposition", 'attachment; filename="population.csv"')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in STATIC:
            payload, content_type = STATIC[path]
            self.send(payload, content_type)
        elif path == "/api/state":
            self.send(json.dumps(self.server.simulation.snapshot()))
        elif path == "/api/export.csv":
            self.send(csv_data(self.server.simulation), "text/csv; charset=utf-8")
        else:
            self.send(json.dumps({"error": "Not found."}), code=404)

    def do_POST(self):
        try:
            # Mutations are only accepted from this local dashboard or local scripts.
            origin = self.headers.get("Origin")
            expected = f"http://127.0.0.1:{self.server.server_port}"
            if origin and origin != expected:
                self.send(json.dumps({"error": "Use the local dashboard address."}), code=403)
                return
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Send application/json.")
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4096:
                raise ValueError("Request must contain 1 to 4096 bytes.")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("Request must be a JSON object.")
            path = urlsplit(self.path).path
            if path == "/api/reset":
                # Construct first so invalid settings do not destroy the current run.
                replacement = Simulation(Config(**data))
                self.server.simulation = replacement
            elif path == "/api/step":
                count = data.get("count", 1)
                if type(count) is not int or not 1 <= count <= 100:
                    raise ValueError("count must be an integer from 1 to 100.")
                for _ in range(count):
                    self.server.simulation.step()
            else:
                self.send(json.dumps({"error": "Not found."}), code=404)
                return
            self.send(json.dumps(self.server.simulation.snapshot()))
        except (ValueError, TypeError) as error:
            self.send(json.dumps({"error": str(error)}), code=400)


def export_replay(simulation, path):
    frames = []
    while True:
        snapshot = simulation.snapshot()
        frames.append({
            "tick": snapshot["tick"], "status": snapshot["status"],
            "counts": snapshot["counts"], "events": snapshot["events"],
            "agents": [{k: a[k] for k in ("id", "x", "y", "state")}
                       for a in snapshot["agents"]],
        })
        if simulation.status != "active":
            break
        simulation.step()
    data = json.dumps({"config": asdict(simulation.config), "frames": frames},
                      separators=(",", ":")).replace("<", "\\u003c")
    page = WEB_HTML
    page = page.replace('<link rel="stylesheet" href="/style.css">',
                        "<style>" + WEB_CSS + "</style>")
    page = page.replace('<script src="/app.js" defer></script>', "")
    page = page.replace("</body>", f"<script>window.SIMULATION_REPLAY={data};</script>"
                        + "<script>" + WEB_JS
                        + "</script></body>")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding="utf-8")


# Repeatable experiments


SCENARIOS = {
    "baseline": {},
    "spread": {"infection_probability": 0.85, "defense_probability": 0.01},
    "defense": {"infection_probability": 0.45, "defense_probability": 0.35},
}


def plot(histories, destination):
    colors = {"human": "#177142", "infected": "#a06c00", "zombie": "#bf402a", "removed": "#5f708e"}
    labels = {"baseline": "Baseline outbreak", "spread": "High transmission", "defense": "Stronger defense"}
    pieces = ['<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="790" viewBox="0 0 1080 790">',
              '<rect width="1080" height="790" fill="#f7f9f5"/>',
              '<g font-family="Arial,sans-serif" fill="#17251b">',
              '<text x="45" y="36" font-size="23" font-weight="bold">Zombie Simulation: population dynamics</text>',
              '<text x="45" y="59" font-size="13">Seed 42 · 140 initial humans + 10 zombies · curves stop at the model termination condition</text>']
    for i, (name, rows) in enumerate(histories.items()):
        left, top, width, height = 65, 111 + i * 215, 940, 150
        pieces.append(f'<text x="{left}" y="{top - 15}" font-size="16" font-weight="bold">{labels[name]}</text>')
        for value in (0, 50, 100, 150):
            y = top + height * (1 - value / 150)
            pieces.append(f'<path d="M{left},{y} h{width}" stroke="#dce3d9"/>')
            pieces.append(f'<text x="{left - 10}" y="{y + 4}" text-anchor="end" font-size="11">{value}</text>')
        for tick in (0, 50, 100, 150, 200):
            x = left + width * tick / 200
            pieces.append(f'<text x="{x}" y="{top + height + 19}" text-anchor="middle" font-size="11">{tick}</text>')
        pieces.append(f'<text x="{left + width}" y="{top + height + 35}" text-anchor="end" font-size="11">Simulation tick (shared scale)</text>')
        for key, color in colors.items():
            points = " ".join(f'{left + width * r["tick"] / 200:.2f},{top + height * (1 - r[key] / 150):.2f}' for r in rows)
            pieces.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2.4"/>')
    for i, (key, color) in enumerate(colors.items()):
        x = 250 + 160 * i
        pieces.append(f'<path d="M{x},764 h24" stroke="{color}" stroke-width="3"/><text x="{x + 32}" y="768" font-size="13">{key.title()}</text>')
    pieces.append("</g></svg>")
    destination.write_text("\n".join(pieces) + "\n", encoding="utf-8")


def run_experiments():
    output = ROOT / "experiments"
    output.mkdir(exist_ok=True)
    trials, histories = [], {}
    for name, settings in SCENARIOS.items():
        for seed in range(42, 62):
            sim = Simulation(Config(seed=seed, **settings))
            sim.run()
            trials.append({"scenario": name, "seed": seed, "status": sim.status,
                           **sim.counts(), "peak_zombies": max(r["zombie"] for r in sim.history)})
            if seed == 42:
                histories[name] = sim.history
                (output / f"{name}.csv").write_text(csv_data(sim), encoding="utf-8")
    with (output / "trials.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(trials[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(trials)
    plot(histories, output / "population.svg")
    lines = ["# Stage 1 experiment results", "",
             "Generated by `python3 stage1.py --experiment`. These are measured model outputs, not predictions about a real outbreak.", "",
             "All runs begin with 140 humans and 10 zombies on a 48 × 30 grid. Incubation is 8 ticks, zombie lifetime is 120 ticks, and the tick limit is 400.", "",
             "## One repeatable example (seed 42)", "",
             "| Scenario | Infection chance | Defense chance | End tick | Humans | Infected | Zombies | Removed | Result |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for name, settings in SCENARIOS.items():
        config = Config(**settings)
        row = next(r for r in trials if r["scenario"] == name and r["seed"] == 42)
        lines.append(f'| {name} | {config.infection_probability:.0%} | {config.defense_probability:.0%} | {row["tick"]} | {row["human"]} | {row["infected"]} | {row["zombie"]} | {row["removed"]} | {row["status"]} |')
    lines += ["", "![Population histories for seed 42](population.svg)", "",
              "## Across 20 seeds (42–61)", "",
              "| Scenario | Contained | Overrun | Time limit | Mean humans remaining | Mean end tick |",
              "|---|---:|---:|---:|---:|---:|"]
    for name in SCENARIOS:
        rows = [r for r in trials if r["scenario"] == name]
        ends = [sum(r["status"] == status for r in rows) for status in ("contained", "overrun", "time_limit")]
        lines.append(f'| {name} | {ends[0]}/20 | {ends[1]}/20 | {ends[2]}/20 | {mean(r["human"] for r in rows):.1f} | {mean(r["tick"] for r in rows):.1f} |')
    lines += ["", "The baseline and stronger-defense scenarios change only defense probability. The high-transmission scenario changes both infection and defense, so that comparison does not isolate either effect. Using multiple seeds checks whether the example run is typical in this small sample; it does not establish a universal outcome.", "",
              "Human, infected, zombie, and removed counts always sum to 150. Infected humans remain a separate group until they turn. Removed means a zombie was stopped by defense or reached its lifetime.", "",
              "Each run stops on containment, complete conversion of the human population, or the tick limit. Counts at different ending ticks should not be interpreted as observations at the same elapsed time. The curves use a shared 0–200 tick axis to make timing differences visible; the configured safety limit remains 400.", "",
              "Raw data: [all 60 trials](trials.csv), [baseline history](baseline.csv), [high-transmission history](spread.csv), [stronger-defense history](defense.csv).", ""]
    (output / "RESULTS.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Saved {len(trials)} measured runs to {output}")
    print("\n".join(lines[-12:-5]))


# Built-in verification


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


class MemoryConnection:
    def __init__(self, data):
        self.data = data
        self.output = io.BytesIO()

    def makefile(self, *_):
        return io.BytesIO(self.data)

    def sendall(self, data):
        self.output.write(data)


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.server = SimpleNamespace(server_port=8765, simulation=Simulation())

    def request(self, path, data=None, origin=None):
        method = "POST" if data is not None else "GET"
        body = json.dumps(data).encode() if data is not None else b""
        headers = [f"{method} {path} HTTP/1.0", "Host: 127.0.0.1:8765",
                   "Content-Type: application/json", f"Content-Length: {len(body)}"]
        if origin:
            headers.append(f"Origin: {origin}")
        connection = MemoryConnection(("\r\n".join(headers) + "\r\n\r\n").encode() + body)
        Handler(connection, ("127.0.0.1", 10000), self.server)
        response = HTTPResponse(MemoryConnection(connection.output.getvalue()))
        response.begin()
        payload = response.read()
        return response, payload

    def test_dashboard_and_static_assets(self):
        for path, mime in (("/", "text/html"), ("/style.css", "text/css"),
                           ("/app.js", "text/javascript")):
            response, payload = self.request(path)
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers.get_content_type(), mime)
            self.assertGreater(len(payload), 100)

    def test_step_reset_and_csv(self):
        response, payload = self.request("/api/step", {"count": 5})
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(payload)["tick"], 5)
        response, payload = self.request("/api/export.csv")
        rows = list(csv.DictReader(io.StringIO(payload.decode())))
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[-1]["tick"], "5")
        response, payload = self.request("/api/reset", {"seed": 7})
        self.assertEqual(json.loads(payload)["tick"], 0)

    def test_bad_settings_leave_run_unchanged(self):
        self.request("/api/step", {"count": 2})
        response, _ = self.request("/api/reset", {"humans": -5})
        self.assertEqual(response.status, 400)
        response, payload = self.request("/api/state")
        self.assertEqual(json.loads(payload)["tick"], 2)

    def test_cross_origin_mutation_rejected(self):
        response, _ = self.request("/api/step", {}, origin="https://example.org")
        self.assertEqual(response.status, 403)

    def test_invalid_step_count(self):
        for value in (0, -1, 101, True, "2"):
            with self.subTest(count=value):
                response, _ = self.request("/api/step", {"count": value})
                self.assertEqual(response.status, 400)

    def test_unknown_routes_return_404(self):
        self.assertEqual(self.request("/missing")[0].status, 404)
        self.assertEqual(self.request("/api/missing", {})[0].status, 404)

    def test_non_object_and_unknown_settings_rejected(self):
        for value in ([], {"unknown": 3}):
            self.assertEqual(self.request("/api/reset", value)[0].status, 400)


class ReplayTests(unittest.TestCase):
    def test_replay_embeds_actual_frames_and_all_assets(self):
        sim = Simulation(Config(humans=8, zombies=2, max_ticks=3))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "replay.html"
            export_replay(sim, path)
            html = path.read_text(encoding="utf-8")
        match = re.search(r"window\.SIMULATION_REPLAY=(.*?);</script>", html)
        self.assertIsNotNone(match)
        data = json.loads(match[1])
        self.assertEqual(len(data["frames"]), 4)
        self.assertEqual(data["frames"][0]["counts"]["human"], 8)
        self.assertEqual(data["frames"][-1]["counts"], sim.counts())
        self.assertEqual(data["frames"][-1]["status"], "time_limit")
        self.assertNotIn('<script src=', html)
        self.assertNotIn('<link rel="stylesheet"', html)
        self.assertIn("function drawWorld", html)

    def test_already_terminal_run_exports_single_frame(self):
        sim = Simulation(Config(zombies=0))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "replay.html"
            export_replay(sim, path)
            data = json.loads(re.search(r"window\.SIMULATION_REPLAY=(.*?);</script>", path.read_text())[1])
        self.assertEqual(len(data["frames"]), 1)
        self.assertEqual(data["frames"][0]["status"], "contained")


# Command-line entry point


def run_headless(scenario, seed, output):
    simulation = Simulation(Config(seed=seed, **SCENARIOS[scenario]))
    output.mkdir(parents=True, exist_ok=True)
    export_replay(simulation, output / "replay.html")
    (output / "population.csv").write_text(csv_data(simulation), encoding="utf-8")
    (output / "summary.json").write_text(json.dumps({
        "config": asdict(simulation.config), "status": simulation.status,
        "final": simulation.counts(),
    }, indent=2) + "\n", encoding="utf-8")
    print(f"Result: {simulation.status} at tick {simulation.tick}")
    print(json.dumps(simulation.counts()))
    print(f"Open {(output / 'replay.html').resolve()} to watch the recorded simulation.")


def run_tests():
    suite = unittest.TestSuite()
    for case in (ModelTests, ServerTests, ReplayTests):
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(case))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--headless", action="store_true", help="Run an experiment and save its CSV, JSON, and HTML replay")
    mode.add_argument("--experiment", action="store_true", help="Reproduce the 60-trial scenario comparison")
    mode.add_argument("--test", action="store_true", help="Run the built-in checks")
    parser.add_argument("--scenario", choices=SCENARIOS, default="baseline")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path, default=Path("output"))
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="Do not open a browser automatically")
    args = parser.parse_args()
    if args.test:
        return run_tests()
    if args.experiment:
        run_experiments()
        return 0
    if args.headless:
        try:
            run_headless(args.scenario, args.seed, args.output)
        except ValueError as error:
            parser.error(str(error))
        return 0
    try:
        config = Config(seed=args.seed, **SCENARIOS[args.scenario])
    except ValueError as error:
        parser.error(str(error))
    try:
        server = Dashboard(("127.0.0.1", args.port))
    except OSError as error:
        parser.exit(1, f"Could not start the dashboard: {error}\nTry python3 stage1.py --port 8766\n")
    server.simulation = Simulation(config)
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"Zombie Simulation is running at {url}\nPress Ctrl+C to stop.", flush=True)
    if not args.no_browser:
        threading.Timer(0.4, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSimulation stopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
