# Audit: what WeatherWatcher is trying to achieve, and where it stands

Written 2026-12-03 after reading `HANDOFF.md`, `DESIGN.md`, `RESEARCH.md`, `IDEAS.md`, all code in this repository, and EarthTracker end to end (Worker, workflows, build tools, site code that reads the data, README and ROADMAP). Live measurements and current documentation were checked the same day; sources are listed at the end. Nothing here was built or changed; this is the review that `HANDOFF.md` says must come before more building.

## 1. The goal, stated plainly

The best weather site there is for the United States, with no half measures. Read from the documents and the owner's criticism, that means:

1. **Answer "what is coming, and when" faster and more honestly than anyone else**, from observations first (radar now) and a short-range forecast that says how far it can be trusted.
2. **Real detail where the user looks**: native radar resolution when zoomed in, a calmer and more honest picture when zoomed out.
3. **Fresh**: the radar on screen should be as close to NOAA's own latency as the data allows.
4. **Fast on a phone**: radar visible in under a second.
5. **Every component earns its place** on held-out data (CSI with FSS, POD, FAR, bias, bootstrap intervals).
6. **Built on GitHub and Cloudflare, each doing what it is best at**, the way EarthTracker does, not on whichever is most convenient.

## 2. Verdict in one paragraph

The science is the strongest part: the research protocol is sound and the default nowcast (`trpm`) is a defensible choice. The serving architecture is the weakest part and is the wrong shape for the goal, as the owner said. Beyond what the handoff already records, this audit found five further problems that change the plan: (a) the Worker's free request limit caps the site at roughly 2,000 page views a day; (b) a naive 1 km tile pyramid in R2 could cost up to about $55 a month in write operations, so the tile format matters; (c) GitHub's terms for hosted runners say Actions should not be used "as part of a serverless application" or for activity unrelated to the project's production, testing, deployment or publication, which puts a 24/7 production pipeline in a gray zone; (d) the map shows composite reflectivity (the strongest echo anywhere in the column), which overstates what reaches the ground, and NOAA publishes better products for "is it raining here" in the same bucket; (e) the on-screen radar is 3 to 10 minutes old when it could be about 1 to 3. Each has a clear fix (section 6).

## 3. What EarthTracker actually does, and what applies here

