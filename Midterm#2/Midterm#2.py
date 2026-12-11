#!/usr/bin/env python3
"""Midterm #2: ontology-controlled development demos. Python 3.10+, no packages.

Run this file to repeat the gates and save results beside it. --run performs
one automatic simulation. The deliberately faulty functions are demo controls.
This is a local, human-mediated AI workflow; it does not call an AI service.
"""

import argparse
import copy
import hashlib
import json
import platform
import random
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KINDS = ["human", "zombie", "removed"]
TRANSITIONS = {"infection": ["zombie", "human", "zombie"],
               "defense": ["human", "zombie", "removed"]}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def load(name):
    return json.loads((ROOT / name).read_text())


def ontology_errors(o):
    """Check the supported ontology against the frozen assignment requirements."""
    errors = []
    required = {"Agent": None, "Human": "Agent", "Zombie": "Agent",
                "Removed": "Agent", "Environment": None, "Event": None}
    if o.get("classes") != required or o.get("states") != KINDS:
        errors.append("R1: classes and exclusive current states must match the vocabulary")
    if o.get("relations") != {"locatedIn": ["Agent", "Environment"],
                              "actor": ["Event", "Agent"], "target": ["Event", "Agent"]}:
        errors.append("R1: relation domains/ranges must match the vocabulary")
    if o.get("transitions") != TRANSITIONS:
        errors.append("R3/R4: infection must change human to zombie; defense removes zombie")
    if o.get("invariants") != ["R1", "R2", "R5", "R6", "R7", "R8"]:
        errors.append("R1/R2/R5/R6/R7/R8: a mandatory invariant is missing")
    c = o.get("parameters", {})
    for key in ("width", "height", "ticks"):
        if type(c.get(key)) is not int or c[key] < 1:
            errors.append(f"R2/R8: {key} must be a positive integer")
    for key in ("humans", "zombies"):
        if type(c.get(key)) is not int or c[key] < 0:
            errors.append(f"R1: {key} must be a nonnegative integer")
    if not errors and c["humans"] + c["zombies"] < 1:
        errors.append("R1: population cannot be empty")
    for key in ("infection", "defense"):
        if type(c.get(key)) not in (int, float) or not 0 <= c[key] <= 1:
            errors.append(f"R3/R4: {key} must lie in [0,1]")
    if type(c.get("contact_radius")) is not int or c["contact_radius"] not in (0, 1):
        errors.append("R9: supported contact radii are 0 and 1")
    return errors


def distance(a, b):
    return max(abs(a[1] - b[1]), abs(a[2] - b[2]))


def move(agents, o, rng):
    """Agent tuples are (id, x, y, kind); all movement reads one snapshot."""
    c, moved = o["parameters"], []
    for uid, x, y, kind in agents:
        if kind != "removed":
            radius, enemy = (4, "zombie") if kind == "human" else (7, "human")
            here = (uid, x, y, kind)
            targets = [a for a in agents if a[3] == enemy and distance(here, a) <= radius]
            if targets and rng.random() < .8:
                target = min(targets, key=lambda a: (distance(here, a), a[0]))
                sign = -1 if kind == "human" else 1
                dx = sign * ((target[1] > x) - (target[1] < x))
                dy = sign * ((target[2] > y) - (target[2] < y))
            else:
                dx, dy = rng.randint(-1, 1), rng.randint(-1, 1)
            x, y = max(0, min(c["width"]-1, x+dx)), max(0, min(c["height"]-1, y+dy))
        moved.append((uid, x, y, kind))
    return moved


def advance(agents, o, rng, moving=True):
    c = o["parameters"]
    snapshot = move(agents, o, rng) if moving else list(agents)
    proposals, events = [], []
    for human in snapshot:
        if human[3] != "human":
            continue
        contacts = [z for z in snapshot if z[3] == "zombie"
                    and distance(human, z) <= c["contact_radius"]]
        if contacts:
            zombie = rng.choice(contacts)
            event = ("defense" if rng.random() < c["defense"] else
                     "infection" if rng.random() < c["infection"] else None)
            if event:
                proposals.append((event, human[0], zombie[0]))
    rng.shuffle(proposals)
    current = {a[0]: a for a in snapshot}
    for event, human, zombie in proposals:
        if current[human][3] != "human" or current[zombie][3] != "zombie":
            continue
        actor, target = (human, zombie) if event == "defense" else (zombie, human)
        uid, x, y, _ = current[target]
        current[target] = (uid, x, y, o["transitions"][event][2])
        events.append((event, actor, target))
    return [current[a[0]] for a in snapshot], events


def naive(agents, o, rng, moving=True):
    """Deliberately injected faults: no bounds, probability, defense or snapshot."""
    current = [(i, x+1 if moving else x, y, kind) for i, x, y, kind in agents]
    events = []
    for i, human in enumerate(current):
        if human[3] == "human":
            for zombie in current:
                if zombie[3] == "zombie" and distance(human, zombie) <= 1:
                    current[i] = (*human[:3], "zombie")
                    events.append(("infection", zombie[0], human[0]))
                    break
    return current, events


def stale(agents, o, rng, moving=True):
    """Old implementation with a hard-coded radius: a change-control mutant."""
    old = copy.deepcopy(o)
    old["parameters"]["contact_radius"] = 1
    return advance(agents, old, rng, moving)


