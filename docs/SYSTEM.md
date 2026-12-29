# System design from a clean slate

Status: draft for the owner's review, 2026-12-12; Part 10 (consistency rules) added 2026-12-13. Parts of Part 9 have since been built (see `RESEARCH.md` sections 16 to 22); Part 10 changes the order of what remains.

How it was written: as if nothing existed. Parts 1 to 7 design the system from the visitor's questions and from the data that exists today. Part 8 then lays the current build over that design: what fits, what changes, what is replaced. Part 9 gives the order of work.

Why: on 2026-12-12 weather.com showed scattered light snow over the Mountain West that our map and page did not show. The cause was not one threshold. It was the way the system was built: one product at a time, each checked against its own source, in the conditions it was tested in. Nothing compared the whole picture with what was actually happening. `VERIFICATION.md` tried to fix this with a list of regimes to check, which still picks the weather from a set. This design starts from what is happening, everywhere, and lets the errors show where the gaps are.

---

## Part 1. What the visitor asks, and what a right answer is

A weather site answers a short list of questions. Each needs a definition of "right" before anything is built, because that definition decides the data, the method and the test.

| Question | What a right answer is | What it is checked against |
|---|---|---|
| What is it doing here now? | Precipitation yes or no, its type and intensity; temperature, feels-like, wind, sky. Right if it matches what a careful observer at the place would report. | Station reports, including what they report falling; spotter reports where available |
| Is precipitation coming, and when? When does it stop? | Start and end time at the place, with a range; the chance it comes at all. Right if the times fall in the range as often as the range claims. | Station reports minute by minute; radar at the place |
| What will the rest of today, tomorrow and the week be like? | Hourly temperature, precipitation chance, type and amount, wind, sky; highs and lows. Right if the values are close and the chances are reliable (it rains on about 30% of the days given 30%). | Station reports; gauges; snow reports |
| How much rain or snow? | Totals with a range. | Gauges, multi-sensor rainfall analyses, snowfall reports, snow pillows |
| Is anything dangerous coming? | The official NWS warnings, unaltered and fast. | The NWS itself |
| What does the map show? | The same answers over an area and in time: where it is precipitating now and next, its type, clouds, snow on the ground. Right if the map and the place answers never disagree, and both agree with the observations. | Same as above |

Two requirements follow for everything:

1. **One answer per question.** The map, the summary, the hours and the words all read the same numbers. If the map shows snow at the place, the summary cannot say dry.
2. **Every answer carries its uncertainty, and the uncertainty is itself checked.** A 30% chance that verifies 10% of the time is wrong, even if no single forecast is.

---

## Part 2. The central idea: one weather state

Everything the site shows comes from one object: **the weather state**. It is a set of fields on a fixed grid and time axis, each with its uncertainty:

- **The present** (the analysis): the best estimate of the weather now, at every place, from every observation available, with models only to fill between observations.
- **The future** (the forecast): the same fields carried forward from the present, minute by minute at first, then hourly, then daily, out to two weeks.
- **The past** (the record): what was observed, kept so every forecast can be scored.

The fields are the same at every lead time:

| Field | Form | Grid |
|---|---|---|
| Precipitation occurring | Probability | 1 km, every 2 minutes for the present and the first 2 hours |
| Precipitation type | Probabilities of rain, snow, mixed or ice pellets, freezing rain | Same |
| Precipitation rate and accumulated amount | Quantiles (for example the 10th, 50th and 90th percentiles) | Same, then 2.5 km hourly |
| Temperature, dew point, wind, gust | Quantiles | 2.5 km, every 15 minutes for the present, hourly forecast |
| Sky cover and cloud base | Quantiles | 2 km |
| Snow on the ground, snow water equivalent | Value with an error estimate | 1 km |
| Lightning, hail, severe-storm signals | Probability | 1 km |

Three properties make this different from a set of products:

1. **There is no weather mode.** Snow is not a special case looked for in winter. Every grid cell, at every time, has a probability of precipitation and a probability for each type. A cell in Utah in December and one in Florida in July go through the same path. If light snow is falling and the system misses it, that shows up as an error in the same score that covers summer drizzle.
2. **Observations decide the present; models only fill gaps.** Where a station reports light snow, the present says light snow there, and the radar and models decide how far it extends. The page never overrules a station with a threshold.
3. **The forecast starts from the present.** The first forecast minute equals the analysis. Each source of forecast information (radar extrapolation, HRRR, RRFS, the NBM, the official forecast, MOS, AI and ensemble models) contributes with a weight that depends on the lead time, the place and the variable. The weights are learned from verification, not fixed by hand-over rules.

---

## Part 3. Knowing the present (the analysis)

### 3.1 What exists to observe the weather

