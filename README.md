# Zombie Simulation

This project simulates a zombie outbreak. Civilians look for protection, fighters decide when to attack or retreat, and doctors treat injured humans. Everyone acts automatically. You watch the outbreak and compare what happens under different conditions.

The main project's concentration is **Artificial Intelligence and Autonomous Decision-Making**. It uses simple decision trees based on health, danger, and nearby help.

## Run the main simulation

Use Python 3.10 or newer. Open a terminal in the repository folder and run:

```bash
python3 simulation.py
```

The window needs Tkinter. To run in the terminal instead:

```bash
python3 simulation.py --headless
```

For a smaller outbreak that is easier to watch:

```bash
python3 simulation.py --humans 30 --zombies 3 --width 32 --height 20
```

On Windows, `py` can replace `python3`. The simulations use Python's standard library, so no extra packages or database server are needed.

## What happens in a run

The default starts with 500 humans and 75 zombies on a 48 by 30 grid and stops after at most 500 ticks. The humans include 350 civilians, 100 fighters, and 50 doctors. A tick is one round of decisions, movement, and encounters.

| Human role | Starting share | What they do | Color |
|---|---:|---|---|
| Civilian | 70% | Flee, seek treatment, follow a fighter, or join other humans | Green |
| Fighter | 20% | Attack, retreat, seek treatment, or protect others | Blue |
| Doctor | 10% | Choose patients, heal, retreat from danger, or regroup | Cyan |

Humans start with 100 health. A successful bite takes away 35 health. At zero health, the human becomes a zombie. Doctors restore 25 health to one nearby patient per tick, up to 100. They can treat civilians, fighters, and other doctors. They cannot treat themselves or turn zombies back into humans. Yellow humans have 35 health or less; orange agents are zombies.

Fighters have a 20% chance of defeating a zombie during contact. Other humans have a 10% defense chance. Failed defense can lead to a bite. These numbers are settings for a fictional model.

Each launch picks a fresh random seed. Starting positions, roles, movement, and encounters vary. The seed also sets the outbreak's bite chance between 35% and 95%. Humans win when no zombies remain. Zombies win when no humans remain. A run that reaches the tick limit with both sides alive has no winner. Wins are never forced to alternate.

Pause stops simulation time. Reset saves the current run and starts another outbreak. Closing the window saves the run too. Use `--seed` to repeat a particular outbreak; Reset then repeats that same setup.

## Change the settings

```bash
python3 simulation.py --seed 42
python3 simulation.py --fighter-fraction 0.30 --doctor-fraction 0.15
python3 simulation.py --infection 0.55 --fighter-defense 0.30
python3 simulation.py --headless --csv population.csv
python3 simulation.py --help
```

Fighter and doctor shares must total at most 1. Both round down to whole agents, and the remaining humans are civilians. `--infection` fixes bite chance while the other random choices still vary unless a seed is supplied.

The default decision mode is `adaptive`. Use `--decision-mode basic` to compare it with the earlier behavior. [AI decisions and examples](AI_DECISIONS.md) explains the rules and shows the recorded comparison.

## Files and assignments

| File | Purpose |
|---|---|
| [simulation.py](simulation.py) | Main simulation, observation window, AI decisions, and saved runs |
| [tests/test_simulation.py](tests/test_simulation.py) | Checks for movement, decisions, health, storage, and worker processes |
| [experiments.py](experiments.py) | Performance experiments called by `--benchmark` |
| [stage1.py](stage1.py) | First small prototype; [notes](STAGE1_README.md) |
| [stage2.py](stage2.py) | Larger populations, parallel processing, and SQLite; [report](STAGE2_REPORT.md) |
| [stage3.py](stage3.py) | Parallel event resolution, experiments, and study proposal |
| [Midterm#1.py](Midterm%231.py) | The same simulation rules with memory or SQLite storage |
| [Midterm#2](Midterm%232/README.md) | Ontology, development checks, prompts, report, and demonstrations |

The assignment files keep their own rules. They run separately from the main simulation, so their results can differ from the newer AI model.

## Saved data and checks

Runs are added to `simulation.sqlite3`. `runs` stores settings and outcomes, `population` stores totals, `human_status` stores role and injury counts, `events` stores accepted encounters, `decisions` stores action counts, and `snapshots` stores starting and ending agents. Older main-simulation databases are extended without deleting their records. Older snapshots have empty role and health fields when those values were never recorded.

The CSV includes population, role, and injury counts for every tick. Multiple agents can overlap on the display; the counters include all agents.

```bash
python3 simulation.py --test
python3 stage2.py --test
python3 stage3.py --test
python3 'Midterm#1.py' --test
python3 'Midterm#2/Midterm#2.py'
python3 simulation.py --benchmark --ticks 30 --db output/experiments.sqlite3
```

The main checks compare complete states and event histories across one, two, and four workers. They also cover treatment, changing decisions, saved interrupted runs, and older database layouts. The native window has not been visually checked in the development environment; terminal runs and generated frames have been checked.

Benchmark output goes to `simulation_results/`. Stage 2 and Stage 3 measurements are kept in their own result folders. Recorded timing results describe the machine and code version that produced them.
