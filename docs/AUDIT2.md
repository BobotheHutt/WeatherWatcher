# Audit 2: rule breaks not yet listed, and cost (2026-12-18)

Scope: the code as it runs on `main` (Worker, timeline, page, nowcast and hourly workflows, R2 bucket), read against SYSTEM.md Part 10,
`docs/CONSISTENCY.md` and REDESIGN.md revision 4, with an eye to cost. Measured the same day: the step times of the last 12 nowcast runs
(Actions API) and the R2 bucket listing (object counts and bytes). Nothing was changed. The live site and API were not queried; rule breaks
below are read from the code (as CONSISTENCY.md does), not observed on a page.

Section A lists rule breaks that CONSISTENCY.md does not list. Each one is live now, so by the engineering rules it is raised before other
work, with its fix. Section B is the measured capacity of the 5-minute job, which T1 (REDESIGN step 1a) depends on. Section C is cost, with
the less obvious options. Section D is what I suggest doing, in order.

## A. Rule breaks not in CONSISTENCY.md

| # | What can disagree | Where in the code | Fix | Fits |
|---|---|---|---|---|
| A1 | **Gust below the sustained wind.** Our next 12 hours and our days 1 to 3 replace the wind speed, but the gust stays the NWS grid's. Where our wind is higher than the NWS gust, an hour shows a gust lower than its wind. The direction also stays the NWS grid's under our speed. | `timeline.js` `hoursFrom` (`h.wind = x.wind`, `h.gust` untouched) | Check: gust ≥ wind in every hour (10.4). Until the store has a gust of its own, raise the gust by the same change as the wind (keep the NWS gust factor) and drop a gust that is not above the wind. | 1c |
| A2 | **Thunder chance above the precipitation chance.** The chance is the NBM's, the thunder chance the NWS grid's. An hour can show 40% thunder and 10% precipitation, and "Showers and Thunderstorms" is chosen from the NWS thunder while the chance word comes from the NBM. | `hoursFrom` (`thunder`), `headline`, `typeWord` | Check: thunder ≤ chance of precipitation. Source: NBM thunder (T8 already plans it); until then cap the thunder chance at the hour's chance. | 1c, T8 |
| A3 | *Done 2026-12-18 (step 1b): the line shows the time of the manifest version the page reads.* **"Forecast updated 9:30 AM" names the NWS grid's time,** while the hours shown come from our correction (hourly), our days 1 to 3, the NBM chance and our type, each with its own issue time. The line states a time that is not when the numbers on the page were made. | `app.js` `renderNow` (`d.updated` = `grid.updateTime`) | Show the manifest's build time once 1b exists; until then the newest of `versions()`, or drop the line. | 1b |
| A4 | **The day and night chances cover other hours than the day and night they label.** `popPeriod` rounds each period to the NBM's 6-hour windows in UTC. On Pacific time a day (08 to 08 UTC) becomes 06 to 06 UTC, which is 10 PM to 10 PM. A night (6 PM to 6 AM) becomes 4 PM to 4 AM. Eastern is 1 hour off. 10.3 defines the day as midnight to midnight. | `timeline.js` `popPeriod` (`r6`) | The hours to 36 hours have the NBM's 1-hour chances, so today, tonight and tomorrow could be combined from the hours of exactly that period. That is a new day chance and must pass the ship rule against RESEARCH 25's (fits T10). After 36 hours, state the period as the NBM window it is, or accept a stated tolerance. **Your decision:** 10.3's definition and the tested day chance pull against each other. | T10 |
| A5 | **Alerts come from three places at three times.** The place list comes from the Worker (per point, cached 60 s). The page then refreshes it straight from api.weather.gov (`refreshAlerts`, `nwsAlerts`). The map layer comes from the national list (`/v1/alerts`, cached 60 s, read on its own schedule). An alert can show on the map at the place and not in the place's list, or the reverse, for a minute or more. The page also merges the grid's hazards under the same names. | `index.js` `alertsPart`, `mapAlerts`; `app.js` `refreshAlerts`, `hazards` | One national alert list per minute with a version in the manifest (REDESIGN section 4 already names "the alerts"). The place list is the national list filtered to the place, and the map draws the same version. The page stops calling the NWS directly. See C4 for doing this without Actions. | 1b |
| A6 | **Two "highs" for today.** The Today line says "This afternoon … high 52°" after noon, while the hero and the current conditions say "High 52°" without a qualifier. After noon both are the highest of the remaining hours, so "High" can be below a temperature already observed today. | `app.js` `todaySentence`, `renderNow` | Use one label everywhere ("High this afternoon" after noon, as the NWS drops "Today"). Or define today's high to include the observed hours, a 10.3 change and your call. | wording |
| A7 | **The 10.4 checks skip parts of the nights.** The days are checked for amount = sum of hours and words = numbers; the nights are not (only the low and the chance). | `timeline.js` `check` | Add both checks for nights, with tests. | 1c |
| A8 | **The station report is read twice, at different times.** The learned precipitation estimate uses the METARs present.py fetched at run time, and the Worker fetches the report shown as "now" per request. The two can be different reports, which is one way CONSISTENCY rows 4 and 5 happen. | `present.py` `station_reports`; `index.js` `obsPart`, `metars` | One national station file per cycle, versioned in the manifest. The estimate and the Worker both read it (C4). | 1b |

