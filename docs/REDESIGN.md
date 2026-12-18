# Redesign: one value per quantity, place and time (plan, 2026-12-18)

Follows `docs/CONSISTENCY.md` (the audit). Nothing here is built. It ends with the decisions the owner makes before any building.

## The target

**One forecast store.** For every quantity the page shows, the pipeline keeps one gridded field from now to day 7: one value per cell and
time. Every display reads it: the Worker reads a place's cell to build the timeline, and the map draws the field itself. A source never
reaches a display except through the store.

```
 sources (radar every 5 min, our models hourly, NBM 4 times a day, ...)
        |
        v
 compose job (GitHub Actions): merges them into the store, with tested handovers, and checks it
        |
        v
 store in R2: fields/<issue>/  (tiles read by byte range, as type/ and pop/ are today)
        |                                   |
        v                                   v
 Worker: the place's cell -> timeline      map: draws the same fields
        |
        v
 page: draws the timeline only (no source, no override, no decision in the browser)
```

The quantities: temperature, dew point, wind speed, gust and direction, cloud cover, precipitation (chance, type, amount, snow amount,
start and end), thunder, visibility and fog. Observations stay observations: the station report is "now" for temperature, wind and the rest,
and the radar is "now" for precipitation. Both enter the timeline in the Worker, never in the browser.

## Which source fills each part (subject to the tests below)

| Time | Precipitation | Temperature, dew point, wind | Cloud cover | Type |
|---|---|---|---|---|
| Now | radar and the learned estimate | station report (else the field) | satellite | ours (RESEARCH 30) |
| 5 minutes to 2 hours | radar forecast, in 5-minute steps; the hours it covers take their chance and amount from it | our hourly correction | to test: satellite forecast or NBM | ours |
| 2 to 10 hours | NBM chance and amount, handed over from the radar at 2 hours | our hourly correction to 12 hours | NBM | ours |
| 10 hours to day 3 | NBM chance and amount | our day 1 to 3 forecast | NBM | NBM |
| Days 4 to 7 | NBM | NBM | NBM | NBM |

The NBM replaces the NWS forecast grid (api.weather.gov) as the backbone for numbers. Its chance and amount come from one model run, so an
hour's chance and amount agree with each other, which the NWS amount spread evenly over 6 hours next to the NBM chance cannot. The NBM
covers Alaska, Hawaii and Puerto Rico on its own grids, which removes the last stopgap in the timeline. The NWS stays for what is its own:
alerts, hazards and the forecast office's written text, quoted and labeled.

## The rules that make it consistent

1. **One merge, in one place.** The compose job merges the sources into the store. The Worker adds only the observations (station report,
   radar now) and the 5-minute radar steps, by a fixed rule that the timeline's checks test. The browser decides nothing.
2. **The map draws the store.** The radar loop's first 2 hours are the radar part (as now). Its model hours, the cloud forecast and the
   snow maps (next 24, 48, 72 hours) become drawings of the store's fields, so the map at a place equals the forecast for that place.
3. **One rule for "precipitation shown".** Where the map draws precipitation in a future hour, that hour's chance at the place is at least
   the same threshold, and the reverse (decision 1 below).
4. **Hours covered by the radar take its values.** The 5-minute steps become part of the timeline: an hour inside the radar's 2 hours gets
   its chance from a calibrated radar model, its type from the one call, its amount from the radar rate, and its start and end times from
   the steps. The headline, the strip, the tile, the "Now" column, Coming up and the hours then read the same numbers.
5. **Checks fail the build.** The timeline's checks (SYSTEM.md 10.4) extend to every pair of displays the audit lists: headline against the
   hours, tile against the day, "Now" column word against its icon, chance against amount, map field against the place's hours. A failed
   check stops publication; it is not logged and shown anyway.
6. **One automated page test.** A Playwright test renders the page for recorded inputs at many places and reads every display back,
   failing on any disagreement. It runs before each deploy.

## Tests before building (premise tests, then the ship rule)

| # | Question | How | Decides |
|---|---|---|---|
| T1 | Can the store be served? Size per issue, compose time, Worker CPU per request | Build one issue from live NBM and our products; measure | Grid spacing by lead (e.g. 4.4 km to 48 h, coarser after) |
| T2 | NBM against the NWS grid for amount, cloud cover, wind and temperature, days 1 to 7 | Held-out dates, station reports (RESEARCH protocol) | NBM as the backbone |
| T3 | A calibrated chance from the radar for the hours it covers, against the NBM 1-hour chance | The record of published radar forecasts at stations, scored against station reports | Rule 4 |
| T4 | Amount from the radar rate in the first 2 hours, against the NBM amount | Gauges (MRMS multi-sensor and station amounts) | Rule 4 |
| T5 | Cloud forecast to 2 hours: satellite extrapolation against the NBM | RESEARCH 12 cases, station sky reports | The cloud row of the table |
| T6 | NBM type after hour 10 against the NWS grid's weather | RESEARCH 23 rows | The type row |

## Order of work

1. Premise test T1, and the tests T2 and T3 (the ones the design depends on).
2. The store and the compose job, filled from today's sources first, then the Worker reading it; the timeline built from the store gives
   the same page as today, checked place by place.
3. Switch the sources in the store as their tests pass (NBM backbone, radar chance and amount).
4. The radar part into the timeline; remove every browser override (`precipNow()` and the rest).
5. The map draws the store (model hours, cloud forecast, snow maps).
6. The checks that fail the build, and the page test.
7. Docs and the About page, true to what was built.

Each step is finished and tested before the next one starts. None of the audit's mismatches is fixed partway and left.

## Decisions for the owner

1. **What the map draws for a future hour.** (a) Precipitation where it is most likely (chance 50% or more), so map and hour agree on a
   clear threshold; or (b) the chance itself as shading. Recommended: (a), with the intensity from the amount, because a radar-like
   picture is what visitors read and the threshold makes the rule exact.
2. **The live contradictions in the meantime.** The redesign takes several steps. The audit's mismatches 1 to 4 are on the page now. The
   options: leave them until the redesign replaces them, or hide the conflicting values now (for example, the hours inside the radar's 90
   minutes show the radar's state instead of a chance). Hiding is itself a stopgap; under the new rule it needs your approval.
3. **The order above**, or a different priority.
