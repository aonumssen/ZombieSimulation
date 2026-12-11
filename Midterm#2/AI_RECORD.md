# Midterm #2: AI use and development record

The user supplied the assignment and the name Midterm#2. ChatGPT helped read the project, define the ontology, write code and prompts, review execution feedback, and prepare the report in one session. No separate AI API or outside model conversation was used. The project did not independently record the backend model version.

PROMPTS.md contains the supplied task and reusable checkpoint prompts. P1-P8 describe the work; they are not transcripts of eight separate conversations. The saved files are the outputs of that assisted work.

| Checkpoint | Saved evidence | Result |
|---|---|---|
| Requirements and ontology | R1-R9, classes, relationships, rules, and questions | Automatic simulation rules were defined |
| Invalid draft | ontology_v0.json | Rejected: infection produced removed |
| Corrected draft | ontology_v1.json | Required transitions passed |
| First code and tests | Midterm#2.py and intermediate/checks_v0.py | Correct code failed the original T8 fixture |
| Feedback review | intermediate/initial_gate.txt and checks.py | T8's seed was corrected; the simulation rule stayed the same |
| Candidate checks | results/pipeline.json | Faulty baseline passed 6/12; corrected v1 passed 12/12 |
| Changed contact rule | ontology_v2.json, stale, and advance | Old-radius code passed 10/12; corrected v2 passed 12/12 |
| Full runs | Eight results/v*_seed*.json files | Every executed tick passed runtime checks |

T8 originally used seed 1 but expected both agents to choose directed movement. Random(1) starts near 0.134 and 0.847. The second draw exceeds the 0.8 threshold, so wandering was valid. Seed 3 starts near 0.238 and 0.544, which matches the test's intended situation. T8 now uses seed 3. The original fixture and failed output remain in intermediate/.

The naive and stale functions, along with the bad ontology, were deliberately created examples. Their results show which defects the checks catch, not the failure rate of an uncontrolled AI model. No access failure or quota problem required contacting the instructor.

Replaying the program checks saved code and runs simulations. It does not ask a model to generate new code. Reusing the prompts in another model would be a separate experiment. The later repository cleanup shortened explanations and clarified names while preserving the original prompts' requirements, test history, and recorded outcomes.