| EarthTracker idea | How it works there | Used in WeatherWatcher? | Applies? |
|---|---|---|---|
| Worker cron dispatches Actions | Per-minute cron; different workflows on different minutes | Yes (every 5 min) | Yes, already used |
| KV as small live state | `ANOMALY_KV` holds the event log and the fast-lane result; written only when something changed (KV free writes are 1,000/day) | No | Yes: a small "latest" pointer, pipeline health, alert state |
| Worker fast lane | Each minute the Worker re-checks only the buoys in play, using a compact model the heavy Action published. Heavy work on GitHub, light incremental work at the edge | No | **Yes, the most important idea not used.** See 6.4: the Worker can serve point answers ("rain at this place in N minutes") from published motion fields, and can watch NOAA for new files |
| Relay with edge cache | `/dart/<id>` proxies NOAA (no CORS) with a 5-minute edge cache and a strict id check | No | Yes, for NWS alerts and station observations that need shaping or caching |
| Event detection on the Worker | Hot zones and swarms found by the Worker from USGS every 5 min | No | Yes, later: "storm entering your area", alert changes |
| Fallbacks and staleness | Page falls back to per-buoy relay if the file is older than 2 h; status line names any feed that is down, shows STALE after 180 s | Partly (stale note after 25 min) | Yes: stale threshold should match the cycle, and the page should say which part is down |
| Fast lane checked against the full analysis | `tools/test-worker.mjs`: 92% agreement, timing per buoy | No equivalent | Yes: any edge shortcut gets the same check |
| Reference file refreshed daily | `gauge-ref.json`: what is normal per gauge, re-learned daily but not during an event | No | Yes: per-station normals for the planned "how unusual is today" and station QC (IDEAS.md, AI item 1) |
| Off-main-thread analysis | Detection runs in a Web Worker | No (recoloring 1750 x 1143 canvases on the main thread) | Yes: decode and color off the main thread, or on the GPU (6.3) |
| Versioned build | `stamp.mjs` stamps a version, import map with `?v=`, sitemap, footer version | No | Yes, small win |
| Security headers | CSP meta tag, SRI on libraries, escaped external text | SRI on MapLibre only, no CSP | Yes |
| Rate rule on the API host | 30 requests/10 s rule on `api.earthtracker.net` (it tripped the page's own fallback) | No | Only on Worker routes, never on the data domain |

What EarthTracker does that should **not** be copied: data on force-pushed branches read through raw.githubusercontent.com (stopgap there too), the Worker as a hand-pasted single file (no deploy from the repository), and a hard-coded copy of shared code in the Worker that must be kept in step by hand.

## 4. The current build, measured today

| Check | Result |
|---|---|
| Owner's Worker paste | Verified: `meta.json` carries `rev` (commit `ff6ed94`). |
| Dispatch | 12 runs since 21:57 UTC, all successful, every 5 min except one 27-minute gap (cause not found). GitHub's own `schedule:` never fired. |
| Queue delay | 3 to 5 s from dispatch to job start. Not a problem today. |
| Run time | 26 to 34 s per job, of which the nowcast is 11 to 15 s, `pip install` 7 to 9 s, setup and publish the rest. |
| MRMS availability | New composite every 2 min; files appear in the bucket 47 to 56 s after their valid time. |
| Data age | At publish the newest frame is about 3 min old. With a 5-min cycle and a 2-min page poll, what a visitor sees is 3 to 10 min old. The floor set by NOAA is about 1 min. |
| Payload | Regional frame 35 to 71 KB, national about 12 KB, 31 frames, motion 7 KB. A full regional loop is about 1.5 to 2.2 MB. |
| Worker requests per visit | meta + motion + up to 31 frames per level, about 35 to 65. Free plan: 100,000/day. **Ceiling: roughly 1,500 to 3,000 visits a day**, after which the API returns errors until midnight UTC. Every image request also runs the Worker; nothing is served from cache without it. |
| Resolution | One 1750 x 1143 image (4.4 km) stretched over the US at every zoom; 17.6 km below zoom 4.8. Native MRMS is about 1 km. |
| Coloring | Each frame is drawn to a canvas, recolored pixel by pixel, re-encoded to PNG and loaded as a blob, on the main thread: slow on phones and repeated on every palette or theme change. |

## 5. Findings, by severity

### Must change (blocks the goal)

1. **Storage and serving** (owner's criticism, confirmed). Data belongs in R2 behind a custom domain on Cloudflare's cache, not on a Git branch behind the Worker. Beyond the handoff: the Worker request ceiling in section 4 makes this urgent, not just tidy.
2. **No detail at zoom** (owner's criticism, confirmed). Needs native 1 km observations, tiled.
3. **Tile format decides the bill.** A pyramid of loose tiles (zoom 3 to 7 is about 620 tiles per frame for the US rectangle, fewer after skipping empty tiles) written every 2 minutes is up to about 13 million R2 writes a month against 1 million free, up to about $55 a month. **One file per frame** (a PMTiles archive, which the browser reads with HTTP range requests) is one write per frame: about 25 writes per cycle, around 0.5 million a month at a 2-minute cycle, inside the free tier. Whether Cloudflare's cache serves range requests on a public R2 domain without a read operation each time is not stated in the docs and must be tested first (section 7).
4. **Production compute on GitHub Actions.** GitHub's terms (effective 2026-08-27) say hosted runners should not be used for activity unrelated to the "production, testing, deployment, or publication of the software project", and "don't use Actions as a content delivery network or as part of a serverless application". A job that runs 288 to 720 times a day to feed a live public site is at best arguable as "publication". EarthTracker carries the same risk. This is a risk statement, not a finding that the terms are broken; the consequence named in the terms ranges from job termination to repository suspension. Research, training, verification and site deploys on Actions are clearly within the terms.

### Should change (quality the goal requires)

5. **Wrong radar product for "is it raining here".** `MergedReflectivityQCComposite` is the column maximum. It shows echo aloft (virga, bright band, anvils) as if it were reaching the ground. The bucket also has `SeamlessHSR` (lowest unblocked scan, closest to the ground), `PrecipRate`, `PrecipFlag` (rain, snow, mix, hail type) and `MergedBaseReflectivity`. For the display and the point headline, low-level reflectivity plus precipitation type is the better product; it is December, and showing snow as snow matters. The research used the composite, so changing the tracked field means re-running the verification on the new product before shipping it.
6. **Latency.** Polling every 5 minutes wastes up to 5 minutes. NOAA publishes an SNS topic for new MRMS objects (`arn:aws:sns:us-east-1:123901341784:NewMRMSObject`), but it accepts only Lambda and SQS subscribers, so a Cloudflare Worker cannot subscribe directly. The practical options: poll the bucket listing from the Worker every minute (cheap: one listing request) and start the job when a new composite appears, or run the job where SNS can reach it (AWS Lambda). Target: frame on screen within about 2 minutes of NOAA.
7. **Token that expires.** The Worker uses a personal fine-grained token that expires and silently stops the pipeline. A GitHub App (private key stored as a Worker secret; the Worker signs a JWT with WebCrypto and gets a one-hour installation token) has no owner-chosen expiry. EarthTracker has the same problem.
8. **Client rendering.** Recoloring images in JavaScript should become a GPU step: ship dBZ values, interpolate the values, then apply the palette. This is also what makes edges look crisp rather than blocky at any zoom. MapLibre's `color-relief` layer (GL JS 5.6 and later) colors raster-dem values with an expression and may do exactly this with a custom encoding; whether it interpolates values before coloring is not stated and must be tested. A small custom WebGL layer is the fallback and is known to work.
9. **Point headline over-claims.** "Rain may reach your location in 25 to 35 minutes" is built from the max within about 9 km and has never been verified as an arrival time (RESEARCH.md open question 3). Until it is scored against gauges or point arrival times, word it as what the forecast map shows near the point, not as a timed prediction.
10. **Worker deploy.** The Worker is pasted by hand. Deploy it from the repository with Wrangler in an Actions workflow (a deploy of the project, clearly allowed), with a Cloudflare API token as a repository secret. Removes a manual step for the owner every time.

### Minor

11. Pipeline re-downloads and re-decodes all 13 past frames each run (9 of 13 unchanged); keep decoded frames in R2 or cache. `pip install` is a third of each job; use a prebuilt image or cached wheels.
12. Motion arrows are noisy at echo edges; national level is a 4 x 4 block maximum, which inflates area at national zoom.
13. Place search calls Nominatim from the browser; its policy forbids heavy or autocomplete use. Fine at current traffic, a stopgap at scale. EarthTracker's local ZIP file is a good partial replacement.
14. `README.md` lists `site/` twice in the table.
15. The stale notice says nothing for 25 minutes; with a 2-minute target, 10 minutes is the right trigger.
16. Not confirmed: Pages "Enforce HTTPS", license, data terms of use.

## 6. Proposed architecture

```
NOAA MRMS (AWS) --new file--> [compute] --R2 write--> R2 bucket "ww-data" --custom domain--> data.weatherwatcher.net --> browser
                                  ^                                                         (Cloudflare cache, no Worker)
Cloudflare Worker (cron 1/min) ---+ watches the bucket listing, starts compute when a new frame exists
   |  KV: latest pointer, pipeline health
   +-- api.weatherwatcher.net: point answers, NWS alert relay, health, (later) event detection
GitHub: code, site deploy (Pages), Worker deploy (Wrangler), research and model training, verification jobs
```

### 6.1 Storage and delivery (Cloudflare)

- **R2 bucket on `data.weatherwatcher.net`**, Cache Everything, CORS for GET, HEAD and `range`. Never through the Worker, so no request ceiling and no CPU cost.
- **Immutable files named by issue time** (`obs/20261203T2312.pmtiles`, `fcst/20261203T2312/…`), cached for a day. One small `latest.json` with a 15 to 30 second cache is the only mutable file; the page reads it, then everything else is immutable. This replaces the commit-id trick.
- **Lifecycle rule** deletes frames after 1 day (day granularity is the minimum). Storage stays well under the 10 GB free tier.
- **KV** only for the Worker's own state, written when something changes, as in EarthTracker.

### 6.2 Data products

| Layer | Grid | Format | Notes |
|---|---|---|---|
| Observed radar, past 60 to 120 min | 1 km native, Web Mercator zoom 3 to 7, overzoom above | One PMTiles per frame | Real detail when zoomed in |
| Forecast, 5 to 90 min | 4.4 km (verified resolution) | One small file per lead or one bundle per cycle | Deliberately smoother; labeled as forecast |
| Precipitation type | 1 km | Packed with the observed frame | Snow and mix drawn in their own colors |
| Motion | 4.4 km field | Small binary or JSON | For arrows and for the Worker's point answers |
| Health | — | `latest.json` | Issue time, age, what is missing |

### 6.3 Browser

- Values, not colors, in every file; palette applied on the GPU after interpolating values (`color-relief` if the test passes, a custom layer otherwise). Palette and theme changes become instant.
- Decoding off the main thread. Newest frame first, then forecast, then history, as today.
- Status line in the EarthTracker style: age of the data, and which part is down.

### 6.4 Worker (light logic at the edge, EarthTracker's fast lane idea)

- Cron every minute: list the newest MRMS keys, start compute when a new composite exists, record health in KV.
- `GET /point?lat=&lon=`: the answer for one place, read from the published forecast for that cycle, cached per cycle and rounded location. Cheaper for phones than fetching 31 frames, and the place where a verified arrival-time product will live.
- `GET /alerts`: NWS alerts relay, simplified and cached (later phase).
- GitHub App authentication instead of the expiring token.

### 6.5 Compute: the one decision that needs the owner

| Option | Fits the terms | Latency | Cost per month (estimate) | Owner setup |
|---|---|---|---|---|
| A. GitHub Actions (today) | Gray zone (5.4) | 30 s job + dispatch | $0 | none new |
| B. Cloudflare Containers, started by the Worker | Yes | ~15 s job, no runner setup | Workers Paid $5 plus overage; my estimate $10 to $15 for a 2-min cycle (375 vCPU-min included, about 5,400 needed). To be measured | Workers Paid plan |
| C. AWS Lambda in us-east-1, triggered by NOAA's SNS topic, next to the data | Yes | Lowest: starts when the file lands, no cross-cloud download | Near $0 to about $1 by my estimate | An AWS account (a third provider) |

**Recommendation: B.** It keeps the design on the two platforms the owner chose, puts the numerics next to R2 and the Worker that schedules them, removes the terms risk and the expiring-token chain for production, and leaves Actions for what it is clearly for (deploys, research, training, verification). C is cheaper and faster and is the right answer if a third provider is acceptable. A is acceptable only as a stopgap while B is built, and it should be called that.

Whatever the choice, the pipeline becomes a container image built in Actions, so it can move between A, B and C without changes.

## 7. Premises to test before building (each is a short test)

1. A PMTiles file on a public R2 custom domain: are range requests served from Cloudflare's cache (check `cf-cache-status: HIT` on repeated ranges), and what latency does a cold read have?
2. Size of one 1 km CONUS frame as PMTiles (WebP lossless or PNG tiles), and time to build it.
3. `color-relief` with a custom encoding: does it interpolate values before coloring, and does it look crisp on a phone? If not, the custom WebGL layer.
4. Worker cron listing MRMS every minute: CPU time per run under 10 ms on the free plan, or not.
5. Container cold start and run time for the pipeline (option B), to replace the cost estimate with a measurement.
6. `SeamlessHSR` and `PrecipFlag`: decode, compare with the composite on a few dev dates, and re-run the nowcast verification on the low-level field.

## 8. Order of work, once approved

1. Run the tests in section 7 (no changes to the live site).
2. R2 bucket and `data.` domain; pipeline writes there in parallel with the `data` branch; page switched over; branch retired.
3. Worker deployed from the repository, GitHub App auth, one-minute new-file watch, health in KV.
4. 1 km observed tiles, GPU palette, precipitation type.
5. Compute moved to the chosen option.
6. Then the model and product phases already in `DESIGN.md` (training on all hours, supplements by ablation, alerts, observed vs forecast, trust indicators).

## 9. Decisions needed from the owner

> Decision 1 was made on 2026-12-04: compute stays on GitHub Actions, as in EarthTracker, with Cloudflare Containers as the fallback only. See `DESIGN.md`, Architecture.

1. Compute: B (Cloudflare Containers, Workers Paid, about $10 to $15 a month estimated), C (AWS Lambda, a third account, about $0 to $1), or A as a stopgap.
2. Whether the session may use its Cloudflare R2 access to create the bucket and attach `data.weatherwatcher.net` (the session can reach the R2 API for the owner's account; it cannot create Workers bindings or the S3-style keys the pipeline needs; those are steps for the owner).
3. Whether to change the displayed product from composite to low-level reflectivity with precipitation type (needs re-verification first).
4. Carried over: license, data terms of use, `GH_TOKEN` expiry dates (moot for WeatherWatcher if the GitHub App is adopted; EarthTracker still uses its token).

## Sources checked on 2026-12-03

- Cloudflare: Workers limits and pricing, R2 pricing, R2 public buckets, R2 object lifecycles, KV limits, Durable Objects, Queues and Containers pricing (developers.cloudflare.com).
- Protomaps: PMTiles on cloud storage and on Cloudflare (docs.protomaps.com).
- MapLibre style spec, layers (`color-relief`, GL JS 5.6.0).
- GitHub: Terms for Additional Products and Features (Actions), Actions limits, GitHub App installation tokens (docs.github.com).
- AWS Open Data Registry, `noaa-mrms-pds` (SNS topic; Lambda and SQS subscribers only).
- Live: `api.weatherwatcher.net` headers and sizes, the bucket listing for arrival times and product names, the Actions API for run timing.
