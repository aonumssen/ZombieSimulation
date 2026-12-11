# Zombie Simulation

An autonomous zombie outbreak simulation. Humans flee, zombies pursue, and encounters can lead to infection or successful defense. All agents act automatically.

| Stage | Code | Focus |
|---|---|---|
| Stage 1 | [stage1.py](stage1.py) | Small prototype with an observation window |
| Stage 2 | [stage2.py](stage2.py) | Separate assignment: larger populations, SQLite, and parallel processing |
| Combined | [simulation.py](simulation.py) | Complete simulation: visual observation, SQLite, and parallel processing |
| Midterm #1 | [Midterm#1.py](Midterm%231.py) | OOP design separating live simulation state from memory or SQLite storage |

Each file runs independently. Keep `stage2.py` for the Stage 2 assignment and use `simulation.py` as the combined project. All files use the Python standard library; no packages or database server need to be installed.

## Midterm #1

The separate assignment file includes the design explanation at the top. `Simulation` receives a `StateStore` interface with `load()` and `save()` methods. `MemoryStore` keeps an immutable snapshot in a Python object; `SQLiteStore` saves the complete live snapshot to a database after every tick. The agents, environment settings, seed, and current tick are all included. Storage and serialization decisions stay in the storage classes, so switching backends requires no changes to the simulation rules.

Run the demonstration, which checks every state across both backends and verifies a saved run can resume:

```bash
python3 'Midterm#1.py'
python3 'Midterm#1.py' --test
```

To save a checkpoint after 10 ticks and continue it in a second process:

```bash
python3 'Midterm#1.py' --storage sqlite --pause-at 10
python3 'Midterm#1.py' --storage sqlite --resume
```

The default demonstration uses a temporary database. `--storage sqlite` saves to `midterm1.sqlite3`; `--db` selects another file. Each database holds one current run, and starting without `--resume` replaces its checkpoint. Resuming uses the saved settings. `--storage memory` runs in memory only. The assignment keeps Stage 2's movement and encounter rules with one computing process and a smaller default population; it has no observation window.


## Combined simulation

The complete version is in **`simulation.py`**. It combines Stage 1's observation window and population graph with Stage 2's scalable model, worker processes, and SQLite storage. It does not import either stage file.

Run the window with Python 3.10 or newer and Tkinter:

```bash
python3 simulation.py
```

The default is 9,500 humans and 500 zombies, with up to four computing workers. All agents act automatically. Pause pauses observation and simulation time; Reset saves the current run and restarts with the same settings and seed. Closing the window also saves the current run. Interrupted runs are recorded as `Stopped`.

For terminal mode, which does not need Tkinter:

```bash
python3 simulation.py --headless
```

The combined version saves to `simulation.sqlite3` by default. To observe a smaller population with Stage 1's original starting settings:

```bash
python3 simulation.py --humans 100 --zombies 8 --width 48 --height 30 --ticks 300
```

The underlying rules are the parallel model described below, so this preset does not reproduce Stage 1's exact trajectories. Multiple agents can overlap on the display; the population counts include all agents.

Other commands are also self-contained:

```bash
python3 simulation.py --test
python3 simulation.py --benchmark --ticks 30 --db output/combined_experiments.sqlite3
python3 simulation.py --headless --csv output/combined_population.csv
```

Benchmark exports go to `simulation_results/` by default. They are separate from the recorded Stage 2 assignment experiments.

The combined version passed seven check groups, including saved interrupted runs and matching results between frame-by-frame and terminal execution. Separate comparisons with one and four computing processes matched `stage2.py` exactly for the same settings. Native Tkinter windows aborted in the build environment, so the live window and its controls could not be inspected here; model logic, generated image data, and terminal mode were verified.

## Stage 2

Use Python 3.10 or newer. Open a terminal in the downloaded repository and run:

```bash
python3 stage2.py
```

This runs **10,000 agents** for up to 100 ticks, using up to four worker processes. It prints population counts and saves the run to `stage2.sqlite3`. The database is created automatically, and later runs are added without erasing earlier runs.

For a quick demonstration:

```bash
python3 stage2.py --humans 950 --zombies 50 --width 64 --height 64 --ticks 30 --workers 4 --csv output/population.csv
```

For 50,000 agents:

```bash
python3 stage2.py --humans 47500 --zombies 2500 --width 448 --height 448 --ticks 30 --workers 4
```

Use `--workers 1` for the sequential baseline. The default seed is 42; changing `--seed` changes the random choices. The same seed, settings, code, and Python version reproduce the same simulation across worker counts.

Check correctness or repeat the experiments:

```bash
python3 stage2.py --test
python3 stage2.py --benchmark --ticks 30 --db output/experiments.sqlite3
```

The benchmark compares 1, 2, and 4 processes at 1,000, 10,000, and 50,000 agents, with three trials per setting. It writes raw measurements to `stage2_results/runs.csv` and `stage2_results/runs.json`. These files are replaced when the benchmark is repeated; database runs continue to accumulate.

Read [the Stage 2 report](STAGE2_REPORT.md) for the design, measured results, database examples, and a demonstration.

## How Stage 2 works

1. Put active agents into a spatial grid.
2. Search for nearby opponents in parallel.
3. Calculate movement events in parallel, then apply all destinations together.
4. Rebuild the grid at the new positions and calculate encounter proposals in parallel.
5. Resolve proposals in a seeded order and save the tick to SQLite.

Humans detect zombies within four cells; zombies detect humans within seven cells. Agents usually flee or pursue when they detect an opponent and otherwise move randomly. An agent moves at most one cell in each direction per tick. Encounters happen within one cell.

Successful defense removes a zombie. Otherwise, infection may turn the human into a zombie. Newly infected agents first act as zombies on the next tick. Removed zombies stay in the population total but cannot move or infect anyone.

Stage 2 stores agents in a regular list of `(x, y, kind)` tuples. Workers receive a copy of the current agents and neighbor grid, calculate their assigned batch, and return results. The main process applies movement, resolves infections and removals, and writes to SQLite. This keeps updates orderly without shared-memory setup. The combined `simulation.py` retains its original shared-memory implementation.

Stage 2 uses local neighbor searches and simultaneous encounter proposals. If a proposed target zombie has already been removed during resolution, that proposal is skipped. These changes make the larger simulation practical and repeatable, so Stage 2 does not reproduce Stage 1's exact trajectories.

The simulation stops when no humans remain, no zombies remain, or the tick limit is reached. The probabilities are fictional modeling choices.

## Stage 1

The original prototype remains available, with its original explanation and recorded examples in [Stage 1 notes](STAGE1_README.md):

```bash
python3 stage1.py
python3 stage1.py --headless
python3 stage1.py --headless --defense 0.55 --csv output/stage1.csv
```

Stage 1 starts with 100 humans and 8 zombies on a bounded 48 × 30 grid. Its window requires Tkinter; terminal mode does not. Pause and Reset control observation.

On Windows, use `py` instead of `python3` if needed. Each file supports `--help`.
