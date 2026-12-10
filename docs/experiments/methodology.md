# Methodology

The normalized measures of a recorded toy run and the limits on comparisons between recorded runs.

**Evidence status:** Observational, recorded runs without controlled repetition.

## Completion boundary

Each half of a run ends at a boundary time. A session record with messages and a creation time after the boundary drops in full. A kept record loses each message with a creation time after the boundary. A record without messages passes through with both dropped counts at zero for that record.

The boundary is the end time of the half in the recorded run data. The datasets count the dropped sessions and messages per half. Session changes with a time after the boundary enter no measure.

## Time parts

A session wall time runs from session creation to session end. Four parts divide that wall time.

- **Model time** is the union of the generation intervals of the assistant messages. An interval starts at the first token time or the message creation time. An interval ends at the completion time, the streamed time or the creation time, in that order.
- **Tool time** is the union of the tool intervals of the assistant messages. An interval starts at the ran time or the creation time of the tool part. An interval ends at the completion time, the ran time or the creation time, in that order.
- **Child-wait time** is the union of the direct children wall times inside the session wall, minus the overlap of that union with the model and tool unions. A grandchild sits inside the wall time of the direct child. Grandchild time contributes to the direct child wall and takes no separate count at the parent.
- **Other time** is the remainder of the wall time after model time, tool time and child-wait time, with a minimum of zero.

Intervals are clipped to the session wall before a union is taken. Overlapping intervals count once in a union.

## Normalized time

A run has one reference speed. The speed is the total write tokens of both halves divided by the total model time of both halves, in tokens per minute, rounded to two decimals. Write tokens are uncached write tokens, and reasoning tokens sit inside the uncached write count.

The normalized time of a session is the session write tokens at the reference speed, converted to milliseconds and rounded to a whole millisecond. The normalization puts sessions and halves of a run on one generation rate. The normalization assigns generation time only. The normalization gives no time to tool work, child waiting, pauses or other time. One average rate covers a whole run, so a rate change inside a run takes no adjustment.

A run with no model time has no reference speed and no normalized time.

## Pauses

A pause is a gap between successive generation intervals of one session. The gap is at least 60 seconds and no tool interval overlaps the gap. The pause record holds the session id, the gap start and the gap length in milliseconds.

A pause is compatible with a provider request rate limit. A pause is not proof of a rate limit. A gap spent waiting for a direct child can meet the rule, because the child wall sits outside the generation intervals of the parent. Pause counts and pause lengths are an upper bound on rate limit time.

## Cost

Cost is in US dollars at the off-peak configured rates. Four rates price one million tokens per category: uncached read, cached read, uncached write and cached write. A session with a model has a cost recomputed from the token counts of the session and the rates of the model. Category costs split the session cost by token category at the same rates.

An export can omit the model on a session record. In rt-deepseek-v4.1-flash-008, 117 of the 209 exports omit the model in that way. The model then resolves from the assistant messages of the session, or from an ancestor session when no assistant message carries a model. A session with no model on the record, in its messages or in an ancestor record stops the build.

A run at run-data coverage, such as rt-deepseek-v4.1-flash-007, has no model in the records. Session costs in that coverage stand as recorded. Category costs are absent in that coverage.

Totals round to six decimals. Token counts are whole counts.

## Quality

A quality section records supplied scores for branches of the run. The rubric has five parts with weights 40, 20, 10, 20 and 10, for a total of 100. A branch with no score records an outcome with absent parts. A dataset with no supplied scores records the stated absence reason and holds no branch parts.

Quality enters a dataset only from supplied measured and judged score records. The analysis computes no score.

## Coverage

rt-deepseek-v4.1-flash-009 has exports coverage. Session records hold messages, so generation intervals, tool intervals and child-wait time are computable. The reference speed and normalized time are computable, and pauses are computable.

rt-deepseek-v4.1-flash-008 has exports coverage. Session records hold messages, so generation intervals, tool intervals and child-wait time are computable. The reference speed and normalized time are computable, and pauses are computable.

rt-deepseek-v4.1-flash-007 has run-data coverage. Session records hold no messages. Model time, tool time and child-wait time are zero in that coverage. Other time equals the session wall time. Pauses are absent, the reference speed is absent and normalized time is absent. Token totals and recorded session costs are computable in that coverage.

## Limits

One run records one serial half and one parallel half. Serial against parallel inside one run is the direct comparison. A comparison between runs, and a comparison with rt-baseline-deepseek-v4.1-flash-001, uses normalized measures and carries the limits of one pair per run with no controlled repetition. Provider speed variation, pause composition and the absence of repetition bound a cross-run reading.
