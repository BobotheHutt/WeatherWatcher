# WeatherWatcher

Observation-first weather for the United States, at [weatherwatcher.net](https://weatherwatcher.net). A map-first site with a short-range radar forecast built from NOAA's national radar mosaic, honest about how far it can be trusted, with no ads.

**Status: early development.** The map is live at the site root with a 90 minute radar forecast, and there is an About page. Storage and serving are being redesigned. `docs/HANDOFF.md` has the current state and what comes next; the design and the research are in `docs/`.

## What is in this repository

| Path | Contents |
|---|---|
| `docs/DESIGN.md` | Architecture, pipeline, planned site structure, phases |
| `docs/RESEARCH.md` | Experiments done so far, with numbers and caveats |
| `docs/IDEAS.md` | Catalogue of ideas considered, with how well each is supported |
| `docs/HANDOFF.md` | Current state, decisions, next steps and pitfalls, for a new session |
| `research/results/` | Small result files that reproduce the tables in RESEARCH.md |
| `research/` | The scripts behind that research (Python) |
| `pipeline/` | The nowcast pipeline (Python): MRMS in, small images and JSON out |
| `worker/` | The Cloudflare Worker: starts the pipeline every 5 minutes and serves its files |
| `site/` | The static site: the map (`index.html`) and the About page (`about/`) |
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

Informational and educational use only. WeatherWatcher is experimental and is not an official source. For forecasts and warnings, see the [National Weather Service](https://www.weather.gov). Do not use it to make decisions about safety or property.
