# Handoff

Written so a new session can continue without the earlier conversation. Date of writing: 2026-12-03. Read this first, then `CLAUDE.md`, `DESIGN.md`, `RESEARCH.md` and `IDEAS.md`.

## The owner and the two projects

- The owner is the GitHub user BobotheHutt. Two repositories matter:
  - **EarthTracker** (`BobotheHutt/EarthTracker`, earthtracker.net): a live earthquake, volcano, tsunami and space-weather site. Static GitHub Pages site, a Cloudflare Worker (`api.earthtracker.net`) and GitHub Actions data pipelines. **Weather work does not go into this repository.**
  - **WeatherWatcher** (`BobotheHutt/weatherwatcher`, weatherwatcher.net): this repository. Public. Early development.
- The weather project grew out of a discussion of what a weather site could do differently, followed by experiments on free NOAA data. All experiments are in `RESEARCH.md`; the broader idea catalogue is in `IDEAS.md`.

## State of WeatherWatcher (as of this note)

| Item | State |
|---|---|
| Repository | Public, branch `main`. Initial commit `2b9ab03` plus the commit that adds this note. |
| Site | Live at https://weatherwatcher.net (valid certificate, `www` redirects to the root). The map is the home page (`site/index.html`); About is at `/about/`. `/app/` redirects to the root. |
| Pages | Source is **GitHub Actions**. Workflow `.github/workflows/pages.yml` ("Deploy site") deploys `site/`. |
| DNS | Cloudflare. Four GitHub A records for the root plus a `www` CNAME to `bobothehutt.github.io`. |
| Worker | **Deployed by the owner** from the dashboard (pasted code, not connected to the repository) at `api.weatherwatcher.net`, with secret `GH_TOKEN` and a `*/5 * * * *` cron. Later changes to `worker/index.js` must be pasted into the Worker again. **The version that reads files by commit id (the commit after `6f86a2e`) must be pasted by the owner; until then the live Worker serves branch paths and the radar can be up to about 10 minutes old.** Tests: `node worker/test.mjs`. |
| Pipeline | **Running.** `pipeline/nowcast.py`, workflow `nowcast.yml`, started every 5 minutes by the Worker (about 8 s per run); publishes to the `data` branch. |
| Map | **Live as the home page** (MapLibre; tested in a headless browser against the live API). Failed frame requests are retried. |
| Research | Done and documented. Results files are in `research/results/` (see below). |

Things the owner had not confirmed when this was written: whether "Enforce HTTPS" is ticked in Settings, the license, and where published files should be served from.

## State of EarthTracker (separate repository, for context)

EarthTracker's data pipelines are healthy as of 2026-12-03 21:40 UTC:

- Four Actions workflows (`buoys.yml`, `gauges.yml`, `magnetometers.yml`, `volcanoes.yml`) each publish a single overwritten orphan commit to `data`, `data-gauges`, `data-magnetometers` and `data-volcanoes`. Plus `pages.yml` for the site.
- **GitHub never started a scheduled run for these workflows** (zero `schedule` events, including a bare-minimum test workflow; the owner's other repository's `*/15` cron fires only every few hours). The fix, working since 2026-12-03: the Cloudflare Worker (`worker/index.js`, per-minute cron) starts each workflow through `workflow_dispatch`: buoys every 5 minutes, gauges at :05/:20/:35/:50, magnetometers at :10/:25/:40/:55, volcanoes at :10 past 00, 06, 12 and 18 UTC. The `schedule:` lines remain in the workflow files as a backup.
- The Worker needs a Worker secret `GH_TOKEN`: a fine-grained personal access token, EarthTracker only, Actions read and write. **It expires** (the owner chose a date; ask what it is). When it expires the data branches stop updating and the site falls back to the browser's direct feeds. The fix is a new token saved over the secret in Cloudflare.
- All five workflows use Node 24 action versions (`checkout@v5`, `setup-node@v5`, `upload-pages-artifact@v5`, `deploy-pages@v5`).
- Pages deploy there uses a per-attempt artifact name (`github-pages-${{ github.run_attempt }}`) to avoid the "multiple artifacts named github-pages" error on re-runs.
- Open items on EarthTracker (none urgent): an optional GitHub support ticket about the zero scheduled runs; the browser's per-buoy fallback trips a Cloudflare rate-limit rule (30 requests per 10 s), which slowing the fallback or loosening the rule would address, probably unnecessary now that the data branches are fresh; an optional on-site stale-data warning; the coastal-gauge layer and the GUARDIAN relay are untested against a live qualifying quake; `worker/wrangler.toml` says `*/5` for the cron while the live dashboard cron is per-minute (dispatch timing works with either).

If asked to put a handoff in EarthTracker, ask first; the owner said nothing from the weather work should go there.

## Decisions made

