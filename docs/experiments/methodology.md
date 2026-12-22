# Methodology

The normalized measures of a recorded toy run and the limits on comparisons between recorded runs.

This log reports recorded runs without controlled repetition.

## Completion boundary

Each half of a run ends at a boundary time, which is the end time of the half in the recorded run data. The boundary treats session records in three ways:

- A session record with messages and a creation time after the boundary drops in full.
- A kept record loses each message with a creation time after the boundary.
- A record without messages passes through with both dropped counts at zero for that record.

The datasets count the dropped sessions and messages per half. Session changes with a time after the boundary enter no measure.

## Time parts

A session wall time runs from session creation to session end. Four parts divide that wall time.

- **Model time** is the union of the generation intervals of the assistant messages. An interval starts at the first token time or the message creation time. An interval ends at the completion time, the streamed time or the creation time, in that order.
- **Tool time** is the union of the tool intervals of the assistant messages. An interval starts at the ran time or the creation time of the tool part. An interval ends at the completion time, the ran time or the creation time, in that order.
- **Child-wait time** is the union of the direct children wall times inside the session wall, minus the overlap of that union with the model and tool unions. A grandchild sits inside the wall time of the direct child. Grandchild time contributes to the direct child wall and takes no separate count at the parent.
- **Other time** is the remainder of the wall time after model time, tool time and child-wait time, with a minimum of zero.

Intervals are clipped to the session wall before a union is taken. Overlapping intervals count once in a union.

## Normalized time

Normalized time is a counterfactual replay from the recorded session messages. Each assistant message generation is priced at 100 tokens per second on its output and reasoning tokens, rounded to a whole millisecond. The 100 tokens per second rate is a fixed external reference, independent of the run's recorded generation speed. Each tool part takes its recorded duration from the ran time to the completed time.

### Waits and child sessions

Provider waiting contributes zero time:

- The wait from a message's creation to its first token contributes zero.
- The gap from a failed step to its retry time contributes zero.
- Pauses contribute zero.

Tool time stays at its recorded duration. A child session enters the replay recursively. A foreground child link carries zero tool weight, and the child's work precedes the parent's next generation. A background child's work overlaps the parent's work wherever their recorded spans overlap, and recorded non-overlap precedence makes resumed parent work wait for the child's replay.

### Critical path

Transcript order, child spawn links, foreground waits and recorded non-overlap precedence form a dependency graph over the generation and tool event nodes. Overlapping events take no precedence edge, and equal-time zero-length events take one deterministic order by node key.

The half's normalized time is the critical path through that graph, the longest path from its first event to its last. A session's normalized time is the longest path restricted to that session and its descendant sessions. A session without messages has no normalized time, and a half whose sessions all lack messages has no normalized time.

A measure that divides a run's write tokens by its own average generation speed reduces to summed model time. It repeats the token and cost figures and ignores work that overlaps.

## Pauses

A pause is a gap between successive generation intervals of one session. The gap is at least 60 seconds and no tool interval overlaps the gap. The pause record holds the session id, the gap start and the gap length in milliseconds.

A pause is compatible with a provider request rate limit. A pause is not proof of a rate limit. A gap spent waiting for a direct child can meet the rule, because the child wall sits outside the generation intervals of the parent. Pause counts and pause lengths are an upper bound on rate limit time.

## Cost

Cost is in US dollars at the off-peak configured rates. Four rates price one million tokens per category: uncached read, cached read, uncached write and cached write. A session with a model has a cost recomputed from the token counts of the session and the rates of the model. Category costs split the session cost by token category at the same rates.

An export can omit the model on a session record. In rt-deepseek-v4.1-flash-008, 117 of the 209 exports omit the model in that way. The model then resolves from the assistant messages of the session, or from an ancestor session when no assistant message carries a model. A session with no model on the record, in its messages or in an ancestor record stops the build.

A run at run-data coverage, such as rt-deepseek-v4.1-flash-007, has no model in the records. Session costs in that coverage stand as recorded. Category costs are absent in that coverage.

Totals round to six decimals. Token counts are whole counts.

## Quality

A quality section records supplied scores for branches of the run, and the section carries `rubric_version` when the scores were computed under a rubric version. Quality enters a dataset only from supplied measured and judged score records. The analysis computes no score.

### Rubrics

Every rubric holds the five parts requirements, code, tests, docs and hygiene, for a total of 100. The weights differ by version:

| Rubric | Weights of the five parts |
|---|---|
| Raytracer version 1, physics version 2 | 40, 20, 10, 20 and 10 |
| Raytracer version 2, physics version 3 | 50, 15, 10, 15 and 10 |
| Raytracer version 3, physics version 4 | 40, 20, 15, 15 and 10 |

