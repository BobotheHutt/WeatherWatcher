# WeatherWatcher

Observation-first weather for the United States, at [weatherwatcher.net](https://weatherwatcher.net). Forecasts for the rest of today, tomorrow and each day of the week, with hourly detail, current conditions, an hourly correction of the temperature, dew point and wind forecast from current station reports (experimental), a day 1 to 3 temperature, dew point, wind, high and low forecast that combines the NWS forecast, the National Blend of Models and GFS MOS (experimental), live radar with a forecast built from NOAA's national radar mosaic to 2 hours, changing gradually to the National Blend of Models, which the map shows to 48 hours where its hourly chance of precipitation is 50% or more (experimental), an estimate of precipitation now, rain, snow, or freezing rain and sleet, from radar, station reports and the HRRR model, which also finds light snow the radar misses (experimental), satellite cloud images from GOES followed by the National Blend of Models cloud cover to 48 hours, snow maps (snow on the ground, carried forward from the daily analysis through the snowfall and weather since (experimental), past and forecast snowfall) with amounts for about 500 ski areas, and the active NWS watches, warnings and advisories on the map.

**Status: early development.** The forecast page with the radar map is live at the site root, and there is an About page. Informational and educational use only; not an official source. For forecasts and warnings see the [National Weather Service](https://www.weather.gov). `docs/HANDOFF.md` has the current state and what comes next; the design and the research are in `docs/`.

## What is in this repository

| Path | Contents |
|---|---|
| `docs/DESIGN.md` | Architecture, pipeline, planned site structure, phases |
| `docs/RESEARCH.md` | Experiments done so far, with numbers and caveats |
| `docs/IDEAS.md` | Catalogue of ideas considered, with how well each is supported |
| `docs/HANDOFF.md` | Current state, decisions, next steps and pitfalls, for a new session |
| `research/results/` | Small result files that reproduce the tables in RESEARCH.md |
| `research/` | The scripts behind that research (Python) |
| `pipeline/` | The nowcast pipeline (Python): MRMS and GOES in, small images and JSON out |
| `worker/` | The Cloudflare Worker: starts the pipeline every 5 minutes and serves its files |
| `site/` | The static site: the forecast and radar page (`index.html`) and the About page (`about/`) |
| `.github/workflows/` | Site deploy and the nowcast job |
| `site/` | The static site (GitHub Pages) |
| `.github/workflows/pages.yml` | Deploys `site/` |

## Where it stands

A radar-only nowcast was tested on 36 dates across 2025 (24 for development, 12 held out). Motion tracking clearly beats "no motion", and a small learned correction improved it further on the held-out dates.
The gains in neighborhood skill are smaller than the gains in exact-pixel skill, and the learned model has only been trained on one time-of-day window, so the next step is broader training and supplementary sensors. See `docs/RESEARCH.md`.

## Running the research code

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
export WW_DATA=$PWD/data
cd research && python3 fetch_mrms.py dev
```

Reproduction steps are at the end of `docs/RESEARCH.md`. Downloads are about 8 GB and are not committed.

## Data

NOAA MRMS radar mosaic (open data on AWS), NOAA/NWS observations and alerts, Iowa Environmental Mesonet archives. Check each source's terms before relying on it commercially.

## Disclaimer

**Informational & Educational Use Only:** WeatherWatcher shows forecasts, alerts and radar from official agencies (the National Weather Service and NOAA), but it is **not** an official forecast or warning service. For life-safety decisions, rely on the National Weather Service ([weather.gov](https://www.weather.gov)), its warnings, and your local emergency management.
