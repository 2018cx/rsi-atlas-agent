# V8 Linux verification

The [public starter logs](../README.md#replay-a-starter-on-linux-x86-64)
contain the training receipt and stdout for each node, plus per-case public
measurements from R0. Both R0 ledgers agree with each other and reproduce
the work values printed by the container. There are 18 public training and
18 validation pairs per node.

Each private package passed structural validation. On every node the
starter and reference each completed one training job, two predictions
and two evaluations in the same offline CPU image. The replays agreed.
The reference improved over the starter on all three seeds per node
and passed all nine independent response probes per node. The unchanged
starter has no probe answers. The private materials are available to
assigned reviewers separately.

See [the two-model check](../PILOTS.md) for all V8 development scores.
