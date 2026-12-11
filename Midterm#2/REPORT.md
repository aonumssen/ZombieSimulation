# Midterm#2: controlling AI-assisted development with an ontology

Anthony Numssen - Zombie Simulation

The goal of this assignment is to keep AI-assisted development tied to a clear model of what the simulation means. A program can run without following the intended rules. For example, a zombie might infect someone after it has already been removed, or a new zombie might spread infection before the next tick. This pipeline makes those rules explicit, checks candidate code against them, and records why a candidate is accepted or rejected.

The demonstration uses 40 humans and 10 zombies in a 16 by 12 environment for at most 40 ticks. Humans flee, zombies pursue, encounters may cause infection or defense, and removed zombies become inactive. All agents act automatically. The model uses one process and a straightforward neighbor search to keep the focus on development control. It retains multiple interacting agents, randomness, competing events, state transitions, and termination conditions. It is a smaller companion to Stage 3, not a claim of identical Stage 3 trajectories or parallel performance.

## 1. What the ontology represents

An ontology gives the project a shared vocabulary and relationships with explicit meanings. The W3C OWL 2 Primer describes classes, properties, and individuals as basic ontology concepts. It also distinguishes OWL's open-world interpretation from a closed-world interpretation where missing facts are treated as false. This project uses a small JSON ontology with custom closed-world constraints. It does not implement OWL inference. [1]

Agent is the general class. Human, Zombie, and Removed specialize it within a particular simulation snapshot. An agent can change class between ticks, but it has exactly one current kind. Environment represents the bounded grid, and Event represents an accepted interaction. An agent's ID identifies the same individual across the run. The locatedIn relation connects Agent to Environment. Event.actor and Event.target connect Event to Agent. Each accepted event records its type, actor ID, and target ID.

The transition triples have a fixed interpretation: actor kind, target's required kind, target's resulting kind. Infection is zombie-human-zombie. Defense is human-zombie-removed. These are meaningful relationships, rather than just field names. They determine which state changes are valid. Competency questions ask whether removed agents can infect, when new zombies become active, and how competing defenses are resolved. Each question has an expected answer and a linked check.

ontology_v0.json deliberately gives infection the wrong result, removed. The ontology gate rejects it. ontology_v1.json corrects the result. ontology_v2.json preserves the rules but changes encounter distance from within one cell to occupying the same cell. All three versions are retained so the development process can be inspected.

## 2. Every pipeline step

1. Extract and freeze requirements. Read the assignment and current simulation, identify the smaller demonstration scope, and assign IDs R1-R9. Write expected behavior before accepting a candidate. Output: the requirements below and prompt P1.

2. Draft the ontology. Define classes, individuals, properties, relation domains/ranges, event preconditions/results, invariants, and competency questions. Keep the rejected draft instead of overwriting it. Output: ontology_v0.json and ontology_v1.json; prompt P2.

3. Validate the ontology. Check the required vocabulary, event meanings, mandatory invariant IDs, positive grid/tick values, nonnegative populations, valid probabilities, and supported contact radius. A missing or contradictory definition blocks candidate testing. Return to step 2 with the actual error. The frozen transition requirements prevent an AI repair from redefining infection to make faulty code look correct.

4. Prepare the implementation plan and acceptance oracle. Use the requirements to define small fixtures with independently stated outcomes. Keep checks.py separate from candidate functions. Test probability endpoints and conflicts rather than judging only an animation or final population total. Output: twelve acceptance checks; prompt P3.

5. Generate candidate code. AI assistance supplies movement, snapshot encounter planning, conflict resolution, and the runner. The validated ontology supplies contact distance and transition results. Preserve a deliberately faulty baseline for comparison. Output: advance, naive, and the gate in Midterm#2.py; prompt P4.

6. Execute the candidate gate. A Python syntax/import failure stops execution. For a well-formed ontology, run all twelve behavioral checks against the candidate. The gate accepts only when every check passes. The same check functions evaluate every candidate; the selected ontology determines the expected contact distance. Output: per-test results and an accept/reject decision.

7. Review feedback and repair. Identify the failed rule and minimal fixture, fix the cause, and return to step 3 or step 5. Keep the original failure. A test expectation can be corrected only with an explicit explanation and evidence. Do not remove a requirement to make a candidate pass. Output: the preserved initial failure and correction record; prompt P5.

