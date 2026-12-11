# Midterm#2

Anthony Numssen - Zombie Simulation

This assignment implements a process control pipeline for AI-assisted development using an ontology. The demos show the pipeline rejecting an inconsistent ontology, catching faulty code, accepting a repair, and catching an old rule after an ontology change.

Run everything from the repository folder:

```bash
python3 'Midterm#2/Midterm#2.py'
```

The program needs Python 3.10 or newer and uses only the standard library. It prints gate decisions and simulation outcomes, then replaces its own files in `results/`. No AI account, API key, package installation, or player input is needed to replay the recorded workflow.

For one automatic simulation with a chosen seed:

```bash
python3 'Midterm#2/Midterm#2.py' --run --seed 42
python3 'Midterm#2/Midterm#2.py' --run --version 2 --seed 42
```

| File | Purpose |
|---|---|
| `Midterm#2.py` | Small simulation, ontology checks, candidate gates, and demonstrations |
| `checks.py` | Twelve behavioral tests, kept separate from candidate repairs |
| `REPORT.md` and `Midterm#2.pdf` | Complete pipeline, design argument, comparisons, and actual outcomes |
| `PROMPTS.md` | Assignment transcription and complete reusable prompts for every major checkpoint |
| `AI_RECORD.md` | Honest record of how AI was used and the test-fixture correction |
| `ontology_v0.json` | Preserved invalid ontology draft |
| `ontology_v1.json` | Initial valid ontology: contact within one cell |
| `ontology_v2.json` | Changed ontology: contact requires the same cell |
| `results/pipeline.json` | Gate decisions, individual checks, source hashes, environment, and run summaries |
| `results/v*_seed*.json` | Initial/final agents, per-tick counts and state hashes, and all accepted events |
| `results/console.txt` | Recorded terminal demonstration |
| `intermediate/` | Original test fixture and the first failed gate output |

The model keeps pursuit, fleeing, infection, defense, removal, seeded randomness, snapshot updates, and conflict resolution. For these demos it uses one process and 50 agents. It is a simplified companion to Stage 3; it does not import or replace the earlier assignments. Outcomes should be compared within this version, not treated as exact reproductions of Stage 3.

The faulty baseline and stale implementation are deliberately constructed negative controls. They are not reported as naturally occurring failures from independent AI conversations. The current ChatGPT session supplied the artifacts; the local program replays deterministic validation, not live AI generation. See `AI_RECORD.md` for the distinction.

All material for this assignment is contained in this directory.
