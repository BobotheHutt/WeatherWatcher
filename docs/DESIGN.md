# Design

Status: planning. This describes what we intend to build and why. The evidence behind it is in [RESEARCH.md](RESEARCH.md).

## Principles

1. **Observations first.** Show what is measured now before what is forecast, and show forecasts next to what happened.
2. **Say how much to trust it.** Every nowcast carries an honest range; a forecast that is likely to be wrong should look different from one that is likely to be right.
3. **Fast and plain.** One map, quick to load, no ads, no clutter.
4. **Official warnings stay official.** The site points to the National Weather Service for warnings and never presents its own estimates as a replacement.
5. **A component ships only if it earns its place.** It must beat the baseline on held-out data, with an interval that excludes zero, and neighborhood skill and bias are reported next to CSI.

## Scope

United States first. The radar mosaic (MRMS) covers the contiguous US; Alaska, Hawaii and territories use separate domains and were added on 2026-12-26 (`docs/HANDOFF.md`). Outside the US there is no equivalent free radar, so a global version would
rely on forecasts and satellite rain estimates only.

## What we compute and what we take from NOAA (decided 2026-12-04)

Rule: we compute our own version only where we have something the national centers do not use (the newest observations every hour, corrections
for the exact place, combining sources, an honest display of uncertainty), and it ships only if it beats theirs on held-out dates. Everything else
comes from NOAA and is credited. Their product is also the automatic fallback whenever ours is missing or stale.

**Ours (tested, beats theirs; evidence in RESEARCH.md):**

| What | Starts from | Evidence |
|---|---|---|
| Rain and storm location, 0 to 3 hours | MRMS radar | Section 1 |
| Rain location, 3 to 12 hours (as chance of rain in an area, not exact cells) | Radar plus HRRR, hand-over with position correction | Section 4 |
| Temperature, next 12 hours, corrected every hour | NBM, current station errors, HRRR, cloud cover | Sections 5 to 7 |
| Dew point and wind speed, next 12 hours, corrected every hour | NBM, current station errors, HRRR | Section 8 |
| Temperature, dew point and wind, 12 hours to day 3 (built 2026-12-12) | NBM, official forecast, GFS MOS | Sections 13d to 13f |

**Candidates (ours only if they pass the same test):**

| What | Starts from | Test |
|---|---|---|
| Gusts, next 12 hours | NBM | The first test was not valid (RESEARCH.md section 8); needs an hourly gust observation |
| Rain start and end time at a point | Radar, HRRR | Against rain gauges |
| Temperature ranges, tomorrow to day 7 | NBM plus AI and physics ensembles | Must beat the NBM's own calibrated ranges |
| Chance of rain, tomorrow to day 7 | NBM | Same; otherwise the NBM's is shown |

**Theirs only:**

| What | Source |
|---|---|
| Warnings, watches and advisories (shown unaltered, above anything we compute; we never issue our own) | NWS |
| Hurricane tracks, severe-storm and winter outlooks | NHC, SPC, WPC |
| Snowfall and ice amounts | NBM, WPC |
| Air quality, smoke, UV | AirNow, NOAA |
| Global models, ensembles, data assimilation | NOAA, ECMWF (we use their output) |
| Radar and satellite data (drawing them well is ours) | NOAA |

**Entirely ours: the display.** Direct answers to the three questions visitors ask (the rest of today, tomorrow, the week); ranges and confidence
instead of single numbers; what changed since the last update; hourly updates between model runs.

## Architecture

### Decided plan (2026-12-04)

EarthTracker's split, used in full: **GitHub does the computing, Cloudflare does what must be fast and near the visitor.** The owner already pays
for the Cloudflare Workers plan (shared with other sites), and Actions minutes are free in a public repository, so the target extra cost is $0.
This settles decision 1 of `AUDIT.md` section 9: compute stays on GitHub Actions (option A), not as a stopgap; Cloudflare Containers (option B)
is the fallback only if GitHub objects to the 24/7 jobs.

```
NOAA (AWS: MRMS, NBM, HRRR) + station reports --> GitHub Actions --R2 write--> R2 "ww-data" on data.weatherwatcher.net --> browser
                                                      ^                         (Cloudflare cache, no Worker in the path)
Cloudflare Worker (cron) -- workflow_dispatch --------+
   |  KV: latest pointer, pipeline health (written only on change)
   +-- api.weatherwatcher.net: point answers from the hourly file (cached by rounded location), NWS alert relay, health
```

