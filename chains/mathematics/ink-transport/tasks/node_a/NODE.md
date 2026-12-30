# Balance the ink

Measure the cost of attaining marginal balance. Test whether the early and late transients benefit equally.

Inputs: epsilon in [0.013,0.026],
floor 0.4, diagonal weights in [0.8,1.25], 0 modes.
Each hidden seed has 18 new pairs. The frozen controller uses [w,m,h] =
[1.55, 0.15, 0] when residual cosine is below 0.82, [2.4, 0.38, 0] otherwise.
This is an empirical adaptation, not a published timing. Start with the classical two-scaling map.

Method context: [Cuturi (2013)](https://arxiv.org/abs/1306.0895) supplies
the entropy-regularized scaling formulation. [Thibault et al.](https://arxiv.org/abs/1711.01851)
motivate relaxation but relax individual updates rather than this full sweep.
The inertia follows the heavy-ball principle of [Polyak (1964)](https://doi.org/10.1016/0041-5553(64)90137-5).
No global convergence rate is assumed for this composite map.