**Done 2026-12-18 (A1, A2, A7), in `worker/timeline.js` with tests in `worker/timeline.test.mjs`:** where our wind replaces the NWS
grid's, the NWS gust is scaled by the same factor, and a gust not above its wind (an hour's, a report's, or a period's strongest) is dropped.
The chance of thunder is capped at the hour's chance of precipitation. New checks: gust above wind and thunder at most the chance of
precipitation, for hours, days and nights; for nights, amount equal to the sum of their hours and words and icon matching the numbers. A
night of which only its low's hours are left is checked on those hours, as it is summarized. Both remain stopgaps for the sources: the
store's own gust and the NBM thunder (T8) replace them.

**A1 changed 2026-12-22:** the gust now moves with our wind by the same amount, not the same factor, in the store (`pipeline/store.py`, both its fields and its reference) and in `worker/timeline.js`. Where the NBM wind was near zero the factor was meaningless: at Boise on 2026-12-23 22Z (NBM run 2026-12-21 12Z) the NBM had a 7 mph gust over a wind of 0.07 mph, our days 1 to 3 wind of about 3.5 mph made the gust 346 mph, and the store's check stopped the 15:19Z store run (the store keeps hundredths up to 327.67). With the same amount the gust stays as far above the wind as the NBM has it (here 10.3 mph).

A1, A2 and A7 are small and belong in step 1c. A3, A5 and A8 come with the manifest, step 1b. A4 and A6 need your decision.

## B. The 5-minute job is already at capacity (measured)

Last 12 nowcast runs, 2026-12-18 15:15 to 16:05 UTC:

| | Seconds |
|---|---|
| Job, start to end | 196 to 294 (median about 260) |
| `pip install` | 12 |
| Compute (`nowcast.py`) | 128 to 187 |
| of which (one run): download 4, HRRR handover to 6 h ("long") 26, 1 km loop ("fine") 52, learned estimate ("present") 50 | |
| Upload and deletes | 13 |
| Satellite, snow maps, station record, data branch | about 13 |

- Jobs take up to 98% of the 5-minute interval. Each dispatch waits for the run before it to finish (`concurrency: nowcast`): the run
  dispatched at 15:55 started its job at 16:01. The effective cycle is the job time, not 5 minutes, and the radar on screen is older than
  it needs to be. MRMS scan 16:04:38 was published about 16:08:30, then the page's 2-minute poll adds up to 2 minutes more.
- GitHub's backup schedule still fires (a `schedule` run at 15:26 in the window) and queues an extra run behind the dispatched ones.
- **T1 consequence:** the radar part of the store cannot be composed inside this job as it is. Section 0's pass rule ("compose time well
  under the interval") already fails for the radar part today, before anything is added. T1 should measure what the job looks like after
  the redesign removes work from it (C1), not add to the current job.

## C. Cost, including the less obvious options

What the money is today: Workers paid plan ($5 a month, already paid). Actions is free on a public repository. R2 is inside its free tier
but close: about 7.7 GB stored of 10 GB, and about 30,000 writes a day (93 files per radar run × 288 runs, plus scans, satellite, records),
which is about 0.9 million of the 1 million free writes a month. Going past either costs cents: $0.015 per GB-month and $4.50 per million
writes. So the real costs are runner time (and with it the terms risk), radar freshness, and dependence on outside APIs per page view, not
dollars. In order of value:

**C1. Take work off the 5-minute critical path.**
- The redesign removes the biggest part of it: after 2 hours the map draws the store's 50% chance (rule 3), so the HRRR handover frames to
  6 hours (`longrange.py`, 26 s and most of the 93 files per run) go away. Count this in T1.
- Satellite, snow maps and the station record do not need the radar's critical path. The snow maps' sources change hourly or slower, and
  checking them every 5 minutes is wasted work. Run them as a parallel job or on their own dispatch minute.
- A prebuilt pipeline image (a public container on ghcr.io, free) removes the 12 s `pip install` from every run, which is about an hour of
  runner time a day. It is also the step AUDIT.md section 6.5 says makes compute portable to Cloudflare Containers or elsewhere.
- Profile `fine` (52 s) and `present` (50 s) before changing them. PNG encoding and per-frame work are the usual suspects. Not measured here.

**C1 stage 1 built 2026-12-18 (`.github/workflows/nowcast.yml`, `.github/actions/pyenv`).** The workflow has four jobs, each with its
own concurrency group, so only the radar job waits for the radar job before it:
- **radar:** MRMS, the compute, the upload, `meta.json` and the `data` branch, then the station record;
- **satellite** and **snow:** run beside the radar job, each writing its entry to R2 after its files (`sat/latest.json`, new;
  `snow/index.json`, as before). The radar job copies both into `meta.json` just before it publishes, so the page reads the same
  `meta.json` as before; satellite frames can lag one cycle;
