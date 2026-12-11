"""Behavioral oracles for Midterm #2. Keep fixed while repairing candidates."""
import copy
import random


def check_candidate(candidate, ontology):
    results = []

    def run(agents, *, infection=1, defense=0, moving=False, seed=1):
        o = copy.deepcopy(ontology)
        o["parameters"].update(infection=infection, defense=defense, width=8, height=8)
        return candidate(agents, o, random.Random(seed), moving)

    def check(test_id, description, test):
        try:
            assert test(), description
            results.append(dict(id=test_id, passed=True, detail=description))
        except Exception as exc:
            results.append(dict(id=test_id, passed=False, detail=str(exc) or type(exc).__name__))

    pair = [(0, 3, 3, "human"), (1, 3, 3, "zombie")]
    check("T1", "R3: infection changes exactly one human into a zombie",
          lambda: run(pair)[0][0][3] == "zombie" and len(run(pair)[1]) == 1)
    check("T2", "R4: certain defense removes the zombie and preserves the human",
          lambda: [a[3] for a in run(pair, defense=1)[0]] == ["human", "removed"])
    check("T3", "R3/R4: zero probabilities produce no state change or event",
          lambda: run(pair, infection=0) == (pair, []))
    chain = [(0, 1, 3, "human"), (1, 2, 3, "human"), (2, 0, 3, "zombie")]
    expected = ["zombie", "human", "zombie"] if ontology["parameters"]["contact_radius"] else ["human", "human", "zombie"]
    check("T4", "R6: newly infected agents cannot infect another human in the same tick",
          lambda: [a[3] for a in run(chain)[0]] == expected)
    conflict = [(0, 3, 3, "human"), (1, 3, 3, "human"), (2, 3, 3, "zombie")]
    check("T5", "R7: two defense proposals against one zombie commit only one event",
          lambda: len(run(conflict, defense=1)[1]) == 1 and run(conflict, defense=1)[0][2][3] == "removed")
    removed = [(0, 7, 7, "removed")]
    check("T6", "R5: removed agents stay fixed and generate no events",
          lambda: run(removed, moving=True) == (removed, []))
    check("T7", "R2: edge movement remains within the environment over 20 seeds",
          lambda: all(0 <= a[1] < 8 and 0 <= a[2] < 8
                      for seed in range(20) for a in run([(0, 7, 7, "human")], moving=True, seed=seed)[0]))
    motion = [(0, 3, 3, "human"), (1, 1, 3, "zombie")]
    check("T8", "R2: a seeded human flees and a zombie pursues using the old positions",
          lambda: [a[1] for a in run(motion, infection=0, moving=True, seed=3)[0]] == [4, 2])
    adjacent = [(0, 3, 3, "human"), (1, 2, 3, "zombie")]
    wanted = "zombie" if ontology["parameters"]["contact_radius"] == 1 else "human"
    check("T9", "R9: adjacent encounter obeys this ontology's contact radius",
          lambda: run(adjacent)[0][0][3] == wanted)
    check("T10", "R1: identities and population are preserved",
          lambda: [a[0] for a in run(conflict)[0]] == [0, 1, 2])
    check("T11", "R8: a seed reproduces both movement and event order",
          lambda: run(conflict, moving=True, seed=42) == run(conflict, moving=True, seed=42))

    def no_removed_actor():
        agents = [(0, 3, 3, "human"), (1, 3, 3, "removed")]
        return run(agents) == (agents, [])

    check("T12", "R5: a removed zombie cannot infect a human", no_removed_actor)
    return results
