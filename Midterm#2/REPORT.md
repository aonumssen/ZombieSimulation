# Midterm #2: checking AI-assisted development with an ontology

Anthony Numssen - Zombie Simulation

A program can run and still break the rules of a simulation. A removed zombie might infect someone, or a newly infected human might spread infection too early. This assignment uses an ontology, fixed tests, and runtime checks to catch those mistakes before accepting code.

The demonstration has 40 humans and 10 zombies on a 16 by 12 grid for up to 40 ticks. Humans flee, zombies pursue, and encounters can cause infection or defense. It uses one process and simple neighbor searches, while keeping randomness, competing actions, changing states, and stopping rules. It runs separately from the larger simulation.

## The ontology

The ontology gives the project a shared vocabulary. Agent is the general class; Human, Zombie, and Removed describe its current state. Environment is the grid, and Event is an accepted interaction. An ID tracks the same agent throughout the run. locatedIn links an agent to its environment; actor and target link an event to its participants.

The W3C OWL 2 Primer explains classes, properties, and individuals, along with the difference between open-world and closed-world assumptions. [1] This project uses JSON and custom checks for a small, closed-world model. It does not run an OWL reasoner.

Each transition lists the actor's kind, the target's required kind, and the target's new kind. Infection means zombie-human-zombie. Defense means human-zombie-removed. These definitions let the checks distinguish a legal interaction from an unexplained state change.

The ontology also lists rules and questions linked to tests. For example: can a removed zombie infect anyone? Can a new zombie act in the same tick? What happens when two humans defend against the same zombie?

Three versions show how the model changes. v0 deliberately makes infection produce a removed agent, so it must be rejected. v1 fixes that mistake and allows contact within one cell. v2 requires agents to occupy the same cell. Earlier versions remain available for comparison.

## Every pipeline step

1. Freeze the requirements. Read the assignment and current simulation, choose the smaller demonstration, and label its rules R1-R9. Write the expected behavior before checking code. Output: the rule list and prompt P1.

2. Draft the ontology. Define classes, relationships, transitions, required rules, and questions. Save the incorrect draft as v0 and the corrected draft as v1 so the repair can be inspected. Output: both ontology files and prompt P2.

3. Check the ontology. Verify its vocabulary, transition meanings, required rules, grid size, populations, probabilities, and contact radius. Stop on an error and return to step 2. Fixed transition definitions prevent a code repair from changing what infection means just to pass.

4. Write the acceptance tests. Turn the requirements into small examples with known outcomes. Keep checks.py separate from the code being tested. Include probability endpoints and conflicting encounters, which a normal-looking animation might miss. Output: twelve checks and prompt P3.

5. Build candidate code. Implement movement, encounter proposals, conflict handling, and the runner using the validated ontology. Keep a deliberately faulty candidate for comparison. Output: advance, naive, the acceptance gate, and prompt P4.

6. Run the acceptance gate. Syntax or import errors stop execution. Otherwise, a valid ontology and all twelve passing checks are required. Apply the same test functions to each candidate; the ontology supplies the expected contact distance. Output: a result for every test and an accept/reject decision.

7. Repair from feedback. Identify the failed rule and smallest example that exposes it. Fix the cause, preserve the failure, and repeat the checks. Change a test only when evidence shows its expectation was wrong, and record why. Output: the saved failure, correction record, and prompt P5.

8. Run accepted scenarios. Use seeds 42-45 for each valid ontology. After every tick, check IDs, states, bounds, movement, removed agents, contact distance, and event transitions. Rebuild the resulting states from the event log and reject unexplained changes. Output: eight run records and prompt P7.

9. Test a requirement change. Create v2 with same-cell contact, then repeat ontology checks, candidate checks, and scenarios. Test code that still uses the old radius alongside code that reads the ontology. Check v1 again as well. Output: the v2 comparison and prompt P6.

10. Review and save the evidence. Keep prompts, failures, ontology versions, settings, hashes, event logs, environment details, and reports. Stop if the expected gate decisions or runtime checks fail. Save the assignment under Midterm#2 in GitHub. Output: the submission package and prompt P8.

Failures send the work back to the step that needs repair. Ontology errors return to modeling; behavior errors return to implementation; a mistaken test needs an explained correction. ChatGPT helped prepare the work in one session. Python runs the saved checks and simulations; replaying the workflow does not call a model.

## Rules and checks

| Rule | Required behavior | Checks |
|---|---|---|
| R1 | Keep unique IDs, one current kind, and the same population | T10; runtime IDs and states |
| R2 | Stay inside the grid, move at most one cell per axis, and use the old positions | T7-T8; runtime bounds and speed |
| R3 | Apply legal infection and its probability | T1, T3; ontology and event checks |
| R4 | Try defense before infection and remove the zombie on success | T2-T3; ontology and event checks |
| R5 | Keep removed agents inactive | T6, T12; runtime state checks |
| R6 | Let newly infected agents act on the next tick | T4; snapshot and actor checks |
| R7 | Resolve conflicts using each participant's current state | T5; encounter checks |
| R8 | Run automatically, stop correctly, and repeat a seeded run | T11; stopping and replay checks |
| R9 | Use the ontology's contact radius | T9; runtime distance checks |

