# Completing SYSTEM.md Part 10: one value per quantity, place and time (revision 2, 2026-12-18)

Status: plan, not built. Revision 2 after an audit of revision 1 (findings at the end). It is due a second audit before any building.

This is not a new design. `docs/SYSTEM.md` Part 10 (accepted 2026-12-13) already requires one timeline per place as the only source of
what the page shows (10.1), moves everywhere at once (10.2), checks that stop a build (10.4), one version per page load through a manifest
(10.5), storage that serves both the map and the place (10.6), blended seams (10.7) and a closed list of allowed disagreements (10.8). The
build stopped short of it: the radar's 5-minute part, the browser's own "now" decisions and the map layers stayed outside the timeline as
documented stopgaps (`docs/CONSISTENCY.md` lists the 15 resulting mismatches). This document keeps 10.1 to 10.8 unchanged and adds what
Part 10 lacked: how the store is built, which source fills each part, how chances and pictures relate, what happens when a test fails, and
the order of work.

## 1. The store

For every quantity the page or the map shows, the pipeline keeps one gridded field from now to day 7, one value per cell and time:
temperature, dew point, wind speed, gust and direction, cloud cover, chance of precipitation, the chances of rain, snow and ice, amount,
snow amount, thunder, visibility and fog. A compose job (GitHub Actions) rebuilds the affected part of the store whenever a source updates
and writes it under a new manifest version (10.5). The map draws the store's fields (10.6: one image per field and time); the Worker reads
the place's cell from the same version (10.6: tiles by place). A source never reaches a display except through the store.

Observations are not forecasts and stay observations: the station report is "now" for temperature, wind, humidity, pressure and
visibility, and the radar is "now" for precipitation. The Worker puts both into the timeline (10.7: the field around a fresh report is
blended toward it). The browser decides nothing: `precipNow()` and every other override in `site/app.js` go away.

## 2. Which source fills each part (each subject to its test in section 5)

Lower 48:

| Time | Precipitation | Temperature, dew point, wind | Cloud cover | Rain, snow, ice |
|---|---|---|---|---|
| Now | radar and the learned estimate | station report, else the field | satellite | ours (RESEARCH 30) |
| 5 minutes to 2 hours | the radar forecast's 5-minute steps (section 3) | our hourly correction | T5 decides: satellite forecast or NBM | ours |
| 2 to 10 hours | NBM chance and amount | our hourly correction to 12 hours | NBM | ours |
| 10 hours to day 3 | NBM | our day 1 to 3 forecast | NBM | NBM (T6) |
| Days 4 to 7 | NBM | NBM | NBM | NBM |

Alaska, Hawaii and Puerto Rico: no radar part, no type model and no correction today. The NBM fills every part from now on its own grids
(the station report stays "now"). Our products extend there only after their own tests on those areas.

The NBM replaces the NWS forecast grid (api.weather.gov) as the source of numbers, so an hour's chance and amount come from one model run.
The NWS stays for what 10.8 allows: alerts, and the forecast office's text in its own labeled place.

**Owner decision required (A).** On 2026-12-13 the owner decided that the day's high and low follow the NWS periods. With the NBM as the
backbone, days 4 to 7 (and the stated highs and lows after day 3) would follow the NBM instead. This reverses that decision for those days
and needs the owner's approval.

Every handover in the table is blended over a period, never switched in one step (10.7): the radar's amount to the NBM's at 2 hours, the
correction to the day 1 to 3 forecast at 12 hours, the day 1 to 3 forecast to the NBM at day 3, our type to the NBM's at 10 hours.

## 3. Chances, states and pictures: how they relate

The page shows two kinds of values, and the rule between them is exact:

- **States** (what is happening or will happen at a time): "now", every 5-minute step to 2 hours, and the map's frames. A state is yes or
  no, with a type and an intensity.
- **Chances** (the probability that something happens in an hour, a day or a night): the hours after the radar part, the days and nights.

Rules:
1. **The radar part is states.** Each 5-minute step at the place is wet or dry, with its type and intensity, exactly as the map frame at
   the place shows it (the same learned estimate and threshold). The headline, the strip, the "Now" column, the precipitation tile and
   Coming up read these steps.
2. **An hour inside the radar part is shown by its states.** If any of its steps at the place is wet, the hour shows the state ("Rain",
   with its type, intensity and minutes) and no chance; the timeline's chance for that hour is 100% for the checks. If all its steps are
   dry, the hour shows the calibrated chance of precipitation starting in it (T3), which covers new precipitation the radar cannot see.
   The hour that crosses the 2-hour edge is split: its covered steps by rule 2, the rest by its chance, combined as P = 1 - (1 - p1)(1 - p2).
   The strip shows 90 minutes and the radar part covers 2 hours; the strip is a view of the first 90 minutes of the same steps.
3. **After the radar part the map draws "likely".** A future map frame draws precipitation where the hour's chance at the cell is 50% or
   more ("precipitation likely", in the legend), with intensity from the amount. The hour at the place shows its chance; 50% or more is
   worded "likely" (the NWS terms already used). So the map shows precipitation at the place exactly when the hour says "likely" or more.
   An hour under 50% with a dry map is consistent by definition, and the legend says what the map shows.
