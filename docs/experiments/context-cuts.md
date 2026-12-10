# Injected context cuts

Summed derived tokens across 21 workflow units fell from 205,360 to 150,547 after the shared cuts, and the full toy build cost less in both halves.

**Evidence status:** Observational, recorded profiles and recorded runs without controlled repetition.

## What the cuts and the toy runs show

- Shared cuts lowered summed derived tokens across 21 workflow units by 54,813 tokens, from 205,360 to 150,547.
- Local cuts in a product workspace, with the shared cuts, lowered summed derived tokens across 21 units by 59,746 tokens, from 305,530 to 245,784.
- The envelope measured 17,796 tokens in every profile, before the cuts and after the cuts.
- rt-deepseek-v4.1-flash-008 cost $4.032125 across both halves. rt-deepseek-v4.1-flash-009 cost $2.532994 across both halves, $1.499131 less.
- Quality in one scoring round put rt-baseline-deepseek-v4.1-flash-001 at 86.7, rt-deepseek-v4.1-flash-008 at 80.0 in the serial half and 87.6 in the parallel half, and rt-deepseek-v4.1-flash-009 at 93.0 in the serial half and 96.0 in the parallel half.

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

Removal of duplication came first. Duplicated universal rules and a duplicated enforcement sentence left the shared delivery, and a pointer to the workspace rules stayed in place. Reviewer discipline repeated across three reviewer roles became one statement. Restatements of the testing boundary and the test budget in the implementer role became pointers to the injected verification protocol and to the shared rules. The resume rule stayed in the workspace text, and a duplicate copy in the implementer role left the delivery.

Conditional procedures moved to skills loaded on demand. The cleanup procedure, with the survey method and the user test instructions, the experiment policy, autonomous mode detail, and pre-implementation specification detail all moved behind pointers to on-demand skills. Plan and phase shapes moved out of the injected scoping text behind pointer lines. Sections of the style guide left the injected delivery in roles with a partial entry, and the documentation hold requires loading the documentation style skill in those roles.

Role bodies were trimmed and deliveries narrowed. Writer role bodies left the release delivery, and each writer receives its own body when it starts. Document, report, review, scout, user story, and user test deliveries narrowed to the sections each role needs. Compressed wording in the delivered shared text kept the held edit, working state, worktree, commit, stop and ask, and resume boundaries.

A product workspace received the shared cuts and local cuts of its own. Local instruction files shortened. Three runbooks moved to local files with no delivery binding, and delivered files point to those runbooks for reading on demand. The workspace root text took the shared template form. The summed product change covers the local edits and the shared tree and delivery matrix together, and the profile measurement does not separate those two effects.

## Injected tokens per unit

![Bars show summed derived text tokens across 21 units. Workflow units fall from 205,360 to 150,547. Product workspace units fall from 305,530 to 245,784. The envelope is 17,796 tokens in every profile.](/docs/assets/charts/context-cuts-derived-tokens.svg)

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

Product workspace units, derived text tokens:

| Unit | Before | After | Change |
|---|---:|---:|---:|
| build | 11,321 | 10,161 | -1,160 |
| build-plan | 22,685 | 23,818 | +1,133 |
| build-release | 39,624 | 22,214 | -17,410 |
| build-shadow-implementer | 13,565 | 12,405 | -1,160 |
| build-shadow-orchestrator | 11,321 | 11,359 | +38 |
| comment-writer | 7,846 | 7,701 | -145 |
| conflict-investigator | 3,848 | 3,703 | -145 |
| coordinator | 3,665 | 3,520 | -145 |
| document-humanizer | 12,618 | 10,613 | -2,005 |
| document-writer | 25,214 | 19,672 | -5,542 |
| invariant-reviewer | 21,675 | 13,773 | -7,902 |
| ops-scout | 6,006 | 4,539 | -1,467 |
| phase-advancer | 22,908 | 20,447 | -2,461 |
| phase-implementation-reviewer | 22,416 | 14,449 | -7,967 |
| phase-implementer | 29,297 | 22,754 | -6,543 |
| phase-spec-auditor | 16,188 | 13,408 | -2,780 |
| report-writer | 16,786 | 13,701 | -3,085 |
| seam-scout | 7,533 | 7,385 | -148 |
| user-report-merger | 2,868 | 2,729 | -139 |
| user-story-writer | 4,888 | 4,290 | -598 |
| user-tester | 3,258 | 3,143 | -115 |
| Total across 21 units | 305,530 | 245,784 | -59,746 |

