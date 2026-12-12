# Verification standard and audit

Draft, 2026-12-12. This document has two parts:

1. **The standard:** how a product is verified before it ships and while it is live.
2. **The audit:** everything on the site now, measured against that standard.

It was written after the owner compared our radar forecast with weather.com over the Mountain West in December. Our 2 to 6 hour frames showed much less light snow. That led to the finding that no radar test had ever scored light precipitation or snow. Nothing in this document has been built or changed yet.

## Why the process failed

These are the process failures behind the light-snow gap, so the standard below can be checked against them.

1. **We tested what was easy to measure, not what visitors need.**
   - Each test asked whether a method beats a baseline on one score. Every radar decision rests on CSI at 30 dBZ.
   - Nobody first wrote down which weather each product must handle.
2. **The truth was often the input.**
   - The radar forecast was scored against the radar, and the cloud forecast against the same cloud mask it starts from.
   - Where the truth is blind (radar in the western mountains, shallow snow, drizzle), the product cannot be found wrong.
3. **Pooled scores hid weather regimes.**
   - National totals are dominated by large rain systems, mostly in the warm season.
   - Regional splits were rare and had no intervals.
   - Seasonal splits were made only after a problem appeared, as with the December lows.
4. **The ship rule protected the wrong thing.**
   - "Beats the baseline on held-out dates" proves one improvement on one score.
   - It does not ask whether anything got worse in some region or season, whether the baseline is adequate, or how we compare with what visitors see elsewhere.
5. **Problems were found by the owner, not the process.** Examples are the western cold lows, the remark that it is winter, and light snow.
6. **Early framing hardened into the standard.**
   - The first radar test used one afternoon window (21:00 to 22:30 UTC).
   - Later tests inherited its thresholds and its truth source without revisiting them.

## Part 1. The standard

### 1.1 A verification card for every product

Every product the site shows has a card, written before it is built and kept current. "Product" means each thing a visitor reads: a number, a sentence, a map layer, a time loop. Products we take from NOAA unchanged also get one. The card states:

| Field | Content |
|---|---|
| Visitor question | What the visitor uses it for, in their words ("will it snow here in the next hour?") |
| What is shown | The exact field, threshold, wording and fallback |
| Required regimes | Which cells of the regime matrix (1.2) apply, and why any do not |
| Truth | At least one source independent of the product's inputs (1.3), and its known blind spots |
| Metrics | For each regime: the scores and thresholds (1.4) |
| Baselines and benchmarks | What it must beat (the source it improves on), and what it is compared with (1.5) |
| Status per regime | Passed, failed, not tested (a known gap, listed), or not applicable |
| Live monitoring | How it is scored every day once live, and what triggers a review |

A product is finished only when every required regime has a status. "Not tested" is allowed, but it must be written down and appear in the gap log (1.7).

### 1.2 The regime matrix

Each card picks the rows that apply. A test reports results for every chosen cell, with intervals.

| Dimension | Cells |
|---|---|
| Season | Winter (Dec to Feb), spring (Mar to May), summer (Jun to Aug), fall (Sep to Nov) |
| Region | Pacific coast; interior West (mountains and basins, west of about 105 W); Plains; Midwest and Great Lakes; Southeast and Gulf; Northeast |
| Time of day | Night, morning, afternoon, evening, in local time (all four issue hours of the day, not one) |
| Intensity | Light, moderate, heavy (for precipitation: 10, 20, 30 and 40 dBZ, or 0.01, 0.1 and 0.25 inch per hour) |
| Precipitation type | Rain, snow, mixed and freezing (freezing rain, sleet), drizzle |
| Terrain | Elevation bands; near the coast; valleys against slopes where stations allow |
| Weather type | Fronts, convection, widespread steady precipitation, lake-effect snow, fog and low cloud, clear and calm nights |

Rule of thumb: if visitors in a region or season would notice a failure, that cell is required.

### 1.3 Truth sources

- **Independent of the inputs.** At least one truth source must not be built from the product's own inputs.
- **Radar is not enough for precipitation.** It may be one truth, never the only one.
- **Weaknesses are written down.** Each source's known weaknesses go on the card, so a pass is read in that light.

