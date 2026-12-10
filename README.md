# Zombie Simulation — Stage 1

All of the code for this section is in **`stage1.py`**, including the simulation, browser dashboard, experiment tools, and built-in tests. It runs on its own with no supporting code files.

This project models a zombie outbreak as it happens on its own. Humans move around, try to avoid zombies, and sometimes defend themselves. Zombies pursue nearby humans, infections take time to develop, and zombies eventually decay. Those interactions change the population over time.

**This is a simulation, not a playable game.** There is no player character, keyboard movement, combat input, score, or level progression. The dashboard lets you set up an experiment and observe it.

## Run it

You need **Python 3.10 or newer** and a modern browser. There are no packages to install.

Download `stage1.py` using the file’s **Download raw file** button, or download the repository using **Code → Download ZIP** and unzip it. Open a terminal in the folder containing `stage1.py` and run:

```bash
python3 stage1.py
```

On Windows, use `py stage1.py` if `python3` is unavailable. The dashboard opens automatically at **http://127.0.0.1:8765**. Keep the terminal open while using it. Press **Ctrl+C** in the terminal to stop the server.

If the address is already in use:

```bash
python3 stage1.py --port 8766
```

Choose **Start simulation** to observe automatic behavior. **Pause**, **Step +1**, and **Reset run** control observation. Settings take effect when you choose **Apply & reset**. **Export CSV** saves population counts from tick 0 through the current tick.

## Run without a server

This command runs a complete experiment, prints its result, and saves a portable replay:

```bash
python3 stage1.py --headless
```

Open `output/replay.html` in a browser to watch the recorded run. It works without a server or an internet connection. Its conditions are fixed because it is a recording. The same folder contains `population.csv` and `summary.json`.

Other examples:

```bash
python3 stage1.py --headless --scenario defense --seed 42 --output output/defense
python3 stage1.py --headless --scenario spread --seed 7 --output output/spread
```

## What changes during a run?

| Population | What it means | How it changes |
|---|---|---|
| Human | Susceptible, uninfected human | Can become infected after an encounter |
| Infected | Human during incubation | Becomes a zombie after the incubation period |
| Zombie | Active zombie | Can be removed by human defense or decay |
| Removed | Zombie no longer active | Remains in the accounting, but cannot move or infect |

Humans usually flee zombies within four cells. Zombies usually pursue humans within seven cells. Random movement keeps the system from following a single fixed pattern. Nearby encounters, infection delays, defense, and decay interact to produce changing population curves.

The run stops when no infection or zombies remain (**contained**), all humans have turned (**overrun**), or the configured tick limit is reached (**time limit**). A time limit does not imply containment.

## Results you can reproduce

The repository includes 60 completed trials: three scenarios across seeds 42–61. With seed 42:

| Scenario | End tick | Humans remaining | Active zombies | Result |
|---|---:|---:|---:|---|
| Baseline outbreak | 93 | 0 | 135 | Overrun |
| High transmission | 81 | 0 | 148 | Overrun |
| Stronger defense | 184 | 83 | 0 | Contained |

![Recorded population changes for three scenarios](experiments/population.svg)

See [the full results and raw data](experiments/RESULTS.md). Generate them again with:

```bash
python3 stage1.py --experiment
```

These are outcomes of a fictional model. The probabilities are modeling choices, and ticks do not represent a real-world duration. Matching settings, seed, and model code reproduce a run; use the same Python version for exact reproduction.

## Stage 1 requirements

| Assignment requirement | Where this project addresses it |
|---|---|
| Concrete, runnable prototype | `stage1.py` dashboard and headless experiment modes |
| Simple but nontrivial behavior | Autonomous pursuit and fleeing, delayed infection, defense, decay |
| Varying human and/or zombie populations | Four population counters, time-series chart, CSV history |
| Simulation | All agent movement and encounters are decided by the model |

The screenshot supplied for this stage does not specify a programming language, multiplayer features, or parallel processing. This implementation covers Stage 1.

## Project files

| File or folder | Purpose |
|---|---|
| `stage1.py` | All code: model, dashboard, embedded HTML/CSS/JavaScript, exports, experiments, and tests |
| `docs/MODEL.md` | Rules, assumptions, update order, and parameter definitions |
| `experiments/` | Recorded results, charts, and population data |

Only `stage1.py` is required to run the simulation. The other files contain documentation and results.

## Check the code

```bash
python3 stage1.py --test
```

The tests built into `stage1.py` check reproducibility, population accounting, movement bounds, infection timing, defense, decay, stopping rules, request validation, CSV output, and replay export. The HTTP handler checks use in-memory requests so they also work in environments that prohibit opening a port. GitHub Actions runs the tests and checks that the experiment output still matches the committed results.

The local build was checked with Python 3.15. Model runs and HTTP handler tests passed. A live browser/server check was unavailable in the build environment because local listening sockets and local-file browser navigation were blocked. The dashboard's JavaScript was checked separately; visual layout still needs a browser review.

The dashboard keeps one experiment in memory. Multiple tabs connected to the same running server share that experiment; use one tab for observation. Export results before resetting or stopping the server.