def verify_tick(before, after, events, o):
    """Independent runtime checks: reconstruct kinds from the event history."""
    c = o["parameters"]
    old, new = {a[0]: a for a in before}, {a[0]: a for a in after}
    if len(old) != len(before) or len(new) != len(after) or old.keys() != new.keys():
        raise ValueError("R1: agent identities changed")
    live = {uid: a[3] for uid, a in old.items()}
    for uid, x, y, kind in after:
        if kind not in KINDS or not (0 <= x < c["width"] and 0 <= y < c["height"]):
            raise ValueError("R1/R2: invalid state or position")
        if distance(old[uid], new[uid]) > 1 or (old[uid][3] == "removed" and old[uid] != new[uid]):
            raise ValueError("R2/R5: invalid movement")
    for event, actor, target in events:
        if event not in TRANSITIONS or actor not in live or target not in live or actor == target:
            raise ValueError("R3/R4: invalid event relation")
        actor_kind, target_kind, result = TRANSITIONS[event]
        if live[actor] != actor_kind or live[target] != target_kind or old[actor][3] != actor_kind:
            raise ValueError("R3/R4/R6/R7: invalid actor or target state")
        if distance(new[actor], new[target]) > c["contact_radius"]:
            raise ValueError("R9: encounter outside contact radius")
        live[target] = result
    if any(live[uid] != a[3] for uid, a in new.items()):
        raise ValueError("R3/R4: state change has no matching event")


def simulate(o, seed, candidate=advance):
    errors = ontology_errors(o)
    if errors:
        raise ValueError("; ".join(errors))
    c, rng = o["parameters"], random.Random(seed)
    agents = [(i, rng.randrange(c["width"]), rng.randrange(c["height"]),
               "human" if i < c["humans"] else "zombie")
              for i in range(c["humans"] + c["zombies"])]
    initial, trace = agents, []
    for tick in range(c["ticks"] + 1):
        counts = Counter(a[3] for a in agents)
        status = ("Overrun" if not counts["human"] else "Contained" if not counts["zombie"]
                  else "Time limit" if tick == c["ticks"] else "Running")
        trace.append(dict(tick=tick, counts={k: counts[k] for k in KINDS},
                          state_sha256=digest(agents), status=status, events=[]))
        if status != "Running":
            break
        after, events = candidate(agents, o, rng)
        verify_tick(agents, after, events, o)
        trace[-1]["events"] = events  # Events take this snapshot to the next tick.
        agents = after
    return dict(seed=seed, ontology_version=o["version"], ontology_sha256=digest(o),
                initial=initial, final=agents, trace=trace)


def gate(candidate, o):
    # Tests live separately so candidate repairs do not silently change the oracle.
    from checks import check_candidate
    errors = ontology_errors(o)
    tests = [] if errors else check_candidate(candidate, o)
    return dict(candidate=candidate.__name__, ontology_version=o["version"],
                ontology_errors=errors, tests=tests,
                accepted=not errors and bool(tests) and all(t["passed"] for t in tests))


def demos():
    versions = [load(f"ontology_v{i}.json") for i in range(3)]
    cases = [("invalid_ontology", advance, versions[0]),
             ("faulty_baseline", naive, versions[1]),
             ("repaired_v1", advance, versions[1]),
             ("stale_v2", stale, versions[2]),
             ("repaired_v2", advance, versions[2])]
    results = []
    for name, candidate, ontology in cases:
        result = dict(demo=name, **gate(candidate, ontology))
        result["ontology_sha256"] = digest(ontology)
        results.append(result)
        passed = sum(t["passed"] for t in result["tests"])
        print(f"{name}: {'ACCEPT' if result['accepted'] else 'REJECT'} ({passed}/{len(result['tests'])} checks)")
        for error in result["ontology_errors"]:
            print("  " + error)
        for test in result["tests"]:
            if not test["passed"]:
                print(f"  {test['id']}: {test['detail']}")
    expected = [False, False, True, False, True]
    if [r["accepted"] for r in results] != expected:
        raise RuntimeError("A demo gate produced an unexpected decision; release blocked")
    destination = ROOT / "results"
    destination.mkdir(exist_ok=True)
    runs = []
    for o in versions[1:]:
        for seed in range(42, 46):
            run = simulate(o, seed)
            (destination / f"v{o['version']}_seed{seed}.json").write_text(json.dumps(run, indent=2)+"\n")
            last = run["trace"][-1]
            summary = dict(version=o["version"], seed=seed, **last,
                           event_count=sum(len(t["events"]) for t in run["trace"]))
            runs.append(summary)
            print(f"v{o['version']} seed {seed}: tick {last['tick']}, {last['counts']}, "
                  f"{last['status']}, {summary['event_count']} events")
    sources = [p for p in ROOT.iterdir() if p.suffix in (".py", ".json", ".md", ".swift")]
    report = dict(python=platform.python_version(), platform=platform.platform(),
                  provenance="ChatGPT-assisted artifacts; naive/stale are injected faults, not sampled AI responses",
                  source_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(sources)},
                  gates=results, runs=runs)
    (destination / "pipeline.json").write_text(json.dumps(report, indent=2)+"\n")
    print("All expected decisions verified; only passing candidates produced release traces.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="run one validated automatic simulation")
    parser.add_argument("--version", type=int, choices=(1, 2), default=1)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.run:
        ontology = load(f"ontology_v{args.version}.json")
        if not gate(advance, ontology)["accepted"]:
            raise SystemExit("Candidate rejected; simulation blocked")
        result = simulate(ontology, args.seed)
        print(json.dumps(result["trace"][-1], indent=2))
    else:
        demos()
