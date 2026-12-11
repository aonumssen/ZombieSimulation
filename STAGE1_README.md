# Stage 1

`stage1.py` is the first prototype. Humans and zombies move and interact on their own while the window shows the outbreak and a population graph.

```bash
python3 stage1.py
python3 stage1.py --headless
python3 stage1.py --defense 0.55
python3 stage1.py --headless --csv population.csv
```

Use Python 3.10 or newer. The window needs Tkinter; terminal mode does not. On Windows, `py` can replace `python3`. `--help` lists the settings.

## Rules

The starting population is 100 humans and 8 zombies on a 48 by 30 grid. Humans usually flee nearby zombies, and zombies usually pursue humans. Otherwise they wander. Each agent moves at most one cell in each direction per tick. All moves are planned before any positions change.

A human can encounter one adjacent zombie per tick. Successful defense removes the zombie. Otherwise, infection may turn the human into a zombie. New zombies first act on the next tick. Removed zombies cannot move or infect anyone.

The run stops when no humans remain, no zombies remain, or 300 ticks have passed. Human, zombie, and removed counts always add up to the starting population. Pause stops time; Reset repeats the current setup and seed.

## Recorded examples

These runs used seed 42 and otherwise default settings:

| Defense chance | End tick | Humans | Zombies | Removed | Result |
|---|---:|---:|---:|---:|---|
| 0.10 | 65 | 0 | 84 | 24 | Overrun |
| 0.35 | 300 | 32 | 6 | 70 | Time limit |
| 0.55 | 45 | 93 | 0 | 15 | Contained |

The same seed and settings reproduce a run with the same code and Python version. Terminal mode prints every ten ticks and at the end; the CSV includes every tick. Model checks covered movement, totals, and stopping. The native window was not visually reviewed in the development environment.
