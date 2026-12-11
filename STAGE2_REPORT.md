# Zombie Simulation — Stage 2

Stage 2 expands the autonomous simulation from Stage 1 so it can handle a much larger population. The main additions are a spatial grid, worker processes, and a SQLite database. All simulation code, correctness checks, and experiment commands are in `stage2.py`.

The default run starts with 9,500 humans and 500 zombies. I also tested populations of 1,000 and 50,000. Agents still make their own decisions; the person running the program chooses settings and observes the results.

## Design

Each tick follows these steps:

1. **Build the neighbor grid.** The main process places active agents into cells that are seven units wide. Each cell stores a linked list of agent IDs. Removed zombies are left out.
2. **Find nearby opponents in parallel.** Workers divide the agents into groups and search only the cells that overlap each agent's detection range. Humans look within four units and zombies within seven, measured in each coordinate. The closest opponent is selected by squared distance, with agent ID breaking ties.
3. **Process movement events in parallel.** Workers calculate the next positions. An agent has an 80% chance of fleeing or pursuing a detected opponent; otherwise, it chooses a random move. Workers write destinations to separate arrays, so nobody reads a partly updated position.
4. **Apply movement and rebuild the grid.** The main process waits for all workers, applies the destinations together, and rebuilds the grid at the new positions.
5. **Process encounter events in parallel.** Workers find zombies within one unit of each human, choose one contact, and calculate defense and infection outcomes. Successful defense proposes removing the zombie. Otherwise, infection can propose turning the human into a zombie.
6. **Resolve proposals.** The main process shuffles the proposals in a reproducible order and applies valid changes. If a target zombie has already been removed, a later proposal involving it is skipped. Each human proposes at most one encounter, and newly infected agents begin acting as zombies on the next tick.
7. **Save the tick.** A single database writer records population totals and accepted infection or defense events. The simulation stops when no humans remain, no zombies remain, or the time limit is reached.

The workers are separate Python processes, created through `ProcessPoolExecutor` with the `spawn` start method. Neighbor finding and event calculations both run in worker processes when `--workers` is greater than one. The one-process baseline calls the same functions directly in the main process. The two- and four-process settings use that many computing workers plus the main coordinator.

A temporary memory-mapped file holds the shared integer arrays and grid. Workers receive the mapping's path once when they start. Each worker writes only the search results and destinations for its assigned agents; positions and population types stay unchanged while a parallel phase is running. Waiting for every worker between phases keeps those reads consistent. The temporary file is closed and deleted after the run.

Random choices use seeds derived from the run seed, tick, agent ID, and event phase. Scheduling a worker earlier or later therefore does not change an agent's choices. Proposal resolution also uses a fixed seed. This makes comparisons across process counts meaningful.

The grid avoids scanning the whole opposing population for every agent. Building it takes O(N) work. Searches take roughly O(N × K), where K is the average number of nearby candidates. At a similar population density, K should stay reasonably bounded. Heavy crowding can still push the worst case toward O(N²). Grid building, conflict resolution, and database writes remain sequential, which limits the possible speedup.

Stage 2 keeps Stage 1's basic behaviors but changes two details. Detection searches directly within the local range, and encounter proposals use a consistent snapshot before resolution. A human whose chosen zombie was removed does not select another target during that tick. These rules make parallel work predictable; the two stages are not expected to produce identical trajectories.

## Database

SQLite is included with Python, so there is no separate server to set up. The program creates the database automatically and adds a new run instead of replacing previous runs.

| Table | Saved information |
|---|---|
| `runs` | Settings, seed, process count, outcome, timings, and final-state checksum |
| `population` | Human, zombie, and removed counts for every tick, including tick zero |
| `events` | Accepted infection and defense events, with actor and target IDs |
| `snapshots` | Every agent's position and type at the beginning and end of a run |

An agent's ID is its array index and stays the same throughout a run. Snapshots are saved at the beginning and end to avoid writing every position on every tick. Population records and events preserve the intermediate history. A run that ends at tick zero needs only one snapshot.

Only the main process uses the SQLite connection. Tick data is written in transactions, and multiple rows are inserted in batches. This avoids competing worker writes and database locking.

These example queries inspect a generated database:

```sql
SELECT run_id, status, ticks, ROUND(wall_s, 3) AS seconds
FROM runs ORDER BY run_id;

SELECT tick, human, zombie, removed
FROM population
WHERE run_id = (SELECT MAX(run_id) FROM runs)
ORDER BY tick;

SELECT kind, COUNT(*) AS accepted_events
FROM events
WHERE run_id = (SELECT MAX(run_id) FROM runs)
GROUP BY kind;
```

The benchmark database is generated locally by the experiment command. The repository includes portable CSV and JSON exports rather than the large database file.

## Experiments and results

