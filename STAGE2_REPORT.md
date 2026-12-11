# Stage 2

Stage 2 expands the prototype to larger populations. It uses nearby grid cells to find opponents, splits movement and encounter calculations between worker processes, and saves each run in SQLite.

```bash
python3 stage2.py
python3 stage2.py --test
python3 stage2.py --humans 950 --zombies 50 --width 64 --height 64 --ticks 30 --workers 4 --csv population.csv
```

The default is 9,500 humans, 500 zombies, a 200 by 200 grid, and 100 ticks. Use `--workers 1` for a sequential run. All agents act automatically.

## One tick

1. Group active agents by nearby grid cells.
2. Give workers batches of agents to move. They read the same positions.
3. Apply all movement, then rebuild the grid.
4. Let workers propose encounters from those new positions.
5. Shuffle proposals using the seed. Apply valid proposals and save the tick.

Humans detect zombies within four cells; zombies detect humans within seven. They usually flee or pursue and otherwise wander. Movement is at most one cell per direction per tick. Contact happens within one cell. Successful defense removes a zombie; otherwise infection may turn a human into a zombie. A removed zombie stays inactive, and a new zombie first acts on the next tick.

Each agent is an `(x, y, kind)` tuple. Workers receive the current list and grid, then return their results. The parent updates positions, resolves competing encounters, and writes the database. A proposal is skipped if its target zombie was already removed. This keeps worker counts from changing the result. Local searches are faster than checking every opponent, though crowded areas can still be expensive.

## Stored data

`stage2.sqlite3` is created automatically. New runs are added to it. `runs` records settings and results, `population` records each tick, `events` records accepted encounters, and `snapshots` records starting and ending agents. Writes for a tick share one transaction. CSV export includes the full population history.

```sql
SELECT run_id, status, ticks, ROUND(wall_s, 3) AS seconds
FROM runs ORDER BY run_id;

SELECT tick, human, zombie, removed FROM population
WHERE run_id = (SELECT MAX(run_id) FROM runs)
ORDER BY tick;
```

## Recorded experiments

The original experiment used 27 runs: three populations, three worker counts, and seeds 42-44. Each run lasted 30 ticks, started with 5% zombies, and used infection 0.55 and defense 0.10. Grid sizes were 64 by 64, 200 by 200, and 448 by 448. Worker order rotated between trials.

The machine reported Python 3.15.0, macOS 26.1 on arm64, and 8 logical CPUs. The table gives median wall-clock seconds and the one-worker time divided by the four-worker time.

| Agents | 1 worker | 2 workers | 4 workers | Four-worker speedup |
|---|---:|---:|---:|---:|
| 1,000 | 0.380 | 0.324 | 0.248 | 1.53x |
| 10,000 | 3.963 | 2.381 | 1.535 | 2.58x |
| 50,000 | 20.489 | 12.793 | 8.379 | 2.45x |

Times include setup, worker startup and shutdown, simulation, hashing, and database writes. They exclude CSV export and the final metadata update. Copying data, building grids, resolving conflicts, and writing the database limit the speedup. These are measurements of the recorded code on that machine, not promises for every system or later edit.

Every population and seed produced matching final-state and event-history hashes across worker counts. Seed 42 ended at tick 30 with:

| Starting agents | Humans | Zombies | Removed |
|---|---:|---:|---:|
| 1,000 | 46 | 791 | 163 |
| 10,000 | 484 | 7,719 | 1,797 |
| 50,000 | 2,785 | 38,143 | 9,072 |

The experiment database contained 27 runs, 837 population rows, 593,520 events, and 1,098,000 snapshot rows. Database integrity, foreign keys, and population totals passed their checks. [CSV measurements](stage2_results/runs.csv) and [full records](stage2_results/runs.json) preserve the original evidence.

Repeat the experiment with:

```bash
python3 stage2.py --benchmark --ticks 30 --db output/experiments.sqlite3
```

For the 1,000-agent example above, seed 42 ends with 46 humans, 791 zombies, and 163 removed. Setting `--defense 0.55 --ticks 100` contains that outbreak at tick 42 with 920 humans and 80 removed. The probabilities describe a fictional model.

The built-in checks cover neighbor searches, movement, conflicts, matching worker results, database writes, stopping, and invalid settings. The repository cleanup also compared complete states and event histories with the earlier code.
