# Design

Status: planning. This describes what we intend to build and why. The evidence behind it is in [RESEARCH.md](RESEARCH.md).

## Principles

1. **Observations first.** Show what is measured now before what is forecast, and show forecasts next to what happened.
2. **Say how much to trust it.** Every nowcast carries an honest range; a forecast that is likely to be wrong should look different from one that is likely to be right.
3. **Fast and plain.** One map, quick to load, no ads, no clutter.
4. **Official warnings stay official.** The site points to the National Weather Service for warnings and never presents its own estimates as a replacement.
5. **A component ships only if it earns its place.** It must beat the baseline on held-out data, with an interval that excludes zero, and neighbourhood skill and bias are reported next to CSI.

## Scope

United States first. The radar mosaic (MRMS) covers the contiguous US; Alaska, Hawaii and territories use separate domains and are later work. Outside the US there is no equivalent free radar, so a global version would
rely on forecasts and satellite rain estimates only.

## Architecture

The same pattern as EarthTracker, with one change forced by experience there.

```
NOAA MRMS (open data on AWS) --> GitHub Action "nowcast" --> small files --> site
                                        ^
Cloudflare Worker (cron every minute) --+   starts the Action through workflow_dispatch
```

- **Static site** on GitHub Pages at weatherwatcher.net. Vanilla ES modules, Leaflet for the map.
- **Pipelines** are GitHub Actions workflows that read public data and publish small files.
- **Triggers come from the Cloudflare Worker, not GitHub's `schedule:`.** On EarthTracker, GitHub never started a scheduled run (zero in over a day, including a bare-minimum test workflow), and a second repository's 15-minute cron fired
  only every few hours. The Worker's cron was reliable and its dispatches started on time. `schedule:` lines may stay as a backup only.
  The Worker needs a secret `GH_TOKEN` (fine-grained token, this repository only, Actions read and write). **It expires; put the date in a calendar.**
- **Serving.** Browsers should not each read `raw.githubusercontent.com`; EarthTracker's fallback traffic tripped its rate-limit rule. Preferred: the Worker (or R2) serves the published files with a short cache. Decision open.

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

## Phases

| Phase | Content |
|---|---|
| 0 | Repository, research code, design, placeholder site and deploy workflow (this commit) |
| 1 | Nowcast pipeline, Worker dispatch, map with forecast animation, location panel |
| 2 | Learned correction on broader training data; calibration |
| 3 | Sensor supplements by ablation |
| 4 | NWS alerts; observed vs forecast |
| 5 | Trust indicators; probabilities |

## Open questions

- Public or private repository (public gives free Actions minutes), and the licence.
- Where the published files are served from (Worker cache, R2, or a data branch).
- How to handle location: browser geolocation only, or also search.
- Alaska, Hawaii and Canada.
- Terms of use for every data source before launch; some free services allow non-commercial use only.
