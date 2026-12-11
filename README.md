# Zombie Simulation

An autonomous zombie outbreak simulation. Humans flee, zombies pursue, and encounters can lead to infection or successful defense. All agents act automatically.

| Stage | Code | Focus |
|---|---|---|
| Stage 1 | [stage1.py](stage1.py) | Small prototype with an observation window |
| Stage 2 | [stage2.py](stage2.py) | Larger populations, SQLite, and parallel processing |

Each stage has one self-contained Python file. Stage 2 uses only the Python standard library; no packages or database server need to be installed.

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

Workers share integer arrays through a temporary memory-mapped file. Each worker writes only its assigned destinations and search results. The main process applies infections and removals and performs database writes. This keeps state updates and SQLite transactions orderly.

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