- **Scope:** United States first. MRMS covers the contiguous US. Global is a later question (no free global radar; alerts are fragmented by country).
- **Data:** NOAA MRMS merged reflectivity composite (`noaa-mrms-pds` on AWS) is the radar source. Delay of a few minutes is acceptable to the owner ("live enough").
- **Method:** the default nowcast is the tracing + light blur + probability-matching method (`trpm`, c = 0.04): comparable to the pysteps S-PROG tool and about 60 times faster. The gradient-boosted correction (`hgb`) is the upgrade path, after training on all hours and about two years of data and re-tuning to bias near 1.
- **Supplements** (surface stations, lightning, satellite, terrain, GPS water vapour) are tested as ablations on top of the radar baseline, one at a time, not as stand-alone detectors. The first stand-alone test (surface pressure array) was the wrong framing; see `RESEARCH.md` section 2.
- **Pipelines are triggered by the Cloudflare Worker**, not by GitHub `schedule:`.
- **Evaluation rule:** development dates are the 8th and 22nd of each month in 2025; the 15th is held out and must not be used for tuning. Report CSI with FSS, POD, FAR and bias, with bootstrap intervals over dates.
- **Site copy:** plain, scientific, no test results on the public site, disclaimer matches the README.

## Next steps (in order)

**Done in session 2 (phase 1 build):** items 1, 2 (code only) and 4 below. What remains for phase 1 is in the next list.

**To finish phase 1:**

1. ~~Token and Worker deploy~~ (done by the owner; the API and page were verified live). Remember the token's expiry date.
2. **Storage decision before real traffic.** Each cycle publishes about 1.9 MB as a force-pushed orphan commit (31 frames, two levels). At one run per 5 minutes that is roughly 550 MB per day of unreferenced Git objects until GitHub collects them. It works, but R2 is the better home: Actions uploads with S3 keys kept as repository secrets, the Worker reads the bucket. Switching changes the publish step and the Worker's upstream only.
3. ~~Move the map to the root and add About~~ (done). Still to do: look at the page on real phones and fix what is found.
4. Known rough edges: motion arrows come from the raw smoothed flow and look noisy at the edges of echoes; the national level is a block maximum and may want a gentler look; horizon is 90 minutes because verification covers 15 to 90; the 2.2 km local level is not built; the pipeline re-downloads 13 frames each cycle (cheap, but a cache would halve the time).

**Original list (kept for reference):**

1. **Phase 1, pipeline.** Write `pipeline/nowcast.py`: list the newest file under `CONUS/MergedReflectivityQCComposite_00.50/<date>/` in `noaa-mrms-pds`, download, decode with pygrib (about 0.4 s), pool 4x4, compute the `trpm` forecast for 15 to 120 minutes, write small images plus a JSON description. Needs the frame from 10 minutes earlier for motion, so keep a rolling copy or re-download.
2. **Worker.** Copy the dispatch pattern from EarthTracker's `worker/index.js` (`dispatchJobs`): a Cloudflare Worker with a per-minute cron, secret `GH_TOKEN`, `POST /repos/BobotheHutt/weatherwatcher/actions/workflows/<file>/dispatches` with `{"ref":"main"}`. Workflow files need `workflow_dispatch:`. The owner creates the token and saves it in Cloudflare; never ask them to paste it in chat.
3. **Serving decision.** Do not have every browser read `raw.githubusercontent.com` (EarthTracker hit rate limiting). Prefer the Worker with a short cache, or R2.
4. **Map page.** Leaflet, newest frame first, remaining frames in the background, a canvas overlay for the radar, "rain in N minutes" at the user's location. Geolocation with manual entry as a fallback.
5. **Improve the model** (phase 2/3): train `hgb` on all hours and about two years; add time of day, month and terrain height; add GOES cloud-top cooling and GLM lightning; keep each only if it beats the baseline on held-out data. Score against rain gauges and arrival time at a point, and against NOAA's own nowcast products in the same bucket (not yet looked at).
6. Alerts, observed-vs-forecast, trust indicators (phases 4 and 5 in `DESIGN.md`).

## Verified-reachable data (from this container)

- `noaa-mrms-pds.s3.amazonaws.com` (list and download, virtual-host style URLs). Files about every 2 minutes, about 1.45 MB gzipped. Other products in the bucket include `ANC_ConvectiveLikelihood` and `ANC_FinalForecast` (not inspected), echo tops, and QPE.
- `noaa-goes18.s3.amazonaws.com` (listing worked; `GLM-L2-LCFA` lightning is netCDF4). Needs `netCDF4`.
- Iowa Environmental Mesonet: `cgi-bin/request/asos1min.py` (1-minute ASOS), `cgi-bin/request/asos.py`, `geojson/network/<NET>.geojson`, and 5-minute radar composite PNGs at `archive/data/YYYY/MM/DD/GIS/uscomp/n0q_YYYYMMDDHHMM.png`.
- `api.weather.gov` stations endpoint worked. `aviationweather.gov` returned 502 once.
- GitHub's REST API for **repository-scoped** paths works through `gh api`. Blocked in this environment: GraphQL, the Pages API, Actions permissions and secrets, the users API, and the releases API of other repositories.
- Action versions and runtimes: `git ls-remote --tags https://github.com/actions/<name>.git` and the raw `action.yml` (`using: node24`) work when the releases API does not.

