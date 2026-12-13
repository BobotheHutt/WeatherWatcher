## Snow on the ground: SNODAS plus the new snowfall (snow_depth.py)

Settling factor fitted on the development dates: k = 0.85 (searched 0.2 to 1.2)

### Development, stations reporting a depth: 22 days, 58292 station reports

| Candidate | Mean absolute difference (in) | Bias (in) |
|---|---|---|
| snodas | 2.92 [2.55, 3.37] | -0.52 [-0.93, -0.08] |
| plus 0.85 x new | 2.72 [2.39, 3.16] | +0.06 [-0.24, +0.41] |
| plus 1 x new | 2.73 [2.39, 3.17] | +0.16 [-0.13, +0.50] |
| next (reference) | 2.66 [2.31, 3.08] | -0.71 [-1.01, -0.42] |

Mean absolute difference, plus 0.85 x new minus snodas: -0.200 in [-0.340, -0.078]

### Development, stations with at least 1 in of new snowfall: 22 days, 10203 station reports

| Candidate | Mean absolute difference (in) | Bias (in) |
|---|---|---|
| snodas | 4.58 [3.87, 5.34] | -3.25 [-3.80, -2.55] |
| plus 0.85 x new | 3.38 [2.77, 4.28] | -0.36 [-0.91, +0.27] |
| plus 1 x new | 3.43 [2.83, 4.32] | +0.16 [-0.42, +0.81] |
| next (reference) | 4.02 [3.35, 4.80] | -1.96 [-2.61, -1.23] |

Mean absolute difference, plus 0.85 x new minus snodas: -1.206 in [-1.574, -0.680]

### Held out, stations reporting a depth: 9 days, 21227 station reports

| Candidate | Mean absolute difference (in) | Bias (in) |
|---|---|---|
| snodas | 2.85 [2.08, 3.66] | -0.96 [-1.58, -0.08] |
| plus 0.85 x new | 2.66 [2.06, 3.48] | -0.35 [-0.64, +0.28] |
| plus 1 x new | 2.66 [2.07, 3.49] | -0.24 [-0.49, +0.37] |
| next (reference) | 2.61 [1.82, 3.37] | -0.92 [-1.40, -0.31] |

Mean absolute difference, plus 0.85 x new minus snodas: -0.188 in [-0.358, +0.020]

### Held out, stations with at least 1 in of new snowfall: 9 days, 4539 station reports

| Candidate | Mean absolute difference (in) | Bias (in) |
|---|---|---|
| snodas | 4.91 [2.58, 6.78] | -3.78 [-4.44, -1.74] |
| plus 0.85 x new | 4.00 [2.63, 5.93] | -1.29 [-1.64, +0.71] |
| plus 1 x new | 4.00 [2.73, 5.90] | -0.85 [-1.17, +1.14] |
| next (reference) | 4.53 [2.44, 6.16] | -2.73 [-3.05, -0.82] |

Mean absolute difference, plus 0.85 x new minus snodas: -0.911 in [-1.070, +0.148]