- **cleanup:** after the radar job, deletes the radar files past their time.

Also: the Python packages come from a cached environment instead of `pip install`; the listings and uploads run in parallel. Measured by
`research/store_t1_actions.py` once a day of runs has passed (RESEARCH 31).

**C1 stage 2 built 2026-12-18 (`pipeline/nowcast.py`, `pipeline/fine.py`).** The images are encoded in 4 threads and the 1 km leads are
computed in 4 threads; the output is byte for byte the same (checked on replayed inputs, RESEARCH 31). The compute here fell from 188 s to
100 to 121 s. On a day of runs (2026-12-18 17:55 to 2026-12-19 17:55 UTC, 293 runs; RESEARCH 31) the
radar job took 135 s at the median and 159 s at the 90th percentile: the median meets the target, the max (470 s) does not, because of one
run whose checkout waited 300 s on a timed-out connection to github.com (its pipeline took 118 s; the next longest job 175 s).

**C2. Then run the radar on each new MRMS scan.** MRMS publishes every 2 minutes. With a critical path of about 60 to 90 s, a run per new
scan (the Worker's cron checks the public bucket listing each minute, as AUDIT.md 6.4 proposed) shows radar about 2 to 3 minutes old instead
of 4 to 9. At about 720 runs of 1.5 minutes that is about 1,080 runner minutes a day, less than today's 1,365. It is fresher at about the
same compute, but more runs means more exposure to the GitHub terms risk (AUDIT.md section 5, finding 4).

**C3. Stop asking the GitHub API on page views.** *Done 2026-12-18 with step 1b: page views read only R2 and the Worker; the `data` branch
is no longer written.* The Worker reads the radar `meta.json` through the GitHub API (`headSha`, every 20 s
per isolate) and raw.githubusercontent.com. It uses the same token that dispatches every workflow, limited to 5,000 requests an hour. Each
busy isolate can use up to 180 an hour, so about 25 busy isolates use up the token. Then the dispatches fail and every pipeline stops. **This
is the one finding where more traffic breaks the site.** The manifest in R2 (1b) removes it. Do 1b before anything that could bring traffic,
and retire the `data` branch in the same change.

**C4. Light, frequent jobs in the Worker's cron, not Actions.** Two jobs fit the Worker better than a runner. Each needs an R2 binding on
the Worker, an owner step.
- **Station reports:** aviationweather.gov publishes every current METAR as one cached file (about 1 MB compressed). A Worker cron each
  minute can write one national station file to R2. The estimate (present.py) and the Worker's "now" both read the version the manifest
  names (fixes A8). This also removes two or three upstream calls per station per page view (`obsPart`, `metars`, `pres3h`). Estimate
  about 50 to 100 ms of CPU a run, about 4 million of the plan's 30 million CPU ms a month. To be measured.
- **Alerts:** one national list per minute, written by the same cron, versioned in the manifest (fixes A5). It replaces the per-point
  alert calls and the page's direct calls to the NWS.

**C5. Key the Worker's caches by grid cell, not by coordinates.** Every per-place cache key uses the coordinates to 4 decimals (about 10 m),
so two visitors in the same neighborhood never share an entry. Snap the place to its cell (the grid that open point 1 of REDESIGN section 0
chooses) and key by cell and manifest version. One timeline per cell and version is also the consistency rule, stated in the cache: two
visitors 100 m apart in the same cell see the same forecast. CPU per build is small (1 to 9 ms), so the gain is in upstream calls and
latency, not money.

**C6. Bundle each run's files.** 93 separate files per radar run could be one range-readable file per run, as `soon.bin` already is. That is
about 26,000 fewer writes a day, and the browser can fetch frames with range requests. Worth it only if the writes pass the free tier after
C1. The cost is cents either way.

Not recommended: anything whose only purpose is staying in R2's free tier. The overage is cents a month.

## D. Suggested order

1. Now, small: A1, A2, A7 as checks and fixes in step 1c (Worker change, needs your go-ahead).
2. Step 1a (T1) measured against the job after C1, not the current job. The pass rule as corrected (jobs at once, dispatches, run time
   against the interval, terms risk named).
3. Step 1b, the manifest, together with C3 (no GitHub API on page views, the `data` branch retired), A3, and the alert and station files
   of C4 if you add the R2 binding.
4. C1's split and the pipeline image before the store's compose jobs are added. Then C2.
5. Decisions for you: A4 (the day as defined, or the tested NBM windows) and A6 (one label, or today's high including observed hours).

Also noticed, low priority: `site/preview/` is a full copy of the site (identical `app.js` today), deployed and public. If it drifts, there
are two versions of the site. Retire it or mark it `noindex`.
