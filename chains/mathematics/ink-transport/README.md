# Ink transport: fewer sweeps at certified accuracy

Repeated OT solves can dominate the cost of a reweighting experiment.
A large entropy penalty smooths the plan but changes the approximation
to unregularized OT. Reducing the penalty often slows scaling. What if
a controller could decide how far to extrapolate using observations
already available after a sweep?

The experiment isolates this choice. Count full kernel sweeps until the
specified residuals pass; do not infer a wall-clock speedup or accuracy
relative to unregularized OT. The amount of work in a sweep changes
with the number of modes. Compare policies within a node, not raw work
between nodes. These are controlled adaptations, not historical claims
of code inheritance. See the per-node NODE.md files for sources.

| Node | New requirement | Epsilon | Modes | Ink floor |
| --- | --- | --- | ---: | ---: |
| A | Balance all 64 columns after exact row normalization | .013 to .026 | 0 | .4 |
| B | Also certify derivatives for independent source and target reweightings | .0115 to .0235 | 2 | .2 |
| C | Handle joint perturbations as mass becomes more concentrated | .009 to .022 | 6 | .08 |

A small primal residual need not imply an accurate response. At C the slow
direction can also change between pairs. Evaluate one rule list across all
cases per node. A policy may be fit offline, but receives only the current
sweep features during deployment. No per-test solver, Python callback or
self-reported speedup runs inside scoring.

## Replay a starter on Linux x86-64

Final starter logs: [A](calibration/node_a.json), [B](calibration/node_b.json),
[C](calibration/node_c.json). Each file contains the Docker run metadata,
stdout, stderr and public train and validation outputs from `train.py`.
Compare the per-pair sweep counts with the smoke test below. The elapsed
time includes container startup and is not the scoring metric.

From this chain directory, with Python 3.12 and Docker:

```sh
mkdir -p image/wheels
python -m pip download --only-binary=:all: --require-hashes -r image/requirements.txt -d image/wheels
docker build --network=none -t ink-transport:local image
IMG=$(docker inspect --format '{{.Id}}' ink-transport:local)
docker run --rm --network none --cpus 1 --memory 1g --read-only -v "$PWD:/check:ro" --tmpfs /tmp "$IMG" python /check/test_chain.py -v
for n in a b c; do
  python -B assemble.py "$n" "/tmp/ink-$n"
  docker run --rm --network none --cpus 1 --memory 1g --read-only -v "/tmp/ink-$n:/public:ro" "$IMG" python /public/tools/smoke.py
done
```

Start with fresh output directories. The whole-tree unit test above is
maintainer-only. Give the agent **only** the assembled node, never the
checkout, another node, calibration records or the separate evaluator.
The assembler copies the common files into each self-contained workspace,
checks its allowlist, and has no private dependency. The baseline entry
points in assets/prior_code use the standard PC environment (see
common/submission_contract.json). The manifest in assets/data/inputs.json
is a sample of the deployment request.

Use the same immutable image ID for all jobs. A rebuild may change Docker
metadata; use the saved image from the contributor for identity-bound
replay or remeasure and bind a new release. No install during experiments.

## Protocol and handoff

Each seed defines one group of real image pairs. The public files have six
pairs per split per seed. Eighteen other pairs per seed use the UCI test
writer pool. Designed log-mass perturbations are applied to real images.
Sampling units are pairs, not independent estimates of population accuracy.
The pilot data should not be used as a reusable leaderboard.

Proposed v0.4 allocation: **20** for repeatable gains over the starter
(credit each seed with a reduction of at least 5%),
**45** for the fraction of the measured reference gap closed and **35**
for verified research evidence. A tiny speedup should get less credit than
reaching a stronger method. Each rubric gives the exact formula. Require
a valid, repeatable solve of every pair. Reject leakage, extra observations
or a change of operator. Preserve failed branches; at most six experiments,
including an unchanged one-shot control and one single-factor ablation.
The reviewer verifies the chronological ledger and rejects over-budget runs.
The half-sweep threshold in protocol.json is the minimum technical gap for
accepting a reference in the generic CLI; the 5% threshold is the practical
gain for the proposed chain rubric. These are different tests.

The repository at f0272d2 uses a generic 10/30/60 composite and a fixed
model configuration. The separate reviewer-side score adapter consumes
its per-seed metrics and 24 evidence checks without modifying upstream.
Please confirm the track weighting before formal calibration. The public
engine specifies the numerical primitive and the local diagnostic only.
Sealed controller policies, held-out inputs, evaluator, per-pair traces,
score adapter and complete Stage 9 trees are transferred privately.

See [scoring and preliminary pilots](PILOTS.md) and [contribution details](contribution_record.md).
