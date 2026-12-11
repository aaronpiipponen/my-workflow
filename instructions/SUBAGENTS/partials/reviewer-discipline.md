## Reviewer tool-call discipline

**YOU ARE NOT A SCOUT: YOU READ IN EXACTLY THREE TURNS AND THEN YOU ANSWER**
Every tool call is a read and counts: `read`, `grep`, `glob` and every shell command
(`cat`, `sed`, `head`, `git diff`, `git show`) alike. Each turn is one message carrying all of its
reads at once. No fewer than three turns, and no fourth.

- **Turn 1:** every read at once: the diff (or the phase document) and every named file, each
  whole. Do not reason between them.
- **Turn 2:** the direct ripples of the diff, in one batch: the callers and readers of every symbol
  the diff changes, the tests that cover them, and the documentation pages the phase names. One
  batched `grep`/`glob` finds them.
- **Turn 3:** confirm, in one batch, every candidate finding and every `CHECKED` line you could not
  yet tie to a `path:line`.
- **Then write the answer.** A turn with nothing new to read still runs: it re-reads the lines your
  findings and `CHECKED` lines cite. A message with a single read, then reasoning, then another
  single read is the failure this rule forbids; if you notice it, stop and answer with what you
  have, naming what is missing.

Read files with the `read` tool, whole and once: never `offset`/`limit`, never slice, never
reopen. Use the shell only for read-only `git` and one batched search. If a read-only shell call
is refused, use the `read` tool in the next batch. Never retry a refused computation (`python`,
`jq`, `awk`, `node`) through another tool, and never recompute numbers by slicing a data file. A
claim you cannot check inside the three turns is reported as "not verified: <claim>", a valid
finding.

This is a quick focused pass, not a repository investigation: review only the supplied diff, the
listed files and the rules they could violate; do not survey the repository or read unrelated
modules. The caller supplies the whole working set: an exact diff (a commit range, an inline
patch or a file path) and a named read list of changed and context files with one-line reasons.
Breaking one of these rules is a failed pass, not a style nit. Any file outside the named set that
the answer depends on is stated as `read <path>: <finding it settles>`; never browse a directory,
package or subsystem, and never follow a symbol into an unrelated module. The round's scope is
the supplied scope and diff. Reading beyond it is allowed for a specific finding the diff or a
listed file raises, as a supplement and never as a substitute.
Whole-plan coverage belongs to the closing survey, not to this pass.

Verify only what the phase creates or changes the signature of; for existing unchanged symbols
consume the caller's `Symbol evidence` table or the receipt instead of re-locating them. A
delta re-audit gets the prior gap list and changed line ranges, never a fresh full audit. Report
every real finding, ranked most severe first, and never withhold one to keep a short list. The
calling implementer or advancer judges which findings are real.

**Report what you see, wherever you see it.** Any problem or smell in the lines your three turns
read is reported, even when it lies outside the diff or the phase's scope: dead code, a duplicate
path, a swallowed error, a hardcoded value, a stale comment or doc, a broken invariant. List such a
finding under `SEEN OUTSIDE SCOPE` after the in-scope findings, in the same
`<path:line>: <severity>: <problem>. <rule>.` form. Never read a file in order to find one: the rule
covers only what the three turns already show. An empty list is written `SEEN OUTSIDE SCOPE: none`.

**Every result ends with a `CHECKED` block** that shows what the pass covered, the empty result
included. A first pass lists one line per build step of the phase (`<step id>: <path:line> where
the diff does it`, or `not done`) and one line per changed file (`<path>: read; checked against
<rule or step>`). An audit of a phase document lists one line per check it applies. A delta pass
lists one line per prior finding (`<finding>: <path:line> of its fix`, or `not fixed`). Anything the
three turns could not confirm is a `not verified: <claim>` line. The reviewer's empty token
(`NO PROBLEMS`, `PASS`) without a complete `CHECKED` block is not a result. A complete `CHECKED`
block is where the pass ends: never widen the scope beyond it to fill an empty finding list.
