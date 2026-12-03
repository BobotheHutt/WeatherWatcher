# Ideas catalogue

A record of the ideas considered, so none are lost. Each says how well it is supported: **tested** (we ran it), **searched** (found published work, snippets read, papers not read in full), or **from memory** (my own knowledge, not checked). Nothing here is shown on the public site.

## Framing

A forecast is an estimate of the present state of the atmosphere plus a rule for stepping it forward. The atmosphere is chaotic, so the ceiling is about two weeks and no cross-domain trick beats it. The physics is not the weak part. The weak parts are around it:

1. The product is the wrong shape: one number and a percentage ("30%") that mixes confidence with area.
2. How trustworthy today's forecast is stays hidden.
3. There is no feedback at your location about how often a source is right.
4. Most sensors are never used.

## Ideas from outside weather

| Idea | Source field | Weather use | Status |
|---|---|---|---|
| Array processing and early warning: detect at the source, compute travel time to others | Seismology, tsunami warning | Plane-wave fit of front arrival times across stations | **Tested**, inconclusive (RESEARCH.md section 2) |
| Kinematic waves and shocks; the uncertainty at a shock is two-peaked, so particle filters are used | Traffic engineering | Storm and front arrival as shock tracking; output an arrival-time distribution, not a probability map | Searched (Berkeley sequential data assimilation manuscript); weather link is my inference |
| Continuous incremental estimation from asynchronous sensors (factor graphs, iSAM2, time-centric graphs) | Robotics, navigation | A continuously updating local state instead of hourly batch cycles | Searched; no weather examples found. One nowcasting study found surface stations did not reliably help a graph network |
| Online learning with expert advice and proper scoring rules | Forecasting competitions, prediction markets | A live "which source is right here" weight per location, season and lead time | From memory; not tested |
| Analog forecasting: find similar past situations, read what happened next | Statistics; NCAR analog ensembles | Calibrated local probabilities from decades of reanalysis | From memory; not tested |
| Volatility regimes | Finance | "Forecastability" meter: today's model spread relative to its own history | From memory; not tested |
| Cost-loss decision theory | Decision theory | Alert thresholds the user sets ("tell me at this chance of frost") | From memory |
| Learned models beating physical models where physics is poorly constrained | Hydrology (learned flood forecasts in ungauged basins) | Supports a hybrid approach | From memory (Nearing et al., Nature, 2024) |
| Differentiable physics: keep a differentiable dynamical core and learn the poorly modelled parts | Graphics, robotics, NeuralGCM | Cheap hybrid physics plus learning | Searched (NeuralGCM, Nature 2024: competitive with ECMWF ensemble for 1 to 15 days, large compute savings) |
| Lattice Boltzmann on GPUs, with an ensemble Kalman filter | Wind energy, urban CFD | Very local simulation of a valley or city from regional forecasts | Searched; boundary-layer and urban scale, not storm scale |
| Motion compensation in video codecs | Video | Radar frames compress like video; also frame interpolation for smooth animation | Searched: a Navy lab found only about 4% lossless gain on radar files; lossy radar as video unverified. Game-style semi-Lagrangian advection on the GPU is from memory |
| Matching a faint signal to a public tracked source with a time gate | Aircraft-noise geolocation demonstration | Same pattern as our gates; planes as wind sensors (ADS-B) | Searched: a non-peer-reviewed demonstration reported about 100 m accuracy under favourable conditions, contested; no study shows exact personal location from aircraft noise |
| Ensemble smoothers and history matching; multi-fidelity modelling; reduced-order models; synchronised-phasor bad-data detection; self-calibration | Petroleum, aerospace, power grids, radio astronomy | Assimilation with sparse data, cheap surrogates, quality control of station data | From memory only |

## Sensors that radar does not include

Radar misses low levels at range and behind terrain, anything before rain forms, the ground (pressure, wind, temperature), moisture, and the gaps between scans.

| Sensor | Adds | Status and notes |
|---|---|---|
| Surface stations (ASOS, mesonets, citizen) | The moment a front or outflow passes | Tested as a stand-alone array in the Northwest; needs a dense network and QC |
| GOES lightning (GLM) | Storm intensification, works where radar is blocked | Bucket reachable; not yet used |
| GOES imagery | Cloud-top cooling, storms before the first radar echo | Not yet used |
| GPS water vapour (GNSS) | Moisture build-up | Public networks; not yet used |
| Aircraft | Winds aloft from broadcast position and speed (public receiver networks exist) | From memory; not tested |
| Webcams and road weather stations | Rain, snow, fog and visibility by vision model | Terms of use need checking |
| Cell-tower microwave links | Street-level rain between radar scans | Operator access; later |
| Phones | Pressure, crowd reports | Needs an app |
| Seismometers | Ocean-storm noise | Long shot; fits EarthTracker's data |

