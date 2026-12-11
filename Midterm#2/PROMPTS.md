# Midterm #2: development prompts

These prompts describe the checkpoints used for the AI-assisted work. They were prepared in one session, not sent as eight separate conversations. AI_RECORD.md explains what actually happened. Include the named project files when reusing a prompt.

## Assignment supplied by the user

Save everything under Midterm#2. Design and implement a process control pipeline for AI-driven development of the Zombie Simulation using an ontology. State every step and explain the design. Explain what the controls improve and compare them with accepting AI code without those controls. Provide all major prompts and concrete demonstrations. The simulation may be smaller but must remain non-trivial. Free-tier models are allowed. If access limits prevent work, contact Fanchao; omit demos for lack of AI access only with his permission. Submit the documents, prompts, demos, intermediate results, and ontologies in GitHub.

## P1: requirements and scope

Read the assignment and stage3.py. Build a smaller automatic simulation that keeps fleeing, pursuit, bounded movement, infection, defense, removal, one encounter proposal per human, conflict handling, and next-tick activation. Use one process, 40 humans, 10 zombies, a 16 by 12 grid, 40 ticks, infection 0.55, and defense 0.10. Use Python 3.10+ and its standard library. Define requirements R1-R9 and link them to tests. Explain what was simplified. Keep all files under Midterm#2. Do not add player controls, levels, rescue missions, or unmeasured performance claims.

## P2: ontology versions

Write readable JSON for Agent, Human, Zombie, Removed, Environment, and Event. Define the locatedIn, actor, and target relationships and their domains and ranges. Give every agent a stable ID, position, and one current kind. Infection requires a zombie actor and human target and produces a zombie. Defense requires a human actor and zombie target and removes the zombie. Include the movement, population, removal, snapshot, activation, conflict, stopping, and replay rules, plus questions with answers and linked tests. Save a deliberately incorrect v0 in which infection produces removed, then correct it in v1 with contact radius 1. Explain that this is a small closed-world model with custom checks, not an OWL reasoner.

## P3: acceptance tests

Write checks.py from the requirements before accepting a candidate. Cover certain infection, certain defense, zero probabilities, no same-tick infection chain, competing defenses, removed immobility, bounds, snapshot movement, contact radius, conserved IDs, seeded replay, and inactive removed actors. Use small examples with known outcomes. Apply the same functions to every candidate, using the chosen ontology's radius. For directed movement, pick a seed whose draws actually choose that behavior. Preserve and explain any correction to a mistaken test.

## P4: candidate code

Implement Midterm#2.py with ontology validation, advance, runtime checks, a runner, and an acceptance gate. Use immutable agent tuples. Plan encounters from a snapshot before applying them. Read contact radius and resulting states from the validated ontology. Shuffle proposals with the run's random generator and skip participants whose kinds have changed. Keep a deliberately faulty naive function that ignores probabilities, defense, bounds, removed immobility, and snapshot rules. Label its defects honestly. Accept code only when the ontology and every test pass. Keep the assignment independent and automatic.

## P5: repair from feedback

Run the checks and keep the first failure output. For each failure, identify the rule, smallest failing example, cause, and necessary repair. Fix code when the code is wrong. Change a test only when evidence shows its expectation is wrong, and explain the correction. Keep the original faulty candidate. Repeat the same checks without deleting requirements or weakening assertions to hide failures. Report actual pass counts and unexpected results.

## P6: changed requirements

Create ontology_v2.json by changing contact from within one cell to the same cell. Keep the other rules. Add a stale candidate that still uses radius 1, then run the same checks under v2 and keep its rejection. Check advance under both v1 and v2. Explain what this shows about catching an outdated rule, and why it does not prove that every future change will be caught.

## P7: demonstrations and evidence

Show five outcomes: invalid ontology rejected, faulty candidate rejected, repaired v1 accepted, stale v2 rejected, and repaired v2 accepted. Stop if those expectations fail. Run accepted v1 and v2 with seeds 42-45 and the fixed settings. Check IDs, states, bounds, movement, removed agents, and transitions every tick. Save initial/final agents, counts, hashes, events, stopping reasons, source hashes, and Python/platform details. Report only executed measurements. Do not invent conversations, independent AI trials, speedups, or reliability statistics.

## P8: report and submission

Write a natural report explaining every step, feedback, ontology concept, control, and limitation. Include the requirement-to-test table, five gate outcomes, all eight runs, comparison with accepting code after a smoke test, and the actual fixture correction. Separate expected advantages from measured results. Cite the W3C OWL 2 Primer for ontology concepts and open/closed-world assumptions; do not claim this validator implements OWL. Include an accurate AI record. Save Markdown and a simple PDF, then upload the full Midterm#2 folder, including intermediate files and raw results, to ZombieSimulation's main branch.
