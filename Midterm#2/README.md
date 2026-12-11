# Midterm #2

This assignment checks AI-assisted development against an ontology and a fixed set of tests. The examples reject a bad ontology, catch faulty code, accept a repair, and catch an old rule after the ontology changes.

```bash
python3 'Midterm#2/Midterm#2.py'
python3 'Midterm#2/Midterm#2.py' --run --seed 42
python3 'Midterm#2/Midterm#2.py' --run --version 2 --seed 42
```

Use Python 3.10 or newer. The first command repeats all demonstrations and replaces the generated files in results/. The other commands run one checked simulation. Replaying the saved workflow needs only the Python standard library.

| File | Contents |
|---|---|
| Midterm#2.py | Simulation, ontology checks, acceptance gate, and demonstrations |
| checks.py | Twelve small tests applied to every candidate |
| REPORT.md and Midterm#2.pdf | Pipeline, explanation, comparison, and measured results |
| PROMPTS.md | Assignment and reusable prompts for each checkpoint |
| AI_RECORD.md | How AI helped and why the first movement test was corrected |
| ontology_v0.json | Deliberately incorrect draft |
| ontology_v1.json | Corrected rules; contact within one cell |
| ontology_v2.json | Updated rules; contact only in the same cell |
| results/ | Gate decisions, run traces, events, hashes, and recorded console output |
| intermediate/ | Original test fixture and its first failed run |
| build_pdf.swift | Optional macOS script to export the report |

The demonstration has 50 automatic agents and one computing process. It keeps fleeing, pursuit, infection, defense, removal, competing encounters, and seeded randomness. It runs separately from the other assignments.

ChatGPT helped create the saved work. The faulty candidates were written deliberately to test the checks; they are not samples from separate AI conversations. See AI_RECORD.md for the development history. Original result records keep the hashes of the files used at that time. Later readability edits were checked against the same outcomes.