The product build-plan unit includes plan scope and living handoff text at build time. That text basis differs between the two profiles, so the +1,133 change for that unit has no cut reading. The product build-shadow-orchestrator unit gains the shadow orchestrator part in the after profile. That unit has 211 fewer text bytes and 38 more derived tokens after the cuts.

## Full toy build before and after

rt-deepseek-v4.1-flash-008 ran before the cuts. rt-deepseek-v4.1-flash-009 ran after the cuts with the changed instruction texts in its seed, not with live checkout texts at measurement time. Each run has one serial half and one parallel half. Both runs used DeepSeek V4.1 Flash at the `low` variant. Cost is in US dollars at off-peak rates.

| Run | Half | Sessions | Wall time | Normalized time | Pauses | Cost | Quality |
|---|---|---:|---|---|---|---:|---:|
| rt-deepseek-v4.1-flash-008 | serial | 99 | 3h 12m 16s | 3h 39m 23s | 34 pauses, 2h 07m 37s | $1.713577 | 80.0 |
| rt-deepseek-v4.1-flash-008 | parallel | 110 | 1h 55m 49s | 4h 55m 21s | 79 pauses, 4h 44m 17s | $2.318548 | 87.6 |
| rt-deepseek-v4.1-flash-009 | serial | 57 | 2h 34m 37s | 3h 05m 45s | 26 pauses, 1h 50m 47s | $1.260245 | 93.0 |
| rt-deepseek-v4.1-flash-009 | parallel | 61 | 1h 16m 38s | 3h 10m 31s | 40 pauses, 2h 11m 17s | $1.272749 | 96.0 |

Tokens by category, with cached write at zero in every half:

| Run | Half | Cached read | Uncached read | Uncached write | Cached write |
|---|---|---:|---:|---:|---:|
| rt-deepseek-v4.1-flash-008 | serial | 74,002,688 | 4,983,399 | 1,240,096 | 0 |
| rt-deepseek-v4.1-flash-008 | parallel | 115,410,816 | 6,470,840 | 1,669,485 | 0 |
| rt-deepseek-v4.1-flash-009 | serial | 51,712,640 | 3,527,475 | 959,976 | 0 |
| rt-deepseek-v4.1-flash-009 | parallel | 57,353,344 | 3,399,362 | 984,634 | 0 |