| Part | Where | How often | Notes |
|---|---|---|---|
| Radar nowcast | Actions | every 2 min (new MRMS composite) | Publishes the latest observed frame and the motion field only; see "Forecast drawn in the browser" |
| Next-12-hours correction (temperature, dew point, wind) | Actions | hourly | The NBM and the station reports are hourly, so more often gains nothing. Inputs by byte range from the AWS buckets; current station reports from aviationweather.gov's single all-stations file. Output: one small file per hour |
| Training | Actions | weekly | Development work, clearly within GitHub's terms. Uses as many days as have been collected (48 days beat 24 slightly, RESEARCH.md section 9) |
| Verification, deploys (site and Worker) | Actions | on change | Worker deployed from the repository with Wrangler, not pasted |
| Scheduling | Worker cron | every minute | Starts the jobs (GitHub's `schedule:` is unreliable). Watches for the new MRMS file so the job starts when data exists |
| Storage and serving | R2 on a custom domain | — | One file per frame (PMTiles for the 1 km observed radar, not thousands of small tiles), immutable names by issue time, cached a day; one `latest.json` with a short cache. Lifecycle rule deletes frames after a day |
| Point answers | Worker | per request | Read from the hourly correction file and the motion field; cached by rounded location, so many visitors in one town cost one calculation |

- **Forecast drawn in the browser.** Instead of 31 forecast images per cycle, the browser moves the latest frame along the published motion
  field on the GPU, with the same blur growing with lead time. That cuts compute, R2 writes and download size about tenfold and lets frames be
  drawn at any minute. Before it replaces the server images, it must reproduce the verified server forecast (step 5 of the nowcast pipeline,
  including probability matching) closely enough to keep its scores; checked on the development dates.
- **Expected use of the plan's included amounts** (to be confirmed against Cloudflare's current pricing before building): R2 writes about
  22,000 a month against 1 million included; storage well under 10 GB; Worker requests far under 10 million. These allowances are shared with
  the owner's other sites; the owner can see current use on the Workers usage page.
- **Left out because it does not earn its place:** ECMWF as an input to the next-12-hours correction (under 1% better, RESEARCH.md section 9;
  to be tested again for Tomorrow and the Week), and the Open-Meteo multi-model ranking (stopped).
- **Free map sources stay:** OpenFreeMap basemap, AWS terrain tiles, USGS imagery; no keys.

**Built so far (2026-12-04): the hourly correction, not yet shown on the site.**

- `pipeline/hourly.py` (workflow `hourly.yml`): station reports nearest the hour from aviationweather.gov (60 stations per request; the
  service returns at most 400 reports per request), NBM (T-2h) and HRRR (T-1h) from AWS, the correction on a 5 km grid, added to the NBM at
  2.5 km. Writes `corr/YYYYmmddHH/grid.bin` (tiles of 64 x 64 NBM points, zlib int16, about 97 MB per hour), its `meta.json` (Lambert
  conformal grid parameters and tile offsets, so the Worker reads one tile per location with a range request), `corr/latest.json`, and the
  hour's station table `archive/YYYY/mm/dd/HH.npz`. About 3 minutes per run. Tested on live data for 2026-12-04 06 UTC.
- `pipeline/train.py` (workflow `train.yml`, Mondays): retrains on the newest 60 days of the archive once it holds 14 days. The starting
  model was trained the same way on the 2026 research data (NBM version 5; issue hours 03, 09, 15, 21 UTC only, so other hours use the
  nearest of these until the archive covers them); its training rows match the research run exactly.
- **HRRR from NOMADS when the AWS copy is late (2026-12-09).** The 00 UTC issue failed every night: in the AWS copy, the 23 UTC HRRR
  run's files written after midnight (6 to 13 hours ahead) arrive together at about 00:45 to 00:55 UTC (checked 2026-12-05 to 12-08), past
  the job's 00:32 deadline, while NOMADS has them within minutes. `hourly.py` now tries the AWS copy and then NOMADS for each HRRR file
  (`corrlib.hrrr_urls`); the files are identical (all five fields checked).
  The radar forecast's handover (`longrange.py`) does the same (`source()`): without it, the run picker fell back to the 22 UTC run for
  about 50 minutes each night.
- **Training gate (2026-12-09).** `train.py` holds out the newest 7 days of the archive, trains the new model on the days before them only,
  and scores the new model, the live model and the plain NBM on the held-out days (MAE over leads 1 to 12, 95% bootstrap interval over
  whole days, as in the research). For each variable the new model replaces the live one only if it beats both with an interval that
  excludes zero; otherwise the live model stays for that variable. The model that ships is the one that was scored (trained without the
  held-out week; the next week's run includes it). `meta.json` gains `vars` (which model each variable uses, its training period and
  issue hours; `hourly.py` reads the hours per variable). The report is kept as `models/gate/YYYYmmdd.json` and shown in the job summary.
