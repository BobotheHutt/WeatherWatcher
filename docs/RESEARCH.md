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

## Open questions this research leaves

1. Do satellite cloud-top cooling, lightning, surface stations or terrain height improve the radar baseline? (Add features to `hgb`, measure the change.)
2. Does `hgb` hold up trained on all hours and seasons?
3. Does the radar baseline predict rain arrival at a point, scored against gauges?
4. How does it compare with NOAA's own nowcast products in the same bucket?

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

Model displacement (section 4; about 4 GB, 15 minutes to download, 10 to 20 minutes per run on four cores):

```bash
python3 fetch_hrrr.py dev && python3 fetch_hrrr.py A
python3 displace.py qm                  # fixed value mapping from the development dates
S='{"sig":16,"ds":4,"tau":6}'
python3 displace.py A "persist;extrap;hrrr;hrrrqm;shift@$S;shiftpm@$S;blend@{\"sig\":16,\"ds\":4,\"tau\":6,\"tb\":3,\"amp\":\"now\",\"match\":1}" dispA.json
python3 compare_disp.py dispA.json hrrr "extrap;hrrrqm;shift@$S;shiftpm@$S"
```

The committed results are `results/dispA.json.gz` (held out) and `results/dispDev.json.gz` (all development runs); `compare_disp.py` reads them directly.

The surface-array experiment is `fetch_asos.py`, `array.py`, `events.py`, `arrivals.py`, `radar.py`, `radar_an.py`.