8. Run accepted scenarios under runtime controls. Run seeds 42-45 for each valid ontology. After every tick, verify IDs, population, states, positions, movement distance, inactive removed agents, contact distance, and legal event transitions. Reconstruct resulting kinds from the accepted event log; reject unexplained changes. Stop when humans or zombies reach zero or the tick limit is reached. Output: eight detailed run records; prompt P7.

9. Process a requirement change. State the new same-cell contact rule, version the ontology, and repeat steps 3-8. Test both the stale implementation and the ontology-driven implementation. Re-run the old version as a regression check. Output: ontology_v2.json and version-specific gate results; prompt P6.

10. Review and archive the evidence. Record Python/platform information, source and ontology hashes, prompts, gate failures, event logs, final states, and the report. Stop release if the five expected demonstration decisions do not occur or any scenario raises a runtime violation. Upload the assignment directory to GitHub. Output: the complete Midterm#2 package; prompt P8.

These steps form a feedback loop. Ontology errors return to modeling; behavior failures return to implementation; an incorrect test fixture receives a documented oracle correction. Successful tests lead to scenario execution and evidence preservation. The pipeline is human-mediated: ChatGPT created the artifacts in this session, while local Python applies deterministic gates. Replaying the program does not call an AI service.

## 3. Requirements and executable controls

| Rule | Required meaning | Main checks |
|---|---|---|
| R1 | Stable unique IDs, one current kind, conserved population | T10; runtime identity/state checks |
| R2 | Bounded movement, one cell per axis, fleeing/pursuit from a snapshot | T7-T8; runtime bounds/speed checks |
| R3 | Legal infection and infection probability | T1, T3; ontology gate and event reconstruction |
| R4 | Defense precedes infection and removes a zombie | T2-T3; ontology gate and event reconstruction |
| R5 | Removed agents remain inactive | T6, T12; runtime removed-state checks |
| R6 | Newly infected agents first act next tick | T4; snapshot proposals and runtime actor checks |
| R7 | Resolve competing proposals using current eligibility | T5; proposal resolution and runtime event checks |
| R8 | Automatic execution, bounded stopping, seeded replay | T11; terminal-status and scenario verification |
| R9 | Encounter eligibility follows the versioned contact radius | T9; runtime distance checks |

The controls work at different points. Ontology validation catches a bad definition before code receives it. Behavioral tests expose observable rule violations in small examples. Runtime checks validate each executed transition in larger scenarios. Hashes and versioned files associate outcomes with the artifacts that produced them. None replaces the others: a reproducible program may still be wrong, and a correct vocabulary alone does not guarantee correct event handling.

Population conservation is an example of a stronger runtime condition: the complete set of IDs must match before and after a tick, with no duplicates. Checking only the number of agents would miss deletion and replacement. For events, the validator applies fixed transition preconditions to a separate live-kind map and compares the reconstructed kinds with the candidate's result. This catches silent state changes even when the population total remains 50.

The acceptance claim is conditional and precise: with the frozen gate and oracle unchanged, a failing checked predicate prevents the demo from producing its successful release record. Every archived simulation tick passed the runtime predicates. This is evidence for the executed cases, not a proof covering every possible seed or all possible future code.

## 4. Concrete demonstration outcomes

These results were executed locally with Python 3.15.0. The exact platform string and source hashes are in results/pipeline.json.

| Candidate and ontology | Outcome | Checks passed | Concrete reason |
|---|---|---|---|
| Correct code, invalid v0 ontology | Rejected | Not run | Infection produced removed instead of zombie |
| Deliberately faulty baseline, v1 | Rejected | 6/12 | Failed defense, zero probability, next-tick activation, conflict handling, removed immobility, and bounds |
| Corrected code, v1 | Accepted | 12/12 | Every acceptance check passed |
| Stale radius-1 code, v2 | Rejected | 10/12 | Failed the chain fixture and adjacent-contact expectation under radius 0 |
| Ontology-driven code, v2 | Accepted | 12/12 | Same-cell rule applied successfully |

The first development run also found an error in T8. The fixture used seed 1 while assuming both agents would choose directed movement. Its second random draw is approximately 0.847, which correctly selects wandering under the model's 0.8 threshold. Seed 3 gives approximately 0.238 and 0.544, so both direction decisions have the intended premise. T8 was changed to request seed 3 explicitly. The simulation rule stayed unchanged. intermediate/checks_v0.py and intermediate/initial_gate.txt preserve the original evidence.

