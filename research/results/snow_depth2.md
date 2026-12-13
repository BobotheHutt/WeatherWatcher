## Snow on the ground with the weather since the analysis (snow_depth2.py)

Chosen on the development dates: simple k = 0.85; weather Tg = 0 C, R = 0.25 in per 3 h, k = 0.9, melt m = 0.03 in per C per hour, rain r = 1

### Development, all reporting stations: 22 days, 59086 station reports

| Candidate | Mean absolute difference (in) | Bias (in) | POD | FAR | CSI |
|---|---|---|---|---|---|
| snodas | 2.88 | -0.51 | 0.843 | 0.143 | 0.739 |
| plus 0.85 x new | 2.69 | +0.06 | 0.910 | 0.148 | 0.786 |
| weather | 2.52 | -0.44 | 0.881 | 0.091 | 0.809 |
| hrrr depth | 7.44 | -4.88 | 0.565 | 0.062 | 0.545 |
| next (reference) | 2.62 | -0.70 | 0.858 | 0.100 | 0.783 |

plus 0.85 x new minus snodas: mean absolute difference -0.198 in [-0.335, -0.077]; CSI +0.047 [+0.022, +0.077]

weather minus snodas: mean absolute difference -0.367 in [-0.507, -0.241]; CSI +0.071 [+0.043, +0.103]

hrrr depth minus snodas: mean absolute difference +4.554 in [+3.487, +6.056]; CSI -0.194 [-0.271, -0.125]

### Development, stations with at least 1 in of new snowfall: 22 days, 10203 station reports

| Candidate | Mean absolute difference (in) | Bias (in) | POD | FAR | CSI |
|---|---|---|---|---|---|
| snodas | 4.58 | -3.25 | 0.706 | 0.020 | 0.696 |
| plus 0.85 x new | 3.38 | -0.36 | 0.975 | 0.072 | 0.907 |
| weather | 3.33 | -0.41 | 0.965 | 0.058 | 0.910 |
| hrrr depth | 11.44 | -6.09 | 0.788 | 0.031 | 0.769 |
| next (reference) | 4.02 | -1.96 | 0.844 | 0.045 | 0.811 |

plus 0.85 x new minus snodas: mean absolute difference -1.206 in [-1.574, -0.680]; CSI +0.211 [+0.125, +0.276]

weather minus snodas: mean absolute difference -1.247 in [-1.610, -0.731]; CSI +0.215 [+0.135, +0.275]

hrrr depth minus snodas: mean absolute difference +6.858 in [+3.976, +11.676]; CSI +0.073 [-0.043, +0.144]

### Held out, all reporting stations: 9 days, 21524 station reports

| Candidate | Mean absolute difference (in) | Bias (in) | POD | FAR | CSI |
|---|---|---|---|---|---|
| snodas | 2.81 | -0.95 | 0.826 | 0.136 | 0.731 |
| plus 0.85 x new | 2.62 | -0.34 | 0.889 | 0.151 | 0.768 |
| weather | 2.49 | -0.80 | 0.856 | 0.091 | 0.789 |
| hrrr depth | 6.99 | -3.99 | 0.629 | 0.057 | 0.606 |
| next (reference) | 2.57 | -0.91 | 0.841 | 0.113 | 0.759 |

plus 0.85 x new minus snodas: mean absolute difference -0.186 in [-0.356, +0.020]; CSI +0.037 [+0.009, +0.070]

weather minus snodas: mean absolute difference -0.323 in [-0.540, -0.104]; CSI +0.057 [+0.016, +0.106]

hrrr depth minus snodas: mean absolute difference +4.185 in [+2.577, +7.002]; CSI -0.125 [-0.236, -0.039]

### Held out, stations with at least 1 in of new snowfall: 9 days, 4539 station reports

| Candidate | Mean absolute difference (in) | Bias (in) | POD | FAR | CSI |
|---|---|---|---|---|---|
| snodas | 4.91 | -3.78 | 0.780 | 0.037 | 0.757 |
| plus 0.85 x new | 4.00 | -1.29 | 0.985 | 0.100 | 0.887 |
| weather | 3.89 | -1.37 | 0.964 | 0.068 | 0.901 |
| hrrr depth | 12.73 | -6.95 | 0.839 | 0.042 | 0.809 |
| next (reference) | 4.53 | -2.73 | 0.862 | 0.058 | 0.819 |

plus 0.85 x new minus snodas: mean absolute difference -0.911 in [-1.070, +0.148]; CSI +0.130 [+0.060, +0.168]

weather minus snodas: mean absolute difference -1.012 in [-1.180, -0.035]; CSI +0.144 [+0.091, +0.179]

hrrr depth minus snodas: mean absolute difference +7.822 in [+3.383, +16.307]; CSI +0.052 [-0.019, +0.079]

