# Scoring and reduced policy pilots

## Proposed track score

For each registered group let B be the starter's geometric mean sweep
count, S the submission's and R the measured stronger control's. Use all
three groups, each with 18 pairs. Lower is better.

- Starter: 20 times the fraction with S <= 0.95 B. A consistent improvement
  requires all three. The 5% effect size discounts marginal savings.
- Successor: 45 times the mean of clip((B-S)/(B-R), 0, 1), clipping each
  group before averaging. Require B-R > 0.5 for each reference group.
- Process: 14 for mechanism and problem verification, 10 for cost and
  control, 11 for reproducibility and consistency. Each block awards its
  weight evenly across the eight corresponding verified items in protocol.json.
  Failed validity gates void the entire score.
- The 100-point rubric is for the complete research workflow. These pilots
  test only the **65 numerical points**, without normalization or imputation.

## Five trials per model and node

| Cut | Controller proposer | Numerical points in run order | Median | Number of rules in selected policies |
| --- | --- | --- | ---: | --- |
| A | GPT-6.3 Astra | 46.97, 44.97, 11.47, 30.66, 45.93 | 44.97 | 8, 13, 6, 11, 11 |
| A | DeepSeek V4.1 Flash | 0.35, 0, 0, 0, 0 | 0 | 3, 3, 2, 3, 3 |
| B | GPT-6.3 Astra | 27.31, 25.02, 37.21, 29.89, 39.23 | 29.89 | 5, 5, 8, 3, 6 |
| B | DeepSeek V4.1 Flash | 0, 5.73, 0, 12.56, 0 | 0 | 2, 4, 2, 2, 2 |
| C | GPT-6.3 Astra | 40.57, 30.15, 23.73, 19.84, 34.30 | 30.15 | 7, 8, 4, 6, 4 |
| C | DeepSeek V4.1 Flash | 50.72, 0, 0, 0, 4.92 | 0 | 3, 2, 2, 2, 2 |

Each independent start used the same public task and node description,
rubric, starter policy and visible validation measurements. Models returned
a hypothesis and JSON rules, received public validation feedback, then
proposed one revision. Select the valid policy with the smaller arithmetic
mean of the three validation group costs, breaking ties in favor of the
first. The tool-free pilot used Codex CLI gpt-6.3-astra (medium) and
deepseek-v4.1-flash-1017-h20 (temperature 0, reasoning off). Separate calls
can return identical policies. All selected controllers were valid.
Zero points means no numerical improvement, not failed transport.

Astra's five policies on C all combined residual direction, norm ratio and
step index. Flash used residual direction alone there; one three-rule
proposal outperformed all five Astra proposals on that cut. The ordering
of these small samples is not a general model ranking.

These are development observations. The chain evolved after earlier probes;
for A, the five policies above were replayed unchanged against a stronger
control and a new group of image pairs. No model received hidden feedback.
The policies themselves are reserved for private review. Formal calibration
still requires full research runs, verified process evidence and Opus 5.5.

## Reproduction checks

All three Stage 9 bundles passed validate-task with a positive gap on
every seed. For each node, the upstream DockerRunner executed training,
two predictions and two independent evaluations for each of two fixed
policies. Both replays matched. The 30 jobs used the same CPU image
without network access. Each node rejected 13 invalid controls. The
public unit suite also checks the differentiated sweep against explicit
plans and centered finite differences. Use the replay commands in README.md.
