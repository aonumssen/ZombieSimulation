# Zombie Simulation — Stage 2

Stage 2 expands the autonomous outbreak simulation to larger populations, adds worker processes, and saves runs in SQLite. All code, checks, and experiment commands remain in `stage2.py`. The default is 9,500 humans and 500 zombies.

The code was simplified from 507 to 343 lines. Agents now use ordinary `(x, y, kind)` tuples instead of shared memory and linked arrays. Detailed phase timers were removed; the benchmark still measures total runtime. The movement and encounter rules are unchanged.

## How it works

Each tick has five steps:

1. Build a neighbor grid from the current agents. Each cell is seven units wide.
2. Divide agents into batches. Workers find nearby opponents and calculate new positions.
3. Collect every batch before applying movement. Then rebuild the grid.
4. Workers calculate encounter proposals from the new positions.
5. The main process resolves proposals and saves population counts and accepted events.

Humans detect zombies within four units and zombies detect humans within seven, measured in each coordinate. They choose the nearest opponent by squared distance, with agent ID breaking ties. Agents have an 80% chance of fleeing or pursuing a detected opponent; otherwise they move randomly. Movement is bounded by the world and is at most one cell in each direction.

Each human can encounter one zombie within one unit. Successful defense removes that zombie. Otherwise, infection may turn the human into a zombie. Newly infected agents first move as zombies on the next tick. Removed agents stay in the total but cannot move or infect anyone.

Proposals are shuffled using a seeded random order. If a proposal involves a human already infected or a zombie already removed, it is skipped. Human, zombie, and removed counts always sum to the starting population. The run ends when no humans remain, no zombies remain, or the tick limit is reached.

## Parallel processing

With more than one worker, `ProcessPoolExecutor` runs batches in separate Python processes using `spawn`. Neighbor searches, movement calculations, and encounter calculations run in workers. One-worker mode calls the same functions directly in the main process.

Workers receive copies of the agent list and grid. They return results without changing the main process's data. The main process waits for each phase to finish before updating agents. This avoids partly updated positions, competing infection changes, and concurrent database writes.

Random choices depend on the seed, tick, agent ID, and phase. Process scheduling therefore does not change the outcome.

The grid limits searches to nearby cells. At similar density, searches take roughly O(N × K), where K is the number of nearby candidates. Heavy crowding can still approach O(N²). Copying the population to workers adds communication time and memory use. This is the tradeoff for removing the shared-memory machinery.

The combined `simulation.py` keeps its original shared-memory implementation and observation window. It runs independently of this simplified Stage 2 file.

## SQLite records

The program creates its database automatically and adds a new run each time.

| Table | Information saved |
|---|---|
| `runs` | Settings, seed, workers, outcome, tick count, total runtime, and final-state checksum |
| `population` | Human, zombie, and removed totals for every tick, including tick zero |
| `events` | Accepted infection and defense events, with actor and target IDs |
| `snapshots` | Each agent's position and type at the beginning and end |

Only the main process writes to SQLite. Each tick is written in one transaction. Existing databases from the earlier Stage 2 version remain usable.

For example:

```sql
SELECT run_id, status, ticks, ROUND(wall_s, 3) AS seconds
FROM runs ORDER BY run_id;

SELECT tick, human, zombie, removed
FROM population
WHERE run_id = (SELECT MAX(run_id) FROM runs)
ORDER BY tick;
```

## Updated experiments

These measurements were rerun using the simplified code. There were **27 runs**: three populations × three process counts × three trials. Trials used seeds 42, 43, and 44. Process-count order rotated between trials, and each comparison used the same settings and seed.

Each population started with 95% humans and 5% zombies. World sizes were 64 × 64, 200 × 200, and 448 × 448, keeping initial density close to 0.25. Runs used 30 ticks, infection 0.55, and defense 0.10.

The machine reported 8 logical CPUs, macOS-26.1-arm64-arm-64bit-Mach-O, and Python 3.15.0. Times are median wall-clock seconds across three trials.

| Agents | 1 process | 2 processes | 4 processes | Speedup with 4 |
|---|---:|---:|---:|---:|
| 1,000 | 0.380 | 0.324 | 0.248 | 1.53× |
| 10,000 | 3.963 | 2.381 | 1.535 | 2.58× |
| 50,000 | 20.489 | 12.793 | 8.379 | 2.45× |

Speedup is the one-process median divided by the four-process median. Timing includes initialization, worker startup and shutdown, simulation, checksums, and population/event/snapshot writes. It excludes CSV export and the final run-metadata update.

The larger workloads benefit from dividing computation between workers. Grid creation, conflict resolution, database writes, and copying data still limit speedup. These results describe this machine and density; three trials do not establish performance on every system.

For each population and seed, both the final-state checksum and the checksum of the entire population/event history matched across worker counts. All 27 runs also matched the corresponding recorded outcomes from the original implementation.

At tick 30, seed 42 produced:

| Starting agents | Humans | Zombies | Removed |
|---|---:|---:|---:|
| 1,000 | 46 | 791 | 163 |
| 10,000 | 484 | 7,719 | 1,797 |
| 50,000 | 2,785 | 38,143 | 9,072 |

The experiment database held 27 runs, 837 population records, 593,520 events, and 1,098,000 snapshot rows. Integrity, foreign-key, and population-total checks passed.

Raw measurements and environment details are in [runs.csv](stage2_results/runs.csv) and [runs.json](stage2_results/runs.json).

## Run and check

```bash
python3 stage2.py
python3 stage2.py --test
python3 stage2.py --benchmark --ticks 30 --db output/experiments.sqlite3
```

The built-in checks cover neighbor searches against brute force, bounded movement, inactive removed agents, encounter conflicts, process-count equivalence across three seeds, repeated database writes, stopping, and invalid settings. Additional comparisons with the original version checked complete states and event histories across ten scenarios/process combinations, including existing-database compatibility.

A smaller demonstration:

```bash
python3 stage2.py --humans 950 --zombies 50 --width 64 --height 64 --ticks 30 --workers 4 --csv output/population.csv
```

Seed 42 ends that run with 46 humans, 791 zombies, and 163 removed. With `--defense 0.55 --ticks 100`, it contains the outbreak at tick 42 with 920 humans, no zombies, and 80 removed. The probabilities are fictional modeling choices.
