# Injected context cuts

Summed derived tokens across 21 workflow units fell from 205,360 to 150,547 after the shared cuts, and the full toy build cost less in both halves.

**Evidence status:** Observational, recorded profiles and recorded runs without controlled repetition.

## What the cuts and the toy runs show

- Shared cuts lowered summed derived tokens across 21 workflow units by 54,813 tokens, from 205,360 to 150,547.
- The envelope measured 17,796 tokens in every profile, before the cuts and after the cuts.
- rt-deepseek-v4.1-flash-008 cost $4.032125 across both halves. rt-deepseek-v4.1-flash-009 cost $2.532994 across both halves, $1.499131 less.
- Quality in the re-score put the anchor rt-deepseek-v4.1-flash-001/baseline/main at 91.8, rt-deepseek-v4.1-flash-008 at 85.2 in the serial half and 90.2 in the parallel half, and rt-deepseek-v4.1-flash-009 at 92.5 in the serial half and 97.5 in the parallel half.

## How the context was measured

A unit is one exact set of injected text for one agent in one role. The set holds the workspace bootstrap text, the stamped agent body, and every delivery entry bound to that agent and role. Each full text went to the probe model once, with the provider token count recorded. The probe model was DeepSeek V4.1 Flash at the `low` variant. No unit was split, sampled, repeated, or averaged.

```text
full prompt tokens = input + cached read + cached write
derived text tokens = full prompt tokens minus 17,796
```

The envelope is one probe with the same command and no attached text. It measured 17,796 tokens and covers the base prompt, the tool schemas, the global configuration instructions, and the measurement directive. Each derived count subtracts the envelope from the full prompt count. File attachment framing sits in each unit count and not in the envelope.

Conversation history, skills loaded on demand, and command bodies typed by a user sit outside the measured text. File and section shares of a derived count are proportional attribution by UTF-8 byte share, and attribution is not a second measurement.

The workflow after profile built the workspace part from the delivered template text. The before profile built that part from the workspace copy. The two texts differ by 37 bytes, about 8 attributed tokens in each unit.

## What the cuts removed

The cuts fall into three groups.

### Duplication

- Duplicated universal rules and a duplicated enforcement sentence left the shared delivery, and a pointer to the workspace rules stayed in place.
- Reviewer discipline repeated across three reviewer roles became one statement.
- Restatements of the testing boundary and the test budget in the implementer role became pointers to the injected verification protocol and to the shared rules.
- The resume rule stayed in the workspace text, and a duplicate copy in the implementer role left the delivery.

### Conditional procedures

These moved to skills loaded on demand. The cleanup procedure, with the survey method and the user test instructions, the experiment policy, autonomous mode detail, and pre-implementation specification detail all moved behind pointers to on-demand skills. Plan and phase shapes moved out of the injected scoping text behind pointer lines. Sections of the style guide left the injected delivery in roles with a partial entry, and the documentation hold requires loading the documentation style skill in those roles.

### Role bodies and deliveries

Writer role bodies left the release delivery, and each writer receives its own body when it starts. Document, report, review, scout, user story, and user test deliveries narrowed to the sections each role needs. Compressed wording in the delivered shared text kept the held edit, working state, worktree, commit, stop and ask, and resume boundaries.

## Injected tokens per unit

![Bars show summed derived text tokens across 21 workflow units. Units fall from 205,360 to 150,547. The envelope is 17,796 tokens in every profile.](/docs/assets/charts/context-cuts-derived-tokens.svg)

The summed figure adds units that share a rule. Each role pays its own derived count on every request, so the sum measures delivered text across roles and not a saving in any single session. The per-unit change is the saving a session in that role receives.

Workflow units, derived text tokens:

| Unit | Before | After | Change |
|---|---:|---:|---:|
| build | 5,266 | 4,541 | -725 |
| build-plan | 22,488 | 16,439 | -6,049 |
| build-release | 27,765 | 12,588 | -15,177 |
| build-shadow-implementer | 5,900 | 5,175 | -725 |
| build-shadow-orchestrator | 6,464 | 5,739 | -725 |
| comment-writer | 6,352 | 6,266 | -86 |
| conflict-investigator | 3,085 | 2,999 | -86 |
| coordinator | 2,902 | 2,816 | -86 |
| document-humanizer | 6,816 | 6,730 | -86 |
| document-writer | 15,562 | 12,986 | -2,576 |
| invariant-reviewer | 15,425 | 7,878 | -7,547 |
| ops-scout | 4,411 | 3,003 | -1,408 |
| phase-advancer | 14,318 | 12,735 | -1,583 |
| phase-implementation-reviewer | 16,166 | 8,527 | -7,639 |
| phase-implementer | 20,473 | 14,878 | -5,595 |
| phase-spec-auditor | 10,155 | 7,702 | -2,453 |
| report-writer | 10,187 | 9,081 | -1,106 |
| seam-scout | 3,206 | 3,120 | -86 |
| user-report-merger | 2,111 | 2,025 | -86 |
| user-story-writer | 3,609 | 2,880 | -729 |
| user-tester | 2,699 | 2,439 | -260 |
| Total across 21 units | 205,360 | 150,547 | -54,813 |