Reference speed is 5,652.64 tokens per minute for rt-deepseek-v4.1-flash-008 and 5,168.28 tokens per minute for rt-deepseek-v4.1-flash-009. Normalized time puts sessions and halves of one run on one generation rate at the run reference speed. [Methodology](/docs/experiments/methodology.md) states the full method, and the [limits section](/docs/experiments/methodology.md#limits) states the bounds on comparisons between runs.

![Bars show cost at off-peak rates for rt-deepseek-v4.1-flash-008. The serial half costs $1.713577 and the parallel half costs $2.318548.](/docs/assets/charts/context-cuts-cost-008.svg)

![Bars show cost at off-peak rates for rt-deepseek-v4.1-flash-009. The serial half costs $1.260245 and the parallel half costs $1.272749.](/docs/assets/charts/context-cuts-cost-009.svg)

Observed change across runs is a fall in sessions from 209 to 118, with the serial half falling from 99 sessions to 57 sessions and the parallel half from 110 sessions to 61 sessions. Cost fell by $0.453332 in the serial half and by $1.045799 in the parallel half. Token counts fell in every category in both halves, and cached write stayed at zero.

Serial against parallel inside one run is the direct comparison. In rt-deepseek-v4.1-flash-009 the parallel half finished in 1h 16m 38s of wall time against 2h 34m 37s for the serial half, and cost $0.012504 more. In rt-deepseek-v4.1-flash-008 the parallel half finished in 1h 55m 49s against 3h 12m 16s for the serial half, and cost $0.604971 more.

Interpretation is bounded by the cross-run limits. One pair per run and no controlled repetition carry provider speed variation and pause composition into any cross-run reading. rt-deepseek-v4.1-flash-009 records no user test sessions in either half, and rt-deepseek-v4.1-flash-008 records 21 user test sessions in the serial half and 19 in the parallel half. The cross-run cost and session differences therefore bundle the context cuts with a different session mix, and the measurements do not attribute the full cost fall to the injected token cuts alone.

## Product quality in one scoring round

One scoring round scored the baseline and both halves of rt-deepseek-v4.1-flash-008 and rt-deepseek-v4.1-flash-009. The quality scores of that round are comparable among themselves only. Parts are rounded to one decimal.

| Product | Requirements | Code | Tests | Docs | Hygiene | Total |
|---|---:|---:|---:|---:|---:|---:|
| rt-baseline-deepseek-v4.1-flash-001, earlier round | 40.0 | 18.0 | 9.0 | 15.0 | 10.0 | 92.0 |
| rt-baseline-deepseek-v4.1-flash-001, this round | 40.0 | 14.0 | 9.0 | 13.7 | 10.0 | 86.7 |
| rt-deepseek-v4.1-flash-008 serial | 40.0 | 16.0 | 10.0 | 4.0 | 10.0 | 80.0 |
| rt-deepseek-v4.1-flash-008 parallel | 38.6 | 14.0 | 9.0 | 17.7 | 8.3 | 87.6 |
| rt-deepseek-v4.1-flash-009 serial | 40.0 | 16.0 | 10.0 | 18.7 | 8.3 | 93.0 |
| rt-deepseek-v4.1-flash-009 parallel | 40.0 | 16.0 | 10.0 | 20.0 | 10.0 | 96.0 |

The baseline product tree is byte-identical in two scoring rounds, and the baseline scores 92.0 in the earlier round and 86.7 in the round with rt-deepseek-v4.1-flash-008 and rt-deepseek-v4.1-flash-009. Every measured part is equal in the two rounds, with requirements at 40, tests at 9, and hygiene at 10. The whole gap of 5.3 points sits in judged parts on the same code. The code part fell from 18 to 14, with two judged code items each dropping one level. The docs part fell from 15 to 13.7, with one judged documentation fact about the shapes changing from correct to wrong.

Interpretation: the judged parts vary by about 5 points on an identical tree, and a quality difference smaller than 5.3 points between products is within judge variance. The rt-deepseek-v4.1-flash-009 halves score 13.0 points above the serial half of rt-deepseek-v4.1-flash-008 and 8.4 points above the parallel half of rt-deepseek-v4.1-flash-008 in the same round. One pair per run bounds any attribution of that quality difference to the cuts alone.

## Failed approaches and process deviations

### Discarded first after attempt

The first attempt at the after run was discarded before any session ran. The attempt left no recorded run and no figures, so no measurement stands from that attempt. The single recorded after run is rt-deepseek-v4.1-flash-009, and both halves of that run completed.

### Documentation hotfix deviation in rt-deepseek-v4.1-flash-009

In both halves of rt-deepseek-v4.1-flash-009, the documentation writer for the documentation hotfix could not run the tool that reports humanized paragraphs. The toy workspace documentation shell permissions lacked that tool. The documentation edits of the hotfix were held, and the writer asked a question that the toy driver cannot answer.

The question was answered by hand, with the first option. The first writers then reported blocked. Writer permissions were fixed in the halves, and the work ran again through writers, which completed the documentation hotfix.

The hotfix therefore used somewhat more tokens than the intended writer flow, with one blocked writer round plus the rerun. No separate extra token figure stands in the recorded data. Each half records one set of writer sessions under the hotfix owner, and those sessions hold the blocked round and the rerun together. Hotfix owner groups total $0.264112 across 6 sessions in the serial half and $0.201207 across 4 sessions in the parallel half, with both rounds inside those totals.

## Limits that matter

Serial against parallel inside one run is the direct comparison. A comparison between runs, and a comparison with a baseline, uses normalized measures and carries the limits of one pair per run with no controlled repetition. A pause is compatible with a provider request rate limit and is not proof of a rate limit, and pause totals are an upper bound on rate limit time. Provider speed variation, pause composition, and the absence of repetition bound a cross-run reading.

Profile sums add delivered text across roles, and shared text counts once per unit that receives the text. Quality scores from one scoring round are comparable among themselves only, with judge variation of 5.3 points observed on the identical baseline tree. The product build-plan profile unit has a different text basis between profiles and carries no cut reading.

## Open questions

- An untested follow-up is a repeat after run with the toy writer permissions repaired before the documentation hotfix. Such a run would price the hotfix deviation and test whether the cost and quality differences repeat.
- The share of the session and cost fall that comes from absent user test sessions in rt-deepseek-v4.1-flash-009, against the injected context cuts alone, is untested. A repeat pair with the same plan stages in both runs would separate the two effects.