Radar can also be supplemented by learned terrain correction and by AI that estimates radar reflectivity from satellite and lightning where radar is blocked.

## What AI can do here (ranked)

1. **Learn what is normal for each station** by season and time of day, and score deviations in that station's own units; learn each sensor's quirks and drop bad readings. Cheap, CPU only, and it fixes the fixed-threshold problem found in the Northwest. Same idea as EarthTracker's tide-gauge baselines.
2. **Learn what motion extrapolation gets wrong** (growth, decay, terrain, time of day) as a correction to the radar baseline, with calibrated probabilities. Built and tested as `hgb`; needs broader training.
3. **Estimate radar where radar cannot see**, from satellite and lightning, trained where radar is good. Published research exists; weakest on the strongest cells.
4. **Fuse irregular sensors** with a graph model, tested as an ablation (a published Nordic study found no reliable gain from surface stations in the model it tested).
5. **Retrieve similar past situations** from a learned fingerprint and show what happened next.
6. **Predict its own error** (conformal prediction) for ranges and a forecastability indicator.
7. **Language models** only to turn structured numbers into plain text with strict templates; safety wording must not be free-written.

What AI cannot do: beat chaos, learn rare extremes from few examples, create information in places nothing measures, or avoid finding patterns that only proxy for time of day. Each learned component must pass held-out tests.

## Product ideas from the early discussion

- **Observed vs forecast**: what stations report now beside what was forecast for now; say when the forecast is wrong.
- **How unusual is today**: percentile against the station's own history (reanalysis for a long baseline).
- **Fast-change detector**: stations with a rapid pressure fall, temperature swing, wind shift or gust spike.
- **Alerts on a clean map** (NWS), with Storm Prediction Center outlooks and storm reports.
- **Model disagreement as a feature**: where models agree and where they spread, not one confident number.
- **Radar and lightning**, and **smoke and air quality**.
- **Honest wording**: official warnings stay official; no ad clutter.

## Global versus US

Costs almost nothing in money (same hosting and pipelines; several global data sources are free for non-commercial use only, so terms need checking). Easy to take global: point forecasts, model comparison, observed-vs-forecast from airport reports, a reanalysis-based climatology, air quality where coverage exists. Not easy: alerts (no single global feed; each country has its own), radar (no free global source), lightning (GOES covers the Americas), storm outlooks (mostly US). Effort also goes into units, languages, and a real geocoder.

## Radar (doppler) notes

- Why most sites are slow: many large tile images per frame, tile servers that render on request, ads, and data that is already 10 to 15 minutes old.
- Reflectivity is what most sites show. True Doppler velocity comes only from individual radar sites (Level II); processing all roughly 160 sites every 5 minutes would be on the order of 1.6 GB per run by my rough estimate, too heavy to start with. NOAA publishes ready-made storm-track and rotation products (from memory; unchecked).
- Plan for speed: one national grid, small palette-compressed images, newest frame first, canvas drawing in the browser.

## Sources

- Lattice Boltzmann atmospheric boundary layer: https://wes.copernicus.org/articles/11/2567/2026/
- Lattice Boltzmann with ensemble Kalman filter on GPU: https://www.epj-conferences.org/10.1051/epjconf/202430203005/pdf
- NeuralGCM: https://www.ncbi.nlm.nih.gov/pmc/articles/PMC11357988/
- Sequential data assimilation for traffic flow (Berkeley): https://traffic.berkeley.edu/sites/default/files/BlandinCouqueBayenWork_Manuscript.pdf
- Continuous-time factor-graph GNSS fusion: https://arxiv.org/pdf/2309.11134
- Lossless radar compression with motion compensation (AMS): https://ams.confex.com/ams/90annual/webprogram/Paper164449.html
- Aircraft-noise geolocation demonstration: https://www.gadgetreview.com/youtuber-discovers-inaudible-aircraft-noise-in-your-videos-that-can-reveal-where-you-filmed-them
- Airport-noise app patent: https://ipiq.io/patents/385037
