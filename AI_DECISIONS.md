# AI and Autonomous Decision-Making

The main question is: **How do decisions based on health, danger, and nearby help change an outbreak?**

The simulation uses decision trees: each agent checks its situation and chooses an action. The rules react to the current tick. They do not train a model or call an AI service.

## Decisions

| Agent | Priorities |
|---|---|
| Fighter | Seek a safer doctor when injured. Retreat when critically hurt or outnumbered. Otherwise attack a visible zombie. When there are no enemies, approach a civilian or doctor to provide protection. |
| Doctor | Retreat from immediate danger. Seek another doctor when injured. Choose a patient based on injury and danger. Otherwise follow a healthy fighter or join other humans. |
| Civilian | Escape immediate danger. Seek a safer doctor when injured. Otherwise flee visible zombies, follow a healthy fighter, or join a group. |
| Zombie | Chase the nearest detected human, or wander when none is detected. |

Humans seek treatment at 65 health or less when a doctor is available and no zombie is within one cell. Non-fighters retreat before seeking help when a zombie is within two cells. Fighters retreat at 35 health or less, or when zombies within three cells outnumber healthy fighters in that area. A healthy supporting fighter has more than 35 health.

Doctors score each patient as `health + 40 * nearby_zombies`. Known zombies within two cells of the patient add danger. Lower scores have priority; distance and agent ID break ties. A safer rescue can take priority over a badly injured patient, and that choice can change when the danger clears.

Fighters and doctors detect zombies within seven cells; civilians detect them within four. Humans look for allies within seven cells. An agent follows its decision 80% of the time and otherwise wanders. When it reaches someone it is following or helping, it holds within one cell on the deliberate movement branch.

Every agent plans from the same snapshot. Workers plan separate batches, and the parent applies movement together. Contact is handled afterward, so a retreating human can still defend and a doctor can still treat an adjacent patient. New zombies become active on the next tick.

## Compare the two modes

`adaptive` uses these decisions. `basic` keeps the earlier behavior: fighters pursue, civilians flee, and doctors prioritize injuries without weighing danger.

Run both with the same seed and settings:

```bash
python3 simulation.py --headless --humans 190 --zombies 10 --width 28 --height 28 --ticks 300 --seed 2 --decision-mode basic
python3 simulation.py --headless --humans 190 --zombies 10 --width 28 --height 28 --ticks 300 --seed 2 --decision-mode adaptive
```

Both start with the same positions, roles, and bite chance. The terminal prints action totals. SQLite's `decisions` table records planned human actions by tick; `events` records successful attacks and treatments.

| Seed | Bite chance | Basic mode | Adaptive mode |
|---|---:|---|---|
| 0 | 76.3% | Zombies won; 0 survivors | Zombies won; 0 survivors |
| 1 | 81.9% | Zombies won; 0 survivors | Humans won; 165 survivors |
| 2 | 56.2% | Humans won; 181 survivors | Humans won; 186 survivors |
| 3 | 66.8% | Humans won; 162 survivors | Humans won; 185 survivors |

These eight runs used 190 humans, 10 zombies, a 28 by 28 grid, and a 300-tick limit. [The raw results](examples/ai_decision_demo.json) include settings, actions, events, and state hashes. Four paired examples show how behavior changes; they do not establish an overall survival benefit.

For a larger study, compare both modes across 20 paired seeds with population, role shares, grid size, bite chance, and time limit fixed. Measure human victories, survivors, successful treatments, and time to a resolved outcome. List unfinished runs separately. The goal is to measure whether the decisions help, including cases where they make things worse.
