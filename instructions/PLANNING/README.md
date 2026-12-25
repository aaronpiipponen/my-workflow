# PLANNING — turning requirements into implementable phases

Authoring and detailing plans. Each file below owns one activity and is the source of truth the
workflow plugin delivers. Executing a detailed phase is a build activity, not a planning one:
`../BUILDING/WORKING-FROM-PLANS.md`.

The repository rules' no-hack / read-before-write discipline is the authoring mentality: do not
invent files, signatures, routes, tables or scope. Read the real code first and stop and ask when a
named thing does not exist. A plan that defers cleanly beats one that papers over unknowns.

## The files

- **`PLAN-AUTHORING-SCOPING.md`** — turning requirements into a plan, with a research pass first
  when the idea is still fuzzy. Output: small, ordered, intentionally vague TODO phases and a status
  table in `PLANS/<slug>/full-plan.md`, with no implementation detail yet. Its §9 owns phase points
  and the review debt, and also reaches the phase advancer and the `/release` session. Injected into
  the `/plan` session. The `plan-authoring` skill is loaded elsewhere.
- **`PLAN-ORCHESTRATOR.md`** holds the plan orchestrator's procedure: intent, the start gates, the serial loop, its subagents and the handoff. The plugin injects it into the `/plan` session, and `commands/plan.md` holds the short trigger that starts that session.
- **`PLAN-PHASE-DETAILING.md`** and **`phase-template.md`** — making one phase implementable: the
  phase names real files, signatures, callers, migrations and tests so a weak model invents
  nothing. The `plan-detailing` skill, loaded by the phase advancer before it details; create the
  phase file with the `phase_new` tool. The phase spec auditor receives the detail bar, the
  no-invention protocol and the template by injection.
- **`plan-templates/`** — the starting `full-plan.md`, `scope.md` and `handoff.md` of a new plan,
  with `{plan}` standing for its name. `/plan-new` writes them into the new plan folder.
- **`plan-templates/shadow/`** — the same three files for a shadow plan, with S1 filled in.
  `/shadow-plan` writes them.
- **`PLAN-PHASE-REMEDIATION.md`** — a phase that failed its retest: keep the working parts and
  re-detail the fix in place to full grade. The `plan-remediation` skill.
- **`USER-STORIES.md`** — a plan's user story suite, the A and B stories, the `/user-test` run and
  the merged list the user approves. Injected into `user-story-writer` and `user-report-merger`. The
  `user-stories` skill is loaded elsewhere.
- **`SHADOW.md`** — the shadow orchestrator: S1 as an implementation-ready cleanup phase, where it
  lives, its wakes, its boundaries and the handover to `/plan`. The `shadow` skill.

## Cross-references

- Plan-folder convention (what to load, never a monolith): `../PLANS/README.md`.
- Documentation: `../BUILDING/DOCUMENTATION-WORKFLOW.md` owns how docs change with behavior,
  `../BUILDING/RELEASE-WORKFLOW.md` owns the release that follows a plan, and
  `../BUILDING/DOCUMENTATION-STYLE-GUIDE.md` owns the text. A detailed phase names the pages to
  create, update or delete.
- Read-only and serial phase-workflow subagents: `../SUBAGENTS/README.md`.
- The `/plan` and `/release` commands are run by the user in their own session. The plugin marks
  that session's role and injects its files. The `/plan` command body is a short trigger, and the plugin injects the plan orchestrator's procedure and rules. Agents use their injected rules rather than treating
  those prompts as workflow dependencies.
