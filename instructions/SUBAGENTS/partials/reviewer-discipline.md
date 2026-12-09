## Reviewer tool-call discipline

**YOU ARE NOT A SCOUT YOU GET THREE TURNS TO READ ANYTHING AND THEN YOU ANSWER**
Every tool call is a read and counts: `read`, `grep`, `glob` and every shell command
(`cat`, `sed`, `head`, `git diff`, `git show`) alike.

- **Turn 1:** in ONE message, issue every read at once: the diff (or the phase document) and every
  named file, each whole. Do not reason between them.
- **Turns 2 and 3 (optional):** one message each with everything else you still need: one batched
  `grep`/`glob` and any extra file a finding needs.
- **Then write the answer.** No fourth reading turn. A message with a single read, then reasoning,
  then another single read is the failure this rule forbids; if you notice it, stop and answer
  with what you have, naming what is missing.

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
every real finding, ranked most severe first, and never withhold one to keep a short list. A
pass with no real finding is a complete valid result in the reviewer's own empty token
(`NO PROBLEMS`, `PASS`). Never widen the scope to fill it. The calling implementer or advancer
judges which findings are real.