The benchmark completed **27 measured runs**: three population sizes × three process counts × three trials. Trials used seeds 42, 43, and 44. Within each trial, every process count used the same seed and settings. Process-count order rotated between trials to reduce order effects.

Each population started with 95% humans and 5% zombies. The worlds were 64 × 64, 200 × 200, and 448 × 448, keeping the initial density close to 0.25 agents per location. Every measured run completed 30 ticks, with infection 0.55 and defense 0.10.

Measurements were taken on macOS 26.1, ARM64, with Python 3.15.0 and eight reported logical CPUs. Times below are the median of three trials, in seconds.

| Total agents | 1 process | 2 processes | 4 processes | Speedup with 4 |
|---|---:|---:|---:|---:|
| 1,000 | 0.498 | 0.385 | 0.291 | 1.71× |
| 10,000 | 5.034 | 2.867 | 1.713 | 2.94× |
| 50,000 | 25.721 | 13.977 | 7.863 | 3.27× |

Speedup is the one-process median divided by the four-process median. These are wall-clock measurements that include state allocation, worker startup and shutdown, simulation work, database creation and writes, and mapping cleanup. CSV export, command-line parsing, and the final small update to the run's timing metadata are excluded.

At 50,000 agents, the median phase measurements were:

| Timed work | 1 process | 4 processes |
|---|---:|---:|
| Neighbor searches and both grid builds | 12.851 s | 4.094 s |
| Movement and encounter processing, including contact searches | 12.524 s | 3.396 s |
| Database work | 0.217 s | 0.219 s |

Worker startup is charged to the first neighbor-search call. Phase timers do not account for every part of the total, such as initialization, checksums, and shutdown. Medians are also calculated separately for each column.

The larger population benefited more from parallel processing because there was more calculation to divide between workers. Four processes reduced the 50,000-agent runtime by about 69%. The speedup stayed below four because some work is sequential and processes also require coordination. SQLite time remained similar because database writes use one writer.

For every population and seed, the final positions and agent types matched across process counts. A second checksum covering every population record and the full accepted event sequence also matched. This checks more than the final population total.

The following are the actual populations at tick 30 for seed 42:

| Initial agents | Humans | Zombies | Removed |
|---|---:|---:|---:|
| 1,000 | 46 | 791 | 163 |
| 10,000 | 484 | 7,719 | 1,797 |
| 50,000 | 2,785 | 38,143 | 9,072 |

The outbreak remained unresolved at the 30-tick limit in all of these examples. Reaching that limit is reported as “Time limit.”

These results show what happened on this machine with these settings. Three trials give a useful comparison, but they do not establish performance on every machine, at every density, or with every disease setting. The timing comparison uses the optimized Stage 2 algorithm in all modes; it does not isolate the grid's improvement over Stage 1's whole-population search.

The experiment database contained 27 runs, 837 population records, 593,520 accepted events, and 1,098,000 snapshot rows. SQLite integrity and foreign-key checks passed. This confirms the database handled the scaled runs as well as the demonstrations.

Raw measurements and machine information are in [runs.csv](stage2_results/runs.csv) and [runs.json](stage2_results/runs.json).

## Demonstration and checks

Run a short demonstration:

```bash
python3 stage2.py --humans 950 --zombies 50 --width 64 --height 64 --ticks 30 --workers 4 --db output/demo.sqlite3 --csv output/population.csv
```

With seed 42, the recorded counts were:

| Tick | Humans | Zombies | Removed |
|---|---:|---:|---:|
| 0 | 950 | 50 | 0 |
| 10 | 704 | 246 | 50 |
| 20 | 330 | 547 | 123 |
| 30 | 46 | 791 | 163 |

Increasing defense changes the outcome:

```bash
python3 stage2.py --humans 950 --zombies 50 --width 64 --height 64 --ticks 100 --workers 4 --defense 0.55 --db output/demo.sqlite3
```

That run contained the outbreak at tick 42, with **920 humans, 0 zombies, and 80 removed**. Both runs were saved in the same database under different run IDs. The captured terminal output is in [demo.txt](stage2_results/demo.txt), with every tick exported to [demo_population.csv](stage2_results/demo_population.csv) and [defense_population.csv](stage2_results/defense_population.csv).

The default 10,000-agent command was also exercised. With seed 42 and defense 0.10, it ended as Overrun at tick 47, with 0 humans, 8,124 zombies, and 1,876 removed. Its full history is in [default_population.csv](stage2_results/default_population.csv).

Run the checks and repeat the benchmark with:

```bash
python3 stage2.py --test
python3 stage2.py --benchmark --ticks 30 --db output/experiments.sqlite3
```

All five check groups passed. They cover grid results against brute-force neighbor sets, matching one/two/four-process results across three seeds, database integrity and repeated runs, bounded movement and inactive removed agents, defense/infection conflicts, settings validation, and stopping when a population is initially empty. The benchmark additionally verified process-count equivalence for all nine population/seed combinations.