| Source | What it sees | Strengths | Weaknesses |
|---|---|---|---|
| **Surface stations, ASOS/AWOS** (about 2,000 to 2,800 in METAR) | Temperature, dew point, wind, gust, pressure, visibility, sky, **present weather** (rain, snow, drizzle, freezing rain, intensity) | The ground truth that visitors feel; reports at least hourly, specials on change; free in one file each minute (aviationweather.gov) | Points, mostly at airports and in valleys; automated sensors miss the lightest snow and cannot report some types (ice pellets need a human; drizzle often reads as light rain or "unknown precipitation") |
| **Other networks** (state mesonets, road weather, CWOP, through MADIS, Synoptic or the Iowa Environmental Mesonet) | Temperature, wind, humidity, some precipitation | Many more points, including ridges and towns | Uneven quality, siting and access terms; little present weather |
| **Radar (MRMS, every 2 minutes, 1 km)** | Reflectivity, precipitation rate, precipitation flag (type), radar quality index, 1-hour to 72-hour amounts, hail size, rotation, lightning density | Covers most of the country continuously | Beam overshoots shallow snow in the West and far from radars; bright band; type comes from model temperature and is a guess; no freezing rain or sleet flag |
| **Multi-sensor rainfall (MRMS, hourly)** | Radar amounts corrected with gauges | Best hourly amount where gauges exist | Delayed; snow amounts are liquid equivalent |
| **Satellite (GOES-East and -West, 1 to 10 minutes, 0.5 to 2 km)** | Clouds (mask, top height, phase), cloud-top cooling, rainfall rate estimate, lightning (GLM), snow cover by day, land surface temperature | Everywhere, including mountains and offshore | Sees cloud tops, not what reaches the ground; the rainfall estimate is coarse |
| **Spotter and public reports** (mPING, NWS local storm reports, CoCoRaHS) | Precipitation type as people see it; daily rain, snowfall and snow depth | The only direct truth for sleet and freezing rain; dense in towns | mPING needs a data license (research or commercial); CoCoRaHS is once a day; reports cluster where people live |
| **Snow networks** (SNOTEL, NOHRSC, SNODAS) | Snow water equivalent and depth, hourly at mountain sites; daily national snowfall analysis | The only truth in the high West, where radar is blind | SNOTEL sites are few and sit in clearings; the analyses are daily |
| **Official analyses** (RTMA-RU every 15 minutes, RTMA hourly, URMA later and more complete, all 2.5 km) | Temperature, dew point, wind, gust, visibility, ceiling, sky cover; URMA adds hourly precipitation | NOAA's own blend of stations and models; a strong baseline | No precipitation type; hourly precipitation only in URMA, which arrives late |
| **Short-range models** (HRRR hourly to 18 or 48 hours; RRFS, operational since November 2026, to 84 hours, with the REFS ensemble) | Every field, including precipitation type | Physically consistent, between observations | Position and timing errors; not observations |

### 3.2 How the present is built

The analysis is a statistical estimate, not a set of rules. For each field there is a **first guess** and a **correction learned from observations**.

**Precipitation occurring, type and rate (every 2 minutes, 1 km).**

- Inputs at each cell: MRMS reflectivity at the lowest altitude, precipitation rate and flag, radar quality index and beam height, distance to the nearest radar; the HRRR or RRFS precipitation, type and temperature profile (wet-bulb, freezing level); the MRMS model surface and wet-bulb temperatures; GOES cloud mask, cloud-top temperature and phase; terrain height; and **every nearby station report of what is falling**, with its distance and age.
- Method: a model trained to predict what stations report (precipitation yes or no, and its type) from everything except that station's own report. Gradient-boosted trees fit the scale of the data and run on the hardware available; they already work in this project's temperature correction. The station reports then enter the field directly near each station: the estimate is pulled toward the report, with a weight that falls with distance and time, the way RTMA spreads station temperatures.
- Output: the probability of precipitation, the type probabilities and the rate quantiles in each cell.
- Why this settles the Mountain West problem by design: under weak or overshooting radar, a cell near stations reporting light snow, with cloud overhead and a model profile below freezing, gets a high probability of light snow. No dBZ threshold is involved anywhere. Whether this works is decided by the test in 3.3, not assumed.

**Temperature, dew point, wind, gust, sky (every 15 minutes, 2.5 km).**