Every full run started with 40 humans and 10 zombies. Counts below are humans, zombies, and removed agents at termination.

| Version | Seed | Ending tick | Humans | Zombies | Removed | Ending reason | Events |
|---|---|---|---|---|---|---|---|
| v1 | 42 | 18 | 0 | 37 | 13 | Overrun | 53 |
| v1 | 43 | 24 | 0 | 41 | 9 | Overrun | 49 |
| v1 | 44 | 24 | 0 | 39 | 11 | Overrun | 51 |
| v1 | 45 | 14 | 0 | 42 | 8 | Overrun | 48 |
| v2 | 42 | 40 | 1 | 44 | 5 | Time limit | 44 |
| v2 | 43 | 40 | 3 | 39 | 8 | Time limit | 45 |
| v2 | 44 | 40 | 2 | 39 | 9 | Time limit | 47 |
| v2 | 45 | 30 | 0 | 44 | 6 | Overrun | 46 |

There were 383 accepted events across 230 simulated transitions. Each final population totals 50. The same-cell rule left humans alive at the time limit in three of these four runs. That observation describes this small fictional model. Four paired seeds do not establish a general survival effect; the different rules also change random-number consumption, so individual random events are not perfectly paired between versions.

The raw files retain the starting and ending agents, every tick's population counts and state hash, and all accepted events. Events attached to tick t lead from that snapshot to tick t+1. The initial agents and seed allow the entire trajectory to be reproduced with the recorded version.

## 5. Comparison with naive AI-driven development

For this comparison, the naive workflow means asking an AI for code and accepting it after checking that it runs. A smoke run establishes that some execution completes; it does not establish the meaning of infection, whether removed agents act, or when newly infected agents become eligible. In the constructed baseline, infection still occurs when its probability is zero. The program produces output, but T3 rejects that behavior directly.

| Development aspect | A smoke-run workflow establishes | This pipeline adds |
|---|---|---|
| Shared meanings | Whatever the generated code happens to implement | Versioned classes, relations, transitions, and required vocabulary |
| Rule correctness | Successful execution of one scenario | Targeted independent expectations and runtime event reconstruction |
| Conflicting actions | No guarantee from completion alone | One proposal per human and eligibility checks during commit |
| Requirement changes | Old constants may keep working unnoticed | New ontology version and old/new regression fixtures |
| Reproducibility | A final answer without enough context | Seeds, parameters, environment information, source hashes, and traces |
| Feedback | Broad requests such as "fix it" | A failed rule, named test, and minimal counterexample |

The reasoning behind improvement is specific: each extra control rules out a class of otherwise acceptable bad outputs. T3 rules out certain implementations that ignore probability zero; T5 rules out duplicate accepted defenses; T9 rules out the stale contact radius. The negative controls demonstrate those detection capabilities. They do not measure the failure rate of an unconstrained AI model, because the faulty candidates were intentionally authored rather than sampled from independent conversations.

The costs are additional modeling, tests, records, and review. A wrong requirement can be enforced consistently, and AI assistance supplied both implementation and tests here, so their errors may be correlated. The initial fixture mistake shows that test review matters too. This validator supports the documented small vocabulary and rules; extending the domain requires deliberate changes to the validator and oracle. It is not a general ontology reasoner, an automated AI agent, a proof of correctness, or a performance benchmark.

## 6. Reproduction and submitted evidence

From the repository folder, run python3 'Midterm#2/Midterm#2.py'. It repeats all five gate cases, verifies their expected decisions, and recreates the eight run records. A nonzero exit blocks the expected release path. Run with --run --seed 42 for one validated simulation, or add --version 2 for the changed rule.

PROMPTS.md provides all major checkpoint prompts. AI_RECORD.md explains the actual AI contribution and preserved feedback. The assignment directory contains code, tests, ontologies, intermediate failure evidence, raw outcomes, and both readable report formats. GitHub keeps the development artifacts available for inspection and reuse.

## Reference

[1] W3C. OWL 2 Web Ontology Language Primer, Second Edition. W3C Recommendation, 11 December 2012, sections 2-4. https://www.w3.org/TR/owl2-primer/