Each check covers a different kind of mistake. Ontology validation catches an incorrect definition. Acceptance tests catch observable rule violations in small examples. Runtime checks inspect the transitions that actually occur. Hashes connect saved outcomes to their inputs and source files.

Checking complete IDs is stronger than checking population size alone: a program could replace one agent with another and keep the same count. The event validator also maintains its own kind map, applies the required transitions, and compares that reconstructed state with the candidate's result. A silent change fails even if the population still totals 50.

## Demonstration results

The original runs used Python 3.15.0. results/pipeline.json records their platform and source hashes. Those hashes describe the original saved version; later wording and code-layout edits do not change the archived measurements.

| Candidate and ontology | Result | Passed | Reason |
|---|---|---|---|
| Correct code, invalid v0 | Rejected | Not run | Infection incorrectly produced removed |
| Faulty baseline, v1 | Rejected | 6/12 | Broke defense, zero probability, activation timing, conflicts, removal, and bounds |
| Corrected code, v1 | Accepted | 12/12 | All required checks passed |
| Old radius-1 code, v2 | Rejected | 10/12 | Used adjacent contact when the ontology required the same cell |
| Ontology-driven code, v2 | Accepted | 12/12 | Followed the changed contact rule |

The first run also exposed a mistake in T8. It used seed 1 while expecting both agents to move deliberately. The first two random draws are about 0.134 and 0.847; the second exceeds the 0.8 movement threshold and allows wandering. Seed 3 gives about 0.238 and 0.544, so both agents meet the intended premise. T8 now uses seed 3. The simulation rule stayed the same, and intermediate/ keeps the original test and failure output.

Every scenario started with 40 humans and 10 zombies:

| Version | Seed | End tick | Humans | Zombies | Removed | Result | Events |
|---|---|---|---|---|---|---|---|
| v1 | 42 | 18 | 0 | 37 | 13 | Overrun | 53 |
| v1 | 43 | 24 | 0 | 41 | 9 | Overrun | 49 |
| v1 | 44 | 24 | 0 | 39 | 11 | Overrun | 51 |
| v1 | 45 | 14 | 0 | 42 | 8 | Overrun | 48 |
| v2 | 42 | 40 | 1 | 44 | 5 | Time limit | 44 |
| v2 | 43 | 40 | 3 | 39 | 8 | Time limit | 45 |
| v2 | 44 | 40 | 2 | 39 | 9 | Time limit | 47 |
| v2 | 45 | 30 | 0 | 44 | 6 | Overrun | 46 |

The runs contain 383 accepted events across 230 transitions. Every final population totals 50. Three v2 runs still had humans at the time limit. Four seeds cannot establish a general survival effect, and changing the rule also changes random-number consumption. The raw records keep starting and ending agents, counts, state hashes, and every event. Events at tick t lead to the snapshot at t+1.

## Why these controls help

The comparison workflow accepts AI-generated code after checking only that it runs. That shows that one execution can finish, but it does not show whether infection, removal, or activation timing is correct. The deliberately faulty candidate still produces output when infection probability is zero; T3 catches the mistake.

| Development concern | Checking only that code runs | What this pipeline checks |
|---|---|---|
| Shared meanings | Rules may be interpreted differently | Versioned vocabulary, relationships, and transitions |
| Correct behavior | One scenario finishes | Known outcomes in tests and checked runtime transitions |
| Conflicting actions | Completion does not settle the rules | One proposal per human and current-state checks |
| Changed requirements | An old constant can go unnoticed | A new ontology version and old/new tests |
| Repeatability | Results may lack their context | Seeds, settings, hashes, environment, and traces |
| Useful feedback | A broad request to fix the program | A named rule, failing test, and small example |

The improvement comes from ruling out specific errors. T3 rejects code that ignores probability zero, T5 rejects duplicate accepted defenses, and T9 rejects the old contact radius. The faulty candidates demonstrate that these checks detect those defects. They were intentionally written, so their scores do not measure how often an uncontrolled AI model makes mistakes.

The controls take extra work to define and review. A wrong requirement can still be enforced consistently. AI helped with both code and tests, so their errors can overlap; the T8 mistake shows why test review matters. Passing means the executed cases passed these checks. It is not a proof for every seed or every future change. The validator supports this small model, and extending it requires updating its rules and tests deliberately.

## Repeat the work

Run python3 'Midterm#2/Midterm#2.py' from the repository folder. It checks the five expected gate decisions and recreates eight scenario files. Use --run --seed 42 for one checked simulation, or add --version 2 for same-cell contact.

PROMPTS.md contains the reusable prompts. AI_RECORD.md explains the AI contribution and test correction. The folder also contains the code, tests, ontology versions, original failure, raw results, and both report formats.

## Reference

[1] W3C. OWL 2 Web Ontology Language Primer, Second Edition. 11 December 2012, sections 2-4. https://www.w3.org/TR/owl2-primer/
