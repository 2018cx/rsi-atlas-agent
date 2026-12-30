# Transfer to sharp kernels

Transfer to sharper, more anisotropically weighted problems with six responses including simultaneous reweightings. Study stability of the slowest directions and the sweep tail.

Inputs: epsilon in [0.009,0.022],
floor 0.08, diagonal weights in [0.8,1.25], 6 modes.
Each hidden seed has 18 new pairs. The frozen controller uses [w,m,h] =
[1.55, 0.15, 0] when residual cosine is below 0.8, [2.45, 0.42, 0] otherwise.
This is an empirical adaptation, not a published timing. The earlier control used threshold, low and high branches (0.81, [1.55, 0.15, 0], [2.43, 0.4, 0]); here the high branch adds more inertia for slower modes.

Method context: [Cuturi (2013)](https://arxiv.org/abs/1306.0895) supplies
the entropy-regularized scaling formulation. [Thibault et al.](https://arxiv.org/abs/1711.01851)
motivate relaxation but relax individual updates rather than this full sweep.
The inertia follows the heavy-ball principle of [Polyak (1964)](https://doi.org/10.1016/0041-5553(64)90137-5).
No global convergence rate is assumed for this composite map.

[Pauwels and Vaiter](https://arxiv.org/abs/2207.12717) analyze differentiation of Sinkhorn iterates. Here we solve the augmented fixed point directly, not the derivative of a switching controller.
