# Zombie Simulation — Stage 1

A simple, autonomous zombie outbreak simulation. **All code is in `stage1.py` (186 lines).** Humans and zombies act automatically; the observer cannot control individual agents.

## Run

Use Python 3.10 or newer with Tkinter, which is included with the standard Python installer for macOS and Windows. Download `stage1.py`, open a terminal in its folder, and run:

```bash
python3 stage1.py
```

The window shows agents moving, population counts, and a population history graph. **Pause** and **Reset** control observation. Green dots are humans and orange dots are zombies. Removed zombies disappear from the field but remain in the counts.

To run entirely in the terminal, without Tkinter or a window:

```bash
python3 stage1.py --headless
```

To try stronger defense or export the population data:

```bash
python3 stage1.py --defense 0.55
python3 stage1.py --headless --csv population.csv
```

On Windows, use `py` instead of `python3` if needed. Run `python3 stage1.py --help` for the available settings.

## Rules

- Start with 100 humans and 8 zombies on a bounded 48 × 30 grid.
- Humans usually flee nearby zombies; zombies usually pursue nearby humans. Otherwise, agents move randomly.
- Every agent moves at most one cell per direction per tick. All destinations are calculated before moves are applied.
- Each human can encounter one adjacent zombie per tick. Successful defense removes that zombie; otherwise, infection may turn the human into a zombie immediately.
- Newly infected zombies begin pursuing humans on the next tick. Removed zombies cannot move or infect anyone.
- Stop when all humans have turned, no zombies remain, or 300 ticks have elapsed.

Human + zombie + removed counts always equal the initial population. There are no player controls, scores, or levels. The probabilities are fictional modeling choices.

## Recorded examples

All three examples use seed 42 and otherwise default settings.

| Defense probability | End tick | Humans | Zombies | Removed | Outcome |
|---|---:|---:|---:|---:|---|
| 0.10 | 65 | 0 | 84 | 24 | Overrun |
| 0.35 | 300 | 32 | 6 | 70 | Time limit; unresolved |
| 0.55 | 45 | 93 | 0 | 15 | Contained |

The same seed, settings, code, and Python version reproduce the same run. The terminal mode prints population counts every 10 ticks and at termination; CSV export includes every tick.

The prototype satisfies Stage 1 through runnable autonomous behavior and changing human and zombie populations. Verification covered 12 checks, including 20 seeds for population totals, movement bounds, and stopping rules. The native window could not be verified in the build environment; the model and terminal mode were exercised successfully.