| Quantity | Truth sources | Known weaknesses |
|---|---|---|
| Precipitation occurring, and its type | METAR present weather (RA, SN, DZ, FZRA, PL, UP); ASOS precipitation identifier | Airports only; light snow and drizzle sometimes missed; human-augmented at some sites only |
| Precipitation amount | ASOS hourly precipitation; CoCoRaHS daily reports; MRMS gauge-corrected precipitation estimate | Heated gauges undercatch snow; CoCoRaHS is daily; the MRMS estimate is partly radar |
| Radar echo | MRMS reflectivity | Beam blockage and overshooting in the mountains; shallow snow and drizzle missed; clutter |
| Snowfall and depth | NOHRSC snowfall analysis; CoCoRaHS and NWS snow reports; SNOTEL | SNOTEL is mountain-only; analyses blend models and reports |
| Temperature, dew point, wind | ASOS and AWOS; METAR 6-hour maximum and minimum | Airports only; the observing window of the maximum and minimum (13h); sensor siting |
| Clouds | ASOS ceilometer (below about 12,000 ft); GOES products other than the input; surface reports | Ceilometers miss high cloud; satellite cloud masks disagree with each other |

### 1.4 Metrics

- **Precipitation areas:**
  - CSI, POD, FAR and area bias at several thresholds, always including a light one;
  - FSS at two neighborhood sizes;
  - all of these for each regime.
- **Precipitation at a point:**
  - hit rate and false alarms for "precipitation now" and "in the next hour", against station reports;
  - timing errors of start and end;
  - type accuracy (rain, snow, mixed).
- **Continuous values** (temperature, dew point, wind): MAE and bias, by regime.
- **Probabilities** (when shown): reliability and Brier skill.
- **Intervals and dates:**
  - every result comes with a bootstrap interval over dates;
  - development and held-out dates as in CLAUDE.md.

### 1.5 Ship and keep rules (replacing the single rule)

A change ships only if it meets all four rules:

1. **Target gain:** better than the baseline on its target metric, on held-out dates, with an interval that excludes zero.
2. **No regime made worse:** in every required regime, the change is not worse than the baseline beyond a stated margin (the upper end of its interval below that margin). A regime that is made worse is either fixed or accepted in writing on the card, with the reason.
3. **Benchmarks are recorded:** the comparison with the NWS forecast and the raw models (HRRR, NBM) is reported. Where another provider's output can be seen but not scored, a visual case comparison is recorded.
4. **Gaps are listed:** regimes not tested are named on the card and in the gap log.

While live, a product is scored every day by regime. A regression in any regime over a running window starts a review.

### 1.6 Case reviews

- Notable weather of the week gets a short visual review. Examples: the first widespread snow, an ice storm, a severe outbreak, a busy lake-effect day.
- The review compares our product with what happened and with the NWS and other providers' pictures. It records what visitors would have seen and anything that looked wrong.
- This is how gaps outside the matrix get found before a visitor finds them.

### 1.7 Gap log

- **One list in this document** (section 2.3) holds every known gap, with its likely visibility to visitors and its status.
- **Every new test** updates it.
- **The order of work** comes from it: the gaps visitors would notice most come first.

## Part 2. Audit of what is live

### 2.1 Products and what has been verified

Status words: **tested** (passed against the stated truth), **partly** (tested, but not in some regimes that matter), **untested** (no test), **NOAA** (shown unchanged from NOAA; our part is the display).