The largest workflow reduction is build-release at 15,177 tokens. Phase-implementation-reviewer falls by 7,639 tokens and invariant-reviewer by 7,547 tokens.

## Full toy build before and after

rt-deepseek-v4.1-flash-008 ran before the cuts. rt-deepseek-v4.1-flash-009 ran after the cuts with the changed instruction texts in its seed, not with live checkout texts at measurement time. Each run has one serial half and one parallel half. Both runs used DeepSeek V4.1 Flash at the `low` variant. Cost is in US dollars at off-peak rates.

| Run | Half | Sessions | Recorded wall clock | Normalized time | Pauses | Cost | Quality |
|---|---|---:|---|---|---|---:|---:|
| rt-deepseek-v4.1-flash-008 | serial | 99 | 3h 12m 16s | 3h 12m 0s | 34 pauses, 2h 07m 37s | $1.713577 | 85.2 |
| rt-deepseek-v4.1-flash-008 | parallel | 110 | 1h 55m 49s | 2h 5m 20s | 79 pauses, 4h 44m 17s | $2.318548 | 90.2 |
| rt-deepseek-v4.1-flash-009 | serial | 57 | 2h 34m 37s | 2h 23m 19s | 26 pauses, 1h 50m 47s | $1.260245 | 92.5 |
| rt-deepseek-v4.1-flash-009 | parallel | 61 | 1h 16m 38s | 1h 12m 29s | 40 pauses, 2h 11m 17s | $1.272749 | 97.5 |

Tokens by category, with cached write at zero in every half:

| Run | Half | Cached read | Uncached read | Uncached write | Cached write |
|---|---|---:|---:|---:|---:|
| rt-deepseek-v4.1-flash-008 | serial | 74,002,688 | 4,983,399 | 1,240,096 | 0 |
| rt-deepseek-v4.1-flash-008 | parallel | 115,410,816 | 6,470,840 | 1,669,485 | 0 |
| rt-deepseek-v4.1-flash-009 | serial | 51,712,640 | 3,527,475 | 959,976 | 0 |
| rt-deepseek-v4.1-flash-009 | parallel | 57,353,344 | 3,399,362 | 984,634 | 0 |

