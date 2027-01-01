# Research log

What was tested before this repository existed, with the numbers and the caveats. Everything here can be reproduced with the scripts in
`research/` (see "Reproducing" at the end). Nothing in this file is shown on the public site.

## 1. Radar-only nowcast baseline (the result that shaped the design)

**Question.** How well does motion-based extrapolation of the national radar mosaic predict where rain will be 15 to 90 minutes later, and
can it be improved cheaply?

**Data.** NOAA MRMS `MergedReflectivityQCComposite_00.50` from the open-data bucket `noaa-mrms-pds` (CONUS, new file about every 2 minutes,
about 1.5 MB gzipped, native 0.01 degree grid of 7000 x 3500 cells). Decoding one file takes about 0.4 s. Frames were max-pooled to 4.4 km
(0.04 degree) and, for one test, to 2.2 km.

**Design.** The dates were fixed by rule before looking at any result:

| Set | Dates (2025) | Use |
|---|---|---|
| development ("dev") | the 8th and 22nd of every month (24 dates) | choosing and tuning methods |
| held out ("A") | the 15th of every month (12 dates) | final scoring, not used for tuning |

Each date uses frames from 20:50 UTC onward at 5-minute spacing. Forecasts are issued at 21:00, 21:30, 22:00 (and 22:30 on the held-out
dates) from the last two or three frames, for leads of 15, 30, 60 and 90 minutes, and scored against the real frame at that time on
the whole US, pooled. Scores: CSI (critical success index) at 20, 30 and 40 dBZ, plus FSS (fractions skill score) with a 5-cell (about 22 km)
neighborhood, POD, FAR and area bias. Intervals are bootstrap resamples over dates, so one large storm day cannot carry a result.

**Methods.**

| Name | What it does | Time per national forecast |
|---|---|---|
| `persist` | no motion | instant |
| `dis4` / `dis4s` | dense optical flow (OpenCV DIS) at 4.4 km; `dis4s` uses a 10-minute history and a Gaussian-smoothed motion field | 0.12 s |
| `fb4` | Farneback optical flow | 0.4 s |
| `dis2` | DIS at 2.2 km | 1.0 s |
| `tr` | backward trajectory tracing through the motion field in 5-minute steps, one remap of the radar | 0.25 s |
| `trpm` | `tr` plus a lead-dependent Gaussian blur (sigma = 0.04 x lead in cells) and probability matching back to the unblurred intensity distribution | 0.33 s |
| `hgb` | gradient-boosted classifier (scikit-learn) that predicts the chance the later frame exceeds a threshold from the advected value, blurred neighborhoods, the 10-minute trend along the path, motion speed and location; one model per lead and threshold | 3.2 s |
| `sprog` | pysteps S-PROG with Lucas-Kanade motion (established open-source tool) | 20.2 s |

**Findings from the development dates.**

- Motion beats no motion at every threshold and lead, with intervals that exclude zero.
- A finer grid did not help: `dis2` was worse than `dis4` by about 0.013 CSI at 60 minutes and 10 times slower. Farneback gave no gain over DIS.
- Trajectory tracing alone added a small gain (+0.004 to +0.010 CSI over `dis4s`). The blur with intensity matching added most of the gain, and the light setting
  (c = 0.04) was best; heavier blur made scores worse.

CSI at 30 dBZ, whole US, development dates:

| Method | 30 min | 60 min | 90 min |
|---|---|---|---|
| persist | 0.276 | 0.176 | 0.131 |
| dis4s | 0.391 | 0.249 | 0.180 |
| tr | 0.395 | 0.258 | 0.189 |
| trpm c=0.04 | 0.418 | 0.293 | 0.230 |
| trpm c=0.08 | 0.396 | 0.280 | 0.223 |
| trpm c=0.12 | 0.366 | 0.263 | 0.212 |

**Held-out result (final comparison).** CSI (FSS) at 30 dBZ:

| Method | 15 min | 30 min | 60 min | 90 min |
|---|---|---|---|---|
| persist | 0.455 (0.876) | 0.319 (0.734) | 0.222 (0.572) | 0.178 (0.476) |
| dis4s | 0.572 (0.930) | 0.436 (0.845) | 0.301 (0.693) | 0.232 (0.577) |
| sprog | 0.576 (0.917) | 0.451 (0.823) | 0.338 (0.684) | 0.277 (0.586) |
| trpm c=0.04 | 0.586 (0.929) | 0.466 (0.839) | 0.349 (0.689) | 0.285 (0.583) |
| hgb | 0.605 (0.938) | 0.486 (0.858) | 0.361 (0.710) | 0.296 (0.608) |

At 40 dBZ (strong cells), CSI at 60 and 90 minutes: persist 0.077 and 0.057, dis4s 0.124 and 0.078, sprog 0.104 and 0.067, trpm 0.140 and 0.099, hgb 0.170 and 0.118.

Gain over `dis4s` at 30 dBZ (95% interval): `trpm` +0.031, +0.048, +0.052 at 30, 60, 90 min; `hgb` +0.050, +0.060, +0.063. The development gains for `trpm` were
+0.028, +0.044, +0.050, so the improvement replicated.

West of 105 W the gains are smaller for every method; CSI at 30 dBZ, 60 and 90 minutes: persist 0.174 and 0.137, dis4s 0.212 and 0.148, sprog 0.245 and 0.184,
trpm 0.256 and 0.191, hgb 0.283 and 0.218. Regional intervals were not computed.

**Caveats (all of these matter).**

- **Pixel CSI overstates the gain.** Neighborhood skill (FSS) moves much less than CSI: at 60 minutes and 30 dBZ, 0.693 for `dis4s` against 0.710 for `hgb`. A good part of the CSI gain
  is better exact-pixel placement.
- **`hgb` over-forecasts.** Area bias is 1.30 and FAR 0.53 at 60 minutes and 30 dBZ (POD 0.61), because its cutoffs were chosen to maximize CSI on validation dates. Re-tune toward bias near 1
  before showing it.
- **Narrow training.** `hgb` was trained on 18 development dates, all in one 21:00 to 22:30 UTC window, with the cutoffs set on the other 6. Hours of day and seasons outside that window are untested.
- **Truth is radar.** Scoring is against the same radar product, not rain gauges or arrival time at a point. Beam blockage, clutter and the mosaic's blind spots are in both forecast and truth.
- **`trpm` vs S-PROG.** `trpm` scored slightly higher at 60 and 90 minutes and ran about 60 times faster, but that gap was not tested for significance. Call it comparable.
- **Method selection reused dates.** `dis4s` and `trpm`'s blur setting were chosen on the development dates. The held-out dates were used once for the final comparison.
- Motion extrapolation cannot predict storms growing or dying. The two lead-dependent methods and `hgb` only partly compensate.

## 2. Surface pressure/wind array in the Northwest (inconclusive)

**Idea.** Treat gust fronts and outflow like waves crossing a seismic network: detect the pressure-and-wind shock at each station, fit a plane wave
(arrival time as a linear function of position) to the detections that happened *before* "now", and predict the arrival time at a downstream station.

**Data.** 1-minute ASOS pressure, wind and gust for 28 stations in WA, OR and ID, May to November 2025, from the Iowa Environmental Mesonet.

**Quality control was essential.** The raw wind column contains spikes of 109 to 125 kt next to gusts of 14 to 21 kt. They were removed with two rules: sustained wind may not exceed the reported
gust by more than 8 kt, and a 3-minute median is applied. Before this, spikes were scored as storms.

**Detector.** A shock is a pressure rise of at least 1.0 hPa in 10 minutes with a gust of at least 18 kt that is at least 8 kt above the prior wind. Arrival time is the steepest 3-minute rise. At these time scales the daily pressure cycle is negligible,
so no tide-style removal was needed.

**Results.**

- 79 shocks in seven months across 28 stations, in 49 groups; 7 groups had 3 or more stations and 4 had 4 or more. The plane-wave fit worked on 3 events, giving 5 causal predictions.
- Timing error versus lead: 11 min lead, -5 min error; 21 min, +12; 75 min, -9; 114 min, -60; 143 min, -121. Short leads were usable; long ones failed because fronts curve and slow.
- After cleaning, only 3 abrupt strong-gust arrivals (first gust of at least 30 kt after 30 quiet minutes, reaching at least 35 kt within 30 minutes) existed in the period, and none was warned. Most strong wind here is not a pressure shock.
- 50 warnings were issued; 42% were followed by a gust of at least 25 kt within 20 minutes of the predicted time, against a chance rate of 2.7%. The warnings are not independent, and only 16% matched a detected shock at the target.

**Conclusion.** Not disproven and not demonstrated. The sample is tiny, the Northwest has few shocks, and ASOS spacing (50 to 150 km) is coarse. A fair test needs a dense network and convective outflows, for example the Oklahoma Mesonet in spring, and the right question is whether surface data improves a radar baseline (an ablation), not whether it beats radar alone.

## 3. Radar around the five frontal arrivals

For the 5 predicted arrivals above, the radar mosaic showed echoes within 50 km for the whole 3 hours before the wind shift in every case (frontal rain). "First echo" therefore says nothing about when the shift arrives. Some values reached 72 dBZ, which suggests ground clutter or an unverified dBZ conversion. This comparison is not informative; a fair one needs storm-edge tracking.

## 4. Correcting the HRRR's position with radar (model displacement)

**Question.** The HRRR often has a rain area of the right shape in the wrong place. If the offset between the model's field for "now"
and the radar at "now" is measured, does moving the model's next 12 hours by that offset improve the forecast?

**Data.** HRRR composite reflectivity (`REFC`, the first field of each `wrfsfc` file in `noaa-hrrr-bdp-pds`, read with a byte-range
request) and the MRMS composite, both put on the 0.04 degree grid as a 4 x 4 block maximum of a 0.01 degree grid. Same dates as
section 1: development the 8th and 22nd, held out the 15th, all months of 2025. Issue times 03, 09, 15 and 21 UTC (all hours of the
day, unlike section 1). At issue time T the forecast used is the HRRR run started at T-2h, which is complete in the bucket by T; its
2-hour field is the model's "now" and its 3- to 14-hour fields are leads of 1 to 12 hours. Scored against MRMS at each whole hour, only
inside the HRRR domain. FSS is given at 22 km (5 cells) and 92 km (21 cells).

**Methods.**

| Name | What it does |
|---|---|
| `hrrr` | The HRRR run unchanged (baseline) |
| `extrap` | The site's radar extrapolation (section 1, `trpm`) run out to 12 hours, for reference |
| `hrrrqm` | HRRR with a fixed value mapping learned once from all development dates (an ordinary bias correction) |
| `shift` | DIS optical flow from the model's "now" field to the radar at "now", computed on a 4x coarser grid, smoothed (sigma 16 cells, about 70 km), capped at 40 cells; the model's field for each lead is moved by the offset times exp(-L / 6 h) |
| `shiftpm` | `shift`, then the model's values mapped so that its "now" field has the radar's value distribution at "now" |
| `blend` | `extrap` handed over to `shiftpm` with weight exp(-L / 3 h) on the radar extrapolation, then probability matched to the member with the larger weight |

Settings chosen on the development dates from a small grid (smoothing 8, 16, 32 cells; full or 4x coarser grid; decay none, 3 h, 6 h;
hand-over 1, 2, 3 h; with and without the value mapping). Without a decay, the shift made 6- to 12-hour forecasts worse; with a 6-hour decay
it helped at every lead. Plain averaging in the blend lowered the area bias to 0.4 to 0.5 at 30 dBZ (strong cells washed out), which the
probability matching fixed.

**Held-out result** (12 dates, 48 issue times). CSI at 30 dBZ, with FSS at 92 km in brackets:

| Method | 1 h | 2 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|---|
| hrrr | 0.149 (0.59) | 0.146 (0.58) | 0.142 (0.57) | 0.139 (0.55) | 0.127 (0.51) |
| extrap | 0.346 (0.86) | 0.232 (0.67) | 0.167 (0.52) | 0.072 (0.23) | 0.029 (0.10) |
| hrrrqm | 0.138 (0.61) | 0.135 (0.60) | 0.135 (0.60) | 0.134 (0.59) | 0.122 (0.55) |
| shift | 0.167 (0.63) | 0.155 (0.60) | 0.148 (0.58) | 0.142 (0.56) | 0.130 (0.52) |
| shiftpm | 0.173 (0.67) | 0.161 (0.63) | 0.153 (0.61) | 0.145 (0.59) | 0.131 (0.53) |
| blend | 0.333 (0.84) | 0.230 (0.70) | 0.191 (0.62) | 0.151 (0.58) | 0.131 (0.53) |

Gain over `hrrr` at 30 dBZ, median and 95% bootstrap interval over dates:

| Method | Score | 1 h | 2 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|---|---|
| shift | CSI | +0.017 [+0.012, +0.021] | +0.009 [+0.004, +0.014] | +0.006 [+0.001, +0.010] | +0.003 [-0.001, +0.006] | +0.003 [-0.000, +0.005] |
| shift | FSS 92 km | +0.039 [+0.016, +0.057] | +0.020 [+0.005, +0.036] | +0.013 [+0.001, +0.029] | +0.010 [+0.003, +0.018] | +0.009 [+0.003, +0.014] |
| shiftpm | CSI | +0.023 [+0.015, +0.033] | +0.015 [+0.006, +0.024] | +0.010 [+0.003, +0.021] | +0.005 [-0.002, +0.017] | +0.004 [-0.003, +0.014] |
| shiftpm | FSS 92 km | +0.075 [+0.040, +0.124] | +0.055 [+0.024, +0.093] | +0.043 [+0.015, +0.080] | +0.037 [+0.005, +0.076] | +0.024 [-0.004, +0.055] |
| blend | CSI | +0.183 [+0.172, +0.198] | +0.085 [+0.072, +0.102] | +0.048 [+0.036, +0.063] | +0.011 [+0.003, +0.023] | +0.004 [-0.002, +0.015] |

`blend` against `extrap`, CSI at 30 dBZ: -0.013 [-0.018, -0.008] at 1 h, -0.002 [-0.010, +0.007] at 2 h, +0.023 [+0.010, +0.039] at 3 h,
+0.077 [+0.046, +0.113] at 6 h.

POD / FAR / area bias at 30 dBZ, 3 hours: hrrr 0.32 / 0.80 / 1.58; shift 0.32 / 0.79 / 1.50; shiftpm 0.31 / 0.77 / 1.31; blend 0.37 / 0.72 / 1.31;
extrap 0.27 / 0.69 / 0.87; hrrrqm 0.23 / 0.75 / 0.94. At 40 dBZ the HRRR's area bias is about 2.0 at 3 hours.

West of 105 W there is no gain from `shift` or `shiftpm` (CSI at 30 dBZ, 3 h: hrrr 0.095, shift 0.093, shiftpm 0.086); the HRRR's area bias
there is 2.5 to 2.9. The blend still helps in the West through the radar extrapolation at short leads.

**Findings.**

- **The displacement correction works, and the gain is small.** Moving the model to where the radar shows the rain improved the HRRR on
  held-out dates at 1 to 3 hours (CSI +11%, +6% and +4% relative), with intervals that exclude zero; at 6 and 12 hours the CSI gain is not
  distinguishable from zero, though FSS at 92 km still improves slightly. The development gains replicated (dev: +0.021, +0.011, +0.006).
- **Using today's radar intensity as well helps more** (`shiftpm`), mostly in neighborhood skill: FSS at 92 km +0.04 at 3 and 6 hours.
- **The useful product is the hand-over.** Radar extrapolation is far better than the model for the first two hours and far worse after
  four. The blend is about as good as extrapolation at 1 to 2 hours and better than both from 3 hours on, and it is never worse than the
  model. This is the "rest of today" forecast the site should show.
- **A fixed bias correction alone lowers CSI** (it removes the HRRR's over-forecast, which CSI rewards) and raises FSS at 6 to 12 hours. The gains
  of `shift` and `shiftpm` at short leads therefore come from using the current radar, not from correcting a constant bias.

**Caveats.**

- **Small sample:** 12 held-out dates with 4 issue times each. Regional intervals were not computed.
- **Settings chosen on development dates** from a small grid; held-out dates were used once.
- **Model latency.** The main test used the run started 2 hours before T. The check against the fresher run is below.
- **Reflectivity only.** This corrects where rain is, not temperature or wind. The HRRR's simulated reflectivity and the MRMS composite are
  different quantities; part of what the value mapping fixes is that difference, not a forecast error.
- **Area bias remains high** (1.3 at 30 dBZ for `shiftpm` and `blend`), inherited from the HRRR. A bias target near 1 would lower CSI and
  should be decided by how the forecast is displayed (probabilities rather than a yes/no area).
- **Truth is radar**, as in section 1.

**Check against the fresher HRRR run.** HRRR forecast hours reach the bucket about 52 minutes (hour 0) to 77 minutes (hour 14) after the run
starts (measured on two dates). At T, the run started at T-1h therefore has only its first 3 or 4 hours; its 13-hour field arrives about
15 minutes after T. Assuming it is complete at T gives the baseline a small advantage, so this is the harder test. Same frozen settings,
held-out dates only (`WW_LAG=1`):

| Method | 1 h | 2 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|---|
| hrrr (run started T-1h) | 0.165 | 0.156 | 0.152 | 0.144 | 0.130 |
| shift | 0.177 | 0.165 | 0.159 | 0.147 | 0.134 |
| shiftpm | 0.184 | 0.172 | 0.164 | 0.150 | 0.135 |
| blend | 0.338 | 0.238 | 0.199 | 0.155 | 0.135 |

CSI at 30 dBZ. Gain of `shift` over this baseline: +0.012 [+0.007, +0.017] at 1 h, +0.009 [+0.005, +0.013] at 2 h, +0.007 [+0.003, +0.012]
at 3 h, +0.003 [-0.000, +0.006] at 6 h, +0.004 [+0.001, +0.006] at 12 h. The fresher run is better by about 0.016 at 1 hour, and the
displacement gain shrinks there (from +11% to +7% relative) but remains, with intervals that exclude zero at 1 to 3 hours. The blend's gain at 3 hours
is unchanged (+0.047 [+0.038, +0.061]).

## 5. Correcting temperature forecasts with the error stations show now

**Question.** If stations show that the forecast for "now" is off (for example 4 deg F too cold), does adding that error to the next 12
hours improve the temperature forecast, at stations and at places between them? And does carrying the error downstream with the wind
add anything?

**Data.** Hourly 2 m temperature from about 2,400 ASOS and AWOS stations in the contiguous US (Iowa Environmental Mesonet, routine METARs,
the report nearest each whole hour within 15 minutes; values outside -60 to 130 deg F dropped). Models at the nearest grid point: the NBM
(National Blend of Models, NOAA's calibrated multi-model blend that NWS forecasts start from), run started at T-2h, the freshest complete at T
(runs reach the bucket 70 to 90 minutes after they start); and the HRRR, run started at T-1h (slightly optimistic, see section 4). Same dates and
issue times as section 4 (03, 09, 15, 21 UTC; development the 8th and 22nd, held out the 15th). Errors at T larger than 20 deg F are treated as bad
readings and not used. Score: mean absolute error (MAE) and RMSE in deg F at all stations with an observation, by lead.

**Methods** (each added to the model's forecast):

| Name | Correction |
|---|---|
| `static` | Minus the station's mean error at that lead over the development dates (an ordinary fixed bias correction) |
| `own` | The station's own error at T, fading as exp(-L / 6 h); `own fit`: instead of the fixed fade, a weight per issue hour and lead fitted by least squares on the development dates |
| `field` | A Gaussian-weighted mean (sigma 50 km) of the errors at nearby stations, **leaving out the station being scored**, which is what a place without a station gets; shrunk toward zero where stations are sparse; same fades |
| `field, k=1` | The same, read at the point the air came from (backward trajectory through the HRRR 10 m wind) |

On the development dates: sigma 50 km beat 25, 100 and 200 km; a 6-hour fade beat 3, 12 and 24 hours (with 24 hours the correction made
6- to 12-hour forecasts worse); trajectories with 1x and 2x the 10 m wind made no difference and 4x made the forecast worse.

**Held-out result** (12 dates, 48 issue times, about 2,200 stations each hour). MAE in deg F:

| Method | 1 h | 2 h | 3 h | 6 h | 9 h | 12 h |
|---|---|---|---|---|---|---|
| NBM | 2.00 | 2.04 | 2.04 | 2.09 | 2.15 | 2.16 |
| NBM + static | 1.98 | 2.02 | 2.02 | 2.07 | 2.13 | 2.15 |
| NBM + own fit (at a station) | 1.14 | 1.46 | 1.65 | 1.97 | 2.10 | 2.15 |
| NBM + field fit (between stations) | 1.53 | 1.66 | 1.78 | 2.01 | 2.11 | 2.15 |
| HRRR | 2.00 | 2.14 | 2.27 | 2.46 | 2.60 | 2.65 |
| HRRR + own fit | 1.22 | 1.61 | 1.89 | 2.33 | 2.53 | 2.62 |
| HRRR + field fit | 1.77 | 1.94 | 2.11 | 2.40 | 2.57 | 2.64 |

Change in MAE against the NBM, median [95% interval over dates]:

| Method | 1 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|
| static | -0.026 [-0.039, -0.013] | -0.024 [-0.039, -0.011] | -0.019 [-0.031, -0.007] | -0.013 [-0.028, +0.002] |
| own, 6 h fade | -0.860 [-0.965, -0.763] | -0.382 [-0.446, -0.320] | -0.104 [-0.136, -0.075] | -0.015 [-0.027, -0.005] |
| own fit | -0.860 [-0.960, -0.766] | -0.388 [-0.450, -0.327] | -0.116 [-0.146, -0.089] | -0.015 [-0.028, -0.004] |
| field, 6 h fade | -0.427 [-0.511, -0.357] | -0.230 [-0.277, -0.188] | -0.070 [-0.089, -0.052] | -0.007 [-0.014, -0.001] |
| field fit | -0.468 [-0.565, -0.389] | -0.264 [-0.323, -0.213] | -0.080 [-0.105, -0.058] | -0.007 [-0.016, +0.002] |
| field, k=1 (wind) | -0.431 [-0.518, -0.360] | -0.243 [-0.292, -0.198] | -0.081 [-0.104, -0.060] | -0.010 [-0.019, -0.002] |

By region (NBM, field fit, 3 hours): east of 105 W 1.99 to 1.70 (15% lower); west of 105 W 2.24 to 2.07 (8% lower), where stations are farther
apart and terrain makes errors more local.

The fitted weights follow the day: errors at 03 UTC (evening in the US) persist longest (weight 0.68 after 3 hours, 0.21 after 12); errors at
09 UTC (before dawn) vanish after sunrise (0.71 after 3 hours, 0.20 after 7).

**Findings.**

- **Today's error is the strongest signal tested so far.** Adding the error stations show now to NOAA's own calibrated blend cuts its error by
  43% at 1 hour, 19% at 3 hours and 6% at 6 hours at stations, and by 23%, 13% and 4% at places between stations. All intervals exclude zero up to
  6 hours. A fixed bias correction gains about 1%; the NBM is already calibrated, and the gain comes from today's information.
- **The idea is not new.** Forecasters do this by eye, and adjusting a forecast with the latest observations is a known technique. What
  matters for the site: no public forecast we know of updates every hour between model runs in this way. That is from memory and has not been checked.
- **Carrying the error downstream with the wind did not help.** On the development dates it made no difference at 1x and 2x the 10 m wind and made
  the forecast worse at 4x. On the held-out dates the 1x version was within noise of the plain field. Surface temperature errors here are mostly
  local (terrain, cloud, snow cover, the daily cycle), not carried by the air mass over 12 hours. Fronts are the case where carrying should matter;
  they were not examined separately.
- **The NBM is the right base.** Corrected, the HRRR is still worse than the corrected NBM at every lead.

**Caveats.**

- **Scored at stations only.** The "between stations" numbers leave out the scored station, which is a fair stand-in for a place without one
  only where stations are about as dense as at airports. Rural and mountain places are farther from stations than the average airport is
  from its neighbors.
- **Small sample** (12 held-out dates). Fade and radius chosen on development dates; held-out dates used once.
- **Observation timing:** the observation used at T is the report nearest T within 15 minutes. Most are the routine report at about 7 minutes
  before the hour, but where it is missing a report up to 15 minutes after T is used, which would not exist yet in real time.
- **Station errors include representativeness** (an airport sensor against a 2.5 to 3 km grid cell); the correction partly learns those, which
  is useful at the station and less so 50 km away.

## 6. Combining both models and many nearby stations

**Question.** Section 5 used one signal at a time (a station's own error, or a smoothed field of its neighbors' errors, each with the NBM).
Does using both models (NBM and HRRR) and several groups of nearby stations together, with weights or a learned model, do better?

**Data.** The same as section 5 (dates, issue times, stations, models, the 20 deg F error limit). The target is the NBM's error at T + L. Every
method is scored on the same rows: those where the station had a usable error at T (97.7% of held-out rows).

**Predictors** (all known at T):

| Name | What it is |
|---|---|
| `own_nbm`, `own_hrrr` | The station's own error at T against each model (used only for "at a station") |
| `f50_nbm`, `f150_nbm` | Gaussian-weighted mean of errors at other stations within about 50 km and 150 km (the station itself left out) |
| `f50_hrrr` | The same for the HRRR |
| `dens50` | The sum of the 50 km weights (how many stations are near) |
| `dmod_L`, `dmod_0` | HRRR minus NBM at T + L and at T (where the two models disagree) |
| `dnbm` | NBM at T + L minus NBM at T (the forecast change) |
| hour, lead, latitude, longitude, elevation | |

**Methods** (each added to the NBM). Linear: one least-squares weight per predictor, per issue hour and lead. Learned: gradient-boosted trees
(scikit-learn `HistGradientBoostingRegressor`, 300 iterations, learning rate 0.08, 63 leaves, at least 200 rows per leaf), one model for all
hours and leads. All fitted on the development dates only; settings were not tuned.

| Name | Predictors |
|---|---|
| `own` | `own_nbm` (section 5's own fit) |
| `own+near` | `own_nbm`, `f50_nbm`, `f150_nbm` |
| `own+near+models` | `own_nbm`, `own_hrrr`, `f50_nbm`, `f150_nbm`, `f50_hrrr`, `dmod_L`, `dmod_0` |
| `station-gbm` | Trees on all predictors |
| `near` | `f50_nbm` (section 5's field fit) |
| `near+models` | `f50_nbm`, `f150_nbm`, `f50_hrrr`, `dmod_L`, `dmod_0` |
| `between-gbm` | Trees on all predictors except `own_*` (what a place without a station gets) |

**Held-out result** (12 dates). MAE in deg F:

| Method | 1 h | 2 h | 3 h | 6 h | 9 h | 12 h |
|---|---|---|---|---|---|---|
| NBM | 2.00 | 2.04 | 2.03 | 2.08 | 2.14 | 2.15 |
| At a station: `own` | 1.12 | 1.44 | 1.64 | 1.96 | 2.09 | 2.13 |
| `own+near` | 1.08 | 1.39 | 1.60 | 1.95 | 2.08 | 2.14 |
| `own+near+models` | 1.05 | 1.35 | 1.57 | 1.91 | 2.05 | 2.12 |
| `station-gbm` | 1.07 | 1.33 | 1.53 | 1.84 | 1.99 | 2.06 |
| Between stations: `near` | 1.53 | 1.66 | 1.77 | 2.00 | 2.10 | 2.14 |
| `near+models` | 1.48 | 1.61 | 1.73 | 1.96 | 2.08 | 2.13 |
| `between-gbm` | 1.46 | 1.57 | 1.68 | 1.89 | 2.01 | 2.06 |

Change in MAE, median [95% interval over dates]:

| Comparison | 1 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|
| `own+near+models` vs `own` | -0.073 [-0.084, -0.064] | -0.070 [-0.087, -0.052] | -0.049 [-0.066, -0.037] | -0.018 [-0.029, -0.006] |
| `station-gbm` vs `own` | -0.055 [-0.066, -0.046] | -0.104 [-0.125, -0.084] | -0.120 [-0.142, -0.101] | -0.077 [-0.100, -0.052] |
| `near+models` vs `near` | -0.044 [-0.052, -0.036] | -0.035 [-0.045, -0.025] | -0.038 [-0.054, -0.024] | -0.018 [-0.030, -0.007] |
| `between-gbm` vs `near` | -0.066 [-0.073, -0.059] | -0.085 [-0.100, -0.069] | -0.112 [-0.134, -0.095] | -0.080 [-0.100, -0.059] |
| `between-gbm` vs NBM | -0.530 [-0.634, -0.449] | -0.350 [-0.416, -0.292] | -0.192 [-0.231, -0.156] | -0.087 [-0.113, -0.062] |

**Findings.**

- **Yes, combining helps, and the gain lasts longer.** Against the NBM, the learned model between stations cuts error by 27% at 1 hour, 17% at
  3 hours, 9% at 6 hours and 4% at 12 hours (section 5's single field: 23%, 13%, 4%, 0%). At a station: 47%, 25%, 12%, 4%. Every interval
  excludes zero.
- **Where the HRRR and the NBM disagree is useful information.** Adding the HRRR's error and the HRRR-minus-NBM difference to the linear
  methods gains about 0.04 to 0.07 deg F at every lead. The two models are not just averaged: the correction learns when to trust which.
- **A linear fit is best at 1 hour at a station; the trees are best from 3 hours on.** At 1 hour the station's own error almost settles it;
  later, the corrections depend on hour, lead and place in ways a single weight cannot express.

**Caveats.**

- Part of the trees' gain comes from latitude, longitude and elevation (section 7: without them the gain against the NBM at 6 hours falls from
  0.19 to 0.16 deg F). The development and held-out dates are in the same months of the same year, so a location-dependent bias that held through
  2025 can be learned and still score well here. A test on another year is needed before trusting that part.
- Same sample and scoring caveats as section 5 (12 held-out dates, scored at airports only, observation timing).

## 7. Snow cover and cloud cover

**Question.** Models often err in temperature where their snow cover is wrong (snow keeps the air colder, especially at night and in the
morning). Does telling the correction where there is snow, and where the model's snow disagrees with the observed snow, reduce the error? And
does the forecast cloud cover help?

**Data.** Observed snow: snow depth from NOAA NOHRSC SNODAS (daily analysis valid 06 UTC, about 1 km; the latest analysis valid at or before T,
which is slightly optimistic because SNODAS appears some hours after its valid time). Model snow: HRRR (run started at T-1h) snow cover and
snow depth at T. Cloud: HRRR total cloud cover at T and at T + L. All at the nearest grid point to each station. Predictors added to section 6:

| Name | What it is |
|---|---|
| `snow_obs` | SNODAS snow depth (mm) |
| `snow_mod_cover`, `snow_mod_depth` | HRRR snow cover (percent) and depth (mm) |
| `snow_mismatch` | Observed snow (at least 25 mm) minus model snow (cover at least 50%): +1, 0 or -1 |
| `cloud_L`, `cloud_0` | HRRR total cloud cover at T + L and at T |

Scored on all rows and on two subsets: rows with snow (observed or in the model; 10.9% of held-out rows, on 8 of the 12 held-out dates) and rows
where the two disagree. Same tree settings as section 6, not tuned.

**Held-out result.** MAE in deg F:

| Method | All 1 h | 3 h | 6 h | 12 h | Snow rows 1 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|---|---|---|---|
| NBM | 2.00 | 2.03 | 2.08 | 2.15 | 2.09 | 2.18 | 2.24 | 2.35 |
| `between-gbm` | 1.46 | 1.68 | 1.89 | 2.06 | 1.51 | 1.75 | 1.99 | 2.22 |
| `between-gbm` + snow | 1.47 | 1.68 | 1.89 | 2.06 | 1.52 | 1.75 | 2.00 | 2.25 |
| `between-gbm` + cloud | 1.45 | 1.67 | 1.86 | 2.04 | 1.51 | 1.74 | 1.98 | 2.19 |
| `between-gbm` + snow + cloud | 1.45 | 1.67 | 1.86 | 2.04 | 1.51 | 1.74 | 1.98 | 2.22 |
| `between-gbm` without lat, lon, elevation | 1.49 | 1.71 | 1.92 | 2.10 | 1.54 | 1.78 | 2.04 | 2.24 |
| `station-gbm` | 1.07 | 1.53 | 1.84 | 2.06 | 1.00 | 1.53 | 1.92 | 2.19 |
| `station-gbm` + snow + cloud | 1.07 | 1.52 | 1.81 | 2.03 | 1.02 | 1.51 | 1.89 | 2.18 |

Change in MAE against `between-gbm`, median [95% interval over dates]:

| Added | Rows | 1 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|---|
| snow | all | +0.002 [+0.000, +0.004] | -0.001 [-0.003, +0.001] | -0.001 [-0.005, +0.004] | +0.000 [-0.004, +0.008] |
| snow | snow | +0.008 [+0.000, +0.020] | -0.005 [-0.011, +0.009] | +0.005 [-0.022, +0.041] | +0.034 [-0.009, +0.109] |
| snow | mismatch | +0.001 [-0.013, +0.016] | -0.002 [-0.016, +0.019] | +0.031 [+0.013, +0.054] | +0.045 [-0.012, +0.155] |
| cloud | all | -0.010 [-0.014, -0.006] | -0.015 [-0.020, -0.011] | -0.022 [-0.033, -0.012] | -0.024 [-0.034, -0.016] |
| cloud | snow | -0.005 [-0.019, +0.004] | -0.012 [-0.033, -0.002] | -0.010 [-0.036, +0.014] | -0.026 [-0.044, -0.010] |

**Findings.**

- **Snow cover added nothing.** On all rows and on snow rows the change is within noise; on the rows where model and observed snow disagree it
  is slightly worse at 6 hours. The likely reason: the station's current error already carries the snow effect. A model that is too warm over
  unreported snow is too warm at T as well, and sections 5 and 6 already correct for that. Snow would matter more for days 2 to 7, where there
  is no current error to lean on; that was not tested.
- **Cloud cover helps a little:** 0.01 to 0.02 deg F (about 1%) at all leads, intervals excluding zero. Small, but consistent.
- **Location matters to the trees.** Without latitude, longitude and elevation the learned model loses about 0.02 to 0.03 deg F at every lead (see
  the caveat in section 6).

**Caveats.**

- Only 8 held-out dates had snow, so the snow-row intervals are wide; an effect of a few hundredths of a degree could be missed.
- SNODAS is an analysis, not an observation at the station, and its timing here is slightly optimistic. The HRRR's snow is a stand-in for the
  NBM's snow, which the NBM does not publish; the NBM blends models whose snow may differ.
- Snow cover was tested only as an input to the next-12-hours correction, not as a correction for the next days.

## 8. Dew point, wind and gusts

**Question.** Does the method of sections 5 to 7 (the NBM corrected with the current error at stations, both models and nearby stations) also
improve dew point, wind speed and gusts over the next 12 hours?

**Data.** Same stations, dates, issue times and models as section 5 (`fetch_vars.py`). Observed: dew point, the METAR 2-minute mean wind and the
reported gust; quality control as described in the script. Forecast: NBM dew point, 10 m wind and 10 m gust (run started at T-2h), HRRR dew point,
10 m wind and surface gust (T-1h). Same methods and settings as section 6, plus the cloud predictors of section 7; nothing tuned. Errors above
20 deg F (dew point), 25 kt (wind) and 30 kt (gust) treated as bad readings.

**Held-out result** (12 dates). MAE, dew point in deg F, wind in kt:

| | 1 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|
| Dew point, NBM | 2.05 | 2.11 | 2.18 | 2.27 |
| at a station (`station-gbm+cloud`) | 1.09 | 1.57 | 1.86 | 2.10 |
| between stations, linear (`near+models`) | 1.62 | 1.82 | 2.00 | 2.18 |
| between stations, trees (`between-gbm+cloud`) | 1.56 | 1.74 | 1.92 | 2.11 |
| Wind speed, NBM | 2.29 | 2.25 | 2.29 | 2.33 |
| at a station (`station-gbm+cloud`) | 1.80 | 1.99 | 2.10 | 2.17 |
| between stations, linear (`near+models`) | 2.06 | 2.11 | 2.20 | 2.28 |
| between stations, trees (`between-gbm+cloud`) | 2.00 | 2.05 | 2.12 | 2.17 |

Change in MAE against the NBM, median [95% interval over dates]:

| | 1 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|
| Dew point, `near+models` | -0.423 [-0.512, -0.343] | -0.293 [-0.357, -0.231] | -0.179 [-0.221, -0.141] | -0.096 [-0.116, -0.076] |
| Dew point, `between-gbm+cloud` | -0.483 [-0.564, -0.406] | -0.363 [-0.425, -0.305] | -0.258 [-0.298, -0.221] | -0.161 [-0.181, -0.138] |
| Wind, `near+models` | -0.235 [-0.292, -0.197] | -0.131 [-0.174, -0.101] | -0.088 [-0.117, -0.066] | -0.050 [-0.074, -0.028] |
| Wind, `between-gbm+cloud` | -0.291 [-0.346, -0.253] | -0.199 [-0.240, -0.169] | -0.174 [-0.212, -0.150] | -0.151 [-0.179, -0.125] |

**Findings.**

- **Dew point behaves like temperature.** Between stations, error against the NBM is 24% lower at 1 hour, 17% at 3 hours, 12% at 6 hours and 7% at 12
  hours (trees); 21%, 14%, 8% and 4% with the linear method. All intervals exclude zero.
- **Wind gains less.** Between stations: 13% at 1 hour, 9% at 3 hours, 8% at 6 hours, 6% at 12 hours (trees); 10%, 6%, 4%, 2% (linear). Wind at a
  sensor depends strongly on its exposure (trees, buildings, terrain), so neighbors say less about it than about temperature.
- **Cloud cover adds little** (at most 0.01 deg F or kt).
- **Gusts: no valid result.** The NBM forecasts a gust every hour, while a METAR reports one only when gusts are clearly above the mean wind; where none
  was reported the mean wind was used. Against that target the NBM's gust is 4.0 kt too high on average (dew point -0.4 deg F, wind -0.1 kt), and the
  corrections mostly learn this difference of definitions: the apparent gain is nearly constant out to 12 hours (1.9 kt), which is the sign of a bias,
  not of current information. A fair test needs a gust observation every hour (for example the peak wind in the 1-minute ASOS data) or a probability
  forecast of gusts above a threshold. Gusts stay with the NBM until then.

**Caveats.**

- The trees use latitude, longitude and elevation, and the same stations are in the development and held-out dates, so part of their "between
  stations" gain can be a learned bias of each station's location (section 6). The linear `near+models` rows do not use location and are the
  conservative figure for places without a station.
- Same sample and scoring caveats as section 5.

## 9. Against the official forecast, a second year, more training days, and ECMWF

Done 2026-12-04. Same stations, issue times, methods and scoring as sections 5 to 8; MAE in deg F (temperature, dew point) and kt (wind); lower
is better. "Between stations" is `between-gbm+cloud` (for temperature in the first table, `between-gbm`), the figure for a place without its
own station.

**The official NWS forecast (NDFD).** The gridded forecast behind weather.gov, from the NDFD archive on AWS (`fetch_ndfd.py`). For each issue
time the file used is the newest one whose name time is at least 10 minutes earlier, so it is the forecast a visitor could have seen. About 16
stations lie outside its forecast area (fill value 9999, stored as missing); every method is scored on the rows where the official forecast
exists (97% of held-out rows). 2025 held-out dates:

| | 1 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|
| Temperature, official NWS | 2.17 | 2.22 | 2.24 | 2.31 |
| NBM | 2.00 | 2.04 | 2.08 | 2.15 |
| between stations | 1.46 | 1.68 | 1.89 | 2.07 |
| Dew point, official NWS | 2.24 | 2.28 | 2.33 | 2.41 |
| NBM | 2.05 | 2.11 | 2.18 | 2.27 |
| between stations | 1.56 | 1.74 | 1.93 | 2.12 |
| Wind, official NWS | 2.40 | 2.38 | 2.42 | 2.46 |
| NBM | 2.29 | 2.25 | 2.29 | 2.33 |
| between stations | 2.00 | 2.05 | 2.12 | 2.17 |

Change in MAE against the official forecast, median [95% interval over dates]:

| | 1 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|
| Temperature, NBM | -0.166 [-0.188, -0.140] | -0.184 [-0.206, -0.160] | -0.154 [-0.174, -0.135] | -0.163 [-0.181, -0.134] |
| Temperature, between stations | -0.701 [-0.788, -0.621] | -0.535 [-0.599, -0.468] | -0.347 [-0.382, -0.312] | -0.248 [-0.283, -0.213] |
| Dew point, NBM | -0.189 [-0.223, -0.165] | -0.170 [-0.206, -0.148] | -0.146 [-0.171, -0.124] | -0.137 [-0.169, -0.110] |
| Dew point, between stations | -0.669 [-0.760, -0.588] | -0.532 [-0.608, -0.466] | -0.400 [-0.456, -0.355] | -0.296 [-0.330, -0.262] |
| Wind, NBM | -0.103 [-0.152, -0.071] | -0.130 [-0.188, -0.090] | -0.125 [-0.185, -0.087] | -0.129 [-0.193, -0.090] |
| Wind, between stations | -0.396 [-0.490, -0.339] | -0.328 [-0.422, -0.269] | -0.300 [-0.394, -0.246] | -0.279 [-0.366, -0.226] |

- The official forecast is slightly worse than the NBM at every lead for all three variables. Forecasters edit the NBM grids by hand every few
  hours, so between edits the official grid lags newer NBM runs.
- Against the official forecast, the correction between stations is 32% better at 1 hour and 11% at 12 hours for temperature, 30% and 12% for
  dew point, 17% and 11% for wind.

**Second year (2024).** Trained on the 2025 development dates as before and scored on the 15th of each month of 2024 (data never used in
development). `between-gbm-nogeo+cloud` leaves out latitude, longitude and elevation, so it cannot learn a bias tied to a station's location;
it is the conservative figure for places without a station (the caveat of sections 6 and 8).

| 2024 | 1 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|
| Temperature, NBM | 1.98 | 2.01 | 2.06 | 2.11 |
| between stations | 1.47 | 1.67 | 1.85 | 2.00 |
| between stations, no location | 1.49 | 1.69 | 1.88 | 2.02 |
| Dew point, NBM | 1.99 | 2.05 | 2.11 | 2.19 |
| between stations | 1.57 | 1.73 | 1.91 | 2.07 |
| between stations, no location | 1.61 | 1.78 | 1.96 | 2.11 |
| Wind, NBM | 2.36 | 2.35 | 2.40 | 2.44 |
| between stations | 1.97 | 2.04 | 2.11 | 2.20 |
| between stations, no location | 2.01 | 2.09 | 2.17 | 2.25 |

Change in MAE against the NBM, no location, median [95% interval over dates]:

| 2024 | 1 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|
| Temperature | -0.481 [-0.561, -0.406] | -0.318 [-0.392, -0.254] | -0.180 [-0.243, -0.130] | -0.086 [-0.122, -0.054] |
| Dew point | -0.374 [-0.439, -0.319] | -0.271 [-0.324, -0.221] | -0.150 [-0.182, -0.119] | -0.074 [-0.099, -0.046] |
| Wind | -0.348 [-0.469, -0.246] | -0.261 [-0.373, -0.167] | -0.227 [-0.324, -0.147] | -0.189 [-0.272, -0.116] |

- The gains hold in a year the model never saw, at about the size seen in 2025 (temperature with location: -0.51 at 1 hour in 2024 against
  -0.54 in 2025; -0.11 against -0.10 at 12 hours).
- Leaving out location costs a little: no-location error is 24%, 16%, 9% and 4% below the NBM for temperature (1, 3, 6, 12 h), 19%, 13%, 7%, 3%
  for dew point, 15%, 11%, 9%, 8% for wind. All intervals exclude zero.

**More training days.** Training on 48 development days (the 8th and 22nd as before, plus the 11th and 19th of each month of 2025) instead of 24,
scored on the same 2025 held-out dates:

| Between stations | 1 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|
| Temperature, 24 days / 48 days | 1.462 / 1.453 | 1.683 / 1.670 | 1.887 / 1.868 | 2.064 / 2.046 |
| Dew point, 24 / 48 | 1.563 / 1.553 | 1.744 / 1.733 | 1.924 / 1.910 | 2.114 / 2.100 |
| Wind, 24 / 48 | 2.001 / 1.991 | 2.046 / 2.037 | 2.115 / 2.108 | 2.174 / 2.166 |

A small, consistent gain (0.01 to 0.02). The live correction should train on all days collected, but more data is not a large lever.

**ECMWF as a predictor.** ECMWF IFS 0.25 degree from ECMWF open data (Google Cloud copy, 00 and 12 UTC runs only; `fetch_ecmwf.py`). Each issue
time uses the newest run published by then (run start 9 or 15 hours before, from the publication times on the AWS copy), 3-hourly steps
interpolated to hours. Added to the trees as ECMWF minus NBM at T+L and at T; scored on the rows with ECMWF (97%).

| | 1 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|
| Temperature, ECMWF alone | 3.07 | 3.00 | 2.97 | 3.04 |
| Dew point, ECMWF alone | 2.81 | 2.90 | 2.92 | 3.01 |
| Wind, ECMWF alone | 2.86 | 2.89 | 2.88 | 2.93 |

Change in MAE from adding ECMWF to `between-gbm+cloud`, median [95% interval over dates]:

| | 1 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|
| Temperature | +0.000 [-0.002, +0.003] | -0.005 [-0.007, -0.002] | -0.010 [-0.017, -0.004] | -0.009 [-0.014, -0.005] |
| Dew point | +0.000 [-0.003, +0.004] | -0.006 [-0.008, -0.004] | -0.010 [-0.014, -0.007] | -0.017 [-0.024, -0.010] |
| Wind | +0.004 [+0.002, +0.006] | +0.002 [-0.001, +0.004] | -0.003 [-0.006, -0.000] | +0.001 [-0.003, +0.004] |

- On its own, ECMWF at a station is much worse than the NBM (about 3.0 against 2.0 to 2.3): a 25 km grid point is often at another elevation
  than the station, and the run is 9 to 15 hours old when published.
- As a predictor it helps temperature and dew point by under 1% at 3 to 12 hours, growing with lead, and does not help wind. It is left out of
  the next-12-hours correction. The growth with lead suggests testing it again for Tomorrow and the Week.

**NBM version 5 (2026).** The NBM changed to version 5 in late April 2026. Scored on the 15th of May to November 2026 (7 dates, never used in
development), trained either on the 2025 development dates (NBM version 4) or on the 8th and 22nd of May to November 2026 (14 days, version 5).
The 2026 months differ from the 2025 ones, so the NBM's own error here (2.2) is not comparable with the 2025 tables.

| 2026 | 1 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|
| Temperature, official NWS | 2.19 | 2.23 | 2.25 | 2.32 |
| NBM version 5 | 2.21 | 2.18 | 2.22 | 2.27 |
| between stations, no location, trained on 2025 | 1.54 | 1.75 | 1.98 | 2.17 |
| between stations, no location, trained on 2026 | 1.51 | 1.71 | 1.92 | 2.09 |
| between stations, trained on 2026 | 1.48 | 1.67 | 1.86 | 2.03 |
| Dew point, official NWS | 2.20 | 2.25 | 2.31 | 2.41 |
| NBM version 5 | 2.23 | 2.25 | 2.29 | 2.35 |
| between stations, no location, trained on 2025 | 1.62 | 1.80 | 1.99 | 2.17 |
| between stations, no location, trained on 2026 | 1.60 | 1.77 | 1.94 | 2.11 |
| Wind, official NWS | 2.20 | 2.18 | 2.20 | 2.24 |
| NBM version 5 | 2.15 | 2.11 | 2.15 | 2.18 |
| between stations, no location, trained on 2025 | 1.92 | 1.98 | 2.04 | 2.09 |
| between stations, no location, trained on 2026 | 1.92 | 1.98 | 2.04 | 2.09 |

Change in MAE against the NBM, between stations, no location, trained on 2026, median [95% interval over dates]:

| 2026 | 1 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|
| Temperature | -0.690 [-0.841, -0.552] | -0.471 [-0.581, -0.380] | -0.301 [-0.429, -0.191] | -0.170 [-0.277, -0.096] |
| Dew point | -0.624 [-0.852, -0.480] | -0.483 [-0.711, -0.354] | -0.349 [-0.576, -0.218] | -0.233 [-0.451, -0.104] |
| Wind | -0.229 [-0.276, -0.192] | -0.129 [-0.170, -0.100] | -0.106 [-0.128, -0.087] | -0.087 [-0.117, -0.055] |

- The correction holds against NBM version 5: between stations without location, 31%, 22%, 14% and 8% lower error for temperature (1, 3, 6,
  12 h), 28%, 21%, 15% and 10% for dew point, 11%, 6%, 5% and 4% for wind. All intervals exclude zero.
- **Training on the current NBM version matters more than the number of days.** 14 days of version 5 beat 24 days of version 4 for
  temperature and dew point, most at longer leads (temperature at 12 hours: -0.170 against -0.096). Wind is the same either way. The live
  correction should retrain regularly on recent days, so a future NBM change is absorbed within weeks.
- In 2026 the official forecast is level with the NBM for temperature and dew point (intervals include zero) and worse for wind (+0.05 to
  +0.07 kt, intervals exclude zero).

**Other models (stopped).** Open-Meteo's archive of past forecasts (ECMWF, GFS with HRRR, ICON, GEM, JMA, Meteo-France, UK Met Office, its own
blend; `fetch_openmeteo.py`) was to rank those models at a sample of stations. The free service's rate limits and dropped connections allowed
only 3 of 12 dates in several hours, and a ranking would not change what is built (the NBM already blends most of them, and the useful
question, whether a model helps as a predictor, is the ECMWF test above). Stopped; not scored.

**Caveats.** Same sample and scoring caveats as section 5. Commercial forecasts (Microsoft, AccuWeather, The Weather Company) publish no
archive of past forecasts and could not be scored.

## 10. The 1 km loop: in-between images and the 1 km forecast

The map's loop (since 2026-12-04) uses every MRMS scan of the last hour at full resolution and a forecast at the same resolution, and
draws the time between two frames as motion: both frames are moved part of the way along a motion field and blended. Two questions:
how close are those in-between images to the real radar, and is the 1 km forecast at least as good as the 4.4 km forecast it replaces.
All scores at full resolution (0.01 degrees, about 1 km), one case per date at 21:00 UTC, development dates (8th and 22nd of 2025)
for the choice, held-out dates (15th) used once.

**In-between images** (`research/morph.py`). From scans A and B about 4 or 10 minutes apart, make the image at the time of a real scan
between them and score it against that scan. `near` = the nearer frame (a stepping loop); `fade` = A and B blended; `coarse` = moved
along the forecast's motion (4 x 4 maximum, 17 km smoothing, from 10 minutes before A); `pair` = moved along motion found between A and
B on a 2 km grid with 4 km smoothing. Mean absolute error (dBZ) over pixels with 10 dBZ or more in either, CSI at 35 dBZ, and
sharpness (mean gradient relative to the real scan).

| | gap | near | fade | coarse | pair |
|---|---|---|---|---|---|
| development, MAE | 4 min | 2.33 | 1.70 | 2.31 | 2.20 |
| development, MAE | 10 min | 3.12 | 2.71 | 2.53 | 2.49 |
| held out, MAE | 4 min | 2.67 | 1.93 | 2.54 | 2.50 |
| held out, MAE | 10 min | 3.44 | 2.96 | 2.71 | 2.64 |
| held out, CSI 35 dBZ | 4 min | 0.669 | 0.681 | 0.606 | 0.629 |
| held out, CSI 35 dBZ | 10 min | 0.577 | 0.547 | 0.580 | 0.598 |
| held out, sharpness | 10 min | 1.00 | 0.81 | 0.79 | 0.82 |

`pair` minus `coarse`, held out, 95% interval by date: MAE -0.07 (-0.09 to -0.05) at 10 minutes and -0.04 (-0.11 to +0.02) at 4
minutes; CSI 35 dBZ +0.018 (+0.012 to +0.025) and +0.023 (+0.005 to +0.052). The loop's past frames now use `pair` motion, found
between each scan and the scan about 4 minutes before it. With scans only 2 to 4 minutes apart, a plain fade is as close to the real
radar as any motion (MAE +0.57 in favor of `fade` at 4 minutes, held out); motion wins from about 10 minutes. The loop moves along
the motion anyway because a fade between scans reads as flicker rather than movement; the error of any in-between image at 2-minute
spacing is small next to the steps between scans. Every blended image is less sharp than a real scan (about 0.82 of its gradient).

**1 km forecast** (`research/fine_fc.py`). Same motion, trajectories, blur and probability matching as the 4.4 km forecast (section
1, `trpm`), applied to the scan itself instead of its 4 x 4 maximum. The 4.4 km forecast is scored on its 4 x 4 cells. Held out:

| lead | CSI 30 dBZ, 4.4 km | 1 km | difference (95%) | bias 4.4 km | bias 1 km | FSS 30 dBZ 25 km, 4.4 km | 1 km |
|---|---|---|---|---|---|---|---|
| 10 min | 0.500 | 0.579 | +0.079 (+0.069 to +0.085) | 1.63 | 0.93 | 0.891 | 0.965 |
| 30 min | 0.383 | 0.400 | +0.017 (+0.005 to +0.026) | 1.63 | 0.93 | 0.776 | 0.839 |
| 60 min | 0.300 | 0.299 | -0.001 (-0.012 to +0.008) | 1.58 | 0.90 | 0.644 | 0.682 |
| 90 min | 0.255 | 0.249 | -0.006 (-0.023 to +0.007) | 1.56 | 0.89 | 0.555 | 0.581 |

At 40 dBZ the 1 km forecast is better at 10 minutes (+0.056) and slightly worse later (-0.011, -0.009, -0.007; only the 90-minute
interval excludes zero). The development dates gave the same picture. The 1 km forecast replaced the 4.4 km frames when zoomed in.

**What this shows about the 4.4 km images.** Against 1 km truth, the 4 x 4 maximum shows 1.4 to 2.1 times the area that has rain
(bias at 20 to 40 dBZ). The zoomed-out map still uses these images; a mean or a quantile instead of the maximum is an open item.

**Caveats.** One case per date at one hour (21:00 UTC); 24 development and 12 held-out dates. The `pair` motion was tested with scans
about 4 and 10 minutes apart, not 2; the loop uses scans about 4 minutes apart to find it.

Reproduce: `cd research && python3 morph.py dev && python3 morph.py A && python3 fine_fc.py dev && python3 fine_fc.py A` (about 30
minutes each for the development dates; downloads are not kept; per-date results are cached under `$WW_DATA/morph` and `$WW_DATA/finefc`).

**Smoothing in time (2026-12-09).** Played as A-to-B morphs, the past still jittered: the composite changes shape at every scan, about
every 2 minutes, while the forecast is one frame carried along the motion. The map now draws each moment as a cubic B-spline in time over
four frames (the two either side and their neighbors), each moved along the motion to that moment. Checked by rendering the 1 km loop at
zoom 7 (Shreveport, 2026-12-09 17:24 UTC, one case) every 30 seconds from 40 to 20 minutes before the newest scan and taking the mean
absolute second difference in time of the screen pixels (uniform motion gives little; a sudden change gives much). Two-frame morph 3.32;
B-spline 2.84; one scan carried along the motion with no scan changes (the floor: a detailed image moving) 2.64. The part due to scan
changes drops from 0.68 to 0.20. Mean gradient of the images (sharpness) 5.16 and 5.12. Keeping only scans 6 minutes apart instead did
little (3.21). One case; this is a display choice, not a forecast, and was not scored against later radar.

## 11. Radar forecast beyond 90 minutes on the map (2026-12-09)

The preview map runs the radar extrapolation to 2 hours (section 4 shows it well ahead of the HRRR at 2 hours: CSI 0.232 against
0.146 at 30 dBZ, held out) and then shows `blend` (section 4, frozen settings) at whole hours to 6 hours (`pipeline/longrange.py`).
Differences from the research setup: the issue time is the newest scan, not a whole hour, so the model's "now" is the HRRR field
nearest to it (up to 30 minutes away), and the run is the newest one with the fields needed (1 to 3 hours old).

The blend's frames are more detailed than the radar forecast just before them (the radar forecast is blurred more with lead time). A
version with the radar forecast's smoothing applied after the blend (Gaussian, sigma 0.04 or 0.02 cells per minute of lead, then
probability matched to itself; `displace.py` "blur") was scored on the development dates only. At 30 dBZ, gain over `blend`: CSI
+0.015 [+0.010, +0.018] (0.04) and +0.012 [+0.010, +0.015] (0.02) at 3 hours, +0.024 and +0.026 at 6 hours; FSS at 92 km -0.074
[-0.082, -0.067] and -0.052 at 3 hours, -0.121 and -0.090 at 6 hours. Better on CSI, much worse on neighborhood skill: not adopted,
and the held-out dates were not used. The map shows the blend as tested.

## 12. Cloud forecast on the map (2026-12-09)

The preview map's cloud layer (`pipeline/satellite.py`) shows the NOAA GOES Clear Sky Mask cloud probability as opacity and the 10.3 um
brightness temperature as shade. Its forecast (`pipeline/satfcst.py`) was scored with `research/clouds.py`: 04:01 and 16:01 UTC on the
8th and 22nd of each month of 2025 (development; 45 of 48 cases, 3 without a scan) and on the 15th (held out; 24 of 24). Images from the
GOES-East CONUS sector on the 975 px national grid; cloudy where opacity is at least 128 (cloud probability about 0.6); scored inside the
radar rectangle where both images have coverage. Persistence is the image at t0. Means over cases; bootstrap 95% intervals of the
difference from persistence.

Development, first run (24 cases): extrapolation (motion from the images 20 minutes apart, smoothed over 6 cells, backward trajectory
tracing) against the radar's hand-over to the HRRR (its simulated GOES 11.2 um image, surface temperature minus brightness temperature
mapped to the observed opacity by quantiles at the hour nearest t0, offset toward the observation, blended with weight exp(-L / TB) on
the extrapolation). At 1 to 2 hours all variants are the extrapolation. From 3 hours, the hand-over is much worse than persistence for
TB of 1 or 3 hours (CSI -0.154 [-0.182, -0.129] and FSS -0.151 at 3 hours with TB 3, the radar's setting), and for TB 6 from 5 hours.
The model's cloud field one hour into its run already matches the observed mask poorly (CSI 0.43 in the first case checked). The
extrapolation alone: CSI +0.019 [+0.013, +0.026], FSS +0.018 at 3 hours; +0.019 [+0.012, +0.027], +0.022 at 6 hours. The hand-over
is not used.

Development, second run (45 cases, extrapolation only): motion smoothed over 6, 12, 24 or 48 cells of the half-size grid. Gains over
persistence at 6 hours: CSI +0.020, +0.020, +0.018, +0.015; FSS +0.023, +0.022, +0.021, +0.019; all intervals above zero at every
lead. Chosen: 24 cells (about 100 km), which loses at most 0.005 CSI against 6 cells and stretches the clouds much less at long leads
(with 6 cells the forecast at 6 hours shows marbled, sheared patterns).

Held out (24 cases), extrapolation with the motion smoothed over 24 cells, gain over persistence:

| Lead | CSI persistence | CSI forecast | CSI gain | FSS gain | POD | FAR | Bias |
|---|---|---|---|---|---|---|---|
| 1 h | 0.762 | 0.781 | +0.019 [+0.016, +0.022] | +0.010 [+0.008, +0.011] | 0.879 | 0.126 | 1.01 |
| 2 h | 0.707 | 0.727 | +0.020 [+0.016, +0.024] | +0.015 [+0.013, +0.018] | 0.845 | 0.163 | 1.01 |
| 3 h | 0.671 | 0.691 | +0.020 [+0.015, +0.025] | +0.018 [+0.015, +0.022] | 0.822 | 0.189 | 1.01 |
| 4 h | 0.643 | 0.665 | +0.021 [+0.016, +0.027] | +0.020 [+0.016, +0.025] | 0.805 | 0.210 | 1.02 |
| 5 h | 0.622 | 0.643 | +0.021 [+0.013, +0.028] | +0.021 [+0.015, +0.027] | 0.790 | 0.226 | 1.02 |
| 6 h | 0.604 | 0.624 | +0.020 [+0.010, +0.029] | +0.021 [+0.014, +0.029] | 0.776 | 0.240 | 1.02 |

FSS in 9-cell windows (about 75 km). The gain is small: clouds change slowly, so persistence is a strong baseline, and the forecast does
not create or remove clouds (afternoon cumulus, fog that burns off). The verification uses the same cloud mask product as the input,
which favors methods built from it; a model judged against a different cloud product might fare differently. Shown on the preview as
experimental.

## 13. Days 1 to 3: the NBM against the official forecast, and a station bias correction (2026-12-11)

Question: past the 12 hours of the hourly correction the site shows the official NWS forecast (NDFD). Is the NBM better there too, as it is in
the first 12 hours (section 9), and does removing each station's habitual error help? `dayahead.py`.

**Setup.** Issue times 03, 09, 15 and 21 UTC; leads 15 to 72 hours in 3-hour steps; same 2,425 stations and observations as sections 5 and 8.
NBM: the run started at T-3h (past 36 hours the NBM is 3-hourly, and only the 00/06/12/18 UTC runs reach the steps that line up with T), so it
is one hour older than in section 9. Official: the newest NDFD file at least 10 minutes before T. The NDFD files used end at about 64 hours,
so day 3 is scored at 51 to 63 hours. Station bias correction (`sbias`): for each station, variable and hour of the day (within an hour), the
mean error of the NBM's 1- to 12-hour forecasts on development dates before the issue date and at most W days before it, shrunk toward zero
(sum / (n + k)), added to the NBM. Chosen on the 19th of each month: W = 120 days (temperature, wind) and 365 days (dew point), k = 32 for all
three. k = 32 was the largest value tried, so a stronger shrink might do slightly better. Held-out: the 15th of each month of 2025, 48 issue
times, about 106,000 scored rows per lead; every method on the same rows (where the official forecast exists); intervals from resampling dates.

MAE (deg F, kt):

| | Day 1 (15-24 h) | Day 2 (27-48 h) | Day 3 (51-63 h) |
|---|---|---|---|
| Temperature, official | 2.41 | 2.58 | 2.76 |
| NBM | 2.28 | 2.44 | 2.64 |
| NBM + station bias | 2.24 | 2.41 | 2.62 |
| Dew point, official | 2.51 | 2.75 | 3.02 |
| NBM | 2.40 | 2.63 | 2.88 |
| NBM + station bias | 2.33 | 2.56 | 2.79 |
| Wind, official | 2.48 | 2.52 | 2.59 |
| NBM | 2.35 | 2.42 | 2.52 |
| NBM + station bias | 2.30 | 2.37 | 2.47 |

Differences, median [95% interval over dates]:

| | Day 1 | Day 2 | Day 3 |
|---|---|---|---|
| Temperature, NBM - official | -0.133 [-0.160, -0.104] | -0.135 [-0.166, -0.108] | -0.123 [-0.174, -0.079] |
| Temperature, station bias - NBM | -0.032 [-0.047, -0.015] | -0.036 [-0.050, -0.021] | -0.021 [-0.033, -0.006] |
| Dew point, NBM - official | -0.100 [-0.130, -0.078] | -0.113 [-0.134, -0.098] | -0.142 [-0.195, -0.103] |
| Dew point, station bias - NBM | -0.077 [-0.107, -0.041] | -0.071 [-0.097, -0.041] | -0.083 [-0.105, -0.063] |
| Wind, NBM - official | -0.122 [-0.179, -0.085] | -0.096 [-0.127, -0.070] | -0.073 [-0.091, -0.058] |
| Wind, station bias - NBM | -0.052 [-0.065, -0.038] | -0.056 [-0.073, -0.040] | -0.048 [-0.063, -0.034] |

**Findings.**

- **The NBM beats the official forecast on days 1 to 3** for all three variables, with intervals that exclude zero: 4 to 6% lower error for
  temperature and dew point, 3 to 5% for wind, even with an NBM run one hour older. This holds at every grid point, not only at stations: the
  comparison involves no station data.
- **The station bias correction adds a further 1 to 3%** (temperature about 1%, dew point about 3%, wind about 2%), intervals excluding zero.
  Together, against the official forecast: about 7% on day 1 for all three variables, 5 to 7% on day 3.
- **The station correction is measured at stations only.** It uses each station's own past errors, so it says nothing yet about a place
  between stations; spreading it there (as the hourly correction does) needs its own test with stations held out. The NBM result needs no
  such test.
- The gains are small next to the hourly correction in its first hours (about 30% at 1 hour), as expected: current errors fade within hours,
  and what remains is each place's habitual error and the lag of the official grid between forecasters' edits.

### 13a. Rerun with NBM version 5 (2026)

The 2025 test above used NBM version 4. Version 5 has been operational since late April 2026, and in the first 12 hours it is much closer to
the official forecast (section 9). Same method, rerun on the 15th of May to November 2026 (set C, 28 issue times, about 62,000 rows per
lead), with nothing tuned on 2026: the settings chosen on 2025 (W = 120 days for temperature and wind, 365 for dew point, k = 32). The station
bias comes from the 2026 development dates only (the 8th and 22nd, before each issue date), so that version 4 errors are not applied to
version 5; this means the bias had little history early in the period (one date for 15 May). `dayahead.py score C`, `results/dayahead_C.json.gz`.

MAE (deg F, kt):

| | Day 1 (15-24 h) | Day 2 (27-48 h) | Day 3 (51-63 h) |
|---|---|---|---|
| Temperature, official | 2.41 | 2.56 | 2.79 |
| NBM v5 | 2.37 | 2.49 | 2.70 |
| NBM v5 + station bias | 2.30 | 2.44 | 2.67 |
| Dew point, official | 2.51 | 2.70 | 3.00 |
| NBM v5 | 2.51 | 2.66 | 2.92 |
| NBM v5 + station bias | 2.42 | 2.59 | 2.84 |
| Wind, official | 2.30 | 2.44 | 2.60 |
| NBM v5 | 2.25 | 2.39 | 2.55 |
| NBM v5 + station bias | 2.24 | 2.38 | 2.54 |

Differences, median [95% interval over dates]:

| | Day 1 | Day 2 | Day 3 |
|---|---|---|---|
| Temperature, NBM - official | -0.041 [-0.086, 0.007] | -0.073 [-0.123, -0.022] | -0.087 [-0.155, -0.035] |
| Temperature, station bias - NBM | -0.066 [-0.091, -0.039] | -0.050 [-0.077, -0.025] | -0.033 [-0.058, -0.013] |
| Temperature, station bias - official | -0.107 [-0.151, -0.066] | -0.123 [-0.171, -0.080] | -0.120 [-0.193, -0.065] |
| Dew point, NBM - official | 0.002 [-0.074, 0.133] | -0.037 [-0.093, 0.055] | -0.078 [-0.118, -0.040] |
| Dew point, station bias - NBM | -0.091 [-0.119, -0.070] | -0.074 [-0.105, -0.051] | -0.077 [-0.130, -0.037] |
| Dew point, station bias - official | -0.090 [-0.153, 0.018] | -0.110 [-0.160, -0.044] | -0.156 [-0.207, -0.102] |
| Wind, NBM - official | -0.050 [-0.068, -0.038] | -0.043 [-0.061, -0.025] | -0.048 [-0.073, -0.031] |
| Wind, station bias - NBM | -0.012 [-0.022, -0.004] | -0.015 [-0.023, -0.006] | -0.012 [-0.023, -0.001] |
| Wind, station bias - official | -0.062 [-0.079, -0.048] | -0.058 [-0.081, -0.036] | -0.061 [-0.092, -0.033] |

**Findings (2026).**

- **NBM version 5 alone is no longer clearly better on day 1.** Its margin over the official forecast shrank to about a third of the 2025
  margin. Temperature: 2% better on day 1 (interval includes zero), 3% on days 2 and 3 (excluding zero). Dew point: equal on day 1, no
  clear difference on day 2, 3% better on day 3. Wind: 2% better on all three days (excluding zero). The official forecast now starts from
  version 5, which explains most of the change.
- **The station bias correction still helps, and more than in 2025 for temperature:** 3% on day 1, 2% on day 2, 1% on day 3 against the NBM;
  dew point 3 to 4%; wind about 0.5%. All intervals exclude zero, even with the short bias history.
- **NBM + station bias against the official forecast:** temperature 4 to 5% better on all three days, wind 2 to 3%, dew point 4 to 5% on
  days 2 and 3, all excluding zero; dew point on day 1 is 4% better but the interval includes zero.
- As in 2025, the station correction is measured at stations only. The NBM-alone comparison holds everywhere; the combined gain applies to
  places between stations only after the spreading test.

### 13b. Spreading the station bias to places between stations (2026-12-11)

Question: the station bias correction of 13 and 13a uses each station's own past errors. Does it carry to a place without a station?
Method (`spread`): for each station, the same sums from the other stations with Gaussian weights (sigma in km), the station itself left out,
shrunk toward zero: sum of w * error / (sum of w * count + k). W as chosen in 13. sigma (25, 50, 100 km) and k (8, 32, 128) chosen on the 19th
of each month of 2025; scored once on the 2025 held-out dates (A, NBM version 4) and on the 2026 dates (C, NBM version 5, bias from the 2026
development dates). `dayahead.py score spread`, `results/dayahead_spread.json.gz`.

On the development dates every setting made temperature and dew point worse than the NBM alone; the least bad was the strongest shrink
(sigma 25 km, k = 128: +0.006 deg F temperature, +0.012 dew point), which is close to applying no correction. Wind: sigma 100 km, k = 128,
-0.013 kt.

Change in MAE against the NBM alone, median [95% interval over dates]; the station's own bias (at stations) for comparison:

| | Day 1 | Day 2 | Day 3 |
|---|---|---|---|
| 2025, temperature, spread | +0.008 [+0.002, +0.013] | +0.002 [-0.005, +0.008] | +0.006 [-0.002, +0.014] |
| 2025, temperature, station's own | -0.032 [-0.047, -0.015] | -0.036 [-0.050, -0.021] | -0.021 [-0.033, -0.006] |
| 2025, dew point, spread | +0.005 [-0.011, +0.021] | +0.004 [-0.011, +0.020] | -0.002 [-0.017, +0.013] |
| 2025, wind, spread | -0.010 [-0.025, +0.003] | -0.015 [-0.035, +0.001] | -0.016 [-0.032, -0.004] |
| 2026, temperature, spread | -0.010 [-0.021, +0.001] | -0.004 [-0.016, +0.009] | +0.003 [-0.009, +0.015] |
| 2026, temperature, station's own | -0.066 [-0.091, -0.039] | -0.050 [-0.077, -0.025] | -0.033 [-0.058, -0.013] |
| 2026, dew point, spread | -0.016 [-0.036, -0.003] | -0.010 [-0.031, +0.006] | -0.011 [-0.047, +0.014] |
| 2026, wind, spread | +0.019 [+0.006, +0.030] | +0.017 [+0.003, +0.030] | +0.018 [+0.002, +0.036] |

**Findings.**

- **The station bias does not carry to places between stations.** Spread from neighbors it is within about 0.02 of the NBM alone for all
  three variables in both years, with no consistent sign: wind gained slightly in 2025 and lost in 2026; dew point day 1 gained 0.016 deg F
  (under 1%) in 2026 only. None of it passes the shipping rule consistently.
- What the station's own bias removes is local to the sensor and its site (exposure, siting, the mismatch between a point and a 2.5 km grid
  cell), not a regional error of the NBM. Unlike the hourly correction, whose current errors are shared by neighbors for a few hours, this
  part of the error is not shared.
- Consequence for the site: on days 1 to 3, a place between stations can get the NBM, not the station correction. The station correction
  applies at the station's own location only.

### 13c. Daily highs and lows, days 1 to 3 (2026-12-12)

Question: the site's day highs and lows come from the official forecast (NWS maxTemperature and minTemperature). Would the NBM's be better, and
does a station bias correction help? `hilo.py`, `results/hilo_C.json.gz`.

**Setup.** NBM version 5 TMAX and TMIN (run started at T-3h) against the official maxt and mint grids (newest file at least 10 minutes before T),
grid point nearest each station. In both products the contiguous-US maximum covers 12 to 00 UTC and the minimum 00 to 12 UTC. Day k is the k-th
period of each kind that starts at or after T (issue times 03, 09, 15, 21 UTC), so day 1 ends 15 to 33 hours after T. Observed: the METAR 6-hour
maximum and minimum groups (the maximum of those reported at 18 and 00 UTC covers 12 to 00 UTC exactly; the minimum of those at 06 and 12 UTC
covers 00 to 12 UTC); both reports required, so about 1,550 stations take part (most AWOS do not report the groups). Station bias: each
station's mean error of the NBM's highs (or lows) on the development dates (the 8th and 22nd of May to November 2026) before the issue date,
shrunk toward zero; `spread`: the same from nearby stations only, the station left out. k and sigma chosen on the development dates. Scored
once on the 15th of May to November 2026: 28 issue times, about 43,500 rows per day.

On the development dates the station bias made highs worse at every setting (the strongest shrink tried, k = 64, least: +0.019 deg F) and
lows better (k = 64: -0.033); spread made both worse at every setting. k = 64 was the largest value tried.

MAE (deg F):

| | Day 1 | Day 2 | Day 3 |
|---|---|---|---|
| High, official | 1.99 | 2.26 | 2.63 |
| NBM | 2.03 | 2.24 | 2.55 |
| NBM + station bias | 1.96 | 2.20 | 2.56 |
| NBM + spread bias | 2.01 | 2.25 | 2.61 |
| Low, official | 2.56 | 2.59 | 2.93 |
| NBM | 2.65 | 2.59 | 2.89 |
| NBM + station bias | 2.59 | 2.54 | 2.81 |
| NBM + spread bias | 2.65 | 2.59 | 2.87 |

Differences, median [95% interval over dates]:

| | Day 1 | Day 2 | Day 3 |
|---|---|---|---|
| High, NBM - official | +0.032 [-0.050, +0.139] | -0.018 [-0.062, +0.045] | -0.069 [-0.123, -0.027] |
| High, station bias - NBM | -0.060 [-0.110, -0.017] | -0.037 [-0.095, +0.011] | +0.012 [-0.052, +0.061] |
| High, station bias - official | -0.027 [-0.090, +0.039] | -0.054 [-0.080, -0.023] | -0.062 [-0.129, +0.014] |
| High, spread - NBM | -0.011 [-0.060, +0.032] | +0.009 [-0.043, +0.054] | +0.053 [-0.003, +0.096] |
| Low, NBM - official | +0.079 [+0.001, +0.188] | -0.005 [-0.036, +0.036] | -0.039 [-0.078, -0.006] |
| Low, station bias - NBM | -0.058 [-0.096, -0.018] | -0.046 [-0.089, -0.006] | -0.077 [-0.108, -0.043] |
| Low, station bias - official | +0.019 [-0.074, +0.164] | -0.050 [-0.114, +0.022] | -0.116 [-0.181, -0.055] |
| Low, spread - NBM | +0.001 [-0.026, +0.033] | +0.003 [-0.030, +0.030] | -0.015 [-0.040, +0.012] |

**Findings.**

- **For highs and lows the NBM is not better than the official forecast on days 1 and 2.** Day 1 lows are better in the official forecast
  (by 0.08 deg F, interval just excluding zero); day 1 highs and day 2 show no clear difference. On day 3 the NBM is better for both (about
  3% for highs, 1% for lows). Forecasters' edits evidently add most to the nearest highs and lows.
- **The station bias helps lows at stations** on all three days (2 to 3%, intervals excluding zero). For highs the evidence conflicts: it
  helped day 1 on the held-out dates but made highs worse on the development dates at every setting, so it does not pass.
- **Spread from neighbors it does nothing**, as for the hourly values (13b).
- Consequence: keep the official highs and lows on days 1 and 2. The NBM's day 3 values are better, but the gain is small and mixing sources
  between days would need its own check that highs and lows stay consistent with the hourly values.

### 13d. Blending the NBM with the official forecast and with MOS (2026-12-12)

Question: in 2026 the NBM and the official forecast are about equally good on days 1 to 3 (13a). Does their average beat both, and does adding
MOS, the NWS statistical guidance fitted for each station on years of its own observations, help further? `consensus.py`,
`results/blend_C.json.gz` (NBM and official, all stations), `results/consensus_C.json.gz` (with MOS).

**Setup.** Same issue times, leads, rows and held-out dates as 13a (the 15th of May to November 2026). MOS from the Iowa Environmental Mesonet
archive: MAV (GFS MOS) and MET (NAM MOS), at the age they would have in real time (the newest MAV is the run 9 hours before the issue time, the
newest MET the 00 or 12 UTC run at least 4 hours before it). Methods: `blend` = (NBM + official) / 2; `mean4` = the plain mean of the NBM, the
official forecast, MAV and MET; `fit` = weights for the four, summing to 1, fitted on the 2026 development dates. MOS is scored at the 1,906
stations that have it, on the rows where all four forecasts exist. On day 3 that is only the leads to 57 hours, because the MET run that is
available in real time ends there. A first score on a partial download (212 stations, all in four states) is superseded by this one.

MAE at all stations (temperature and dew point in deg F, wind in kt), and differences (median [95% interval over dates]):

| | Day 1 | Day 2 | Day 3 |
|---|---|---|---|
| Temperature, official / NBM / blend | 2.407 / 2.365 / 2.339 | 2.560 / 2.486 / 2.479 | 2.789 / 2.701 / 2.699 |
| blend - official | -0.068 [-0.087, -0.047] | -0.081 [-0.103, -0.059] | -0.089 [-0.123, -0.064] |
| blend - NBM | -0.027 [-0.056, +0.001] | -0.008 [-0.037, +0.020] | -0.002 [-0.031, +0.033] |
| Dew point, official / NBM / blend | 2.506 / 2.509 / 2.458 | 2.696 / 2.663 / 2.641 | 3.000 / 2.923 / 2.932 |
| blend - official | -0.049 [-0.081, +0.002] | -0.056 [-0.081, -0.023] | -0.068 [-0.088, -0.050] |
| blend - NBM | -0.049 [-0.131, -0.004] | -0.020 [-0.078, +0.012] | +0.009 [-0.015, +0.031] |
| Wind, official / NBM / blend | 2.297 / 2.247 / 2.251 | 2.437 / 2.394 / 2.399 | 2.601 / 2.551 / 2.562 |
| blend - NBM | +0.004 [+0.001, +0.007] | +0.005 [-0.003, +0.011] | +0.010 [+0.004, +0.019] |

At the stations with MOS:

| | Day 1 | Day 2 | Day 3 (to 57 h) |
|---|---|---|---|
| Temperature, official | 2.347 | 2.496 | 2.738 |
| NBM | 2.298 | 2.409 | 2.649 |
| blend | 2.279 | 2.410 | 2.650 |
| MAV alone / MET alone | 2.392 / 2.746 | 2.520 / 2.930 | 2.755 / 3.097 |
| mean4 | 2.109 | 2.224 | 2.409 |
| fit | 2.109 | 2.224 | 2.421 |
| mean4 - blend | -0.169 [-0.200, -0.144] | -0.186 [-0.236, -0.132] | -0.241 [-0.315, -0.173] |
| mean4 + station bias - blend + station bias | -0.121 [-0.146, -0.101] | -0.134 [-0.189, -0.076] | -0.183 [-0.275, -0.104] |
| Dew point, NBM / blend / mean4 | 2.328 / 2.313 / 2.208 | 2.509 / 2.510 / 2.402 | 2.750 / 2.768 / 2.593 |
| mean4 - blend | -0.104 [-0.161, -0.054] | -0.111 [-0.173, -0.007] | -0.176 [-0.278, -0.078] |
| Wind, NBM / blend / mean4 | 2.243 / 2.243 / 2.191 | 2.388 / 2.389 / 2.311 | 2.511 / 2.520 / 2.410 |
| mean4 - blend | -0.051 [-0.078, -0.031] | -0.076 [-0.123, -0.041] | -0.110 [-0.184, -0.053] |
| mean4 with MOS 3 hours old - mean4 (temperature) | -0.039 [-0.043, -0.035] | -0.029 [-0.040, -0.014] | -0.039 [-0.049, -0.030] |

**Findings.**

- **The blend of the NBM and the official forecast beats the official forecast** by 2 to 3% on every day and variable (the dew point day 1
  interval just reaches zero). Against the NBM alone it is no better except for dew point on day 1, and slightly worse for wind.
- **At stations with MOS, the plain mean of the NBM, the official forecast, MAV and MET is the best forecast tested in this section:** 7 to 9%
  better than the blend for temperature, 4 to 6% for dew point, 2 to 4% for wind, with every interval excluding zero; it stays well ahead
  with the station bias added to both.
- MOS alone is not better than the NBM nationally (MAV is worse by about 0.1 deg F, MET by 0.4 to 0.5). The gain comes from combining: the
  four forecasts' errors are partly independent. (On the first, four-state sample MAV alone beat the NBM; that does not hold nationally.)
- The plain mean is as good as the fitted weights, so the result does not rest on anything fitted: there is no question of the weights having
  seen dates after the held-out ones.
- Fresher MOS would add only about 0.03 to 0.04 deg F; the real-time age is not what limits it.
- **NAM MOS ended on 2026-11-03.** The four-forecast rows above therefore have no 15th of November; the version without NAM MOS is in 13f.
- Limits: MOS exists only at about 1,900 stations, so this helps only at those points (whether its gain can be carried to places between
  stations is untested). On day 3 the MET available in real time ends at 57 hours. MOS depends on the GFS and NAM models; if either is
  replaced, the guidance would need the same test.

### 13f. Carrying the MOS gain to places between stations (2026-12-12)

Question: the MOS gain of 13d exists only at the about 1,900 stations with MOS. Does it carry to nearby places that have none? `mosspread.py`,
`results/mosspread_C.json.gz`.

**Setup.** At each issue time and lead, each MOS station's correction is the four-forecast mean (13d) minus the base forecast (the NBM and
official blend, or the NBM). At every station, the correction applied is the distance-weighted mean of the other stations' corrections
(Gaussian weights, sigma km, shrunk toward zero by k), so no station uses its own MOS: scored at a station, it is what a place without MOS
would get at that distance from its neighbors. Settings (sigma 25, 50, 100, 200 km; k 0.25, 1, 4) chosen on the 2026 development dates:
temperature sigma 50 km, dew point 50 km (blend base), wind 100 km with the strongest shrinkage. Scored once on the 15th of May to November
2026, on the same rows as 13d, at all 2,425 stations; also at the 523 stations that have no MOS at all, and by distance to the nearest other
station with MOS.

MAE (temperature and dew point in deg F, wind in kt), and differences (median [95% interval over dates]):

| | Day 1 | Day 2 | Day 3 |
|---|---|---|---|
| Temperature, blend | 2.339 | 2.479 | 2.699 |
| blend + spread MOS | 2.278 | 2.403 | 2.624 |
| blend + spread MOS - blend | -0.061 [-0.091, -0.032] | -0.075 [-0.119, -0.034] | -0.075 [-0.117, -0.038] |
| blend + spread MOS - NBM | -0.087 [-0.131, -0.048] | -0.083 [-0.129, -0.045] | -0.077 [-0.103, -0.054] |
| same, stations without MOS: - blend | -0.061 [-0.088, -0.033] | -0.080 [-0.119, -0.042] | -0.070 [-0.108, -0.035] |
| same, nearest MOS 60 km or more: - blend | -0.060 [-0.078, -0.034] | -0.071 [-0.106, -0.039] | -0.070 [-0.112, -0.035] |
| Dew point, blend | 2.458 | 2.641 | 2.932 |
| blend + spread MOS | 2.400 | 2.581 | 2.864 |
| blend + spread MOS - blend | -0.059 [-0.099, -0.020] | -0.063 [-0.123, +0.016] | -0.068 [-0.124, -0.020] |
| blend + spread MOS - NBM | -0.109 [-0.179, -0.044] | -0.084 [-0.140, +0.004] | -0.059 [-0.111, -0.011] |
| same, stations without MOS: - blend | -0.072 [-0.113, -0.029] | -0.055 [-0.123, +0.035] | -0.057 [-0.109, -0.014] |
| Wind, NBM | 2.247 | 2.394 | 2.551 |
| NBM + spread MOS | 2.279 | 2.412 | 2.550 |
| NBM + spread MOS - NBM | +0.032 [+0.019, +0.043] | +0.018 [+0.006, +0.029] | -0.001 [-0.015, +0.010] |

**Findings.**

- **Temperature: the MOS gain carries.** Spread from neighboring MOS stations, it improves the blend by about 3% on every day (about 35 to
  40% of the 13d gain at MOS stations), with intervals excluding zero, and the same holds at stations with no MOS at all and at stations 60 km
  or more from the nearest one.
- **Dew point: it carries on days 1 and 3** (2 to 3%, intervals excluding zero); on day 2 the interval reaches zero.
- **Wind: it does not.** Spread MOS wind makes the forecast worse on days 1 and 2 (it was worse at every setting on the development dates as
  well). MOS wind is fitted to each station's own anemometer and exposure, which a neighbor does not share; the MOS wind gain stays at the MOS
  stations.
- **Without NAM MOS.** NAM MOS ended on 2026-11-03 (the last run in the archive is 00 UTC that day), so the four-forecast mean cannot run
  live. The same test with d = mean(NBM, official, GFS MOS) - blend (`mosspread.py mav`, `results/mosspread3_C.json.gz`; it also covers the
  15th of November and the leads to 63 hours, where the four-forecast version had no correction) chose the same settings (sigma 50 km, k
  0.25 for both variables) and passes on every day:

  | | Day 1 | Day 2 | Day 3 |
  |---|---|---|---|
  | Temperature, blend / blend + spread GFS MOS | 2.339 / 2.278 | 2.479 / 2.402 | 2.699 / 2.632 |
  | blend + spread - blend | -0.060 [-0.075, -0.048] | -0.076 [-0.096, -0.058] | -0.067 [-0.093, -0.045] |
  | blend + spread - NBM | -0.088 [-0.117, -0.055] | -0.084 [-0.102, -0.068] | -0.069 [-0.080, -0.058] |
  | same, stations without MOS: - blend | -0.061 [-0.068, -0.054] | -0.081 [-0.104, -0.063] | -0.073 [-0.095, -0.058] |
  | Dew point, blend / blend + spread GFS MOS | 2.458 / 2.367 | 2.641 / 2.534 | 2.932 / 2.841 |
  | blend + spread - blend | -0.090 [-0.181, -0.037] | -0.104 [-0.199, -0.041] | -0.090 [-0.153, -0.039] |
  | blend + spread - NBM | -0.140 [-0.311, -0.043] | -0.124 [-0.274, -0.036] | -0.079 [-0.165, -0.018] |
  | same, stations without MOS: - blend | -0.101 [-0.182, -0.055] | -0.099 [-0.191, -0.036] | -0.088 [-0.164, -0.036] |

  This is the version built for the site (`pipeline/days13.py`, `docs/DESIGN.md`, "Days 1 to 3"). Wind spread from MOS fails here too.
- Why it carries when the station bias does not (13b): the station bias is a fixed property of each sensor's site, while the MOS correction
  changes with the weather and is shared over a region (how the GFS and NAM see the air mass compared with the NBM).

### 13g. Highs and lows from the day 1 to 3 combined forecast (2026-12-12)

Question: the combined forecast for days 1 to 3 (13f) has lower hourly errors than the official forecast, but the site's highs and lows still
come from the official maxt and mint. Does the gain carry over to the high and the low? `hilo2.py`, `results/hilo2_C.json.gz`.

**Setup.** Periods, issue times, observations, rows and quality control as in 13c; set C (the 15th of May to November 2026), scored once.
Nothing was fitted: the spreading settings are the live ones (sigma 50 km, k 0.25, chosen in 13f). Methods:
- `mean3`: the mean of the official high (low), the NBM's and GFS MOS's own maximum (minimum) (MAV X/N, run T-9h). MOS's periods are 7 am to
  7 pm and 7 pm to 8 am local standard time, not quite the UTC periods. As in the hourly method, the MOS correction (mean3 - blend) is spread
  between stations: "own" includes the station's own MOS, "between" leaves it out (what a place without MOS gets). Where a period has no MAV
  value (part of day 3, past its 72 hours), the result is the blend of the official forecast and the NBM.
- `shift`: the official high (low) plus the combined forecast's change at the 3-hourly step where the official hourly forecast is warmest
  (coldest) in the period: carrying the hourly correction over.
- `hourly max`: the warmest (coldest) 3-hourly value of the combined forecast, used directly.
The hourly-based methods need 3-hourly steps in the period (leads 15 to 72 h), so they cover fewer day 3 rows (half of the day 3 highs, none of
the day 3 lows). Each comparison uses the rows where both methods exist.

MAE (deg F), with the official forecast on the same rows in brackets where those differ:

| | Day 1 | Day 2 | Day 3 |
|---|---|---|---|
| High, official | 1.99 | 2.26 | 2.62 |
| blend (official, NBM) | 1.95 | 2.21 | 2.56 |
| mean3, own | 1.88 | 2.12 | 2.53 |
| mean3, between | 1.90 | 2.14 | 2.53 |
| shift, between | 1.99 | 2.29 | 2.57 (2.53) |
| hourly max | 3.29 | 2.67 | 2.87 (2.53) |
| Low, official | 2.56 | 2.59 | 2.93 |
| blend (official, NBM) | 2.58 | 2.57 | 2.88 |
| mean3, own | 2.43 | 2.42 | 2.84 |
| mean3, between | 2.46 | 2.45 | 2.85 |
| shift, between | 2.47 | 2.45 | - |
| hourly max (min) | 2.70 | 2.52 | - |

Differences from the official forecast, median [95% interval over dates]:

| | Day 1 | Day 2 | Day 3 |
|---|---|---|---|
| High, mean3 own | -0.112 [-0.173, -0.022] | -0.134 [-0.186, -0.079] | -0.098 [-0.117, -0.077] |
| High, mean3 between | -0.097 [-0.158, -0.019] | -0.117 [-0.167, -0.066] | -0.093 [-0.114, -0.072] |
| High, shift between | -0.000 [-0.038, +0.047] | +0.030 [-0.048, +0.088] | +0.043 [-0.055, +0.129] |
| High, hourly max | +1.298 [+1.079, +1.537] | +0.414 [+0.274, +0.529] | +0.346 [+0.109, +0.533] |
| Low, mean3 own | -0.138 [-0.176, -0.089] | -0.177 [-0.212, -0.138] | -0.087 [-0.103, -0.069] |
| Low, mean3 between | -0.107 [-0.145, -0.060] | -0.145 [-0.176, -0.107] | -0.080 [-0.096, -0.063] |
| Low, shift between | -0.097 [-0.136, -0.055] | -0.148 [-0.215, -0.067] | - |
| Low, hourly min | +0.141 [-0.105, +0.351] | -0.075 [-0.200, +0.040] | - |

At the stations with MOS of their own, mean3 is lower than the official forecast by 0.11 to 0.16 deg F for highs and 0.20 to 0.29 for lows.

- **Pass:** mean3, at stations and between them, for highs and lows on all three days. It is 3 to 6% below the official forecast's
  error (between stations), about as much as the hourly method gains at days 1 to 3.
- The hourly values used directly are much worse for highs: biased 1.3 to 2.5 deg F low. Three-hourly steps miss the peak, the hourly values
  are spot readings while the observed high is a continuous maximum, and averaging flattens the extremes. The official hourly forecast's own
  maximum has the same problem (+1.19 on day 1), so the separate maxt and mint grids, not the hourly values, are the right base.
- Shifting the official high by the hourly correction does not help highs (bias -0.36 to -0.57) but helps lows about as much as mean3.
- Limits: MOS covers part of day 3 only, where the result falls back to the blend. Set C has no winter dates; December is tested in 13h.
- Built for the site on 2026-12-12 (mean3, spread as for the hourly values; `pipeline/days13.py`, `docs/DESIGN.md`, "Days 1 to 3").

### 13h. Days 1 to 3 in early winter: the live method on December 2026 (2026-12-12)

Question: sets A to C hold no winter dates for days 1 to 3 (set C is May to November 2026). Does the live method, built on them, hold up in
winter? `winter13.py`, `results/winter13.json.gz`.

**Setup.** The live code itself: `pipeline/days13.py` run for every issue (03, 09, 15, 21 UTC) of December 1 to 8, 2026 (32 issues; the
inputs as available at T), scored with `pipeline/score13.py`. Nothing is fitted on December, so these are independent dates (the 8th is a
development date by the usual rule, but no setting of this method was chosen on any December date). December 9 to 11 are left out because their
78 hours were not yet observed. Observations: hourly ASOS reports from the Iowa Environmental Mesonet (the site's own hourly archive starts on
December 5) and the METAR 6-hour maximum and minimum (as 13c). Same quality control as the daily scoring (within 20 deg F or kt of the NBM).
Ours: for temperature, dew point, highs and lows the value with the station's own MOS left out (what a place between stations gets); wind as
published. Day 1: leads 12 to 24 h, day 2: 27 to 48, day 3: 51 to 78 (MOS ends at about 63 h, so most of day 3 is the official and NBM mean).
About 290,000 to 580,000 rows per day for the hourly variables, about 51,000 for highs and lows. Intervals: 95%, resampling the 8 days.

MAE, official / NBM / ours, and ours minus the official forecast:

| | Day 1 | Day 2 | Day 3 |
|---|---|---|---|
| Temperature (deg F) | 2.44 / 2.38 / 2.30, -0.14 [-0.17, -0.10] | 2.59 / 2.49 / 2.42, -0.17 [-0.19, -0.14] | 2.77 / 2.65 / 2.62, -0.15 [-0.21, -0.11] |
| Dew point (deg F) | 2.27 / 2.24 / 2.16, -0.11 [-0.14, -0.08] | 2.51 / 2.43 / 2.40, -0.11 [-0.15, -0.08] | 2.89 / 2.75 / 2.79, -0.11 [-0.17, -0.03] |
| Wind (kt) | 2.24 / 2.19 / 2.17, -0.07 [-0.09, -0.05] | 2.32 / 2.28 / 2.26, -0.06 [-0.08, -0.04] | 2.51 / 2.46 / 2.43, -0.08 [-0.10, -0.07] |
| High (deg F) | 2.21 / 2.26 / 2.05, -0.16 [-0.23, -0.10] | 2.51 / 2.51 / 2.32, -0.19 [-0.29, -0.10] | 2.84 / 2.78 / 2.75, -0.09 [-0.15, -0.03] |
| Low (deg F) | 2.89 / 2.98 / 2.76, -0.13 [-0.15, -0.10] | 3.10 / 3.08 / 2.93, -0.17 [-0.22, -0.12] | 3.62 / 3.49 / 3.48, -0.14 [-0.19, -0.08] |

Ours minus the NBM:

| | Day 1 | Day 2 | Day 3 |
|---|---|---|---|
| Temperature | -0.083 [-0.129, -0.040] | -0.069 [-0.120, -0.024] | -0.025 [-0.086, +0.031] |
| Dew point | -0.076 [-0.113, -0.034] | -0.030 [-0.053, -0.003] | +0.041 [+0.002, +0.091] |
| Wind | -0.021 [-0.035, -0.006] | -0.020 [-0.036, -0.003] | -0.035 [-0.054, -0.018] |
| High | -0.210 [-0.259, -0.164] | -0.198 [-0.272, -0.131] | -0.034 [-0.072, +0.006] |
| Low | -0.219 [-0.326, -0.119] | -0.149 [-0.199, -0.085] | -0.003 [-0.044, +0.038] |

- **Holds in early winter:** ours is below the official forecast on every variable and day, all intervals excluding zero, by 3 to 8%
  (about the same as on set C). Against the NBM it is better on days 1 and 2 throughout, and on day 3 for wind.
- **Day 3 against the NBM:** without MOS for most of day 3, ours is the official and NBM mean, and in December the NBM alone was as good for
  temperature, highs and lows and slightly better for dew point (+0.04). It is still better than the official forecast. Not changed: 8 days,
  and set C found the mean better than the NBM on day 3.
- **Biases in December:** every forecast's lows were too cold (official -1.1 to -1.6 deg F, ours -1.0 to -1.5), and ours runs low for wind
  (-0.2 to -0.36 kt; the fixed table comes from May to November) while the official wind is high on days 1 and 2. Worth watching in the live
  scores; no change made on 8 days.
- **The cold lows, checked (`lowcheck.py`, `results/lowcheck.json.gz`).** The observed low covers 00 to 12 UTC, but in December the coldest
  hour is near sunrise, after 12 UTC outside the East. Extending each observed low with the hourly reports to 08:00 local standard time (by
  longitude), the bias of ours, all three days pooled, changes from -0.07 to +0.02 deg F in the Eastern zone, -1.22 to -0.82 Central, -2.01 to
  -1.34 Mountain and -1.85 to -1.04 Pacific (official and NBM alike), and MAE drops by 0.02 to 0.30 deg F. So about 0.1 to 0.8 deg F of the
  cold bias is the observing window, and about 1 deg F remains in the Central, Mountain and Pacific zones in every forecast (somewhat less in
  truth, because hourly reports miss the lowest moment). Highs are hardly affected by the window (bias changes of 0.04 or less); Mountain highs are
  also cold (-0.7 to -1.0) in every forecast. Ours stays below the official forecast's MAE in every zone with either window. Eight days in one
  pattern: not enough to fit a correction.

### 13i. Why western lows ran cold in December 2026 (2026-12-12)

Question: what lies behind the cold lows left after the window check of 13h (about -1 deg F in the Central, Mountain and Pacific zones, in every
forecast)? `westlows.py`, `results/westlows.json.gz`. Western (Mountain and Pacific zone) stations, the day 1 low of the 15 UTC issue the day
before, nights of December 2 to 9 (about 4,100 to 4,300 station-nights with both 6-hour minimum reports), observed low extended to 08:00 local
standard time (13h). Ours: the value for places between stations. Candidate causes compared with the error: overnight cloud from METAR (largest
reported layer, 03 to 15 UTC; ASOS ceilometers see cloud below about 12,000 ft only), the NBM's sky cover over the same hours, snow on the
ground (SNODAS) and the HRRR's snow cover, observed and forecast overnight wind, and our errors in the evening (03 UTC) temperature and dew point.
(A first run also let stations without the 6-hour reports in, with a low from a few hourly reports only; corrected, same conclusions.)

Bias of our low (deg F), western station-nights:

| Grouped by | | | | | |
|---|---|---|---|---|---|
| Observed cloud | clear: +0.03 | 0.1-0.4: -0.26 | 0.4-0.7: -0.61 | cloudy: -2.74 | |
| NBM cloud minus observed | much clearer: -3.47 | clearer: -2.49 | about right: -0.87 | cloudier: +0.08 | much cloudier: +0.62 |
| Station elevation (m) | < 500: -0.68 | 500-1000: -0.66 | 1000-1500: -1.02 | 1500-2000: -1.71 | >= 2000: -2.24 |
| Observed wind (kt) | < 2: -0.59 | 2-5: -0.74 | 5-10: -1.08 | >= 10: -1.70 | |
| Evening temperature error | < -3: -3.13 | -3 to -1: -1.88 | -1 to 1: -0.96 | 1 to 3: -0.03 | > 3: +2.40 |

- **Cloud is the main cause found.** On clear nights the low is right (+0.03); under cloud it is 2.74 deg F too cold, and most so where
  the NBM forecast clearer skies than observed (-3.47). Cloud traps the day's heat; a forecast that clears the sky cools the night too far.
  The METAR cloud is low and middle cloud only, so "about right" by total cover can still hide missed low cloud.
- **The error is largely already there in the evening:** our 03 UTC temperature error correlates 0.49 with the low's error. Whatever keeps
  the evening warm (cloud, wind) carries into the night.
- **Wind is a smaller part:** windier nights and nights where the forecast wind was too low are colder-biased (mixing keeps a windy night
  warm). Our wind table does not touch the temperature, so this is the models' own wind.
- **Higher stations are worse** (-2.2 above 2,000 m); not explained by snow: where SNODAS has snow and the HRRR none (404 rows) the bias is
  -1.91, the opposite of what missing model snow would do, so the models' snow cover is not the cause here.
- **Partly a property of the station:** station means over odd and even nights correlate 0.61 (539 stations); 47% of the stations had a mean
  below -1 deg F, 11% above +1.
- All of these together (least squares) explain 35% of the variance of the low's error; the intercept stays at -1.0 deg F.

What could use this: (1) for tonight's low, the station-based next-12-hours correction, which measures the evening error (tested in 13j);
(2) the observed low cloud now (satellite cloud mask, METAR) against the NBM's sky cover as a predictor of the coming night's low; (3) the
station-fixed part, as the station bias of 13c (which helped lows at stations but did not carry between them).

### 13j. Tonight's low from the next-12-hours correction (2026-12-12)

Question: does carrying the next-12-hours correction into tonight's low improve on the official low? `lowtonight.py`,
`results/lowtonight_A.json.gz`. Fixed in advance (the shift of 13g): official low + (NBM + correction - official hourly) at the hour the
official hourly forecast is coldest within the part of the night the correction covers. Correction: `between-gbm+cloud` (section 7; nearby
stations, not the station's own error), trained on the 2025 development dates. Scored on the 2025 held-out dates (the 15th of each month, all
seasons), issue times 03 UTC (the night under way; the official low from the last file before 00 UTC), 15 and 21 UTC (the coming night).
Observed low: 6-hour minimum groups extended to 08:00 local standard time (13h); about 18,200 station-nights per issue time.

| | Official | Shifted | Bias official / shifted | Shifted - official |
|---|---|---|---|---|
| All three issue times | 2.33 | 2.33 | +0.03 / +0.75 | -0.001 [-0.051, +0.053] |
| Issue 03 UTC | 2.28 | 2.13 | -0.18 / +1.00 | -0.154 [-0.235, -0.080] |
| Issue 15 UTC | 2.39 | 2.49 | +0.13 / +0.43 | +0.094 [+0.042, +0.152] |
| Issue 21 UTC | 2.31 | 2.37 | +0.14 / +0.83 | +0.055 [-0.015, +0.140] |

- **Fails as specified.** No gain overall; it helps only at 03 UTC, when the night is under way and the correction covers it (Central -0.22,
  Mountain -0.18), and hurts at 15 UTC, from the afternoon, when it covers only the evening.
- **It adds a warm bias** (+0.4 to +1.0 deg F) to an official low that has almost none over the year. The official low is drawn below the
  official hourly values (forecasters know a minimum falls between hours), and the hourly correction is fitted to hourly reports, so adding
  the hourly difference to the low counts part of that gap twice. Even with that bias the 03 UTC shift is better, so a version without the
  systematic part (its mean on development dates, which needs the official hourly forecast for those dates) could be worth testing for the
  night under way.
- Against the 00 to 12 UTC low alone the picture is the same (all issues -0.05 [-0.10, -0.00], 03 UTC -0.24, 15 UTC +0.08).
- The cold lows of 13h do not appear in the 2025 year: the official low's bias is near zero with the extended window. December 2026's cold
  lows belong to that month's weather (13i), not to the official low in general.

### 13k. Missed cloud as a predictor of the night's low (2026-12-12)

Question: 13i tied the cold lows to nights with more cloud than the NBM forecast. Does the cloud seen at the issue time, against the NBM's cloud
for the same time, predict the error of the coming nights' lows? `cloudlows.py`, `results/cloudlows.json.gz`. Fixed in advance: mismatch =
observed cloud now from the other stations nearby (METAR, largest layer; Gaussian 50 km, the station left out) minus the NBM's sky cover now;
correction = b x mismatch added to our low (13g), b fitted without an intercept per issue hour and day (so it cannot act as a bias), on the
2026 development dates (May to November); a second version adds b2 x mismatch x the NBM's night cloud. Scored on the 15th of May to November
2026 and on December 1 to 8, 2026; days 1 and 2; observed low extended to 08:00 local standard time.

- **Fails, plainly.** The fitted slopes are small and change sign between issue hours (-0.8 to +0.5 deg F per unit of mismatch), the mean
  correction is 0.05 to 0.09 deg F, and the change in MAE is within +-0.01 deg F everywhere: on the development dates themselves (-0.002 day 1),
  on the held-out dates (-0.001 day 1, +0.004 day 2) and in December (+0.003 day 1, +0.005 day 2), West and East alike. The second version
  gains 0.01 on the development dates only.
- Why: the cloud that matters (13i) is the cloud during the night itself. Cloud at the issue time, 9 to 33 hours before the night's lowest
  hour, says almost nothing about whether the NBM will miss the cloud that night. Its use is for the night already under way, which is the part
  where 13j's shift helped (03 UTC).

### 13e. A learned correction: gradient-boosted trees on top of the NBM (2026-12-12)

Question: the station bias of 13a is one number per station and hour of day. Does a model that learns how the NBM's error depends on the
weather (cloud, wind, mixing, snow cover, model spread and disagreement, season, time of day, the error now) do better, at stations and at
places between them? `mlday.py`, `results/mlday_C.json.gz`.

**Setup.** Target: observed minus the NBM (run T-3h), for each station, issue time (03, 09, 15, 21 UTC) and lead (15 to 72 hours). Inputs: the
NBM's temperature, dew point and wind at the valid time and their ensemble spreads; total cloud; snow depth (to 48 hours); wind direction; 80 m
wind minus 10 m wind; the official forecast minus the NBM; lead, local hour and day of year; latitude, longitude and elevation; the error now
(observed at T minus the NBM's 3-hour forecast for T). Two versions:

- `trees at station`: also the station's own error now and its station bias (13a).
- `trees between stations`: instead of the station's own values, the distance-weighted mean of other stations' errors now (sigma 50 km), and
  the station is left out of training (five groups of stations, each scored by the model trained on the other four). This is what a place
  without a station would get.

One model per variable (gradient-boosted trees, absolute error loss; settings fixed in advance, not tuned). Training: the 8th, 11th, 19th and
22nd of May to November 2026 (up to 3.9 million rows per variable), and for each held-out date only the dates before it, as in real time (so
the 15th of May is predicted from two training days, the 15th of November from 26). A first version trained on all development dates,
including the 19th and 22nd after the date being forecast, with the day of the year as an input; it could learn that week's weather from days
that would not exist yet in real time, and its temperature gains were several times larger. It is not used. Scored once on the 15th of May
to November 2026, the same rows as 13a.

MAE (temperature and dew point in deg F, wind in kt), and differences (median [95% interval over dates]):

| | Day 1 | Day 2 | Day 3 |
|---|---|---|---|
| Temperature, official | 2.407 | 2.560 | 2.789 |
| NBM | 2.365 | 2.486 | 2.701 |
| NBM and official blend | 2.339 | 2.479 | 2.699 |
| NBM + station bias | 2.299 | 2.436 | 2.667 |
| trees at station | 2.215 | 2.425 | 2.623 |
| trees between stations | 2.302 | 2.484 | 2.666 |
| trees at station - NBM + station bias | -0.085 [-0.169, +0.004] | -0.014 [-0.115, +0.098] | -0.045 [-0.090, +0.004] |
| trees between stations - NBM | -0.063 [-0.165, +0.037] | -0.003 [-0.114, +0.104] | -0.034 [-0.091, +0.019] |
| Dew point, official | 2.506 | 2.696 | 3.000 |
| NBM | 2.509 | 2.663 | 2.923 |
| NBM + station bias | 2.418 | 2.588 | 2.844 |
| trees at station | 2.258 | 2.488 | 2.856 |
| trees between stations | 2.389 | 2.601 | 2.961 |
| trees at station - NBM + station bias | -0.164 [-0.385, +0.063] | -0.106 [-0.343, +0.196] | +0.003 [-0.251, +0.362] |
| trees between stations - NBM | -0.120 [-0.375, +0.119] | -0.065 [-0.332, +0.255] | +0.028 [-0.240, +0.412] |
| Wind, official | 2.297 | 2.437 | 2.601 |
| NBM | 2.247 | 2.394 | 2.551 |
| NBM + station bias | 2.235 | 2.379 | 2.539 |
| trees at station | 2.080 | 2.195 | 2.351 |
| trees between stations | 2.133 | 2.242 | 2.397 |
| trees at station - NBM + station bias | -0.153 [-0.199, -0.118] | -0.182 [-0.281, -0.128] | -0.184 [-0.291, -0.105] |
| trees between stations - NBM | -0.113 [-0.151, -0.081] | -0.151 [-0.257, -0.090] | -0.151 [-0.257, -0.074] |

**Findings.**

- **Wind passes, at stations and between them.** The trees cut the wind error by 5 to 7% against the NBM and against the NBM with the station
  bias, on all three days, with intervals well clear of zero. The gain held up when training was restricted to earlier dates (it fell by about
  a fifth from the leaky first version). Most of it, though, is a fixed adjustment (below).
- **Temperature and dew point do not pass.** The trees are better on average (temperature at stations 0.085 deg F better than the station
  bias on day 1, dew point 0.16), but the intervals over dates include zero. The intervals are wide because the gain varies a lot from date to date.
  With more training days they may pass; on this test they do not.
- At a station, the trees use the station's own error now and its bias and beat the version without them by 0.04 to 0.13, as expected.

**Check: how much of the wind gain is a fixed adjustment?** (`mlday.py wind`, `results/mlday_wind_C.json.gz`.) The trees aim at the median
wind, and observed wind is reported in whole knots, with light wind reported as calm, so part of their gain could be a fixed adjustment rather
than learning from the weather. Two fixed adjustments, trained the same way (only dates before each held-out date): `fixed table`, the median
observed-minus-NBM wind for each NBM wind speed (1 kt steps), local hour (3-hour blocks) and day; and `fixed trees`, the same trees given only
the lead, the local hour and the NBM wind. At stations, `fixed trees with station bias` adds the station bias as an input.

| Wind (kt) | Day 1 | Day 2 | Day 3 |
|---|---|---|---|
| NBM | 2.247 | 2.394 | 2.551 |
| fixed table | 2.181 | 2.289 | 2.456 |
| fixed trees | 2.156 | 2.264 | 2.420 |
| trees between stations | 2.133 | 2.242 | 2.397 |
| fixed trees with station bias | 2.130 | 2.240 | 2.397 |
| trees at station | 2.080 | 2.195 | 2.351 |
| Mean error (observed - forecast), NBM | -0.18 | -0.33 | -0.35 |
| fixed trees | +0.01 | -0.01 | -0.02 |
| trees between stations | +0.19 | +0.15 | +0.12 |
| fixed trees - NBM | -0.091 [-0.118, -0.065] | -0.128 [-0.220, -0.071] | -0.128 [-0.219, -0.065] |
| trees between stations - fixed trees | -0.023 [-0.037, -0.009] | -0.022 [-0.040, -0.010] | -0.023 [-0.043, +0.002] |
| fixed trees with station bias - NBM + station bias | -0.104 [-0.132, -0.078] | -0.137 [-0.223, -0.084] | -0.138 [-0.225, -0.077] |
| trees at station - fixed trees with station bias | -0.050 [-0.073, -0.030] | -0.044 [-0.066, -0.025] | -0.046 [-0.074, -0.009] |

- **About 80 to 85% of the trees' wind gain is a fixed adjustment by NBM wind speed, local hour and lead.** The NBM's 10 m wind runs high
  against the stations (by 0.2 to 0.35 kt on average), most of all at night and at moderate to strong NBM speeds (about 2 to 4 kt at 15 to
  20 kt at night, in the table of `pipeline/days13.json`); at an NBM speed near calm the observed wind is slightly higher instead. The
  fixed trees remove that and pass on their own (intervals excluding zero on all days).
- The weather inputs add a further 0.02 to 0.05 kt (1 to 2%): between stations the interval excludes zero on days 1 and 2 and just reaches
  zero on day 3; at stations it excludes zero on all days.
- The full trees end up forecasting slightly less wind than observed on average (+0.12 to +0.19 kt), the expected result of aiming at the
  median of a skewed quantity; their mean absolute error is still the lowest.

## 14. Coastal and offshore observations in the hourly correction (2026-12-12)

Question: the hourly correction spreads the error that stations show now to nearby places. Airport stations are sparse along coasts. Do NOAA's
weather buoys and C-MAN stations (NDBC) and the NOAA tide stations with weather sensors (CO-OPS, most also distributed by NDBC) help at coastal
places? `coastal.py`, `results/coastal_C.json.gz`.

**Setup.** 590 sites with weather sensors in and near the contiguous US (576 listed by NDBC, 14 more CO-OPS stations); 426 had readings at the
held-out issue times (air temperature, wind, and dew point where measured; the reading nearest T within 10 minutes). The error at each site is
the reading minus the NBM's 2-hour forecast for T (run T-2h, as in section 5). Correction: the plain field of section 5 (sigma 50 km, shrunk
where sites are sparse, fading as exp(-L / 6 h); nothing tuned), from airport stations only, with the marine sites added, or with the marine
sites added after removing each site's mean error on the development dates (the 8th and 22nd; a buoy's sensor at about 4 m over water has a
constant offset from the NBM that is not news). Scored at the 476 airport stations within 50 km of a marine site, each left out of its own
field, on the 15th of May to November 2026 (28 issue times, about 12,200 rows per lead).

MAE at coastal airport stations, and the change from adding marine sites (median [95% interval over dates]):

| | 1 h | 3 h | 6 h | 12 h |
|---|---|---|---|---|
| Temperature, NBM | 2.23 | 2.23 | 2.28 | 2.37 |
| airports only | 1.70 | 1.93 | 2.16 | 2.35 |
| with marine | +0.037 [+0.021, +0.055] | +0.023 [+0.009, +0.038] | +0.004 [-0.004, +0.015] | -0.001 [-0.008, +0.006] |
| with marine, offset removed | +0.043 [+0.023, +0.064] | +0.026 [+0.009, +0.043] | +0.007 [-0.002, +0.020] | 0.000 [-0.007, +0.009] |
| Dew point, airports only | 1.67 | 1.84 | 2.04 | 2.20 |
| with marine | +0.001 [-0.004, +0.008] | +0.004 [-0.003, +0.011] | +0.002 [0.000, +0.005] | +0.001 [0.000, +0.002] |
| with marine, offset removed | -0.004 [-0.008, +0.001] | 0.000 [-0.005, +0.006] | +0.001 [-0.002, +0.006] | +0.001 [0.000, +0.003] |
| Wind, airports only | 1.97 | 2.03 | 2.09 | 2.12 |
| with marine | -0.009 [-0.021, -0.002] | +0.002 [-0.001, +0.005] | +0.004 [-0.001, +0.008] | -0.002 [-0.004, 0.000] |
| with marine, offset removed | -0.014 [-0.024, -0.007] | +0.001 [-0.003, +0.005] | +0.003 [-0.001, +0.007] | -0.001 [-0.003, 0.000] |

**Findings.**

- **Marine sites do not improve the correction at coastal land stations.** For temperature they make it worse in the first 3 hours (by about
  2%, intervals excluding zero), with or without each site's offset removed; for dew point they change nothing; for wind they help only at 1
  hour (under 1%).
- The forecast's error over water is a different error from the one over the nearby land: the sea and the land heat and cool differently,
  and sea breezes separate them. The airport stations' field already carries what the coast needs.
- Not tested: places offshore or on the beach itself, where there is no land station to score against. Showing the buoy and tide-station
  readings on the site as current observations is a separate question from the correction.

## 15. A satellite microclimate map for places between stations (2026-12-12)

Question: each station's habitual NBM error is local (13b: spread by distance it does nothing). Can it be predicted from what a satellite sees
at the place? GOES land surface temperature shows, at about 2 km, which places run colder at night or warmer by day than their surroundings.
`satellite.py`, `results/satellite_C.json.gz`.

**Setup.** GOES-19 (GOES-East) ABI land surface temperature, CONUS sector, clear-sky high and medium quality retrievals, the scans at 09 UTC
(night) and 20 UTC (day) on every day of May to November 2026 except the 12th to the 18th (165 days; a station's pixels were clear on about 87
nights). Local anomaly: the mean over about 6 km minus the mean over about 50 km. The NBM's own anomaly the same way from its 2 m temperature
at the same hours and days. (Check: across stations the satellite's night temperature tracks the NBM's with a correlation of 0.97; the local
anomalies agree only partly, 0.51 at night and 0.37 by day.) Target: each station's bias by hour of the day from the 2026 development dates
(13a). Gradient-boosted trees predict it from latitude, longitude, elevation, the hour and the NBM's anomalies (`terrain and location`), and
with the satellite anomalies and their differences from the NBM added (`with satellite`); five groups of stations, each predicted by the model
trained on the other four. Scored: the NBM plus the predicted bias on days 1 to 3, the 15th of May to November 2026 (2,398 stations).

MAE (deg F), and differences (median [95% interval over dates]):

| | Day 1 | Day 2 | Day 3 |
|---|---|---|---|
| Temperature, NBM | 2.367 | 2.488 | 2.703 |
| station's own bias (ceiling, at stations) | 2.300 | 2.437 | 2.670 |
| terrain and location | 2.365 | 2.495 | 2.715 |
| with satellite | 2.356 | 2.487 | 2.710 |
| with satellite - NBM | -0.010 [-0.030, +0.009] | 0.000 [-0.016, +0.016] | +0.007 [-0.008, +0.022] |
| with satellite - terrain and location | -0.008 [-0.010, -0.007] | -0.007 [-0.010, -0.005] | -0.005 [-0.007, -0.003] |
| Dew point, NBM | 2.510 | 2.663 | 2.923 |
| with satellite - NBM | +0.006 [-0.034, +0.044] | +0.024 [-0.023, +0.071] | +0.037 [-0.030, +0.097] |
| with satellite - terrain and location | -0.001 [-0.003, 0.000] | +0.001 [-0.001, +0.002] | +0.001 [-0.001, +0.003] |

**Findings.**

- **The satellite map does not let places between stations beat the NBM.** Predicted from location and terrain, the bias of an unseen place
  is no better than none; adding the satellite helps temperature slightly and consistently (0.005 to 0.008 deg F, intervals excluding zero),
  but too little to make the correction beat the NBM alone. For dew point it adds nothing.
- With 13b this closes the question for this kind of correction: the error a station's own bias removes belongs to the sensor and its
  immediate site (exposure, siting, the point against a 2.5 km cell), finer than 2 km satellite pixels and not shared with neighbors. For a
  place without a station, the NBM (or the NBM and official blend) is the right base on days 1 to 3.
- The satellite does carry some information the NBM lacks (the small consistent gain, and anomaly agreement of only 0.4 to 0.5). Finer
  sensors (Landsat or ECOSTRESS at 70 to 100 m, a few passes a month) or a model that uses the daily satellite image rather than a climatology
  are untested.

## 16. Premise tests for the system design (2026-12-12)

The clean-slate design (`SYSTEM.md`, Part 9) rests on six premises. Five were tested here; P6 in part. All precipitation tests use the winter
development dates only (the 8th, 11th, 19th and 22nd of December 2025 to March 2026 and of November 2026, plus 2026-12-08 and 12-11; 22
dates) and every hour of each date. Scripts: `premise_precip.py` (data), `premise_report.py` (P1, P2, P6), `premise_hrrr.py` and
`premise_p3.py` (P3), `premise_p4.py` (P4), `premise_arrival.py` (P5); tables in `results/premise_*.txt`.

**Data.** 2,726 ASOS and AWOS stations (the Iowa Environmental Mesonet's state networks). Each station-hour pairs the report nearest HH:54
(within 10 minutes, routine or special) with MRMS at HH:54: composite reflectivity (the product the site uses), precipitation rate, precipitation
flag, radar quality index and model wet-bulb temperature. "At the point" is the maximum within 2 cells of 0.01 degree (about the 4.4 km block
the page reads); "near" the maximum within 10 cells (about the page's 5 x 5 block window); both approximate the page's Web Mercator pixels.
Precipitation is a present-weather code with DZ, RA, SN, SG, PL, GR, GS or UP, not in the vicinity and not blowing or drifting. 1,222,041
station-hours with radar coverage, 79,099 with precipitation reported. Intervals: 95% bootstrap over dates.

**P1. Stations reporting precipitation under weak or no echo are common, and cluster where the radar beam is high: holds.**
Share of station reports of precipitation for which the page would say dry:

| Group | Reports | Page at the station (near < 20 dBZ) | Radar at the point < 20 dBZ |
|---|---|---|---|
| All precipitation | 79,099 | 45% [38, 52] | 63% [56, 69] |
| Snow | 32,343 | 71% [68, 74] | 86% [83, 88] |
| Light snow | 30,969 | 73% [69, 76] | 87% [85, 89] |
| Rain | 38,087 | 19% [16, 22] | 38% [35, 43] |
| Drizzle | 4,260 | 49% [44, 53] | 78% [73, 82] |
| Freezing rain or drizzle | 157 | 56% [44, 76] | 71% [61, 86] |
| Snow, west of 105 W | 3,406 | 70% [64, 76] | 87% [83, 90] |
| Snow, east of 90 W | 21,596 | 70% [64, 73] | 85% [82, 88] |
| Beam 0 to 1 km above the station | 29,989 | 31% [24, 38] | 51% [44, 58] |
| Beam 3 km or more | 5,278 | 79% [74, 85] | 90% [86, 93] |

The gap is not western: light snow is missed in the East as often as in the West. It is the 20 dBZ threshold meeting light snow, made worse
where the beam is high. Even at 5 dBZ, 42% of snow reports have no echo at the point.

**P2. MRMS's own precipitation fields see light precipitation better than the composite at 20 dBZ: holds, with limits.**
Share of reports detected (POD) and share of detections with no report (FAR), all hours:

| Rule | POD | FAR | Light snow: POD |
|---|---|---|---|
| Composite >= 20 dBZ at the point (the page) | 37% [31, 44] | 35% [32, 38] | 13% [11, 15] |
| Composite >= 5 dBZ | 72% [67, 76] | 61% [56, 66] | 57% [52, 63] |
| MRMS precipitation rate > 0 at the cell | 49% [43, 54] | 27% [25, 29] | 31% [26, 37] |
| MRMS flag shows precipitation at the cell | 62% [58, 66] | 38% [34, 42] | 56% [50, 62] |

No threshold on reflectivity is good: lowering it buys detection with false alarms. The precipitation flag is the best single field (it uses
dual polarization and has no 5 dBZ floor in the cold season). Its type agrees with the stations where both show precipitation: snow reports
88% [83, 92] flagged snow, rain 99% flagged rain. Freezing rain is flagged as snow (93% of 69 cases) and ice pellets split; MRMS has no
category for either.

**P3. A learned estimate beats radar rules at stations it has never seen: holds overall; weak for snow in the West.**
Gradient-boosted trees on the radar inputs above, the model wet-bulb temperature, the other stations' reports this hour (shares reporting
precipitation within 50 and 100 km, share reporting snow within 100 km, distance to the nearest report, station count), position, and the
HRRR (the run an hour earlier, hour 1: precipitation rate, the four type categories, cloud, reflectivity, 2 m temperature). Each of 5 station
groups x 2 date groups is predicted by a model trained on the other stations and the other dates; the threshold is chosen on the training part.
The station's own report is never an input. CSI, with the difference to the best fixed rule (the MRMS flag):

| Group | Page rule | MRMS flag | Learned | Learned minus flag |
|---|---|---|---|---|
| All | 31% [26, 35] | 45% [41, 49] | 53% [49, 57] | +0.078 [+0.061, +0.095] |
| West of 105 W | 34% [30, 37] | 44% [40, 47] | 48% [44, 51] | +0.042 [+0.031, +0.056] |
| Snow or none | 9% [8, 10] | 30% [23, 35] | 40% [33, 46] | +0.110 [+0.087, +0.130] |
| Snow or none, West | 7% [5, 9] | 16% [11, 19] | 20% [15, 24] | +0.041 [+0.024, +0.056] |

The learned estimate has the right bias overall (0.99; the page rule 0.58) and higher POD with lower FAR than any rule. The HRRR adds little
(without it: All 53%, West snow 18%). Western snow stays poor: stations are sparse, the beam is high, and the remaining inputs do not see
shallow snow. That part of the design needs more than these inputs (satellite cloud and phase, SNOTEL, terrain-aware spreading) and must be
tested again; until then it is a known gap, not solved.

**P4. One full-country run fits between MRMS updates: holds, with little margin.** On this machine (4 cores, like a GitHub runner): download
and decode of six MRMS fields 7.6 s, radar inputs 1.2 s, neighbor inputs 0.7 s, assembling 16.1 million covered cells 3.7 s, predicting them
66.9 s; 80 s per run. Training (weekly) 101 s. Predicting only cells with any echo, nearby report or model precipitation would cut the
largest step; not yet measured.

**P5. RTMA-RU and RRFS arrive in time to be used: holds for RTMA-RU; RRFS is late.** Minutes after the valid or start time, December 5 to 11,
2026 (S3 LastModified; median, 90th percentile): RTMA-RU 17, 20; RTMA 48, 51; URMA 418, 422; RRFS hour 1 82, 116, hour 18 109, 141, hour 84
194, 210; HRRR hour 1 54, 59, hour 18 85, 90. RRFS runs every hour, but only the 00, 03, ... UTC runs have hourly fields to 84 hours on AWS;
the others have 15-minute fields to 18 hours. RTMA-RU can be the 15-minute first guess; URMA is too late for anything but scoring; RRFS comes
about 30 minutes after the HRRR.

**P6. Station present weather as truth for light snow: usable, but automated stations under-report.** Where MRMS shows snow nearby with 5 to
20 dBZ, 53% [44, 59] of fully automated reports (AUTO) report precipitation against 64% [54, 72] of staffed or augmented ones; with rain at
5 to 20 dBZ, 45% against 58%. The same holds in the East alone, where most of the staffed stations are. So the truth misses some light
precipitation, and the P1 shares are if anything too low. Not tested: mPING (needs a license).

## 17. The live precipitation products scored against station reports: the baseline (2026-12-12)

What visitors see today, scored the way the daily scoring (`pipeline/score_precip.py`, `score_pop.py`) now scores it live. The record began
2026-12-12; to have a baseline at once, the live radar pipeline (`nowcast.py --long`, unchanged) was rerun at 01:20, 07:20, 13:20 and 19:20
UTC on the 22 winter development dates of section 16 and recorded with `record.py` (`backfill_record.py`; 94 runs). The HRRR run the blend
picks is the one it picks live at 20 past the hour. Pairs: each frame against the station report nearest its valid time (within 10
minutes); 20 dBZ is the page's threshold. Leads past midnight of the issue day have no report here (the next day's reports were not fetched),
so the 19:20 run contributes leads to about 4.7 hours only. Intervals: 95% over dates.

**Precipitation, yes or no.** CSI, and the forecast's CSI minus persistence (the radar now, unchanged):

| Lead | All reports | Snow or none | Light or none | West of 105 W | All: minus persistence |
|---|---|---|---|---|---|
| Now, a place without a station | 28% [22, 33] | 10% [8, 11] | 23% [19, 27] | 27% [24, 31] | |
| Now, the page at a station (with its report) | 42% [36, 47] | 19% [17, 21] | 38% [33, 42] | 44% [40, 49] | |
| 5 to 30 min | 28% [23, 34] | 9% [8, 11] | 24% [20, 28] | 29% [25, 34] | +0.011 [+0.004, +0.018] |
| 35 to 60 min | 27% [22, 32] | 9% [7, 10] | 23% [19, 27] | 27% [23, 31] | +0.036 [+0.023, +0.050] |
| 65 to 90 min | 25% [20, 29] | 9% [7, 10] | 22% [18, 25] | 23% [20, 26] | +0.045 [+0.031, +0.060] |
| 95 to 120 min | 24% [19, 28] | 8% [6, 9] | 20% [17, 24] | 21% [19, 25] | +0.048 [+0.030, +0.066] |
| 2 to 4 h (blend) | 23% [19, 27] | 7% [5, 9] | 20% [16, 23] | 27% [23, 31] | +0.080 [+0.056, +0.102] |
| 4 to 6.7 h (blend) | 22% [17, 26] | 6% [4, 9] | 19% [15, 23] | 25% [21, 30] | +0.096 [+0.063, +0.130] |

The forecasts beat persistence at every lead, as the radar research found, but everything inherits the starting point: half the
precipitation reported is not shown (bias 0.50), and for snow the products find 10 to 13% of the reports with three false alarms for every hit.
That is the gap the precipitation present (`SYSTEM.md` 3.2) must close; full tables in `results/backfill_precip.md`.

**Chance of precipitation for the week (the official forecast the page shows).** Issue at 11 UTC on the same 22 dates, 12-hour periods,
truth 0.01 inch or more measured (hourly METAR amounts). Brier score, official minus the NBM (negative: the official forecast is better):
day 1 +0.0039 [+0.0020, +0.0064] and +0.0020 [+0.0006, +0.0035]; day 2 +0.0017 and +0.0010 (intervals above zero); day 3 +0.0001 and
+0.0024 (intervals include zero); days 4 to 7 between +0.0012 and +0.0039, most intervals above zero. Skill against the sample frequency:
official 0.39 (day 1) to 0.09 (day 7), the NBM 0.42 to 0.11. The NBM's chance is better than the official one we show on most periods; a
candidate change, not yet made.

## 18. Western snow in the learned precipitation estimate (2026-12-13)

Section 16 left western snow as the weak spot of the learned estimate (CSI 20% for stations west of 105 W reporting snow or nothing,
against 16% for the MRMS flag). Checks on the same 22 winter development dates, stations, inputs and cross-validation
(`premise_west.py`; full output in `results/premise_west.txt`). Intervals: 95% over dates.

**Two new inputs do not help western snow.** Radar-only 15-minute precipitation ending at H:30 and H:45 (cell and maximum within 2 km)
and GOES cloud probability and phase (`premise_extra.py`; GOES-18 west of 105 W, GOES-19 elsewhere). Paired CSI difference, with minus
without: West snow-or-none +0.007 [-0.000, +0.012] in one run and +0.008 [+0.003, +0.013] in a repeat (the boosted trees use a random
validation split, so repeats differ slightly; later runs will fix the seed); all station-hours +0.012 [+0.009, +0.016]. Clear sky
accounts for 1% of the western false alarms, so the satellite input had little to remove. A separate decision threshold for the West
(chosen on western training rows) changes western snow CSI by -0.001 [-0.005, +0.002].

**Most of the weakness was in the score, not the estimate.** Three things inflated the false alarms:

1. *Stations that never report precipitation.* 64 of 511 western stations report no precipitation on any of the 22 winter dates (most
   probably lack a working present-weather sensor). They are 12% of the western station-hours and 32% of the false alarms.
2. *Timing.* The label is the weather at the moment of the report. 27% of the false alarms are at stations whose remarks show
   precipitation beginning or ending earlier in the hour, or a trace amount.
3. *The group definition.* "Snow reported or nothing" drops rain reports but keeps the estimate's calls in warm air: a correct call at a
   station reporting rain disappears, and a call at a station reporting nothing in warm air counts as a snow false alarm. 74% of the false
   alarms in that group had a surface wet-bulb temperature above 1 C. Staffed and automated stations have the same false-alarm ratio
   (74% and 73%), so automated sensors missing light snow are not the main cause.

**Snow scored by type.** Event: the station reports snow, at every western station-hour. A snow call: the estimate says precipitation and
the model surface wet-bulb is at or below 1 C (HRRR categorical snow where it is missing). A snow call at a station reporting rain is a
false alarm.

| Rule | CSI | POD | FAR | Bias |
|---|---|---|---|---|
| MRMS flag shows snow | 25% [20, 27] | 42% [36, 45] | 62% [58, 70] | 1.11 |
| Learned, snow call | 33% [29, 35] | 45% [40, 49] | 46% [42, 51] | 0.83 |
| Learned, snow call, without stations that never report | 36% [32, 39] | 45% [40, 49] | 35% [32, 41] | 0.70 |

Learned minus the MRMS snow flag: +0.080 [+0.062, +0.105]. Counting snow calls with precipitation earlier in the hour as hits (stations
that never report removed) raises CSI to 43%. Of the remaining false alarms of the snow call, 16% are stations reporting rain or other
precipitation, 35% stations that never report precipitation, 14% precipitation earlier in the hour and 36% otherwise.

**Consequences for the pipeline step.** No more radar inputs for this. Train and score without stations that never report precipitation
(a station list kept from development dates only), score snow by type, and consider a label of precipitation within the hour rather than
at the moment of the report. The estimate now under-calls western snow (bias 0.70): it catches 45% of the reports, and two of three of its
snow calls are confirmed.

## 19. The MRMS flag on the page's 4.4 km cells, live as a stopgap (2026-12-13)

The page decided "precipitating here" with 20 dBZ at its 4.4 km cell. Section 16 tested the MRMS precipitation flag at a station's own 1 km
cell; the page reads 4.4 km cells (4 x 4 blocks of the MRMS grid), so the flag was sampled on those blocks for the same 22 winter dates
(`flag_block.py`; `results/flag_block.txt`). CSI, all reports: block >= 20 dBZ 30% [25, 34]; flag share in the block > 0 46%, >= 0.25 46%,
>= 0.5 46% [42, 49] (bias 1.01), >= 0.75 44%; share >= 0.5 or >= 20 dBZ 45%. Snow or none: 9% for 20 dBZ, 30% for a share >= 0.5. A share
of 0.5 or more was put live the same day (`nowcast.precip_outputs`: the newest flag scan's share per cell, carried along the radar motion to
90 minutes; the page falls back to 20 dBZ without it). It is a stopgap until the learned estimate (section 20) replaces it.

## 20. The learned precipitation estimate on held-out dates (2026-12-13)

Trained on all 36 development dates (the 22 winter dates of section 16 and 14 from April to October), scored on the 11 held-out dates
(the 15th of January, February, March and December 2025, and of May to November 2026), which no earlier choice used
(`present_heldout.py`; `results/present_heldout.txt`). Inputs as section 16 with two changes found while building the live step:

- *No MRMS model wet-bulb.* It is hourly and published about 85 minutes after its valid hour (the 01:00 file of 2026-12-13 appeared at
  02:25). Sections 16 and 18 took the hour nearest the report, often the next one, which a live run does not have for 1.5 to 2.5 hours; their
  scores are somewhat optimistic for that reason. The HRRR 2 m temperature remains.
- *Beam height from a fixed grid* (radars and HRRR terrain at the 4.4 km cell), as the live step computes it, not the station's elevation.

Stations that report no precipitation on any development date (277) are left out of training and scoring (section 18). The threshold
(0.38) is chosen out of fold on the development dates. *Report age:* live, most stations report once an hour, so the neighbor inputs can be
up to an hour old; the variant built from the reports of the hour before costs 0.008 [0.003, 0.011] CSI. The hour-old variant:

| Held-out, CSI | 20 dBZ (page until 2026-12-13) | MRMS flag (section 19) | Learned | Learned minus flag |
|---|---|---|---|---|
| All | 39% [32, 46] | 49% [44, 53] | 59% [55, 61] | +0.095 [+0.060, +0.125] |
| Winter dates | 33% | 46% | 58% | +0.120 [+0.080, +0.166] |
| Summer dates | 48% | 54% | 59% | +0.052 [+0.042, +0.067] |
| Snow reported or none | 8% | 25% | 39% | +0.137 [+0.055, +0.178] |
| West, snow by type (section 18) | 9% | 26% | 41% | +0.144 [+0.035, +0.149] |

All reports: POD 73%, FAR 26%, bias 0.99 (the flag 62%, 30%, 0.88). It passes the shipping rule against both baselines. The live step
(`pipeline/present.py`) computes the same inputs on all 1.5 million cells in about 19 seconds per radar run (7 s downloading, 5 s
predicting); the model is trained on all 47 dates with hour-old reports (`present_train.py`, threshold 0.375) and loaded from R2.

*Retraining.* The radar runs of the last 20 minutes of each hour save the step's inputs at the 2,425 scored stations (`record/present/`,
about 6 MB a day). On Mondays the retraining workflow (`pipeline/present_train.py`) labels them with the reports the daily scoring keeps
(`archive/wx/`), trains on the research table (`models/present/base.npz`, `research/present_base.py`) and the older live days, holds out the
newest 7 days, and replaces the live model only if its CSI there is higher with an interval that excludes zero (report:
`models/present/gate/`). Nothing is done until 14 days of live inputs exist.

## 21. A learned precipitation type on held-out dates (2026-12-13)

Question: given that a station reports precipitation, which rule gets the type right (rain, snow, or a wintry mix: freezing rain or
drizzle, ice pellets, rain and snow together)? Rows: 138,090 station-hours with typed precipitation (102,662 on development dates,
35,428 held out: 24,812 rain, 10,415 snow, 201 mix). The learned type uses the inputs of the learned precipitation estimate (hour-old
neighbor reports, no MRMS wet-bulb) plus the shares of other stations within 100 km reporting rain and a mix in the hour before.
Script `research/ptype_heldout.py`; output `research/results/ptype_heldout.txt`.

Held-out dates, all rows (95% intervals over dates):

| Rule | Correct | Heidke | Snow CSI | Snow POD | Snow FAR | Snow bias | Mix CSI | Mix POD |
|---|---|---|---|---|---|---|---|---|
| Live map rule (flag snow, else HRRR snow category) | 91% [87, 96] | 0.77 | 71% [58, 76] | 75% [59, 81] | 6% | 0.80 | 0% | 0% |
| MRMS flag, then HRRR | 96% [94, 99] | 0.91 | 89% [75, 97] | 93% | 5% | 0.97 | 5% | 6% |
| HRRR categories (2 m temperature when none) | 97% [95, 99] | 0.92 | 91% [76, 98] | 92% | 2% | 0.94 | 15% | 40% |
| Learned | 97% [96, 99] | 0.93 | 92% [83, 97] | 97% | 6% | 1.03 | 0% | 0% |

Learned minus live map rule: correct +0.062 [+0.016, +0.100], snow CSI +0.201 [+0.151, +0.291]. Learned minus MRMS flag then HRRR:
correct +0.009 [+0.000, +0.017], snow CSI +0.030 [+0.001, +0.123]. Learned minus HRRR categories: correct +0.006 [-0.000, +0.016], snow CSI
+0.010 [-0.010, +0.116]. In the West, learned minus HRRR categories: snow CSI +0.074 [+0.013, +0.145] (87% against 80%).

Findings:
- The map rule put live earlier on 2026-12-13 is the weakest: where the flag marks no precipitation it takes the HRRR snow category alone,
  which is off wherever the HRRR has no precipitation, so it calls rain (snow POD 59% at rows without a flag).
- The learned type beats the live rule clearly and beats the MRMS flag then HRRR (lower bound at zero overall, above zero on winter
  dates). Against the HRRR categories with the temperature fallback the gain overall is within the interval; in the West it is clear for
  snow.
- No rule types a wintry mix well (201 held-out cases). The learned model never predicts it; the HRRR categories find 40% with 80% false
  alarms. A mix class needs its own work and more cases.

Live since 2026-12-13: the type model trained on all dates (`research/ptype_train.py`, 138,090 rows) is part of the live model file
(`models/present/model.pkl`, key `type`). The live step computes the probability of snow where the precipitation estimate is 0.3 or more
and writes it in the green channel of the learned frames; the map colors the precipitation the radar leaves out by it. The weekly
retraining (`pipeline/present_train.py`) keeps the type model as it is; the records now include its two extra inputs (`nb_r100`, `nb_m100`)
for retraining it later.

Time span on the map (2026-12-13): the learned frames cover the whole loop, as the radar layer does. The past hour shows the "now" frames
of the earlier runs (`meta.precip.past`, read from the previous `meta.json`); from now to 2 hours the estimate is moved along the radar
forecast's motion (`f5` to `f120`); at the model hours (`m<minutes>`) the 2-hour frame is blended toward the HRRR's precipitation categories
with the radar layer's weight a = exp(-L/3 h): probability a·v + (1-a)·(share of cells with any category), snow a·s + (1-a)·(HRRR snow
share among them). This handover is not tested on held-out data; it is a stopgap that matches the radar layer. In a first live run the wet
area grew from 5% of covered cells at 2 hours to 8% at the first model hour and 12% at 6 hours, because the HRRR categories mark any trace
of precipitation.

## 22. A learned freezing rain and sleet call on held-out dates (2026-12-13)

Question: when a station reports precipitation, can a learned model tell freezing rain, freezing drizzle or ice pellets ("icing") from
other precipitation better than the HRRR's own categories or a temperature-profile rule? The site never shows icing today.

Data (`research/fzra_data.py`): 87 dates: the 47 dates of the precipitation tests plus the 40 days since 2023 with the most
"Ice Storm" events in NOAA's Storm Events database (20 storms). Whole storms are held out, fixed before any fitting: every third storm and any storm that includes a 15th (29 held-out
dates, 18 of them ice dates). Rows are station-hours whose report nearest HH:54 has precipitation of a known type: 206,451 development rows
(2,768 icing) and 156,876 held-out rows (3,524 icing). Inputs (`research/fzra_heldout.py`) are all available live at HH:54: the HRRR started
an hour earlier at forecast hour 1 (precipitation rate and categories, temperatures at 2 m, the surface and 1000 to 700 mb, dew point,
percent frozen, freezing rain amount, the lowest and highest freezing levels, and the warmest temperature aloft), the other stations'
reports of the hour before within 100 km, and position. No radar input. The threshold (0.10) is chosen on the development dates, out of
fold over two halves of the storms.

Held-out results (all 29 dates; 95% bootstrap intervals over dates):

| Rule | CSI | POD | FAR | Bias |
|---|---|---|---|---|
| Live site (never icing) | 0% | 0% | - | 0.00 |
| HRRR categories (freezing rain or ice pellets) | 23% [19, 26] | 56% [47, 62] | 73% [66, 77] | 2.04 |
| HRRR freezing rain amount > 0 | 11% [7, 13] | 83% [76, 88] | 89% [86, 92] | 7.69 |
| Profile rule (warm aloft > 1 C, 2 m <= 0 C) | 24% [20, 27] | 48% [33, 59] | 68% [60, 72] | 1.52 |
| Learned (threshold 0.10) | 29% [25, 32] | 72% [67, 76] | 68% [64, 72] | 2.22 |

CSI differences, learned minus: HRRR categories +0.062 [+0.035, +0.080]; HRRR freezing rain amount +0.182 [+0.157, +0.215]; profile rule
+0.051 [+0.020, +0.092]. The ordering is the same on the held-out ice storm dates alone and on hours with 2 m temperature between -3 and
+3 C (learned 32% against 27% for the HRRR categories, +0.055 [+0.034, +0.081]).

Reading: the learned call passes the ship rule against every baseline, and it finds about three in four icing hours. Its absolute skill
is modest: about two of every three icing calls are wrong (FAR 68%) and it calls icing about twice as often as it is reported (bias 2.2),
as do the HRRR categories. Calls near the threshold are often hours of plain rain or snow next to icing. Station reports of icing are
themselves imperfect (automated stations cannot report ice pellets without an observer, and freezing drizzle is under-reported), so some
false alarms may be real icing. The test covers only places where a station reports precipitation; on the map it would be applied to the
cells the precipitation estimate calls wet.

Live since 2026-12-13: the call trained on all 87 dates (`research/fzra_train.py`, 363,327 rows, 6,292 icing; threshold 0.10 as tested)
is part of the live model file (`models/present/model.pkl`, key `ice`, input names as the live step's: `nb_ice`, `nb_snow`, `nb_rain` are
`nb_i100`, `nb_s100`, `nb_r100`). The live step (`pipeline/present.py`) reads the extra HRRR fields from the same forecast-hour-1 file,
applies the call where the precipitation estimate is 0.3 or more, and writes it in the blue channel of the learned frames (probability moved
so that the threshold is at 128), carried along the motion like the snow share; at the model hours it is handed over to the HRRR's share of
freezing rain or ice pellets among its precipitation categories, with the radar layer's weight. The map draws ice colors where blue is 128 or
more, over the light layer and over the radar's own echo; the Today page says "freezing rain or sleet". One difference from training: the
neighbor shares use each station's latest report (up to 75 minutes old), while the training rows used the reports of the hour before. In a
first live run (2026-12-13 06:48Z) 296 cells were called icing now, mostly along the warm edge of a snow area over Quebec; the step took
32 s instead of 28.5. The weekly retraining keeps the call as it is.

Script `research/fzra_heldout.py`; output `research/results/fzra_heldout.txt`.

## 23. Precipitation type at 2 to 6 hours from the HRRR's forecast hours (2026-12-13)

Question: the map's model hours (2 to 6 hours) take the type from the HRRR's own categories, a different method from the first 2 hours.
Do the learned icing call (section 22) and a rain-or-snow model with the same inputs (HRRR and station reports, no radar, so it can run
at any lead) hold when they are fed the HRRR's forecast 2, 4 and 6 hours ahead, and do they beat the HRRR's categories at the same lead?

Method (`research/fzra_leads.py`): the rows, dates and held-out storms of section 22. For lead L, each held-out station-hour at hour V uses
the HRRR run started at V - (L + 1) hours, forecast hour L + 1 (as the live map's model hours do), and the other stations' reports of hour
V - L - 1. After forecast hour 1 the HRRR files hold only the freezing rain total since the run started, so the hourly amount is the
difference with the total one forecast hour earlier. Both models are fitted once on the development dates with forecast-hour-1 inputs (as
live) and applied unchanged at each lead. Thresholds come from the development dates only: icing 0.10 (section 22), snow 0.48 (out of fold).
156,876 held-out station-hours: 3,524 icing, 83,684 snow.

CSI with 95% bootstrap intervals over dates (POD, FAR and bias in `research/results/fzra_leads.txt`):

| Lead | Icing: learned | Icing: HRRR categories | Icing: profile rule | Snow: learned | Snow: HRRR category |
|---|---|---|---|---|---|
| 0 h | 29% [25, 32] | 23% [19, 26] | 24% [20, 27] | 93% [92, 95] | 73% [68, 76] |
| 2 h | 28% [23, 31] | 23% [19, 27] | 23% [19, 27] | 93% [91, 94] | 64% [58, 67] |
| 4 h | 27% [23, 31] | 22% [19, 26] | 23% [19, 27] | 93% [91, 94] | 66% [61, 70] |
| 6 h | 27% [23, 31] | 22% [19, 26] | 24% [20, 28] | 92% [91, 94] | 69% [64, 73] |

Learned minus HRRR categories: icing +0.048 [+0.020, +0.067] at 2 h, +0.050 [+0.025, +0.070] at 4 h, +0.047 [+0.018, +0.068] at 6 h;
snow +0.292 [+0.252, +0.349], +0.265 [+0.225, +0.318], +0.233 [+0.196, +0.282]. Learned icing minus the profile rule stays above zero to
6 hours (+0.031 [+0.003, +0.071] at 6 h).

Reading: both models pass the ship rule against the HRRR's categories at every lead, and lose little with lead (icing CSI 29% to 27%;
snow 93% to 92%). The HRRR's snow category under-calls snow (bias 0.67 to 0.79): it is set only where the HRRR itself has precipitation at
the point, while the learned model decides the type from the temperature profile wherever precipitation is reported. The icing call
still over-calls (bias about 2.1) and is right about one time in three, as at lead 0. So the type can come from one method, the learned
models, across the whole loop. Live since 2026-12-13, after the timeline: the rain-or-snow model trained on every date with the threshold
above (`fzra_train.py snow`), and both models run once an hour for the next 10 hours (`pipeline/ptype.py`); the map's model hours and the
timeline's first hours take the type from them.

Script `research/fzra_leads.py`; output `research/results/fzra_leads.txt`.

## 24. The NBM's chance of precipitation against the official one on held-out dates (2026-12-13)

Section 17 found the NBM's 12-hour chance better than the official NWS chance the page shows, on development dates only. The same
comparison on the held-out dates (the 15th of each month of 2025, and May to November 2026: 19 issue days), with `pipeline/score_pop.py`
unchanged: issue at 11 UTC, the 12-hour periods ending at 00 and 12 UTC for 7 days, each forecast at the station's nearest grid point,
truth 0.01 inch or more measured in the period (hourly METAR amounts), about 41,000 station periods per lead. Brier score, official minus
the NBM, with a 95% interval over issue days (negative: the official forecast is better):

| Period | Official | NBM | Official minus NBM |
|---|---|---|---|
| day 1, to 00 UTC | 0.0799 | 0.0805 | -0.0006 [-0.0033, +0.0022] |
| day 1, to 12 UTC | 0.0735 | 0.0712 | +0.0022 [+0.0002, +0.0047] |
| day 2 | 0.0875, 0.0833 | 0.0882, 0.0829 | -0.0007 [-0.0019, +0.0005]; +0.0004 [-0.0002, +0.0011] |
| day 3 | 0.0950, 0.0964 | 0.0952, 0.0945 | -0.0001 [-0.0009, +0.0005]; +0.0018 [-0.0004, +0.0041] |
| day 4 | 0.1069, 0.1013 | 0.1064, 0.0988 | +0.0005 [-0.0018, +0.0031]; +0.0025 [-0.0006, +0.0058] |
| day 5 | 0.1119, 0.0989 | 0.1086, 0.0970 | +0.0033 [+0.0004, +0.0061]; +0.0019 [-0.0000, +0.0041] |
| day 6 | 0.1109, 0.1063 | 0.1088, 0.1049 | +0.0021 [-0.0002, +0.0045]; +0.0014 [-0.0023, +0.0050] |
| day 7 | 0.1169 | 0.1148 | +0.0021 [-0.0003, +0.0049] |

Both are reliable: pooled over all periods, forecasts of 25 to 34% verified 23% of the time for both, 55 to 64% verified 47% (official)
and 46% (NBM), 95 to 100% verified 81% and 82%. The NBM is ahead on 10 of 13 periods, but by 1 to 3% of the Brier score, and only 2 of
the 13 intervals exclude zero; the official forecast is ahead on 3 periods (none significantly).

What this decides: on held-out data the NBM's chance is about as good as the official one, not clearly better, so accuracy alone is
no reason to switch. What the NBM adds is the shape the timeline needs (`SYSTEM.md` 10.3): hourly chances to 48 hours and 6-hour chances
to day 7 instead of the official 3- to 12-hour blocks, and 12- and 24-hour chances from the same model, from which a chance for the
whole day can be made consistent with the hourly ones. Moving the timeline's chance to the NBM would cost no measurable accuracy; a
calibrated chance for a local day built from them still has to be tested before it replaces the highest block chance.
Full table: `results/pop_heldout.md`.

## 25. A calibrated NBM chance for a day, night and hour on held-out dates (2026-12-13)

Question: section 24 left one step: a chance for a whole local day built from the NBM's 12- and 6-hour chances, and chances for
single hours, tested against what the timeline showed before (the highest official block chance among the day's hours).

Method (`pop_day.py`): issue time 11 UTC, the NBM run of 06 UTC against the newest official chances named before it (as section 24).
Truth at each station is 0.01 in or more in the window from hourly METAR amounts. A day is 06 UTC to 06 UTC (midnight Central), days 1 to
6, and the rest of today 12 UTC to 06 UTC; a night is 00 to 12 UTC. The baseline for a day is what the timeline showed: the highest
official chance among the periods that touch it. The calibrated NBM day chance is a logistic regression, fitted on development dates
only (the 8th and 22nd), on the logits of the two 12-hour chances that split the day (for the rest of today, a 12- and a 6-hour one),
of the highest 6-hour chance inside it, and of the chance that either 12-hour window is wet if they were independent, plus the lead
in days. The page shows the higher of this and the highest hourly chance, so the day chance is never below an hour inside it; the
timeline applies the fit to the local day with its ends rounded to the NBM's 6-hour boundaries. A night is the NBM 12-hour chance. An
hour uses the NBM 1-hour chance where it exists; elsewhere the 6-hour chance is converted to an hourly one with a second logistic fit
(coefficient 0.857, intercept -1.799), also on development dates. 32 development and 19 held-out issue days.

Held-out result, Brier score for the day (lower is better; 95% bootstrap intervals over issue days):

| Period | Rows | Official highest block | NBM calibrated | Calibrated minus official |
|---|---|---|---|---|
| rest of today | 40,736 | 0.1012 | 0.0861 | -0.0151 [-0.0224, -0.0089] |
| day 1 | 41,192 | 0.1151 | 0.1028 | -0.0123 [-0.0182, -0.0071] |
| day 2 | 41,083 | 0.1330 | 0.1175 | -0.0154 [-0.0241, -0.0071] |
| day 3 | 41,112 | 0.1404 | 0.1264 | -0.0141 [-0.0214, -0.0076] |
| day 4 | 41,479 | 0.1462 | 0.1358 | -0.0104 [-0.0182, -0.0018] |
| day 5 | 41,327 | 0.1465 | 0.1349 | -0.0116 [-0.0163, -0.0067] |
| day 6 | 41,253 | 0.1500 | 0.1426 | -0.0074 [-0.0109, -0.0040] |
| all | 288,182 | 0.1333 | 0.1210 | -0.0123 [-0.0160, -0.0090] |

Every interval excludes zero. The calibration also beats the plain highest NBM 12-hour chance, by a small margin (-0.0009
[-0.0019, -0.0001]). The highest official block chance over-forecasts a day: 85 to 94% verified 72%; the calibrated chance
verified 82% there, and 45 to 54% verified 55%. Nights: NBM 0.0915 against official 0.0932, -0.0017 [-0.0029, -0.0007].
Hours: the NBM 1-hour chance scores 0.0275 against 0.0887 for the official block chance given to each hour, and the hour from the
6-hour chance 0.0318 against 0.0810 beyond the 1-hour range. These hour comparisons are not like for like (a block chance is for its
whole period, not for one hour), so they show only that the hourly number now means a chance in that hour. The hour from the 6-hour
chance over-forecasts at its highest values (85 to 94% verified 62 to 68%).

The NBM 1-hour chance is used only to 36 hours. Past about 36 hours it is noisy from hour to hour in the live files (for example
53%, 100%, 19% in consecutive hours at one place, and 10 to 19% of northern cells at 95% or more), so beyond 36 hours each hour takes
the converted 6-hour chance. The NBM CONUS grid does not cover Alaska, Hawaii or Puerto Rico; there the timeline keeps the official
chance (a stopgap until the NBM's other domains are added).

What this decides: the timeline's chance moves to the NBM (`pipeline/pop.py`, four times a day; `worker/timeline.js` `POP_FIT`).
Full tables, reliability and the development results: `results/pop_day.md`. Reproduce: `python3 pop_day.py fetch dev`,
`python3 pop_day.py fetch held`, `python3 pop_day.py test --md results/pop_day.md`.

## 26. Past snowfall every 6 hours from the NOHRSC 6-hour analyses (2026-12-13)

Question: the map's past 24, 48 and 72 hours used NOHRSC's analyses for those periods, which end at 00 and 12 UTC only and appear about an
hour later, then are reissued hours later with more reports; between them the map was 12 to 24 hours behind. On 2026-12-13 Pullman, WA,
had about 4 in of new snow while the map showed the analysis ending at 4 AM local time (about 1 in). NOHRSC also issues 6-hour analyses
ending every 6 hours. How close is a total made from them to NOHRSC's own longer analysis?

Method (`snow_6h.py`): for each 00 and 12 UTC on the development (8th and 22nd) and held-out (15th) dates of the winter months
(January to April, October to December), the reference is NOHRSC's 24-hour analysis ending then (it uses more reports, chiefly the daily
observer reports). Candidates: the 24-hour analysis ending 12 hours earlier, unchanged ("stale", about what the map showed between
analyses); the sum of the four 6-hour analyses ("sum6"); and the older 24-hour analysis with the 6-hour analyses before the window
removed and the newer ones added ("hybrid"). Scores over the cells where the reference or the candidate has at least 0.1 in. Nothing is
fitted. The 48- and 72-hour sums (8 and 12 analyses) are compared with NOHRSC's 48- and 72-hour analyses the same way.

| Dates | Candidate | Mean absolute difference (in) | Bias (in) | Share off by more than 1 in |
|---|---|---|---|---|
| Development (44 cases) | stale | 0.929 | +0.056 | 27.8% |
| | sum6 | 0.268 | +0.025 | 5.5% |
| | hybrid | 0.326 | +0.063 | 7.0% |
| | sum of 8 against 48 h | 0.306 | +0.020 | 6.6% |
| | sum of 12 against 72 h | 0.347 | +0.002 | 7.7% |
| Held out (18 cases) | stale | 1.070 | +0.203 | 31.9% |
| | sum6 | 0.346 | -0.023 | 7.7% |
| | hybrid | 0.461 | +0.004 | 11.2% |
| | sum of 8 against 48 h | 0.392 | -0.043 | 9.1% |
| | sum of 12 against 72 h | 0.420 | -0.040 | 10.4% |

Held out, mean absolute difference: sum6 minus stale -0.724 in [-0.887, -0.541]; sum6 minus hybrid -0.115 in [-0.145, -0.076]
(development -0.661 [-0.755, -0.568] and -0.058 [-0.077, -0.039]).

What this decides: the map's past totals use NOHRSC's own analysis when it is the newest, and otherwise the sum of the newest 4, 8 or 12
six-hour analyses, so they move forward every 6 hours (`pipeline/snowmap.py`). The sums are close to the longer analyses without bias, and
far closer to them than the older analysis that the map showed before. Each file is read again when NOHRSC reissues it. Snow on the ground
(SNODAS, daily for 06 UTC) is still up to a day behind; adding the new snowfall to it is the next test. Full table: `results/snow_6h.md`.
Reproduce: `python3 snow_6h.py fetch dev`, `python3 snow_6h.py fetch held`, `python3 snow_6h.py test --md results/snow_6h.md`.

## 27. Snow on the ground kept current: SNODAS plus the new snowfall (2026-12-13)

Question: snow on the ground is SNODAS for 06 UTC, which NSIDC publishes about 8 hours later, so in the morning the map is about a day
behind. Does SNODAS plus the NOHRSC 6-hour snowfall since 06 UTC, times a settling factor, give a better depth?

Method (`snow_depth.py`): truth is the daily snow depth reports of day D+1 (ACIS: cooperative observers, CoCoRaHS, first-order stations;
about 7,000 a day in the 48 states), observed in the morning. Baseline: SNODAS for 06 UTC of D (what the map shows then). Candidate:
SNODAS plus k times the NOHRSC snowfall from 06 UTC of D to 12 UTC of D+1, with k fitted on the development dates (k = 0.85). Scores over
the stations where the truth or a candidate is above 0; intervals over days. Winter months; 22 development and 9 held-out days.

| Dates | Stations | SNODAS | SNODAS + 0.85 x new | Difference [95% interval] | SNODAS of D+1 (reference) |
|---|---|---|---|---|---|
| Development | all reporting | 2.92 | 2.72 | -0.200 [-0.340, -0.078] | 2.66 |
| Development | new snowfall at least 1 in | 4.58 | 3.38 | -1.206 [-1.574, -0.680] | 4.02 |
| Held out | all reporting | 2.85 | 2.66 | -0.188 [-0.358, +0.020] | 2.61 |
| Held out | new snowfall at least 1 in | 4.91 | 4.00 | -0.911 [-1.070, +0.148] | 4.53 |

(Mean absolute difference in inches.) Bias where new snow fell: SNODAS -3.25 in (development) and -3.78 in (held out); the candidate
-0.36 and -1.29.

What this decides: the candidate removes most of the low bias after snowfall, and its error is lower on both sets, but on the 9 held-out
days the interval includes zero, so it does not ship by the rule. The map keeps SNODAS, labeled with its time. Even the next day's SNODAS
differs from the station reports by about 2.6 in, so much of the error is the difference between a 1 km cell and a point report. More
held-out winter days would settle it. Full table: `results/snow_depth.md`. Reproduce: `python3 snow_depth.py fetch dev`,
`python3 snow_depth.py fetch held`, `python3 snow_depth.py test --md results/snow_depth.md`.

## 28. Snow on the ground with the weather since the analysis (2026-12-13)

Question: section 27's SNODAS + 0.85 x new snowfall did not clear the held-out rule. Does following the new snow through the weather
since the analysis do better: it sticks only where snow already lies, the ground is cold or it falls fast; it settles; it melts in warm
air; rain takes it away?

Method (`snow_depth2.py`): the same stations, truth (ACIS morning depth of D+1) and 31 days as section 27. 3-hour steps from 06 UTC of D to
12 UTC of D+1; the NOHRSC 6-hour snowfall split evenly over its two steps; HRRR fields (run 3 hours before each step's end, forecast hour
3, nearest grid point): surface skin temperature for the ground, 2 m temperature for melt, precipitation with the rain category for
rain. New snow sticks where SNODAS (as carried forward) has at least 0.5 in, the skin temperature is at most Tg, or at least R falls in the
step; it adds k x the amount; melt takes m x (2 m temperature above 0 C) x 3 h; rain takes r x its amount. Chosen on the development dates
by mean absolute difference over a grid: Tg = 0 C, R = 0.25 in per 3 h, k = 0.9, m = 0.03 in per C per hour, r = 1 (Tg and R at the low
ends of their ranges). Also scored: the HRRR's own snow depth. Snow cover is yes at 1 in.

Held-out results (9 days, 21,524 station reports; 4,539 where at least 1 in fell):

| Stations | Candidate | Mean absolute difference (in) | Bias (in) | POD | FAR | CSI |
|---|---|---|---|---|---|---|
| All | SNODAS | 2.81 | -0.95 | 0.826 | 0.136 | 0.731 |
| | SNODAS + 0.85 x new | 2.62 | -0.34 | 0.889 | 0.151 | 0.768 |
| | weather | 2.49 | -0.80 | 0.856 | 0.091 | 0.789 |
| | HRRR snow depth | 6.99 | -3.99 | 0.629 | 0.057 | 0.606 |
| | next day's SNODAS (reference) | 2.57 | -0.91 | 0.841 | 0.113 | 0.759 |
| At least 1 in new | SNODAS | 4.91 | -3.78 | 0.780 | 0.037 | 0.757 |
| | weather | 3.89 | -1.37 | 0.964 | 0.068 | 0.901 |

Weather minus SNODAS, held out: all stations, mean absolute difference -0.323 in [-0.540, -0.104], CSI +0.057 [+0.016, +0.106]; where at
least 1 in fell, -1.012 in [-1.180, -0.035] and CSI +0.144 [+0.091, +0.179]. Development: -0.367 [-0.507, -0.241] and +0.071 [+0.043,
+0.103]; -1.247 [-1.610, -0.731] and +0.215 [+0.135, +0.275]. The HRRR's own depth is far worse (too low by 4 to 7 in).

What this decides: the weather candidate beats SNODAS on held-out data in inches and in snow cover, at all stations and where snow fell,
with every interval excluding zero; it also has a lower error than the next day's SNODAS at the morning reports. It qualifies to replace
the snow on the ground map (as our estimate, labeled as such), pending the owner's review. Still low by 0.8 in overall: SNODAS's own bias,
which this does not change. Full table: `results/snow_depth2.md`. Reproduce: `snow_depth.py fetch dev|held`, then
`python3 snow_depth2.py fetch dev`, `python3 snow_depth2.py fetch held`, `python3 snow_depth2.py test --md results/snow_depth2.md`.

Shipped 2026-12-13 after the owner's review: `pipeline/snowmap.py` `estimate()` makes the snow on the ground map this way on the map's
grids (the inputs remapped to each grid rather than read at the nearest point), from the newest SNODAS day to the end of the unbroken run
of NOHRSC 6-hour analyses after it (at most 12), and again whenever NOHRSC reissues one of them. The `since` product and the stripes are
gone. When the estimate fails or no 6-hour analysis follows SNODAS yet, the map is the analysis alone.

## 29. Cleaner labels for the learned precipitation estimate (2026-12-18): not shipped

Section 18 left two label problems. The first, stations that never report precipitation, was already handled in section 20 (left out of
training and scoring). This tests the second: station-hours that report nothing at their minute while the remarks show precipitation
beginning or ending earlier in the hour, or a trace (2.2% of the rows used, on development and held-out dates alike). Everything else as
section 20's live model (hour-old neighbor reports; `present_labels.py`; `results/present_labels.txt`). Variants: *drop* leaves those rows
out of training; *within* labels them as precipitation (precipitation within the hour). Scored against the report at its minute, which is
what the page shows.

On the development dates (out of fold), drop minus the live model -0.001 [-0.003, +0.000] CSI and within minus it -0.018 [-0.022, -0.015];
drop was picked. Held out (the 15th), drop minus the live model:

| Held out | Live model | Drop | Drop minus live |
|---|---|---|---|
| All | 59% [55, 61] | 58% [55, 60] | -0.003 [-0.006, -0.001] |
| Winter dates | 58% | 58% | -0.004 [-0.008, -0.001] |
| Summer dates | 59% | 59% | -0.002 [-0.003, -0.001] |
| Snow reported or none | 39% | 38% | -0.011 [-0.015, -0.005] |
| West, snow by type | 41% | 40% | -0.006 [-0.015, +0.002] |
| All, without the reports of nothing with precipitation earlier in the hour | 62% | 62% | +0.001 [-0.001, +0.004] |

Neither variant beats the live model; the live model stays. The boosted trees already treat these rows as noise: leaving them out changes
nothing, and labeling them as precipitation teaches the model to call precipitation that has stopped. The last row shows the size of the
scoring effect: about 3 points of CSI (59% to 62%) and 5 of FAR come from these station-hours, a limit of the "now" label rather than of
the estimate. Western snow stays the weakest group; section 18's other causes (rain reports, warm-air calls) are in how it is scored.

## 30. One rain-or-snow call for the first 2 hours (2026-12-18)

The page types the first 2 hours twice: the map and the 90-minute radar strip use the radar-based learned type (section 21, the "now"
call moved along the radar motion), and the timeline's hours use the HRRR-and-stations model (section 23, no radar input). The two can
disagree at a place. Which one should make the one call? Held-out station-hours (the 15th) with typed precipitation present in both tests'
tables: 32,464 rows on 11 dates, 9,588 of them snow; truth is the report saying snow. Each model is fitted on its own development dates,
with its own threshold (0.5 for section 21's P(snow), as the page; 0.48 for section 23's). At lead 2 the radar-based call is the one made
at the same station 2 hours earlier, without the motion the live map applies, so it is a lower bound of the live call there.

| Call | Correct | Snow CSI | POD | FAR | Bias |
|---|---|---|---|---|---|
| Radar-based, lead 0 | 97% [96, 99] | 91% [83, 97] | 97% | 6% | 1.03 |
| HRRR-stations, lead 0 | 98% [97, 100] | 94% [85, 98] | 97% | 4% | 1.01 |
| Radar-based, lead 2 (no motion) | 96% [94, 99] | 88% [78, 97] | 95% | 7% | 1.02 |
| HRRR-stations, lead 2 | 98% [97, 100] | 93% [85, 98] | 96% | 3% | 1.00 |

HRRR-stations minus radar-based: lead 0 snow CSI +0.022 [+0.004, +0.032], correct +0.007 [+0.001, +0.014]; lead 2 snow CSI +0.050
[+0.009, +0.071] (against the lower bound). The two calls agree on 98.3% of rows at lead 0.

Reading: the HRRR-and-stations model is the better call at lead 0, the lead where the radar-based type should be strongest, and it passes
the ship rule there. So the one call for the first 2 hours is the HRRR-and-stations model, the one the timeline and the map's model hours
already use; the radar decides where precipitation falls, not its type. The icing call is already one model (section 22 has no radar
input). Script `research/type_one.py`; output `research/results/type_one.txt`.

## 31. T1: the cost of the store, part by part (2026-12-18)

The premise test T1 of `docs/REDESIGN.md` (section 5): the store as designed is four parts, each rebuilt at the rate its own source
updates and named by its own version in the manifest (SYSTEM.md 10.5). Each part is measured at that rate. Existing parts are measured
from what they write today and from the GitHub Actions record; the new part (the NBM fields of the store and their map images) by
building one version.

**The pass rule, corrected.** REDESIGN section 0 asked that the totals stay "within the free Actions minutes of a public repository".
Standard GitHub-hosted runners are free and unlimited on public repositories (GitHub, "Choosing the runner for a job"), so that test could
not fail. The owner corrected it to these limits (the design is unchanged):
- each part's compose finishes well inside its own update interval;
- the most jobs running at once stays well under the account's cap (GitHub, "Actions limits": 20 concurrent jobs on the Free plan, 40
  on Pro), and new jobs fit beside the nowcast without delaying it;
- the `workflow_dispatch` calls, made with the Worker's token, stay far below the token's 5,000 API requests an hour (GitHub, "Rate
  limits for the REST API"; secondary limits: 900 points a minute, a POST costing 5, and 500 content-creating requests an hour);
- the Worker's CPU per page view fits the Workers plan (30 million CPU ms a month included);
- GitHub's terms are named as the remaining risk (below).

**What was measured.** The Actions record of the 24 hours before 2026-12-18 16:00 UTC (343 runs, 376 jobs) with the stage times the
nowcast prints, read from 24 of its logs spread over the day; the R2 bucket (objects and bytes per prefix, the newest radar run's files,
and the tile tables of every part read by place); one NBM part built from the 06 UTC run of 2026-12-18 on this session's machine (4 cores,
15 GB, like the public-repository runner's 4 cores and 16 GB); and the Worker's CPU per page view in Node 22 (median tile of each part
inflated with `DecompressionStream`, and the timeline built for 7 days of hourly input).

**The parts.**

| Part | Rate | Compose now (job, median / max) | Interval | Written per version | Read per place |
|---|---|---|---|---|---|
| Radar: precipitation now to 2 h (3 h with rule 3a) | 5 min | nowcast 265 s / 348 s (p90 303 s) | 300 s | about 57 MB in about 97 files: 1 km scans (about 3.5 MB), 1 km forecast (13.2 MB), precipitation images (30 frames regional, 25.3 MB; national, 2.2 MB), `soon.bin` (8.6 MB), type packs and the rest (about 5 MB) | `soon.bin`, 32 x 32 tiles, median 1.8 KB |
| Hourly: our correction to 12 h, our type to 10 h | 1 h | correction 468 s / 1,284 s; type 236 s / 1,206 s (two jobs at once) | 3,600 s | 98.7 MB (correction) and 5.5 MB (type) | 64 x 64 tiles: correction median 110 KB, type 2.1 KB |
| Days 1 to 3 | 6 h | days13 103 s / 211 s; NBM chance 48 s / 66 s | 21,600 s | 139.5 MB (days 1 to 3) and 40.0 MB (NBM chance) | 64 x 64 tiles: median 153 KB and 38 KB |
| NBM to day 7 (new; replaces the NBM chance part and the NWS grid) | 6 h | measured here: 361 s (below) | 21,600 s | 577 MB of place tiles and 125 MB of map images (below) | 16 x 16 tiles, median 34.5 KB |

The nowcast's stages (24 runs, median / 90th percentile / max, seconds): MRMS download 4.8 / 5.8 / 6.8; the HRRR handover to 6 hours
(`long`, which also makes the radar extrapolation from 95 to 120 minutes) 29.6 / 32.6 / 38.9; the 1 km loop (`fine`) 52.2 / 62.7 / 68.7;
the learned estimate (`present`) 60.2 / 70.5 / 76.9; the whole of `nowcast.py` 158.8 / 176.3 / 199.7. The rest of the job (setup and
`pip install` about 25 s, uploads and deletes about 13 s, satellite, snow maps, station record and the `data` branch about 13 s at their
quickest, in the run examined step by step) make up the rest; together the 265 s median of the job.

**One version of the NBM part.** 15 fields (temperature, dew point, wind, gust, direction, cloud cover, chance, amount, the chances of
rain, freezing rain, snow and sleet, snowfall, thunder, visibility), 88 steps (hourly to 48 hours, 3-hourly to 168), 1597 x 2345
points; 100 of the 1,320 field-steps do not exist in the NBM (chance, snowfall and thunder have no window ending at some 3-hourly steps,
visibility ends early).

| Stage | Result |
|---|---|
| Download and decode (byte ranges, 8 threads) | 1.56 GB of GRIB, 126 s (389 s of decoding CPU) |
| Place tiles, 16 x 16, one byte per value in display units (amount two bytes), deflated | 14,700 tiles, 577 MB, median 34.5 KB, 95th percentile 75 KB; built in 107 s on one core |
| Place tiles, 32 x 32 (for comparison) | 3,700 tiles, 532 MB, median 126 KB; 115 s |
| Map images: chance, amount, the four type chances, cloud cover, snowfall; regional (1750 x 1143) and national grids; one 8-bit PNG per field, step and grid | 1.43 MB per step for all eight fields (regional per image: cloud cover 536 KB, rain 244, snow 208, chance 161, amount 59, snowfall 44, freezing rain 25, sleet 15 KB; national about a tenth); 8.6 MB to 6 hours, 68 MB to 48 hours, 125 MB to day 7; built in 14 s |
| Whole build | 361 s, peak memory 6.8 GB (upload of the 0.7 GB not measured) |

**The Worker, per page view** (Node, warm median of 200 runs; every part a cache miss): inflating the median tile of the correction 2.9 ms,
days 1 to 3 4.1 ms, NBM chance 1.8 ms, radar 0.7 ms, and a 16 x 16 tile of the NBM part (24.5 KB) 2.0 ms; building the timeline 3.1 ms
warm and 8.5 ms cold (63 KB of JSON). Today that is about 13 ms with every part missed (plus parsing the NWS grid, not timed). With the
store (the NBM part replacing days 1 to 3, the NBM chance and the NWS grid) it is about 2 ms (NBM) + 3 ms (hourly part, as tiled now) + 1
ms (radar to 2 hours) + 3 to 9 ms (timeline) = about 9 to 15 ms. At 15 ms the plan's 30 million CPU ms a month cover 2 million page views
with every part missed; each part is then cached by the Worker. Not measured here: requests per day and the cache hit rate. Workers
analytics are not reachable from a session; they are on the Cloudflare dashboard, Workers and Pages, `weatherwatcher-api`, Metrics.

**Totals on GitHub Actions** (24 hours to 2026-12-18 16:00 UTC): 1,648 job minutes (nowcast 1,254, hourly 353, scoring 17, days 1 to 3
15, site 8, Worker 1). Dispatches: 317 a day (nowcast 288, hourly 24, days 1 to 3 four, scoring one), about 13 an hour; GitHub's own
schedule, kept as a backup, started 13 more runs. The most jobs running at once: 5. With the store: the NBM part runs as a job of the days
1 to 3 workflow (four more jobs of about 6 minutes a day, no new dispatch); the nowcast loses the HRRR handover to 6 hours, at most 30 s a
run. Dispatches stay about 317 a day, under 1% of the token's limit; the most jobs at once becomes about 6.

**R2** (not a T1 limit, recorded for the cost): about 7.7 GB stored now, 4.3 GB of it the hourly correction's versions; about 28,000 writes
a day, nearly all from the radar runs. The NBM part adds 0.7 GB a version (1.4 GB with the previous one kept) and, with one file per map
image, about 5,600 writes a day. That is about 9 GB and 1 million writes a month, the edge of the free tier; past it R2 charges $0.015 a
GB-month and $4.50 a million writes.

**Result.**

| Limit | Radar | Hourly | Days 1 to 3 | NBM | Total |
|---|---|---|---|---|---|
| Compose well inside the interval | **fails**: 88% of 5 minutes at the median, over it at the 90th percentile | passes: 13% median, 36% max | passes: 1% max | passes: about 2% | |
| Jobs at once (20 or 40) | | | | | passes: 5, about 6 with the store |
| Dispatches (5,000 an hour) | | | | | passes: about 13 an hour |
| Worker CPU (30 million ms a month) | | | | | passes: 9 to 15 ms a fully missed page view |
| GitHub's terms | | | | | remaining risk, below |

The radar part fails before anything is added to it: the nowcast job already takes 265 s of its 300 s at the median, so each run waits for
the one before (the effective cycle is the job, not 5 minutes; `docs/AUDIT2.md` section B). Removing the HRRR handover saves at most the 30
s of `long`, less the extrapolation from 95 to 120 minutes that the radar part keeps, so it does not bring the job well inside 5 minutes.
Section 5's fallback (a coarser grid after 48 hours; fewer fields in the map images) is about the size of the NBM part and does not address
it. Making the radar part fit is a change to the workflow, raised with the owner: options in `docs/AUDIT2.md` C1 (the satellite, snow maps
and station record off the radar's path; a prebuilt image instead of `pip install`; then profiling `fine` and `present`, 52 and 60 s).

The other three parts pass every limit with a wide margin, and the NBM part's cost (0.7 GB and 6 minutes, four times a day) does not need
the fallback.

**GitHub's terms, the remaining risk.** GitHub's terms for hosted runners exclude using Actions "as part of a serverless application";
a job feeding a live site around the clock is at best arguable as publication (`docs/AUDIT.md` section 5, finding 4). The store adds four
NBM jobs a day to about 340 runs a day, so it barely changes the exposure; the 5-minute radar runs are what carry it.

Scripts: `research/store_t1.py` (one NBM version), `research/store_t1_actions.py` (the Actions record and the nowcast's stages),
`research/store_t1_r2.py` (the bucket), `research/store_t1_worker.mjs` (the Worker's CPU). Output: `research/results/store_t1_*.json.gz`.

**C1 stage 2, the compute made faster with the same output (2026-12-18).** One radar run profiled here (4 cores, as the hosted runner):
of 215 s, the 1 km loop took 74 s, the learned estimate 64 s and the HRRR handover 41 s. Encoding PNG images took 67 s in all (45.7 s of
it the learned estimate's 60 images at the strongest compression), Gaussian blurs 24 s and remapping 14 s, all one after another on one
core. Two changes, neither touching a value:
- the radar frames' and the learned estimate's images are encoded in 4 threads (Pillow releases the interpreter lock while it encodes),
  all finished before `meta.json` and the 90-minute file are written;
- the 1 km loop's leads are computed in 4 threads (OpenCV and NumPy also release it) and added to the file in lead order.

Check: the old and new code on the same scan time (17:28:36 UTC) with every download recorded once and replayed, so both read the same
bytes. All 161 output files are byte for byte the same (the 1 km file, the frames, the learned estimate's images, the 90-minute file);
`meta.json` differs only in `generated` and the timings. The compute: 187.5 s old, 99.7 s and 120.9 s new (the 120.9 s run also downloaded
everything); the learned estimate 65.0 s to 17.6 s, the 1 km loop 69.8 s to 37.5 s. A first pair with live downloads differed only in the
learned estimate's red channel, because the station reports had changed between the runs (1,826 against 1,444); that is why the replay.
Runner times are to be measured on a day of runs.

**C1 stages 1 and 2 on a day of runs (2026-12-18 17:55 to 2026-12-19 17:55 UTC).** `research/store_t1_actions.py 2026-12-19T17:55Z`
(output `research/results/store_t1_stage2.json.gz`). The nowcast ran 293 times (288 dispatched by the Worker, 5 by GitHub's schedule);
one scheduled run was cancelled by the workflow's concurrency rule while a dispatched run was still going, and no radar job failed.
The radar job: median 135 s, 90th percentile 159 s, max 470 s; 55 of 293 runs over 150 s, one over 240 s. The one over 240 s (the run
dispatched at 02:30 UTC on 2026-12-19) spent 300 s in `actions/checkout`, whose first fetch from github.com timed out after 300 s
("Connection timed out after 300039 milliseconds") and succeeded on the retry; its pipeline took 118 s. The next longest job took 175 s.
Against the target agreed on 2026-12-18 (median at most 150 s, max at most 240 s): **the median passes; the max fails by that one run**,
whose excess is GitHub's network and not the pipeline. The other jobs of the run: satellite median 53 s (max 74 s), snow 19 s (88 s),
cleanup 15 s (23 s); they run beside the radar job, not on its path. Stage times printed by 8 sampled runs: total median 87 s (max 127 s),
download and decode 4.9 s, the handover 29.4 s, the 1 km loop 35.5 s, the learned estimate 14.0 s. Runner minutes over the day: 1,082 for
the nowcast, 1,465 for every workflow; peak 5 jobs at once; queue wait median 6 s, max 192 s.

## 32. The manifest: R2's conditional writes (2026-12-18)

Step 1b of `docs/REDESIGN.md` has every publishing job write its own entry of one manifest file in R2. Several jobs can finish at once (the
radar every 5 minutes, the satellite and snow jobs beside it, the hourly and day 1 to 3 parts), so a plain read, change and write could lose
an entry. The premise tested: R2 refuses a write whose condition fails, through the AWS CLI on the hosted runner.

Test (a one-off workflow, removed afterwards; aws-cli 2.44.0 on ubuntu-latest), on a test object:
- `If-None-Match: *` on a new key: written; on an existing key: refused, 412 PreconditionFailed;
- `If-Match` with a wrong ETag: refused (412); with the current ETag: written; with the ETag from before that write: refused (412);
- six writers at once through `pipeline/manifest.py` (each reads `latest.json` with its ETag, adds its entry, writes it back with
  `If-Match`, and reads again on 412): all six entries kept, with up to four retries each; an entry with an older issue than the one named
  was left as it was. Each try takes about 3 seconds (three AWS CLI calls), so the radar job's entry adds about 3 to 4 seconds.

So the manifest needs no single writer (the Worker's cron with an R2 binding was the fallback). The manifest was then seeded from the
existing pointers and the radar job wrote its first entry at 18:31 UTC. The page and the new Worker were checked together before deploying:
the Worker run locally on the real bucket, the page in Chromium under its own origin; every request named the same manifest version, the
frames came from R2, nothing reached GitHub, and the timeline's checks passed.

## 33. T2: the NBM against the NWS grid, days 1 to 7 (2026-12-18)

Question (REDESIGN section 5, T2): section 2 of the redesign takes temperature, dew point, wind, cloud cover and amount from the NBM out to
day 7, and decision A takes the days 4 to 7 highs and lows from whichever source is more accurate. Which is more accurate on held-out
dates? `research/week.py`, `results/week_C.json.gz`.

**Setup.** Set C only (the 15th of May to November 2026, NBM version 5, issue times 03, 09, 15 and 21 UTC: 28 issue times). This is a
choice between two existing sources, so nothing is tuned and the set is scored once.

- NBM: the run started at T-3h (as in section 13), the grid point nearest each station.
- Official (NDFD): for each quantity, the newest contiguous-US file whose name time is at least 10 minutes before T. That is the day 1 to 3
  file (`..UZ98`: hourly to 36 h, then 3-hourly to about 66 h), and past it the day 4 to 7 file (`..UZ97`: 6-hourly from about 72 to
  162 h after its base hour, issued about five times a day).
- Leads 3, 9, ... 165 h, so every valid time is 00, 06, 12 or 18 UTC. Day d holds the leads in (24(d-1), 24d]. Day 7 has only the leads
  to 159 h because the official grid ends at 162 h.
- **The official amount has no day 4 to 7 file.** NDFD quantitative precipitation ends at about 66 hours. For days 4 to 7 the NBM is the
  only amount, and it is reported alone.

Truths:

- Temperature, dew point and wind: the station's routine METAR nearest the hour (within 15 minutes), about 2,400 ASOS stations. Errors over
  20 deg F or kt against the NBM are dropped, as in sections 5 and 13.
- Cloud cover: URMA total cloud cover at the station's grid point, and the METAR sky cover as a second truth (the highest layer amount:
  clear 0, few 19, scattered 44, broken 75, overcast or vertical visibility 100%). URMA is the NWS's own verifying analysis, but the NBM is
  calibrated toward it. The METAR does not share that, though ASOS ceilometers see only to 12,000 ft.
- 6-hour amount:
  - on the 2.5 km grid: the URMA 6-hour precipitation analysis, the `wexp` file, kept inside the River Forecast Centers' areas (codes 150 to
    162 of the `mask` file, which holds area codes, not amounts). The official grid is put on the NBM grid (nearest point).
  - at stations: against URMA at the station, and against the sum of the six hourly METAR amounts (all six required).
- Highs and lows: the METAR 6-hour maximum and minimum groups, as in 13c. Day k is the k-th period of each kind that starts at or after T.
  The official day 4 to 7 file has no low that counts as day 7 by this count (its last minimum period starts 138 h after its base hour).

Every comparison uses the rows where both sources and the truth exist. 95% intervals of each difference come from resampling the 7 dates
(2,000 resamples). Days 1 to 3 repeat 13a and 13c on the same dates with other leads, as a check. The highs and lows agree with 13c to within
0.01 deg F (day 1 high: NBM 2.03, official 1.99; day 1 low: 2.65 and 2.56).

**Hourly values, MAE** (deg F, kt, % cover). Difference NBM - official, median [95% interval]; negative means the NBM is better.

| | Day 1 | Day 2 | Day 3 | Day 4 | Day 5 | Day 6 | Day 7 |
|---|---|---|---|---|---|---|---|
| Temperature, NBM / official | 2.31 / 2.34 | 2.47 / 2.55 | 2.74 / 2.86 | 3.11 / 3.30 | 3.57 / 3.77 | 3.76 / 3.96 | 4.06 / 4.34 |
| difference | -0.03 [-0.08, +0.03] | -0.08 [-0.13, -0.03] | -0.12 [-0.18, -0.06] | -0.20 [-0.25, -0.14] | -0.21 [-0.29, -0.13] | -0.20 [-0.30, -0.12] | -0.28 [-0.56, -0.08] |
| Dew point, NBM / official | 2.43 / 2.40 | 2.65 / 2.68 | 2.97 / 3.05 | 3.28 / 3.47 | 3.76 / 3.98 | 4.06 / 4.24 | 4.27 / 4.48 |
| difference | +0.02 [-0.06, +0.16] | -0.03 [-0.09, +0.06] | -0.08 [-0.16, +0.02] | -0.19 [-0.29, -0.12] | -0.22 [-0.32, -0.14] | -0.17 [-0.30, -0.08] | -0.20 [-0.54, +0.01] |
| Wind, NBM / official | 2.19 / 2.23 | 2.37 / 2.41 | 2.54 / 2.61 | 2.66 / 2.76 | 2.73 / 2.75 | 2.73 / 2.74 | 2.85 / 2.91 |
| difference | -0.05 [-0.06, -0.04] | -0.05 [-0.06, -0.03] | -0.06 [-0.08, -0.04] | -0.10 [-0.16, -0.07] | -0.03 [-0.05, -0.01] | -0.01 [-0.05, +0.03] | -0.06 [-0.14, -0.01] |
| Cloud (URMA), NBM / official | 17.7 / 18.3 | 19.5 / 19.8 | 18.8 / 19.5 | 20.6 / 21.8 | 23.3 / 24.6 | 24.2 / 25.4 | 26.1 / 26.2 |
| difference | -0.59 [-0.78, -0.39] | -0.22 [-0.41, -0.01] | -0.76 [-1.04, -0.47] | -1.21 [-1.65, -0.75] | -1.31 [-1.87, -0.75] | -1.22 [-1.90, -0.59] | -0.18 [-0.50, +0.27] |
| Cloud (METAR), NBM / official | 25.6 / 25.8 | 27.1 / 27.4 | 25.1 / 25.9 | 26.9 / 28.2 | 29.9 / 31.1 | 31.3 / 32.4 | 32.7 / 33.3 |
| difference | -0.25 [-0.48, +0.06] | -0.29 [-0.47, -0.03] | -0.82 [-1.11, -0.49] | -1.25 [-1.73, -0.74] | -1.28 [-2.00, -0.66] | -1.16 [-1.80, -0.64] | -0.56 [-0.92, -0.11] |

About 245,000 rows a day (155,000 on day 7) for temperature, dew point and wind; 270,000 against URMA and 244,000 against the METAR for
cloud.

**Highs and lows, MAE (deg F)**, about 43,500 rows a day (21,400 for day 7 highs):

| | Day 4 | Day 5 | Day 6 | Day 7 |
|---|---|---|---|---|
| High, NBM / official | 2.97 / 3.14 | 3.45 / 3.61 | 3.82 / 3.97 | 4.08 / 4.26 |
| difference | -0.16 [-0.26, -0.07] | -0.16 [-0.27, -0.08] | -0.15 [-0.30, -0.03] | -0.18 [-0.36, -0.02] |
| Low, NBM / official | 3.23 / 3.34 | 3.64 / 3.77 | 3.67 / 3.82 | not in the official grid |
| difference | -0.11 [-0.16, -0.07] | -0.12 [-0.19, -0.06] | -0.15 [-0.24, -0.09] | |

Days 1 to 3 (as 13c): highs +0.03 [-0.05, +0.14], -0.02 [-0.06, +0.04], -0.07 [-0.12, -0.03]; lows +0.08 [+0.00, +0.19], -0.01 [-0.04,
+0.04], -0.04 [-0.08, -0.01].

**6-hour amount on the grid, days 1 to 3** (the URMA areas; NBM / official). Thresholds 0.01, 0.10, 0.25 and 0.50 in. FSS over 13 grid
points (about 33 km); the other scales (1, 5, 41 points) give the same signs and are in the results file.

| | Day 1 | Day 2 | Day 3 |
|---|---|---|---|
| MAE (mm) | 0.542 / 0.552 | 0.540 / 0.549 | 0.644 / 0.651 |
| MAE difference | -0.010 [-0.015, -0.005] | -0.008 [-0.014, -0.003] | -0.007 [-0.013, -0.001] |
| Total amount, forecast / analyzed | 0.81 / 0.84 | 0.70 / 0.73 | 0.77 / 0.79 |
| 0.01 in: CSI | 0.458 / 0.473 | 0.419 / 0.403 | 0.391 / 0.378 |
| POD, FAR, frequency bias | 0.77, 0.47, 1.46 / 0.68, 0.39, 1.11 | 0.70, 0.49, 1.37 / 0.58, 0.43, 1.03 | 0.66, 0.51, 1.36 / 0.57, 0.47, 1.06 |
| CSI difference | -0.015 [-0.022, -0.006] | +0.017 [+0.005, +0.032] | +0.013 [+0.005, +0.021] |
| FSS13 difference | -0.026 [-0.032, -0.018] | +0.011 [+0.002, +0.024] | +0.007 [-0.002, +0.016] |
| 0.10 in: CSI | 0.387 / 0.387 | 0.270 / 0.271 | 0.253 / 0.250 |
| POD, FAR, frequency bias | 0.56, 0.44, 0.99 / 0.56, 0.45, 1.02 | 0.40, 0.54, 0.87 / 0.40, 0.55, 0.90 | 0.39, 0.58, 0.93 / 0.39, 0.59, 0.95 |
| CSI difference | +0.000 [-0.002, +0.002] | -0.001 [-0.005, +0.004] | +0.003 [-0.001, +0.007] |
| FSS13 difference | +0.002 [-0.000, +0.004] | +0.003 [-0.002, +0.009] | +0.005 [-0.000, +0.010] |
| 0.25 in: CSI | 0.306 / 0.300 | 0.164 / 0.161 | 0.158 / 0.155 |
| POD, FAR, frequency bias | 0.43, 0.49, 0.84 / 0.43, 0.50, 0.86 | 0.23, 0.63, 0.62 / 0.23, 0.65, 0.65 | 0.23, 0.67, 0.69 / 0.23, 0.67, 0.69 |
| CSI difference | +0.007 [-0.005, +0.015] | +0.002 [-0.005, +0.012] | +0.003 [+0.000, +0.008] |
| FSS13 difference | +0.011 [-0.006, +0.021] | +0.008 [-0.007, +0.024] | +0.006 [+0.001, +0.015] |
| 0.50 in: CSI | 0.192 / 0.196 | 0.070 / 0.078 | 0.096 / 0.095 |
| POD, FAR, frequency bias | 0.25, 0.56, 0.57 / 0.27, 0.57, 0.62 | 0.09, 0.72, 0.30 / 0.10, 0.72, 0.36 | 0.13, 0.73, 0.47 / 0.13, 0.74, 0.49 |
| CSI difference | -0.005 [-0.024, +0.016] | -0.008 [-0.013, +0.005] | +0.001 [-0.002, +0.006] |
| FSS13 difference | -0.002 [-0.043, +0.032] | -0.017 [-0.029, +0.014] | +0.003 [-0.003, +0.014] |

At stations against the METAR amounts the signs are the same: the NBM's CSI is lower at 0.01 in (day 1 -0.024 [-0.031, -0.012], day 3
-0.009 [-0.016, -0.001]) and higher at 0.10 in and above on day 1 (+0.011, +0.019, +0.024, all excluding zero). Its frequency bias at 0.01 in
is 2.2 to 2.3 against 1.7 to 1.8 (gauges report light rain less often than the analysis).

NBM alone, days 4 to 7 on the grid (no official amount to compare): CSI at 0.01 in 0.34, 0.27, 0.22, 0.24 (frequency bias 1.6 to 1.9); at
0.25 in 0.19, 0.10, 0.08, 0.08; FSS13 at 0.10 in 0.44, 0.34, 0.27, 0.28. MAE 0.85, 0.80, 0.78, 0.95 mm.

**Findings.**

- **Days 4 to 7: the NBM is more accurate than the official grid for every quantity tested.**
  - Temperature: 5 to 6% better, all four days excluding zero.
  - Dew point: 4 to 6% on days 4 to 6; day 7 is about as large, but its interval reaches zero.
  - Wind: 4% on day 4 and 1 to 2% on days 5 and 7; day 6 shows no clear difference.
  - Cloud cover: about 5% on days 4 to 6 against both URMA and the METAR, so the URMA calibration does not explain it. Day 7 is smaller:
    2% against the METAR, no clear difference against URMA.
- **Decision A: the days 4 to 7 highs and lows come from the NBM.** Highs are 4 to 5% better on days 4 to 7, lows 3 to 4% on days 4 to 6,
  all excluding zero. The official grid has no day 7 low to compare under this count, so the NBM is the only source there.
- **Days 1 to 3 hourly values repeat 13a.**
  - Temperature: equal on day 1, NBM better on days 2 and 3.
  - Wind: NBM better on all three days.
  - Dew point: no clear difference on any of the three days.
  - Cloud cover: NBM better on all three days against URMA, and on days 2 and 3 against the METAR.
- **Amount, days 1 to 3: the NBM does not fail.**
  - MAE is 1 to 2% better on all three days, and the intervals exclude zero.
  - At 0.10, 0.25 and 0.50 in the two are equal within their intervals, with small NBM gains on day 3.
  - At 0.01 in the NBM's amount marks a larger area wet (frequency bias about 1.4 against 1.1). That costs it CSI on day 1 and gains CSI on
    days 2 and 3.
  - Under the T2 fallback decision, chance and amount stay together on the NBM. Nothing here argues against it.
  - One consequence for the design: the NBM's amount is not a yes-or-no rain call. A trace-level amount in a dry hour is common, so whether
    rain is expected must come from the chance (section 3 of the redesign), never from amount ≥ 0.01 in.
- Limits:
  - One season (May to November 2026); winter is not in set C (13h found the days 1 to 3 method held in early December).
  - Stations are ASOS, and the cloud truths each have a known weakness (named above).
  - Day 7 has three of its four 6-hour leads.
  - The official forecast's days 4 to 7 come in 6-hour steps; the hourly values between them were not scored.

## 34. T3: the chance of precipitation in a dry radar hour (2026-12-19)

Question (REDESIGN section 5, T3; section 3 rule 2): an hour inside the radar part (to 2 hours) whose 5-minute steps at a place are all dry
shows a chance of precipitation in it. Is a chance calibrated on the radar part's own picture better than the NBM 1-hour chance alone? The
hour that crosses the 2-hour edge (its first part covered by dry steps, the rest not) needs a fitted rule too, not an assumption that the two
parts are independent. `research/t3.py`, `results/t3.json.gz`.

**Data: the live pipeline rerun at past times.** The live record of published radar forecasts (`record/radar/`, with the learned estimate at
every station every 5 minutes to 2 hours) began on 2026-12-12; one week is too little to fit and score. So `pipeline/nowcast.py --long` was
rerun as `backfill_record.py` does (section 17), with one change so that each run saw what it would have seen live: the learned estimate's
station-report inputs come from the archived reports (Iowa Environmental Mesonet, routine and special, present weather; 2,301 to 2,380
stations per run) instead of the current feed. The live estimate model was used; it was never trained on the 15th. Runs: every 2 hours,
at 05, 20, 35 and 50 minutes past the hour in turn, on the 8th and 22nd of May to November 2026 (development, 168 runs) and the 15th (held
out, 84 runs). All 252 succeeded.

**Rows.** For an issue at H:mm the hour H+1 to H+2 is wholly inside the radar part ("covered"); the hour H+2 to H+3 is covered to H+2:mm
("crossing", covered share 1/12, 1/3, 7/12 or 5/6). At each station of `config/stations.json` and each of these hours:

- Dry: every step inside the hour has the learned estimate's value below 0.5 at the station (the page's wet rule) and radar coverage. Only
  dry hours are scored, since a wet hour shows a state, not a chance.
- Inputs: the NBM 1-hour chance of 0.01 in or more, from the newest run started at least 95 minutes before the issue, at the grid point
  nearest the station. And the estimate's largest value inside the hour's steps at the station's pixel and within 2, 6 and 12 pixels (about 9,
  26 and 53 km), plus the largest within 12 pixels over all steps from now to the hour's end.
- Truth: 0.01 in or more measured in the hour (the routine report nearest the hour's end, as in section 25; trace counts as dry).

About 717,000 development rows and 359,000 held-out rows. In dry radar hours precipitation is rare: 1.0% of covered hours and 1.6% of
crossing hours measured 0.01 in or more.

**Fit.** Logistic regression on development dates only. The inputs are the logit of the NBM chance and the estimate's values, with separate
coefficients for covered and crossing hours; the crossing hour also has its covered share and that share times the NBM logit.
To separate calibration from the radar's information, a second fit uses the same terms without the radar values ("NBM recalibrated").
Scored once on the held-out dates. 95% intervals by resampling the 7 dates (2,000 resamples).

Brier score (lower is better):

| | Covered hour | Crossing hour |
|---|---|---|
| NBM 1-hour chance | 0.01230 | 0.01542 |
| Climatology (the development base rate) | 0.01001 | 0.01562 |
| NBM recalibrated | 0.00955 | 0.01392 |
| Fit (NBM and radar) | 0.00926 | 0.01352 |
| Fit - NBM | -0.00302 [-0.00385, -0.00217] | -0.00190 [-0.00236, -0.00140] |
| NBM recalibrated - NBM | -0.00274 [-0.00349, -0.00199] | -0.00150 [-0.00184, -0.00110] |
| Fit - NBM recalibrated | -0.00029 [-0.00040, -0.00016] | -0.00040 [-0.00060, -0.00023] |

By the crossing hour's covered share, fit minus NBM: 1/12 -0.0013 [-0.0018, -0.0010], 1/3 -0.0022 [-0.0028, -0.0016], 7/12 -0.0020
[-0.0025, -0.0014], 5/6 -0.0021 [-0.0029, -0.0013]. Fit minus recalibrated excludes zero at every share.

Reliability (stated chance band: rows, mean stated, observed frequency):

| Band | Covered, NBM | Covered, fit | Crossing, NBM | Crossing, fit |
|---|---|---|---|---|
| 0-9% | 162,165: 1.0%, 0.4% | 175,008: 0.7%, 0.7% | 162,163: 1.0%, 0.5% | 172,724: 0.8%, 0.8% |
| 10-19% | 9,836: 13.7%, 4.7% | 2,786: 14.1%, 15.7% | 10,207: 13.7%, 6.6% | 4,676: 14.0%, 16.1% |
| 20-29% | 3,638: 23.8%, 7.6% | 785: 23.7%, 19.1% | 4,019: 23.8%, 14.2% | 1,605: 24.3%, 23.6% |
| 30-39% | 1,641: 33.8%, 12.0% | 133: 33.4%, 28.6% | 1,807: 33.9%, 19.4% | 690: 34.3%, 34.6% |
| 40-49% | 762: 43.9%, 13.8% | 25: 42.9%, 12.0% | 920: 43.8%, 21.6% | 244: 44.3%, 39.8% |
| 50% or more | 698: 16.3% observed | 3: none observed | 947: 32.8% observed | 124: 51.6% observed |

At 50% (the map's threshold after the radar part, section 3 rule 3) the categorical scores mean little at a 1% base rate. NBM: CSI 0.048,
POD 0.063, FAR 0.84, bias 0.39 (covered); CSI 0.089, POD 0.109, FAR 0.67, bias 0.33 (crossing). The fit almost never reaches 50% in a
dry radar hour (covered: bias 0.002; crossing: CSI 0.022, POD 0.022, FAR 0.48, bias 0.04). FSS does not apply to station chances.

**Findings.**

- **T3 passes.** The fit beats the NBM 1-hour chance in covered hours (25% lower Brier score) and in the crossing hour (12%), with
  intervals excluding zero, and in the crossing hour at every covered share.
- **In a dry radar hour the NBM chance is poorly calibrated, and worse than climatology** in covered hours. It does not know that the radar
  shows no precipitation at or near the place: where it says 10 to 19%, 5% verified; where it says 50 to 59%, 16%. Most of the gain is
  this correction. Against the recalibrated NBM chance the radar's own picture adds a further 3% in both hours, intervals excluding zero.
- **The fit is reliable** from 0 to 40% in both hours, which is nearly every row. For consistency on the page: an hour whose steps are
  all dry shows a low chance (98% of covered rows under 10%), in agreement with its dry steps and the map.
- What it takes live: the NBM 1-hour chance, and the radar run's estimate frames (largest value at the place and within 9, 26 and 53 km,
  over the hour's steps and from now). Both are already in the radar run, so the compose job can apply the fit with 16 coefficients
  (`results/t3.json.gz`, `coef`).
- Limits:
  - May to November 2026 only. Winter is not in the data; the live record's 15ths (December 15 is in it) are the winter check as they
    come.
  - Only hours with radar coverage. Alaska, Hawaii and Puerto Rico have no radar part.
  - The reruns used archived station reports, which may differ in timing from the live feed. The live estimate model is newer than the
    dates (trained on other dates, never on the 15th), so the runs show what today's pipeline would have published, not what was published
    then.

## 35. T9: how often a wet radar step verifies; the radar part carried to 3 hours; the handover (2026-12-19)

Question (REDESIGN section 5, T9; section 3 rules 2, 3a and 4):
(a) how often a forecast wet radar step turns out wet at the place, by lead;
(b) whether the radar part carried from 2 to 3 hours beats the NBM there (ship rule);
(c) the jumps in drawn area at the handover.
`research/t9.py`, `results/t9.json.gz`, `results/t9_record.json.gz`.

**Data.**
- The live pipeline rerun at the 252 issue times of section 34 (every 2 hours on the 8th and 22nd of May to November 2026, development, and the
  15th, held out; archived station reports), with one change in the research harness only: the radar extrapolation and the learned
  estimate's frames go on to 180 minutes instead of 120. All 252 succeeded.
- For (a) also the live record of published radar forecasts, December 12 to 18 (about 2,000 runs, every 5 minutes; steps to 120 minutes),
  as a winter check.
- The wet rule is the page's: the learned estimate's value 0.5 or more.
- Truth:
  - for (a), the station's report (routine or special) nearest the step's valid time, within 10 minutes, reports precipitation;
  - for (b), 0.01 in or more measured in the hour;
  - for (c), the MRMS precipitation flag at the valid time.
- 95% intervals by resampling dates (2,000 resamples).

**(a) Verified rate of a wet step.** Share of forecast wet steps at a station whose report shows precipitation (about 7,000 wet steps per
lead on the held-out dates, 13,000 on development dates, 320,000 in the live record):

| Lead (min) | 0 | 30 | 60 | 90 | 120 | 150 | 180 |
|---|---|---|---|---|---|---|---|
| Development (May-Nov) | 65% | 62% | 58% | 55% | 52% | 49% | 47% |
| Held out (May-Nov) | 68% [65, 70] | 66% [62, 69] | 63% [57, 66] | 59% [53, 63] | 55% [48, 60] | 53% [45, 59] | 50% [40, 56] |
| Live record, Dec 12-18 | 69% | 68% | 64% | 61% | 59% | | |
| Dry step reported wet (held out) | 1.4% | 1.4% | 1.8% | 1.9% | 2.2% | 2.4% | 2.6% |

On the 15th of December alone the live rates fall faster (69% now, 54% at 120 minutes). Counting each held-out wet step at its lead's rate
(from development dates) instead of as certain lowers the Brier score of the wet steps by 0.169 [0.128, 0.221].

**(b) The radar part carried to 3 hours, at stations.** The hour H+3 to H+4 for an issue at H:mm (after the radar part; the carried steps
cover it to H+3:mm). 190,528 held-out station hours, 3.8% measured 0.01 in or more. Brier score: NBM 1-hour chance 0.02527; NBM recalibrated
(development dates) 0.02485; fit adding the carried steps (the estimate's largest value in them at the station and within about 9, 26 and
53 km, and their covered share) 0.02419.

- Fit - NBM: -0.00107 [-0.00149, -0.00064] (4% better).
- Recalibrated - NBM: -0.00042 [-0.00075, -0.00010].
- Fit - recalibrated: -0.00063 [-0.00119, -0.00027]. The carried radar itself adds skill past 2 hours.

The fit is reliable to 60%; above 80% it over-forecasts (95% stated, 77% verified; the NBM's own top band verifies 76%).

The hour drawn wet at the station:
- Handover A (below): CSI 0.321, POD 0.403, FAR 0.388, bias 0.66.
- Handover B: CSI 0.335, POD 0.460, FAR 0.449, bias 0.84.

**(c) Drawn area and jumps.** Frames every 5 minutes. To 120 minutes both draw the radar part. After it:

- A, the handover ends at 2 hours: the 50% chance area at once (chance blended in place between hours, section 3 rule 3).
- B, rule 3a as defined for this test: the union of the carried radar, drawn where its value is at least 0.5 + 0.5 w, and the chance area,
  drawn where the chance is at least 1 - 0.5 w, with w = (minutes - 120) / 60. The redesign says "faded"; this linear fade is my definition,
  not the owner's.
- R, for comparison: the carried radar alone (value 0.5 or more), the radar part extended to 3 hours.

Changed area between consecutive frames, as a share of the mean drawn area (summed over the 84 held-out and 168 development runs):

- In the radar part: median 7.9% per frame (5 to 120 minutes), 5.2% at 120.
- A: 107% from 120 to 125 minutes, so the drawn area is replaced in one step. It shrinks from 12.3 to 8.3 million pixels and is mostly
  elsewhere. After that, 3 to 4% per frame.
- B: 10% at 125, then 17 to 22% per frame to 180. The drawn area sinks to 6.8 million pixels at 150 minutes, where both thresholds are 0.75,
  and returns to 8.3 million at 180. Summed over 125 to 180 minutes B changes more area than A (2.06 against 1.49 mean areas).

Against the MRMS precipitation flag (all runs):

| | FSS 2.5 km | FSS 33 km | FSS 120 km | CSI | POD | FAR | Bias |
|---|---|---|---|---|---|---|---|
| A at 150 min | 0.391 | 0.539 | 0.657 | 0.243 | 0.295 | 0.422 | 0.51 |
| B at 150 min | 0.397 | 0.553 | 0.669 | 0.248 | 0.282 | 0.328 | 0.42 |
| R at 150 min | 0.484 | 0.641 | 0.758 | 0.319 | 0.422 | 0.432 | 0.74 |
| A (= B) at 180 min | 0.389 | 0.537 | 0.655 | 0.242 | 0.294 | 0.424 | 0.51 |
| R at 180 min | 0.450 | 0.599 | 0.719 | 0.291 | 0.387 | 0.461 | 0.72 |

Held out, R - A:
- At 150 minutes: FSS 33 km +0.082 [+0.016, +0.152], CSI +0.064 [+0.017, +0.101].
- At 180 minutes: FSS 33 km +0.042 [-0.028, +0.112], CSI +0.037 [-0.011, +0.075].

B - A at 150 minutes: FSS 33 km +0.015 [-0.007, +0.032] (no clear difference).

**Findings.**

- **(a) A wet step is not certain.**
  - In summer and fall about two thirds of forecast wet steps are confirmed by the station at the start, about half at 2 to 3 hours;
    winter is about the same (69% to 59%).
  - Counting a wet step at its lead's rate passes easily against counting it as certain, so rules 2 and 4 use the rates. The table above
    (development rates) is the one to use.
  - **Even "now" is confirmed only 65 to 69% of the time.** Station sensors miss some light precipitation, and radar sees some that
    evaporates before reaching the ground, so part of the gap is the truth's. But section 3 rule 2 counts "now" as certain for the day.
    That is the owner's decision; this result says about 70% is closer.
- **(b) The radar carried past 2 hours holds real skill.** At stations it beats the NBM 1-hour chance (4%) and the recalibrated chance
  (2.5%) for the hour after the radar part. On the grid the carried radar alone beats the 50% chance area clearly at 150 minutes, and by a
  similar but unclear margin at 180 minutes. The 50% chance area draws only half the area of observed precipitation (bias 0.51).
- **(c) Neither handover is smooth.**
  - A replaces the drawn area in one step at 2 hours (107% against 5 to 8% per frame in the radar part).
  - B, the linear fade tested here, spreads the change but makes it larger in total. Its drawn area sinks in the middle, and it scores no
    better than A on the grid.
  - So rule 3a as specified ("faded") does not pass as tested. The decision on the handover is the owner's (REDESIGN section 8).

### 35a. Decision D, option 1: the carried radar in the chances after 2 hours (2026-12-19)

The owner asked for option 1 of decision D (REDESIGN section 8) to be tested. The radar part ends at 2 hours as states. The radar carried
past it enters the chances of the hours 2 to 3 and 3 to 4 hours after the issue, and every frame after 120 minutes draws where the blended
hour chance is 50% or more (section 3 rule 3). The map and the hour then still read one chance. `research/t9b.py`, `results/t9b.json.gz`,
`results/t9b_fit.json.gz`.

- Hour chance: logistic regression per hour, fitted on the development dates' station rows from section 35 (about 380,000 station hours
  per hour, 3.8% measured 0.01 in or more). The inputs are the logit of the NBM 1-hour chance, the learned estimate's largest value over the
  hour's carried steps and over its radar-part steps (at the pixel and within 2, 6 and 12 pixels), the shares of the hour they cover, and
  the carried share times the NBM logit. The hour after that is the NBM chance alone.
- The fit is applied at every pixel with the same inputs, so a station's hour and the map at the station agree.
- Held out: the 84 runs of the 15th, rerun as in section 35. All succeeded.

Drawn area (millions of pixels, summed over the runs) and the changed share between consecutive frames:

| | Area at 120 min | Area at 125 | Area at 180 | Jump 120 to 125 | Per frame, 130 to 240 |
|---|---|---|---|---|---|
| Option 1 (C) | 4.15 | 2.14 | 2.06 | 81% | 4 to 5% |
| A, the NBM's 50% area | 4.15 | 2.90 | 2.86 | 103% | 3.5 to 4% |
| R, the carried radar (to 180) | 4.15 | 4.13 | 3.89 | 5% | 4 to 5% |

Against the MRMS precipitation flag:

| | FSS 2.5 km | FSS 33 km | FSS 120 km | CSI | POD | FAR | Bias |
|---|---|---|---|---|---|---|---|
| C at 150 min | 0.411 | 0.562 | 0.673 | 0.259 | 0.284 | 0.257 | 0.38 |
| A at 150 min | 0.422 | 0.567 | 0.682 | 0.267 | 0.323 | 0.394 | 0.53 |
| R at 150 min | 0.496 | 0.648 | 0.762 | 0.330 | 0.433 | 0.419 | 0.75 |
| C at 180 min | 0.402 | 0.550 | 0.663 | 0.252 | 0.278 | 0.274 | 0.38 |
| A at 180 min | 0.419 | 0.565 | 0.680 | 0.265 | 0.320 | 0.395 | 0.53 |
| R at 180 min | 0.463 | 0.605 | 0.723 | 0.301 | 0.399 | 0.449 | 0.72 |

Differences, held out:
- C - A: FSS 33 km -0.004 [-0.048, +0.024] at 150 minutes and -0.014 [-0.047, +0.009] at 180; no clear difference.
- C - R: FSS 33 km -0.086 [-0.159, -0.031] at 150 minutes and -0.055 [-0.130, +0.001] at 180; CSI -0.071 [-0.105, -0.039] and -0.050
  [-0.085, -0.015].

**Findings.**

- **Option 1 does not remove the jump.** It replaces 81% of the drawn area in one frame at 2 hours, against 103% for A. It draws no better
  than A on the grid, and it draws even less area: half the radar part's area, a bias of 0.38.
- **The cause is the 50% rule itself, not the source of the chance.** A chance of measurable precipitation in an hour that is calibrated
  reaches 50% over a much smaller area than the area where precipitation is falling: about half of the radar part's drawn area, and half
  the observed area. Any map that draws a calibrated chance at 50% therefore loses about half its drawn precipitation at the handover. A
  better chance (C is better calibrated at stations, section 35) makes this no smaller.
- **The carried radar drawn as states (R) joins smoothly** (5% per frame, the same as inside the radar part). It also draws clearly better
  than either chance map at 150 minutes, and better at 180 by a margin whose interval reaches zero on FSS (CSI excludes zero).
- So the handover can be smooth only where the map keeps drawing states. The choice is the owner's (REDESIGN section 8, decision D).

### 35b. The crossover: the radar part carried to 5 hours against the NBM's 50% area, and mixes (2026-12-19)

The owner's question after the picture of the 3-hour switch: if the map switches to the NBM at 3 hours, the NBM should be the more
accurate map there; is it? `research/t9c.py` reruns every issue time of t3.py (168 development runs, 84 held out) with the radar
extrapolation and the learned estimate's frames carried to 300 minutes in the harness. Every 30 minutes from 120 to 300 it scores R (the
carried radar part, value 0.5 or more), N (the NBM 1-hour chance blended between hour midpoints, 0.5 or more, t9.py's A) and the mixes
Mw = w x value + (1 - w) x chance at 0.5 or more for w = 0.25, 0.5 and 0.75. Truths: the MRMS precipitation flag (FSS, CSI, POD, FAR,
bias on the regional grid) and, independent of the radar, the station reports within 10 minutes of the valid time (CSI). All 252 runs
succeeded (two failed once without output and succeeded on rerun). Results: `research/results/t9c.json.gz`.

FSS at 33 km (13 pixels) and frequency bias against the MRMS flag, held out:

| Lead | R | N | M0.25 | M0.5 | M0.75 | R bias | N bias | M0.5 bias |
|---|---|---|---|---|---|---|---|---|
| 2 h | 0.694 | 0.567 | 0.613 | 0.669 | 0.690 | 0.77 | 0.53 | 0.56 |
| 2.5 h | 0.648 | 0.567 | 0.602 | 0.643 | 0.651 | 0.75 | 0.53 | 0.53 |
| 3 h | 0.605 | 0.565 | 0.592 | 0.619 | 0.616 | 0.72 | 0.53 | 0.51 |
| 3.5 h | 0.565 | 0.560 | 0.581 | 0.597 | 0.582 | 0.70 | 0.53 | 0.49 |
| 4 h | 0.536 | 0.560 | 0.575 | 0.582 | 0.559 | 0.68 | 0.53 | 0.47 |
| 4.5 h | 0.505 | 0.556 | 0.565 | 0.566 | 0.533 | 0.66 | 0.52 | 0.45 |
| 5 h | 0.473 | 0.556 | 0.559 | 0.547 | 0.504 | 0.64 | 0.52 | 0.43 |

Differences with 95% intervals over dates, held out:
- R - N, FSS 33 km: +0.082 [+0.016, +0.152] at 2.5 h; +0.042 [-0.028, +0.112] at 3 h; +0.008 [-0.066, +0.076] at 3.5 h; -0.022
  [-0.094, +0.045] at 4 h; -0.049 [-0.123, +0.019] at 4.5 h; -0.081 [-0.155, -0.013] at 5 h. Station CSI: +0.032 [+0.020, +0.049] at
  3 h; -0.026 [-0.037, -0.004] at 4.5 h; -0.061 [-0.074, -0.025] at 5 h.
- Development, R - N, FSS 33 km: interval above zero to 3.5 h (+0.038 [+0.010, +0.065]), +0.003 [-0.025, +0.028] at 4 h, below zero
  from 4.5 h (-0.029 [-0.058, -0.003]).
- The best mix on development dates by FSS 33 km: w = 0.75 at 3 and 3.5 h, 0.5 at 4 h, 0.25 at 4.5 h, the NBM alone (or 0.25, within
  0.004) at 5 h. On held-out dates: M0.75 - R at 3 h +0.010 [-0.014, +0.028]; M0.75 - R at 3.5 h +0.017 [-0.005, +0.034], station CSI
  +0.011 [+0.002, +0.015]; M0.5 - N at 3.5 h +0.037 [+0.011, +0.053], M0.5 - R station CSI +0.017 [+0.007, +0.026], M0.5 - N station
  CSI +0.026 [+0.012, +0.035]; M0.5 at 4 h: - R +0.045 [-0.011, +0.096], - N +0.023 [-0.006, +0.038]; M0.25 - N at 4.5 h +0.009
  [-0.002, +0.016].

**Findings.**

- **The NBM is not the better map at 3 hours.** The radar part is still ahead there (clearly at stations, by a margin whose interval
  reaches zero on the grid). The two are even from about 3.5 to 4 hours, and the NBM is clearly ahead at 5 hours. The crossover is near
  4 hours on both sets of dates.
- **A mix whose weight moves from the radar part to the NBM between 3 and 5 hours draws at least as well as the better of the two at
  every lead, and better than both near the crossover** (at 3.5 hours by station CSI against both, with intervals that exclude zero; on
  the grid the gains are 0.01 to 0.05 and not all intervals exclude zero). The weights read from development dates fall in a near-linear
  ramp: 1 at 2.5 hours, 0.75 at 3 to 3.5, 0.5 at 4, 0.25 at 4.5, 0 at 5.
- **The mix as tested shrinks the drawn area.** Averaging two fields that disagree and drawing at 0.5 draws less than either: a bias of
  0.47 at 4 hours against 0.68 for the radar part and 0.53 for the NBM. On the map this would show as the area thinning through the
  transition (the dip of t9.py's B). The tool for this is already in the pipeline: probability matching to the member with the larger
  weight, which keeps the mix's pattern and the area of that member (pipeline/longrange.py, section 4). The mix with probability matching,
  with the development weights frozen, is the next test: FSS, CSI, POD, FAR and bias on held-out dates, and the jumps between frames.
- Every map here draws too little area (bias 0.43 to 0.77 against the MRMS flag). The radar part loses area with lead because its values
  smooth out; the NBM's 50% area is about half the observed area at every lead (section 35a).

### 35c. The matched mix from the radar part to the NBM, 2.5 to 5 hours (2026-12-19)

`research/t9d.py`, held out only (the 84 runs of the 15th, rerun with the frames carried to 300 minutes as in section 35b; all succeeded,
one on a second try). Every choice was fixed before the run: the weight on the radar part follows the ramp read from section 35b's
development dates (1 to 150 minutes, 0.75 at 180 and 210, 0.5 at 240, 0.25 at 270, 0 from 300; linear between, every 5 minutes); the
mix is w x value + (1 - w) x chance; P2, the candidate, is the mix probability matched over the covered area to the weighted quantiles
of the two members (w x sorted value + (1 - w) x sorted chance), drawn at 0.5. Compared on the same runs: P1, matched to the member with
the larger weight (the method of pipeline/longrange.py); U, the mix unmatched; S, decision D's plan (the radar part to 180 minutes, then
the NBM's 50% area); R and N alone. Results: `research/results/t9d.json.gz`.

Largest change in drawn area between consecutive frames after 120 minutes (share of the mean drawn area, summed over all runs): P2 9%
(at 245 minutes), U 9%, P1 36% (at 245, where its matching target changes member), S 109% (at 185). Inside the radar part it is about 4
to 5% per frame. P2's drawn area falls steadily from the radar part's to the NBM's: 4.15, 3.60, 3.18, 2.79 million pixels at 120, 180,
240, 300 minutes, against S's 4.15, 3.89, then 2.84 one frame after 180.

Held out, against the MRMS flag (FSS at 33 km, CSI, bias) and the station reports (CSI):

| Lead | P2 FSS | S FSS | P2 CSI | S CSI | P2 bias | S bias | P2 station CSI | S station CSI |
|---|---|---|---|---|---|---|---|---|
| 3 h | 0.631 | 0.607 | 0.316 | 0.302 | 0.67 | 0.72 | 0.341 | 0.327 |
| 3.5 h | 0.598 | 0.559 | 0.295 | 0.261 | 0.66 | 0.53 | 0.331 | 0.305 |
| 4 h | 0.618 | 0.559 | 0.304 | 0.260 | 0.59 | 0.52 | 0.336 | 0.295 |
| 4.5 h | 0.593 | 0.555 | 0.284 | 0.258 | 0.55 | 0.52 | 0.325 | 0.294 |

At 2.5 hours and before, and at 5 hours and after, P2 is S (the weight is 1 or 0).

P2 - S with 95% intervals over dates: FSS 33 km +0.024 [+0.008, +0.043] at 3 h, +0.039 [-0.012, +0.091] at 3.5 h, +0.059 [+0.040,
+0.087] at 4 h, +0.038 [+0.029, +0.053] at 4.5 h; station CSI +0.014 [+0.005, +0.019], +0.028 [+0.013, +0.038], +0.043 [+0.032,
+0.053], +0.031 [+0.025, +0.038]. P2 is also above R and N at 3 to 4.5 h on station CSI with intervals that exclude zero (P2 - N on the
grid at 3.5 h: +0.039 [-0.012, +0.091]). P2 - P1: -0.007 [-0.015, -0.002] (FSS) at 3 h, -0.006 at 3.5 h, -0.009 [-0.027, +0.006] at
4 h, +0.010 [+0.002, +0.023] at 4.5 h. P2 - U: +0.014 to +0.036, all intervals above zero.

**Findings.**

- **The matched mix passes the ship rule against decision D's plan.** It draws better at every lead from 3 to 4.5 hours (station CSI
  with every interval above zero; on the grid every interval above zero except at 3.5 hours), and it is the same map before and after.
- **It removes the jump.** The largest change between frames is 9%, close to the 4 to 5% of the radar part, against 109% at 185 minutes
  for the plan. The drawn area moves steadily from the radar part's to the NBM's.
- **The pipeline's own matching (P1) is not the method for this.** It draws slightly better at 3 to 4 hours (FSS 0.006 to 0.009) because
  it keeps the radar part's larger area longer, then loses a third of the drawn area in one frame when the weight crosses 0.5.
- **Before it can be built:** the chance of each hour from 3 to 5 hours that the page shows must come from the same mix, so that the map
  and the hour never disagree (`docs/CONSISTENCY.md`); the radar part runs to 5 hours (36 frames beyond 2 hours per run instead of 12),
  which has to be measured against the run-time target (section 31); and the ramp is the development ramp of section 35b, which this test
  confirmed and did not change.

### 35d. A quick range rule: keep the last state inside a band of weights (2026-12-19)

`research/t9e.py`, held out only (84 runs; all succeeded, one on a second try). Fixed before the run: at each frame the range at each
pixel lies between P2 (section 35c) at weight w + d and at w - d, with d = min(0.25, w, 1 - w); a pixel is drawn wet where the whole range
is 0.5 or more, dry where the whole range is below, and otherwise keeps its state of the frame before (H). Compared with P2 and S on the
same runs. Results: `research/results/t9e.json.gz`. (P2 and S here are from new reruns of the same issue times; their scores differ from
section 35c's by at most 0.002 in FSS.)

| Lead | H FSS 33 km | P2 | S | H station CSI | P2 | S |
|---|---|---|---|---|---|---|
| 3 h | 0.613 | 0.630 | 0.605 | 0.332 | 0.341 | 0.327 |
| 3.5 h | 0.583 | 0.597 | 0.560 | 0.328 | 0.331 | 0.304 |
| 4 h | 0.579 | 0.618 | 0.560 | 0.314 | 0.336 | 0.294 |
| 4.5 h | 0.594 | 0.594 | 0.556 | 0.319 | 0.324 | 0.293 |

H - P2, FSS 33 km: -0.016 [-0.031, -0.005] at 3 h, -0.014 [-0.029, -0.004] at 3.5 h, -0.039 [-0.069, -0.022] at 4 h, +0.000 [-0.008,
+0.008] at 4.5 h. Largest change between frames after 120 minutes: H 14% (at 275 minutes), P2 9%, S 109%; median change per frame from
125 to 330 minutes: H 4.1%, P2 5.5%, S 3.7%.

**Findings.** H fails: it is less accurate than P2 from 3 to 4 hours and its largest change is larger. Keeping a state only because it was
drawn a frame before lets the map drift away from both sources, and when the range narrows to the NBM near 5 hours the held pixels change
together. The idea of a range is not tested by this one rule; `docs/TRANSITION.md` sets out the candidate design for the full search.

### 35e. The transition search: 300 rules on development dates, one rule held out (2026-12-20)

`research/t9f.py` (fields), `research/t9g.py` (search), design in `docs/TRANSITION.md`. Accuracy is a pass mark (better than S at 3, 3.5,
4 and 4.5 hours, and within the tolerance of P2 in `docs/TRANSITION.md` section 3); smoothness ranks the rules that pass: largest change
between frames, then flicker, then median change. Accuracy is pooled over the frames within 15 minutes of each lead, with MRMS truth at
every frame from 150 to 300 minutes; FSS on 7 km and 21 km windows (full resolution), station CSI from archived reports. Changes are the
share of drawn area that changes from one frame to the next, pooled over runs; "p95 run" is the 95th percentile over runs of each run's
largest change; flicker is the share of pixels that change at least once and change two or more times within 60 minutes.

**Stage 1** (20 rainy development runs, half resolution, 301 rules): 189 pass. Results: `research/results/t9g_stage1.json.gz`. The list
for stage 2 (13 rules) was fixed from these before any stage 2 run.

**Stage 2** (all 168 development runs, full resolution; every run succeeded). Results: `research/results/t9g_stage2.json.gz`. 10 of 15
pass. A3 50 ranks first: largest change 6.9% (P2 9.8%, S 114%), p95 run 26.8% (P2 31.4%), flicker 10.7% (P2 16.5%), median change 4.9%
(P2 6.1%). C 15 has the lowest p95 run (22.8%). A3 50 was fixed as the one rule for the held-out check (commit 2fe9919).

**Held-out check** (84 runs on the 15th, May to November 2026; every run succeeded). Results: `research/results/t9g_held.json.gz`.

| | Largest change | p95 run | Flicker | Median change | FSS 7 km 3 / 3.5 / 4 / 4.5 h | Station CSI 3 / 3.5 / 4 / 4.5 h |
|---|---|---|---|---|---|---|
| A3 50 | 6.5% (245 min) | 31.6% | 11.6% | 5.0% | 0.621 / 0.611 / 0.615 / 0.593 | 0.336 / 0.338 / 0.335 / 0.321 |
| P2 | 9.2% (235 min) | 33.6% | 17.6% | 5.8% | 0.625 / 0.606 / 0.615 / 0.594 | 0.338 / 0.335 / 0.335 / 0.323 |
| S | 109% (185 min) | 189% | 24.2% | 3.7% | 0.596 / 0.563 / 0.562 / 0.559 | 0.321 / 0.304 / 0.298 / 0.297 |
| Live map | 39% (165 min) | 162% | 38.5% | 6.0% | 0.375 / 0.348 / 0.344 / 0.338 | 0.197 / 0.176 / 0.177 / 0.167 |

A3 50 - S, 95% intervals over dates: FSS 7 km +0.025 [+0.009, +0.040], +0.048 [+0.010, +0.092], +0.054 [+0.036, +0.078], +0.033
[+0.025, +0.046]; station CSI +0.015 [+0.007, +0.021], +0.034 [+0.020, +0.046], +0.038 [+0.024, +0.053], +0.024 [+0.016, +0.034].
A3 50 - P2: FSS 7 km -0.005 [-0.008, -0.002], +0.006 [-0.002, +0.012], -0.000 [-0.005, +0.004], -0.001 [-0.004, +0.001]; station CSI
-0.003 [-0.004, -0.002], +0.003 [+0.001, +0.005], +0.001 [-0.002, +0.003], -0.002 [-0.006, +0.000]. All shortfalls are inside the
tolerance. Bias at 3 / 3.5 / 4 / 4.5 h: A3 50 0.67 / 0.63 / 0.58 / 0.54, P2 0.67 / 0.65 / 0.60 / 0.56, S 0.65 / 0.54 / 0.53 / 0.53,
live map 2.83 / 3.04 / 3.05 / 3.07. Station CSI for rain in the hours H+3 to H+4 and H+4 to H+5 (the hour readout): A3 50 0.321 / 0.330,
P2 0.320 / 0.327, S 0.332 / 0.331.

**Findings.**
- A3 50 passes on held-out data: better than S at every lead with intervals that exclude zero, within the tolerance of P2, and smoother
  than P2 (largest change 6.5% against 9.2%, flicker 11.6% against 17.6%). The difference in p95 run is small (31.6% against 33.6%).
- Most of the reduction in the largest change from S comes from P2 itself; A3 50 adds a smaller further reduction.
- Both mixes draw too little area by 4 hours (bias 0.54 to 0.60), and so does S. This is a separate open problem.
- For rain in the first hour of the transition, S scores higher at stations (0.332 against 0.321) on held-out dates as on development
  dates (0.298 against 0.290). The hour readout is computed from the same frames, so this needs its own look before the readout is built.
- The live map (reflectivity of 10 dBZ or more; after 2 hours the HRRR blend at whole hours moved along the flow) draws about three times
  the observed area on held-out dates (twice on development dates) and scores far below every rule; much of this is its definition of a
  drawn pixel, which differs from the states the redesign draws. Its largest change is at 165 minutes, toward the first HRRR hour.
- Run time at issue is not measured: the radar part to 5 hours and the NBM fields are not in the pipeline.

## 36. T3 refit: the chance in a dry hour of the drawn radar part, to 5 hours (2026-12-20)

Question (REDESIGN section 5, T3, refit before step 5): since the radar run draws A3 50 from 125 to 330 minutes (section 35e,
`pipeline/transition.py`), an hour at a place up to 330 minutes after the issue shows "Rain" if any drawn step at the place is wet (value 0.5
or more), and otherwise a chance (section 3 rule 2, with the consistency rule; this assumes the map draws the blend to 5 hours, which replaces
rule 3a's 3-hour radar part in decision D's rewrite). The crossing hour at the 2-hour edge (section 34) no longer exists: every step to 330
minutes is drawn. Does a fitted chance beat the NBM 1-hour chance in the dry hours H+2 to H+5? And how often does a wet drawn step turn out
wet, by lead? `research/t3b.py`, `results/t3b.json.gz`. No new runs: the stored T9 fields and station samples (sections 35, 35e) and the
hourly amounts of section 34; A3 50 is computed with the live code.

**Rows.** Each station and each hour H+2 to H+5 after an issue at H:mm whose steps all lie within 330 minutes (H+5 only for issues at :35 and
:50), drawn dry at every step and covered. Inputs: the logit of the NBM 1-hour chance; the largest drawn value over the hour's steps at the
station and within 2, 6 and 12 pixels; the largest within 12 pixels from H+1 to the hour's end. Truth: 0.01 in or more measured in the hour.
Logistic regression with separate coefficients per hour, fitted on the development dates (1,269,620 rows); "recalibrated" is the NBM chance's
logit alone per hour. Scored once on the held-out dates (635,997 rows); 95% intervals by resampling the 7 dates.

| Brier score, held out | H+2 | H+3 | H+4 | H+5 |
|---|---|---|---|---|
| Rows | 179,210 | 181,452 | 182,700 | 92,635 |
| Base rate | 1.50% | 1.83% | 1.96% | 2.00% |
| NBM 1-hour chance | 0.01438 | 0.01642 | 0.01730 | 0.01769 |
| Climatology | 0.01474 | 0.01801 | 0.01923 | 0.01964 |
| NBM recalibrated | 0.01304 | 0.01551 | 0.01665 | 0.01707 |
| Fit | 0.01274 | 0.01526 | 0.01645 | 0.01699 |
| Fit - NBM | -0.00164 [-0.00207, -0.00115] | -0.00116 [-0.00150, -0.00081] | -0.00084 [-0.00110, -0.00057] | -0.00070 [-0.00091, -0.00045] |
| Fit - recalibrated | -0.00030 [-0.00045, -0.00018] | -0.00024 [-0.00038, -0.00015] | -0.00019 [-0.00032, -0.00009] | -0.00008 [-0.00017, -0.00001] |

Reliability, H+3 (band: rows, mean stated, observed): fit 0-9% 173,419: 0.9%, 0.9%; 10-19% 4,562: 14.1%, 15.7%; 20-29% 1,871: 24.4%, 26.4%;
30-39% 922: 34.4%, 32.5%; 40-49% 419: 44.6%, 45.1%. NBM 10-19% 10,351: 13.7%, 7.3%; 30-39% 1,993: 34.0%, 22.3%; 50-59% 506: 54.0%, 42.5%.
The other hours are alike (`results/t3b.json.gz`). At 50% the fit almost never fires in a dry hour (bias 0.001 to 0.08); the NBM's CSI there
is 0.01 to 0.10.

**Verified rate of a wet drawn step** (station reports within 10 minutes; wet steps, share reported wet; share reported wet where drawn dry):

| Lead | 125 | 150 | 180 | 210 | 240 | 270 | 300 |
|---|---|---|---|---|---|---|---|
| Development | 52% (12,291) | 49% | 50% | 52% | 56% | 58% | 58% (6,428) |
| Held out | 55% (6,387) | 53% | 53% | 57% | 61% | 65% | 65% (3,354) |
| Drawn dry, held out | 2.3% | 2.4% | 2.7% | 2.8% | 2.8% | 3.0% | 3.2% |

**Findings.**
- **The refit passes in every hour**: better than the NBM chance (11% lower Brier score at H+2, 4% at H+5) and than the recalibrated NBM
  chance, with intervals excluding zero (at H+5 the radar's added value is small: -0.00008 [-0.00017, -0.00001]). It replaces section 34's
  crossing-hour fit; section 34's covered-hour fit (H+1) stands, since the drawn steps before 150 minutes are unchanged.
- **Consistent with the map**: a dry hour's chance is under 50% (all but a handful of rows), so the map is dry at the place exactly when the
  hour shows a chance, and wet exactly when it shows "Rain".
- **A wet drawn step's verified rate rises after 3 hours** (53% at 3 hours to 65% at 5 hours, held out): the blend draws a smaller area
  as the NBM's weight grows (bias 0.54 to 0.60, section 35e), so what it draws is drawn more surely. These rates replace "about half at 3
  hours" for rule 2 and the day chance (rule 4, T10) from 125 to 300 minutes; from 300 minutes the drawn value is the NBM chance itself.
- Limits as section 34: May to November 2026, radar-covered hours only, archived station reports.
- What it takes live: the 28 coefficients (`results/t3b.json.gz`, `coef`) and the drawn frames already written by the radar run.

## 37. T10: the rest-of-today chance with the radar hours (2026-12-20)

Question (REDESIGN section 5, T10; section 3 rule 4): the page's chance for the rest of today is RESEARCH 25's NBM day chance, never below
the day's highest hourly chance. Does a chance that adds the radar hours (to 5 hours, drawn as A3 50) beat it on held-out dates?
`research/t10.py`, `results/t10.json.gz`.

**Data.** The issue times of sections 34 to 36 (stored runs; no reruns). Window: from the issue to 06 UTC (RESEARCH 25's day). Baseline at
each issue: the NBM run the live timeline holds then (the 00, 06, 12 and 18 UTC runs, published 3 hours after they start; 105 runs fetched,
1-, 6- and 12-hour chances at the stations), through `popPeriod` of `worker/timeline.js` and the highest hourly chance. Issues whose window
rounds to no NBM period (04:35, window under 2 hours) are left out (21 runs). Truth: 0.01 in or more in any hour of the window.
Radar hours: the rest of the issue's hour, and H+1 to H+5 inside the window and within 330 minutes; an hour drawn wet counts at the share
of wet-drawn hours measured wet on development dates (H+1 45%, H+2 42%, H+3 41%, H+4 45%, H+5 51%), a dry one at its fitted chance
(sections 34 and 36). R = 1 - the product of (1 - p) over the radar hours.

Candidates (fitted on development dates, 334,665 rows; scored on 167,083 held-out rows, base rate 15.9%), each kept at or above the highest
hour in the window:
- fit: logistic regression on logit(baseline), logit(R), wet now, wet in the rest of the issue's hour, the share of the window the radar
  hours cover, and that share times logit(baseline);
- max: the larger of the baseline and R (rule 4's fallback);
- now100: fit, but 100% when the step at 0 minutes is drawn wet (rule 2's "now counts as certain").

| Held out, Brier | All | Wet now (8,141 rows, 78% verified) | Radar covers half or more | Under half |
|---|---|---|---|---|
| Baseline (NBM day chance) | 0.07265 | 0.19436 | 0.06287 | 0.07814 |
| Fit | 0.06822 | 0.16790 | 0.05474 | 0.07578 |
| Max | 0.07256 | 0.17050 | 0.06346 | 0.07766 |
| Now100 | 0.07074 | 0.21975 | 0.05793 | 0.07793 |

Fit - baseline: -0.00442 [-0.00602, -0.00280] overall; -0.0264 [-0.0370, -0.0206] when wet now; -0.0081 [-0.0110, -0.0052] when the radar
covers half or more of the window; -0.0024 [-0.0035, -0.0012] under half. Max - baseline: -0.00007 [-0.00113, +0.00098]. Now100 - baseline:
-0.00191 [-0.00392, +0.00028].

Reliability (band: rows, mean stated, observed): baseline 80-89% 4,092: 84.9%, 76.1%; 90-100% 5,091: 95.5%, 84.1%. Fit 40-49% 7,056: 44.7%,
47.4%; 80-89% 3,644: 85.1%, 80.6%; 90-100% 5,676: 95.4%, 86.0%; 0-9% 106,581: 2.7%, 1.1% (the floor at the highest hour lifts the lowest band).

**Findings.**
- **T10 passes**: the fit beats the NBM day chance by 6% overall, with the interval excluding zero, and most where the radar matters
  (14% when wet now, 13% when the radar hours cover half the window or more).
- **Rule 4's fallback, the larger of the two, does not beat the baseline** (interval includes zero): the radar hours add value only when
  combined by a fit.
- **"Now counts as certain" fails on this data**: when the step at 0 minutes is drawn wet, 78% of those rests of the day measured 0.01 in or
  more (the drawn "now" is the learned estimate, 65 to 69% verified at the step, section 35). Setting the day to 100% then scores worse than
  the NBM day chance alone (0.220 against 0.194). This contradicts rule 2's sentence "while precipitation is falling now, the rest of today
  is 100%"; raised with the owner (not changed here).
- What it takes live: the 7 coefficients (`results/t10.json.gz`, `coef`), the wet-hour rates, and the hourly chances of sections 34 and 36.
- Limits: May to November 2026; radar-covered stations; the window is RESEARCH 25's UTC day, not each place's local day.

## 38. T4: the amount in a wet drawn hour, the radar's rate against the NBM amount (2026-12-20)

Question (REDESIGN section 5, T4; section 3 rule 5): an hour the map draws wet at a place (to 5 hours) shows an amount. Is the radar's rate
carried along the radar forecast better than the NBM 1-hour amount (the fallback)? `research/t4.py`, `results/t4.json.gz`.

**Data.** The issues of sections 34 to 37. Per issue: MRMS PrecipRate nearest the issue scan (4 x 4 mean onto the working grid), carried
along the radar forecast's trajectories with its blur and probability matching (the motion rebuilt from the issue scan and the one 10 minutes
earlier, as `pipeline/nowcast.py`); the NBM 1-hour amount from the run the timeline holds then (105 runs); the hour drawn wet at the station
(stored steps, A3 50); truth: the hour's measured amount. Candidates, each at least 0.01 in: nbm (the NBM hour), radar (the carried rate over
the hour's wet steps), mix (per wet step, A3 50's weight on the radar step and the rest on the NBM hour / 12). Fixed before any score; no
fitting. Held out: 41,537 wet-drawn hours with a measurement (mean measured 0.041 in); development 81,349.

| Held out | MAE (in), nbm | radar | mix | radar - nbm | Ratio of totals nbm / radar / mix | CSI at 0.10 in, nbm / radar | CSI at 0.25 in, nbm / radar |
|---|---|---|---|---|---|---|---|
| All | 0.0487 | 0.0829 | 0.0734 | +0.0342 [+0.0219, +0.0551] | 1.13 / 2.21 / 2.01 | 0.215 / 0.230 | 0.064 / 0.114 |
| H+1 | 0.0497 | 0.0683 | 0.0683 | +0.0186 [+0.0111, +0.0313] | 0.98 / 1.94 / 1.94 | 0.219 / 0.329 | 0.085 / 0.215 |
| H+2 | 0.0451 | 0.0818 | 0.0809 | +0.0365 [+0.0223, +0.0599] | 1.14 / 2.48 / 2.45 | 0.207 / 0.241 | 0.047 / 0.119 |
| H+3 | 0.0437 | 0.0919 | 0.0793 | +0.0483 [+0.0308, +0.0788] | 1.20 / 2.72 / 2.36 | 0.221 / 0.191 | 0.074 / 0.070 |
| H+4 | 0.0532 | 0.0988 | 0.0696 | +0.0451 [+0.0284, +0.0775] | 1.23 / 2.28 / 1.66 | 0.208 / 0.169 | 0.037 / 0.054 |
| H+5 | 0.0617 | 0.0773 | 0.0578 | +0.0156 [+0.0085, +0.0272] | 1.23 / 1.19 / 1.11 | 0.224 / 0.141 | 0.079 / 0.058 |

Mix - nbm at H+5: -0.0040 [-0.0098, -0.0019]; at every other hour above zero. Development dates agree in sign at every hour.

**Findings.**
- **T4 fails**: the carried radar rate's amount has a larger error than the NBM amount at every hour, intervals above zero. Rule 5's fallback
  applies: a wet hour carries the NBM hour's amount spread over its wet steps, at least 0.01 in.
- **The reason is the size, not the place**: the radar amounts total about twice what the gauges measured (ratio 1.9 to 2.7), while in the
  first two hours they find the heavier hours better than the NBM (CSI at 0.25 in 0.215 against 0.085 at H+1). A radar amount scaled down
  by a factor fitted on the development dates might beat the NBM there; that is a new candidate, not tested here, and since the held-out
  scores above have been seen, it would need its own held-out check, which the owner decides.
- The mix wins only at H+5, where it is almost the NBM.
- Limits: May to November 2026; hourly METAR amounts (gauges can under-catch in wind); stations with radar coverage.

## 39. T5: cloud cover now and to 2 hours, the satellite against the NBM (2026-12-20)

Question (REDESIGN section 5, T5; section 2's cloud cover column): is the satellite's cloud picture, converted to cover, and its
extrapolation better than the NBM's cloud cover now, at 1 hour and at 2 hours? `research/t5.py`, `results/t5.json.gz`.

**Data.** Issues every 2 hours (00 to 22 UTC) on the 8th and 22nd (development) and the 15th (held out), May to November 2026: 249 of 252
(three had no GOES-East scan near the time: one held out, two development). Per issue: the map's cloud image as `pipeline/satellite.py`
builds it (GOES-East CONUS and GOES-West PACUS) on the 975 px national grid from the scans nearest the issue and 20 minutes before, and
`pipeline/satfcst.py`'s extrapolation (the live setting) at 60 and 120 minutes; at each of the 2,426 stations the mean opacity in a disc of
radius 0, 1, 3 or 6 pixels (about 0 to 44 km). The NBM total cloud cover from the hourly run started 1 hour before the issue (forecast hours
1 to 3). Truth: URMA total cloud cover at the valid time, and the METAR sky cover (highest layer: clear 0, few 19, scattered 44, broken
75, overcast 100; ceilometers see only to 12,000 ft).

**Conversion (development only).** An isotonic fit of URMA cover on the mean opacity at the issue time, the radius chosen by 2-fold (by
date) development error: 20.8, 19.6, 18.5, 17.9 points for radii 0, 1, 3, 6; radius 6 (the widest tried) kept. The fitted curve is flat:
an opacity of 0.5 is 40% cover, full opacity only 71%.

| Held out | MAE (points), satellite | NBM | satellite - NBM | Bias satellite / NBM | Same NWS sky class, satellite / NBM | Difference |
|---|---|---|---|---|---|---|
| URMA, now | 16.6 | 15.0 | +1.6 [+0.7, +2.5] | -1.6 / 0.0 | 0.499 / 0.509 | -0.010 [-0.028, +0.005] |
| URMA, 1 hour | 17.3 | 15.5 | +1.8 [+0.9, +2.8] | -1.2 / 0.0 | 0.483 / 0.500 | -0.018 [-0.036, -0.002] |
| URMA, 2 hours | 18.5 | 15.9 | +2.6 [+1.8, +3.4] | -0.6 / +0.1 | 0.457 / 0.488 | -0.031 [-0.045, -0.018] |
| METAR, now | 26.5 | 23.1 | +3.5 [+2.2, +4.8] | +1.4 / +3.1 | 0.348 / 0.422 | -0.074 [-0.112, -0.040] |
| METAR, 1 hour | 27.1 | 23.5 | +3.5 [+2.3, +5.0] | +2.2 / +3.5 | 0.340 / 0.413 | -0.073 [-0.114, -0.037] |
| METAR, 2 hours | 27.9 | 23.8 | +4.1 [+2.9, +5.5] | +2.7 / +3.5 | 0.330 / 0.405 | -0.075 [-0.114, -0.043] |

About 201,000 station hours against URMA and 167,000 to 182,000 against the METAR. Intervals over the 7 held-out dates (2,000 resamples).

**Findings.**
- **T5 fails** at every lead and against both truths: the NBM's cover has the smaller error, intervals above zero. The fallback applies to
  the forecast: the NBM fills cloud cover from 5 minutes on.
- **The satellite also loses "now"**: the converted picture at the issue time has a larger error than the NBM's 1-hour forecast (1.6
  points against URMA, 3.5 against the METAR). The fallback's other half ("the satellite stays the observation now") is not supported by
  this test; that is the owner's decision (REDESIGN section 0).
- The reason is in the conversion: the cloud probability says whether a pixel is cloudy, not how much of the sky is covered, and near a
  place it separates scattered, broken and overcast poorly (the curve reaches only 71% at full opacity). The widest disc was best; a wider
  one was not tried.
- The map's cloud images are not affected: they draw where clouds are, which RESEARCH 12 tested.
- Limits: May to November 2026; URMA's cloud analysis uses satellite data and the NBM is calibrated toward URMA, which may favor the NBM;
  the METAR check does not share that and gives the same answer.

## 40. T6: rain, snow and ice after hour 10, the NBM against the NWS grid's weather (2026-12-20)

Question (REDESIGN section 5, T6): past our type model (10 hours), is the NBM's type better than the NWS grid's weather on held-out dates?
`research/t6.py`, `results/t6.json.gz`. Nothing fitted; each source read as the page reads it.

**Data.** Issues at 03, 09, 15, 21 UTC on the 15th of every month, January 2025 to December 2026 (24 dates, 96 issues; NBM version 4 to
April 2026, version 5 after), leads 15 to 165 hours every 6. NBM: the conditional type probabilities (PTYPE rain; freezing rain; snow; ice
pellets) from the run 3 hours before the issue, as shares of rain, snow and ice. NWS: the newest NDFD weather file (days 1 to 3, else days
4 to 7) before the issue, its weather string's entries counted as `worker/timeline.js` typesOf does (the strings decoded from the GRIB2
local-use section). Truth: the routine METAR nearest the valid time with precipitation in its present weather (RA, DZ, TS rain; SN, SG
snow; FZRA, FZDZ, PL ice). Both sources go through typeWord. Rows: precipitation reported and both sources name a type: 214,425 (55,227
with snow, 740 with ice).

| Held out | Snow CSI, NBM / NWS | NBM - NWS | Ice CSI, NBM / NWS | NBM - NWS | Word right, NBM / NWS | NBM - NWS |
|---|---|---|---|---|---|---|
| All | 0.829 / 0.818 | +0.011 [-0.009, +0.032] | 0.092 / 0.114 | -0.022 [-0.032, +0.007] | 0.907 / 0.918 | -0.011 [-0.020, -0.002] |
| Days 1 to 3 | 0.859 / 0.848 | +0.011 [+0.002, +0.026] | 0.122 / 0.143 | -0.020 [-0.037, +0.002] | 0.922 / 0.925 | -0.003 [-0.008, +0.003] |
| Days 4 to 7 | 0.803 / 0.793 | +0.011 [-0.019, +0.039] | 0.062 / 0.074 | -0.011 [-0.019, +0.013] | 0.897 / 0.913 | -0.017 [-0.031, -0.003] |
| NBM version 5 (8 dates) | 0.708 / 0.716 | -0.009 [-0.055, +0.005] | 0.100 / 0.091 | +0.009 [-0.036, +0.032] | 0.954 / 0.955 | -0.001 [-0.004, +0.001] |

Ice bias NBM 3.15 against NWS 1.98 (both over-call; ice POD 0.35 / 0.30, FAR 0.89 / 0.85). Snow bias 1.13 for both.

**Coverage.** Of 282,314 station hours with precipitation reported, the NWS grid names no type in 67,670 (24%: its weather is empty where
its chance is under about 15%), the NBM in 9,365 (3%). Where only the NBM names one (58,524), its word is right 91% of the time.

**Findings.**
- **T6 fails**: the NBM does not beat the NWS grid. Snow is about equal (better by 0.011 on days 1 to 3, interval above zero), ice is worse
  (intervals reach zero), and the word is right less often overall (-0.011, interval below zero), mostly on days 4 to 7. On version 5
  alone the two are equal. The fallback applies: the NWS grid's weather is the type source after hour 10.
- **The fallback leaves a gap**: in a quarter of the hours with precipitation the NWS grid has no type, while the hour shows the NBM's chance
  (section 2). Those hours would read "Precipitation" with no type. The NBM's type there is right 91% of the time. How that gap is filled is
  the owner's decision (REDESIGN section 0).
- Limits: METAR present weather (ice is rare: 740 rows; freezing drizzle and ice pellets under-reported by some sensors); version 5 has
  only one partial winter month (December 2026).

## 41. T7: NBM snowfall against the NWS grid's (NDFD) snowfall, days 1 to 3 (2026-12-20)

Question (REDESIGN section 5, T7): the snow maps (next 24, 48, 72 hours) and the timeline's snow amounts take NDFD snowfall today. Is the
NBM's snowfall more accurate on held-out dates? `research/t7.py`, `results/t7.json.gz`. Nothing fitted.

**Data.** Issues at 00 and 12 UTC on the 15th of the winter months (January to April, October to December) of 2025 and 2026: 28 issues,
14 dates. NBM: the run 3 hours before the issue, its 6-hour snowfall (ASNOW) summed by day. NWS: the newest NDFD snowfall file (days 1 to
3) before the issue, its 6-hour periods summed the same way (a day only where all four periods are in the file). Truth: NOHRSC's 24-hour
analyses ending 24, 48 and 72 hours after the issue, and its 72-hour analysis, on its 4 km grid (forecasts by nearest grid point). Scores on
cells where all three exist; MAE over cells where any of them is at least 0.1 in.

| Held out | MAE (in), NBM / NWS | NBM - NWS | CSI 1 in, NBM / NWS | CSI 4 in | CSI 8 in | FSS 1 in | FSS 4 in |
|---|---|---|---|---|---|---|---|
| Day 1 | 0.869 / 0.885 | -0.016 [-0.077, +0.057] | 0.526 / 0.542 | 0.424 / 0.406 | 0.344 / 0.336 | 0.786 / 0.802 | 0.712 / 0.696 |
| Day 2 | 0.837 / 0.890 | -0.053 [-0.115, +0.001] | 0.500 / 0.498 | 0.408 / 0.416 | 0.312 / 0.295 | 0.765 / 0.759 | 0.706 / 0.722 |
| Day 3 | 0.804 / 0.966 | -0.162 [-0.226, -0.093] | 0.501 / 0.481 | 0.333 / 0.327 | 0.257 / 0.258 | 0.758 / 0.740 | 0.623 / 0.622 |
| 72 hours | 1.165 / 1.257 | -0.092 [-0.181, +0.003] | 0.603 / 0.589 | 0.489 / 0.490 | 0.434 / 0.448 | 0.832 / 0.819 | 0.764 / 0.767 |

Every CSI and FSS difference has an interval that includes zero (the widest: day 1 at 1 in, -0.016 [-0.072, +0.033]). Ratio of totals
NBM / NWS: 1.06 / 1.18 on day 1, about 0.93 to 1.0 after. POD, FAR and bias per threshold in the results file.

**Findings.**
- **The two are about equal.** The NBM has the smaller average error on day 3 (interval below zero) and about equal elsewhere; detection
  (CSI, FSS) is equal at every threshold and day. By the ship rule the NBM does not beat the NWS grid, so the fallback would apply: the snow
  maps and the timeline take NDFD snowfall.
- **The fallback conflicts with other rules**: NDFD snowfall ends at about day 3 (there is no day 4 to 7 file), so days 4 to 7 must use the
  NBM's snowfall anyway; and section 2 takes the amount of precipitation and its chance from the NBM, so NDFD snow could fall in an hour the
  NBM gives no precipitation. The owner decides (REDESIGN section 0).
- Limits: 14 winter dates; NOHRSC's analysis is itself an estimate from reports and radar.

## 42. T8: thunder and fog, the NBM against the NWS grid's weather, days 1 to 7 (2026-12-20)

Question (REDESIGN T8): do the NBM's thunder and fog beat the NWS grid's (NDFD) weather words? The page shows the thunder and fog
words, not a forecast visibility, so visibility enters only through fog. Fallback if the NBM fails: the NWS grid for those words.
Script `research/t8.py`, results `research/results/t8.json.gz`.

Method. Issues at 03, 09, 15 and 21 UTC on the 15th of each month (held out), January 2025 to December 2026 (92 issues, none
missing), valid hours 3 to 165 hours ahead every 6 hours, every METAR station in CONUS. The NBM run is the one 3 hours before the
issue (its delay); the NWS grid is the newest weather grid before the issue. Thunder: the NBM's thunderstorm chance over its
shortest window (1 hour to hour 36, 3 hours to about hour 78, then 6 or 12 hours) at 30% or more, against an NWS weather entry for
thunder with coverage 30% or more (slight chance and isolated 20, chance and scattered 40, likely and numerous 60, definite,
widespread and occasional 80); truth is any routine or special report with TS in the same window. Fog: the NBM's chance of
visibility under 1 mile at a threshold chosen on development dates (the 8th, leads to 78 hours; the largest CSI was at 15%, CSI
0.117), against NWS weather naming fog, freezing fog or ice fog; truth is FG (not MIFG) in the routine report nearest the hour.
Scores CSI, POD, FAR, bias and, for thunder, the Brier score of the chances; differences with a bootstrap over dates (95%).

Results (held out):

| Subset | Quantity | Events | CSI NBM / NWS | Difference | POD | FAR | Bias | Brier NBM / NWS |
|---|---|---|---|---|---|---|---|---|
| All | thunder | 163,905 | 0.157 / 0.116 | +0.041 [+0.013, +0.060] | 0.253 / 0.305 | 0.707 / 0.842 | 0.86 / 1.94 | 0.0250 / 0.0306, -0.0056 [-0.0078, -0.0034] |
| Days 1 to 3 | thunder | 48,540 | 0.120 / 0.120 | -0.000 [-0.036, +0.023] | 0.164 / 0.434 | 0.689 / 0.857 | 0.53 / 3.04 | 0.0163 / 0.0224, -0.0061 [-0.0090, -0.0036] |
| Days 4 to 7 | thunder | 115,365 | 0.169 / 0.113 | +0.056 [+0.026, +0.079] | 0.291 / 0.251 | 0.712 / 0.829 | 1.01 / 1.47 | 0.0322 / 0.0374, -0.0051 [-0.0073, -0.0030] |
| NBM v5 | thunder | 71,241 | 0.172 / 0.119 | +0.053 [+0.023, +0.079] | 0.272 / 0.292 | 0.681 / 0.832 | 0.85 / 1.74 | 0.0320 / 0.0393, -0.0073 [-0.0105, -0.0036] |
| All (to about 78 h) | fog | 25,253 | 0.129 / 0.077 | +0.052 [+0.042, +0.061] | 0.284 / 0.192 | 0.808 / 0.885 | 1.48 / 1.67 | |
| Days 1 to 3 | fog | 23,631 | 0.132 / 0.079 | +0.052 [+0.042, +0.062] | 0.295 / 0.203 | 0.807 / 0.885 | 1.53 / 1.76 | |
| Hours 73 to 78 | fog | 1,622 | 0.078 / 0.023 | +0.055 [+0.038, +0.075] | 0.130 / 0.032 | 0.839 / 0.929 | 0.81 / 0.45 | |
| NBM v5 | fog | 6,326 | 0.097 / 0.047 | +0.050 [+0.044, +0.058] | 0.195 / 0.124 | 0.838 / 0.930 | 1.20 / 1.78 | |

The NBM's visibility ends at about hour 78, so it has no fog past there (2,894,003 held-out station hours). The NWS grid's fog
words alone in those hours: CSI 0.021, POD 0.026, FAR 0.906, bias 0.28 (24,879 fog reports).

Reading. Thunder: the NBM passes the ship rule over days 1 to 7, on days 4 to 7 and on NBM v5; on days 1 to 3 the CSI is equal but
the NBM's Brier score is better with an interval that excludes zero, and the NWS grid names thunder three times as often as it is
reported (bias 3.04) where the NBM names it about half as often (0.53). Fog: the NBM passes wherever it has visibility, by about
0.05 in CSI, in every subset. Past about hour 78 there is no NBM fog; the NWS grid's fog words there find 3% of the fog reports,
and 9 in 10 of them are wrong. Both sources' fog skill is low everywhere (CSI 0.13 at best); fog at a point is hard to forecast.

## 43. T6 scored as shares: the type after hour 10 as probabilities (2026-12-21)

Question (step 4c): the store keeps the type as shares of rain, snow and ice. T6 (section 40) scored the two sources only through their
words, and chose the NWS grid's weather. Scored as shares, which source is better, and does an equal mix of the two beat the NWS grid?
`research/t6gray.py`, `results/t6gray.json`, on T6's stored rows (held-out dates, nothing fitted; the mix weight fixed at one half before
any score was seen). Brier: the three-class Brier score of the shares against the reported shares (lower is better).

| Held out | Brier NWS / NBM / mix | NBM - NWS | mix - NWS | Word right NWS / NBM / mix | NBM - NWS | mix - NWS |
|---|---|---|---|---|---|---|
| All | 0.0804 / 0.0640 / 0.0654 | -0.0164 [-0.0255, -0.0088] | -0.0150 [-0.0215, -0.0091] | 0.918 / 0.907 / 0.910 | -0.011 [-0.020, -0.002] | -0.008 [-0.012, -0.005] |
| Days 1 to 3 | 0.0768 / 0.0631 / 0.0635 | -0.0137 [-0.0209, -0.0077] | -0.0133 [-0.0181, -0.0087] | 0.925 / 0.922 / 0.919 | -0.003 [-0.008, +0.003] | -0.007 [-0.008, -0.004] |
| Days 4 to 7 | 0.0831 / 0.0647 / 0.0668 | -0.0184 [-0.0293, -0.0092] | -0.0163 [-0.0246, -0.0087] | 0.913 / 0.896 / 0.904 | -0.017 [-0.031, -0.003] | -0.010 [-0.014, -0.005] |
| NBM version 5 | 0.0393 / 0.0316 / 0.0323 | -0.0078 [-0.0172, -0.0008] | -0.0070 [-0.0146, -0.0009] | 0.955 / 0.954 / 0.953 | -0.001 [-0.004, +0.001] | -0.003 [-0.005, -0.001] |

Snow and ice CSI of the mix equal the NWS grid's within their intervals. Where only the NBM names a type (58,524 rows) its Brier score is
0.076 and its word is right 91% of the time.

Consistency with the snowfall (a store built at 2026-12-21 03:16Z, the contiguous US): cell hours where the NBM has snowfall, a chance of
20% or more and a type without snow: 14.1% with the NWS grid's weather after our type, 0.9% with the NBM's type (Alaska 4.2% and 0.01%).
At the 386 check places, the hours left with the NBM's type are our type's (19) and the NBM's own (12).

Findings:
- **As shares the NBM is the better source**: its Brier score is lower than the NWS grid's in every subset with intervals below zero,
  version 5 included. The NWS grid's words win only through the word (by 0.011 overall, mostly days 4 to 7), which is the 0 or 1 reading.
- **The equal mix beats neither**: its Brier score is worse than the NBM's and its word worse than the NWS grid's.
- The NBM's type is from the same run as the snowfall and the chance, so the type and the amount agree in all but about 1% of snowy hours.
- The metric was chosen after T6: T6 named CSI and the word; the Brier score is the right score for the shares the store now keeps (as for
  thunder in section 42), but this is a second look at the same held-out rows. The owner decides (REDESIGN section 0).

## 44. What the learned precipitation estimate learned: position, and a short formula (2026-12-21)

Question (REDESIGN section 0, the analyses before step 5): the learned precipitation estimate (section 20) takes the cell's longitude and
latitude, the only input through which it can learn something per place. Does it need them, and can a short formula replace the trees?
`research/noposition.py`, `results/noposition.json.gz`, on the research table of the weekly retraining (`models/present/base.npz`: the 47
dates, hour-old neighbor reports; stations silent on every development date left out). Every candidate is fitted on the 36 development
dates with its threshold chosen out of fold there, and scored on the 11 held-out dates (547,366 station-hours). Candidates: the live
model's inputs and settings; the same without position; one tree three levels deep without position; a logistic equation on 5 inputs
(and a missing-report indicator) chosen by forward selection on the development dates (in order: share of reports within 100 km with
precipitation, reflectivity at the cell, HRRR 2 m temperature, distance to the nearest report, HRRR snow category).

| Held out, CSI | Live | Without position | minus live | Tree, 3 levels | minus live | Formula, 5 inputs | minus live | MRMS flag |
|---|---|---|---|---|---|---|---|---|
| All | 0.589 | 0.585 | -0.004 [-0.007, -0.002] | 0.533 | -0.056 [-0.071, -0.044] | 0.533 | -0.056 [-0.069, -0.048] | 0.491 |
| West (longitude below -105) | 0.508 | 0.502 | -0.007 [-0.012, -0.002] | 0.437 | -0.071 [-0.083, -0.051] | 0.431 | -0.077 [-0.096, -0.063] | 0.391 |
| East | 0.605 | 0.602 | -0.003 [-0.007, -0.002] | 0.552 | -0.053 [-0.071, -0.041] | 0.552 | -0.053 [-0.066, -0.046] | 0.511 |
| Winter dates | 0.586 | 0.582 | -0.004 [-0.009, -0.002] | 0.532 | -0.054 [-0.074, -0.042] | 0.532 | -0.054 [-0.072, -0.046] | 0.463 |
| Summer dates | 0.594 | 0.591 | -0.003 [-0.008, -0.000] | 0.535 | -0.060 [-0.077, -0.040] | 0.535 | -0.059 [-0.077, -0.048] | 0.541 |

All held-out rows: live POD 0.748, FAR 0.264, bias 1.02; without position 0.750, 0.273, 1.03; tree 0.767, 0.363, 1.20; formula 0.719,
0.326, 1.07. The three-level tree: rain where the highest nearby rate is over 0.1 mm/h and either the rate at the cell is over 0.25 or
over 42% of the reports within 100 km have precipitation; where the nearby rate is 0.1 or less, only where over 54% of the reports within
100 km have snow. Station points only; no neighborhood score (FSS) here, since the truth is station reports.

Findings:
- **Position is worth little, but not nothing**: without longitude and latitude the CSI is 0.004 lower (0.007 in the West), with intervals
  below zero in every subset. The trees learn almost all of their skill from the physical inputs; what they learn per place is a small
  correction, largest in the West, where radar coverage is poorest.
- **A short formula cannot replace the trees**: a 3-level tree or a 5-input equation loses about 0.056 CSI (0.07 in the West), more than
  half of the trees' gain over the MRMS flag (0.098). Both still beat the flag by about 0.04. The skill is in interactions among the radar,
  the reports and the HRRR that a few rules do not capture.
- Not tested here: the type and icing calls, which also take position (their research tables are not in R2), and partial dependence of the
  trees (what each input does), which is the next way to read them.

## 45. Reading the learned precipitation estimate: what each input does (2026-12-21)

Question: what did the trees of section 44 learn? `research/readtrees.py` (`results/readtrees.json.gz`) fits the live model's inputs and
settings on the development dates and reads it on 150,000 held-out rows; `research/additive.py` (`results/additive.json.gz`) tests whether
it is a sum of one curve per input. Nothing here changes the live model.

**Importance** (held-out rows; the rise in log loss and the drop in CSI when one input is shuffled among the rows):

| Input | Log loss rise | CSI drop |
|---|---|---|
| Strongest reflectivity within 2 cells (znear) | 0.0240 | 0.112 |
| HRRR 2 m temperature | 0.0119 | 0.040 |
| Distance to the nearest report with precipitation | 0.0118 | 0.037 |
| Highest MRMS rate within 2 cells (ratemax) | 0.0114 | 0.058 |
| Share of reports within 100 km with precipitation | 0.0065 | 0.026 |
| Radar quality (RQI) | 0.0043 | 0.021 |
| Reflectivity at the cell | 0.0039 | 0.017 |
| Latitude, longitude | 0.0036, 0.0033 | 0.011, 0.011 |
| Others (cloud cover, beam height, MRMS flag and snow share, HRRR rate and categories, ...) | 0.003 or less each | 0.009 or less |

The HRRR's freezing rain and ice pellet categories do nothing; the MRMS flag adds little once the rate and reflectivity are in.

**Responses** (partial dependence: the mean probability with one input set to each value, over the held-out rows where precipitation is
possible, an echo of 5 dBZ or more within 2 cells or a report with precipitation within 100 km: 27% of the rows, 94% of the wet ones):
- Reflectivity near the cell: 0.13 at none, 0.19 at 5 dBZ, rising to 0.27 at 35 dBZ and flat above.
- MRMS rate nearby: a step, 0.17 at zero to 0.27 at 0.1 mm/h, then nearly flat (0.30 at 1 mm/h and above).
- Reports: 0.19 with none of the reports within 100 km wet to 0.29 with all; 0.24 with the nearest wet report within 25 km, 0.16 at 300 km.
- Temperature: 0.26 at -10 C falling to 0.15 at 30 C (light echoes in warm dry air often do not reach the ground).
- Radar quality: 0.29 where it is poor, 0.21 where it is good (where the radar sees badly the model leans on the other inputs).
- Position: 0.21 to 0.25 across the country, highest along the East Coast and in the far north and south.
In pairs (reflectivity with temperature, with the reports; rate with distance) the effects add on each other with little sign of the
response of one input changing with the other.

**One curve per input** (boosted trees without position, each tree on one input; fitted and scored as section 44, held-out CSI):
0.571 against the live model's 0.589, -0.018 [-0.028, -0.013] (West -0.028 [-0.037, -0.018], East -0.017 [-0.028, -0.011]).

Findings:
- **The model is mostly a sum of curves.** Of the 0.056 a 5-input straight-line formula loses (section 44), about two thirds is the shape of
  the curves (steps and saturation, as the rate's step at 0.1 mm/h and reflectivity flat above 35 dBZ) and one third is interaction
  (0.018, larger in the West). The curves are physical: echo strength and rate, how many and how near the wet reports are, and warm
  dry air and poor radar coverage lowering the chance.
- **A readable model would still lose skill**: the sum of curves is 0.018 CSI below the live model, an interval below zero, so by the ship
  rule the live trees stay. The curves above are the way to explain the method (the About page names the inputs; it does not need more).

## 46. The radar forecast's errors explained by a few inputs (2026-12-21)

Question (REDESIGN section 0, the analyses before step 5): where the radar part draws a place wet, what decides whether it turns out wet?
`research/radarerr.py`, `results/radarerr.json.gz`, on the fields of the 252 reruns stored by `t9f.py` (sections 35d to 35f: every 2 hours on
the 8th and 22nd of May to November 2026, development, and the 15th, held out). The grid holds the learned estimate's frames from 120 to 300
minutes (the radar part to 180 minutes, then carried on by the same motion), the NBM chance, and the MRMS precipitation flag every 30
minutes (the truth); nothing before 120 minutes is stored on the grid, so this covers 120 to 300 minutes only. A wet cell (value 0.5 or
more) verifies if the flag shows precipitation there. Up to 4,000 wet cells and 2,000 missed cells are sampled per run and lead (7.0 million
and 3.5 million). Inputs of a wet cell: lead; its value; the area of its echo; its distance to the echo's edge; the echo's mean value; the
echoes' motion speed in its 384 km square (phase correlation of the frame at issue with the frame at 120 minutes); the NBM chance there;
local hour; month. Boosted trees fitted on the development runs; scored on the held-out runs (2,352,000 wet cells, 11 dates) against the
rate by lead alone, which is how the page counts a wet step today (section 35a).

| Lead (min) | 120 | 150 | 180 | 210 | 240 | 270 | 300 |
|---|---|---|---|---|---|---|---|
| Wet cells verified at the cell | 61% | 57% | 53% | 50% | 48% | 45% | 42% |
| Verified within 15 km | 89% | 86% | 82% | 78% | 75% | 72% | 69% |
| Brier, rate by lead | 0.239 | 0.246 | 0.249 | 0.250 | 0.250 | 0.248 | 0.244 |
| Brier, with the inputs | 0.206 | 0.208 | 0.205 | 0.202 | 0.195 | 0.189 | 0.184 |
| Difference | -0.033 [-0.040, -0.026] | -0.038 | -0.044 | -0.048 | -0.055 | -0.059 | -0.060 [-0.070, -0.053] |

All leads: -0.048 [-0.055, -0.043]. Importance (log loss rise on held-out cells when one input is shuffled): the NBM chance 0.195; distance
to the echo's edge 0.041; the value 0.018; lead 0.011; month 0.006; area, speed and the echo's mean value 0.003 each; hour none.

Verified share in bins (held-out wet cells, all leads):
- NBM chance under 10%: 17%; 10 to 25%: 37%; 25 to 50%: 55%; 50 to 75%: 71%; 75% or more: 84%.
- Distance to the echo's edge under 4 km: 35%; 10 to 20 km: 42%; 40 km or more: 64%.
- Value 0.5 to 0.6: 37%; 0.9 or more: 74%.
- Echo area under 10,000 km2: 34%; over 50,000 km2: 56%. Motion speed: 45 to 55% in every bin (no clear effect).

Missed cells (the flag shows precipitation, the forecast is dry): 3% lie within 5 km of a forecast echo, 11% within 15 km, 35% within 60 km,
and 65% farther (the NBM chance there averages 22%, against 35 to 39% near an echo). The flag's area is 1.33 times the forecast's wet area
at 120 minutes and 1.77 times at 300 minutes (medians over runs): the drawn area shrinks with lead while the precipitating area does not (the
flag marks any precipitation, so the ratio is above 1 at every lead).

Findings:
- **The NBM chance is what decides whether a radar wet cell verifies.** Where the NBM gives under 10% the wet cell verifies 17% of the
  time; at 75% or more, 84%. Next come the distance to the echo's edge (edges verify about half as often as interiors) and the cell's own
  value. Speed, echo size, hour and month add little once these are in. The rate by lead alone, as the page uses now, misses most of this:
  the inputs lower the Brier score by 0.033 at 120 minutes and 0.060 at 300 minutes, intervals below zero.
- **Most errors at the cell are position, not existence**: at 180 minutes 53% of wet cells verify at the cell and 82% within 15 km.
- **Most misses are new echoes**: two thirds of the missed cells are more than 60 km from any forecast echo, which extrapolation cannot
  produce; the NBM gives them a low chance as well (22% on average).
- For step 5 (the radar part in the timeline) this says a wet step's chance should depend on the NBM chance and the distance to the
  echo's edge, not only on lead. That is a new component and needs its own held-out test on the timeline's terms before it ships; not
  covered here: 0 to 120 minutes (not stored on the grid; section 35a has the station view by lead).

## 47. The current hour's chance with the radar part (2026-12-21)

Question (REDESIGN step 5b, section 3 rule 2): the hour of the issue (the rest of it is drawn by the radar part) had no tested chance;
T3 and T3b fit H+1 to H+5. What chance does the current hour carry, drawn wet (the step at 0 minutes or a later step of the hour wet) or
drawn dry? `research/h0.py`, stored files only (the T10 run files of section 37, the T9 fields, the hourly amounts of section 34, the NBM
files of section 37).

**Data.** 252 issues of section 34 (every 2 hours on the 8th, 22nd and 15th of May to November 2026), stations covered by the radar at the
issue and reporting the hour; truth: 0.01 in or more measured in the hour (the whole clock hour). 348,529 rows on development dates,
174,407 held out (10,836 drawn wet).

**Candidates, fitted on development dates only.**
- the rate: the share measured wet among hours drawn wet (47.5%) and drawn dry (0.95%);
- the fit: logistic regression on the logit of the NBM 1-hour chance of the hour and "drawn wet":
  -2.3121 + 0.6533 logit(NBM) + 2.7148 wet.

**Result (held-out dates, Brier score, 95% intervals by resampling dates):**

| Chance | Brier |
|---|---|
| NBM 1-hour chance | 0.02570 |
| rate | 0.02366 |
| fit | 0.02174 |

- fit minus NBM −0.0039 [−0.0051, −0.0028]; rate minus NBM −0.0020 [−0.0037, −0.0004]; fit minus rate −0.0019 [−0.0034, −0.0009].
- Hours drawn wet (base rate 49.5%): NBM 0.2456, fit 0.2253. Hours drawn dry (0.87%): NBM 0.0111, fit 0.0083.
- The fit passes the ship rule and is the current hour's chance in the timeline (`worker/timeline.js` RADAR_FIT.h0). A wet hour shows its
  state; the chance is what the day and the checks use. Live, the NBM chance is the store's hour (the NBM hourly run the store reads),
  where the test used the run of section 37; and the test's hour is the issue's clock hour as a whole, the timeline's too.

## 48. The amount of a dry radar hour: the NBM's, or scaled to the chance (2026-12-21)

Question (REDESIGN section 3 rule 5, step 5b): an hour of the radar part drawn dry shows its fitted chance (RESEARCH 34, 36, 47), usually
below the NBM's, while its amount was the NBM's expected amount. Is the amount better scaled to the shown chance? `research/scale.py`,
`results/scale.json.gz`; stored files only (the T10 run files, the NBM 1-hour amounts of section 38 and chances of section 37 from the run
the timeline holds, the measured hourly amounts).

**Rows.** Each station covered at the issue and each hour from the issue's hour to H+5 drawn dry with a fitted chance; 888,246 held-out
rows (0.83% measured 0.01 in or more). Candidates fixed before scoring, nothing fitted:
- nbm: the NBM hour's amount;
- scaled: the NBM amount times (our chance / NBM chance), the NBM amount where the NBM chance is under 1%;
- down: scaled, but never above the NBM amount.

**Result (held-out dates; mean absolute error in inches, 95% intervals by resampling dates):**

| Amount | Hour MAE | Sum over the dry radar hours, MAE | Bias (total / measured) | Shown 0.01 in, none fell | Fell, not shown |
|---|---|---|---|---|---|
| nbm | 0.00300 | 0.01350 | 2.20 | 58,012 | 2,666 |
| scaled | 0.00174 | 0.00785 | 0.90 | 30,111 | 3,509 |
| down | 0.00172 | 0.00776 | 0.87 | 30,111 | 3,509 |

- scaled minus nbm: hour −0.00126 [−0.00174, −0.00076], sum −0.00565 [−0.00779, −0.00337]; down minus nbm: hour −0.00128
  [−0.00177, −0.00077], sum −0.00574 [−0.00789, −0.00343]. Both pass the ship rule; they differ by 0.00002 in the hour.
- Better at every hour from the issue's hour (0.00069 against 0.00230) to H+5 (0.00242 against 0.00338).
- In dry radar hours the NBM amount is 2.2 times what falls; scaled is 0.90. Amounts of 0.01 in shown where none fell are halved (58,012
  to 30,111); hours that measured 0.01 in or more and show none rise from 2,666 to 3,509.

## 49. T3c: the hour's chance from the blend the map draws (2026-12-22)

Question (`docs/PLAN.md`; the owner: the hours follow the blend): since 2026-12-22 the map shows the radar forecast to 2 hours, then the
radar handed over to the HRRR (sections 4 and 11) to about 6 hours. Can an hour's chance at a place, H+2 to H+5, be read from the blend's
own frames, and is it better than what is live (the A3 50 rule of section 36: a wet drawn hour at its verified rate, a dry one at the
section 36 fit) and than the NBM 1-hour chance? `research/t3c.py`, `results/t3c.json`. No new runs: the 252 stored runs of section 35e
(`t9f.py`), which hold the blend's frames as the live map drew them (whole hours from 120 minutes).

Rows: every station and hour H+2 to H+5 within 330 minutes, covered by the radar part and the blend (1.33 million development rows, 0.67
million held out). Inputs: the strongest reflectivity of the blend frames that bound the hour, at the station and within about 9, 26 and
53 km; the logit of the NBM chance. Logistic fits per hour on development dates only; scored once on the held-out dates.

| Brier score, held out | H+2 | H+3 | H+4 | H+5 |
|---|---|---|---|---|
| live (A3 50 rule) | 0.02564 | 0.02631 | 0.02561 | 0.02392 |
| NBM 1-hour chance | 0.02499 | 0.02527 | 0.02489 | 0.02401 |
| blend alone | 0.02747 | 0.02873 | 0.02908 | 0.02840 |
| **blend + NBM** | **0.02346** | **0.02429** | **0.02411** | **0.02320** |

Blend + NBM minus live: -0.00213 [-0.00369, -0.00099], -0.00199 [-0.00307, -0.00109], -0.00145 [-0.00249, -0.00076], -0.00070 [-0.00117,
-0.00034]. Minus the NBM: -0.00153 [-0.00202, -0.00104], -0.00097 [-0.00130, -0.00065], -0.00077 [-0.00106, -0.00050], -0.00081 [-0.00113,
-0.00049]. The blend alone is worse than both at every hour.

The chance against the blend at the station (H+2, held out; rows, observed rate, live, blend + NBM): none 152,558, 0.009, 0.010, 0.009;
under 10 dBZ 19,201, 0.027, 0.032, 0.031; 10 to 20 dBZ 9,024, 0.166, 0.190, 0.158; 20 to 30 dBZ 5,608, 0.373, 0.336, 0.350; 30 to 40 dBZ
2,616, 0.560, 0.391, 0.561; 40 dBZ or more 643, 0.635, 0.402, 0.683. The other hours are alike.

**Findings.**
- **Blend + NBM passes the ship rule** against what is live and against the NBM at every hour, intervals excluding zero.
- **The hour follows the map:** its chance rises with the blend's reflectivity at the place, and at each level it matches the observed
  rate. The live rule tops out near 40% under strong echoes, where 56 to 64% of hours measured precipitation.
- **The blend alone is not enough:** it over-draws (section 35e: about three times the observed area), so the NBM term is what
  calibrates it. This is SYSTEM.md 4.1's design in small: the sources combined with weights learned from verification.
- The live A3 50 rule is a little worse than the plain NBM chance at H+2 to H+4 when every hour is counted (section 36 scored dry
  hours only).
- **A variant** that keeps an hour with a wet step of the radar part (to 120 minutes; 5% of H+2 rows, none later) at its verified rate
  and gives every other hour blend + NBM scored no better than live at H+2 (0.02554, minus live -0.00011 [-0.00028, +0.00007]). Built:
  blend + NBM for every hour H+2 to H+5, a wet H+2 hour included (it keeps its type, amount and times from the wet steps).

## 50. T9h: a ramp from the radar forecast at 2 hours into the blend (2026-12-22): fails as built

Question (the owner: the handover at 2 hours is noticeable): the map shows the radar forecast to 120 minutes, then the blend of sections
4 and 11 at the next whole hour (50 to 60 minutes later), cross-faded. Does a ramp (`pipeline/longrange.py RAMP`, `research/t9h.py`) do
better: frames every 5 minutes from 125 minutes to the first whole hour, the HRRR interpolated in time between its whole hours, the weight
on the radar forecast falling linearly from 1 at 120 minutes to the blend's own at the first whole hour, probability matched as the blend
(to the member with the larger weight)? All 74 held-out issue times, the real pipeline, scored against the MRMS composite on the map's grid
at every 5 minutes from 125 minutes to the first whole hour; nothing tuned.

| | Today's map (cross-fade) | Ramp | Ramp minus today, 95% interval |
|---|---|---|---|
| CSI 20 / 30 dBZ | 0.3313 / 0.2167 | 0.3362 / 0.2258 | +0.0049 [+0.0024, +0.0076] / +0.0091 [+0.0050, +0.0131] |
| FSS 20 dBZ, 31 / 92 km | 0.6296 / 0.7438 | 0.6231 / 0.7296 | -0.0065 [-0.0104, -0.0026] / -0.0142 [-0.0195, -0.0092] |
| FSS 30 dBZ, 31 / 92 km | 0.4999 / 0.6328 | 0.4956 / 0.6140 | -0.0043 [-0.0127, +0.0036] / -0.0188 [-0.0294, -0.0090] |
| Drawn area changed, 120 to 125 min (median) | 14.1% | 5.9% | |
| Largest change in the hour (median / 95th percentile of runs) | 18.9% / 77% | 25.3% / 169% | |

(Bias at 20 dBZ: the ramp 1.15.) Smoothness inside the area every frame covers; a median 6.8% of the area drawn at 120 minutes lies
outside the HRRR domain, where the blend has no coverage, and disappears at 125 minutes in both maps.

**Findings.**
- **Fails:** smoother at 2 hours (the change at 125 minutes falls from 14% to 6%), but its largest change moves to the end of the ramp
  (the last three frames in every run) and grows, and the neighborhood skill is lower.
- **The cause is in the ramp's matching rule:** probability matching to the member with the larger weight switches from the radar
  forecast to the HRRR where the weight crosses one half, which in the ramp falls between two 5-minute frames; in the blend it falls
  between whole hours and is hidden by the long step.
- A fix (the target distribution itself moved from the radar forecast's to the HRRR's over the ramp) is to be developed on the development
  dates only; the held-out dates have now been used once for this question.

**Development dates (24 issue times, every 7th of research/t3.py DEV), the same scores:**
- Version 2, the value distribution moved gradually (q from 1 at 120 minutes to the first whole hour's matching member): the largest
  change per run 14.8% median (today 19.7%), 37% at the 95th percentile (29%); FSS 92 km -0.013 at 20 and 30 dBZ. The worst runs were
  the issues at :50, whose first whole hour is 11 minutes after 2 hours, a ramp of two frames.
- Version 3, also running to a whole hour at least 30 minutes after 2 hours (the first one inside the ramp is not drawn): largest change
  11.6% median (today 21.9%), 15.0% at the 95th percentile (31.7%); mean 7.5% (8.3%); 120 to 125 minutes 5.3% (16.2%). CSI 20 / 30 dBZ
  +0.0088 [+0.0064, +0.0120] / +0.0050 [+0.0025, +0.0078]; FSS 92 km 20 / 30 dBZ -0.0175 [-0.0214, -0.0132] / -0.0282 [-0.0388,
  -0.0182]; bias at 20 dBZ 1.15 (today 0.97). Smoother everywhere; less neighborhood skill than today's cross-fade, beyond the tolerance
  of section 35e (about 0.01): the cross-fade averages two fields that disagree and so draws less area, while the ramp keeps the blend's
  own (larger) area. Not yet checked on the held-out dates.

**Version 3 on the held-out dates (all 74 issue times; the owner accepted the trade on 2026-12-22 and asked for this one check):** largest
change per run 10.8% median (today 21.2%); 120 to 125 minutes 5.5% (14.1%); mean 7.9% (8.3%); the 95th percentile of the largest change is
about the same in both (157% and 162%: runs with little drawn area, where a small change is a large share). CSI 20 / 30 dBZ +0.0081
[+0.0062, +0.0101] / +0.0088 [+0.0053, +0.0121]; FSS 31 km 20 / 30 dBZ -0.0064 [-0.0078, -0.0043] / -0.0069 [-0.0136, -0.0006]; FSS 92 km
-0.0154 [-0.0179, -0.0118] / -0.0201 [-0.0286, -0.0124]; bias at 20 dBZ 1.16 (today 0.99). The development result holds: about twice as
smooth, slightly better at the pixel, slightly less neighborhood skill because it draws more area. Not yet on the site.

## 51. The map after 2 hours as one finished field (2026-12-22): shipped by the owner's decision, then passed the held-out check

The audit of 2026-12-22 found that after 2 hours the map did not draw the blend sections 4, 11, 49 and 50 scored. The page combined the
blend's reflectivity with our estimate handed over to the HRRR's raw precipitation categories; the categories were not moved by the position
correction, had no frames inside the ramp, and hid the echo where they were dry. The owner: decide what to show in the pipeline and show it in
one layer; 2 hours and 5 hours are fixed and the points between guide the change. Built: `pipeline/field.py` (weights `pipeline/field.json`).

Test: the real pipeline rerun at 27 issue times on 15 development dates (the 8th and 22nd of May to November 2026, and 2026-12-08), with
archived reports and the archived NBM run. The chance that precipitation falls at a moment is a logistic fit on station reports (412,990 rows),
cross-validated by date. Brier score x 1000, at 130, 180, 240, 300 and 330 minutes: the field 25.7, 27.6, 28.4, 29.1, 25.8; the NBM 1-hour
chance 28.8, 29.6, 29.7, 30.3, 26.9; the hour's chance on the site 27.1, 29.1, 29.5, 30.1, 26.9.

The pictures as drawn (faint color counts as a part), 15 of those runs on 12 dates, against the MRMS precipitation flag, 210 to 300 minutes:

| | Bias | POD | FAR | CSI | FSS 31 / 92 km | Color where the hour's chance is under 20% |
|---|---|---|---|---|---|---|
| The map until now | 2.31 | 0.56 | 0.76 | 0.20 | 0.418 / 0.490 | 62% |
| The blend alone, 10 dBZ | 1.58 | 0.55 | 0.65 | 0.27 | 0.546 / 0.658 | 48% |
| The field, solid from 10 to 50% (snow 3 to 25%) | 0.99 | 0.44 | 0.56 | 0.28 | 0.613 / 0.702 | 23% |

- **Less detected:** POD falls from 0.56 to 0.44, because the old map drew more than twice the observed area.
- **Light snow is drawn more weakly:** where stations reported light snow (241 reports, 7 dates) the old map's mean solidity was 0.59, the
  field's 0.33 to 0.36. The fit gives snow too low a chance at the low end (under 5% stated, 14% reported), so snow is drawn solid from a lower
  chance (2 to 15%, a little stronger than the row above; that exact setting was not scored on its own).
- **Not done yet:** the remaining development runs, the frame-to-frame change over all runs, and a gate that compares the field with the hours. The hours keep section 49's chance, from the same sources but a separate fit.

**Held out, scored once with the live settings** (the 15ths of May to December 2026; 31 runs, 8 dates; a 32nd, 2026-10-15 08:05, failed to
run and its cause was not looked into). Live minus the map until now, 95% bootstrap intervals over dates:

| Against the MRMS flag | Bias, old / field | POD | FAR | CSI | CSI difference | FSS 31 km | FSS 31 km difference |
|---|---|---|---|---|---|---|---|
| 130 min | 0.90 / 0.90 | 0.54 / 0.53 | 0.40 / 0.41 | 0.400 / 0.390 | [-0.015, -0.007] | 0.677 / 0.693 | [+0.009, +0.019] |
| 145 to 180 min | 1.48 / 1.02 | 0.62 / 0.56 | 0.58 / 0.46 | 0.332 / 0.379 | [+0.028, +0.058] | 0.599 / 0.698 | [+0.077, +0.128] |
| 210 to 300 min | 2.07 / 1.12 | 0.65 / 0.55 | 0.69 / 0.51 | 0.266 / 0.350 | [+0.063, +0.097] | 0.507 / 0.668 | [+0.127, +0.195] |
| 330 min | 2.18 / 1.12 | 0.66 / 0.54 | 0.70 / 0.51 | 0.261 / 0.345 | [+0.052, +0.097] | 0.500 / 0.662 | [+0.137, +0.189] |

Against station reports, 210 to 300 minutes: bias 1.94 / 1.16, POD 0.70 / 0.57, FAR 0.64 / 0.51, CSI 0.312 / 0.358 [+0.033, +0.057]. Color where
the hour's chance is under 20%: 55% / 25%.

- **Passes** from 145 minutes on, against both truths. At 130 minutes CSI is slightly lower and FSS slightly higher.
- **Light snow** (1,233 reports, 5 dates): mean solidity 0.58 / 0.55, drawn at all 58% / 64%. The weakness seen on development dates did not repeat.
- **Summer storms are under-drawn:** July 15 to September 15 the field drew 0.24 to 0.75 of the observed area in 11 of 12 runs, and CSI on July 15 did
  not improve (0.17 / 0.17). In December it over-draws (1.4 to 1.9 times). A fit with season or hour of day is the next thing to try.
- **Found on the way: `longrange.value_map` can turn dry into 10 dBZ.** It matches the HRRR's values to the radar's by quantile. When the radar has
  a smaller share of 0 dBZ than the HRRR, 0 maps to a positive value; in 2 of the 58 runs (2026-05-15 18:20, 2026-07-15 10:20) it was
  10 dBZ, so the blend covered 23 and 39 times the observed area. The field and the hours were not visibly affected. The blend itself is drawn
  only when a run has no field, and in the Radar layer, which has no button on the page. Fixed 2026-12-22: 0 stays 0; the other
  values map as before.

**The gate (2026-12-22, `pipeline/fieldcheck.py`, every radar run).** How solid the field is drawn at the 2,425 stations against the hour's
chance there. Rain, over the 58 runs: correlation 0.61 to 0.96; drawn half solid or more with a chance under 10%, at most 6%; nothing drawn at a
chance of 60% or more, at most 1%. Limits 0.4, 30% and 10%. Broken fields (another run's, solid everywhere, empty, mirrored, a missing file) all
fail; one that is only drawn at half strength, or an hour or two late, mostly passes. A failed field is left out of that run.

**Snow: the map and the hours disagree, and the hours are too low.** On 2026-12-22 17:16, 59% of the places where the map drew snow half solid or
more had an hour's chance under 10%. Over the past runs, where the map drew such snow, stations reported precipitation (development / held out):
hour's chance 0 to 5%, 16% / 30%; 5 to 10%, 41% / 43%; 10 to 30%, 51% / 57%; 30 to 60%, 89% / 86%. The hour's chance (section 49) is fitted to
0.01 in or more, which light snow often misses. Open: the owner's decision.

## 52. "Right now" estimated at the place (2026-12-22): passes on held-out dates; live 2026-12-22

**Why.** The owner saw 28° for Richland, WA with 35.6° reported at Richland's own airport 3 km away. The page copied Tri-Cities Airport's
report (12 km): the Worker considers only the stations the NWS lists for the grid cell, and that list leaves out KRLD. The rule had never
been scored (VERIFICATION product 9, gap 8), and SYSTEM.md Part 8 had it marked "Replace".

**Method.** At the place: 0.2 HRRR + 0.8 NBM (interpolated in time; the runs of T-1h and T-2h) plus the kriged errors of the latest reports of
the 24 nearest stations (METAR and specials, not older than 90 minutes, each compared with the model at its own report time). Covariance of the
errors: [2.5 exp(-d/30) + 2.3 exp(-d/150) + 1.3 exp(-d/3)] exp(-dz/800) exp(-dt/600) + 0.2 on the diagonal (km, m, minutes); for wind the
3 km part is 4 exp(-d/4) and the diagonal 2. The settings between them change the error by 0.01 to 0.02. `research/now/`.

**Test.** 2025, four hours a day rotating through all 24. The truth is a station's own report; only reports at least 5 to 10 minutes older are
used. "Hidden": the station itself is left out (a place away from a station). "Visible": its earlier reports are used (a place at a station).
Development: the 8th and 22nd. Held-out: the 15th of each month, scored once after the form was frozen (12 days, 48 hours, about 34,000
reports per variable that have another station within 30 km and 300 m). "Nearest" is the site's rule without the NWS list, and with the
5-minute airport readings where they exist, so it is a little better than the live rule.

| Held-out, hidden | Nearest station | NBM | HRRR | New | New minus nearest without 5-minute readings, 95% |
|---|---|---|---|---|---|
| Temperature, MAE deg F | 2.06 | 1.91 | 1.82 | **1.30** | -0.93 to -0.76 |
| over 5 deg F off | 7.8% | 5.7% | 5.0% | **1.8%** | |
| Temperature, west of 104 W | 2.59 | 2.06 | 2.06 | **1.57** | |
| Dew point, MAE deg F | 2.18 | 2.02 | 2.19 | **1.52** | -0.73 to -0.66 |
| Wind, MAE kt | 2.65 | 2.20 | 2.44 | **1.92** | -0.84 to -0.74 |

Visible (at the station), against repeating its last report: temperature 0.74 against 0.92 (0.77 with the 5-minute readings), dew point 0.75
against 0.74 (0.66), wind 1.56 against 1.64 (1.50). So at an airport with 5-minute readings the temperature is even and the dew point and
wind are slightly worse than copying them.

**Against NOAA's 15-minute analysis (RTMA-RU)**, moved on by the HRRR, development dates, temperature: 1.44 and 1.51 on the two halves, against
1.29 and 1.34 to 1.36 for this method, although the analysis had already used the hidden station's earlier reports.

**Richland, 2026-12-22:** 31.6 at 10:05, 32.7 at 10:20, 34.1 at 10:40 AM (KRLD 32.5, 34.0, 35.6). With KRLD left out it gives 29.0, 29.6, 30.3:
the station is what matters there.

**Joining the next hours** (39 issues of our published forecast, 2026-12-10 to 12-21, at 20, 40, 60 and 75 minutes after each; the estimate with the
station itself left out; `research/now/join*.py`). Mean error of the next hour's temperature: our forecast alone 1.47 at 20 and 40 minutes past the
issue, 1.63 to 1.65 at 60 and 75; with the rule until now (the nearest report minus the hour's forecast, 3/4, 1/2, 1/4 of it added to the next
three hours) 1.82 to 1.85: **worse than no join at all**, also for dew point. With the estimate and the same rule 1.52 to 1.69; with the
estimate compared with the next hour's forecast moved back to now by the model's own change 1.48, 1.44, 1.52, 1.54. The last is built.
The estimate on the full hour with model data an hour old: 1.44, nearest report 1.99.

**Built and live (approved by the owner 2026-12-22):** `pipeline/hourly.py` also writes the model (`base.bin`, `base_*`); `pipeline/now.py` every 5 minutes in a job of
its own writes the stations' errors and scores the run before; `worker/now.js` and `nowPart()` make the estimate per place; `withObs()` joins it;
the daily scoring fails when a day's temperature is not better than the nearest station's report. The nearest report itself is now chosen
from the whole station list, not only the NWS's list for the cell.

**Not tested:** places without any instrument (the truth is always a station); sky, visibility, gusts and wind direction; how the estimate joins
the hours after it. Reports arriving more than 10 minutes late were not simulated.

## 53. The chance of snow in an hour (2026-12-22): passes on held-out dates; live 2026-12-23

Section 51 left open: where the map draws snow, the hours' chance is far too low. Cause: the NBM's chance is the chance that 0.01 in or more is
**measured** in the hour, and light snow usually falls without measuring that. For rain the difference is small: at a stated 20 to 30%, rain was
falling at 23% of reports (above 278 K). At the same stated chance below 272 K, snow was falling at 64%, and 0.01 in was measured in 12%.

**Method** (`research/snow/`). A logistic fit of precipitation falling at the hourly report, on the NBM's own fields: the 1-hour chance, the chance
of measurable snowfall, amount, snowfall, humidity, sky cover and temperature. Shown chance = (1 - w) x the NBM's + w x the fit, w the NBM's snow
share of the types, so it changes gradually from rain to snow and rain is untouched. 00 and 12 UTC runs, 8 leads from 2 to 30 h. Development: 25
dates (8th and 22nd, October to April, 2025 and 2026), 224,402 rows, cross-validated by date. Held out: 13 dates (the 15ths), 117,004 rows,
scored once. 95% intervals resample dates.

| Brier score | Development: today / new | Difference | Held out: today / new | Difference |
|---|---|---|---|---|
| All hours with a snow share | 0.0681 / 0.0546 | [-0.0212, -0.0058] | 0.0849 / 0.0679 | [-0.0259, -0.0085] |
| Mostly snow (share 0.5 or more) | 0.0722 / 0.0568 | [-0.0239, -0.0067] | 0.0897 / 0.0703 | [-0.0298, -0.0098] |
| Mixed (0.02 to 0.5) | 0.0406 / 0.0404 | [-0.0006, +0.0001] | 0.0527 / 0.0524 | [-0.0011, +0.0004] |
| West of 104 W | 0.0499 / 0.0441 | [-0.0081, -0.0033] | 0.0662 / 0.0522 | [-0.0258, -0.0037] |
| Leads 18 to 30 h | 0.0716 / 0.0583 | [-0.0209, -0.0052] | 0.0885 / 0.0726 | [-0.0253, -0.0066] |

Held out, mostly snow, chance stated: snow falling. Today: 2 to 5%, 15%; 5 to 10%, 25%; 10 to 20%, 40%; 20 to 30%, 56%; 30 to 50%, 71%. New: 2 to
5%, 4%; 5 to 10%, 8%; 10 to 20%, 18%; 20 to 30%, 26%; 30 to 50%, 35%; 50 to 70%, 47%; 70% or more, 81%. Of the hours with snow falling, 32% had a
chance of 30% or more today and 68% with the new one; where 30% or more was stated, snow was falling 82% and 56% of the time.

**Hours 2 to 5** (the radar runs of section 51, snow at the place). Development, 3 dates (these dates are among the fit's 25), 842 rows: today 0.1887,
the fit 0.1277. Held out, 2 dates, 2,639 rows: today 0.2751, the fit 0.2071 [-0.0708, -0.0457]. The map's own chance scored worse than today's in
snow (0.1960 against 0.1676, 1,008 rows): its fit saw few snow cases. So the snow fit serves these hours too.

**Limits.**
- In the held-out storm of 2026-12-15, hours 2 to 5 are still too low: 22% of reports had snow where the fit said under 5%.
- 50 to 70% is too high on held-out dates (47% observed).
- A flurry counts as snow falling. The new chance is not the chance of a measured 0.01 in and is higher than the NWS chance in light snow.

**What is built (live 2026-12-23, the owner's decision: the chance of snow is the chance that snow comes down, measured or not).** One number is corrected where the pipeline makes it, and what reads it stays as it is. The store's
hourly chance is the shown chance above (`pipeline/snowchance.py`, `store.py`). For the radar's hours the NBM's chance is corrected the same way before
H+1's fit, and H+2 to H+5 are (1 - w) x their fit + w x the snow chance (`pipeline/soon.py`; the hourly NBM file's `snow.bin`, `transition.py`). The
page and the map are not touched. The Worker changes in one place, the amounts below. A first build that added fields and formulas to the Worker and the map was undone as too large.

Radar hours (`research/snow/first.py`, `hours.py`): reruns of the real pipeline, development 11 dates, held out 8 dates, held out scored once with the
choice fixed. Two of the held-out dates (2026-11-15 and 12-15) had been scored before for hours 2 to 5. Brier score, held out, mostly snow:

| | Reports | Today | New | Difference |
|---|---|---|---|---|
| The current hour, radar wet at the place | 1,723 | 0.3485 | 0.2073 | [-0.1948, -0.0941] |
| The current hour, radar dry | 10,418 | 0.0207 | 0.0199 | [-0.0016, -0.0004] |
| The next hour, radar dry (wet: unchanged) | 11,892 | 0.0243 | 0.0227 | [-0.0027, -0.0010] |
| Hours 2 to 5 | 78,327 | 0.0963 | 0.0728 | [-0.0383, -0.0133] |
| Hours 2 to 5, snow share under 0.5 | 11,197 | 0.0593 | 0.0575 | [-0.0026, -0.0009] |
| The rest of today (`rest.py`; timeline.js as it is) | 7,001 | 0.1462 | 0.1095 | [-0.0630, -0.0150] |

Where the map draws snow half solid or more (2 to 5 hours), the hour's chance is under 10% at 12% of the places and times instead of 62% (development 14%
instead of 72%); snow was reported at 53% of them. On the live run of 2026-12-22 22:52: 17% instead of 66%, median chance 31% instead of 5%.

Later hours, days and nights (`dprep.py`, `days.py`; the same dates as the hours above, scored once): hours 31 to 48, 0.1002 / 0.0814
[-0.0364, -0.0076]; hours 49 to 144, with a fit on the 6-hour windows, 0.1090 / 0.0908 [-0.0253, -0.0094]. Days and nights keep their rule, never
below the highest hour; mostly snow: days 0.2030 / 0.1759 [-0.0389, -0.0137], nights 0.1499 / 0.1333 [-0.0250, -0.0057]. Alaska, nothing refitted
(`alaska.py`, 11 dates): 0.1608 / 0.1161 [-0.0642, -0.0264].

**Amounts keep their scaling.** A dry radar hour's amount is the NBM's times our chance over the NBM's (section 48), so the corrected chance would
raise it. Against the hourly amounts reported (`amounts.py`, snow hours 2 to 5; gauges catch snow poorly, so the totals are rough), development /
held out: measured 23.4 / 13.4 in; as today 40.9 / 51.2 in; by the corrected chances 55.7 / 71.8 in, a larger mean error on both ([+0.0008, +0.0016]
and [+0.0012, +0.0037] in an hour). So the radar file carries the scaling without the snow part for hours with a share of snow (`soon.py` "amounts"), and
the Worker and the snow maps use it. The current hour keeps the ratio of its two chances.

**The whole build against the live code** (contiguous US, the same hour and radar run, 2,409 stations, 416,757 hours): temperature, wind and type
unchanged; hours with no snow changed at 220 of 284,982; mostly snow hours' mean chance 5 to 12%, hours with a snow icon 6,391 to 17,663; snowfall in the
radar hours 80.2 to 78.8 in over all places and the same in every later hour; the end of "Coming up" moved at 242 of 1,866 places. The store took 750 s
against 761 s (four processes, this machine), 958 against 948 MB; the radar file 13.9 against 12.6 MB; the hourly NBM job 35 s. Every gate passes.

**Against the official forecast** (`official_get.py`, `official.py`; the NWS 12-hour chance issued by 3 hours after the NBM run, 12-hour periods from 12
to 144 h, mostly snow, held out: 13 dates, 75,748 periods at stations; the official hourly words are compared below). Brier score:

| Against | Official | Live site | Corrected hours | Corrected hours + day formula |
|---|---|---|---|---|
| Snow falling at any routine report (30% of periods) | 0.1602 | 0.1631 | 0.1495 [-0.0163, -0.0045] | 0.1248 [-0.0510, -0.0170] |
| the same, first 48 h | 0.1334 | 0.1409 [+0.0003, +0.0147] | 0.1194 [-0.0259, -0.0034] | 0.0983 [-0.0586, -0.0099] |
| 0.01 in or more measured (9%) | 0.0785 | 0.0763 [-0.0041, -0.0002] | 0.0850 [+0.0027, +0.0123] | 0.1368 [+0.0337, +0.0853] |

Intervals are the difference from the official. So the correction beats the official forecast for "will snow fall" and loses for "will 0.01 in be measured",
the official's own meaning. Mean chance stated: official 16%, live 15%, corrected 18%, with the day formula 27%. In the first 48 hours the live site is slightly
worse than the official for falling snow, so the About page's claim on the daily chance is limited to rain. Rain alone (`rain.py`, days 1 to 5 with no snow share, October
to April, 0.01 in measured): official 0.0998, ours 0.0871 [-0.0160, -0.0087] on held-out dates; the warm months are in section 25.

**The map's snow faded on rain's scale** (`mapfade.py`; live 2026-12-23). Toward snow the map's chance becomes the mean of the logits of its own and the corrected
one, drawn solid from 10 to 50% as rain is, in place of 2 to 15% on its own chance. Chosen on 11 development dates, scored once on 8 held-out dates,
145 to 330 minutes, mostly snow, 21,525 reports; now / faded:

| Against | Area drawn / observed | Found | False | Overlap (CSI) | Squared error |
|---|---|---|---|---|---|
| Station reports | 1.70 / 1.18 | 0.88 / 0.72 | 0.48 / 0.39 | 0.483 / 0.494 [-0.032, +0.029] | 0.342 / 0.243 [-0.130, -0.068] |
| Radar precipitation flag | 2.27 / 1.57 | 0.92 / 0.82 | 0.60 / 0.48 | 0.391 / 0.467 [+0.051, +0.086] | 0.394 / 0.227 [-0.215, -0.123] |

Better in area, false alarms and squared error against both, and in overlap against the radar; no better in overlap against the stations. It finds less: of
the snow reported, 11% is not drawn at all (now 4%) and 13% is faint (now 5%). Two dates overlap clearly less (2025-01-15, 0.42 to 0.28; 2026-11-15,
0.25 to 0.17). Mixed rain and snow: overlap 0.324 / 0.317 [-0.013, -0.004]. The owner chose to build it.

Built in `pipeline/field.py` (`snow_mix` in field.json), from the hourly NBM file's `snow.bin`; without that file the images are the same as before, byte
for byte. On the run of 2026-12-22 22:52: snow drawn half solid or more with an hour's chance under 10%, 66% on the live site, 17% with the corrected hours,
1.6% with the fade; rain unchanged but for rounding (at most 6% in strength, at cells with a trace of snow). Over 34 winter runs (`mapgate.py`): 0 to 13%, 0%
in most; correlation 0.49 to 0.94; nothing drawn at a chance of 60% or more, at most 6%. So the gate (`pipeline/fieldcheck.py`) now judges snow by the
limits it has for rain.

**The faded map against the official forecast and NOAA's models** (`official_map_get.py`, `official_map.py`; the same reports). The official hourly weather
grid (NDFD) is archived; it gives words, taken as slight chance 20%, chance 40%, likely 65%, certain 90%. "Adjusted": each word as often as snow was
reported with it on development dates (13, 30, 46, 74, 83%). Held out:

| | Squared error of the chance | Area drawn / observed | Found | False | Overlap | Squared error as drawn |
|---|---|---|---|---|---|---|
| Faded map | 0.1885 | 1.18 | 0.72 | 0.39 | 0.494 | 0.243 |
| Map now | 0.1924 | 1.70 | 0.88 | 0.48 | 0.483 | 0.342 |
| Official words, drawn with the same fade | 0.2061 [+0.0018, +0.0284] | 1.21 | 0.71 | 0.41 | 0.476 | 0.253 |
| Official words, adjusted | 0.1948 [-0.0119, +0.0185] | 1.45 | 0.79 | 0.46 | 0.475 | 0.279 |
| HRRR precipitation, yes or no | | 1.41 | 0.77 | 0.45 | 0.470 | 0.356 |
| NBM 1-hour chance | 0.2596 [+0.0473, +0.0897] | 0.52 | 0.40 | 0.23 | 0.357 | 0.257 |

Intervals are the difference from the faded map. It is about equal to the official forecast in snow: ahead of the words as they are on held-out dates (not on
development dates, 0.1849 against 0.1911 [-0.0126, +0.0230]), level once they are adjusted (development 0.1810, slightly better than ours).

**Open.**
- High chances of snow in hours 2 to 5 are still too high on held-out dates: 50 to 70% stated, 43% snowing (development 57%).
- The map and the hours are still two fits in snow; 12% of the places above remain.
- Days are still too low in snow. A formula from the hours together (the `span` fit of `days.py`) scored 0.1260 to 0.1277 held out against 0.1759; not built.
- The next hour with the radar wet keeps one rate (45%) for rain and snow; it was snowing at 66% of those reports.

## Open questions this research leaves

1. Do satellite cloud-top cooling, lightning, surface stations or terrain height improve the radar baseline? (Add features to `hgb`, measure the change.)
2. Does `hgb` hold up trained on all hours and seasons?
3. Does the radar baseline predict rain arrival at a point, scored against gauges?
4. How does it compare with NOAA's own nowcast products in the same bucket?
5. Coastal and offshore observations in the hourly correction: tested in section 14 (no gain at coastal land stations).

## Reproducing

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
export WW_DATA=$PWD/data            # downloads and results go here (git-ignored, about 8 GB)
cd research
python3 fetch_mrms.py dev           # 912 frames, about 10 minutes
python3 fetch_mrms.py A             # 468 frames
python3 nowcast.py persist,dis4,dis2,fb4,dis4s results.json dev
python3 nowcast2.py A 'tr,trpm@{"c":0.04}' resultsAown.json
python3 nowcast2.py A sprog resultsAsprog.json   # about 15 minutes
python3 hgb.py train && python3 hgb.py eval A resultsAhgb.json
python3 nowcast.py persist,dis4,dis4s resultsA.json A
python3 compare.py resultsA.json,resultsAown.json,resultsAhgb.json,resultsAsprog.json dis4s 'sprog;trpm@{"c":0.04};hgb;persist'
```

Premise tests (section 16; about 2.5 GB downloaded, about an hour):

```bash
python3 premise_precip.py stations && python3 premise_precip.py metar && python3 premise_precip.py mrms && python3 premise_hrrr.py
python3 premise_report.py && python3 premise_p3.py && python3 premise_p3.py --no-hrrr && python3 premise_p4.py
python3 premise_arrival.py 20261205 20261211
```

Cleaner labels (section 29; about 5 minutes):

```bash
WW_DATES=$WW_DATA/premise/dates_all.txt python3 present_labels.py --json $WW_DATA/premise/present_labels.json
python3 type_one.py --json $WW_DATA/premise/type_one.json       # section 30, about 10 minutes
```

Western snow checks (section 18; about 20 minutes for the inputs, about 25 for the checks):

```bash
python3 premise_extra.py
python3 -c "import premise_precip as P; print(' '.join(P.DATES))" > $WW_DATA/premise/dates_winter.txt
WW_DATES=$WW_DATA/premise/dates_winter.txt python3 premise_west.py
```

The MRMS flag on 4.4 km cells and the held-out test (sections 19 and 20; the summer and held-out dates first need `premise_precip.py
metar|mrms`, `premise_hrrr.py` with those dates, and `pipeline/present.py static $WW_DATA/premise/stations.json $WW_DATA/present/static.npz`):

```bash
python3 flag_block.py fetch && WW_DATES=$WW_DATA/premise/dates_winter.txt python3 flag_block.py report
WW_DATES=$WW_DATA/premise/dates_all.txt python3 present_heldout.py
WW_DATES=$WW_DATA/premise/dates_all.txt python3 present_train.py --hour-old
```

Cloud forecast (section 12; about 4 GB downloaded per set, about an hour per set on four cores):

```bash
python3 clouds.py run dev && python3 clouds.py report dev        # with the HRRR hand-over variants
python3 clouds.py run devsig && python3 clouds.py report devsig  # motion smoothing
python3 clouds.py run test && python3 clouds.py report test      # held out, once
```

Model displacement (section 4; about 4 GB, 15 minutes to download, 10 to 20 minutes per run on four cores):

```bash
python3 fetch_hrrr.py dev && python3 fetch_hrrr.py A
python3 displace.py qm                  # fixed value mapping from the development dates
S='{"sig":16,"ds":4,"tau":6}'
python3 displace.py A "persist;extrap;hrrr;hrrrqm;shift@$S;shiftpm@$S;blend@{\"sig\":16,\"ds\":4,\"tau\":6,\"tb\":3,\"amp\":\"now\",\"match\":1}" dispA.json
python3 compare_disp.py dispA.json hrrr "extrap;hrrrqm;shift@$S;shiftpm@$S"
```

The committed results are `results/dispA.json.gz` (held out) and `results/dispDev.json.gz` (all development runs); `compare_disp.py` reads them directly.

Temperature error (section 5; station observations take about 40 minutes because the IEM archive is read one request at a time):

```bash
python3 fetch_temps.py stations && python3 fetch_temps.py obs
python3 fetch_temps.py models dev && python3 fetch_temps.py models A
python3 tempcorr.py run A 'nbm:raw;nbm:static;nbm:own@{"fit":1};nbm:field@{"sig":50,"k":0,"loo":1,"fit":1}' tempA.json
python3 tempcorr.py summary tempA.json nbm:raw 'nbm:static;nbm:own@{"fit":1};nbm:field@{"sig":50,"k":0,"loo":1,"fit":1}'
```

Committed results: `results/tempA.json.gz` (held out), `results/tempDev.json.gz` (development runs), `results/tempA_fit.json` (the fitted weights,
from development dates).

Combining models and stations, and snow and cloud (sections 6 and 7; snow data about 30 minutes to download; each run about 15 minutes):

```bash
python3 fetch_snow.py dev && python3 fetch_snow.py A
python3 tempstack.py tempstackA.json
python3 tempstack.py summary tempstackA.json nbm 'own;own+near;own+near+models;station-gbm;near;near+models;between-gbm'
python3 tempstack.py tempsnowA.json snow
python3 tempstack.py summary tempsnowA.json between-gbm@snow 'between-gbm+snow@snow;between-gbm+cloud@snow'
```

Committed results: `results/tempstackA.json.gz` and `results/tempsnowA.json.gz` (held out; `summary` reads them directly).

Dew point, wind and gusts (section 8; observations about 40 minutes, models about 20 minutes; each run about 15 minutes):

```bash
python3 fetch_vars.py obs && python3 fetch_vars.py models dev && python3 fetch_vars.py models A
python3 tempstack.py var_dptA.json var=dpt          # also var=wind, var=gust
python3 tempstack.py summary var_dptA.json nbm 'near+models;between-gbm+cloud;station-gbm+cloud'
```

Committed results: `results/var_dptA.json.gz`, `results/var_windA.json.gz`, `results/var_gustA.json.gz` (held out).

The surface-array experiment is `fetch_asos.py`, `array.py`, `events.py`, `arrivals.py`, `radar.py`, `radar_an.py`.

Section 9 (official forecast, second year, more training days, ECMWF; NDFD about 45 MB per issue time, ECMWF about 12 MB):

```bash
python3 fetch_ndfd.py A
python3 tempstack.py nws_tempA.json var=temp ndfd       # also var=dpt, var=wind
python3 tempstack.py summary nws_tempA.json nws 'nbm;between-gbm;station-gbm'
WW_YEAR=2024 python3 fetch_vars.py obs && WW_YEAR=2024 python3 fetch_temps.py obs
python3 fetch_temps.py models B && python3 fetch_vars.py models B && python3 fetch_snow.py B
python3 tempstack.py year2024_tempB.json var=temp set=B   # also var=dpt, var=wind
python3 tempstack.py summary year2024_tempB.json nbm 'between-gbm+cloud;between-gbm-nogeo+cloud;station-gbm+cloud'
python3 fetch_temps.py models dev2 && python3 fetch_vars.py models dev2 && python3 fetch_snow.py dev2
python3 tempstack.py train48_tempA.json var=temp train=dev+dev2
python3 fetch_ecmwf.py dev && python3 fetch_ecmwf.py A
python3 tempstack.py ec_tempA.json var=temp ec
python3 tempstack.py summary ec_tempA.json between-gbm+cloud 'between-gbm+cloud+ec'
WW_YEAR=2026 python3 fetch_vars.py obs && WW_YEAR=2026 python3 fetch_temps.py obs
for s in C devC; do python3 fetch_temps.py models $s && python3 fetch_vars.py models $s && python3 fetch_snow.py $s; done
python3 fetch_ndfd.py C
python3 tempstack.py nbm5_temp_train2026C.json var=temp set=C train=devC ndfd     # train=dev for the 2025-trained run
```

Section 13 (days 1 to 3; NBM about 80 MB per issue time, NDFD about 135 MB):

```bash
python3 dayahead.py nbm A && python3 dayahead.py nbm dev19 && python3 dayahead.py ndfd A
python3 dayahead.py score
python3 dayahead.py nbm C && python3 dayahead.py ndfd C && python3 dayahead.py score C
python3 dayahead.py score spread
python3 hilo.py obs && python3 hilo.py nbm && python3 hilo.py ndfd && python3 hilo.py score
python3 coastal.py sites && python3 coastal.py nbm && python3 coastal.py obs && python3 coastal.py score
python3 satellite.py fetch && python3 satellite.py score
python3 consensus.py blend && WW_IEM_PAUSE=0.3 python3 consensus.py download && python3 consensus.py mos cached && python3 consensus.py score
python3 mosspread.py && python3 mosspread.py mav
python3 hilo2.py                   # needs the hilo_ files above and the mos_raw cache
python3 winter13.py obs && python3 winter13.py tables && python3 winter13.py score && python3 lowcheck.py && python3 westlows.py
python3 lowtonight.py prep && python3 lowtonight.py run
python3 cloudlows.py fetch && python3 cloudlows.py run
python3 days13_config.py           # the wind table and MOS station list of pipeline/days13.json
python3 dayahead.py nbm dev2C && python3 dayahead.py ndfd dev2C && python3 mlday.py fetch && python3 mlday.py score && python3 mlday.py wind
```

Committed results: `results/dayahead.json.gz`, `results/dayahead_C.json.gz`, `results/dayahead_spread.json.gz`, `results/hilo_C.json.gz`, `results/coastal_C.json.gz`, `results/satellite_C.json.gz`, `results/blend_C.json.gz`, `results/consensus_C.json.gz`, `results/mosspread_C.json.gz`, `results/mosspread3_C.json.gz`, `results/hilo2_C.json.gz`, `results/winter13.json.gz`, `results/lowcheck.json.gz`, `results/westlows.json.gz`, `results/lowtonight_A.json.gz`, `results/cloudlows.json.gz`, `results/mlday_C.json.gz`, `results/mlday_wind_C.json.gz`, `results/nws_*A.json.gz`, `results/year2024_*B.json.gz`, `results/train48_*A.json.gz`, `results/ec_*A.json.gz`,
`results/nbm5_*C.json.gz`.

Section 21 (learned precipitation type):

    WW_DATES=../data/premise/dates_all.txt python3 ptype_heldout.py --json ../data/premise/ptype_heldout.json
    WW_DATES=../data/premise/dates_all.txt python3 ptype_train.py     # after present_train.py --hour-old; adds model['type']

Section 22 (freezing rain and sleet):

    python3 fzra_data.py select                   # reads StormEvents_details-*.csv.gz (NCEI, 2023 on) put in ../data/fzra; writes dates.json
    python3 fzra_data.py fetch                    # HRRR fields per date
    python3 fzra_data.py metar                    # station reports, one request at a time
    python3 fzra_heldout.py --json ../data/fzra/fzra_heldout.json
    python3 fzra_train.py                         # after ptype_train.py; adds model['ice']

Section 24 (chance of precipitation, held-out), from the repository root:

    python3 pipeline/score_pop.py data/popheld/out --stations data/backfill/stations.json --p01 data/premise/p01 \
      --days 20250115,20250215,...,20251215,20260515,...,20261115 --md research/results/pop_heldout.md

Section 23 (type at 2 to 6 hours):

    python3 fzra_leads.py fetch                   # HRRR forecast hours 3, 5, 7 at the stations
    python3 fzra_leads.py frzr                    # the freezing rain totals one forecast hour earlier
    python3 fzra_leads.py test --json ../data/fzra/fzra_leads.json

## 54. Summer storms on the map after 2 hours: the chance with the time of year (2026-12-23): passes on held-out dates; live

Section 51 left summer storms under-drawn. Measured again on the 44 development runs, against the MRMS flag, 130 to 300 minutes: from May to September the field's chances add up to 0.76 to 0.82 of the
rain area (0.98 to 1.06 in the other months), and the area drawn half solid or more is 0.64 to 0.68 of it. Where 30 to 50% was stated it rained at 46% in summer and 36% in the rest of the year: one fit for all months splits
the difference.

**Method** (`research/onefield/sf.py`, `season_sh.py`, `season_su.py`). The logit of the chance again through a fit on it, on s = -cos of the day of the year (1 in late July, -1 in late January) and on their product; rain
only (the share that is not snow). 2.8 million points of the 44 runs at 160 to 300 minutes, months left out in turn: Brier in summer -1.4%, other months -0.3%, chances over rain 0.81 to 0.98 and 0.95 to 1.01. Local hour of day, the
NBM chance and the HRRR nearby, each by season, added nothing, so they are left out.

**Held out**, the 15ths, 43 runs at 160 and 240 minutes, scored once with the choice fixed (the field itself had been scored on these runs before):

| | Brier | CSI, half solid or more | FSS 31 km | Chances over rain | Area over rain |
|---|---|---|---|---|---|
| May to September, 5 days | 0.03020 / 0.02969 [-0.00073, -0.00028] | 0.275 / 0.303 [+0.016, +0.045] | 0.604 / 0.627 [+0.006, +0.048] | 0.77 / 0.94 | 0.60 / 0.82 |
| Other months, 9 days | 0.04527 / 0.04504 [-0.00043, -0.00005] | 0.410 / 0.410 [-0.001, +0.001] | 0.671 / 0.673 [+0.000, +0.002] | 1.03 / 1.05 | 1.47 / 1.47 |

**Limits.** Five summer days. It makes storms already foreseen more solid; it does not bring the ones that are not: in summer 40% of the area of 40 dBZ and more lies where no color is drawn (chance under 10%), because
scattered storms rise where neither the radar nor the HRRR has them. The first 2 hours are not touched. The hours' own chances (section 49) were not refitted by season.


## 55. How strong the rain is at the place: the spot, not the strongest cell near it (2026-12-23): passes on held-out dates; live

The written "light, moderate, heavy" now and the solid bars of the 90-minute strip read the 4.4 km radar frames, whose cells hold the strongest of their 4 x 4 cells of 1 km. The map shows the spot. On the
run of 2026-12-23 19:14Z the words agreed at 84 to 88% of the spots with rain or snow, and where the text said heavy rain the map did at 30%.

**Method** (`research/spotdbz.py`). At random spots with echo, the level (rain: 30 and 40 dBZ; snow: 20 and 30) of each kind of cell value against the 1 km MRMS composite of the moment, now and with the
nowcast's own motion to 30 and 60 minutes. Development, 24 moments on the 8th and 22nd: the middle value of the 16 cells had the right level most often now (95.6%; mean 95.5, sixth strongest 95.2, strongest
87.7). Chosen: the middle value.

**Held out**, the 15ths of 2025 at 03Z and 21Z, 24 moments, scored once. Right level, strongest cell / middle value, and the difference with its 95% interval over moments:

| | Now | 30 minutes | 60 minutes |
|---|---|---|---|
| Rain's levels | 88.2 / 95.9%, +7.6 [6.5, 8.7] | 83.2 / 89.0%, +5.8 [4.7, 7.0] | 78.6 / 85.6%, +7.0 [5.4, 8.5] |
| Snow's levels (all echo) | 72.4 / 89.0%, +16.6 [15.7, 17.5] | | 54.6 / 62.1%, +7.6 [6.6, 8.5] |

Heavy rain said and real, now: 39% / 82%. Heavy rain that was real and said: 100% / 69%. May to September, now: 84.7 / 94.3%. With it the text agrees with the map at 95 to 97% of the spots, now to 90 minutes, on
the run above.

**Live** in `pipeline/nowcast.py` (`spot`, the images `spot/`) and `pipeline/soon.py` (`at`). Everything else is as before: wet or dry, the chances, the amounts, and the strip's light bars (the strongest within
2 cells).

**Limits.** The truth is the radar itself, not a gauge. The middle value says heavy less often than it is (0.84 of the area), as the map does.

## 56. The day's chance of precipitation since launch, and its daily scoring (2026-12-23)

Section 25 chose the chance for a whole day on past dates. The daily scoring since launch compared only the official 12-hour chances with the NBM's, not the day's chance the site shows.

**From now on** the chance shown for each day is kept every morning at the stations (`worker/recordpop.mjs`, the store job, the first version from 11 UTC; `record/pop/YYYYmmdd.json`), built with the Worker's own
code: at six towns it was the live site's for days 1 to 6. `pipeline/score_pop.py` scores it 8 days later against the highest official 12-hour chance touching the day (`days_shown` in `scores/pop/summary.json`). Today's
chance is kept without the radar part. The first record is of 2026-12-24, its score of 2027-01-01.

**December so far**, recomputed with the same formula from the NBM run of 06 UTC (not the recorded chances; days from 06 UTC to 06 UTC), mornings of December 5 to 15. Brier score, ours / official, and the difference
with its 95% interval over mornings:

| Day | Rows | Ours / official | Ours minus official |
|---|---|---|---|
| rest of today (without the radar) | 24,240 | 0.0926 / 0.1083 | -0.0157 [-0.0221, -0.0098] |
| 1 | 21,793 | 0.1000 / 0.1240 | -0.0240 [-0.0369, -0.0125] |
| 2 | 21,815 | 0.0987 / 0.1194 | -0.0207 [-0.0318, -0.0105] |
| 3 | 21,698 | 0.1047 / 0.1104 | -0.0056 [-0.0172, +0.0060] |
| 4 | 21,721 | 0.1087 / 0.1106 | -0.0019 [-0.0091, +0.0057] |
| 5 | 21,723 | 0.1105 / 0.1086 | +0.0019 [-0.0082, +0.0131] |
| 6 | 21,128 | 0.1141 / 0.1141 | +0.0001 [-0.0055, +0.0054] |
| 1 to 6 | 129,878 | 0.1061 / 0.1145 | -0.0084 [-0.0102, -0.0068] |

Better to day 2, no clear difference from day 3 on in these mornings (section 25's held-out dates: better on every day to 6). In the middle ours was too low: 35 to 44% verified 50%, 45 to 54% 60%; the official one
was too high from 75% (75 to 84% verified 67%). Eleven neighboring mornings are few, and their days overlap.

**A fix to the truth:** a day counts, wet or dry, only when at least 90% of its hours were reported. Before (section 25 too), a day with missing reports still counted when an hour was wet; on 2026-12-16, 22 to 01 UTC,
few stations reported anywhere, which left mostly wet stations for that day.

## 57. One calculation for the map after 2 hours and the hours (2026-12-25): passes on held-out dates

**Why.** On 2026-12-25 from 16:14 to 17:08 UTC the map stood still at 16:08 while the written forecast moved on. The map after 2 hours (section 51) and the chance of the hours H+2 to H+5 (section 49) were separate fits on different inputs; the
check that compares them (`pipeline/fieldcheck.py`) failed, took the later field out of the run, and the map's picture cannot be made without it. (The check only reports since the same day.)

**Method** (`research/onehour/`). The hour's chance is made from the map's own chance P (`pipeline/field.py`): a logistic on the logits of its mean and its highest value over the hour's frames, and, for the part of H+2 before 2 hours, of the
estimate the map draws there within 2 cells. Two sets of weights joined by the share of snow: rain for a measured 0.01 in, snow for precipitation falling at the hourly report (section 53). Weights are held at 0 or more, so a stronger map never
gives a lower hour. The real pipeline was rerun at 64 past times. Development: 21 dates (the 8th and 22nd, January to December 2026), 42 runs, 331,412 station hours. Held out: 11 dates (the 15th), 22 runs, 173,427, scored once.

| Brier score, held out | Live (sections 49, 53) | One calculation | Difference, 95% |
|---|---|---|---|
| All | 0.03222 | 0.03137 | [-0.00159, -0.00019] |
| Rain | 0.02777 | 0.02735 | [-0.00110, +0.00002] |
| Snow | 0.06386 | 0.05999 | [-0.00753, -0.00018] |

At a chance of 50%, held out, live / one: CSI 0.367 / 0.386, POD 0.441 / 0.469, FAR 0.314 / 0.313, bias 0.64 / 0.68. The stated chance moves by 1.7 points on average, by more than 10 at 4% of places. Development: 0.02902 / 0.02837 [-0.00150, -0.00004]. Where the map is half solid or more over the hour, the hour was under 10% at 0.9% of rain and 0.6% of snow places, now at none; half solid all hour (P 0.3) gives at least 23% for rain and 37%
for snow. The NBM's hourly chance as a further input scored slightly better on development dates (0.02814) and was left out: P holds it already, and it could pull the hour away from the map again. P used as the hour's chance itself is as good in snow
but too low at the low end (5 to 10% stated, 16% observed).

## 58. The motion of the map after 2 hours (2026-12-25): measured on the map as drawn, passes on held-out dates

**Why.** 5 of 30 runs on 2026-12-25 were refused because storms were not where the motion takes them ("storms jump", `pipeline/radarfield.py` steady). The radar carried on and the HRRR often have a storm in different places; as the shares change, the
drawn storm goes from the one to the other, and the motion file, the mean of the two sources' own motions, left that out.

**Lining the two up before they are joined was tried first** (`research/one_place/`): the gap measured at 2 hours, both brought to one place, four settings. 42 development runs, 210 to 330 minutes: CSI 0.310 / 0.313, FSS 31 km 0.629 / 0.630, Brier
score 0.0340 / 0.0341, the storms' movement no nearer the real one (off by 23.1 / 25.2 km/h in the mean) and no more even. Not built. The drawn storms already move at the real speed (median 35 km/h, the radars 36), so what was wrong was the motion file.

**Method** (`field.drawn_motion`): between every two frames, what the sources' motion misses is measured on the frames themselves and added. A frame hidden and made again from its two neighbors (`research/drawn_motion/test.py`), mean error of what is
drawn: development 1.027 / 0.984 [-0.057, -0.031], better in 38 of 42 runs; held out 1.047 / 1.010 [-0.049, -0.024], better in 19 of 22. Storms off the motion, 90th percentile: 25 / 16 and 25 / 18 km/h. A refused run of the day (15:58 UTC): 11 km
off before, 3 km after (limit 8). Where and how strongly storms are drawn at each frame does not change; only how the picture goes from one frame to the next.

## 59. Hawaii: what there is for a radar map (2026-12-25, a first look; two to five days, not a held-out test)

**Corrected the same day.** The first version of this section said that NOAA's combined radar for Hawaii shows nothing. That was a fault in the scripts: its grid is 0.005 degrees, the other regions' 0.01, and open sea was read in place of the islands.

- **NOAA's combined radar (MRMS HAWAII: the products the lower 48 uses, every 2 minutes) sees the rain.** Routine airport reports with precipitation (5 days, every 4 hours, 43): an echo of 10 dBZ within about 10 km at 77% (cleaned) and 93% (raw); without (286) 28% and 86%.
  The same count: Alaska 29% (682 reports), the lower 48 (four states) 89%; Puerto Rico had no rain to count. (`research/hawaii/sees.py`)
- **The Weather Service's products of the four radars, put together ourselves, do no better.** The same reports, within 3 km, rain reported / none: the rain rate of 0.1 mm/h (DPR, `official.py`) 52% / 2% (2026-12-24 and 25) and 25% / 9% (2026-11-08); NOAA's combined
  radar, 10 dBZ (`both.py`) 50% / 2% and 22% / 7%. So the combined radar is the source: the same files and code as the lower 48. What both miss is mostly drizzle. The other grids are 0.01 degrees, as read. Alaska (`alaska.py`, 2026-12-24 and 25, 72 reports with precipitation within 400 km of a radar): an echo of 10 dBZ within 10 km in the combined radar and in the nearest radar itself alike, 25% and 25% at 60 to 120 km, 22% and 22% at 120 to 230, none past 230: the radars do not reach most of it, the combined radar is not at fault.
- **The estimate where no radar sees.** RRFS: every hour, 2.5 km over Hawaii and Puerto Rico, 3 km over Alaska, 15-minute steps, out after about 1.4 hours; NOMADS keeps two days and there is no archive found. Against the airports, 2 to 6 hours ahead (15 runs, 648
  pairs, rain at 9%), telling rain from dry (0.5 none, 1 perfect): RRFS echo within 10 km 0.67, GFS 0.78, the NBM's hourly chance 0.71. Too few to choose by. (`first.py`, `models.py`)
- **Alaska again, at any strength and with NOAA's other products** (`alaska2.py`, 2026-12-24 and 25, every 6 hours, 375 reports with precipitation; the count above asked for 10 dBZ, too much for light snow). Within about 10 km, reported / dry: MRMS precipitation flag 63% / 22% to 120 km from a
  radar, 35% / 17% at 120 to 230, none past 230. The multi-sensor hourly amount (`MultiSensor_QPE_01H`, radar with gauges and a model where no radar sees) 51% / 11%, 43% / 14% and, past 230 km, 29% / 13%. So the radars see Alaska's snow better than first said near them, and NOAA has a filled
  product for the rest; over half of these reports are past 230 km.

## 60. The Hawaii picture on a year of days (2026-12-26): to 2 hours it passes; the later hours as first built fail

`research/hawaii/accuracy.py`, `later_year.py`. 2026, four times a day. Development: the 8th and 22nd (96 cases, 24 days); held out: the 15th (48 cases, 12 days), scored once. Truth: the MRMS precipitation flag of that time on 2 km cells (what the radars see, not what reaches
the ground). Brier score x 1000, 95% intervals over days, against the baseline.

**To 2 hours: the newest scan carried along the storms' motion, spread with time** (fitted on development dates: a logistic on the share within a spread of 4 to 16 km and within 40 km; `results/hawaii_fit.json`). Held out:

| Minutes | Scan left where it is | First guess | Fitted | CSI at 30%: left / fitted | POD, FAR, bias of the fitted | FSS 30 km: left / fitted |
|---|---|---|---|---|---|---|
| 15 | 18.0 | 10.2 | 9.4 [-14.9, -3.7] | 0.54 / 0.65 | 0.82, 0.24, 1.08 | 0.937 / 0.941 |
| 30 | 22.2 | 12.9 | 12.2 [-17.1, -4.3] | 0.47 / 0.56 | 0.75, 0.31, 1.09 | 0.883 / 0.878 |
| 60 | 27.0 | 17.2 | 16.0 [-18.2, -5.0] | 0.39 / 0.46 | 0.67, 0.40, 1.12 | 0.793 / 0.767 |
| 120 | 31.8 | 22.0 | 20.7 [-17.4, -5.5] | 0.33 / 0.35 | 0.54, 0.50, 1.09 | 0.700 / 0.633 |

From 60 minutes on the neighborhood score is a little under the scan left alone: the spread chance crosses 30% in smoother shapes.

**2 to 6 hours.** The first guess (half the RRFS, half the NBM's hourly chance) cannot be scored on the year, since RRFS files are kept for two days. On those two (nearly dry: falling at 0.12%) it stated 30% or more at 111,599 places and nothing fell at any. With the NBM alone in its place, on the year,
it is worse than one chance for all places. What is archived, held out:

| | 150 to 180 min | 240 to 360 min | CSI, drawing as much as fell |
|---|---|---|---|
| One chance for all | 30.7 | 30.6 | 0.03 / 0.03 |
| NBM hourly chance | 28.8 [-5.7, +0.6] | 28.4 [-6.4, +0.3] | 0.11 / 0.12 |
| GFS | 27.3 [-8.8, -0.1] | 27.1 [-9.3, -0.2] | 0.18 / 0.19 |
| Radar carried to 2 hours, spread 40 and 90 km | 21.6 [-18.4, -1.9] | 22.9 [-17.3, -1.4] | 0.33 / 0.29 |
| All of them | 21.2 [-19.3, -2.0] | 22.1 [-19.1, -1.7] | 0.34 / 0.31 |

So around Hawaii where the radar has showers now says more about 3 to 6 hours ahead than the models do. Weights: `results/hawaii_later.json`. The RRFS is left out until enough of its runs have been kept to test it.

## 61. Hawaii's hours made from its map (2026-12-26): far fewer contradictions; the score is better but does not quite pass

`research/hawaii/hours.py`. The chance of each hour H+1 to H+5 from the map's own chance (its mean and highest value over the hour), without and with the NBM's hourly chance as an input, against the NBM's hourly chance alone (standing for what the site says in Hawaii now;
the store itself was not scored). Truth: 0.01 in measured in the hour at 12 airports. Weights from the 8ths and 22nds of 2026 (23 days, 5,108 station hours; `results/hawaii_hours.json`). Held out: the 15ths of 2026, then, 12 days being too few to tell, the 15ths of 2025 with the same weights (chosen after seeing the first set).

| Brier score, held out | NBM | Map alone | Map with the NBM |
|---|---|---|---|
| 2026 (12 days) | 0.0804 | 0.0823 [-0.0162, +0.0160] | 0.0752 [-0.0183, +0.0040] |
| 2025 (12 days) | 0.0400 | 0.0349 [-0.0126, -0.0007] | 0.0351 [-0.0103, -0.0015] |
| Both (24 days, 5,474 station hours) | 0.0601 | 0.0585 [-0.0112, +0.0067] | 0.0551 [-0.0119, +0.0002] |

Both sets at 30%, NBM / map with the NBM: CSI 0.252 / 0.255, POD 0.44 / 0.33, FAR 0.63 / 0.46, bias 1.21 / 0.61. By the rule (an interval without zero) it does not pass on all days together, by a hair.

**Against the map.** Hours in which the map draws nothing all through and the words say 30% or more: NBM 5.5%, 6.2% and 3.1% of such hours (development, 2026, 2025); map with the NBM 0.3%, 0.4% and none; map alone none. It measured rain in 3 to 7% of the hours the map is empty.

`region.py --at` took model runs that were not out yet at the past time; it no longer does (72 minutes for the NBM, 270 for GFS). `built.py`'s scores past 2 hours were made before that and are too good; section 60's are not affected.

## 62. Hawaii again, 50 new days with the rain gauges (2026-12-26): the hours from the map fail, because the radar misses half of the rain

`research/hawaii/gauges50.py`. Dates, rules and weights fixed before any score: the 3rd and 26th of each month, 2024-11-26 to 2026-12-03; 200 moments, 12 airports and 150 other gauges (IEM HI_DCP; their hours are stamped as the airports', checked against the radars' hourly rain on development days); 129,759 station hours.

| Brier score | NBM | Map alone | Map with the NBM (section 61's weights) |
|---|---|---|---|
| All places | 0.0622 | 0.0717 [+0.0047, +0.0154] | 0.0650 [-0.0000, +0.0060] |
| 12 airports | 0.0349 | 0.0355 [-0.0018, +0.0030] | 0.0331 [-0.0037, +0.0000] |
| 150 gauges | 0.0646 | 0.0750 [+0.0051, +0.0167] | 0.0679 [+0.0002, +0.0067] |

At 30%, all places, NBM / map with the NBM: POD 0.39 / 0.10, FAR 0.59 / 0.33, CSI 0.251 / 0.098, bias 0.95 / 0.15. The map was empty in 97% of the hours, and it rained in 7.2% of those. **Not used.** A held-out case made again by this script gives section 61's values exactly.

**Why** (`seen`, on the 14 rainiest of the 50 days, after the score). When a gauge measured 0.01 in or more, NOAA's radar rain within 2 km had 0.01 in or more in 46% of the hours: 34% at 0.01 in, 45% to 0.04, 55% to 0.09, 64% above; when the gauge was dry, 7%. The rain it misses is mostly light.

**What this changes.** Section 60 took what the radar sees later as the truth. It stands as a test of where the radar's showers go, not of where it rains; "the radar says more about 3 to 6 hours than the models" holds for what the radar will see only. For rain at the ground the NBM is better. A map of Hawaii that agrees
with the words has to show the rain the radar misses, from the gauges and the NBM, and be tested against gauges.

The 50 days have now been used; a next version is fitted on the 8ths and 22nds and needs other days for its test. `config/stations.json`, which every correction by stations reads, holds the lower 48 only.

## 63. The chance of rain at the ground in Hawaii, with the gauges (2026-12-26): passes on 48 new days

`research/hawaii/ground.py`. Truth: 0.01 in or more in the hour at 162 gauges and airports, each predicted from the *others* only, as a place without a gauge. Inputs: the NBM's hourly chance; the radar's showers carried along (section 60's chance, its mean and highest value over the hour); the share of the gauges
around that measured rain in the last known hour (within about 8, 25 and 60 km), the last 3 and 24 hours, and the last 30 days. Only gauges that NOAA's live feed carries are inputs (HADS: 135 of the 143 reporting on 2026-12-26, newest report 10 to 70 minutes old), and only hours that ended 75 minutes or more before. The chance is the
mean of a logistic and of boosted trees, both held so that more rain around never lowers it.

Development: 74 days (the 50 of section 62, and the 8ths and 22nds of 2026), days left out in turn: NBM 0.0733, this 0.0687 [-0.0059, -0.0034]. **Test, once, on days fixed before (the 11th and 19th of every month of 2025 and 2026; 48 days, 124,889 station hours):**

| Brier score | NBM (now) | With radar and gauges | Difference, 95% |
|---|---|---|---|
| All | 0.0768 | 0.0717 | [-0.0065, -0.0037] |
| H+1 | 0.0771 | 0.0695 | [-0.0103, -0.0052] |
| H+2, H+3 | 0.0769 | 0.0721 | [-0.0065, -0.0033] |
| H+4, H+5 | 0.0765 | 0.0725 | [-0.0055, -0.0024] |
| Airports alone | 0.0499 | 0.0466 | [-0.0050, -0.0018] |

At 30%: CSI 0.260 / 0.280, POD 0.40 / 0.39, FAR 0.57 / 0.51, bias 0.92 / 0.80. Stated and fell: 7 / 8%, 14 / 16%, 24 / 28%, 38 / 40%, 59 / 60%, 82 / 71%. The gauges stand on land; over the sea nothing can be measured, so there it is untested. FSS is not given: the truth is points, not a field.

## 64. Hawaii's chance with the newest reports, and the words read from the map (2026-12-26): passes on 48 more new days

`research/hawaii/fresh.py`. Section 63's inputs, and what is known at the moment itself: whether each gauge measured 0.01 in or more in the hour to its newest report (a gauge sends its reports once an hour at a minute of its own; what had been sent 10 minutes before counts), within about 8, 25 and 60 km, and whether the airports report rain now, within
25 and 60 km. Fitted on all 122 days used before; the same two methods. **Test, once, on days fixed before (the 6th and 17th of every month of 2025 and 2026; 48 days, 124,672 station hours):**

| Brier score | NBM | Section 63 | With the newest reports | Against section 63, 95% |
|---|---|---|---|---|
| All | 0.0882 | 0.0815 | 0.0804 | [-0.0017, -0.0004] |
| H+1 | 0.0881 | 0.0782 | 0.0765 | [-0.0025, -0.0009] |
| H+2, H+3 | 0.0874 | 0.0801 | 0.0790 | [-0.0018, -0.0004] |
| H+4, H+5 | 0.0891 | 0.0845 | 0.0837 | [-0.0014, +0.0000] |

At 30%, NBM / this: CSI 0.269 / 0.316, POD 0.44 / 0.47, FAR 0.59 / 0.50, bias 1.05 / 0.94. Stated and fell: 7 / 8%, 14 / 16%, 24 / 25%, 39 / 41%, 59 / 56%, 78 / 79%. At the 12 airports alone it is not better than section 63 (0.0464 / 0.0457 [-0.0002, +0.0015]); it is ahead of the NBM's 0.0482 there on the score alone (no interval of its own).

**Rain at an airport now** is drawn on the map about 4 km around it and fades as such rain does (2 years, 12 airports, the test days left out): still raining after 20 minutes 87%, 45 minutes 65%, 60 minutes 49%.

**The words** (`worker/index.js` regionPart, `timeline.js` `ground`): the steps to 2 hours from the area's place.bin, the hours from hours.bin, the very numbers the map is drawn from; none of the lower 48's fits apply. 8 places, 40 hours: words and map the same in all. Only `/radar-test/` asks for it (`&pic=2`). The answers of 10 places for every other page are unchanged.

## 65. Hawaii's temperature, dew point and wind corrected by its own stations (2026-12-26): "now" gains, the hours ahead hardly, wind fails at the airports

`research/hawaii/temps.py`. 71 stations (16 airports, 55 others of IEM HI_DCP), the newest NBM run that was out, and at every place the errors of the 24 nearest stations' last reports (RESEARCH 52's kriging, `pipeline/now.py`), times a share for the lead, with the NBM's own error by the time of day. A place is predicted
from the other stations only. A gauge's report counts once it had been sent. Development: 74 days (the 3rd, 8th, 22nd and 26th); **the test, once, on 96 days fixed before (the 6th, 11th, 17th and 19th, 2025 and 2026; 384 moments).** Mean absolute errors; intervals over days against the NBM:

| | NBM | Corrected | The nearest airport's report (what the page shows now; the NBM where none is within 30 km and 300 m) |
|---|---|---|---|
| Temperature now, deg F | 2.13 | 2.05 [-0.11, -0.07] | 2.46 [+0.28, +0.37] |
| at the airports | 1.52 | 1.47 [-0.09, -0.01] | 1.84 [+0.25, +0.38] |
| Dew point now | 2.19 | 2.08 [-0.14, -0.08] | 2.49 [+0.23, +0.38] |
| Wind now, kt | 3.53 | 3.24 [-0.32, -0.25] | 4.04 [+0.45, +0.58] |
| at the airports | 2.33 | 2.56 [+0.16, +0.30] | 2.73 [+0.32, +0.46] |
| Temperature +1, +3, +6, +12 h | 2.12, 2.12, 2.10, 2.13 | 2.03, 2.07, 2.07, 2.08 | |
| Dew point +1, +3, +6, +12 h | 2.20, 2.21, 2.28, 2.28 | 2.08, 2.13, 2.25, 2.26 | |

- **Now:** copying the nearest airport is worse than the NBM alone. On development days even places 10 km or less from the airport are nearer with the correction (temperature within 5 km 2.30 / 1.41, 5 to 10 km 2.69 / 1.63). The nearest station of any kind is worse still (3.33).
- **The hours ahead:** better by less than 0.1 deg F; every interval but the dew point's at 12 hours is clear of zero, and nobody would notice.
- **Wind fails:** better on average only because most stations are not airports and stand in sheltered places or measure lower; at the airports it is worse. Not used.
- Taking each station's usual error off before spreading today's gained 0.02 deg F at most on development days: left out.
- Not tested: a place at a station, with that station's own report. There the report itself should count most.

**What was built, and its own test (the same day).** One formula at a station and away from it: RESEARCH 52's kriging with most of a station's error alike only within 1.5 to 4 km (`pipeline/hawaii_now.json`), so a station counts nearly fully at its own spot and little a few miles off; no shares, no time of day. **The NBM run is the one of two hours before:** the newest run has no hour before its
start, and most reports are older than that, so the test above threw them away (development: temperature away from stations 2.12 / 2.03, at a station 1.78 / 0.99). Wind takes the airports alone and counts only close to them. The test, once, on days fixed before (the 1st and 24th of every month of 2025 and 2026; 47 days, 188 moments; a first version was
scored on the 13th and 28th: 2.51 / 2.09):

| Mean absolute error now | Nearest airport (the page today) | NBM | Built |
|---|---|---|---|
| Temperature, away from stations | 2.49 | 2.15 | 1.99 [-0.56, -0.45] |
| at the airports, each left out | 1.86 | 1.54 | 1.34 [-0.60, -0.45] |
| Dew point, away from stations | 2.52 | 2.21 | 1.99 [-0.62, -0.44] |
| Wind, kt, away from stations | 3.79 | 3.41 | 3.41 [-0.45, -0.31] |
| At a station with its report known, against repeating it: temperature | 1.14 | | 0.98 [-0.18, -0.13] |
| dew point | 1.24 | | 1.15 [-0.12, -0.06] |
| wind at an airport | 2.11 | | 1.83 [-0.36, -0.21] |

Dew point at an airport with its report known: even (0.92 / 0.90). `now_files` in `pipeline/region.py`, `regionNow` in `worker/index.js`; live by the owner's word, 2026-12-26. The hours after now fade back to the forecast as in the lower 48.

**Audit (the same day), development days.** Large misses fall too: temperature over 5 deg F 9.4% (nearest airport) / 6.6% (NBM) / 5.3% (built), over 10 deg F 1.22 / 0.46 / 0.36%; dew point over 10 deg F 2.99 / 2.17 / 1.48%. Two stations were bad: Wheeler AFB's gauge (WAFH1) stands still on one reading, and Keamuku (KKUH1) reads 16 deg F too warm for its
listed place at 3,978 m, which must be wrong; both are out (the scores do not change), Keamuku from the rain gauges too, and five that never report. A sensor on one reading for 18 hours is not used: in 13,280 station days that finds WAFH1 (66), KAHH1 (4) and one day elsewhere. A report stamped over 10 minutes ahead is left out. **Tried and left out:**
dropping a station that disagrees with the others by over 8, 10 or 12 deg F: at stations the error rises from 0.97 to 1.05, 1.01 and 0.99, for the differences between Hawaii's places are real.

## 66. Alaska: what sees its rain and snow (2026-12-26): airports, HRRR-Alaska, the NBM and the radars together pass on held-out days, with and without a radar near

`research/alaska/see.py`. Truth: precipitation in the report nearest the hour at the 164 airports that ever report any (rain or snow falling, not an amount). Only what was out at the hour: the radars to 2 minutes before, HRRR-Alaska (a run every 3 hours, archived, out in 65 minutes at most), the NBM of 2 hours before, the other airports' last
reports (weighted by distance, 40, 120 and 300 km; a place is never told its own). Boosted trees in which more of anything never lowers the chance. Development: the 8th and 22nd of 2025 and 2026 (48 days, 158,732 reports). **The test, once: the 1st and 15th (48 days, 157,944).** Brier scores; the NBM's hourly chance is refitted to the same truth, so this is
its best case:

| | NBM | NBM + HRRR | and the airports | and the radars |
|---|---|---|---|---|
| Now, to 120 km of a radar | 0.0969 | 0.0939 | 0.0794 | 0.0711 [-0.0329, -0.0199] |
| Now, 120 to 230 km | 0.1165 | 0.1103 | 0.0978 | 0.0951 [-0.0284, -0.0150] |
| Now, beyond | 0.1421 | 0.1333 | 0.1183 | 0.1178 [-0.0327, -0.0168] |
| +1 h | 0.1218 | 0.1158 | 0.1027 | 0.1006 [-0.0273, -0.0159] |
| +2, +3 h | 0.1216 | 0.1148 | 0.1046 | 0.1034 [-0.0242, -0.0129] |
| +4, +6 h | 0.1226 | 0.1133 | 0.1072 | 0.1069 [-0.0214, -0.0108] |

Now at 40%, NBM / all: near a radar CSI 0.40 / 0.56, POD 0.51 / 0.74, FAR 0.34 / 0.30, bias 0.76 / 1.07; beyond the radars 0.33 / 0.44, 0.40 / 0.58, 0.34 / 0.35, 0.61 / 0.90. Precipitation fell at 22% of the reports. Radar alone, now (development, AUC): 0.83 within 120 km, 0.67 to 230, none beyond (0.51).
Not known: how it does far from any airport (every place tested is one, and has others about as far as airports are apart); rain against snow, and how hard; FSS is not given, the truth being points.

## 67. Alaska's map as built (2026-12-26): passes at every range; rain or snow right 96% of the time

`pipeline/alaska.py`, `alaska.json`; `research/alaska/see.py` (fit3, fit4, test2), `kind.py`. Section 66's boosted trees drew rings and steps around lone airports, which no weather makes. **Built instead:** a logistic on lines of a few pieces of each input that never fall, so the chance is smooth and more of anything never lowers it; an airport alone says less far away;
only the 154 airports the live file carried are inputs. It costs about 1% (development 0.1185 / 0.1201 beyond the radars). The test days of section 66 were scored a second time for it:

| Brier score | NBM (refitted) | Built |
|---|---|---|
| Now, to 120 km of a radar | 0.0970 | 0.0765 [-0.0274, -0.0144] |
| Now, 120 to 230 km | 0.1164 | 0.0976 [-0.0256, -0.0126] |
| Now, beyond | 0.1421 | 0.1225 [-0.0268, -0.0131] |
| +1 h | 0.1218 | 0.1041 [-0.0234, -0.0127] |
| +2, +3 h | 0.1216 | 0.1066 [-0.0205, -0.0101] |
| +4, +6 h | 0.1226 | 0.1086 [-0.0189, -0.0095] |

Stated and fell: 7 / 6%, 14 / 16%, 25 / 29%, 39 / 42%, 60 / 60%, 83 / 82%. At 40%, now, near a radar: CSI 0.40 / 0.54, POD 0.51 / 0.74, FAR 0.34 / 0.33, bias 0.78 / 1.11.

**Rain or snow** where something falls (HRRR's categories and temperature, the airports around), test, 33,840 reports: right 96.1%, by temperature alone 95.0%, by the HRRR's categories 89.8%; within 3 C of freezing 84.0, 78.9 and 77.9%. **Freezing rain:** the HRRR has it at 12% of the 127 reports of it and at 1.4% of the 33,713 others, so nearly always wrongly:
the map draws ice only around an airport that reports it. Rain or snow at an airport goes on: 94% after 20 minutes, 87% after 45, 77% after an hour, 73% after 90 minutes (development).
**Not tested:** the radars' echoes carried along for the first hour and a half while they give way to the chance; how strong the estimate is drawn (the HRRR's rate); places far from every airport, and the sea.

**An airport's own report** (`see.py` own, own_test; `Alaska.own_`): the chance there goes part of the way to how often it is still so: falling, 69% after an hour and 51% after 6; begun where it was dry, 8 and 13%; weights 0.55 to 0.20 (development). Test, at the airports: +1 h 0.1038 / 0.0863 [-0.0214, -0.0136], +2 and +3 h 0.1067 / 0.0993
[-0.0097, -0.0052], +4 and +6 h 0.1087 / 0.1060 [-0.0041, -0.0015]. How far around an airport it should count (15 km) is not tested. The piece fades out over its last degrees and where the lower 48's picture begins. Its western edge is at 176 W: Adak and the islands beyond are not on it.

**How alike airports are** (development): where one reports something falling, another does too in 67% of cases within 15 km, 62% to 50 km, 52% to 80, 49% to 120, 37% to 260 (21% overall). So an airport's spot is drawn just over what reads as falling, not solid: drawn solid the spots stood out as dots.

## 68. Alaska's and Hawaii's temperature by their stations, now and to 12 hours (2026-12-26): passes; what section 65 said of the hours ahead was wrong

`research/alaska/temps.py`, `research/hawaii/temps.py` (hours, hours_test). The model's error at each station by its newest report, spread as RESEARCH 52 with settings of each place's own, times the share of it left so many hours ahead, added to the NBM. Alaska: 154 airports of the live file; development the 8th and 22nd (48 days), test the 1st and 15th of
2025 and 2026 (48 days, 192 moments); a first form with 0.3 HRRR-Alaska in the model was scored on the same days and was no better, so none is built in. Hawaii: development 74 days, test 96 (section 65's days, the hours ahead at a station not looked at before). Mean absolute error, deg F, NBM / corrected:

| | Alaska, away from airports | Alaska, at an airport | Hawaii, away | Hawaii, at a station |
|---|---|---|---|---|
| Now | 2.46 / 2.10 [-0.43, -0.30] | 2.48 / 0.96 | 2.15 / 1.99 | 2.15 / 1.00 |
| +1 h | 2.39 / 2.05 [-0.40, -0.28] | 2.39 / 0.98 [-1.57, -1.25] | 2.13 / 2.01 [-0.14, -0.10] | 2.13 / 1.23 [-0.95, -0.86] |
| +3 h | 2.49 / 2.22 [-0.34, -0.21] | 2.49 / 1.63 [-1.01, -0.71] | 2.12 / 2.08 [-0.05, -0.02] | 2.12 / 1.69 [-0.47, -0.40] |
| +6 h | 2.56 / 2.39 [-0.23, -0.11] | 2.56 / 2.11 [-0.58, -0.32] | 2.11 / 2.10 [-0.01, +0.00] | 2.11 / 1.99 [-0.13, -0.10] |
| +12 h | 2.63 / 2.56 [-0.12, -0.03] | 2.63 / 2.49 [-0.24, -0.07] | not corrected | not corrected |

Alaska's own last report repeated: 1.07 now. The nearest airport's report away from one: 2.46, no better than the NBM. Dew point passes at every hour to 12 in both; wind in Alaska to 6 hours, in Hawaii only near an airport. Section 65 judged Hawaii's hours ahead by places away from stations alone: towns stand at stations. Built without a map of the
model: the hours the Worker has are the NBM's, so the errors alone are sent (Alaska 9 KB, Hawaii 4 KB, for 1.4 MB). The highs and lows shape the model's curve first and the correction goes on top. Past 12 hours the correction fades over 6 more.

## 69. Days 1 to 3 in Alaska and Hawaii: today's station error carried on, and a share of what MOS says beyond the NBM (2026-12-26): passes

`research/outer/days.py`; settings `research/results/alaska_days.json`, `hawaii_days.json`. Issues at 03 and 15 UTC, leads 12 to 78 h every 6; development the 8th and 22nd of 2025 and 2026 (47 days), test, once, the 1st and 15th (48 days). Truth: airports' reports (Alaska 205, of them 141 with MOS; Hawaii 71 and 13). The NBM is what
the site showed. Mean absolute error, deg F, on the test days, NBM / corrected:

| | Alaska, at a station | Alaska, away (its own station hidden) | Hawaii, at a station | Hawaii, away |
|---|---|---|---|---|
| Temperature day 1 | 2.70 / 2.49 [-0.27, -0.15] | 2.70 / 2.60 [-0.13, -0.07] | 1.62 / 1.45 [-0.22, -0.11] | 1.62 / 1.59 [-0.05, -0.02] |
| Day 2 | 2.91 / 2.79 [-0.16, -0.09] | 2.91 / 2.86 [-0.06, -0.02] | 1.62 / 1.51 [-0.15, -0.07] | 1.63 / 1.61 [-0.03, -0.00] |
| Day 3 | 3.16 / 3.08 [-0.12, -0.05] | 3.17 / 3.13 [-0.06, -0.02] | 1.60 / 1.53 [-0.11, -0.03] | 1.61 / 1.59 [-0.04, -0.02] |
| Highs, days 1 to 3 | 2.73 / 2.61 [-0.16, -0.08] | 2.73 / 2.68 [-0.08, -0.03] | 1.59 / 1.55 [-0.09, +0.01] | 1.59 / 1.59 |
| Lows | 3.31 / 3.13 [-0.23, -0.13] | 3.31 / 3.24 [-0.10, -0.04] | 1.78 / 1.71 [-0.13, -0.01] | 1.78 / 1.77 |

Dew point passes at stations on all three days in both, away from them in Alaska on all three and in Hawaii on day 1. Wind passes at stations (day 3 in Hawaii does not) and is unchanged elsewhere. The official forecast is worse than the NBM in both (day 1: 2.99 and 2.08) and adds at most 0.02 to the mix, so the lower 48's recipe
(half official) is not used. MOS alone is worse than the NBM in Alaska (its share 0.2) and better in Hawaii (0.6).

**The hours of the highs and lows.** The store writes them as 12 to 00 and 00 to 12 UTC. Against the reports the NBM's own high fits 7 AM to 7 PM local standard time (2.70) better than 3 AM to 3 PM (2.83), the low 7 PM to 7 AM (3.17) better than 3 PM to 3 AM (3.42); the hours in Alaska had steps at 3 AM and 3 PM from this. Alaska and Hawaii now
use the local periods. The lower 48 keeps the UTC ones (right in the East; 4 AM to 4 PM on the Pacific coast): not looked at.

Built: `pipeline/outer.py` (days13.yml, every 6 hours, one file of 38 KB, 14 s), `outerPart` in `worker/index.js`, `withOuter` in `worker/timeline.js`; the shares of today's error to 78 hours in `<area>_now.json`. Either part missing leaves the other. The scores are of the method on 6-hourly leads, the highs and lows with the correction at 3 PM and 6 AM.
Left: a step can remain at 7 AM or 7 PM where a day's high and the night's low are at neighboring hours (`reach`, the same everywhere).

## 70. Puerto Rico and the Virgin Islands: the map, the chance of rain, and the temperatures, all at once (2026-12-26): passes

Scripts of `research/hawaii/` with `WW_AREA=puertorico`, and `research/puertorico/` (`data.py`, `rain.py`, `motion.py`), `research/outer/days.py` (pr). Development: the 3rd, 8th, 22nd and 26th (74 days); test, once: the 6th, 11th, 17th and 19th of 2025 and 2026 (96 days; the motion: the 15ths of 2026, 12 days; days 1 to 3: as section 69).
79 rain gauges and 8 airports; 66 and 7 of them live, 28 thermometers.

**The radars see the rain here**, unlike Hawaii (46%): with 0.01 in or more at a gauge, NOAA's radar rain within 2 km in 75% of the hours at 0.01 in, 87% to 0.04, 91% to 0.09, 94% above (9 rainy development days; dry gauges 28%).

**The chance of rain at the ground** (section 63's inputs and method, fitted here, with the hour of the day; the newest reports of section 64 were worth nothing on development and are left out). Test, 113,112 station hours, Brier score, NBM / ours: all 0.0620 / 0.0517 [-0.0129, -0.0079]; H+1 0.0636 / 0.0478 [-0.0203, -0.0118];
H+2 and 3 0.0618 / 0.0524; H+4 and 5 0.0614 / 0.0530 [-0.0107, -0.0063]. At 30%: CSI 0.177 / 0.198, POD 0.39 / 0.29, FAR 0.75 / 0.62, bias 1.57 / 0.75: ours says 30% less often, so it catches fewer of the wet hours and is wrong less. Stated and fell, NBM: 38 / 20%, 58 / 35%, 80 / 38%; ours: 38 / 31%, 58 / 50%, 77 / 74%.

**To 2 hours**, against the scan left where it is (Brier x 1000): 15 min 12.5 / 6.8, 60 min 20.2 / 10.9, 120 min 23.1 / 12.9, with Hawaii's weights, which are used: its own are better at 15 minutes alone (6.4), and the chance at the ground was made with Hawaii's.

**Temperatures** (sections 68 and 69), NBM / corrected, at a station: now 1.64 / 0.91 deg F [-0.78, -0.68], +1 h 1.72 / 1.11, +3 h 1.78 / 1.53, +6 h 1.73 / 1.69; away from one 1.65 / 1.48 now, 1.76 / 1.71 at +3 h. Dew point 1.36 / 0.82 now, passing to 12 h; wind at an airport 2.89 / 1.91 kt now, passing to 9 h.
Days 1 to 3 at a station: 1.47 / 1.41, 1.48 / 1.42, 1.50 / 1.46; wind 2.78 / 2.37, 2.94 / 2.47, 3.28 / 2.86 kt; lows 1.46 / 1.40; highs no better (1.18 / 1.19 [-0.01, +0.04]); away from one unchanged. MOS is at six places.

Built: area `puertorico` in `pipeline/region.py` (80 KB a run, 30 s), `gauges.py --area`, `puertorico_*.json`, `outer.py`, the job in `nowcast.yml`; live 2026-12-26 by the owner's word.

## 71. How often NOAA's hail signal is right (2026-12-26): the one the map uses, 7%; the expected hail size at 1 inch, 56%

`research/hail/right.py`. Truth: hail reported to the Weather Service (IEM, every report of 2025 and 2026) within 25 km of a city's middle in the hour, 15 minutes before to 20 after; the signals within 15 km of it. 45 cities of the lower 48, April to August, 18 to 06 UTC: 24 days, then 50 others fixed before any score; both agree (6 and 7%). Together
74 afternoons and evenings, 117 city hours with hail reported. 95% intervals over days:

| Signal | City hours | Hail reported | Of the reported hours it has |
|---|---|---|---|
| Precipitation flag 7: the map's magenta and the words' "hail" now | 1,381 | 7% [5, 9] | 80% |
| MESH, the largest size expected, 12 mm or more | 351 | 19% [13, 25] | 57% |
| 19 mm | 129 | 34% [22, 46] | 38% |
| 25 mm (1 inch) | 59 | 56% [38, 71] | 28% |
| 32 mm | 29 | 72% [50, 88] | 18% |

Hail can fall unreported, so the shares are the least it can be. Puerto Rico (every fourth day of two years, 7 towns): flag 734 hours, 1% reported; 12 mm 36 hours, 14%. Hawaii (140 days, 4 towns): flag 37 hours, none; no report at all. Alaska (124 summer days, 4 towns): flag 21 hours, 14%; 12 mm 4 hours, 2 of them: too few to give it a cutoff of its own.

The owner's decision (2026-12-26), for every place alike: magenta and "with Hail" from 25 mm, "possibly hail" from 12 mm, which also takes the place of "possibly hail" for any rain of 50 dBZ. Much less hail is shown, and more of what falls is missed. Built in `pipeline/hail.py`, read by the map and by place.bin (two bits a spot) for all four areas;
the flag's hail in the scans' files (`fine.py`, `longrange.py`) is no longer read. In the St. Louis storm of 2025-05-16, 19:30 UTC, 37 of 38 reports within 7 minutes lie where it says "with hail". The lower 48's radar files are the same, byte for byte, apart from hail.

## 72. Alaska's snow on the ground and snowfall of the past days (2026-12-26): passes; HRRR-Alaska's own snow depth is unusable

`research/alaska/snow.py`. Winters 2024-25 and 2025-26, October to May; development the 8th and 22nd (32 days), test, once, the 1st and 15th (32 days). Truth: the morning readings of 141 observers and airports (ACIS) and 75 mountain sensors (SNOTEL; the 59 ACIS lists as well are taken once: a first run compared each with its own twin). Every station predicted from the others only.

**On the ground**, test, 4,811 readings, mean 13.7 in; mean absolute error: HRRR-Alaska 40.5 in (it says 78 ft at sea level in Juneau: its snow there never melts), GFS 8.1, the nearest station 8.3, **ours 5.0 [-3.90, -2.68 against the nearest station]**; mountain sensors 11.1 / 6.8. Ours: a first guess from GFS, HRRR-Alaska cut at 80 in and the height of the ground, fitted on
the day's own stations on a scale that is a logarithm when large (asinh), then what the stations differ by, spread by kriging. It is 1.5 in low on the whole.

**Snowfall of 24 hours**, test, 2,660 readings: HRRR-Alaska 0.45 in, the nearest station 0.37, HRRR-Alaska corrected by the stations 0.36 [-0.18, -0.02 against HRRR-Alaska]; where some was measured (279, mean 3.5 in) 2.46 / 2.18 / 2.19 [-0.57, +0.05]. The 48 and 72 hours are such days summed, not tested themselves.

**Built** (`pipeline/snowarea.py`; job `snowarea`): Alaska every 3 hours from the newest day with enough readings (in the evening UTC of the next day, so up to a day old); above the highest station the height of the ground no longer counts. The forecast maps of Alaska, Hawaii and Puerto Rico are the store's snowfall as the places' hours have it: 300 totals at 100
places of Alaska, up to 21.9 in, no difference (`worker/snowareacheck.mjs`, before anything is written). Hawaii has the forecast alone: nothing measures its summits. **Clouds** of Alaska and Hawaii: `pipeline/satarea.py` (GOES-18; job `satarea`) and `cloudwide.area` (the store's cover, GFS beyond it); our own cloud forecast over water (`cloudmotion.ahead`) is not used there: not tested.
Puerto Rico's cloud forecast on the map is now the store's, as in its words. The lower 48's Clouds and Snow layers: the same pixels before and after, and no file of an area loaded.

## 73. The chance for the rest of today and tonight in Puerto Rico with our own hours in it (2026-12-27): passes

`research/daychance/` (`get.py`, `score.py`). The site gave the NBM's chance of the period as it is, beside first hours that are ours (section 70), so the two could contradict: San Juan on 2026-12-26 said 90% for the rest of today over hours of 3 to 19%. The lower 48 has a fit for this since section 37; the areas had none. Our map was made again
at 576 past moments (02, 08, 14 and 20 UTC and some minutes) and each hour's chance taken at 81 gauges and airports from the others only, by the published weights, which were fitted on other days than all of these. The NBM: the run the site had then, by the site's own rules. Truth: 0.01 in or more in any hour of the period.
The fit: a logistic on the logits of the NBM's chance and of our hours together (1 less the product of their being dry), the share of the period they cover, and that share times the first; never under the highest hour, never over all hours together. Fitted on the 6th, 11th, 17th and 19th of 2025 and 2026 (95 days with data); two other forms tied with it there,
so the lower 48's was taken. **Test, once, the 1st and 24th of 2025 and 2026 (48 days, not used before for rain in Puerto Rico).** Brier score, 95% intervals over days:

| | The site | With our hours | At 50%, site / ours: POD, FAR, bias | Stated and fell, site | Ours |
|---|---|---|---|---|---|
| The rest of today | 0.184 | 0.143 [-0.056, -0.029] | 0.76, 0.46, 1.40 / 0.59, 0.28, 0.83 | 60 / 39, 80 / 59, 94 / 85 | 60 / 59, 80 / 76, 95 / 93 |
| 6 hours or less of it | 0.122 | 0.074 [-0.070, -0.027] | 0.42, 0.74, 1.63 / 0.02, 0.33, 0.02 | 18 / 7, 39 / 14, 59 / 20, 78 / 37 | 17 / 24, 37 / 62 (few) |
| 7 hours or more | 0.205 | 0.165 [-0.056, -0.025] | 0.79, 0.43, 1.38 / 0.64, 0.28, 0.89 | 60 / 42, 80 / 60 | 60 / 59, 80 / 76 |
| Tonight | 0.159 | 0.129 [-0.041, -0.020] | 0.58, 0.48, 1.11 / 0.35, 0.25, 0.46 | 39 / 23, 60 / 38, 81 / 63 | 38 / 45, 59 / 68, 78 / 83 |

What it costs: high chances are said less often, so fewer of the wet evenings have 50% or more; in the last 6 hours of a day hardly any. Tonight it was a little low on the test days. **Tomorrow** has none of our hours: refitting the NBM's chance there gains nothing (0.195 / 0.196 [-0.006, +0.006]), left as it is. (Found with section 78: from 7 PM on tomorrow does hold some of our hours, and the code used the fit for it: no better, 0.194 / 0.197 [-0.011, +0.016], and too low, it said 60% where rain fell in 77%. It now goes by today and tonight alone.) FSS is not given, the truth being points.
On 2026-12-27 00:58 UTC the rest of today stood over all its hours together at 20 of 25 places before and none after; Hawaii, Alaska and 188 places of the lower 48 the same to the last number. Built: `areaPeriod` and `RADAR_FIT.area` in `worker/timeline.js`, with a check that stops such a forecast. Not done: Hawaii (4 of 61 places) and Alaska (none), not tested.

## 74. The hours after our own in Puerto Rico (2026-12-27): the NBM refitted, without the jump after hour 5: passes

`research/daychance/later.py`. After H+5 the site gave the NBM's chance as it is: at a jump of 20 points or more from ours at 10% of the places and moments, and too high (it said 58%, 36 to 40% fell). The places, moments, truth and NBM runs of section 73. The fit, a logistic: the logit of the NBM's hour (counted to 60%: its
spikes over that tell nothing more), how far our H+5 is from the NBM's at it, fading over 6 hours, and the logit of the NBM's 6-hour chance, in a line from the middle of one 6 hours to the next. Chosen on the 6th, 11th, 17th and 19th of 2025 and 2026 (95 days), where the 6-hour chance was worth about 3% and the time of day nothing; the time it fades over hardly matters.
**Test, once, the 1st and 24th (48 days; used in section 73 for the day's chance, not for these hours).** Brier score, 95% intervals over days:

| | The site | Refitted | Stated and fell, site | Refitted |
|---|---|---|---|---|
| H+6 to H+8 | 0.0766 | 0.0691 [-0.0129, -0.0023] | 38 / 25, 58 / 39, 79 / 49 | 16 / 23, 37 / 54 |
| H+9 to H+12 | 0.0756 | 0.0674 [-0.0139, -0.0028] | 38 / 24, 58 / 40, 78 / 44 | 17 / 22, 36 / 53 |
| H+13 to H+24 | 0.0764 | 0.0694 [-0.0108, -0.0034] | 38 / 22, 58 / 36, 78 / 40 | 16 / 22, 36 / 50 |
| H+25 to H+42 | 0.0694 | 0.0646 [-0.0084, -0.0010] | 38 / 22, 58 / 39, 77 / 53 | 16 / 18, 37 / 54 |
| H+43 to H+72 (the same weights) | 0.0627 | 0.0591 [-0.0065, +0.0001] | 38 / 27, 58 / 40 | 15 / 18, 35 / 41 |
| H+73 to H+120 | 0.0650 | 0.0600 [-0.0071, -0.0029] | 38 / 23, 57 / 34 | 15 / 14, 35 / 41 |
| H+121 to H+160 | 0.0605 | 0.0567 [-0.0060, -0.0021] | 38 / 20, 58 / 36 | 14 / 15, 35 / 40 |

From H+5 to H+6 20 points or more: 10% to 2%; from hour to hour after that 3.5% to 0.0%. At 50%, H+6 to H+8: POD 0.20 / 0.01, FAR 0.59 / 0.25, bias 0.48 / 0.02. **What it costs:** an hour there hardly ever says 50% or more, for nothing tells in which hour a shower comes, and on the test days, wetter than those it was fitted on (rain in 9% of the hours, 6% there),
it was too low where it was high. The chance of the rest of today and of tonight (section 73) is as good with these hours under it (0.1427 and 0.1283); tomorrow's is never over all its hours together. A day's chance is no longer lifted by a spike of one hour. Amounts are the NBM's as before. FSS is not given, the truth being points.
Built: `laterHours`, `RADAR_FIT.later` in `worker/timeline.js`, for the store's area `pr` alone, also when the area's map is missing. Live data of 01:32 UTC: Hawaii, Alaska and 190 places of the lower 48 the same to the last number.

## 75. Alaska's hours after our own, and its days and nights (2026-12-27): of anything falling, as the map: passes

`research/daychance/alaska.py`, `later.py` (its way "handing over within 6 h"), `alaska_days.py`. Our first hours and the map in Alaska are of rain or snow falling at all (sections 66 and 67); after H+5 and for the days the site gave the NBM's chance of 0.01 in or more: 9% on the whole where something fell at 22% of the reports, and a jump of 20 points or more from H+5 to H+6 in 22% of the cases.
Our map was made again at 380 past moments with what the airports had reported then. Truth: rain or snow falling (blowing snow and showers in the vicinity left out) in the report nearest the middle of the hour, at 154 airports or so; for a day or night, in any of its hours. To fit on: the 4th and 18th of 2025 and 2026 (48 days). **Test, once, the 11th and 26th (47 days).**

**Hours.** Our H+5 hands over within about 6 hours to the NBM refitted: its hour (counted to 80%) and its 6-hour chance, in a line between the middles of the 6 hours. A form as Puerto Rico's (section 74) left jumps at 12% on the fitting days; this one 3%, and scored better.

| Brier score | The site | Ours | Stated and fell, site | Ours |
|---|---|---|---|---|
| H+6 to H+8 | 0.128 | 0.102 [-0.036, -0.017] | 1 / 10, 18 / 41, 38 / 60 | 4 / 4, 18 / 22, 39 / 39, 60 / 58 |
| H+9 to H+12 | 0.136 | 0.109 [-0.037, -0.019] | 1 / 11, 18 / 42, 38 / 59 | 5 / 4, 18 / 20, 39 / 42, 59 / 59 |
| H+13 to H+24 | 0.141 | 0.115 [-0.035, -0.018] | 1 / 12, 18 / 41, 38 / 58 | 5 / 5, 18 / 18, 39 / 40, 59 / 61 |
| H+25 to H+42 | 0.144 | 0.121 [-0.033, -0.016] | 1 / 12, 18 / 40, 39 / 55 | 5 / 5, 18 / 18, 39 / 38, 59 / 60 |
| H+43 to H+72, the same weights | 0.148 | 0.132 [-0.023, -0.009] | 2 / 12, 17 / 37 | 6 / 7, 19 / 16, 39 / 33, 78 / 73 |
| H+73 to H+120 | 0.165 | 0.146 [-0.026, -0.012] | 3 / 14, 17 / 38 | 6 / 9, 19 / 16, 38 / 34, 76 / 71 |
| H+121 to H+160 | 0.189 | 0.164 [-0.034, -0.017] | 4 / 18, 16 / 37 | 7 / 11, 20 / 19, 37 / 34, 75 / 62 |

From H+5 to H+6 20 points or more: 22% to 3%; hour to hour after that 3.7% to 0.8%. At 50%, H+6 to H+8: POD 0.27 / 0.51, FAR 0.17 / 0.30, bias 0.33 / 0.73.

**Days and nights**, with these hours under them: a logistic on the logits of the NBM's chance of the period, of all its hours together and of its highest hour; never under the highest, never over all together.

| Brier score | The site | Ours | At 50%: POD, FAR, bias | Stated and fell, site | Ours |
|---|---|---|---|---|---|
| The rest of today | 0.140 | 0.117 [-0.030, -0.017] | 0.65, 0.11, 0.74 / 0.79, 0.15, 0.93 | 18 / 34, 40 / 65 | 17 / 12, 39 / 40, 60 / 63 |
| Tonight | 0.139 | 0.122 [-0.022, -0.011] | 0.65, 0.14, 0.75 / 0.77, 0.18, 0.95 | 18 / 33, 40 / 60 | 16 / 11, 40 / 41, 60 / 62 |
| Tomorrow | 0.202 | 0.145 [-0.069, -0.043] | 0.54, 0.07, 0.58 / 0.84, 0.17, 1.02 | 19 / 48, 39 / 75 | 18 / 19, 40 / 39, 61 / 60 |
| Day 2 | 0.238 | 0.171 [-0.085, -0.051] | 0.46, 0.08, 0.51 / 0.82, 0.21, 1.05 | 19 / 50, 39 / 73 | 18 / 25, 40 / 39, 61 / 60 |
| Days 3 to 5 | 0.266 | 0.197 [-0.088, -0.050] | 0.41, 0.12, 0.47 / 0.82, 0.27, 1.13 | 19 / 50, 39 / 70 | 20 / 33, 40 / 44, 61 / 54 |

**What it means for a visitor** (decided by the owner, 2026-12-27; live)**:** a chance in Alaska is then of any snow or rain, a few flakes too, all week, as it is now for the first 5 hours; the NBM's, and the lower 48's, is of 0.01 in or more. Something falls on 6 days of 10. Scored against 0.01 in it would be too high; that was not tested (the airports' gauges miss light snow).
Live data of 02:37 UTC: jumps after our last hour at 25 of 152 places before, 1 after; no day over all its hours; the mean chance of days 3 to 5 from about 20% to 47%. Where no type is given for a dry-looking day it reads "Small Chance of Precipitation". Everywhere else the same to the last number. Amounts are not changed.
Built: `laterHours`, `areaPeriod`, `RADAR_FIT.later.ak` and `.days.ak` in `worker/timeline.js`. FSS is not given, the truth being points.

## 76. Alaska's amounts of the first 6 hours (2026-12-27): like set against like: passes; the rule until now gave too much

`research/daychance/amounts.py`. The site multiplied the NBM's amount by our chance over the NBM's (section 48's rule, tested in the lower 48 alone) and gave at least 0.01 in and 0.1 in of snow to every hour drawn wet. In Alaska our chance is of anything falling and the NBM's of 0.01 in, so the snow came to about twice the NBM's on 2026-12-26. The moments and days of section 75; truth: the melted amount
measured at 142 airports, the hour of the issue and the 5 after together. **Built:** the NBM's amount times our chance over what the NBM's comes to as a chance of anything falling (a logistic, on the days to fit on), at most 1.5 times, no least amount. **Test, once (47 days, 22,670 sums, 475 in measured):**

| | Total against measured | Mean absolute error, in | Squared error of the roots x 1000 | CSI at 0.02, 0.05, 0.1 in |
|---|---|---|---|---|
| The site until now | 1.37 | 0.0247 | 15.9 | 0.38, 0.38, 0.37 |
| The NBM as it is | 1.29 | 0.0235 [-0.0021, -0.0003] | 15.2 [-1.5, -0.1] | 0.41, 0.39, 0.38 |
| Built | 1.05 | 0.0206 [-0.0049, -0.0034] | 12.9 [-3.6, -2.5] | 0.44, 0.42, 0.40 |
| October to April: site / NBM / built | 1.67 / 1.47 / 1.23 | 0.0233 / 0.0208 / 0.0184 | 15.1 / 13.3 / 11.4 | |
| Our chance 30% or more: site / NBM / built | 1.60 / 1.40 / 1.27 | 0.0774 / 0.0688 / 0.0643 | 45.0 / 39.2 / 35.9 | |

Limits: gauges catch too little snow in wind, so the totals in the cold half are nearer the truth than they look, for all three alike; under a chance of 30% it gives a third of what was measured (little in all: a quarter of the total falls then). Snowfall itself was not measured by the hour: it takes the same factor. An hour drawn as snowing can now have no amount, as a few flakes do.
Built in `radarPart` (`RADAR_FIT.amount`, `worker/timeline.js`) and `pipeline/snowarea.py` (`LIKE`), so the hours and the snow maps' forecast stay one: 300 totals at 100 places, no difference. Live data: 7.7 in in all at 152 places before, 2.7 after, the NBM's 4.5; chances unchanged; everywhere else the same to the last number.
With it, a name for what may fall in Alaska where neither the NBM nor the NWS names a type: snow at 34 deg F or less, else rain (the cutoff itself not tested; section 67: temperature alone is right 95% of the time). "Small Chance of Precipitation" at 30 of 1,216 days before, none after.

## 77. Storm arrows after 2 hours in Alaska, Hawaii and Puerto Rico (2026-12-27): the storms' motion of the last hour kept: passes

`research/areas_motion/later.py`. The arrows there went out at about 2 hours (Alaska 90 minutes), for the picture's motion comes to rest then (sections 60 and 67) and they are turned by it. Which way do storms go later? Truth: their motion measured from the radar 3 and 5 hours on, where an arrow would then stand (an echo of 25 dBZ); two moments a day of 2026.
On the 8ths and 22nds (48 moments an area) the motion of the last hour kept was better than GFS's wind at 925, 850 or 700 mb, and than any mix of the two or level with it. **Held out, the 15ths (24 moments an area), mean error of direction, last motion kept / wind of 850 and 700 mb; 95% intervals of the difference over days:**

| | +3 h | +5 h | Kept: within 45 degrees at +5 h |
|---|---|---|---|
| Hawaii | 9 / 21 [+7, +19] | 14 / 22 [+1, +14] | 95% |
| Puerto Rico | 13 / 14 [-5, +9] | 16 / 15 [-11, +13] | 92% |
| Alaska | 17 / 33 [+5, +25] | 19 / 34 [+6, +23] | 93% |

Built: one line in `site/radar-field.js` (`turn`): an area's arrows take the motion of now at every later time. The picture itself still comes to rest. As in the lower 48, the arrows stand where the storms are now.

## 78. Hawaii's hours after our own, and its rest of today and tonight (2026-12-27): passes; one fit for all days does not

`research/daychance/hawaii_data.py`, `later.py` ("handing over within 6 h"), `hawaii_days.py`. Our map made again at 572 past moments; 160 gauges and airports, each from the others only, with the newest reports as the site has them. Truth: 0.01 in or more. To fit on: the 6th, 13th, 17th and 28th of 2025 and 2026 (95 days). **Test, once, the 1st and 24th (48 days).** Brier score, 95% intervals over days:

| | The site | Ours | Stated and fell, site | Ours |
|---|---|---|---|---|
| H+6 to H+8 | 0.0726 | 0.0692 [-0.0054, -0.0015] | 37 / 32, 58 / 48, 78 / 64 | 39 / 39, 59 / 54, 77 / 64 |
| H+9 to H+12 | 0.0696 | 0.0664 [-0.0048, -0.0015] | 37 / 31, 58 / 49, 78 / 59 | 38 / 39, 58 / 58, 76 / 62 |
| H+13 to H+24 | 0.0711 | 0.0686 [-0.0036, -0.0014] | 37 / 36, 58 / 50, 78 / 53 | 37 / 45, 58 / 61, 77 / 45 |
| H+25 to H+42 | 0.0798 | 0.0741 [-0.0083, -0.0034] | 16 / 31, 37 / 43 | 15 / 20, 36 / 57 |
| H+43 to H+72, the same weights | 0.0738 | 0.0693 [-0.0064, -0.0028] | 2 / 7, 14 / 37 | 3 / 5, 16 / 20 |
| H+73 to H+120 | 0.0818 | 0.0769 [-0.0076, -0.0029] | 2 / 8, 15 / 35 | 3 / 6, 16 / 20 |
| H+121 to H+160 | 0.0912 | 0.0852 [-0.0092, -0.0033] | 2 / 9, 14 / 31 | 4 / 7, 16 / 22 |
| The rest of today | 0.1475 | 0.1323 [-0.0194, -0.0112] | 39 / 42, 59 / 68 | 39 / 39, 59 / 63 |
| Tonight | 0.1390 | 0.1262 [-0.0163, -0.0096] | 39 / 47, 59 / 68 | 39 / 45, 59 / 71 |

From H+5 to H+6 20 points or more: 7% to 0%; hour to hour after that 1.3% to 0.0%. Over all its hours together by 5 points: today 12% and tonight 11% of the cases before, none after. At 50%, POD, FAR, bias: H+6 to H+8 0.16, 0.48, 0.30 / 0.15, 0.44, 0.27; today 0.44, 0.27, 0.61 / 0.55, 0.25, 0.73; tonight 0.41, 0.26, 0.56 / 0.48, 0.21, 0.60. FSS is not given, the truth being points.

**The days after: passes on the average, fails by place, not built.** The same fit scored far better for tomorrow (0.208 / 0.171) and days 2 to 5 (0.284 / 0.212), since the NBM's chance is much too low on the wet sides. But where it rains on fewer than 3 days in 10 (52 of 170 places) it was worse, 0.123 / 0.150, and much too high: Honolulu 45% where rain fell on 13% of the days (the site: 16%),
Kona 41 / 13 (13), Kahului 38 / 16 (12); Hilo 57 / 74 (26). The NBM's chance does not tell a dry side from a wet one here; a fit needs how often it rains at the place itself. This look at the places used the test days, so such a fit needs days not used before.

**By place, what is built** (six groups from the driest tenth to the wettest): the hours are better or not worse in every group; no gain at H+6 to H+12 at the wettest tenth (+0.0055 [-0.0012, +0.0125]); after H+42 the driest tenth is a little worse (+0.0008; it says 4% where 2% falls). Today and tonight are better in every group. **The same look at what is live:** Puerto Rico better in every group; Alaska too, but for today and tonight at its driest tenth (0.107 / 0.114).

**What it costs:** tomorrow is a little worse in Hawaii, 0.2082 / 0.2123 [+0.0024, +0.0061]: single spikes among the old hours had lifted a chance that is too low anyway. The days after change by less than 0.001.
Built: `RADAR_FIT.later.hi`, `RADAR_FIT.days.hi` (today and tonight alone), `areaPeriod` in `worker/timeline.js`. Live data of 09:39 UTC: jumps after our last hour at 2 of 62 places before (6 of 62 a few minutes earlier), none after; Alaska, Puerto Rico and 185 places of the lower 48 the same to the last number.

## 79. Hawaii's days after today, with how wet the place is (2026-12-27): passes, dry places and wet ones apart

`research/daychance/hawaii_place.py`, `hawaii_map.py`. Section 78's one fit for all places failed on the dry sides. Here the fit also has, for each place: how often a day there has 0.01 in or more, from the mean rainfall of a year (Rainfall Atlas of Hawaii, Giambelluca et al. 2013, 250 m; a line on its logarithm fitted to 167 gauges) and within 3 km of a gauge from what it has measured since 2024-11;
and the NBM's usual (mean) chance there. Tried on the fitting days and left out: the month's rainfall, elevation, a wider reach of the gauges, day and night apart (each worth 0.0003 or less in Brier score, or nothing at a place without a gauge). Without the NBM's usual, Honolulu came out too high.
Fitted on the days of section 78, its test included (143 days). **Test, once, the 4th and 20th of 2025 and 2026 (48 days, not used before in Hawaii; no gauge's count has them in it).** Each place twice: as one with a gauge, and with its own gauge left out. Brier score, 95% intervals over days:

| | Fell | The site, said and score | With a gauge | Without one |
|---|---|---|---|---|
| Tomorrow | 46% | 29%, 0.216 | 47%, 0.159 [-0.071, -0.043] | 48%, 0.166 [-0.063, -0.036] |
| Its night | 34% | 21%, 0.192 | 33%, 0.158 [-0.045, -0.023] | 34%, 0.163 [-0.040, -0.018] |
| Days 2 to 5 | 49% | 21%, 0.286 | 49%, 0.184 [-0.122, -0.077] | 49%, 0.192 [-0.115, -0.069] |
| Their nights | 35% | 18%, 0.222 | 35%, 0.175 [-0.061, -0.031] | 35%, 0.180 [-0.056, -0.026] |
| Places with rain on under 15% of days | 12% | 13%, 0.0854 | 14%, 0.0856 [-0.0015, +0.0019] | 17%, 0.0917 [+0.0034, +0.0094] |
| 15 to 30% | 21% | 14%, 0.145 | 23%, 0.138 [-0.013, -0.001] | 25%, 0.141 [-0.011, +0.004] |
| 30 to 50% | 38% | 19%, 0.251 | 39%, 0.205 [-0.060, -0.031] | 39%, 0.213 [-0.051, -0.023] |
| 50 to 70% | 59% | 26%, 0.338 | 56%, 0.218 [-0.150, -0.088] | 55%, 0.225 [-0.141, -0.081] |
| Over 70% | 76% | 34%, 0.352 | 75%, 0.166 [-0.215, -0.153] | 75%, 0.170 [-0.211, -0.149] |
| Honolulu | 16% | 20%, 0.1081 | 18%, 0.1080 | 24%, 0.1128 [+0.0001, +0.0093] |
| Kona | 14% | 14%, 0.108 | 13%, 0.107 | 14%, 0.107 |
| Kahului | 21% | 14%, 0.158 | 19%, 0.150 [-0.016, -0.000] | 18%, 0.150 |
| Lihue | 62% | 31%, 0.319 | 53%, 0.224 | 43%, 0.251 |
| Hilo | 72% | 33%, 0.319 | 70%, 0.160 | 72%, 0.160 |

Stated and fell, the site: 18 / 42, 39 / 66, 59 / 78; with a gauge 19 / 20, 40 / 41, 60 / 59, 80 / 77. At 50%, POD, FAR, bias: 0.19, 0.19, 0.24 / 0.62, 0.29, 0.88. By place it is off by 28 points before, 6 with a gauge, 10 without. FSS is not given, the truth being points.
**What it costs:** at the driest places (under 15% of days) with no gauge within a few km it says about 17% where 12% falls, a little worse than now. Days 6 and 7 use the same fit and were not tested. The NBM's usual is that of 2025 and 2026: a new version of the NBM needs it made again.
**The atlas's Conditions of Use** (read by the owner, 2026-12-27): its data, and any product made from it, for non-commercial use alone, the source prominently stated, in its own citation. The site states it at the foot of the forecast for places in Hawaii, and on the About page. Should the site ever carry ads, sponsors, donations or anything paid: ask the university first (rainfall@hawaii.edu), or take the atlas out.
**Amounts beside these chances (found by an audit the same day, fixed):** the chance is ours and the amount the NBM's, so 1 in 8 days and nights read 50% or more, "Light Rain Likely", with no amount. In Hawaii and Puerto Rico a period at 50% or more now has at least the 0.01 in its chance is of, spread over its hours by their chance (at most 0.002 in an hour). Alaska's chance is of a few flakes too, so its amounts stay.
Built: `worker/hawaii-wet.js` (one number for each 0.01 degree of land; against the gauges' own numbers 0.08 rms), `RADAR_FIT.days.hi.after`, `areaPeriod`. Off the map's land (Niihau has values; the sea none) as before. Live data of 18:11 UTC, 62 places, days 2 to 6: 6 to 9% before, 25 to 29% after; Hilo 6 to 29% before, 54 to 82% after; Puerto Rico and 190 places of the lower 48 the same to the last number.

## 80. Alaska without its map (2026-12-27): refused by a check that does not fit it

From 15:05 UTC most runs of the job "alaska" ended with "storms jump 8 to 13 km" (`pipeline/radarfield.py` steady, limit 8), the last good one at 16:18. An area's map more than 30 minutes behind the radar is taken off the site (`worker/index.js` manifestMeta, regionPart), and Alaska's holds all its precipitation there, the models' and the airports' too: so all of it was gone. The job may fail without failing the run, so nothing said so.
The check asks, in boxes of 300 km, whether storms are where the motion takes them. Most of Alaska's map is an estimate, not radar: that day four boxes with soft patches that stood still, under a motion of 45 km/h. It would have refused 3 of 14 ordinary moments too.

**The lower 48's cure (section 58, the motion measured on the map as drawn) does not carry over.** Each kept moment hidden and made again from its two neighbors, 8 moments of that day: mean error 0.234 with the motion as it is, 0.295 with the measured one [+0.049, +0.073], 0.240 without any; worse in 8 of 8, though the check would then have passed. Not built.
**Instead the check asks that very question** (`follows`): the error of the moments between when moved along the motion, over the error when not. 22 moments (14 of the 4th and 18th, 8 of that day): 0.76 to 1.06; reversed 1.11 to 1.38; 2.5 times too fast 1.10 to 1.86. Limit 1.15, then 12 moments of the 11th and 26th, not looked at before: 0.76 to 0.99, reversed 1.18 to 1.34.
**Over the limit the map is published all the same,** and after now its moments pass into each other in place, not moved: a little less smooth, never missing. Run whole both ways. In Hawaii one ordinary moment with a few tiny showers came to 1.30, so it is for Alaska alone; Hawaii, Puerto Rico and the lower 48 keep the storms' check.

## 81. Hawaii and Puerto Rico without their maps (2026-12-27): the packed picture judged cell by cell

The same day Hawaii was without its map for 85 minutes (07:15 UTC) and for 5 hours 49 minutes (10:00), Puerto Rico for 3 hours 40 minutes (14:25) and again from 19:03: 92 of 300 and 50 of 260 runs refused with "the picture is not the map it stands for" (`radarfield.against`: wet or dry, at half solid, may differ in 6% of the cells).
Neither picture was wrong. Puerto Rico at 120 minutes: a wide field of a middling chance lies on the very line, and rounding turns 17% of it; how solid it is differs by 0.004. Hawaii now: showers of a few km, in their places, a little softer in the packed picture (13%).
**For the areas the two are now compared over about 5 km** (`alike`), and a turn from wet to dry counts when how solid it is differs by more than 0.1. Limits 1.2 dBZ and 3%. Runs made again whole, `research/areas_checks/test.py` spoils them on purpose:

| | Strength, dBZ | Wet or dry |
|---|---|---|
| 18 moments of Hawaii, Puerto Rico and Alaska, 9 of them refused before | 0.05 to 0.77 | 0 to 1.9% |
| Moved 7 km | 0.8 to 3.7 | 5 to 44% |
| 5 dBZ stronger | 1.6 to 4.0 | the same |
| Half as solid | 2.0 to 4.1 | 37 to 83% |
| Half of it missing | 1.6 to 3.0 | 14 to 44% |

Every spoiled one fails, every true one passes. The lower 48 keeps the check cell by cell.

## 82. The daily scoring: out of time, and without Alaska, Hawaii and Puerto Rico (2026-12-27)

**Out of time.** From 2026-12-26 every run was stopped at 60 minutes (four of four) and nothing was scored. Nearly all of it was waiting for the station reports of the Iowa Environmental Mesonet, asked for state by state by three scripts one after another (about 150 requests a day of data). The archive allows one request a second from an address (GitHub's machines share theirs) and, since 2026-12-22, 10 networks a request, and asks for few large ones.
A stopped job also threw away what it had fetched, so the next began again. Now a day is fetched once for all, in 12 requests (`pipeline/iem.py`): 30 s against 343 s here. The same day both ways: highs and lows at 1,608 and 1,624 stations, 54,814 hourly amounts and 119,199 reports, all the same. A part that fails no longer stops the others, what is fetched is kept, and the job then fails, so that GitHub writes to the owner.

**The three areas.** `worker/recordareas.mjs` (from `hourly.yml`, 02, 08, 14 and 20 UTC) keeps what the site shows at 379 stations and gauges, built by the Worker's own code from the live data, beside the NBM's own; 12 s. `pipeline/score_areas.py` scores it: the hours after 3 days, the days and nights after 7, by area and how far ahead, over the last 30 days (`scores/areas/summary.json`, and the job's page).
Truth: gauges and airports (0.01 in in the hour); in Alaska rain or snow falling at the airports, as a chance means there, so the NBM's score beside it is no fair race. Checked: a forecast made of the measurements themselves scores 0, the same an hour late does not; the site's gauge hours against the archive's: 11,774 wet in both, 24 in one alone (an hour off: about 8,800).
The job fails, and GitHub writes, when over 10 days or more ours is worse than the NBM's by over 3% with an interval above zero, or when no record has come for two days.

## 83. Hawaii's and Puerto Rico's amounts of the first 6 hours (2026-12-27): the rule there is kept

`research/daychance/amounts_islands.py`. The site gives the NBM's amount times our chance over the NBM's, at least 0.01 in in an hour drawn wet: section 48's rule, tested in the lower 48 alone until now. The moments, gauges and chances of sections 73 and 78; truth: the hour of the issue and the 5 after together. On the days to fit on, 11 other rules (the ratio held to 1, 1.5, 2 or 3 times, its root, against the NBM as it comes true, our chance times the usual amount, halves of them): none better in all that counts.
The ratio held to 1 has a mean error 1 to 3% smaller by saying less than falls. **Test, once (Hawaii the 4th and 20th, Puerto Rico the 1st and 24th; 48 days each):**

| | Total against measured | Mean absolute error, in | CSI at 0.02, 0.1, 0.25 in |
|---|---|---|---|
| Hawaii: the site | 0.83 | 0.0396 | 0.38, 0.28, 0.20 |
| the NBM as it is | 1.15 | 0.0495 [+0.0081, +0.0120] | 0.31, 0.23, 0.16 |
| held to 1 | 0.75 | 0.0386 [-0.0015, -0.0006] | 0.37, 0.26, 0.18 |
| Puerto Rico: the site | 0.62 | 0.0557 | 0.39, 0.32, 0.25 |
| the NBM as it is | 1.14 | 0.0745 [+0.0150, +0.0227] | 0.30, 0.28, 0.24 |
| held to 1 | 0.58 | 0.0549 [-0.0015, -0.0002] | 0.38, 0.31, 0.24 |

The site's is 20 to 25% nearer than the NBM's and finds the wet hours better at every amount; in all it says less than falls, most of it from showers under a chance of 30%. **Nothing changed.**

## 86. A day's chance is its highest hour (2026-12-29; the owner's rule; 84 and 85 are in commit 2975331)

The owner, of Richland WA: almost every day said rain or snow above, and the hours under it only on Tuesday. The day's chance was that of 0.01 in at some time in it (26%), each hour's the chance in that hour alone (9% at most), and both turn into words and icons at 15%. The rule: the day's chance is its highest hour, as a high is.
The Weather Service carries the chance of 6 hours in each of them, so there the two always agree (its own forecast for the place, 14 periods). Which number should give way was measured: 35,840 station days, the NBM of 12 UTC on the 8th and 22nd of May, June, July, August, November and December 2026 (8 runs), days 1 and 4, against the airports' measured 0.01 in.

| Of the days given about 23% | day 1, May to Aug | day 1, Nov and Dec | day 4, May to Aug | day 4, Nov and Dec |
|---|---|---|---|---|
| the day's chance as it is (section 25) | rain on 25% | 30% | 23% | 34% |
| the highest hour, as the hours were | 41% | 36% | 59% | 79% |
| the highest 6-hour chance | 25% | 29% | 26% | 38% |

Brier score 0.1250, 0.0957, 0.1275, 0.1208; 0.1413, 0.0963, 0.1653, 0.1948; 0.1267, 0.0895, 0.1296, 0.1222. So the days keep their number and the hours come up to it (`hoursReach`, worker/timeline.js): all of a day by as much in odds, eased from one day to the next, none over the chance of its own day or night. Our own first hours, from the radar, stay as the map draws them, and a day or night with rain drawn at the place keeps the chance made for it (its hours show a state, no number).
What an hour says is then no longer the chance in that hour alone. That one stays with it (`popHour`): "Coming up" and the scoring go by it. The site's checks now fail when a day or night is not its highest hour. 160,000 made-up days: none broke the rule.

**Days of 6 AM to 6 AM (2026-12-29, the owner's rule).** The day's chance above was fitted on days from midnight. On the same runs and days from 6 AM (36,428 station days) it holds: Brier score 0.1239 and 0.0857 on day 1, 0.1354 and 0.1251 on day 4; of the days given about 23%, rain on 23%, 28%, 25% and 33%. Before 6 AM today is up to 30 hours long, and its chance is made from its last 24.

## 87. One hour cannot be likelier than its 6 hours (2026-12-29)

Richland WA had 100% for Wednesday: one hour of the NBM's 1-hour chances, 40 hours after its run, inside a block of 6 hours of 51%. The store uses them to 48 hours. On the 8 runs of section 86 (664,091 station hours) none is over its own block's chance before 36 hours, and 9.2% are from 37 to 48 hours; of those of 95% or more, 51% had rain.
**The rule** (`possible`, worker/timeline.js, the lower 48): such an hour has its block's chance; every other hour, the timing and the day's fitted chance stay. Hours 37 to 48: Brier score 0.0267 against 0.0310. The whole day 1 (18,275 station days): 0.1091 against 0.1151, -0.0060 [-0.0135, -0.0003] by date.
**Tried and not taken: every hour with its block's chance, as the Weather Service's hourly forecast has it.** The day scored the same as before, the hours far worse: 0.0493 against 0.0265 at 13 to 24 hours. Where a block had 40% or more it rained in 2.0 of 12 hours; the blocks gave the rain icon to 10.2, the 1-hour chances to 6.7. The owner saw it at once (5 hours of rain became 12). Do not propose it again.

## 88. The maps of Alaska, Hawaii and Puerto Rico to the end of the slider (2026-12-29)

The owner saw them stand still at the end. Their chances were made for five hours; the slider runs 6 to 7. Hawaii's and Puerto Rico's picture stopped changing in the middle of the fifth hour, 1 to 2 hours before its end; Alaska's, whose own model reaches 6 hours, for about the last half hour.
**Now** the area's job makes the hours H+6 to H+8 too (`later_`, pipeline/region.py): the page's own rule for them (`laterHours`, sections 74, 75 and 78; the weights once, in pipeline/later.json, held to timeline.js by a test), on the map's grid, and the map is drawn from them to 7.5 hours (the slider ends on a whole hour 6 to 7 hours ahead, and an area's run may be older than the lower 48's). The page reads them from the same file (hours.bin, eight hours), so the map and the hours are one number.
Checked by making all three whole, old and new code on one moment: the first five hours and the place forecast are the same to the byte; the pages' hours 6 to 8 are the map's at all of 59 places (177 hours). Against the rule as the page had it: within 2 points in Hawaii and Puerto Rico; in Alaska the median is 1, 10% differ by more than 13, the most 29.
**Alaska, on the branch at first:** the map's hours used the NBM's own chance, as section 75 was fitted, and the page's from H+9 on the store's, which toward snow is the chance of snow falling (section 53). Section 92 tested which is right: the store's. The map's hours now use it too (`snow_`, pipeline/alaska.py): page and map one number at all of 423 hours at 141 places, no step from the map's hours to the next, the first five hours and the place forecast the same to the byte, every other hour on the page unchanged.

## 89. The hours are not raised to their day (2026-12-29): the rule of section 86 fails and is out

Section 86 raised the hours until the highest had the day's chance, and scored only the day. The hours, scored afterwards (1,760 forecasts at the stations of section 86, 84,256 hours, through the site's own code): Brier score 0.0549 raised against 0.0304 as they were at 12 to 23 hours, +0.0246 [+0.0159, +0.0335] by date; 0.0427 / 0.0284, 0.0476 / 0.0296 and 0.0495 / 0.0241 at 24 to 35, 36 to 47 and 48 to 59.
Hours raised by 20 points or more said 57% and had rain 16% of the time; the rain icon stood on 21% of the hours instead of 10%, and 14% of those had rain instead of 22%. It also set the page against the map (Easton MD: dry on the map, 66% on the page, 17% its own).
**What stands (the owner, 2026-12-29).** For some hours the day was then the highest of the hours as they are: a day given about 20% that way had rain on 41 and 36% (day 1), 59 and 79% (day 4), and Hilo's days read under 10%. The owner had the day put back: its chance is of rain at some time in it, the tested number (section 86's table, first row), on days of 6 AM to 6 AM, never under its highest hour; the hours
are each their own; no hour is ever changed to suit its day. Open, to be talked over with the owner before anything is built: how to show a day with rain whose hours each have little, without touching a number.

## 90. The last day to 6 AM, with the NBM's values in its night (2026-12-29)

The store ended at the end of the NWS temperature file, 04 UTC: the last day had 14 hours on the Pacific and 17 on the Atlantic coast. Its low was that of its evening, or none in Alaska and Hawaii, where 7 PM comes after 04 UTC; its chance left out the night; and on a computer a click on it selected the day before, for its hours do not fill the row.
Now the hours go on to 16 UTC. The NWS files have no low for that night in any of the 7 issues looked at: it is the NBM's 12-hour minimum, as for the other nights after day 3. The NBM is fetched to 18 UTC, the end of the 6 hours the last hours' chances and amounts are of; from 192 hours after its run it has a file every 6 hours only (`file_hour`).

**Tested** (`research/lastnight/`), nothing fitted: the farthest the site looks, the run of 18 UTC, the night 174 to 186 hours after it. The 15th of each month of 2025 and 2026 (24 dates) at 318 airports of the lower 48; in Alaska, Hawaii and Puerto Rico also the 1st, 8th and 22nd (95 dates; 177, 13 and 5 airports). Chances through the site's own code, in Alaska from the NBM's chance as NOAA gives it (not the snow-corrected one the store has, section 88 of the maps' branch). Intervals by date.

| | Lower 48 | Alaska | Hawaii | Puerto Rico |
|---|---|---|---|---|
| Low, average miss, deg F: as it was | 8.99 | 9.58 where there was one | none given | 3.12 |
| now, the same nights | 4.77 | 4.26 | | 1.43 |
| difference | -4.21 [-4.96, -3.33] | -5.33 [-6.08, -4.38] | | -1.69 [-1.95, -1.41] |
| now, all nights (the night before it) | 4.77 (4.41) | 5.45 (4.98) | 2.16 (2.15) | 1.43 (1.43) |
| The day's chance, Brier score: cut off, whole | 0.1444, 0.1436 | 0.2217, 0.2245 | 0.1823, 0.1697 | 0.2369, 0.2441 |
| difference | -0.0008 [-0.0039, +0.0017] | +0.0027 [-0.0003, +0.0064] | -0.0126 [-0.0249, -0.0029] | +0.0072 [+0.0033, +0.0110] |
| The new hours' chance against the NBM's alone | is the NBM's | -0.0166 [-0.0239, -0.0093] | +0.0004 [-0.0013, +0.0022] | -0.0008 [-0.0027, +0.0012] |

The temperatures of the new hours miss by as much as those of the day before them. The day's chance is of the whole day either way; cut off, it left out the night's rain. In the lower 48 it is as good as before and what it says is what falls (19 / 18, 38 / 38, 57 / 61).
**Puerto Rico is worse there:** the NBM says too much rain that far ahead (60 / 38, 76 / 54), and a cut day hid some of that by leaving out hours. One day's 5 airports, 235 days. A refit of its days was tried in section 73 and gained nothing.
In Hawaii the hours refitted (section 78, tested to 160 hours) are a little worse than the NBM's alone from 162 to 178 hours at the airports, +0.0020 [+0.0003, +0.0036]; those hours were shown before and are not changed.
FSS is not given, the truth being points.

## 91. The day that is missing from the NWS files for 13 minutes each afternoon (2026-12-29)

At 21:33 UTC the NWS's day 4 to 7 file moves on by a day; its day 1 to 3 file follows at 21:46. A store made in between had, for the day after tomorrow's night and the day around it, no low, no high and no weather, and one temperature held for 30 hours (which days 1 to 3 take at half its weight): the low was then the lowest hour of the curve, 37 for 29 in Richland.
It happens every day (looked at: 2026-12-25 to 29), in all four areas, and the store made with the new days 1 to 3 falls in it more often than not (the live stores of 21:41, 21:41 and 21:45 on December 26, 27 and 28; that of 21:49 on the 29th did not).
**Now** what lies between the two files is taken from the day 4 to 7 file before, 4 hours older, which has it (`ndfd`, pipeline/store.py). Read at 21:30, 21:40 and 21:50 UTC of 2026-12-28 (Hawaii, Alaska) and 12-29 (Puerto Rico): every high and low is there, and equal to the ones of 21:50 to 0.01 F; without the change the ones of one day are missing. At 21:30 and 21:50 nothing changes.
Live: the first store in the gap after that, 2026-12-30 21:39 UTC, filled the day and then stood still for 38 minutes until it was cut off (most likely a download from our own storage that hung: a store of the 29th had stood still for 9 minutes at the same place, before this change); made again here for the lower 48 it was whole and passed its checks. The store of 2026-12-31 21:36 UTC fell in the gap, had the day from the file before in all four areas, passed its checks and was published.

## 92. Alaska's later hours: from the chance corrected toward snow, not from the NBM's own (2026-12-30): the live site is right

The fits of sections 75 and 76 were made on the NBM's chance as NOAA gives it; the site feeds them the store's, which toward snow is the chance that snow is falling (section 53). It was noted as a fault to be put right. `research/alaska_plain/`, nothing fitted: the NBM run of 18 UTC before 40 dates (the 1st and 15th of 2025 and 2026, less 6), hours 6 to 36 (to 48 since May 2026) after it, 177 airports, through the site's own code; truth as in section 75. Intervals by date.

| | Fell | Brier score, corrected (live) | The NBM's own | Difference | Said and fell, corrected | The NBM's own |
|---|---|---|---|---|---|---|
| All hours (178,920) | 20% | 0.1173 | 0.1206 | +0.0034 [+0.0018, +0.0051] | 5 / 4, 18 / 14, 38 / 35, 58 / 59, 81 / 79 | 5 / 5, 18 / 15, 38 / 35, 58 / 58, 81 / 79 |
| Mostly snow (47,438) | 33% | 0.1840 | 0.1969 | +0.0129 [+0.0085, +0.0167] | 18 / 24, 39 / 49, 58 / 68 | 17 / 29, 38 / 54, 58 / 70 |
| 5 points or more apart (18,984) | 47% | 0.2439 | 0.2716 | +0.0278 [+0.0192, +0.0342] | 22 / 33, 39 / 54, 57 / 69 | 18 / 38, 38 / 61, 56 / 72 |
| Days (1,110; 8 dates) | 64% | 0.1347 | 0.1366 | +0.0019 [0.0000, +0.0040] | 40 / 25, 60 / 60, 86 / 88 | 40 / 25, 60 / 61, 86 / 88 |

**The corrected one stays. Do not change it to the NBM's own.** In snow the chances are, if anything, too low (39 said, 49 fell); a refit on the corrected chance could gain more and was not tried. The amounts (section 76) were not tested here. FSS is not given, the truth being points.

## 93. The snow maps' job: why it was cut off and why its maps were refused (2026-12-30)

**Cut off** (19 times in two days, 7 of them at least with nothing published): `snowcheck.mjs` fetched the whole file of the hourly forecast, almost 1 GB, for the pieces 2,409 stations need; it asks for those alone now (303 MB), each with a time limit and tried again. What comes from others (NOHRSC, NSIDC, the HRRR) has 170 seconds in all (`OUTSIDE_S`): with every one of them silent, or sending a byte a second, the job ends in 70 seconds at a limit of 20, the maps stored are kept and the forecast maps are made.
The areas' job was cut off after publishing, deleting old files one after the other: 16 at a time and two minutes at most.
**Refused:** since 2026-12-29 16:00 UTC the check refused the lower 48's forecast maps in about one run of three (63 of the runs to 2026-12-30 06:20; none of 300 before), for differences of at most 0.004 in at a place or a few. The cause is the rule of section 87 (`possible`, worker/timeline.js), live since that hour: the page lowers an hour to the NBM's chance of its 6 hours, the map does not. Without the rule the same maps pass.
**And the rule is wrong toward snow:** the hour's chance there is that snow is falling (section 53), the 6 hours' is of 0.01 in, so light snow is lowered that should not be. In one forecast 7,787 of 11,262 snow hours of the first 36 were lowered, by 5 points on average and up to 37; section 87 looked at the NBM's own chance, which never breaks the rule before 36 hours.
Scored at 318 airports, 10 dates (the 21st of November to March, 2025 and 2026), hours 6 to 36: mostly snow (11,344 hours), said and fell with the rule 18 / 28, 38 / 54, 59 / 68, without it 17 / 17, 39 / 40, 59 / 55; Brier score 0.1380 and 0.1294, -0.0085 [-0.0207, +0.0094]: better without, not proven on ten dates. All hours: 0.0403 and 0.0393.
**The rule now begins 36 hours after the NBM's run (2026-12-30, the owner's word).** One forecast at 602 stations: 1,598 snow hours of 101,472 raised, by 4 points on average; no other hour changed, none after 36 hours; the snow maps pass their check.