| # | Product (what the visitor sees) | How it is made | What was tested | Truth used | Regimes covered | Status |
|---|---|---|---|---|---|---|
| 1 | Precipitation now and in the next 2 hours at the place (Today summary, "rain in N minutes", the now line) | Radar point series at the place; echo of 20 dBZ or more counts as precipitation; the station's report is used where radar does not cover the place, or where radar shows 20 dBZ or more nearby | Nothing at a point. The DESIGN candidate "rain start and end at a point, against gauges" was never run (RESEARCH open question 3) | None | None | **Untested** |
| 2 | Radar loop, observed past hour (1 km zoomed in, 4.4 km and 17.6 km zoomed out) | MRMS composite; in-between images moved along the motion | In-between images against real scans: MAE over echo of 10 dBZ or more, CSI at 35 dBZ (section 10); the 4.4 km 4x4 maximum shows 1.4 to 2.1 times the rain area | Radar | 21 UTC only; pooled US; 2025 | **Partly** |
| 3 | Precipitation type on the map (rain, snow, hail colors) | MRMS PrecipFlag | Never checked | None | None | **Untested** |
| 4 | Radar forecast, 0 to 2 hours (4.4 km zoomed out, 1 km zoomed in) | Optical-flow trajectory tracing with probability-matched blur (`trpm`) | Section 1: CSI at 20, 30 and 40 dBZ (decisions at 30), 15 to 90 minutes. Section 10: 1 km at 10 to 90 minutes, CSI at 35 dBZ | Radar | 21:00 to 22:30 UTC only; pooled US, West reported without intervals (gains smaller); 2025 | **Partly** |
| 5 | Radar forecast, 2 to 6 hours | Radar extrapolation handed over to the position-corrected HRRR (`blend`), probability matched | Section 4 and 11: CSI at 30 and 40 dBZ, FSS at 22 and 92 km | Radar | All four issue hours, all months of 2025, pooled; no gain from the position correction west of 105 W; nothing below 30 dBZ; snow never | **Partly** (light precipitation and snow untested) |
| 6 | Temperature, dew point and wind, next 12 hours (hourly correction) | NBM corrected with current station errors, HRRR, nearby stations; retrained weekly | Sections 5 to 9: MAE against the NBM and the official forecast, at stations and between stations; 2025, 2024, 2026; snow rows (section 7); coastal stations (section 14); nightly live scoring | Stations (ASOS) | All months, four issue hours; mostly pooled by region; between-station figures only where stations are as dense as at airports | **Tested**, regional and terrain splits missing |
| 7 | Temperature, dew point and wind, 12 hours to day 3; daily highs and lows | Mean of the NBM, the official forecast and GFS MOS, spread between stations; wind table | Section 13: 2025, 2026 May to November, December 1 to 8 2026; lows by time zone (13h to 13k); live daily scoring | Stations; METAR 6-hour maximum and minimum | Winter only 8 days; Mountain and Pacific cold lows unexplained beyond 13i; wind table built on May to November | **Tested**, winter thin |
| 8 | Days 4 to 7, precipitation chances, sky, gusts, condition words, snowfall amounts | NWS forecast unchanged | Nothing; the NBM against the official forecast for precipitation chances (a DESIGN candidate) was never run | None | None | **NOAA**, unmonitored |
| 9 | Current conditions | Nearest station within 30 km and 300 m of the grid cell's elevation; otherwise the forecast hour | Never checked how often the station stands in well for the place | None | None | **Untested** |
| 10 | Cloud layer and cloud forecast (marked experimental) | GOES Clear Sky Mask and 10.3 um image; extrapolation | Section 12: CSI and FSS against persistence, 1 to 6 hours | The same cloud mask product | 04 and 16 UTC; pooled; 2025 | **Partly** (truth not independent) |
| 11 | Snow layer: on the ground, past 24 to 72 hours, forecast 24 to 72 hours; amount at the place; ski areas | SNODAS, NOHRSC snowfall analysis, NWS snowfall forecast | Display only; correctness of units and placement checked by eye | None | None | **NOAA**, display unverified |
| 12 | Alerts on the map and in the page | NWS alerts and zones | Zone and polygon matching checked once (2026-12-10) | NWS | One check | **NOAA**, unmonitored |
| 13 | Almanac and climate records | NOAA ACIS | Station matching and the place pages checked when built | ACIS | One check | **NOAA**, unmonitored |
| 14 | Live scoring itself | `score.py` (hourly correction), `score13.py` (days 1 to 3 and highs and lows) | Highs and lows observation checked against the research version (2026-05-15) | METAR | Temperature, dew point and wind only; the observed low uses the 00 to 12 UTC window that 13h found biased; no precipitation is scored live at all | **Partly** |

### 2.2 What the audit found

**A. A live defect that affects light snow and drizzle now (product 1).**
- The page counts radar echo below 20 dBZ as no precipitation.
- Light snow and drizzle are often below 20 dBZ, so the summary and the "precipitation now" line can say dry while it is snowing lightly.
- Worse, when the radar covers the place, the station's own report is used only if the radar also shows 20 dBZ nearby. A station reporting "Light Snow" under weak echo is overruled, and the page says dry.
- The current-conditions words come from the same station and would still say "Light Snow", so the page can contradict itself.
- This is the product visitors read most, and it has never been verified at a point.