- First guess: RTMA-RU (NOAA's 15-minute analysis). It already contains the stations and a model background.
- Correction: the same method as the current hourly correction (station errors now, nearby stations, terrain, the satellite land-surface temperature for local cold and warm spots), trained to beat RTMA-RU **at stations left out**.
- If our version does not beat RTMA-RU on held-out stations, the present uses RTMA-RU unchanged. That is a valid result.

**Snow on the ground.** SNODAS each day, updated with NOHRSC snowfall, SNOTEL, and GOES snow cover where the sky is clear.

**Clouds.** GOES cloud mask and top height, with station ceilings and sky reports as the check (not the cloud mask product checking itself).

### 3.3 How the present is checked

- **Held-out stations.** Every day a fixed fifth of the stations is left out of the analysis and used only to score it. The groups rotate so every station is scored, and they never feed the estimate they score.
- **Scores.** Precipitation yes or no: Brier score, reliability, POD, FAR, CSI and bias against station present weather; type: a confusion table against station types and, with a license, mPING; temperature and wind: MAE and bias against held-out stations; all against the same scores for the baselines (the radar alone at fixed thresholds, RTMA-RU, the HRRR).
- **Known blind spots of the truth.** Automated stations under-report light snow and miss ice pellets; that bias is measured with human-augmented stations and mPING where licensed, and stated.

---

## Part 4. The forecast

### 4.1 One continuous forecast

The forecast is one field per variable from now to two weeks, not separate products joined by hand. At each lead time it is a **weighted, calibrated combination** of the forecast sources available at that lead:

| Lead | Sources |
|---|---|
| 0 to 2 hours | Our present, carried along the radar and satellite motion (extrapolation); HRRR and RRFS corrected for position against the present; MRMS lightning and storm guidance |
| 2 to 18 hours | Extrapolation (fading); HRRR; RRFS and the REFS ensemble; the NBM; our station correction |
| 18 hours to 3 days | RRFS and REFS (to 84 hours); the NBM; the official NWS forecast; GFS MOS; ECMWF and NOAA's AI models |
| 3 to 14 days | NBM (calibrated probabilities, including snow and type in version 5); ECMWF ensemble and AIFS; NOAA's AI ensembles (AIGEFS, HGEFS); the official forecast |

How the weights are set:

- **Learned from the recent record.** For each variable, lead, region and season, a model (a constrained regression or gradient-boosted trees, chosen by test) takes the sources as inputs and predicts the observed outcome. It is retrained on a rolling window and checked on held-out days before a new version replaces the old one, the way the current training gate works.
- **Calibrated.** Probabilities are adjusted so they match observed frequencies (reliability), and quantiles so the 10% to 90% range holds the outcome 80% of the time.
- **Continuous in time.** Weights change smoothly with lead time, so there is no visible jump where one source hands over to another.
- **Sources that add nothing get weight zero.** That is decided by the data, not by habit. A source that is down simply drops out, and the remaining weights for that case are used.

### 4.2 Precipitation in the first two hours

- Starts from the present (3.2), not from reflectivity. The carried field is the probability of precipitation, its type and rate.
- Motion from optical flow on radar and satellite together, so echoes the radar barely sees still move.
- The type at each place and minute comes from the carried type probabilities, updated with the model's temperature profile as precipitation moves into colder or warmer air.
- The existing research (trajectory tracing with probability-matched blur beats persistence and the HRRR in the first 90 minutes) is the starting method for motion. What changes is what is moved, and that it is scored for light precipitation and snow as well as at 30 dBZ.

### 4.3 What the forecast produces for the page

- Precipitation at each place: the chance in each hour (and in each 5 minutes for the first 2 hours), the most likely type, the amount range; start and end times with a range.
- Temperature, dew point, wind, gust, sky by hour, as a middle value and a range; highs and lows.
- Snow and ice totals as ranges.
- All from the same state. The hourly strip, the summary sentence, the map and the week can only disagree if the state itself changes between page loads.

---

## Part 5. Presentation

- **One source.** The page reads the state for its place: the present cell, and the forecast cells over time. The map draws the same fields. Words ("Light snow", "Snow likely after 3 PM") are generated from the state by fixed rules with stated thresholds, so the words always match the numbers.
- **Observations next to the estimate.** Where a station is near, the page shows what it reports, marked as a report, beside the estimate for the place. If they disagree a lot, the estimate is the one that is checked and corrected over time; the report is never hidden.
- **Uncertainty shown in plain form.** Chances, ranges, and confidence that follows the verified spread: a range that is wide because the sources disagree looks different from one that is narrow.
- **The map.** Precipitation drawn as the probability-weighted rate with its type colors, so light snow appears as light snow where the state says it is likely, not only where the radar echo passes a threshold. The radar itself stays available as a layer for those who want the raw view.
- **Official warnings** above everything, unaltered, from the NWS.
- **Fallback.** If our state is stale or missing for a field, the page shows the NWS product for that field and says nothing else; the staleness check is automatic.

---

## Part 6. Knowing we are right

This is part of the core. It runs every day, on everything the site shows, and its results set the order of work.

### 6.1 What is kept

- **Only what we compute needs keeping ourselves.** Station reports (Iowa Environmental Mesonet), MRMS, the HRRR, RRFS, the NBM, RTMA,
  URMA and the official forecast grids (AWS `noaa-ndfd-pds`) are already archived and can be fetched again when scoring.
- **Every published value, at publication time**, at every station location and on a sample of grid cells: the present and each forecast lead, for every field. (Today, only the temperature, dew point and wind corrections are kept this way.)
- **The same for the baselines** at the same places and times: the official forecast, the NBM, the HRRR, RTMA-RU, the radar alone at fixed thresholds.
- **Every observation** that can serve as truth: station reports with present weather, mesonet data, MRMS multi-sensor amounts, CoCoRaHS, SNOTEL, NOHRSC, licensed mPING, GOES products, and alerts issued.

### 6.2 How it is scored

- **Proper scores for every field.** Brier score and reliability for chances; continuous ranked probability score for ranges; MAE and bias for values; POD, FAR, CSI and bias for yes or no; neighborhood scores (FSS) for maps, so a forecast that is close is not punished as a miss.
- **Every comparison has a baseline and an interval.** Ours against the official forecast, the NBM and the raw models, with bootstrap intervals over days.
- **Independent truth.** No product is scored only against its own input. The radar forecast is scored against stations as well as radar; the cloud forecast against ceilometers as well as the cloud mask; the present against held-out stations.

### 6.3 Letting the errors find the gaps

Instead of a list of regimes picked in advance, each day's errors are joined with what was actually observed and where:

- **Attributes of each sample:** observed present weather and type, observed temperature, wind, intensity; terrain height and roughness; distance to the nearest radar and beam height; region; season; hour of the day; lead time; which sources were available.
- **Search:** for each field, find the groups of samples where our error is much worse than our average, or worse than the best baseline, with an interval that excludes chance. A shallow tree fit to the error does this well and is easy to read (for example: "observed light snow, beam height above 2 km, west of 105 W: our precipitation POD 0.31 against 0.74 elsewhere").
- **Output:** a short weekly list of the largest such groups, written to `docs/` and the job summary, with examples. This list is the gap log, made by the data instead of by hand.
- **Visual review** of notable weather and side-by-side with other providers, for problems the scores cannot see (wrong colors, a layer out of date, a confusing word).

The light-snow problem of 2026-12-12 is exactly what this finds: the samples where stations report snow and our precipitation probability is low cluster in the interior West under high beam heights. No one has to think to look there first.

### 6.4 Rules

- **To ship,** a change must beat what is live on held-out dates for its target score, with a bootstrap interval that excludes zero, and must not make any group of 6.3 worse beyond a stated margin. Neighborhood skill, POD, FAR and bias are reported with CSI, as now.
- **Held-out dates stay held out:** the 15th of each month of 2025 and May to November 2026, as now; development dates the 8th, 22nd, 11th and 19th. Held-out stations (3.3) are added for the analysis.
- **While live,** a sustained regression in any group starts a review automatically.

---

## Part 7. Constraints and infrastructure

| Need | Best fit | Why |
|---|---|---|
| Heavy compute (GRIB decoding, the analysis, training) | GitHub Actions, started by the Worker | Free in a public repository, 4 cores and 16 GB, native libraries; GitHub's own schedule is unreliable here, the Worker's cron is not |
| State storage and serving | R2 on `data.weatherwatcher.net` | Already in use; one file per field and time, read by byte range, cached at the edge |
| Point answers, freshness checks, alerts relay | Cloudflare Worker | Near the visitor; reads one tile per request |
| Every-2-minute present (precipitation) | Actions job per MRMS update (as the nowcast runs today), or a long-running job that loops for its 6-hour limit and is restarted by the Worker | The analysis per update must fit in about 60 to 90 seconds; to be measured (Part 9, premise P4) |
| Archive for scoring | R2 (`archive/`), lifecycle-managed; the long record summarized in small tables | Scores need months; raw grids need only days |

Cost target: no new paid services. mPING needs a license application (research or commercial terms); MADIS and Synoptic access terms need checking before use. If a source has terms the owner does not accept, the system works without it.

---

## Part 8. The current build laid over this design

| Part of the design | What exists now | Verdict | What changes |
|---|---|---|---|
| Station ingest | The hourly job reads all METARs; the Worker relays current observations | **Fits, extend** | Keep every report (not only near the hour) with present weather, every few minutes; add mesonets, CoCoRaHS, SNOTEL |
| Radar ingest and 1 km tiles | `fine.py`, `nowcast.py`, R2 tiles, range requests | **Fits** | Also write the probability and type fields of the present |
| Radar drawing on the map | GPU drawing, smooth loop, tile cache (recent work) | **Fits** | Draws the state's precipitation field instead of reflectivity alone; radar stays as a layer |
| Precipitation now at a place | `precipNow`: echo of 20 dBZ or more, station only where radar is missing or strong nearby | **Replace** | Read the present's probability and type; the station report is an input, never overruled by a threshold. This is the defect that caused 2026-12-12 |
| Precipitation type | MRMS PrecipFlag unchanged; HRRR snow category later | **Replace** | Type probabilities from the present (3.2), checked against station types |
| Radar forecast 0 to 2 hours (`trpm`) | Tested at 20 to 40 dBZ in one afternoon window | **Adapt** | Same motion method, but carries the present's probability and type; scored at all hours, all intensities, against stations too |
| 2 to 6 hours blend (`longrange.py`) | Fixed hand-over to the position-corrected HRRR | **Replace with 4.1** | Learned weights by lead; RRFS added; position correction kept as an input where it helps |
| Next-12-hours temperature, dew point, wind | Station-error correction of the NBM, weekly retraining with a gate, daily scoring | **Fits well** | Becomes part of the forecast blend's first 12 hours; its present (hour 0) becomes the 15-minute analysis on RTMA-RU |
| Days 1 to 3 temperature, highs and lows | Mean of NBM, official and GFS MOS, spread between stations; daily scoring | **Fits** | Becomes inputs to the blend (4.1) with learned weights; RRFS and AI models added as candidates |
| Days 4 to 7, precipitation chances, sky, gusts, words | NWS forecast shown unchanged | **Adapt** | Inputs to the blend; NWS stays where nothing beats it; words generated from the state |
| Current conditions | Nearest station within 30 km and 300 m | **Replace** | The present at the place, with the nearest station report shown beside it |
| Cloud layer and forecast | GOES mask, extrapolation, scored against its own input | **Adapt** | Present from GOES plus station ceilings; scored against ceilometers |
| Snow layer | SNODAS, NOHRSC, NWS snowfall forecast, display only | **Adapt** | Snow on the ground as part of the state with SNOTEL; forecast totals from the blend (NBM v5 probabilistic snow as the starting source) |
| Alerts | NWS, unaltered | **Fits** | Monitored for freshness |
| Live scoring | Temperature, dew point, wind (hourly and days 1 to 3), highs and lows | **Extend to everything** | Part 6: every field, every lead, baselines, held-out stations, the error search |
| `VERIFICATION.md` | Regime matrix, cards, manual gap log | **Superseded in part** | The truth-source table and ship rules carry over; the regime matrix is replaced by the error search (6.3) |
| Infrastructure (Actions, Worker cron, R2, Worker point answers) | In place | **Fits** | No change of platform needed |
| Site layout, place pages, search | In place | **Fits** | Reads the state instead of separate products; no layout change required by this design |

In short: the plumbing, the drawing, and the temperature and wind work fit well. The parts that do not fit are the ones that decide **what is happening**: precipitation now, its type, and how the forecast sources are combined. That is where the 2026-12-12 gap came from.

---

## Part 9. Order of work

Each step is tested before the next starts, and nothing reaches the site without the owner's go-ahead.

**First, check the premises.** Each is a short test, reported before anything is built on it:

| # | Premise | Test |
|---|---|---|
| P1 | Stations reporting precipitation under weak or no echo are common enough in winter to matter, and cluster where radar is blind | Iowa Environmental Mesonet METAR archive against MRMS for winter 2025 to 2026 development dates: how often a station reports snow or drizzle where MRMS is below 20, 10 and 5 dBZ, by region and beam height |
| P2 | MRMS cold-season precipitation rate and flag see light snow better than the composite reflectivity the site uses | Same samples, using PrecipRate and PrecipFlag |
| P3 | A learned present (3.2) beats radar thresholds at held-out stations, for both "is it precipitating" and type | Development dates, five station groups |
| P4 | The analysis fits in the time between MRMS updates on an Actions runner | Time one full-country run |
| P5 | RTMA-RU arrives early enough to be the 15-minute first guess, and RRFS early enough to be a forecast source | Measure arrival times on the AWS buckets for a week |
| P6 | Station present weather is reliable enough as truth for light snow | Compare automated with human-augmented stations and, if licensed, mPING |

**Results (2026-12-12, `RESEARCH.md` section 16):** P1 holds (the page would show dry for 71% of station snow reports, East and West
alike, worst where the beam is high). P2 holds with limits (the MRMS flag is the best single field; no reflectivity threshold works; MRMS
calls freezing rain snow). P3 holds overall (CSI 53% against 45% for the best rule and 31% for the page's rule, at unseen stations and
dates) but western snow stays weak (20%) and needs more inputs. P4 holds with little margin (80 s per run). P5: RTMA-RU arrives in 17 minutes;
RRFS about 30 minutes after the HRRR. P6: automated stations under-report light precipitation, so the truth errs toward missing it.

**Then build, in this order:**

1. **The record (Part 6.1).** Start keeping every station report with present weather, and every published value of every product, now. Scores need history, and every later step depends on it. Backfill from the Iowa Environmental Mesonet archive for testing.
2. **Score what is live today against it,** including precipitation now at stations and the radar forecast at light intensities. This measures the current gap in numbers and becomes the baseline every later step must beat.
3. **The precipitation present (3.2),** if P1 to P4 hold. Then the page's precipitation now and the map read it. This closes the visible gap.
4. **Type probabilities** in the present and the first two hours.
5. **The error search (6.3)** running weekly.
6. **The temperature present on RTMA-RU** and the 15-minute update, if it beats RTMA-RU at held-out stations.
7. **The learned blend (4.1) for precipitation chance, 0 to 72 hours,** with RRFS and REFS, replacing the fixed hand-over.
8. **The same blend for days 3 to 14,** with the NBM v5, ECMWF and the AI ensembles.
9. **Generated words and ranges** from the state across the page.

Steps 1 and 2 change nothing a visitor sees. They make every later decision measurable.

## Part 10. Consistency rules (added 2026-12-13; accepted by the owner)

Completion plan: `docs/REDESIGN.md` (revision 4, 2026-12-18). The stopgaps named in 10.10 and 10.11 break 10.1 and are being replaced; none
is acceptable as a lasting state (`docs/CONSISTENCY.md`).

Why: on 2026-12-13 one card on the Week view showed "Chance Light Rain" (the NWS daytime headline), "Precipitation 48%" (our maximum
of the NWS hourly chances over the rest of the calendar day, including overnight hours with rain and snow), hourly chances of 39 to 43%,
NWS text saying 40%, a high of 48° (our day 1 to 3 forecast) above hourly temperatures that peak at 47° (the NWS grid), and a low of 37°
under overnight hours that never fall below 40°. The same night the map colored radar echo over the Tri-Cities as snow (the MRMS label)
where stations reported nothing falling and our own estimate said nothing was reaching the ground, and the 90-minute sentence took its
type from the NWS forecast text instead of our estimate. Parts 1 to 5 already require one answer per question. What they do not say is how
that is enforced, how day values are defined, and how the site gets there without contradicting itself on the way. These rules close that.

### 10.1 One timeline per place is the only source of what the page shows

- For every place, one **timeline** holds one value per quantity per time step: the past hour, now, every 5 minutes to 2 hours, every hour
  to day 7. Quantities: temperature, dew point, feels-like, wind, gust and direction, sky cover, chance of precipitation, amount, the chances
  of rain, snow and ice (freezing rain, freezing drizzle or sleet), thunder; and the day values of 10.3.
- Every number, word, icon and color on the page is computed from the timeline. No display reads a source (NWS grid, NWS text, a model,
  the radar's label) directly.
- The map and the timeline read the same fields: at the visitor's place, the map's type and timing equal the page's.
- The timeline is built on our side (pipeline and Worker), so every visitor and every view of the same version sees the same numbers.

### 10.2 Moving to the timeline happens one quantity at a time, everywhere at once

- A quantity (for example the precipitation type) moves to a new source on every display that shows it in the same release: map colors,
  the current conditions, the precipitation tile, the 90-minute sentence and bars, the hourly strip, the day cards and the summary lines.
- Until a quantity has moved, it stays on its old source everywhere. A release that moves it on some displays and not on others does not
  ship. (The precipitation type broke this on 2026-12-13: the map's light layer and "now" used our estimate, the radar echo and the
  90-minute sentence did not.)

### 10.3 Day and period values are defined once

- **Today, tonight, a day.** One definition everywhere: a day is 6 AM to 6 AM local time, named by the date it starts on (the owner's rule, settled: the Weather Service's day and night together,
  and what the page's day tabs show; the "midnight to midnight" written here before was wrong). "Today" is from now to the next 6 AM, and before 6 AM too by its calendar date;
  "tonight" is 6 PM to 6 AM. Quoted NWS periods (6 AM to 6 PM, 6 PM to 6 AM) appear only inside quoted NWS text.
- **High and low.** The high is the highest temperature from 7 AM to 7 PM and the low the lowest from 7 PM to 8 AM, from the timeline
  (the NWS definitions, which the forecast highs and lows are made for; decided by the owner 2026-12-13: use what is normal). The hourly curve
  is adjusted so that it reaches the stated high and low (the true extreme can fall between two whole hours; the curve is not left a
  degree short). The rule that holds after adjustment: no hour is above the high or below the low, and the curve touches both.
- **Amount.** The amount for a period is the sum of the hours in it.
- **Chance of precipitation for a period.** The chance that precipitation falls at some time in a period is higher than the chance in any
  one of its hours, because the hours are not independent. Two ways to keep the display consistent; the owner decides:
  - **A.** Show only hourly chances, and give the day the highest hourly chance, labeled "highest chance today". Simple and always
    visibly consistent; it understates the chance of getting wet at some time today.
  - **B.** Show both, each labeled: "chance today" (some time during the day) and the hourly chances. The timeline carries the period
    chance as its own value from a source that forecasts it (the NBM's 6- and 12-hour chances, later the learned blend of Part 4), and the
    check is that it is at least the highest hourly chance of that period. Correct, and consistent by an explicit rule rather than by
    looking equal.
  - **Decided by the owner 2026-12-29: the day's chance is its highest hour, as a high is** (A's rule, without its label), and in the lower 48 every hour has the chance of its block of 6 hours (RESEARCH 86, 87). This replaces the decision below.
  - Decided 2026-12-13, replaced: B. It is what visitors expect (the NWS and the major apps show a period chance and hourly chances), and it
    answers the question they ask ("will it rain today?"). Unlike them, both are labeled, come from one build, and are checked: the
    period chance is never below the highest hourly chance of the period.
- **Words.** Headlines and sentences are generated from the timeline with a fixed vocabulary: the chance words follow the NWS terms
  (small chance 20%, the owner's word for the NWS's "slight"; chance 30 to 50%, likely 60 to 70%, then no qualifier); the type words come from the type chances; intensity from
  the rate. Our words never come from a source's text.
  **How hard, hail and thunder (the owner's list, 2026-12-26; `level`, `nameOf` and `nowAndSoon` in `worker/timeline.js`; live 2026-12-26):** what falls and how hard first, the hazard added after it. Light and heavy by the page's
  own cutoffs, moderate has no word. Thunder is added to snow and ice ("Snow and Thunderstorms") and never hides them. "with Hail" only for now, where the map draws hail; for the minutes to come, or where NOAA expects half an inch or more, "possibly hail"; "with Hail" from 1 inch (`pipeline/hail.py`). How
  often that is right: RESEARCH 71.

### 10.4 Every build checks itself before it publishes

Each build of the timeline runs checks on its own output and does not publish if one fails (the last good version stays up, and the
failure is reported in the job summary). At least:
- no hour above the day's high or below the night's low, and the curve touches both;
- the period chance is at least the highest hourly chance in the period (option B), or equals it (option A);
- the period amount equals the sum of its hours;
- every word matches its numbers (the chance word matches the chance, the type word the type chances, "ending at" the first dry step);
- at a station with a report less than 30 minutes old, "now" matches the report (10.7);
- the map field at a sample of places equals the timeline there.

### 10.5 One version per page load

Parts of the state refresh at different rates (precipitation every 5 minutes, hours every hour, days a few times a day). Each publish
writes a **manifest**: the version of every part. The page reads the manifest once and fetches every part at that version, so one page
view never mixes two builds. A part that is late keeps its previous version in the manifest; it is never mixed with a newer version of a
part it depends on.

### 10.6 Storage serves both the map and the place

The map reads one image per field and time (as now). The page needs the whole timeline of one place, so the timeline is also stored by
place: tiles of nearby places, each holding every time step and every quantity, so that one read (or a handful) answers a place. Both are
written from the same build, under the same manifest version.

### 10.7 Seams in time and space are blended, never switched

- Where one source hands over to another (the radar forecast to the model hours, 1 km to 2.5 km, the hourly part to the daily part), the
  weights change gradually over the hand-over period. No quantity may change source in one step.
- One exception, accepted by the owner on 2026-12-19 (`docs/REDESIGN.md` section 8, decision D): the map's change from the radar
  forecast's states to the drawn 50% chance area at 3 hours happens in one frame. A calibrated chance reaches 50% over about half the area
  where precipitation falls, so no blend tested kept the drawn area steady (`docs/RESEARCH.md` 35, 35a). The hours and every other
  quantity stay blended.
- Where a station has a fresh report, "now" at the station's cell equals the report, and the estimate around it is blended toward it. A
  station report shown beside "now" therefore never contradicts it.

### 10.8 The disagreements that are allowed, and how they are shown

Only content we quote and do not control may differ from our numbers:
- **NWS alerts**, shown unaltered and labeled as official. An alert can disagree with our forecast (a Winter Weather Advisory while we
  show rain); it is never edited or hidden for that.
- **NWS forecast text**, shown as the National Weather Service's own words in a clearly labeled place, never next to our numbers as if
  it measured the same thing, and never used to build our words.
- **The raw radar**, as a layer a visitor chooses, labeled as the radar's reflectivity and its own type label.
Everything else on the page is ours and follows 10.1 to 10.7.

### 10.9 Order of work (amends Part 9)

Building the timeline comes before more forecast work, because every forecast improvement added before it widens the mix of sources on
the page.
1. Write the timeline (10.1) from the sources in use today: the NWS grid, our hourly correction, our day 1 to 3 forecast, our precipitation
   estimate and type, the radar forecast, with the definitions of 10.3, the checks of 10.4, the manifest of 10.5 and the storage of 10.6.
2. Switch every display to it, one quantity at a time and everywhere at once (10.2).
3. Audit the site against it: every display either reads the timeline or is a defect.
4. Then continue Part 9 (the learned blend, type beyond 2 hours, the temperature present) as changes inside the timeline, each passing the
   ship rule and the checks.

### 10.10 Status of step 1 (2026-12-13)

`worker/timeline.js` builds the timeline of one place from the parts the Worker already gathers for `/v1/forecast` (the NWS grid, our
next 12 hours, our days 1 to 3, the station report). It is a pure function with the checks of 10.4 built in, tested in
`worker/timeline.test.mjs` on synthetic inputs (each rule of 10.3, 10.4 and 10.7, and that each check catches the fault it is for) and on
recorded responses for nine places (Kansas City, Seattle, Denver, Miami, Boston, Phoenix, Buffalo, Anchorage, Salt Lake City): every
check passes.

What it does:
- hours from the past hour to day 7; our day 1 to 3 and our next 12 hours replace the official values as on the page today, and where
  each ends its difference from the next source fades out over 6 and 3 hours (10.7); the current hour, before our first hour, leans
  halfway toward it; a station report less than 90 minutes old (the page's existing rule) sets the current hour and fades out over 3 hours;
- days (6 AM to 6 AM) and nights (6 PM to 6 AM), each with its high (7 AM to 7 PM) or low (7 PM to 8 AM), chance, amount, snow, types, sky and words; the
  curve is moved to reach the stated high and low (our day 1 to 3 values, else the NWS grid) except where our next 12 hours are, and the
  high and low are then read off the curve, so the hours and the day always agree;
- words from the numbers only (the NWS chance terms, type from the type shares, sky from the NWS cover classes).

Stopgaps, each to be replaced inside the timeline:
- the chance is the NBM's (RESEARCH 25, live 2026-12-13): each hour its 1-hour chance to 36 hours, else its 6-hour chance converted to
  one hour; each night its 12-hour chance; each day a calibrated chance from its 12- and 6-hour chances, never below the highest hour.
  Outside the NBM CONUS grid (Alaska, Hawaii, Puerto Rico) the NWS grid's 3- to 12-hour blocks remain, carried per hour with the day
  the highest block chance;
- amounts are the NWS 6-hour amounts spread evenly over their hours;
- the type is the NWS grid weather; the 5-minute radar part (our estimate and type, the 90-minute sentence) is not yet in the timeline.

Decided by the owner on 2026-12-13: the high and low follow the NWS periods (above, 10.3). With them, the high and low shown equal the
stated high and low on all 55 recorded days and 63 nights after the first (the first day and night are under way and keep our hourly
forecast). Cost:
- A build takes about 1 to 9 ms of CPU in a warm Worker and about 25 ms in a cold one (Node on this machine). The owner's account is on
  the Workers paid plan, which allows far more CPU per request and includes 30 million CPU milliseconds a month for the account; at 10 ms
  a build, even 100,000 page views a month use about 1 million. The inputs it is built from are each cached by the Worker as before, so a
  build costs only its own CPU. The output is about 60 KB of JSON for a week, about 6 KB compressed.

### 10.11 Status of the switch (step 2, built 2026-12-13, not yet live)

Done as one release, as the owner chose (traffic is low and the old page already had inconsistencies), on the working branch only:
- the Worker's `/v1/forecast` streams two parts, `tl` (the timeline, built per request from the cached parts) and `alerts`; a timeline
  that fails a check is logged and replaced by the last one for the place that passed (kept in the Cloudflare cache for 6 hours, marked
  `stale`), or sent as it is when there is none;
- the page draws everything from the timeline: the current conditions, the Today sentence and what is ahead, the hours, the days and
  nights and their words and symbols; its own forecast code (the NWS fetches, the merging of our hours and days, the words) is removed.
  The NWS text is shown as quoted content, labeled as the NWS forecast; alerts still come from the NWS (through the Worker, else directly);
- the map colors echo by our estimate's type where it has weight, and draws echo our estimate finds not reaching the ground faint;
- `node worker/timeline.test.mjs` runs before every Worker deploy.

Checked locally with recorded inputs for Kansas City, Seattle, Buffalo, Anchorage and Miami: Today, Week and the radar map render with no
page errors, and the numbers shown equal the timeline's.

Stopgaps that remain (each inside the timeline, so the page does not change when they are replaced): the chance from the NWS blocks
outside the NBM CONUS grid (elsewhere the NBM's, RESEARCH 25); amounts spread evenly over the NWS 6-hour blocks. The 5-minute radar part (the 90-minute strip and the radar headline) moved to the
Worker on 2026-12-18: each radar run writes the values the page read from its images at every 4.4 km cell (`pipeline/soon.py`,
`radar/v3/<issue>/soon.bin`, by tile), and `/v1/soon` reads one tile for a place and the radar run the page shows. Checked: identical to
the page's own reading at 303 places (51,813 values); the page downloads no radar images for it (69 before, at a place with snow). The
words of the strip and the headline are still made in the browser from those values; if the Worker has none, the page reads the images
as before.

Type to 10 hours (2026-12-13): `pipeline/ptype.py`, a second job of the hourly workflow, writes `type/<T>/` (snow and icing, T to T+9 h, on
the 4.4 km working grid, in tiles read by byte range). The map's model hours take their type from it, and so does the "now" frame where it
fell back to the HRRR's snow category; the Worker reads the place's cell (`typePart`) and the timeline sets the type of the hours it covers
(`ourType`: icing at 0.5, else snow at 0.5, else rain, as tested in RESEARCH 23). After those hours the type is the NWS grid's weather.
One rain-or-snow call (2026-12-18, RESEARCH 30): the radar part (the "now" frame and the radar forecast to 2 hours) takes its snow and
icing values from the hourly type, for the hour the timeline gives that time (the plane valid at the end of the clock hour), so the map,
the 90-minute strip, the headline and the hours agree (`present.py`, after the frames are moved; `info.type_first2h`). The radar-based type
of RESEARCH 21 and 22 stays only where the hourly type has no value. In a first run it changed rain or snow at 3.5% of the wet area now and
about 10% at 90 minutes.

Chance of precipitation from the NBM (2026-12-13): `pipeline/pop.py`, a job of the days 1 to 3 workflow (four times a day), writes
`pop/<T>/` (the NBM's 1-hour chances to 36 hours and its 6- and 12-hour chances to 174 hours, as whole percents in tiles on the NBM
grid). The Worker reads the place's cell (`popPart`); the timeline gives each hour its 1-hour chance, else its 6-hour chance converted to
one hour, each night its 12-hour chance, and each day the calibrated chance of RESEARCH 25 (`POP_FIT`), never below its highest hour. The
next-precipitation sentence, when no hour is likely, names the first of today, tonight, tomorrow and tomorrow night with a chance of 20%
or more, with that period's chance.

---

## Sources

- RRFS and REFS implementation: [Service Change Notice 26-48, latest update](https://www.weather.gov/media/notification/pdf_2026/scn26-048_Updated_RRFS_and_REFS_Implementation_aad.pdf); [AWS operational bucket](https://github.com/awslabs/open-data-registry/blob/main/datasets/noaa-rrfs-ops.yaml) (checked 2026-12-12: daily folders through 2026-12-12); [GSL RRFS page](https://gsl.noaa.gov/rrfs/)
- NOAA AI models: [Service Change Notice 25-89 (AIGFS, AIGEFS, HGEFS)](https://www.weather.gov/media/notification/pdf_2025/scn25-89_AIGFS_AIGEFS_and_HGEFS.pdf); [EPIC announcement](https://epic.noaa.gov/noaa-deploys-new-ai-driven-global-weather-models/)
- MRMS products: the `noaa-mrms-pds` bucket listing (PrecipRate, PrecipFlag, RadarQualityIndex, Model_WetBulbTemp, lightning probability, multi-sensor QPE; checked 2026-12-12)
- RTMA and URMA: the `noaa-rtma-pds` and `noaa-urma-pds` buckets (checked 2026-12-12)
- GOES products: the `noaa-goes19` bucket listing (cloud mask, cloud height, rainfall rate, GLM lightning, land surface temperature; checked 2026-12-12)
- Satellite-based nowcasting: [Global MetNet (arXiv 2510.13050)](https://arxiv.org/abs/2510.13050)
- mPING access and licenses: [mPING data access](https://mping.ou.edu/static/mping/access.html); [MRMS type against mPING](https://repository.library.noaa.gov/view/noaa/32175)
- NBM version 5 winter elements: carried over from the earlier research notes in this session (the NBM v5.0 technical pages on vlab); the `noaa-nbm-pds` bucket now also holds `blendv5.1`
