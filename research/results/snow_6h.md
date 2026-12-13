## Past snowfall from the NOHRSC 6-hour analyses (snow_6h.py)

Reference: NOHRSC 24-hour analysis ending at the same time. Cells where the reference or the candidate has at least 0.1 in.

### Development: 44 cases (00 and 12 UTC), 22 days

| Candidate | Mean absolute difference (in) | Bias (in) | Share off by more than 1 in |
|---|---|---|---|
| stale | 0.929 [0.821, 1.040] | 0.056 [-0.073, 0.175] | 0.278 [0.244, 0.311] |
| sum6 | 0.268 [0.239, 0.300] | 0.025 [0.002, 0.052] | 0.055 [0.043, 0.067] |
| hybrid | 0.326 [0.292, 0.359] | 0.063 [0.036, 0.094] | 0.070 [0.058, 0.083] |
| sum of 8 six-hour analyses against the 48-hour analysis | 0.306 [0.272, 0.340] | 0.020 [-0.008, 0.052] | 0.066 [0.053, 0.078] |
| sum of 12 six-hour analyses against the 72-hour analysis | 0.347 [0.317, 0.378] | 0.002 [-0.021, 0.027] | 0.077 [0.067, 0.088] |

Mean absolute difference, sum6 minus stale: -0.661 in [-0.755, -0.568]

Mean absolute difference, sum6 minus hybrid: -0.058 in [-0.077, -0.039]

### Held out: 18 cases (00 and 12 UTC), 9 days

| Candidate | Mean absolute difference (in) | Bias (in) | Share off by more than 1 in |
|---|---|---|---|
| stale | 1.070 [0.828, 1.271] | 0.203 [0.063, 0.429] | 0.319 [0.240, 0.373] |
| sum6 | 0.346 [0.238, 0.413] | -0.023 [-0.134, 0.081] | 0.077 [0.044, 0.096] |
| hybrid | 0.461 [0.347, 0.539] | 0.004 [-0.133, 0.133] | 0.112 [0.080, 0.133] |
| sum of 8 six-hour analyses against the 48-hour analysis | 0.392 [0.280, 0.472] | -0.043 [-0.112, 0.013] | 0.091 [0.058, 0.114] |
| sum of 12 six-hour analyses against the 72-hour analysis | 0.420 [0.322, 0.489] | -0.040 [-0.104, 0.014] | 0.104 [0.073, 0.125] |

Mean absolute difference, sum6 minus stale: -0.724 in [-0.887, -0.541]

Mean absolute difference, sum6 minus hybrid: -0.115 in [-0.145, -0.076]