4. **Days and nights are chances**, computed from the hours (10.3), with the radar hours counted at 100% where wet.
5. **Amounts follow states and chances.** A wet radar step carries its amount (from the radar rate, T4); an hour after the radar part
   carries the NBM amount, shown only where its chance is 20% or more, and a day's amount is the sum of its hours (10.4).

**Owner decision required (B).** Rule 3 (the map's future frames show "likely", 50% or more) against the alternative of drawing the chance
itself as shading. Recommended: rule 3, because it keeps the map a radar-like picture and makes the relation to the hours exact.

## 4. Versions and caching

- Every publish writes the manifest (10.5): the version of the radar part, each store part and the alerts. The page reads it once, the map
  and the Worker both use those versions, and the timeline names the versions it was built from. A page view never mixes two builds.
- The Worker caches a timeline by place and manifest version. The radar part changes every 5 minutes, so the timeline is rebuilt at most
  once per place per radar run; T1 measures the cost.

## 5. Tests, and what happens when one fails

No source changes without passing the ship rule. Each test has a consistent fallback, so a failed test never leaves two sources in one
display.

| # | Question | Fallback if it fails |
|---|---|---|
| T1 | Premise: store size per version, compose time, Worker CPU and cache hits per request | Coarser grid after 48 hours; fewer quantities in the map images (the place tiles keep all) |
| T2 | NBM against the NWS grid for amount, cloud cover, wind and temperature, days 1 to 7, held out | Take both chance and amount from the NWS grid (its own 6-hour chance and amount), never mixed with the NBM |
| T3 | Calibrated chance of precipitation starting in a dry radar hour, against the NBM 1-hour chance (scored with the record of published radar forecasts) | The NBM 1-hour chance for dry radar hours; rule 2 for wet hours is unchanged |
| T4 | Amount from the radar rate in wet radar steps, against the NBM amount (gauges) | The NBM amount spread over the hour's wet steps |
| T5 | Cloud cover to 2 hours: satellite forecast against the NBM | The NBM from now on; the satellite stays the observation "now" |
| T6 | NBM rain, snow and ice after hour 10 against the NWS grid's weather | The NWS grid's weather as the type source after hour 10, for map and timeline alike |
| T7 | NBM snowfall against NDFD snowfall (the snow maps' source today), held out | The snow maps and the timeline both take NDFD snowfall |
| T8 | NBM thunder, visibility and fog against the NWS grid | The NWS grid for those quantities, for every display |

## 6. Display rules carried over from 10.8

- NWS alerts: unaltered and labeled. An alert may disagree with our forecast.
- NWS forecast text: only in its own labeled place, never next to our numbers. The Week view today shows it under our day words
  (`docs/CONSISTENCY.md` row 10); it moves to its own labeled section.
- The raw radar: a layer the visitor chooses, labeled as the radar's reflectivity and its own type.
- A future wind layer draws the store's wind field (our correction), not the HRRR's raw wind.

## 7. Order of work

Each step is finished and tested before the next one starts; nothing is left half moved (10.2).

1. T1, then the manifest (10.5) and the 10.4 checks that already exist on paper, including "the map field equals the timeline".
2. T2 and T3 (the design depends on them), then T4 to T8.
3. The store and the compose job, filled from today's sources; the timeline built from it must give today's page, checked place by place.
4. The sources in the store switched as their tests pass, with their fallbacks where they fail.
5. The radar part into the timeline (section 3); every browser override removed.
6. The map draws the store: the model hours (rule 3), the cloud forecast, the snow maps.
7. The Week view's NWS text into its own section.
8. A page test (Playwright): the page rendered for recorded inputs at many places, every display read back, any disagreement fails the
   deploy.
9. Docs and the About page, true to what was built; `docs/CONSISTENCY.md` closed row by row.

## 8. Decisions for the owner

- (A) Days 4 to 7 highs and lows from the NBM instead of the NWS periods.
- (B) The map's future frames show "likely" (50% or more), or the chance as shading.
- (C) The mismatches live on the page now (`docs/CONSISTENCY.md` rows 1 to 4): leave them until step 5 replaces them, or hide the
  conflicting values in the meantime (itself a stopgap, so only with approval).

## Audit of revision 1 (2026-12-18), and where each finding is handled

1. Revision 1 restated Part 10 and dropped parts of it: this revision builds on 10.1 to 10.8 (preamble).
2. No answer to version skew: section 4 (the 10.5 manifest).
3. The 50% map rule conflicted with the 5-minute radar steps: section 3 rules 1 and 2 (radar hours shown as states).
4. Chances against pictures undefined: section 3 (states and chances, rule 3).
5. No fallback for a failed test: section 5.
6. A reversed owner decision not named: decision (A).
7. Missing tests (snowfall, thunder, visibility, fog): T7 and T8.
8. Alaska, Hawaii and Puerto Rico not covered: section 2.
9. Handovers not stated as blended: section 2, last paragraph; the 90-minute strip against the 2-hour radar part: section 3 rule 2.
10. The wind layer: section 6.
11. The Week view's NWS text next to our numbers (10.8): section 6 and step 7.
12. Caching of a timeline that changes every 5 minutes: section 4 and T1.
