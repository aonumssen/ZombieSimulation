# Model design

The question behind this prototype is: how do local encounters and different defense conditions change the human and zombie populations? The model treats each human and zombie as an individual agent. There is no player deciding their actions.

## Environment and state

The default environment is a bounded 48 × 30 grid. Agents can share cells. There are no walls, supplies, births, cures, or reinforcements. A tick is one model update, not a real unit of time.

Each agent has a unique ID, a cell position, and a state. Infection and zombie conversion also record the tick when they happened.

| State change | Rule |
|---|---|
| Human → infected | A nearby encounter fails the defense check, then passes the infection check |
| Infected → zombie | `current_tick - infected_at >= incubation_ticks` |
| Zombie → removed by decay | `current_tick - zombie_since >= zombie_lifetime` |
| Zombie → removed by defense | A susceptible human succeeds in a defense check during an encounter |

Infected humans still move as humans. They cannot defend or infect others. They never recover. Removed zombies remain in the agent list for accounting, but they no longer move, appear on the field, or participate in encounters.

For every recorded tick:

```text
human + infected + zombie + removed = initial humans + initial zombies
```

The human counter excludes infected humans. To count everyone who has not yet turned, add human and infected.

## One tick, in order

1. **Check whether the run has ended.** Calls made after termination leave the run unchanged.
2. **Advance the clock.** Increase the tick by one.
3. **Age the population.** Existing zombies reaching their lifetime become removed. Infected humans reaching the incubation period become zombies. Newly converted zombies do not act until the following tick.
4. **Build spatial indexes.** Put current humans and active zombies into four-cell buckets so each agent can look up nearby agents.
5. **Plan movement.** Calculate every destination from the same positions, before moving any agent. An agent may stay or move to an adjacent cell, including diagonally, while remaining inside the boundary.
6. **Apply all moves.** Commit the planned destinations together.
7. **Find encounters.** Rebuild the zombie index using the new positions. A susceptible human can encounter a zombie in the same cell or an adjacent cell, including diagonally.
8. **Resolve encounters.** Shuffle susceptible humans using the seeded generator. Each human selects one nearby active zombie at random and gets at most one encounter that tick. Defense is checked first. Success removes that zombie. Otherwise infection is checked. A zombie can encounter multiple humans, but a zombie already removed by an earlier encounter is excluded from later encounters.
9. **Record the outcome.** Append the four population counts and tick to history. Keep the most recent 40 event summaries for the dashboard.
10. **Evaluate the stopping condition.** The next state is active, contained, overrun, or at the time limit.

Movement uses a shared snapshot. Encounter resolution is sequential in a newly shuffled order. That choice avoids consistently giving low IDs the first defense attempt, while keeping results repeatable. It does not claim that all encounters happen simultaneously.

## Movement choices

Distances used to score destinations are squared Euclidean distances. Perception and adjacency use a square neighborhood: the maximum horizontal or vertical separation must be within the radius. Equal-scoring moves are chosen randomly.

| Agent | Perception | Directed action | Otherwise |
|---|---|---|---|
| Human or infected | Zombies within 4 cells | With probability 0.75, choose a move maximizing the distance to the nearest perceived threat | Choose a legal move randomly |
| Zombie | Humans or infected within 7 cells | With probability 0.85, move toward the nearest perceived target; equal-distance targets are ordered by ID | Choose a legal move randomly |

Both groups move at most one cell in each direction per tick. Zombies can chase infected humans, but contact does not infect them again. These simple rules create local pursuit, clusters, and boundary pressure without a player or scripted population totals.

## Parameters

| Parameter | Default | Valid range | Meaning |
|---|---:|---|---|
| `humans` | 140 | Integer 0–1000 | Initial susceptible humans |
| `zombies` | 10 | Integer 0–200 | Initial zombies |
| `infection_probability` | 0.45 | 0–1 | Conditional infection probability after failed defense |
| `defense_probability` | 0.05 | 0–1 | Probability of removing the selected zombie in an encounter |
| `incubation_ticks` | 8 | Integer 1–100 | Delay from infection to conversion |
| `zombie_lifetime` | 120 | Integer 1–500 | Time a zombie can remain active after conversion |
| `max_ticks` | 400 | Integer 1–2000 | Run length limit |
| `seed` | 42 | Integer 0–4294967295 | Seed used by the model's private random generator |
| `width`, `height` | 48, 30 | Integer 8–100 each | Grid size; configurable through Python or the API |

At least one initial agent is required. Browser settings use the first eight parameters; the default field size remains fixed there. Probabilities are not percentages in the Python API: 0.45 means 45%.

For a human who actually has an encounter, the infection probability is `(1 - defense_probability) * infection_probability`. There is no probability check at all when no zombie is nearby.

## Stopping rules

Containment means both the infected and zombie populations are zero. A run with infected humans must continue even if the last current zombie has been removed. Overrun means the human and infected populations are both zero: all original humans have turned. The simulation ends there, without waiting for the remaining zombies to decay. If neither outcome occurs by the limit, the result is unresolved at the time limit.

## Why this meets Stage 1

The population curves are outputs of individual movements and encounters. They are not preset animations or formulas that force the counts to change. Infection delays create a separate incubating population. Defense and decay reduce active zombies. The recorded experiments show that changing conditions can substantially change both timing and outcome.

The entire implementation is in `stage1.py`. Its model, embedded browser display, experiment tools, replay exporter, and tests are organized within that single file. The same `Simulation` class powers every mode, keeping observations tied to the same rules. No separate Python modules or web files are needed.

Spatial buckets reduce the amount of searching in ordinary sparse populations. They do not guarantee linear complexity: a dense cluster can still produce quadratic work. This stage runs sequentially and makes no claim of parallel speedup.

## Limits and interpretation

Agents have perfect knowledge within a small square radius, no obstacles, and no long-term planning. Both groups share the same maximum movement speed. Defense uses independent probability checks rather than ammunition or injuries. Starting positions are independently sampled and can overlap. These are deliberate simplifications for a runnable prototype.

The scenarios are illustrative choices. The high-transmission preset changes both infection and defense; its comparison with baseline cannot identify the effect of one parameter alone. The stronger-defense preset changes only defense. The 20 seeds provide a small repeatable sample, not a calibrated statistical forecast.

Playback speed only changes the delay between observation steps. It does not enter the model's random choices or probability rules. The same seed, parameters, code, and Python version produce the same trajectory regardless of playback speed.
