# Midterm#2 - AI use and development record

The user supplied the assignment image and the name Midterm#2. ChatGPT acted as the development assistant during this session: it read the current project, designed the ontology and controls, authored the code and prompts, interpreted local execution feedback, and prepared the report. No separate model API, paid-model experiment, or external AI conversation was used. The exact backend model version is not independently recorded by this project.

`PROMPTS.md` preserves the supplied task and explicit checkpoint instructions for reproduction. P1-P8 describe the work performed in this single session. They are reusable prompts, not a verbatim log of separate user/model message exchanges. The generated files themselves are the concrete AI-assisted outputs.

| Checkpoint | Output | Observed outcome |
|---|---|---|
| Scope and vocabulary | R1-R9 in the report; ontology classes, relations, axioms, and questions | Preserved automatic simulation behavior from the current project |
| Ontology draft | `ontology_v0.json` | Rejected because infection incorrectly produced removed |
| Ontology repair | `ontology_v1.json` | Required transition definitions validated |
| Code and oracle | `Midterm#2.py`, original `intermediate/checks_v0.py` | First gate run rejected the correct candidate on T8 |
| Feedback review | `intermediate/initial_gate.txt`, final `checks.py` | Corrected T8's random seed; simulation rule stayed the same |
| Candidate validation | `results/pipeline.json` | Faulty baseline 6/12; correct v1 12/12 |
| Change control | `ontology_v2.json`, `stale` and `advance` functions | Stale candidate 10/12; correct v2 12/12 |
| Scenario evidence | Eight `results/v*_seed*.json` files | Every executed tick passed the runtime checks |

The first T8 fixture used seed 1 but expected both agents to choose directed movement. Python's `Random(1)` starts with about 0.134 and 0.847. The model chooses directed movement only below 0.8, so the second agent was allowed to wander. The expectation was wrong for that seed. Seed 3 starts with about 0.238 and 0.544, so both agents choose directed movement. T8 now requests seed 3 explicitly. The original file and failed console output are retained. This was a test-fixture repair based on evidence, not a simulation change or a weakened rule.

The `naive` and `stale` candidates are intentionally faulty controls authored in this session. They demonstrate that the gates detect selected defects. Their scores do not estimate the probability that an uncontrolled AI system would produce those defects. The rejected ontology draft is also deliberately constructed. There was no AI-access failure or model quota condition requiring a message to the instructor.

Running the program repeats validation and simulation using the saved artifacts. It does not regenerate code with an AI model. A student can reuse P1-P8 in another accessible model and compare new artifacts against the same controls; that would be an additional experiment, not one claimed here.