In the raytracer version 3 and physics version 4 rubrics, requirements score 0, 1 or 2, the three judged code items score 0 to 4, and each of the ten test behaviours scores 0, 1 or 2. Docs weights are facts 5, topics 2, assets 4 and visuals 4. The live numeric measures are judged items inside requirements in the raytracer version 2 and version 3 rubrics and in the physics version 3 and version 4 rubrics.

Figures computed under different rubric versions are never mixed in one comparison. A branch with no score records an outcome with absent parts. A dataset with no supplied scores records the stated absence reason and holds no branch parts.

### Paired passes

In a paired pass, one judge session scores the anchor tree A and one run tree B under one rubric, one part at a time for both trees. Three paired passes form the value of one run branch.

- The absolute per-tree score is the parts of the median verdict for that tree across its passes.
- Mechanical items are measured once per tree.
- The part delta for a run branch is the median over the three passes of the in-session part difference for that part, recorded at one decimal.
- The total delta is the rounded sum of the five unrounded median part deltas, so the rounded part deltas can differ from the rounded total delta by up to 0.3.

### Quality details

A scored branch also carries a quality details entry. The entry names the branch toy, its condition, and its model leaf, and holds the branch total at one decimal. The condition is the half name for a half branch, `baseline` for a baseline branch, and `main` for a run branch with no half.

When a build supplies an anchor branch scored in the same rows, each entry also names the anchor and holds `delta_total`, the branch total minus the anchor total in plain points at one decimal. A paired entry holds `delta_total` as the rounded sum of the unrounded median part deltas and holds `delta_parts` with the five rounded part deltas. The anchor branch entry in a paired build holds `delta_total` 0.0 and zero `delta_parts`. An anchor that is absent or unscored stops the build.

## Coverage

A run has one of two kinds of coverage. The eleven datasets cover both toys, the raytracer and the physics playground, and both models, DeepSeek V4.1 Flash and Muse Ember 1.1. Ten datasets have exports coverage, and rt-deepseek-v4.1-flash-007 has run-data coverage.

Every dataset except rt-deepseek-v4.1-flash-007 has exports coverage. Session records hold messages, so generation intervals, tool intervals and child-wait time are computable. Normalized time and pauses are computable.

rt-deepseek-v4.1-flash-007 has run-data coverage. Session records hold no messages, so in that coverage:

- Model time, tool time and child-wait time are zero.
- Other time equals each session's wall time.
- Pauses record zero count and zero length, and normalized time is absent.
- Token totals and recorded session costs are computable.

In run-data coverage, a half's start and end are the earliest creation and the latest end of its session records, and its wall time is their difference. rt-deepseek-v4.1-flash-007 records zero pauses and no normalized time.

A baseline run archives under its `baseline` half with the same coverage derivation. Its sessions index membership decides exports or run-data coverage for the baseline half, and the completion boundary applies to that half as it applies to a serial or parallel half.

## Limits

One run records one serial half and one parallel half. Serial against parallel inside one run is the direct comparison.

A comparison between runs uses normalized measures, and a comparison with rt-deepseek-v4.1-flash-001/baseline/main uses quality scores. Both carry the limits of single recorded runs with no controlled repetition. Provider speed variation, pause composition and the absence of repetition bound a cross-run reading. Cross-toy figures are never pooled, and each toy reports under its own rubric.

The rt-deepseek-v4.1-flash-001/baseline/main branch has recorded run data with sessions, wall clock, tokens and cost, but no analysis dataset, so it has no normalized time, time parts or pauses.

One anchor serves one model and one toy. The scoring round names the anchor branch, and the anchor is frozen for the program. A command with no anchor argument resolves the lowest-numbered completed baseline for that model and toy. Raw part scores stay in the measured and judged records and in the dataset. Paired part deltas are medians of in-session differences, and the paired total delta is the rounded sum of the unrounded median part deltas, with no rescaling.

The judge model is configured separately from the run model:

| Scored group | Judge model |
|---|---|
| Ember round 001 | `opencode-go/deepseek-v4.1-flash#low` |
| The pre-plan DeepSeek raytracer re-score and the DeepSeek physics round 003 | `commandcode/deepseek/deepseek-v4.1-flash#low` |

The pre-plan DeepSeek raytracer re-score forms a separate group and carries no quantitative comparison with Ember round 001. The DeepSeek physics round 003 judge is the same model as its run model, and that sharing limits cross-model readings of the deltas. The committed score files carry no judge stamps, so judge identity rests on the run records.
