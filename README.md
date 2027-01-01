# WeatherWatcher

Observation-first weather for the United States, at [weatherwatcher.net](https://weatherwatcher.net). Forecasts for the rest of today, tomorrow and each day of the week, with hourly detail, current conditions, an hourly correction of the temperature, dew point and wind forecast from current station reports (experimental), a day 1 to 3 temperature, dew point, wind, high and low forecast that combines the NWS forecast, the National Blend of Models and GFS MOS (experimental), live radar with a forecast built from NOAA's national radar mosaic, handed over gradually to NOAA's HRRR model after 2 hours, to 6 hours, with each hour's chance of precipitation to 5 hours read from the same frames (experimental), an estimate of precipitation now, rain, snow, or freezing rain and sleet, from radar, station reports and the HRRR model, which also finds light snow the radar misses (experimental), satellite cloud images from GOES followed by the National Blend of Models cloud cover to 48 hours, snow maps (snow on the ground, carried forward from the daily analysis through the snowfall and weather since (experimental), past and forecast snowfall) with amounts for about 500 ski areas, and the active NWS watches, warnings and advisories on the map.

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
| `pipeline/` | The pipelines (Python): NOAA's radar, satellite and model data and station reports in, small files out |
| `worker/` | The Cloudflare Worker: starts the jobs on time and again when a forecast job is missing, and puts together the forecast of a place |
| `site/` | The static site: the forecast and radar page (`index.html`) and the About page (`about/`), on GitHub Pages |
| `.github/workflows/` | The jobs: radar and maps every 5 minutes, the forecast every hour, days 1 to 3 four times a day, the gatherer, scoring, weekly retraining, and the deploys |

## Where it stands

Everything described at the top is live, for the lower 48, Alaska, Hawaii, Puerto Rico and the U.S. Virgin Islands. A new method goes on the site only when it beats what it would replace on dates it was not built on, and the live forecasts are scored every day.
`docs/HANDOFF.md` has the current state, newest first; `docs/RESEARCH.md` has every test, also those that failed.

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
