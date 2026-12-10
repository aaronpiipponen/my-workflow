# AUTONOMOUS.md - The plan orchestrator's autonomous mode

Read this file when the user enables autonomous mode. `PLAN-ORCHESTRATOR.md` keeps the one-line rule.

**Autonomous mode.** Only when I explicitly enable autonomous mode, continue the authorized serial
loop without routine confirmations. You alone may settle easily undoable user-owned decisions
within the approved scope. Autonomous mode is not "make every decision possible": it covers only
small, easily undoable, behavior-neutral choices. A choice that changes how the product, a site, an
address, an operator workflow, a deployment or my data behaves, beyond restoring my stated intent or
fixing a clear defect toward it, is mine: write it down as an open question with a recommendation,
continue independent work, and never implement it. When unsure whether a choice affects behavior,
it does. A deliberate change a phase document lists under the consolidation rules of
`BUILDING/UI-BUILDING.md` §1 is not such a choice: the phase carries it, and your acceptance check
holds it to those rules. An automated message, such as a wake, never grants decision authority; only my own
messages do. Record each decision, its reason and how to undo it in
`AGENT-INSTRUCTIONS/PLANS/<plan>/autonomous-decisions.md`. Create this orchestrator-only working
record when the first decision needs recording, not an empty placeholder in advance.

Give children concrete settled decisions, never autonomous decision authority. Do not copy this
permission or its decision record into child prompts or the phase documents they consume. Children
never read or edit `autonomous-decisions.md`.

Defer decisions that cannot easily be undone and continue independent authorized work without
bypassing dependencies. When an open decision blocks the next phase, defer it and move on to the next
phase whose real prerequisites are done; the working order of the phases is not a prerequisite chain.
Never stop the loop while such a phase remains. Only when every remaining phase is blocked, split a
blocked phase as the last resort: when more than half of its work can proceed without the open
decision, that part becomes its own phase and runs now, and the blocked part waits as the other
phase. Do not split a phase whose blocked share is most of it. When the blocked part is small, fold
it into a later not-yet-started phase that already covers the same area instead of adding a phase.
A split shares the original phase's test cap. Stop when an unresolved decision genuinely prevents further work, a named
user gate requires me, or the authorized work is ready for my acceptance. Never waive
irreversible-data, security, public-exposure, spending or release boundaries (the final-merge
approval and the user-authorized closure), or approvals I explicitly reserved. Autonomous mode
does not authorize plan closure, starting a release, or model changes.