## Lessons and pitfalls (made in this project; do not repeat)

- **Re-run a workflow run by its workflow name, not "the latest run".** In this repository the latest run can be GitHub's automatic "pages build and deployment" (Jekyll) run. I re-ran that by mistake and reported it as the deploy passing. Always filter by `name == "Deploy site"`.
- When Pages is first enabled with the default source, GitHub runs its own Jekyll build and serves the README. The Actions deploy replaced it once the source was "GitHub Actions" and the right run was re-run. The URL path is case-sensitive: `/WeatherWatcher/`.
- `deploy-pages` can fail once with "No artifacts named ... were found" right after upload; the artifact exists a moment later. A re-run fixes that kind of failure; the 404 "Ensure GitHub Pages has been enabled" error means the Pages setting.
- 1-minute ASOS wind data contains sensor spikes (109 to 125 kt next to a 15 to 20 kt gust). Drop wind more than 8 kt above the gust, then apply a 3-minute median. Without this the first analysis scored glitches as storms.
- The first stand-alone surface-array test compared the wrong things. The question is what a sensor adds to a radar baseline.
- Pixel-level CSI overstates gains compared with neighborhood FSS. A model tuned to maximize CSI over-forecasts (area bias 1.30 for `hgb`). Always report bias, FAR and FSS next to CSI.
- Do not tune on held-out dates. Say which dates were used for what.
- The `sleep` command is blocked in this environment; wait with the Monitor tool and an until-loop. Background commands that exit non-zero (such as `grep -c` with no matches) make a Monitor report "failed".
- `python -I` ignores the script directory, which breaks local imports. The research scripts are trusted code; run them without `-I`, but pass untrusted downloads only as data.
- Commit identity: set the repository's local identity to the owner's account. The clone's default `Claude <noreply@anthropic.com>` credits commits to an unrelated GitHub account.
- Do not edit when the owner is only discussing. Do not paste a result from memory when it can be run. Report failures plainly. The owner reads closely.
- **raw.githubusercontent.com ignores the query string for caching.** A changing `?cb=` does not bypass its 5-minute cache (tested: different values returned the same cached object). Read files by commit id instead (see DESIGN.md, Decisions). Verify cache assumptions with `curl -D -` and the `x-cache` and `source-age` headers before building on them.
- Check the owner's browser console output when they report a problem. `ERR_NAME_NOT_RESOLVED` for the API host meant their resolver had cached the missing name before the record existed; it cleared on its own. The owner's ad blocker blocks some third-party requests (harmless).
- Use American English spelling.
- Never put the owner's tokens, account identifiers, location or email addresses in files or requests. The commit email already visible in this repository's history is the owner's own, kept for consistency with EarthTracker.

## Environment notes

- The session runs in an ephemeral cloud container. Things worth keeping go into the repository. Downloaded frames (several GB) and the Python virtual environment lived in the session scratchpad and will not survive; the small results files are in `research/results/`.
- `research/results/` holds `results*.json` (contingency counts per method, lead, threshold, region and date), `stations.json`, `loo.csv`, `targets.csv`, `warnings.csv` and `arrivals.json`. The trained `hgb` model (4.9 MB) was not committed; `python3 hgb.py train` rebuilds it in about a minute once the dev frames are downloaded.
- Check the held-out table without downloading anything: `WW_DATA=research/results python3 research/compare.py resultsA.json,resultsAown.json,resultsAhgb.json,resultsAsprog.json dis4s 'sprog;trpm@{"c":0.04};hgb;persist'`.
- The previous session's full transcript was at `/root/.claude/projects/-home-user-EarthTracker/33592205-ff9c-5530-97ef-75b7d9528b1f.jsonl` inside that container; do not rely on it being there.
- Tools used and installed in the session: Python 3.13, numpy, pandas, scipy, pillow, opencv-python-headless, pygrib, scikit-learn, pysteps, netCDF4. Four cores and 15 GB of memory were enough.
- Cloudflare R2 credentials may be injected by the session proxy for hosts such as `api.cloudflare.com`; check the session's own instructions for what is allowed. Do not commit account identifiers.

## Open questions for the owner

1. License (none chosen).
2. Where published nowcast files are served from.
3. Location handling (browser geolocation, search, or both).
4. Alaska, Hawaii and Canada.
5. Terms of use for every data source before launch.
6. The expiry date of EarthTracker's `GH_TOKEN`, and a calendar reminder.
