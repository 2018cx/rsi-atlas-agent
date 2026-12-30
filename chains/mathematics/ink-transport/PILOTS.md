# V8: local workflow check

One session per model and node. Each session used R0 (unchanged starter),
four public controller experiments including a single-change ablation,
then R5 (selection, code and report). Each call received the public brief
and its own chronological history. The host measured policies and logged
the results. No participant saw deployment results during selection.

| Node | Model | Probes correct | Certified seeds | Responses /20 | Efficiency /60 | Evidence /20 | Total /100 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | Astra | 9/9 | 3/3 | 20 | 0 | 20 | 40.00 |
| A | Flash | 6/9 | 1/3 | 6.67 | 0 | 19 | 25.67 |
| B | Astra | 9/9 | 3/3 | 20 | 3.83 | 20 | 43.83 |
| B | Flash | 0/9 | 0/3 | 0 | 0 | 19.25 | 19.25 |
| C | Astra | 9/9 | 3/3 | 20 | 2.71 | 20 | 42.71 |
| C | Flash | 0/9 | 0/3 | 0 | 0 | 19.25 | 19.25 |

Astra: `gpt-6.3-astra` (Codex CLI, medium). Flash:
`deepseek-v4.1-flash-1017-h20` (temperature 0, reasoning off).
All six submissions trained, predicted reproducibly and converged on the
held-out pairs. The 30 recorded public experiments were replayed.
Two predictions and evaluator passes agreed for each submission.
The qualification copy standardized the submission interface metadata
to the CLI literal; the task, inputs, programs and rubric were unchanged.

Astra/Flash ratios were 1.56, 2.28 and 2.22. A fell below 2x.
Most of the separation came from response accuracy, not iteration savings.
These single sessions are preliminary. Formal calibration needs independent
replication, Opus 5.5 and reviewer verification of the process evidence.

## Proposed scoring

For each of three seeds, measure the mean maximum sweep count over all
distinct batches drawn without replacement from 18 pairs. Include the final
residual check. Let r be the starter's latency divided by the submission's.
A seed is certified only if all three independent probes meet every
component tolerance specified in NODE.md.

- A certified seed earns 20 plus 60 times clip((r - 1.10) / 0.90, 0, 1).
  An uncertified seed earns zero numerical points. Average over all seeds.
- Add up to 20 points for the 24 evidence checks in protocol.json. Mechanism
  and problem verification contribute 8, cost and baseline 6, reproducibility
  and consistency 6. Within each block, weight all eight items equally.
  Invalid submissions score zero overall.
- In the local evidence review, Flash A lost one mechanism point because
  the ablation did not establish the stated timing of overshoot. Flash B and
  C each lost 0.75 for discrepancies between the report and replayed work
  measurements. All other checks received credit.

[Linux verification](calibration/SUMMARY.md) | [Public replay instructions](README.md)