- **Daily scoring (2026-12-09).** `hourly.py` also stores the published forecast at every station in the archive table (`corr_*`: the
  value of `grid.bin` at the station's nearest grid point, T+1h to T+12h), because `corr/` is deleted after a day. `pipeline/score.py`
  (workflow `score.yml`, started by the Worker at 13:20 UTC) compares it and the plain NBM with the observations at T+L for the two newest
  complete issue days, writes `scores/daily/YYYYmmdd.json` (sums by variable and lead) and `scores/summary.json` (the last 30 days: MAE,
  bias, change and its 95% interval over days), and shows the table in the job summary. Caveat: the scores are at the stations the
  correction uses, and each station's own error at T is part of the correction around it, so they are better than the figure for a place
  between stations; they show whether the correction keeps helping as the NBM and the weather change.
- `pipeline/corrlib.py`: data access, quality control and predictors, shared by both, so the live model sees exactly the inputs it was
  trained on.
- R2 bucket `ww-data` (created 2026-12-04): `config/stations.json`, `models/current/`; lifecycle rules delete `corr/` after 1 day and
  `archive/` after 120 days. No public domain yet.
- Worker: `workflowsAt()` starts `hourly.yml` at :10 each hour, `train.yml` Mondays 03:10 UTC and `score.yml` daily at 13:20 UTC.
- Next: the point answer in the Worker (Lambert conformal lookup, one tile by range request), then the Today strip on the site.

### Built today

> The first build reused only part of EarthTracker's pattern (Actions plus a data branch plus a Worker that only starts jobs and proxies files). It is replaced by the plan above.

```
NOAA MRMS (open data on AWS) --> GitHub Action "nowcast" --> R2 (ww-data) + manifest --> Worker and site
                                        ^
Cloudflare Worker (cron every 5 min) ---+   starts the Action through workflow_dispatch
```

- **Static site** on GitHub Pages at weatherwatcher.net. Plain HTML and JavaScript; MapLibre GL for the map with an OpenFreeMap vector basemap.
- **Pipeline** is a GitHub Actions workflow that reads MRMS, computes the nowcast and publishes small files.
- **Triggers come from the Cloudflare Worker, not GitHub's `schedule:`.** On EarthTracker, GitHub never started a scheduled run (zero in over a day, including a bare-minimum test workflow), and a second repository's 15-minute cron fired only every few hours. The Worker's cron was reliable and its dispatches started on time. `schedule:` lines may stay as a backup only. The Worker needs a secret `GH_TOKEN` (fine-grained token, this repository only, Actions read and write). **It expires; put the date in a calendar.**
- **Serving (since 2026-12-18, `docs/REDESIGN.md` step 1b).** Every part is published to the R2 bucket ww-data (public at data.weatherwatcher.net), and each publishing job then writes its own entry of the manifest (`pipeline/manifest.py`, `docs/SYSTEM.md` 10.5): `manifest/latest.json` and an unchanging copy per version, `manifest/v/<id>.json`, written with R2's conditional writes so that jobs finishing at once never lose an entry (RESEARCH 32). The page reads the manifest once through the Worker (`/v1/manifest`) and names its id in every request; the Worker reads every part at that version. The `data` branch is no longer written, and page views do not reach the GitHub API.

### Days 1 to 3 (built 2026-12-12)

What the tests of `RESEARCH.md` sections 13d to 13g support, built for every place:

- **Temperature and dew point:** the mean of the NBM and the official forecast, plus the GFS MOS correction spread between stations. At
  each of about 1,900 stations with MOS, d = mean(NBM, official, GFS MOS) - (NBM + official) / 2; at every 2.5 km grid point the correction
  is sum(w d) / (sum(w) + 0.25) with Gaussian weights, sigma 50 km. NAM MOS, part of the four-forecast mean first tested, ended on
  2026-11-03; the three-forecast version passed the same test (13f). The four-forecast mean at the MOS stations themselves (13d) is not
  used separately: the grid treats every place alike.
- **Wind:** the NBM wind plus the fixed adjustment by NBM speed, local hour and day (13e, "fixed table"), from `pipeline/days13.json`
  (`research/days13_config.py`; median observed minus NBM over every 2026 date of section 13). The learned trees add only 1 to 2% more.
- **Highs and lows (added 2026-12-12, 13g):** the same method on the day's maximum and minimum: the NBM's TMAX / TMIN, the official
  maxt / mint (YGUZ98 / YHUZ98, with the days 4 to 7 files YGUZ97 / YHUZ97 for a last period they do not hold) and GFS MOS's own maximum
  and minimum (X/N), spread the same way. Periods as in the official grids (maximum 12 to 00 UTC, minimum 00 to 12 UTC, the first three of
  each kind from T); MOS ends at about T+63h, so the third maximum and often the third minimum fall back to the NBM and official mean. 13c
  had found the official highs and lows better than the NBM's alone on day 1; the mean with MOS beats them on all three days. If these
  inputs are missing the run still writes the hourly values and the page keeps the official highs and lows.
- **Not changed:** gusts, precipitation, sky cover.
- **Pipeline:** `pipeline/days13.py`, workflow `days13.yml`, started by the Worker at 03:20, 09:20, 15:20 and 21:20 UTC (issue T = 03, 09,
  15, 21 UTC, as tested): the NBM run started at T-3h, the newest NDFD files named at least 10 minutes before T (at the MOS stations only;
  the NDFD grid has the NBM's size but not its points), GFS MOS started at T-9h from the Iowa Environmental Mesonet MOS service (six
  stations per request, about 320 requests; NCEP's own server refuses requests from this kind of client). About 3 minutes. Writes
  `corr/days/YYYYmmddHH/grid.bin` (tiles as `corr/`, 3 variables x 23 leads, T+12h to T+78h every 3 hours, then 6 planes for the highs
  and lows; about 143 MB),
  `meta.json` and `corr/days/latest.json`; the bucket's 1-day rule for `corr/` removes old issues.
- **Stored as half the NBM plus the correction** for temperature, dew point, highs and lows, so the page adds half of the official forecast
  it already has (the newest one, not the one at T). Wind is stored as the forecast.
- **Worker and page:** the `days` part of `/v1/forecast` (one tile by byte range, kept 6 hours), or the page reads R2 directly. The page
  interpolates the 3-hourly values linearly to each hour and applies them from T+12h to T+78h; the hourly correction replaces them for its
  12 hours. Issues older than 9 hours are not used; without the file the hours are the NWS forecast. The hours are not marked (the blue
  underline stays the hourly correction's); About describes the method. A day's high (low) is half the official one plus ours for our
  period that holds the middle of the official period (the official periods follow local time, ours UTC).
- **Daily scoring (2026-12-12):** each run also writes `archive/days/YYYYmmddHH.npz`, the station table (every station: the NBM, the
  official forecast, the published value at the station's grid point, and for temperature and dew point the value with the station's own
  MOS left out, which is the fair figure for places between stations; the same for the highs and lows). `pipeline/score13.py`, run by `score.yml` after `score.py`, scores
  the two newest issue days whose 78 hours are all observed (the observations come from the hourly archive tables), against the official
  forecast and the NBM by day, and keeps `scores/days/daily/YYYYmmdd.json` and `scores/days/summary.json` (last 30 days, intervals over
  days). An issue day is complete about four days later, so the first scores appear four days after the first table. Checked here on
  four issues of 2026-12-08 regenerated after the fact: ours below the official forecast on every day for all three variables.
- **Highs and lows scored (2026-12-12):** `score13.py` also scores each issue's 6 high and low periods against the observed maximum and
  minimum from the METAR 6-hour groups (`pipeline/maxmin.py`, the same observations as 13c and 13g: both reports required, so about 1,600
  stations). Each date is fetched once from the Iowa Environmental Mesonet (one request per state, about 1.5 minutes) and kept in
  `archive/maxmin/YYYYmmdd.npz`. Results go in the same daily files and summary (`hilo`) and in the job summary table. Checked on
  2026-12-08: the observations match the research's exactly (a May date compared), about 6,400 rows per period, ours below the official
  forecast on every day.
- **Winter check (13h):** the live code rerun on December 1 to 8, 2026 beat the official forecast on every variable and day (3 to 8%);
  on day 3, where MOS has ended, the NBM alone was about as good as ours. Lows were too cold in every forecast and our wind ran low; watch
  both in the live scores.
- **Not yet done:** a replacement for NAM MOS if one appears.

## Place pages and search (2026-12-05)

The site was one page whose place lived only in the visitor's browser, so search engines saw a single page with no city in
it. Each US place of 5,000 people or more (about 6,800, Census Gazetteer and ACS 5-year population, CDPs included) now has
its own page at `/weather/<name>-<state>/` (the preview's at `/preview/weather/...`, noindex).

- **The page is the site's shell** (the page markup; the script and styles are shared files, `app.js` and `app.css`, cached
  once for every place) with the place's title, description, address, a heading, and its climate card written in: monthly
  normals 1991 to 2020 and the all-time records of the long-term station the Almanac uses. The card is real content in the
  HTML, unique to each place, which is what makes the pages worth indexing. The live forecast loads as before.
- **Data:** `pipeline/build_places.py` (workflow `places.yml`, monthly and by hand) builds `places.json` and puts it on R2
  (`places/places.json`); about 900 stations, two ACIS requests each. Not committed (downloaded data).
- **Pages:** `pipeline/make_pages.py` runs in `pages.yml` before the upload, so the generated pages are never committed. The sitemap lists only the largest place for each climate station (about 890), so every listed page has its own climate card; the other places have pages for links and search but are not listed, since near-identical pages count as duplicates.
  It also writes `weather/index.json` (for search), the sitemap, and stamps `?v=` on the asset links with their hash.
- **Behavior:** a search that matches a place page (same name within 20 km) opens that page; any other place opens the main
  page, so the address always matches what is shown. The main page sends a visitor whose saved place has a page to that
  page. A removed page falls to `404.html`, which forgets it and opens the main page.
- **Preview to live:** the preview's `index.html`, `app.js` and `app.css` are copied to the site root, with the robots
  noindex line removed and `/preview/` taken out of the asset and place-page paths:
  `sed 's|<meta name="robots" content="noindex"><title>|<title>|; s|/preview/weather/|/weather/|; s|/preview/app\.css|/app.css|; s|/preview/app\.js|/app.js|' site/preview/index.html > site/index.html`
  and `cp site/preview/app.js site/preview/app.css site/`.
- Places under 5,000 people and duplicate names within one state (the smaller is left out) do not have pages yet.

## Loading speed and caching (2026-12-06)

Measured on the live Richland page before these changes: the full forecast on a first visit after 3.3 s from a data center, longer on a phone.
The causes: about five requests one after another (page, script, NWS point, NWS forecast, station list, station report, pressure history),
nothing drawn until the slowest part (the forecast waited for our correction and the station report), pages not cached by Cloudflare (every
view went to GitHub Pages, about 0.5 s), and every place change a full page load.

- **In the page (live 2026-12-06):** each part is drawn as it arrives; the last forecast for the place is saved in the browser and drawn at
  once on a return visit (a station report over 90 minutes old is not shown as current); a note only when what is shown is over 20 minutes
  old or a refresh failed. Open pages refresh at once when they come back into view if older than 2 minutes, alerts every 2 minutes, the
  forecast every 15; a new version of the site loads on return after an hour or after 10 minutes without use. Measured after: first visit
  1.6 s, return visit 0.07 s.
- **One request through the Worker:** `api.weatherwatcher.net/v1/forecast?lat=&lon=` returns newline-delimited JSON, one line per part as it
  is ready: the NWS forecast trimmed to the fields the page uses, the alerts, the station report (same rule as the page), our corrected next
  12 hours. Parts are kept in the Cloudflare cache of the answering data center: the NWS point 7 days, the forecast grid 5 minutes (30 s if a
  piece was missing), alerts 1 minute, a station report 2 minutes, our correction for the place until the next hour. The page uses it first;
  any part it does not give within 6 seconds is fetched from the NWS and R2 directly, so the site works without the Worker. The 2-minute alert
  check goes to the NWS directly.
- **Cloudflare cache rules** (dashboard, weatherwatcher.net zone, Caching, Cache Rules), in this order:
  1. "Site pages": hostname equals `weatherwatcher.net`; Eligible for cache; Edge TTL: ignore cache-control header, 1 day; Browser TTL:
     respect origin (GitHub Pages sends 10 minutes).
  2. "Versioned files": hostname equals `weatherwatcher.net` and URI query string contains `v=`; Eligible for cache; Edge TTL 1 year;
     Browser TTL 1 year (`app.js?v=<hash>` and `app.css?v=<hash>` change address with every version).
  The deploy (`pages.yml`) purges the zone's cache afterwards, so a new version is served at once.
- **Deploys from the repository:** `worker.yml` runs the Worker tests and deploys `worker/` with Wrangler on change (as decided in the
  architecture table, instead of pasting). It needs the repository secret `CLOUDFLARE_API_TOKEN`, made from Cloudflare's "Edit Cloudflare
  Workers" token template; Wrangler finds the account through it. The cache rules and the purge after a site deploy (which would need Cache
  Purge and `CLOUDFLARE_ZONE_ID`) are not set up; the purge step skips without them.
- **Still slow, not part of this step:** the radar status file (`/v1/meta.json`, 0.4 to 1.2 s) is read from GitHub through the API on every
  request; it moves to R2 with the nowcast (architecture plan).

## Nowcast pipeline (phase 1)

1. Download the newest `MergedReflectivityQCComposite_00.50` file from `noaa-mrms-pds` and decode it (about 0.4 s).
2. Pool to 0.04 degrees (about 4.4 km). Missing and below-zero values become "no echo".
3. Motion: DIS optical flow between the frames 10 minutes apart, with the flow field Gaussian-smoothed (sigma 4 cells).
4. Forecast for 15, 30, 60 and 90 minutes (and further) by tracing each cell backward through the flow in 5-minute steps and remapping the latest frame once.
5. Lead-dependent Gaussian blur (sigma = 0.04 x lead in cells) followed by probability matching to the unblurred intensity distribution.
6. Publish: one small image per lead (uint8 dBZ, palette-compressed), the flow field, and a JSON file with the issue time and grid description. The page reads the cell at the user's location.

Measured cost: about 0.4 s decode plus 0.33 s forecast per national update, so even a 2-minute cycle is affordable. Data on the page is a few minutes old; that is acceptable for a 0 to 2 hour nowcast.

**Known limits.** Reflectivity only (no Doppler velocity). Mountain blind spots in the radar. Motion extrapolation cannot predict growth or decay. Skill falls quickly beyond an hour, especially for strong cells.

## Improvement path

Each step is judged by the evaluation protocol in RESEARCH.md.

1. Learned correction (`hgb` in `research/`) trained on all hours and about two years of data, with time of day, month and terrain height as features, and cutoffs set to bias near 1.
2. Supplement tests, one feature at a time: GOES cloud-top cooling, GOES lightning, surface stations, GPS water vapour.
3. Probabilities and conformal ranges instead of yes/no output, which becomes the "how much to trust this" display.
4. Score against rain gauges and arrival time at a point, and against NOAA's own nowcast products in the same bucket.

## Site structure (planned)

- **Map.** Radar with a 0 to 2 hour forecast animation and motion arrows. The newest frame loads first and the rest in the background.
- **My location.** "Rain in N minutes, moving toward the northeast", with a range, from the cell at the user's own location. Exact geolocation, with manual entry as a fallback.
- **Alerts.** NWS warnings on the map, linked to the source.
- **Observed vs forecast.** Station observations next to what was forecast for now, and where the forecast is wrong.
- **How much to trust today.** A forecastability indicator and a live "which source is right here" score.
- **About.** Methods described plainly and scientifically; no test results, no casual wording.
- **Help.** Short.

## Site design (decided in discussion)

**One job:** answer "what is coming, and when" quickly. The map is the home page.

- **Default view.** First-time visitors see the whole United States with the newest radar frame, because no location is known. Nothing requests location permission on load. A "Use my location" button and a search box are visible; either one zooms to the user's area. The chosen location is stored only in the browser (`localStorage`), never on the server, and used on return visits. A "National view" control returns to the default.
- **Headline.** One line generated from the data. With a location: "Rain reaches you in about 25 minutes, lasting about 40." Without one, a summary of the current view (active areas and direction of motion, or "quiet").
- **Timeline.** Past hour to the left of a "now" marker, forecast to 2 hours on the right. Forecast frames look different from observed frames so they are never mistaken for measurements.
- **Level of detail.** Zooming out omits data and becomes less specific; zooming in gives finer, more accurate data. Large-scale features are more predictable than single cells, so the vaguer national view is also the more honest one.

| Zoom | Radar grid | Forecast | Extras |
|---|---|---|---|
| National | Coarse (about 9 to 18 km), smoothed | Broad areas and direction of motion | State-level alerts, summary headline, sparse motion arrows, lightning as density |
| Regional | 4.4 km | Cells, blur grows with lead time | Alert polygons |
| Local | 2.2 km | Arrival range at a point | Stations, point panel, individual lightning |

  The pipeline publishes one set of grids per cycle at these resolutions. The browser fetches only the level it needs. Thresholds for switching levels are chosen by how the images look.
- **Global map, regional data.** The map scrolls east and west without end, as in EarthTracker, and our data exists once: it is drawn at the copy of the world nearest the middle of the view (EarthTracker's `js/map/wrap.js` rule). MapLibre repeats ordinary layers in every world copy (tested), so the radar image and the tint outside the radar area are drawn by a small WebGL layer of our own; the location marker is drawn once by MapLibre already; motion arrows (an ordinary layer) are shown only when one copy of the radar area fits the screen. Radar exists only inside one rectangle (the MRMS grid), and the area outside it is tinted so the covered area reads as one block. Gaps in radar coverage inside the rectangle (between radars, offshore, parts of Canada and Mexico) are deliberately not shown on the map, by the owner's choice; the headline says "No radar data at your location" when the point has none. Headline and alerts describe covered areas only; a view outside coverage says so. The radar overlay is placed in Web Mercator correctly (the grid is latitude/longitude).
- **Coverage list.** Data is a list of coverage areas, each with its own grid and update schedule, so new regions are added without changing the page. The MRMS CONUS domain extends into southern Canada, northern Mexico and nearby ocean. Alaska, Hawaii, Puerto Rico and Guam appear to have separate MRMS domains in the same bucket (not yet checked).
- **Alerts.** NWS warnings are always shown as the official source, as thin outlines (not filled) at national zoom, above anything we compute. The nowcast never competes with them.
- **Left out at launch.** News, ads, accounts. (Daily and weekly forecasts were left out in the first design; they are now in scope, see "What we compute and what we take from NOAA". Their layout is not decided.)
- **Speed budget.** Radar visible in under one second on mobile; palette-compressed images; no tile servers or heavy frameworks.
- **Visual decisions** (made against common practice for map and weather interfaces):
  - *Basemap:* minimal vector basemap (OpenFreeMap "positron" and "dark" styles, free with attribution, no key) drawn by MapLibre GL. Few labels, so the radar is the focus. Light and dark styles follow the theme. MapLibre is about 230 KB compressed; that is the cost of correct projection and a real vector basemap. Fallback if the provider fails: a bundled outline of states and coastlines.
  - *Theme:* follow the system setting, with a manual toggle remembered in the browser. Both themes are designed, not inverted.
  - *Radar palette:* one color family per precipitation type (MRMS PrecipFlag), each light to heavy: rain green, yellow, red (light under 30 dBZ, heavy from 40); snow pale to deep blue (light under 20 dBZ, heavy from 30, since snow reflects less at the same rate; white would vanish on the light basemap); rain mixed with hail (PrecipFlag 7) magenta from 40 dBZ. The legend uses words (Light, Moderate, Heavy), no dBZ; About explains the dBZ behind them. A color-vision-safe rain scale (yellow to brown) is selectable. Images carry reflectivity values, not colors. Values below 10 dBZ are not drawn. (Live 2026-12-09; before that the conventional single scale with magenta and white at the top, and violet snow.)
  - *Header:* the full name "WeatherWatcher" as a plain wordmark, no logo yet. Header is one line on mobile.
  - *National headline:* names broad regions ("southern Plains", "Great Lakes") from a small region table, with the count and direction as a fallback when a cell group spans regions. Plain wording, no urgency language; warnings are the NWS's to issue.
  - *Motion:* animation loops with a visible play/pause control and respects "reduce motion" (starts paused).
  - *Accessibility:* text alternative for the headline, controls reachable by keyboard, contrast checked in both themes.

## Today, Tomorrow, Week (decided 2026-12-04)

The site is organized around the three questions visitors ask. With a place chosen, three tabs at the top: **Today**, **Tomorrow**, **Week**.
Each tab has a short plain answer at the top, its detail, and **its own map** (the map is on every tab, showing what that tab is about):

| Tab | Answer and detail | Map |
|---|---|---|
| Today | One line ("Rain from about 3 to 5 pm, then clearing; high 61"); hourly strip for the next 12 to 18 hours: temperature, chance of rain, wind | Radar, the 0 to 2 hour nowcast and the 3 to 12 hour hand-over |
| Tomorrow | One line with ranges ("High 58 to 63"); hourly strip | Tomorrow's forecast maps: chance of rain, temperature, wind |
| Week | One row per day: range bar for temperature, chance of rain, a confidence mark from how much the models agree; a day opens its hourly detail | The forecast map of the selected day |

- **Large screens:** the map fills the screen and the tab content is a wide panel over it, not a narrow sidebar.
- **Phones:** the answer and detail first, the map directly below (open question: whether the phone opens on the answer or on the map).
- **No place chosen:** the national map with the national headline, as today; choosing a place opens the tabs.
- Not built: it needs the forecast pipeline for tomorrow and the week, and the next-12-hours corrections (RESEARCH.md sections 5 to 8).

## Phases

| Phase | Content |
|---|---|
| 0 | Repository, research code, design, placeholder site and deploy workflow (this commit) |
| 1 | Nowcast pipeline, Worker dispatch, map with forecast animation, location panel (built and live; storage and serving to be redone after the architecture review; the 1 km local level for detail at zoom is not built) |
| 2 | Learned correction on broader training data; calibration |
| 3 | Sensor supplements by ablation |
| 4 | NWS alerts; observed vs forecast |
| 5 | Trust indicators; probabilities |

## Decisions on earlier open questions

- **Serving:** the pipeline publishes to a `data` branch (single overwritten commit, as in EarthTracker). Browsers never read GitHub directly; the Worker at `api.weatherwatcher.net` serves the files. raw.githubusercontent.com caches a branch path for 5 minutes and ignores the query string, so the Worker looks up the commit the `data` branch points to (cached 20 seconds), reads every file from that commit and returns it as `rev` in `meta.json`; the page puts `rev` in every file URL. Commit URLs are immutable, so they are cached for a day, and every file in a view comes from the same cycle. Superseded on 2026-12-04: data moves to R2 on `data.weatherwatcher.net` (see Architecture).
- **Location:** browser geolocation on request, plus place search; stored only in the browser. The place menu (2026-12-17) keeps up to five
  favorites (`ww.fav`, in the order starred, never pushed out) and the last five other places chosen by name (`ww.recent`; a favorite is not
  added to it). Names are "City, ST" from Nominatim's address details (`placeName()`).
- **Map place card (2026-12-17):** a double click or double tap on the map (the map's double-click zoom is off) opens a card at the spot: the
  place name from Nominatim's reverse lookup (at most one a second, newest click only), and the temperature and conditions now, today's high
  and tonight's low, and the wind, from the same `/v1/forecast` request as for one's own place. A loading bar shows until it arrives; a single
  click closes the card. "Make this my place" changes the place as a search does and stays on the map. Conditions words that name
  precipitation give way to the sky words where the radar shows none at the spot, as on the Today page.
- **Snow and hail (live 2026-12-09):** precipitation is one layer colored by type. MRMS PrecipFlag (every 2 minutes, 1 km; 3 = snow) marks snow: in the 1 km tiles as alpha 254 (the live page reads alpha only as coverage), and per run as packed snow shares for the 4.4 and 17.6 km frames (radar/v3/<run>/snow-*.bin). The forecast carries the newest scan's snow along with the rain; the model hours use the HRRR's categorical snow. Hail (PrecipFlag 7) is alpha 204 in the 1 km tiles (pages before the hail colors read it as rain) and hail-*.bin packs beside the snow packs; the model hours have no hail. PrecipFlag has no freezing rain or sleet class, so those show as rain.
- **Snow maps (live 2026-12-09):** a third map layer, Snow, with no time loop: snow on the ground (SNODAS snow depth, NOHRSC, daily for 06 UTC, 1 km, from the NSIDC archive), snowfall in the past 24, 48 or 72 hours (NOHRSC National Snowfall Analysis v2, ending 00 and 12 UTC, 4 km), and the NWS forecast snowfall for the next 24, 48 or 72 hours (NDFD ds.snow.bin, 6-hour amounts summed from the first period that ends after the issue time, 2.5 km). These are the official analyses and the official forecast; nothing is modeled here, so nothing needs a verification gate. pipeline/snowmap.py runs in the nowcast workflow and makes a product only when its source has a newer issue (snow/index.json in the bucket holds what is stored; an idle run takes about a second). Images are gray PNGs on the cloud images' Mercator grid (975 and 2925 px) with a nonlinear code (0.1 in steps to 10 in, 0.5 in to 60 in, 2 in to 168 in); the page colors them with the NWS and NOHRSC snowfall scale (0.1, 1, 2, 3, 4, 6, 8, 12, 18, 24, 36, 48, 72, 96 in) and reads the amount at the chosen place from the 2925 px image.
- **Ski areas in the Snow layer (live 2026-12-09):** about 500 downhill ski areas can be marked in Snow mode (a "Ski areas" switch on the map panel, off by default and remembered) with a small mountain icon (white with a blue outline, so it reads on every snow color and on the bare map), labeled with the chosen product's highest amount from zoom 6.5. The list (snow/skiareas.json) comes from OpenSkiMap's ski_areas.geojson (OpenStreetMap data, ODbL; the map's OpenStreetMap credit covers it): United States, operating, downhill, named, with at least one lift, in the 48 states; it is rebuilt weekly. Each time a product is made, snowmap.py samples it at points every 500 m inside the area's outline (or within 1.5 km of its point when there is no outline) on the source's own grid, not the map image, and stores the lowest and highest amount per area in snow/resorts-<time>.json. A click opens a card beside the icon, with a pointer to it, on the side with room, following the map as it moves (a bottom sheet on phones) with base and summit elevation, lifts, the low-to-high amount for every product as tiles that switch the map, a note that this is natural snow and snowmaking is not included, a button that makes the resort the forecast location, and the resort's website. Limit: the 1 to 4 km grids smooth isolated summits (Mount Washington reported 5 in of depth where SNODAS had 0.4 in), so the high end can be low on small steep areas.
- **Alerts on the map (live 2026-12-10):** the active NWS watches, warnings, advisories and statements for the whole country, in every map layer, on by default (an "Alerts" switch on the map panel, remembered). Checked on 2026-12-10: of 549 active alerts, 15 had their own polygon (storm-based warnings: tornado, severe thunderstorm, flash flood, some flood products); the rest name forecast zones, fire weather zones or counties (tornado and severe thunderstorm watches use counties), and 450 were marine. Marine alerts are not shown (owner's decision), nor are outlooks (hazardous weather, hydrologic), which cover large areas on most days and are not alerts in effect. The Worker's `/v1/alerts` reads the national feed (about 2.3 MB), keeps the id, event, headline, area, severity, times and where it applies (its polygon, else its zone codes by kind from `affectedZones`), drops marine alerts and marine zones, and keeps the answer 1 minute in the data center's cache: about 8 KB compressed. The zone shapes are vector tiles in R2 (`alerts/zones/<NWS file names>/<z|f|c>/{z}/{x}/{y}.pbf`, zoom 0 to 8, overzoomed beyond; `alerts/zones.json` names the folder), built by `pipeline/alertzones.py` with tippecanoe (Ubuntu package) from the NWS AWIPS shapefiles (forecast zones, fire weather zones, counties; the newest of each found on weather.gov/gis), simplified to 2 tile pixels with shared borders kept together; the hand-started workflow `alertzones.yml` rebuilds them when the NWS publishes new files (a few times a year). One tile set per kind, so the page loads only the kinds the active alerts use: at the national view about 150 to 200 KB of forecast-zone tiles. Tiles are written only where there are zones; a missing tile over open ocean is a 404 that the page treats as empty. A single simplified GeoJSON file was the alternative (about 0.8 MB compressed at about 1 km detail, coarse when zoomed in). Each zone takes the color of its most serious alert (warning, watch, advisory, statement; then NWS severity) in the NWS standard colors; fills sit under the radar, outlines over it; storm-based polygons are drawn on top with a heavier outline. A click opens a card beside the spot (a bottom sheet on phones) with every alert there, its time and area, the full text on request (from api.weather.gov), and a button that makes the spot the forecast location. The list is fetched again every 2 minutes while the map is open.
- **Clouds (preview, 2026-12-09):** a map layer picker, Precipitation or Clouds. The cloud layer (pipeline/satellite.py, run in the nowcast job after the radar) is built from two NOAA GOES products on the 2 km ABI grid: the Clear Sky Mask's cloud probability sets where clouds are drawn and how opaque (it uses visible, near-infrared and infrared tests, so snow cover is not taken for cloud by day, and it works the same at night), and the 10.3 um brightness temperature sets the shade (cold, high tops white; warm, low ones gray). GOES-West (PACUS) is used west of 110 W, GOES-East (CONUS) east of 104 W, blended between; the GOES-East full disk (every 10 minutes) fills only what neither sector covers (north of about 52 N). Chosen over the NESDIS GeoColor images, which are opaque pictures of the ground as well as the clouds and carry a logo and caption. The images cover the radar rectangle and 4 degrees around it, so clouds moving in come from real images. Frames every 5 minutes, the last hour, at 975 and 2925 px wide (WebP, about 0.15 and 0.8 MB; top half opacity, bottom half shade, so lossy compression does not mix them) in R2 sat/v2/, kept three hours, listed in meta.json as `sat`. Forecast (pipeline/satfcst.py, experimental): the newest image moved along the cloud motion (optical flow over 20 minutes, smoothed over about 100 km, backward trajectory tracing), every 10 minutes to 2 hours and every 30 to 6 hours, one packed file per size in sat/v2/fc/ (kept two hours) with the motion image; the page reads frames by range requests and moves the frames along the motion between them, with the same cubic B-spline in time as the radar. A hand-over to the HRRR's simulated satellite image, as the radar does, scored much worse and is off (RESEARCH.md section 12). Same timeline as the radar: past hour, forecast to 6 hours.
- **Forecast horizon:** the main frames (and the Today chart) to 90 minutes. The map adds the radar forecast to 2 hours and then the radar-to-HRRR blend (RESEARCH.md sections 4 and 11) to about 6 hours, stored in R2 under radar/v3/: since 2026-12-22 frames every 5 minutes from 125 minutes to a whole hour at least 30 minutes after 2 hours, the HRRR's weight rising from none (the ramp, RESEARCH 50), then one frame per whole hour. The timeline is linear in time and plays at one rate, 2 seconds per hour of weather at 1x, with 2x to 4x on a button (2026-12-22); the clock follows real time and waits only while nothing can be drawn. All zoom levels draw each moment as a B-spline in time over four frames moved along the motion (RESEARCH.md section 10).
- **Grids in phase 1:** national (about 18 km) and regional (4.4 km). The 2.2 km local level is added later, once a forecast at that resolution has been verified.

## Open questions

- The license (the repository is public, which keeps Actions minutes free).
- Canada (Alaska, Hawaii and Puerto Rico are built, 2026-12-26; see the coverage list under Site design).
- Terms of use for every data source before launch; some free services allow non-commercial use only.