**B. Precipitation forecasts were verified only for moderate and heavy echo, against the radar, pooled (products 4 and 5).**
- Untested regimes: light precipitation, snow, freezing precipitation, the interior West, and winter as its own season. For product 4, also every hour outside 21:00 to 22:30 UTC.
- The truth source cannot see much of the western mountain snow, so a test against radar alone would also miss it.

**C. Precipitation type is shown everywhere and checked nowhere (products 2, 3, 5).**
- Snow and hail colors come from MRMS PrecipFlag, and the model hours use the HRRR's snow category.
- Freezing rain and sleet show as rain.
- None of this has been compared with what stations report.

**D. Nothing about precipitation is scored live (product 14).**
- The live scores cover temperature, dew point and wind.
- A regression in the radar forecast, the point summary or precipitation type would go unnoticed.

**E. Temperature products are well tested, but pooled (products 6 and 7).**
- Regional, terrain and seasonal splits are missing or thin.
- Winter is 8 days for days 1 to 3.
- The western cold bias of lows is only partly explained (13h to 13k).
- The live low uses the observing window 13h showed to be biased.

**F. Products taken from NOAA are not monitored (products 8, 11, 12, 13).**
- Our rule takes these from NOAA where we have nothing better. The standard still needs a card for each: what we show, the fallback, and a check that the display is right and current.
- For precipitation chances on days 1 to 7, the NBM against the official forecast was planned and never run.

**G. Truth that is not independent (products 2, 4, 5, 10).** The radar products are scored against radar and the cloud forecast against its own input product.

### 2.3 Gap log, in order of priority

Order: how visibly a failure reaches visitors, then how much of the year and country it covers.

| Priority | Gap | Products | What closing it takes |
|---|---|---|---|
| 1 | Light precipitation at a point reported as dry; station report overruled | 1 | Verify "precipitation now" and "next hour" at stations against METAR present weather, by type, region, season and intensity. Then set the threshold and the station rule from that test, not by assumption |
| 2 | Radar forecast and 2 to 6 hour blend never scored for light precipitation, snow or freezing precipitation, or in the interior West or winter as its own season | 4, 5 | Score at 10, 15, 20, 30 and 40 dBZ by regime against radar and METAR present weather. Compare the extrapolation, the HRRR alone and the blend |
| 3 | Precipitation type never verified | 2, 3, 5 | PrecipFlag and the HRRR snow category against METAR type, by region and season; decide how freezing rain and sleet are shown |
| 4 | No live scoring of precipitation | 1, 4, 5, 14 | Add daily scoring of the point summary and the radar forecast by regime, against METAR and radar |
| 5 | 0 to 2 hour radar forecast tested in one afternoon window | 4 | Rescore at all four issue hours and all seasons |
| 6 | Temperature products pooled; winter thin; western cold lows | 6, 7 | Report every temperature test by region, terrain and season. Extend the December check as winter goes on. Fix the live low's observing window |
| 7 | Precipitation chances and the rest of days 1 to 7 unmonitored | 8 | Score the official forecast against the NBM for precipitation chance and sky; cards for each NOAA product |
| 8 | Current conditions' station stand-in never checked | 9 | Measure how often the chosen station differs from the forecast and from the nearest other station, by terrain |
| 9 | 4.4 km images overstate rain area 1.4 to 2.1 times | 2, 4 | Score the 4x4 maximum against a mean or quantile at all zooms (open item since section 10) |
| 10 | Cloud forecast truth not independent | 10 | Score against ceilometer reports and a second satellite product |
| 11 | Snow layer, alerts and climate display correctness not monitored | 11, 12, 13 | Cards, plus automated checks that the shown data is current and matches the source at sample points |

### 2.4 What comes next

1. **The owner reviews this draft.** Is the regime matrix right, and are the rules strict enough and workable?
2. **Write the verification cards** for products 1 to 14, starting with 1, 4 and 5.
3. **Close gaps in the order of section 2.3.** Gap 1 is a live defect, so it comes first. Its test is quick (past station reports with present weather are available from the Iowa Environmental Mesonet), and the fix follows from the test.
4. **From then on, no new product or change ships without its card and a status for every required regime.**
