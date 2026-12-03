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
neighbourhood, POD, FAR and area bias. Intervals are bootstrap resamples over dates, so one large storm day cannot carry a result.

**Methods.**

| Name | What it does | Time per national forecast |
|---|---|---|
| `persist` | no motion | instant |
| `dis4` / `dis4s` | dense optical flow (OpenCV DIS) at 4.4 km; `dis4s` uses a 10-minute history and a Gaussian-smoothed motion field | 0.12 s |
| `fb4` | Farneback optical flow | 0.4 s |
| `dis2` | DIS at 2.2 km | 1.0 s |
| `tr` | backward trajectory tracing through the motion field in 5-minute steps, one remap of the radar | 0.25 s |
| `trpm` | `tr` plus a lead-dependent Gaussian blur (sigma = 0.04 x lead in cells) and probability matching back to the unblurred intensity distribution | 0.33 s |
| `hgb` | gradient-boosted classifier (scikit-learn) that predicts the chance the later frame exceeds a threshold from the advected value, blurred neighbourhoods, the 10-minute trend along the path, motion speed and location; one model per lead and threshold | 3.2 s |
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

- **Pixel CSI overstates the gain.** Neighbourhood skill (FSS) moves much less than CSI: at 60 minutes and 30 dBZ, 0.693 for `dis4s` against 0.710 for `hgb`. A good part of the CSI gain
  is better exact-pixel placement.
- **`hgb` over-forecasts.** Area bias is 1.30 and FAR 0.53 at 60 minutes and 30 dBZ (POD 0.61), because its cutoffs were chosen to maximise CSI on validation dates. Re-tune toward bias near 1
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

The surface-array experiment is `fetch_asos.py`, `array.py`, `events.py`, `arrivals.py`, `radar.py`, `radar_an.py`.
