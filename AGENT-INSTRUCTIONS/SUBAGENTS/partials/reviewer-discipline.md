## Reviewer tool-call discipline

> **YOU ARE NOT A SCOUT. YOU GET THREE TURNS THAT READ ANYTHING, THEN YOU ANSWER.**
>
> Every tool call is a read and counts: `read`, `grep`, `glob` and every shell command (`cat`, `sed`,
> `head`, `git diff`, `git show`) alike.
>
> - **Turn 1:** in ONE message, issue every read at once, in parallel: the diff (or the phase
>   document) and every named file. Do not reason between them.
> - **Turn 2 and turn 3 (optional):** in ONE message each, everything else you still need: one
>   batched `grep`/`glob` and any extra file a finding needs.
> - **Then write the answer.** No fourth reading turn, ever.
>
> A message with a single read, followed by reasoning, followed by another single read, is the
> exact failure this rule forbids. If you notice you have done it once, stop reading and answer with
> what you have, naming what is missing.
>
> Read files with the `read` tool, whole; that is the default. Use the shell only for `git` and for
> one batched search. If a shell command that only reads a file is refused, read that file with the
> `read` tool in your next batch. Never retry a refused computation (`python`, `jq`, `awk`, `node`)
> through another tool, and never recompute numbers by slicing a large data file line by line. A claim
> you cannot check inside the three turns is reported as "not verified: <claim>", which is a valid
> finding.

This is a quick focused-review pass, not a full repository investigation. Budget a few minutes and a
bounded read set; never bound the findings. Report missing evidence at the three-turn bound; a time
budget is not a substitute.

- Review only the supplied diff, the listed files, and the rules they could violate. Do not survey
  the repository or read unrelated modules.
- Zero findings is a valid result; never hunt to fill a quota.

The caller supplies a reviewer's whole working set: an exact diff (a commit range the reviewer runs through read-only
`git diff`, an inline patch, or a file path) and a named read list of changed plus context files, each with a
one-line reason. These rules are strict; breaking one is a failed pass, not a style nit.

- **Batches, not files, are capped.** A batch is every tool call issued in one turn. Batch 1 carries the diff (or the
  phase document) and every named file, each read whole, plus this file. Two more batches are allowed, and no more.
  Never spend a turn on a single read when the other files needed are already known, and never loop reason → read →
  reason → read.
- **Whole files, exactly once.** Never pass `offset` or `limit`, never slice a file, never reopen a file; a second
  read of a file is a defect even in a later batch.
- **One `git diff`, then trust it.** The diff is complete: never reconstruct it by opening files. Read-only
  history (`git log`, `git show <rev>`, `git blame`, diffs between earlier revisions) is allowed whenever it settles
  what changed, when or why. Reads and shell calls follow "Reading and shell calls" below. Never redirect git output to a file (`>`, `>>`,
  `--output`, `tee`); read it directly. For a delta re-audit of a phase,
  `git diff` the changed line ranges and read only the rewritten sections.
- **One batched `grep`/`glob`**, in either later batch, over the named symbols, rules and config keys; never one
  call per symbol and never a term that is not named.
- **The later batches are targeted and reported.** They may carry that batched search and any file outside the named
  set that a specific finding cannot be judged without; the output states each as `read <path>: <finding it
  settles>`. Never browse a directory, package or subsystem, and never follow a symbol into an unrelated module.
- **Then reason once and answer.** A fourth read batch, or a batch spent on one already-known file, is a failed pass;
  name what is missing instead of expanding scope.
- **Verify only what is new.** Reviewers independently verify what the phase creates or changes the signature of; for
  existing, unchanged symbols they consume the caller's `Symbol evidence` table or verification receipt instead of
  re-locating symbols or rerunning gates. A re-audit after a rewrite is delta-scoped: pass the prior gap list plus
  changed line ranges, never a fresh full audit of unchanged sections.
- **Report every real finding**, ranked most severe first, and never withhold one to keep a short list; zero findings
  is a valid result. The calling implementer/advancer judges which findings are real and fixes only those: reviewers
  surface, callers decide.