Normalized time replays each assistant message generation at 100 tokens per second on its output and reasoning tokens, gives each tool its recorded duration, includes child sessions recursively, preserves overlapping work on the critical path, and gives provider waits and pauses zero time. [Methodology](/docs/experiments/methodology.md) states the full replay definition, and the [limits section](/docs/experiments/methodology.md#limits) states the bounds on comparisons between runs.

![Bars show cost at off-peak rates for rt-deepseek-v4.1-flash-008. The serial half costs $1.713577 and the parallel half costs $2.318548.](/docs/assets/charts/context-cuts-cost-008.svg)

![Bars show cost at off-peak rates for rt-deepseek-v4.1-flash-009. The serial half costs $1.260245 and the parallel half costs $1.272749.](/docs/assets/charts/context-cuts-cost-009.svg)

Across the two runs:

- Sessions fell from 209 to 118, with the serial half falling from 99 sessions to 57 sessions and the parallel half from 110 sessions to 61 sessions.
- Cost fell by $0.453332 in the serial half and by $1.045799 in the parallel half.
- Token counts fell in every category in both halves, and cached write stayed at zero.

Serial against parallel inside one run is the direct comparison. In rt-deepseek-v4.1-flash-009 the normalized time is 2h 23m 19s in the serial half against 1h 12m 29s in the parallel half, 1h 10m 50s shorter, and the parallel half costs $0.012504 more. In rt-deepseek-v4.1-flash-008 the normalized time is 3h 12m 0s in the serial half against 2h 5m 20s in the parallel half, 1h 6m 40s shorter, and the parallel half costs $0.604971 more.

Interpretation is bounded by the cross-run limits. Single recorded runs with no controlled repetition carry provider speed variation and pause composition into any cross-run reading.

The two runs also differ in their session mix. rt-deepseek-v4.1-flash-009 records no user test sessions in either half, and rt-deepseek-v4.1-flash-008 records 21 user test sessions in the serial half and 19 in the parallel half. The cross-run cost and session differences therefore bundle the context cuts with a different session mix, and the measurements do not attribute the full cost fall to the injected token cuts alone.

## Product quality in the re-score

The pre-plan DeepSeek raytracer re-score judged the baseline anchor and both halves of rt-deepseek-v4.1-flash-008 and rt-deepseek-v4.1-flash-009 under raytracer rubric version 3. Each run branch received three paired passes against the anchor tree rt-deepseek-v4.1-flash-001/baseline/main, and the median in-session part difference forms each part delta. Parts are rounded to one decimal, and totals round from the unrounded part scores.

| Product | Requirements /40 | Code /20 | Tests /15 | Docs /15 | Hygiene /10 | Total /100 | Delta against anchor |
|---|---:|---:|---:|---:|---:|---:|---:|
| rt-deepseek-v4.1-flash-001/baseline/main (anchor) | 40.0 | 17.5 | 14.2 | 10.0 | 10.0 | 91.8 | +0.0 |
| rt-deepseek-v4.1-flash-008 serial | 40.0 | 16.2 | 15.0 | 4.0 | 10.0 | 85.2 | -5.8 |
| rt-deepseek-v4.1-flash-008 parallel | 38.7 | 13.8 | 14.2 | 13.6 | 10.0 | 90.2 | -0.5 |
| rt-deepseek-v4.1-flash-009 serial | 40.0 | 16.2 | 15.0 | 14.6 | 6.7 | 92.5 | +0.7 |
| rt-deepseek-v4.1-flash-009 parallel | 40.0 | 17.5 | 15.0 | 15.0 | 10.0 | 97.5 | +6.5 |

In the re-score, the rt-deepseek-v4.1-flash-009 serial half scores 7.3 points above the rt-deepseek-v4.1-flash-008 serial half, and the parallel half scores 7.3 points above the parallel half of rt-deepseek-v4.1-flash-008. Against the anchor at 91.8 points, the gaps are +0.7 points in the serial half and +6.5 points in the parallel half. One recorded run before the cuts and one after bound any attribution of that quality difference to the cuts alone.

The pre-plan DeepSeek raytracer re-score forms a separate group, judged by `commandcode/deepseek/deepseek-v4.1-flash#low`. The Ember round 001 judge model is `opencode-go/deepseek-v4.1-flash#low`, so the re-score carries no quantitative comparison with Ember round 001. The committed score files carry no judge stamps, so judge identity rests on the run records. [Raytracer toy results](/docs/experiments/raytracer-toy-results.md) reports the full re-score group.

## Failed approaches and process deviations

### Discarded first after attempt

The first attempt at the after run was discarded before any session ran. The attempt left no recorded run and no figures, so no measurement stands from that attempt. The single recorded after run is rt-deepseek-v4.1-flash-009, and both halves of that run completed.

### Documentation hotfix deviation in rt-deepseek-v4.1-flash-009

In both halves of rt-deepseek-v4.1-flash-009, the documentation writer for the documentation hotfix could not run the tool that reports humanized paragraphs. The toy workspace documentation shell permissions lacked that tool. The documentation edits of the hotfix were held, and the writer asked a question that the toy driver cannot answer.

The sequence that followed:

1. The question was answered by hand, with the first option.
2. The first writers then reported blocked.
3. Writer permissions were fixed in the halves.
4. The work ran again through writers, which completed the documentation hotfix.

The hotfix therefore used somewhat more tokens than the intended writer flow, with one blocked writer round plus the rerun. No separate extra token figure stands in the recorded data. Each half records one set of writer sessions under the hotfix owner, and those sessions hold the blocked round and the rerun together. Hotfix owner groups total $0.264112 across 6 sessions in the serial half and $0.201207 across 4 sessions in the parallel half, with both rounds inside those totals.

## Limits that matter

Serial against parallel inside one run is the direct comparison. A comparison between runs uses normalized measures and carries the limits of single recorded runs with no controlled repetition. The rt-deepseek-v4.1-flash-001/baseline/main branch has recorded run data with sessions, wall clock, tokens and cost, but no analysis dataset, so it has no normalized time, time parts or pauses. A pause is compatible with a provider request rate limit and is not proof of a rate limit, and pause totals are an upper bound on rate limit time. Provider speed variation, pause composition, and the absence of repetition bound a cross-run reading.

Profile sums add delivered text across roles, and shared text counts once per unit that receives the text. Quality scores come from the pre-plan DeepSeek raytracer re-score, which carries no quantitative comparison with Ember round 001. The committed score files carry no judge stamps, so judge identity rests on the run records.

## Open questions

- An untested follow-up is a repeat after run with the toy writer permissions repaired before the documentation hotfix. Such a run would price the hotfix deviation and test whether the cost and quality differences repeat.
- The share of the session and cost fall that comes from absent user test sessions in rt-deepseek-v4.1-flash-009, against the injected context cuts alone, is untested. A repeat toy run with the same plan stages in both runs would separate the two effects.

