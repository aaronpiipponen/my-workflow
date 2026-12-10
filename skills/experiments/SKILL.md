---
name: Experiments
description: Use when a phase is an experiment. Points to the product/experiment split, the experiment rules and the archive in REPO-RULES section 0a.
source: instructions/BUILDING/EXPERIMENTS.md
---

Use this skill when a phase's gate level is `experiment`. The experiment rules live in
`AGENT-INSTRUCTIONS/BUILDING/REPO-RULES.md` under the heading
"0a. Two kinds of work: product and experiment". The workflow plugin injects that file into every
session that implements or advances a phase. Follow those rules.
