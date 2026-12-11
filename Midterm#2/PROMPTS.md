# Midterm#2 - major prompts

These are complete prompts for replaying the development checkpoints. The assignment below was supplied by the user. P1-P8 were prepared as explicit instructions for this AI-assisted implementation in one ChatGPT turn; they were not sent as eight independent model conversations. Outputs and observed feedback are identified in `AI_RECORD.md`. Provide the named repository files as context when replaying a prompt.

## Assignment supplied by the user

Everything for this assignment should be saved under "Midterm#2".

Design and implement a process control pipeline for the AI-driven development of the Zombie Game Simulation Framework using ontology. Explicitly state every pipeline step and explain its design. Rigorously argue what development aspects are controlled and improved, why the controls are effective, and how they compare with naive AI-driven development. Explicitly provide all major prompts. Demonstrate the pipeline with concrete outcomes; the simulation may be simplified but must remain non-trivial. Free-tier models are allowed. If model limits prevent work, contact Fanchao; if no model is accessible, demos may be omitted only with his permission. Submit design documents and prompts, and upload available demos and intermediate results, especially ontologies, to GitHub.

## P1 - extract requirements and define the scope

Read the assignment and the current stage3.py. Build a small, automatic zombie simulation for this assignment. Preserve humans fleeing, zombies pursuing, bounded movement, infection, defense, removal, one encounter proposal per human, conflict resolution, and newly infected agents waiting until the next tick. Use one process, 40 humans, 10 zombies, a 16 by 12 grid, a 40-tick limit, infection probability 0.55, and defense probability 0.10. Use Python 3.10+ and only its standard library. Freeze requirements R1-R9 with clear meanings and test links. Explain which Stage 3 details are simplified. Do not introduce player controls, rescue missions, levels, or unsupported performance claims. Put every deliverable under Midterm#2.

## P2 - model the ontology and preserve intermediate drafts

Represent the domain in readable JSON with Agent, Human, Zombie, Removed, Environment, and Event classes; Human, Zombie, and Removed specialize Agent at a particular tick. Define locatedIn, actor, and target with their domains and ranges. Give each agent a unique ID, position, and exactly one current kind. Define infection as zombie actor, human target, zombie result; define defense as human actor, zombie target, removed result. State the invariants for bounded movement, population conservation, inactive removed agents, snapshot proposals, next-tick activation, conflict handling, automatic termination, and seeded replay. Add competency questions with expected answers and test links. Preserve ontology_v0.json with a deliberately incorrect infection result of removed as a negative control. Correct it in ontology_v1.json; use contact radius 1. Explicitly describe the representation as a finite closed-world ontology with custom constraints, not an OWL reasoner.

## P3 - build the independent acceptance checks

Use the frozen requirements and ontology_v1.json to write checks.py before accepting a simulation candidate. Include tests for certain infection, certain defense, zero probabilities, no within-tick infection chain, competing defenses, removed immobility, boundary movement, fleeing and pursuit from a snapshot, ontology-driven contact distance, identity conservation, seeded reproducibility, and no removed actor. Use tiny fixtures with independently stated expected outcomes. Apply the identical tests to all candidates, using the selected ontology's radius. Keep probability endpoint checks deterministic. For movement, choose a seed whose two direction decisions actually select directed behavior. Record and explain any correction to a test fixture rather than quietly changing the oracle to accept a candidate.

## P4 - implement candidates and the gate

Implement Midterm#2.py with an ontology validator, an advance function, runtime invariant checks, a simulation runner, and a gate that accepts only when ontology validation and every acceptance test pass. Represent agents as immutable tuples. Separate planning from committing encounters. Read contact radius and transition results from the validated ontology. Shuffle proposals using the run's random generator and skip proposals whose participants no longer have the required states. Preserve a deliberately faulty naive function that ignores probabilities, defense, bounds, removed immobility, and snapshot encounters. Label it as injected faults, not a sampled model answer. Provide no interactive player input. Keep this assignment independent of the previous code files.

## P5 - repair from gate feedback

Run the ontology and candidate gates. Preserve the initial rejection output. For each failure, identify the requirement, minimal failing fixture, cause, and smallest justified correction. Correct candidate code when it violates the rules. Correct a test only when its independent expectation is demonstrably wrong; record the original, evidence, and change. Do not remove a requirement, loosen an assertion to hide a failure, or edit the faulty baseline into the accepted implementation. Repeat the same checks. Report the actual pass counts and rejection reasons, including unexpected failures.

## P6 - demonstrate a controlled rule change

Create ontology_v2.json from v1 by changing only encounter distance from at most one cell to the same cell, with version metadata describing the change. Preserve all other rules. Construct a stale candidate that hard-codes the previous radius of 1. Run the same tests against it under v2 and retain the rejection. Then run the ontology-driven advance candidate against v2 and v1. Require both to pass their version-specific expectations. Explain why this demonstrates semantic change control and why one rule-change demonstration does not prove that every future change will be caught.

## P7 - run the concrete demos and retain evidence

Demonstrate five gates: invalid ontology rejected, faulty baseline rejected, corrected v1 accepted, stale code under v2 rejected, and corrected v2 accepted. Block release if any decision differs from that expectation. For accepted v1 and v2, run seeds 42, 43, 44, and 45 with the frozen parameters. Check identities, states, bounds, movement, removed agents, and event transitions on every tick. Store initial/final agents, per-tick population counts and hashes, all accepted events, ending reasons, source hashes, and the Python/platform version. State exactly which measurements were executed. Do not fabricate model transcripts, independent trials, timing speedups, or statistical claims about AI reliability.

## P8 - explain, review, and publish

Write a clear, natural report explaining every pipeline step, feedback loop, ontology concept, executable control, and limitation. Include a requirement-to-test mapping, concrete gate outcomes, all eight simulation results, and a rigorous comparison with accepting AI output after only checking that it runs. Distinguish designed advantages from measured outcomes. Explain the actual test-fixture correction. Cite the W3C OWL 2 Primer only for general ontology concepts and the closed-world/open-world distinction; do not imply this custom JSON validator implements OWL. Provide an honest AI provenance record. Save a simple readable PDF and Markdown version. Upload the complete Midterm#2 directory, including ontologies, prompts, demos, tests, intermediate failure, and raw results, to the existing ZombieSimulation repository's main code branch.
