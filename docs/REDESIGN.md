# Completing SYSTEM.md Part 10: one value per quantity, place and time (revision 4, 2026-12-18)

Status: being built; step 1 done (section 0). Revision 4, after audits of revisions 1, 2 and 3 (findings at the end) and the owner's answers to them.

## 0. Start here (a new session reads this section first; last updated 2027-01-01)

### Alaska, Hawaii and Puerto Rico are finished (2026-12-27). Do not audit, refit or rebuild them again

The owner, 2026-12-27: "I swear you have been adding the same things over and over", and that the next session would "fix what you fixed". Everything here is live, tested on days kept apart, and settled. **Open one again only when (1) the owner reports something they see, (2) the alarm or the daily scoring writes that it is late or worse than the NBM, or (3) the owner asks for it.**
Do not propose work on these areas at the end of a message. A number that looks odd is first looked up here: it has most likely been measured.

| Settled | What it is | Where |
|---|---|---|
| **A day is 6 AM to 6 AM**, a night 6 PM to 6 AM | The owner's choice, to match the Weather Service. Never offer or build midnight days, and fix anything found that still counts from midnight. The hours' chances and the day's (at some time in it) are each their own tested number: no hour is ever changed to suit its day. | `dayOf` in `worker/timeline.js`, `dayAt` in `site/app.js`, SYSTEM 10.3, RESEARCH 86, 89 |
| The first 5 hours' chance | our own, from the map; not changed since 2026-12-26 | RESEARCH 63, 64, 66, 70 |
| The hours after | the NBM's refitted in each area, starting where ours end | 74 Puerto Rico, 75 Alaska, 78 Hawaii |
| Today and tonight | our hours in them, never over all their hours together | 73, 75, 78 |
| The days after | Alaska refitted; Hawaii refitted with how wet the place is; Puerto Rico's NBM as it is: a refit gained nothing | 75, 79, 73 |
| A chance in Alaska | is of any rain or snow falling, a few flakes too (the owner's decision); elsewhere of 0.01 in. Not a fault | 75 |
| Amounts of the first 6 hours | Alaska its own rule; Hawaii and Puerto Rico the lower 48's, tested and kept: 11 others were no better | 76, 83 |
| Amounts of the days | the NBM's; in Hawaii and Puerto Rico at least 0.01 in where the chance is 50% or more. Alaska's likely snow with no amount is a few flakes, not a fault | 79 |
| Storm arrows, the map's edges, the tint | as they are | 77, HANDOFF |
| The checks that may refuse a map | Alaska `follows`, Hawaii and Puerto Rico `alike`; the lower 48's refused good maps for hours. Do not put those back | 80, 81 |
| The alarm and the daily scoring | live, the three areas in both. First hours scored about 2026-12-31, days about 2027-01-04 | 82 |
| The Rainfall Atlas of Hawai'i | non-commercial use, its credit stays | 79 |

Known and accepted: tomorrow in Alaska's and Hawaii's driest places reads a little high; days 6 and 7 are not tested; amounts in all are under what the gauges measure (Hawaii 0.83 to 0.98 of it, Puerto Rico 0.62 to 0.67) while each is nearer than the NBM's.
**Not done, and only when the owner asks:** e, f, g and h below; Alaska's "past 24 hours" of snow can end 30 hours ago.

### The rest of the site

**Where things stand (2026-12-25). Everything below is live on main, and nothing is half done.** The newest entries at the top of `docs/HANDOFF.md` hold the measurements.

- **Radar (the map's Precipitation layer).** One moving picture worked out on the graphics chip, no video: `pipeline/radarmap.py` (what the map shows at any minute) and `pipeline/radarfield.py` (packs it, checks it, makes the place forecast) in the job "field" of `nowcast.yml`; `site/radar-field.js` draws it. About 34 moments a run;
  a new run fades in. **One source:** the written forecast of the next 2 hours is read from the same picture (`place.bin`, `worker/index.js` `placePart`), and so is what a tapped spot says. The chances of the hours after 2 (to the fifth) are made from the very chance the map is drawn from (`pipeline/hours.json`,
  RESEARCH 57, 2026-12-25), so they cannot drift apart; the motion after 2 hours is measured on the map as drawn (RESEARCH 58).
- **Clouds.** The satellite hour drifts along the clouds' motion (`pipeline/cloudmotion.py`, `site/clouds.js`). The 48 forecast hours: the store's cloud cover (NBM) where it has any, GFS moved to meet it beyond (`pipeline/cloudwide.py`), and over water our own forecast, the newest image carried ahead and let go by 12 hours. A smooth curve
  through the hours. Drawn over water (the owner's choice).
- **Phones** hold one radar run at a time; computers are not touched by that.
- **The About page** is up to date with all of it. Its rules are in `CLAUDE.md`; read them before touching or judging it.

**What the owner said on 2026-12-24 and 25, to keep:**
- The goal for the radar: "radar that is accurate and plays, not chippy, no long loading, using new optimized methods". Ideas for new features were set aside: do not propose them again.
- "Information we present must be in sync, no conflicts (not including while things load)."
- PC comes first, over phones and Apple: a fix for phones is welcome only when it costs computers nothing.
- No bandaids: when old code is replaced, it is taken out and the new is built directly, not wrapped around it.
- **The daily scoring of the map is dropped.** The data makes the map, and the data is scored already. Do not bring it up again.
- The session's usage matters to them: short answers, no needless runs.

**Lessons of those days:** compare the map while it is being dragged, not only standing still. A file named "newest" may be missing hours in the middle while it comes out (GFS). Say plainly when a number was too harsh or a claim was wrong.

**Alaska, Hawaii, Puerto Rico and the Virgin Islands (2026-12-26, live):** the same map, words, temperatures by stations, days 1 to 3, storm arrows, hail, clouds and snow as the lower 48, but for the gaps in the list below. How each is made and tested: the top of `docs/HANDOFF.md`, RESEARCH 59 to 72.

**Where the last session stopped (2027-01-01).** Nothing is half done and nothing waits. The forecast jobs and Alaska's map read what the gatherer saved first, and the Worker starts a forecast job that is missing; the radar and the three areas' jobs keep what they fetched for their next run (`pipeline/kept.py`), and the satellites' full disks are kept an hour (top of `docs/HANDOFF.md`). The next step is whatever the owner asks for.

**To do, the newest (2026-12-26). One at a time, and only when the owner says so: they asked not to be drawn away by side work.**
- **a.** Done: the snow forecast maps of the three areas and the cloud forecast of Alaska and Hawaii are out.
- **b. The stale-data alarm:** done, live by the owner's word (2026-12-27), an email for each new thing that is late. A test email arrived.
- **c. The daily scoring ran out of its 60 minutes:** found and fixed (RESEARCH 82), live by the owner's word (2026-12-27).
- **d. Credits:** done (2026-12-27).
- **e. Ski areas in Alaska.** The list has the 48 states only (`snowmap.py`).
- **f. Town pages for Puerto Rico** (`build_places.py`, `make_pages.py`).
- **g. Snow on the ground and past snowfall in Hawaii:** no source found that measures the summits.
- **h. Our own cloud forecast over water** for Alaska and Hawaii: needs its own test.
- **i.** Done but for one: rain or snow after the map's hours is NOAA's own. The chances and the amounts are tested (the table above).

**What is left from before (nothing here is approved yet; ask first):**
1. On land the clouds still change from sharp to soft when the loop passes from the satellite to the forecast: the forecast there is NOAA's, so that it matches the hourly numbers (RESEARCH 39: more accurate than ours). Our cloud forecast over water was tested to 8 hours, not beyond.
2. To look at again in summer, with live storms: the map against the hours' chances, and the radar's speed with many storms.
3. Not tried on a real iPhone: the radar and the clouds.
4. Done: the daily scoring's time limit (RESEARCH 82).
5. Page tests (Playwright), step 8: not part of the site's checks. Scripts used by hand are in `research/radar_field/tests/` and `research/cloud_motion/` (`page_*`); they expect helper files next to them (`live.cjs`, `srv2.cjs`) and a copy of `site/`.
6. Rain outside the HRRR's area disappearing at 2 hours (RESEARCH 50): recheck, may be solved. About 1% of forecast requests could not read the store: read what `versions.why` recorded.
7. Weekly retraining of the temperature correction failed on 2026-12-14 and 21 at 03:10 UTC and passed when run again; the cause was not found.
8. Tidying: files of old tests on R2 under `test/` (`radar-field/1`, `clouds/1`, `radar-video`), and the comments in `worker/index.js` that call the picture unused (`PICTURE` stays false; the page asks with `&pic=1`).
Later: about a month of rain-chance scores before touching that formula (the middle ran low in December; first live score 2027-01-01).

**The owner on loading (2026-12-23):** "when i say the rule of our site must always have consistent information being displayed, no conflicts, I'm not including loading ... loading at different times is not a conflict." Make
loading faster, or show that it is still going on; do not treat it as a break of the consistency rule. **Phones and PCs run the same radar code.** Smaller radar pieces and reusing the past hour were looked at for phones and
dropped by the owner.

**Latest (2026-12-22, evening):** after 2 hours the map draws one finished field, decided in the pipeline (`pipeline/field.py`, RESEARCH 51; gate `pipeline/fieldcheck.py`), in place
of the blend under our estimate. Shipped by the owner's decision; passed the held-out check. The hours' chance in light snow
is corrected in the pipeline (RESEARCH 53, live 2026-12-23). The map draws snow on rain's scale since the same day. Closed by the owner (2026-12-23): an hour worded as rain or snow at a low chance is not a fault. Weather is a gray area (point 3 below); do not bring it up again as a disagreement.

**Also 2026-12-22:** "right now" is an estimate at the place (temperature, dew point, wind; RESEARCH 52, `pipeline/now.py`, `worker/now.js`), in place of a
copy of one airport's report, which was never tested (VERIFICATION gap 8) and made the next three hours worse. Scored daily (`scores/now/`).

**What the redesign is for (the owner's words; these come before every rule below, and a rule that conflicts with them goes to the owner
before anything is built).**
1. **Consistent information and efficiency, nothing else.** "Ensuring that all the information we say is consistent (no conflicting
   info) and that we are being efficient" (2026-12-22); "No user should ever see conflicting information from us" (2026-12-19).
2. **The site's look and layout do not change** unless the owner asks for the change: no new buttons, sections, layers, wording or
   layouts because this plan or SYSTEM.md 10.8 mentions them. "I'm not redesigning how the site looks. That was never a part of it"
   (2026-12-22). Step 7 broke this and was reverted; the Radar layer button of step 5c broke it.
3. **Weather is a gray area.** Show chances and degrees, not yes-or-no cutoffs: "treat weather like a gray area and use that to our
   advantage" (2026-12-21). Smoothing and motion on the map stay: "weather is not in pixel blocks" (2026-12-21).
4. **A component changes what visitors see only when a test shows it is better** (the ship rule), or the owner decides after seeing the
   evidence stated plainly, including what visitors will see differently. A result that undercuts an earlier owner decision is brought
   back to the owner as that, not as one option among several.
5. **A fix for something failing on the live site goes to main** once the owner has said to make it, not parked on the working branch.
6. **The audit of 2026-12-22 (`docs/AUDIT3.md`)** records where the redesign departed from these, and the order of work the owner chose:
   this section first, then the map after 5 hours rolled back to the HRRR frames and the Radar button removed, then the map after 5 hours
   drawn as a chance (shaded), tested.

**Read, in this order, and nothing else before starting:** this whole file; `docs/SYSTEM.md` Part 10 (the section "Part 10. Consistency
rules", to the line before "## Sources"); `docs/CONSISTENCY.md`. That is about 450 lines and is the whole design. Do not read all of
`docs/RESEARCH.md`, `DESIGN.md`, `AUDIT.md`, `VERIFICATION.md` or `IDEAS.md`: read only the RESEARCH sections the current step names below.
Reading everything at the start filled a session's context before any work began (2026-12-18).

**State of the redesign's steps (2026-12-22; the map's drawing has changed since, see the top of this section).** Steps 1 to 6 are built and live (step 5 2026-12-21, step 6 2026-12-22), with the owner's changes of 2026-12-22
(`docs/AUDIT3.md`, `docs/PLAN.md`): the map after 2 hours is the radar handed over to the HRRR (RESEARCH 4 and 11), with the ramp of
RESEARCH 50 (frames every 5 minutes from 125 minutes); the 50% map, the A3 50 change to the NBM and the Radar button are gone; the hours
H+2 to H+5 read the blend the map draws (RESEARCH 49); the cloud cover to 48 hours and the snow maps of step 6 stay; the map's timeline is
linear in time and plays at one rate (1x to 4x). Step 7 was not done (the owner keeps the Week view as designed). Left: **step 8**, the
page test (Playwright), and **step 9**, the docs and About page (the About page and README were brought up to date with the map and the
store on 2026-12-22). Open, in `docs/PLAN.md` section 4: the learned blend of all sources (SYSTEM 4.1), the probability-weighted map
(SYSTEM Part 5), the efficiency items of `docs/AUDIT2.md` C2 and C4 to C6, the unused store map files, the map's last hour (CONSISTENCY
row 11; solved, checked 2026-12-24), the rain outside the HRRR area at 2 hours, and the radar gate on GitHub checking the hours shown (it builds no timelines there).

**Done 2026-12-18:** 1a (T1, RESEARCH 31; the pass rule below corrected by the owner) and, ahead of 1c, the checks of `docs/AUDIT2.md`
A1, A2 and A7 (live). T1's result: the hourly, days 1 to 3 and NBM parts pass every limit; **the radar part fails**: the nowcast job
already takes 265 s of its 5 minutes at the median (over 5 minutes at the 90th percentile), before the store adds anything, and section 5's
fallback does not address it. **Next:** the owner decides how the radar part is made to fit (`docs/AUDIT2.md` C1: the satellite, snow maps
and station record off the radar's path, a prebuilt image instead of `pip install`, then profiling `fine` and `present`). Stage 1 was
built on 2026-12-18 (`docs/AUDIT2.md` C1), and stage 2 (the compute in threads, the same output; 188 s to about 100 to 121 s here) the
same day: measure both on a day of runs with `research/store_t1_actions.py` and add the numbers to RESEARCH 31. The target, agreed by the owner on 2026-12-18: the radar job's median at most 150 s, its max at most 240 s, over a day of runs. The first five runs after stage 2 took 124 to 148 s (median 138 s). Measured on the day to 2026-12-19 17:55 UTC (293 runs, RESEARCH 31): median 135 s (passes),
max 470 s (fails, one run: the checkout's connection to github.com timed out after 300 s; the pipeline took 118 s; the next longest job
175 s). The owner decides whether the checkout gets a shorter timeout and a retry.
**1b done 2026-12-18** (with `docs/AUDIT2.md` C3 and A3; RESEARCH 32): every publishing job writes its own entry of the manifest
(`pipeline/manifest.py`; `manifest/latest.json` and `manifest/v/<id>.json` in R2, conditional writes); the radar run's files are in R2 under
`radar/v3/<issue>/`; the page reads `/v1/manifest` once and names its id (m) in `/v1/forecast` and `/v1/soon`; the Worker reads every part at
that version and records it in `versions()`; "Forecast updated" is the manifest's time; the `data` branch is no longer written and page
views no longer reach the GitHub API. Not in the manifest yet: the NWS grid (fetched per request until the store replaces it, step 5), and
the alerts and station reports (A5, A8: C4's national files need an R2 binding on the Worker, an owner step).
**1c done 2026-12-18:** `check()` in `worker/timeline.js` now also requires each day's and night's type shares to be those of its hours
(so its word and icon follow from its hours), the "Coming up" spell to start at the first hour of 50% or more, end ("ending around") at
the first hour below 30% and carry the word of its own hours, and a single period named there to carry that period's word; `checkSoon()`
checks "ending in about N minutes" against the first dry 5-minute step, written ahead of step 5 and tested on synthetic steps. The map
check runs in the radar job before anything is uploaded (`pipeline/mapcheck.py` and `.mjs`): at every station of `config/stations.json`
and every frame to 90 minutes, the radar and estimate frames' pixels must equal what the Worker's own `soonPart()` reads for the place from
the 90-minute file; a difference stops the run (nothing uploaded or named). Tested: each new check catches its fault in
`worker/timeline.test.mjs`; the map check failed on one changed pixel (station, frame and both values named) and passed on the real run;
12 real timelines pass. Not compared yet: the map's model-hour type against the timeline's hourly type, which are on different grids
(open point 1, raise before step 3). **Step 1 is done. Step 2 of section 7 is under way.**
**T2 done 2026-12-18 (RESEARCH 33, `research/week.py`):** on set C, days 4 to 7, the NBM beats the NWS grid for temperature (5 to 6%),
dew point, wind, cloud cover (against URMA and the METAR alike) and the highs and lows (4 to 5% highs, 3 to 4% lows), so section 2's days 4
to 7 row stands and decision A resolves to the NBM. Days 1 to 3 repeat 13a and 13c. The NBM amount does not fail on days 1 to 3 (MAE 1 to 2%
better, equal at 0.10 in and above, a wetter area at 0.01 in); the NWS grid has no amount past about 66 h. For the design: rain is expected
from the chance, never from amount >= 0.01 in. **T3 done 2026-12-19 (RESEARCH 34, `research/t3.py`):** the fitted chance for a dry radar hour (the NBM chance and the radar
run's estimate near the place) beats the NBM 1-hour chance in covered hours and in the crossing hour, which is rule 2's fitted rule; the NBM
chance alone is worse than climatology there. **T9 done 2026-12-19 (RESEARCH 35, 35a; `research/t9.py`, `t9b.py`):** the verified rates by lead are measured (a wet step is
not certain, "now" included: 65 to 69%); the radar carried to 3 hours beats the NBM and joins smoothly, while every chance map at 50% halves
the drawn area at the handover. **Decision D (2026-12-19): the radar part runs to 3 hours.** The one-frame change at 3 hours is accepted by the owner
as the one exception to 10.7. **The change from the radar part to the NBM (2026-12-20, RESEARCH 35e, `docs/TRANSITION.md`):** in place of the one-frame switch at 3 hours,
rule A3 50 (the matched mix P2 held to its value at 150, 200, 250 and 300 minutes, the changes spread evenly between) passed on held-out dates. Built
on the working branch, not on main: `pipeline/transition.py` (the hourly workflow's job nbm1h writes the newest hourly NBM run's 1-hour chance on the
regional grid to `nbm1h/`; every radar run writes A3 50's frames, 125 to 330 minutes, to `radar/v3/<issue>/transition/`, identical to the
research code on stored runs; about 6 s more per run here). The page does not draw them until the map draws states (open point 2, step 6).
Open: the mixes draw too little area by 4 hours (bias 0.54 to 0.60), and for rain in the first hour after 3 hours at stations the switch scored
higher (0.332 against 0.321): look at both before the hour readout is built. Decision D's text is rewritten once the owner decides.
**T3 refit done 2026-12-20 (RESEARCH 36, `research/t3b.py`):** with the blend drawn to 5 hours, a dry hour's chance in H+2 to H+5 is fitted
from the NBM chance and the drawn values near the place; it beats the NBM and the recalibrated NBM chance in every hour on held-out dates,
and stays under 50% (consistent with the dry map). A wet drawn step verifies 53% at 3 hours rising to 65% at 5 hours (held out). The
2-hour crossing hour is gone.
**T10 done 2026-12-20 (RESEARCH 37, `research/t10.py`):** the rest-of-today chance fitted from the NBM day chance and the radar hours beats the NBM day chance alone (6% overall, 14% when wet now); the fallback "larger of the two" does not. Rule 2's "the rest of today is 100% while precipitation falls now" scores worse than the NBM alone (78% verified): decided by the owner 2026-12-20: the day uses the fit (rules 2 and 4 rewritten).
**T4 done 2026-12-20 (RESEARCH 38, `research/t4.py`): fails.** The carried radar rate gives about twice the measured amount; the NBM amount has the smaller error at every hour, so rule 5's fallback applies (the NBM hour spread over the wet steps, at least 0.01 in). A radar amount scaled on development dates is an untested option for the owner.
**T5 done 2026-12-20 (RESEARCH 39, `research/t5.py`): fails.** The NBM cloud cover beats the satellite converted to cover at 0, 1 and 2 hours, against URMA and the METAR alike, so the NBM fills cloud cover from 5 minutes on. The satellite also scored worse "now", so the fallback's "the satellite stays the observation now" is not supported: decided by the owner 2026-12-20: "now" uses the NBM's cover too (section 2's table). Decided by the owner 2026-12-20: the map's satellite image and the cover are different quantities (whether each 2 km patch is cloudy, against the share of the whole sky seen from the ground), so a small cloud in the image over a place called "Sunny" is accepted, not a break of the one-value rule. Step 6 adds a check: the NBM's cover against the satellite's opacity averaged over the sky a person sees (the 44 km disc of RESEARCH 39, converted as there); a gap above a set size (for example solid cloud all around and "Sunny") is flagged as a fault, and the page is not changed by it. **T6 done 2026-12-20 (RESEARCH 40, `research/t6.py`): fails.** The NBM's type does not beat the NWS grid's weather after hour 10 (snow about equal, ice and the word slightly worse), so the fallback applies: the NWS grid's weather is the type source after hour 10. The NWS grid names no type in 24% of the hours with precipitation (its weather is empty under about 15% chance) while the hour shows the NBM's chance; there the NBM's type is right 91% of the time. Decided by the owner 2026-12-20: after hour 10 the type is the NWS grid's where it names one, else the NBM's (one type per hour and place, read by map and timeline alike). **T7 done 2026-12-20 (RESEARCH 41, `research/t7.py`):** the NBM's snowfall and NDFD's are about equal on held-out dates (the NBM's average error smaller on day 3; CSI and FSS equal at every threshold), so by the ship rule the fallback (NDFD snowfall for maps and timeline) would apply. NDFD snowfall ends at about day 3, so days 4 to 7 would switch to the NBM's, and NDFD snow can fall in hours where the NBM (the source of chance and amount) has none. Decided by the owner 2026-12-20: the snow maps' next 24, 48 and 72 hours and the timeline's snow amounts take the NBM's snowfall, days 1 to 7 (one source with the chance and amount; equal accuracy, smaller error on day 3). **T8 done 2026-12-20 (RESEARCH 42, `research/t8.py`): the NBM passes for thunder and fog.** Thunder: the NBM's chance (30% or more names thunder) beats the NWS grid's weather over days 1 to 7, on days 4 to 7 and on NBM v5 (days 1 to 3: CSI equal, Brier score better), so the NBM is the thunder source after the hours the station report and lightning data cover. Fog: the NBM's chance of visibility under 1 mile (15% or more names fog, chosen on development dates) beats the NWS grid's fog words to about hour 78, where the NBM's visibility ends; past there the NWS grid's fog words find 3% of fog and 9 in 10 are wrong. Decided by the owner 2026-12-20: no fog word past the NBM's visibility (about hour 78); the NWS grid's fog words are not used. **Step 2 is complete.** **Step 3 under way (2026-12-20; plan and open point 1 approved by the owner 2026-12-20: hourly values on the NBM 2.5 km grid, precipitation now to 3 hours on the 4.4 km working grid).** Built and checked here, not yet in a workflow or the Worker's live path: `pipeline/store.py` composes the store from today's sources (the NWS grid from the NDFD files, which matched api.weather.gov in about 94% of hours at 30 places, the rest mostly update time, `research/store_ndfd.py`; our next 12 hours, days 1 to 3, type and the NBM chance; thunder from the NBM, since the NDFD files carry none and T8 passed) with the Worker's blending rules, on the NBM grid in 16 x 16 tiles; `storePart` in `worker/index.js` and `hoursFromStore` in `worker/timeline.js` read it; `worker/storecheck.mjs` builds both timelines at each place. First version: 682 MB, 103 stored steps (hourly to 84 hours, then one per 6-hour block, checked constant), 6 minutes with 4 processes here. Check on 2026-12-20 22Z: 309 places, 1,430,756 values, equal (temperatures within 0.1); 6 values at a threshold (feels-like at 50 F, gust equal to the wind, a day whose winds cancel) differ by the store's hundredths and are listed apart. Found on the way: the NDFD files lead with an amount period ending at the issue time that overlaps the regular one; the regular one is kept. Wired 2026-12-20 (owner's go-ahead), on main since 2026-12-20: `.github/workflows/store.yml`, called by the hourly workflow (after the correction and type) and by the day 1 to 3 workflow (after the days and the NBM chances), composes a version named by its compose minute, runs the check as a gate, uploads, writes the manifest entry `store` and deletes versions older than 6 hours (about 680 MB each, two versions an hour at most). The gate is what the store holds: the hours and the stated highs and lows as they enter the steps both builds share (within 0.01 for temperatures and winds), on a fixed list of 303 places (`pipeline/storeplaces.json`); the finished timelines are compared and reported, not gating, because the shared steps can turn hundredths into a visible difference at a threshold (seen: feels-like at 50 F, a gust equal to the wind, a day whose winds cancel, and two hours tied for the coldest where the stated low is pinned, which moved three hours by up to 10 F). Check on 2026-12-20 22:38Z: 922,238 values, none different. The Worker reads the store where it has the place and is under 6 hours old; should the store stop, the parts as before. **Alaska, Hawaii and Puerto Rico added 2026-12-20 (on main 2026-12-21):** each is an area of the store on the NBM's own grid there (Alaska 2.97 km polar stereographic and Puerto Rico 1.25 km Mercator, the NWS files' own grids; Hawaii 2.5 km Mercator, on which the NWS grid, centered elsewhere, is placed by nearest point), from the NWS files (Alaska YxRZ98/97, Hawaii YxSZ98/97, Puerto Rico YxAZ88/98/97, by element; Puerto Rico has no snowfall file) and the NBM's thunder; there are no other parts there today. A version's meta.json lists the areas in lookup order; the Worker takes the first whose grid has the place with a value (`gridIJ`, the projections checked against pyproj). Check on 2026-12-20 23:01Z: 386 places (contiguous US 303, Alaska 48, Hawaii 19, Puerto Rico 16), 1,162,199 gate values, none different; 717 MB and 9 minutes for the four areas here. First runs on main: 2026-12-20 23:18Z (contiguous US only): 303 places, 918,759 gate values, none different, 669 MB, compose 6 minutes; 2026-12-21 00:46Z (the four areas): 386 places, 1,157,005 gate values, none different, 705 MB, compose 10.3 minutes, the job 11 minutes; the pointer and the manifest's `store` entry named each version. **Step 3 is complete (2026-12-21, the owner's go-ahead).** The API grid is still fetched, only for the quoted hazards and the station elevation. **Next: step 4**, the sources in the store switched as T2 to T10 decided (the notes above and section 5), each with its fallback. **Step 4 under way (2026-12-21; plan approved by the owner 2026-12-21: 4a the NBM fetched for the store, 4b the store's numbers from the NBM, 4c type and fog; the fog word is "Fog" at 15% or more; the hours where NBM snowfall falls in an hour typed without snow are counted before 4c; our type hands over to the later type over hours 7 to 10; the Worker's old path stays as the failsafe for a store over 6 hours old).** 4a built and checked here (`pipeline/nbm.py`, `research/nbm_check.py`), not wired: one NBM run per version, the newest that reaches the store's last hour (the long runs start every 1 to 3 hours, so 1.5 to 4.5 hours old at compose time; the tests used 3 hours); temperature, dew point, wind, gust, direction, cloud cover, the chance of visibility under 1 mile, the shares of snow and of ice from the four type chances (as T6), the amount and the chance of precipitation (1-hour windows to 48 hours, 6- and 12-hour windows), snowfall, the shortest thunderstorm window (the same window per hour as all windows give) and the 12-hour highs and lows, into disk-backed arrays. Run of 00Z 2026-12-21, to 180 hours: contiguous US 1,140 planes from 1.7 GB of GRIB in 121 s, 6.65 GB on disk; Alaska 1,090 planes, 77 s, 3.15 GB; Hawaii and Puerto Rico under 30 s and 0.7 GB. The NBM has no type chances or snowfall for Hawaii and Puerto Rico, and no chance of visibility under 1 mile for Alaska and Puerto Rico. Check: every plane held for 8 files per area (1, 6, 12, 48, 51, 84, 168 hours and the last) equals the whole file read apart, picked by its GRIB keys: 382 planes, all equal. **Found and fixed 2026-12-21 (before 4b; the owner's go-ahead): the store held every NWS period one period early** (the 6-hour amounts and snowfall 6 hours, the 12-hour chance and the highs and lows 12 hours): `ndfd()` took a period message's valid time as its end, but it is its start (the end is in the end-of-interval keys). Live from the first store run (2026-12-20 23:18Z) to the fix. The store's check did not see it: its reference is the same reading of the same files, and the premise test (`research/store_ndfd.py`) compared single times only. Now the end comes from those keys and a period that is not its stated length (a partial first period, seen 01:30 or 02:00 to 06:00 and 02:00 to 12:00) is not used. Checked against api.weather.gov at the 30 places (`research/store_api.py`, independent of the store's reading): every 6- and 12-hour API period of amount, snowfall, high and low holds the middle of a store period (348, 356, 180, 180), with the same value in 98.9%, 94.1%, 98.9% and 99.4% (the API was 3 to 5 hours older than the files); the store's check passes. **4b built and checked here 2026-12-21 (on the working branch until pushed to main):** the store takes from the NBM (one run per version, fetched in the store job; started at 00, 06, 12 or 18 UTC at least 3 hours before the version, so 3 to 9 hours old, because its 6-hour windows must be the page's 6-hour blocks; the tests read it 3 hours old) the temperature, dew point and wind outside our next 12 hours and days 1 to 3 (the fade at day 3 now to the NBM), the gust, direction, cloud cover, chance (no NWS fallback left), amount, snowfall, thunder, and the highs and lows after our days 1 to 3 and everywhere outside the contiguous US (the NWS files' 12-hour periods are the NBM's windows in all four areas). From the NWS grid it keeps the official half of days 1 to 3, the weather (the type after ours and the fog, until 4c), the high and low periods, and the cells it covers. After 84 hours the store keeps every 3 hours (the NBM's times there) and the Worker draws the hours between (linear for temperature, dew point, wind, gust, cloud cover and direction along the shorter arc, the rest held), so it no longer holds 6-hour blocks. The gate changed with the sources: `ref_place` computes each place's hours, highs and lows and windows again hour by hour from the inputs at its cell, apart from the vectorized compose, and `worker/storecheck.mjs` compares what the Worker reads from the store with it (temperatures and winds within 0.011, cloud cover and direction within 0.5, amounts within 0.0001 in, the rest exact) and requires the timeline built from the store to pass its own checks. Check on 2026-12-21 02:12Z: 386 places, 957,666 values, none different; three planted errors (0.05 F, 0.001 in, 0.1 F) were each caught. 1,149 MB for the four areas (contiguous US 931, Alaska 192, Hawaii 10, Puerto Rico 16; 705 before: the NBM varies more than the NWS grid's held values and there are more steps), 12 minutes with 4 processes here, about 11 GB of disk at the peak (the store job now takes the larger of the runner's temporary space and /mnt and stops under 12 GB free). Not compared: the page before and after (the sources differ by design). On main 2026-12-21; first run on main 03:20Z (the hourly workflow): 386 places, 951,490 gate values, none different, 1,146 MB, the job 15 minutes (NBM fetch 112 s for the contiguous US, compose 843 s for the four areas, 85 GB free in the runner's temporary space). **4c built and checked here 2026-12-21 (on the working branch until pushed to main).** The owner's direction 2026-12-21: treat the type and fog as shares and chances, not as 0 or 1. The store keeps the type as shares of snow and ice (rain the rest; fields `tsnow`, `tice`), the fog word as a flag (the NBM's chance of visibility under 1 mile at 15% or more) and that chance itself (`fogp`). The type: our type to its hour 6, then weighted 0.75, 0.5, 0.25 at its hours 7, 8, 9 against the later type, none from hour 10; our type stays the tested label (its chances have no held-out test yet). The later type: decided by the owner 2026-12-21 after RESEARCH 43, the NBM's type shares (its Brier score beats the NWS grid's words in every subset; the NWS grid's words win only read as one word, by 0.011), else the NWS grid's weather (Hawaii and Puerto Rico, where the NBM has no type). Snowy hours (chance 20% or more) with a type without snow: 14.1% with the NWS grid's weather, 0.9% with the NBM's type in the contiguous US (Alaska 4.2% and 0.01%); most of the rest at the check places are our type's hours. No fog word in Alaska and Puerto Rico (the NBM has no visibility chance there) and in Hawaii past about 36 hours. Checks: the four areas with the NWS grid's weather (386 places, 1,156,842 values, none different), the contiguous US and Alaska with the NBM's type (none different), Hawaii and Puerto Rico with the fog chance (none different); a planted type share off by 0.002 and a flipped fog hour were each caught. **Found and fixed 2026-12-21: the weekly retraining had failed since Dec 14** (it read every file under `archive/`, which now holds the daily scoring's files); it now downloads and reads only the hourly station tables. 4c and the retraining fix on main 2026-12-21; first 4c run on main 04:19Z (the hourly workflow): 386 places, 1,208,566 gate values, none different, 1,177 MB, the job 12 minutes (compose 665 s for the four areas); snowy hours with a type without snow 0.9% in the contiguous US, 0.01% in Alaska. **Step 4 is complete (2026-12-21, the owner's go-ahead).** Left for later, not part of step 4: our type's chances (hours 0 to 10) replace its label only after a held-out test of the chances; the API grid is still fetched for the quoted hazards and the station elevation. **Next, before step 5 (added by the owner 2026-12-21): two analyses of what the trained models learned**, from data already stored, results in `docs/RESEARCH.md`: (1) the trained models that take the place's latitude and longitude (the learned precipitation estimate, its type and its icing call; the hourly correction has no position input and days 1 to 3 is a fitted MOS spread, not a trained model) retrained without them, and a short formula (a few inputs, fitted on development dates) compared with the trained model on held-out dates by the ship rule, so that a formula that does as well can replace a model; started with the precipitation estimate, whose research table is in R2 (`research/noposition.py`); (2) the radar forecast's errors explained by a few inputs (lead time, motion speed, echo size and intensity, growth and decay), using the 252 stored runs. **Both analyses done 2026-12-21 (RESEARCH 44 to 46).** (1) The precipitation estimate without position loses 0.004 CSI (intervals below zero): it learns almost everything from the physical inputs; a 5-input formula or a 3-level tree loses 0.056, a sum of one curve per input 0.018, so the trees stay (the type and icing calls were not tested: their tables are not in R2). (2) Where the radar part draws a cell wet (120 to 300 minutes), the NBM chance decides most whether it verifies (17% under 10%, 84% at 75% or more), then the distance to the echo's edge and the value; these inputs lower the Brier score of a wet step against the rate by lead alone by 0.033 at 120 minutes to 0.060 at 300, intervals below zero; most errors at the cell are position (53% verify at the cell, 82% within 15 km at 180 minutes) and two thirds of misses are new echoes far from any forecast echo. For step 5 this suggests a wet step's chance from the NBM chance and the edge distance as well as the lead; it would be a new component with its own held-out test. **Then step 5**, the radar part into the timeline (section 3) and every browser override removed.
**Step 5 built and checked here 2026-12-21 (plan approved by the owner 2026-12-21; on main 2026-12-21).** 5a: the radar run's file for the Worker (`pipeline/soon.py`, `radar/v3/<issue>/soon.bin`) holds every 5-minute step from 0 to 330 minutes (the radar and precipitation frames to 120, the change to the NBM after) and the fitted chance of each hour H+1 to H+5 at every covered cell (T3 for H+1, T3b for H+2 to H+5, from the NBM file the change used); 6 s, about 16 MB; the steps to 90 minutes are byte for byte the earlier file, and 12,000 pixel hours equal the research code. 5b: the Worker puts the radar part into the timeline (`radarPart` in `worker/timeline.js`): a wet hour shows its state at the tested wet-hour rate, a dry hour its fitted chance, the current hour the fit of RESEARCH 47, the rest of today the T10 fit (rule 4), amounts by rule 5 (scaled, RESEARCH 48; snow by the same ratio). 5c: the page reads the timeline only (the browser's own reading of the radar removed: `precipNow`, the strip's and the map card's radar reads); the map's precipitation layer draws our states (radar echo where our estimate is dry is no longer drawn), and from 125 minutes to the end of the fifth whole hour after the issue (where the place's states end) it draws the change's wet area in the kind and level of the store hour at each point: the store job writes one image per hour on the store's own 2.5 km grid (`store/<version>/map/`, kind and level by the place's rules), the page looks up the cell the Worker reads at each point (decided by the owner 2026-12-21, after 4 km map pixels gave a different level than the place's own cell at 3 places), and those frames are not moved along the motion; a "Radar" layer shows the radar and the model hours alone. 5d: gates in the workflows: the radar job checks every step and hour chance at the 2,425 stations against the published frames and `pipeline/radarref.py` (the research code's own fit) and the timeline's checks (`worker/radarcheck.mjs`) before anything is uploaded; the store job checks the map images against the store as the Worker reads it at the 386 check places and 3,000 sampled points (`worker/regionalcheck.mjs`). Test build 2026-12-21 (store 19:49Z, four areas, 1,147 MB, 934 s here; radar run 19:58Z): the store's check 386 places, none different; the map images 2,100 points with a store value (23,100 point hours) and the 2,425 stations (26,499), none different; the radar part 2,425 stations (162,475 steps, 12,125 hours) and 303 check places in the radar area (20,301 steps), none different, every timeline passing, and the 1,611 wet steps from 125 minutes at the stations equal to the map's kind and level there; a planted wrong value in a map image and in a radar frame were each caught. Not done: the model hours after the radar part on the map (step 6).
**Step 6 built and checked here 2026-12-21 (plan approved by the owner 2026-12-21; live 2026-12-22, store 202612220141 the first built by it). Changed the same day by the owner (`docs/AUDIT3.md`): the map no longer draws the store's 50% hours, nor step 5c's change to the NBM (it ends at the 50% area); after the radar forecast to 2 hours it shows the radar handed over to the HRRR to about 6.5 hours (RESEARCH sections 4 and 11), as before step 5c (`pipeline/longrange.py MODEL_HOURS` on), until the chance is drawn shaded and tested; the Radar layer button of step 5c is removed; the cloud cover, the snow maps and the alerts below stay.** **The hours H+2 to H+5 follow the blend (2026-12-22, RESEARCH 49, the owner's decision):** `pipeline/soon.py` writes each hour's chance from the blend's frames bounding the hour (the strongest reflectivity at and within about 9, 26 and 53 km) and the NBM 1-hour chance (research/t3c.py "blend + NBM"), the steps end at 120 minutes, and the radar job no longer makes the change to the NBM (`pipeline/nowcast.py TRANSITION_FRAMES`). Held out, better than what was live and than the NBM at every hour; a wet H+2 hour shows the same chance (at its verified rate it scored no better than live). The gate (`worker/radarcheck.mjs`) now also checks that every hour shown equals the reference; on the old Worker code that check fails (2,547 differences), and a planted change in the radar job's coefficients fails the hour comparison (92 differences). The map draws the store after the radar part to 48 hours (rule 3, as changed by the owner the same day: read smoothly between the store's cells and moved along the motion between hours, which the store job writes, `store/<V>/flow/`); the Radar layer shows the observed scans only; the nowcast no longer makes the HRRR frames (`pipeline/longrange.py MODEL_HOURS`) or the satellite extrapolation (`pipeline/satellite.py CLOUD_FORECAST`); the cloud forecast after the newest image is the store's cloud cover, read smoothly. The cloud check of T5 runs in the store job (`pipeline/cloudcheck.py`, reported, never failing: the cover against the satellite's opacity over a 44 km disc, gaps of 70 points or more flagged); first run here, scan 20:06Z against the 20Z cover at 2,192 points: mean difference -4.1, mean absolute 14.3 points, 13 flagged (Illinois to Ohio, cover near 0 under satellite cloud; possibly snow on the ground read as cloud). The snow maps' next 24, 48 and 72 hours are the store's hourly snowfall (`store/<V>/snow.bin`, the stored values) over the hours from the radar issue's hour, with the issue's hour and the 5 after it changed by the radar part at each cell as the Worker changes them at a place (`pipeline/snowmap.py next_compute`); the NDFD snowfall is no longer read. The snow job writes them only when `worker/snowcheck.mjs` passes. Alerts are drawn only while in effect at the time shown, with light fills except on the Clouds layer (the owner, 2026-12-21: the fills hid the precipitation drawn over them). Checks here (store 202612212031, radar 20:18:36Z): the store's check (303 places) and the map images (2,100 points, 117,600 point hours, chance, kind, level and cover) none different; the radar part at 2,425 stations, every timeline passing, the 1,886 wet steps of the change equal to the map's kind and level, and the 103,587 model hours to 48 hours on the same side of 50% as the place with the same cover; the snow maps at 2,409 stations: 4,944 totals where the map's cell reads the station's radar cell, none different (within 0.0005 in), and 2,283 where it reads a neighboring radar cell (up to about 1.3 km away), of which 111 differ (median 0.01 in, at most 0.2 in; reported); planted errors (a map byte, a cover byte, 0.001 in on a snow total, a changed radar-part coefficient) were each caught, and with the last the snow job kept the previous maps. Sizes per store version: chance and kind 5.7 MB, cover 23.5 MB, motion 5.3 MB, snowfall 13.0 MB; the snow job 28 s, its check 25 s. The About page and README describe the changes (step 9 items brought forward). Not done: the page test (step 8).

**Step 7, 2026-12-22: not done; the owner kept the Week view as designed.** A section with every period's NWS text was built, pushed and taken off the same day (the owner: a wall of text; the Week view was already designed as wanted). The Week view is back exactly as before: the selected day's NWS periods, labeled as the NWS's, beside our summary and numbers (`docs/CONSISTENCY.md` row 10, accepted). Do not change it without the owner.
**Next: T10, then T4 to T8, and T3 refitted for the 3-hour edge**; read the RESEARCH sections listed below for the test
at hand.

**The current step, exactly.** Step 1 has three parts, done in this order, each finished before the next:

1a. **T1, the cost of the store as designed.** The store is a set of parts, each with its own version in the manifest (10.5, section 4).
Measure each part at the rate its own source updates, not a whole store rebuilt at once:
- the parts and their rates: the radar part (precipitation now to 3 hours, every 5 minutes; decision D), the hourly part
  (our correction and type, every hour), the days 1 to 3 part (four times a day), the NBM part (to day 7, four times a day: the runs with
  1-hour chances, RESEARCH 25);
- for each part: bytes written per version (place tiles and map images separately; the map images only for the fields the map draws, at
  the map's resolutions), compose time on a 4-core runner, and GitHub Actions minutes and dispatches per day in total;
- for the Worker: CPU per request (reading one tile from each part and building the timeline; 10.10 measured the build at 1 to 9 ms warm in
  Node), and requests per day and the cache hit rate. Workers analytics cannot be read from a session (only the R2 API path is reachable),
  so write these two as "not measured here" and name where the owner reads them (Cloudflare dashboard, Workers and Pages, the
  `weatherwatcher-api` Worker, Metrics). Do not stop to ask; finish the rest.
- What each existing part writes today is in the bucket: the workflows list it with `aws s3 ls --endpoint-url "$R2" s3://ww-data/...`
  (repository secrets), and a session whose environment notes list the Cloudflare R2 API path can list object sizes through it. The
  new parts (the NBM fields beyond the chance, the composed map images) are measured by building one version.
- T1 passes if, for every part and in total (corrected 2026-12-18: standard runners on a public repository have no minute cap, so a
  minutes test could not fail):
  - **run time against the interval:** each part's compose finishes well inside its own update interval (the radar part's is about 5
    minutes, the tight one);
  - **jobs at once:** the most jobs running at the same time stays well under GitHub's cap for the account (20 on the Free plan, 40 on
    Pro), and the new compose jobs fit beside the nowcast without delaying it;
  - **dispatches:** the daily total of `workflow_dispatch` calls, made with the Worker's token, stays far below the token's limit of 5,000
    API requests an hour;
  - **the Worker:** CPU per page view within the owner's Workers plan (30 million CPU ms a month included, 10.10);
  - **GitHub's terms:** not a number; the write-up names the remaining risk of a job feeding a live site around the clock
    (`docs/AUDIT.md` section 5, finding 4). If it fails, the
  fallback is section 5's (a coarser grid after 48 hours; fewer fields in the map images), not a new design. Any other change to the
  design is proposed to the owner in chat first and written into this file only after approval.
- Write the result as a new RESEARCH section (the next number after the last one), with the scripts in `research/`, and mark T1 done in
  section 5's table. Heavy runs (downloads, size measurements) go to a subagent or a background job that returns only the numbers, so
  their output does not fill the session's context.
- Already measured on 2026-12-18 and usable as a check (the write-up was reverted because it priced the wrong thing, not because the
  numbers were wrong): the GitHub Actions record of the 24 hours before 08:00 UTC that day had 343 runs (nowcast 293 dispatches, about
  4.5 minutes and 1,365 runner minutes; hourly correction 28 runs, 221 minutes; the rest 41 minutes); one NBM run (00 UTC, CONUS 2.5 km,
  1597 x 2345 points), 15 fields, hourly to 48 hours and 3-hourly to 168 (88 steps): 1.56 GB of GRIB by byte range, 2 minutes with 8
  threads, 8.7 GB peak memory; stored one byte per value in display units (amount two bytes), 16 x 16-point tiles came to 575 MB
  (median 35 KB per tile), and inflating one tile with `DecompressionStream` in Node took about 2 ms.

1b. **The manifest (10.5).** *Done 2026-12-18, above.* Before it, each part has its own pointer, read separately by the Worker with its own cache time, so one page
view can mix versions: `corr/latest.json` (hourly correction, 60 s), `type/latest.json` (hourly type, 60 s), `corr/days/latest.json` (days
1 to 3, 300 s), `pop/latest.json` (NBM chances, 300 s), `radar/soon/latest.json` (radar part, 30 s), and the radar `meta.json`, which is
still read from the GitHub `data` branch through `/v1/meta.json`. The NWS grid is fetched per request (cached 5 minutes). The timeline is
built per request (`timelinePart` in `worker/index.js`) and cached only as the last good one per place. Build: one manifest file in R2
naming the version of every part, written by each publish (a part that is late keeps its previous version), read once per page view; the
Worker and the map use only the versions it names; the timeline records them (`versions()` in `worker/timeline.js` already lists them per
source).

1c. **The 10.4 checks that are not yet built.** *Done 2026-12-18, above.* `check()` in `worker/timeline.js` already covers: one-hour steps, numbers finite, no hour
above the high or below the low and the curve reaching both, the period chance not below its highest hour, the day amount equal to the sum
of its hours, words and icons matching the numbers, and "now" matching a fresh station report. Missing from 10.4 and to be added: the type
word matching the type chances in the day and night words as well as the hours; "ending at" equal to the first dry step (once the radar
part is in the timeline, step 5; write the check now and test it on synthetic input); and "the map field at a sample of places equals the
timeline there" (a check run by the publishing job on a fixed list of places, comparing the map image value with the place tile). Each new
check gets a test in `worker/timeline.test.mjs` that shows it catches the fault it is for. Done ahead of 1a (2026-12-18, `docs/AUDIT2.md` A1, A2, A7): gust above wind,
thunder at most the chance of precipitation, and the nights' amount and words checks. Still to do in 1c: the three named above.

**RESEARCH sections each later test needs** (read only these): T2: 9, 13, 13a, 13c, 13g, 13h, 24; T3: 17, 25; T4: 17, 20; T5: 12;
T6: 23; T7: 26 and `docs/DESIGN.md` "Snow maps"; T8: 42; T9: 1, 4, 11, 17; T10: 25. Step 1 needs none. The rules for dates and the
ship rule are in `CLAUDE.md`.

**Open points the owner has not decided, and when to raise them.** Not needed for step 1; raise each in chat before the step named:
1. Which grid defines "the value at a place" for precipitation. The map draws 1 km radar zoomed in, the learned estimate and `/v1/soon`
   are on the 4.4 km working grid, the NBM is 2.5 km. Rule 1 says the radar steps equal the map frame at the place, but not at which
   resolution. Raise before step 3.
2. Rule 1 with 10.8 makes the map's precipitation layer draw our states (the learned estimate and its forecast), with the raw radar as a
   layer the visitor chooses. That is a visible change to the default map. Raise before step 6.
3. "Coming up" mentions gusts from 35 mph; the owner was asked whether 30 is better and has not answered (HANDOFF, "Parked"). Not part
   of this plan.

**How to work (rules from `CLAUDE.md` and from this redesign's history).**
- One step (or one test) per session. At the end, update this section: what was done, the new current step, and anything learned.
- Before building, say in chat what the step will change; wait for the owner's go-ahead before changing a workflow, the Worker or the
  site. Docs and research scripts need no go-ahead.
- Never present a part of this design as a new proposal; check this file first. Never write a design change here without approval.
- A known break of any rule is raised at once with its fix, never documented as a stopgap.
- Commit as the owner: `git -c user.name="$(git log -1 --format=%an)" -c user.email="$(git log -1 --format=%ae)" commit`, with the
  trailers the session gives. Push to main and to the session's branch only after `git fetch origin main` and checking main is an
  ancestor of HEAD. A push to main deploys the site and the Worker.
- Keep scratch files out of the repository (a stop hook requires committing whatever is uncommitted).

This is not a new design. `docs/SYSTEM.md` Part 10 (accepted 2026-12-13) already requires one timeline per place as the only source of
what the page shows (10.1), moves everywhere at once (10.2), checks that stop a build (10.4), one version per page load through a manifest
(10.5), storage that serves both the map and the place (10.6), blended seams (10.7) and a closed list of allowed disagreements (10.8). The
build stopped short of it: the radar's 5-minute part, the browser's own "now" decisions and the map layers stayed outside the timeline as
documented stopgaps (`docs/CONSISTENCY.md` lists the 15 resulting mismatches). This document keeps 10.1 to 10.8 unchanged and adds what
Part 10 lacked: how the store is built, which source fills each part, how chances and pictures relate, what happens when a test fails, and
the order of work.

## 1. The store

For every quantity the page or the map shows, the pipeline keeps one gridded field from now to day 7, one value per cell and time:
temperature, dew point, wind speed, gust and direction, cloud cover, chance of precipitation, the chances of rain, snow and ice, amount,
snow amount, thunder, visibility and fog. A compose job (GitHub Actions) rebuilds the affected part of the store whenever a source updates
and writes it under a new manifest version (10.5). The map draws the store's fields (10.6: one image per field and time); the Worker reads
the place's cell from the same version (10.6: tiles by place). A source never reaches a display except through the store.

Observations are not forecasts and stay observations: the station report is "now" for temperature, wind, humidity, pressure and
visibility, and the radar is "now" for precipitation. The Worker puts both into the timeline (10.7: the field around a fresh report is
blended toward it). Where the radar covers the place, the words for precipitation now come from the radar's state, and the station's
reported weather is shown only for what the radar cannot see (fog, mist, haze, smoke, and thunder, which also comes from lightning data); without radar coverage the station report decides.
The browser decides nothing: `precipNow()` and every other override in `site/app.js` go away.

## 2. Which source fills each part (each subject to its test in section 5)

Lower 48:

| Time | Precipitation | Temperature, dew point, wind | Cloud cover | Rain, snow, ice |
|---|---|---|---|---|
| Now | radar and the learned estimate | station report, else the field | NBM (T5) | ours (RESEARCH 30) |
| 5 minutes to 3 hours | the radar forecast's 5-minute steps (section 3; to 3 hours by decision D) | our hourly correction | NBM (T5) | ours |
| 3 to 10 hours | NBM chance and amount | our hourly correction to 12 hours | NBM | ours |
| 10 hours to day 3 | NBM | our day 1 to 3 forecast | NBM | NWS grid's weather, else the NBM's (T6) |
| Days 4 to 7 | NBM | NBM | NBM | NWS grid's weather, else the NBM's (T6) |

Alaska, Hawaii and Puerto Rico (as of 2026-12-26, `docs/HANDOFF.md`): each has its own radar part, its correction by stations and days 1 to 3; no type model of ours. The NBM fills the rest on its own grids
(the station report stays "now"). Our products extend there only after their own tests on those areas.

The NBM replaces the NWS forecast grid (api.weather.gov) as the source of numbers, so an hour's chance and amount come from one model run.
The NWS stays for what 10.8 allows: alerts, and the forecast office's text in its own labeled place.

**Decided (A), 2026-12-18 (section 8).** On 2026-12-13 the owner decided that the day's high and low follow the NWS periods; that stays.
For days 4 to 7, past our day 1 to 3 forecast, the stated highs and lows come from whichever source is more accurate on held-out dates
(T2).

Every handover in the table is blended over a period, never switched in one step (10.7), with one exception accepted by the owner:
the map's change from the radar's states to the 50% area at 3 hours (section 3 rule 3a, decision D). Blended: the radar's amount to the NBM's at 3 hours, the
correction to the day 1 to 3 forecast at 12 hours, the day 1 to 3 forecast to the NBM at day 3, our type to the after-hour-10 type (the NWS grid's, else the NBM's; T6) at 10 hours.

## 3. Chances, states and pictures: how they relate

The page shows two kinds of values, and the rule between them is exact:

- **States** (what is happening or will happen at a time): "now", every 5-minute step to 3 hours, and the map's frames. A state is yes or
  no, with a type and an intensity.
- **Chances** (the probability that something happens in an hour, a day or a night): the hours after the radar part, the days and nights.

Rules:
1. **The radar part is states.** Each 5-minute step at the place is wet or dry, with its type and intensity, exactly as the map frame at
   the place shows it (the same learned estimate and threshold). The headline, the strip, the "Now" column, the precipitation tile and
   Coming up read these steps. After 120 minutes (the change to the NBM) a step's type and intensity are those of the store hour at the
   place (kind by the type's shares; light, moderate or heavy by the hour's amount, at least 0.01 in, or 0.1 in of snow), and the map draws
   each point in the kind and level of the store cell the Worker reads there (step 5c).
2. **An hour inside the radar part is shown by its states.** If any of its steps at the place is wet, the hour shows the state ("Rain",
   with its type, intensity and minutes) and no chance. The step at "now" shows its state ("Rain now"), but it does not set the day to 100%:
   when it is drawn wet, 78% of those rests of the day measured 0.01 in or more (RESEARCH 37), and 100% scored worse than the NBM day chance
   alone; "wet now" is an input of the day's fitted chance (rule 4; decided by the owner 2026-12-20). A forecast
   step's chance for the day (rule 4) and for the checks is how often a forecast wet
   step at that lead turns out wet at the place (T9; to 5 hours, RESEARCH 36), not 100%: a marginal step at 100 minutes is less certain than one now. If all its
   steps are dry, the hour shows the calibrated chance of precipitation starting in it (T3), which covers new precipitation the radar cannot
   see. The hour that crosses the 3-hour edge combines its covered steps and the rest by a rule fitted and tested in T3 (not by assuming
   the two parts independent).
   The strip shows 90 minutes and the radar part covers 3 hours; the strip is a view of the first 90 minutes of the same steps.
3. **After the radar part the map draws a 50% chance or more** (decided by the owner, 2026-12-18). A future map frame draws precipitation
   where the hour's chance at the cell is 50% or more, with intensity from the amount; the legend says "50% chance or more". The hour at the
   place shows its chance as a number, so the map shows precipitation at the place exactly when the hour shows 50% or more. The words stay
   the NWS terms used everywhere (the normal practice of the NWS and of weather sites: 30 to 50% "chance", 60 to 70% "likely", 80% or
   more stated plainly); the match between map and hour is on the number, not the word. An hour under 50% with a dry map is consistent by
   definition. Changed by the owner 2026-12-21 (step 6, after seeing the map drawn cell by cell and blended in place): the map is read
   smoothly between the store's cells and frames between two hours move the two hours along the motion between them, as the model hours
   did before ("weather is not in pixel blocks"). The 50% line is drawn halfway between the cells' classes of 45% and 50%, so at each
   hour's start every cell center shows exactly its own answer; within about one cell (2.5 km) of an edge, and in the frames between
   hours, the map can differ from the place. This replaces the earlier text: "frames between two hours blend the two hours' chance values
   in place, without moving them along the motion ... so no in-between frame draws precipitation at a place where neither hour reaches 50%".
   Built in step 6 (plan approved by the owner 2026-12-21): the map runs to 48 hours, drawn in each hour's kind and level; the motion
   between hours is the store job's (optical flow of the chance; none where the NBM has only its 6-hour chance, whose 6 hours are one
   area). The Radar layer shows the observed scans only (no forecast), and the HRRR frames are no longer made. The cloud forecast after
   the newest satellite image is the store's cloud cover (T5), read smoothly at the same cells and hours. The snow maps' next 24, 48 and
   72 hours are the store's hourly snowfall with the radar part, summed as the places' hours are.
3a. **The radar part runs to 3 hours** (decision D, 2026-12-19). The radar forecast's 5-minute steps go on to 180 minutes as states,
   drawn and read exactly as rule 1 says; rules 2 and 4 count each wet step at its lead's verified rate (T9, RESEARCH 35: about two thirds
   at the start, about half at 3 hours). Tested in T9: carried past 2 hours the radar beats the NBM for the hour after (stations) and on
   the grid at 150 minutes, and it joins the 2-hour steps without a jump; a fade into the 50% area or a 50% area built from the carried
   radar did not (RESEARCH 35, 35a). After 180 minutes the map draws the 50% area (rule 3); a calibrated chance reaches 50% over about half
   the area where precipitation falls, so the drawn area changes in one frame at 3 hours: the one exception to 10.7, accepted by the owner (section 8, decision D).
   Extended in step 5 (plan approved by the owner 2026-12-21): the states run to the end of the fifth whole hour after the issue (the
   fitted chances of RESEARCH 36 to H+5; after 120 minutes the steps are the change to the NBM, rule 1), so that one-frame change falls
   there.
4. **Days and nights are chances**, computed from the hours (10.3), with each wet radar hour counted at its measured rate and each dry one at its fitted chance (rule 2). The rest of today is the fit of
   RESEARCH 37 (T10, passed 2026-12-20): the NBM day chance, the radar hours combined, wet now, wet in the rest of the current hour and the
   share of the day the radar hours cover; never below an hour inside it. (The fallback, the larger of the NBM day chance and the radar
   hours' combined chance, did not beat the NBM day chance and is not used.)
5. **Amounts follow states and chances.** A wet radar step carries its amount (from the radar rate, T4), at least 0.01 in for a wet hour,
   so "Rain" never shows 0.00 in. An hour of the radar part drawn dry carries the NBM amount scaled to its shown chance (the NBM amount times its chance over the NBM's, where
   the NBM's is 1% or more; RESEARCH 48, decided by the owner 2026-12-21), and its snowfall by the same ratio, which keeps the NBM's
   snow-to-liquid ratio (decided by the owner 2026-12-21; the stations report no hourly snowfall to test it on). An hour after the radar part carries the NBM amount. Every hour's amount of 0.01 in or more is shown, and
   a day's amount is the sum of its hours (10.4), so no day shows an amount its hours do not. An amount shows at any chance: the expected amount, as the NWS publishes it, so a 12% hour
   can show 0.02 in. Snow: a wet snow hour carries at least 0.1 in, every hour's snow of 0.1 in or more is shown, and a day's snow is the
   sum of its hours.

Decided (B), 2026-12-18: the map's future frames draw a 50% chance or more (rule 3).

## 4. Versions and caching

- Every publish writes the manifest (10.5): the version of the radar part, each store part and the alerts. The page reads it once, the map
  and the Worker both use those versions, and the timeline names the versions it was built from. A page view never mixes two builds.
- The Worker caches a timeline by place and manifest version. The radar part changes every 5 minutes, so the timeline is rebuilt at most
  once per place per radar run; T1 measures the cost.

## 5. Tests, and what happens when one fails

No source changes without passing the ship rule. Each test has a consistent fallback, so a failed test never leaves two sources in one
display.

| # | Question | Fallback if it fails |
|---|---|---|
| T1 | Premise: store size per version, compose time, Worker CPU and cache hits per request, GitHub Actions minutes and dispatches per day. **Done 2026-12-18 (RESEARCH 31):** the hourly, days 1 to 3 and NBM parts pass; the radar part fails run time against its 5 minutes as the nowcast job is built today (265 s median), which the fallback does not address; raised with the owner (`docs/AUDIT2.md` C1) | Coarser grid after 48 hours; fewer quantities in the map images (the place tiles keep all) |
| T2 | NBM against the NWS grid for amount, cloud cover, wind and temperature, days 1 to 7, and the daily highs and lows of days 4 to 7, held out. **Done 2026-12-18 (RESEARCH 33):** days 4 to 7 the NBM is better for temperature, dew point, wind, cloud cover and the highs and lows (decision A: the NBM); days 1 to 3 as RESEARCH 13a; the amount does not fail (MAE better, equal at 0.10 in and above; the NWS grid has no amount past about 66 h) | Decided 2026-12-18: chance and amount stay together on the NBM (the NBM chance passed RESEARCH 25; the NWS amount cannot be paired with it). A failed amount is reported, not mixed |
| T3 | Calibrated chance of precipitation starting in a dry radar hour, against the NBM 1-hour chance (scored with the record of published radar forecasts). With the radar part to 3 hours (decision D) the fit is refitted and retested for the hours to 3 hours and the 3-hour edge before step 5 ships (the T9 runs hold the steps to 180 minutes). **Done 2026-12-19 (RESEARCH 34):** passes in covered hours (25% lower Brier score) and in the crossing hour at every covered share (12%), on the live pipeline rerun at past times (the live record is one week long); the radar picture adds 3% over a recalibrated NBM chance | The NBM 1-hour chance for dry radar hours; rule 2 for wet hours is unchanged |
| T4 | Amount from the radar rate in wet radar steps, against the NBM amount (gauges) | The NBM amount spread over the hour's wet steps, at least 0.01 in for a wet hour |
| T5 | Cloud cover now and to 2 hours: the satellite's cloud probability converted to cover (the conversion fitted on development dates), and its forecast, against the NBM | The NBM from now on; the satellite stays the observation "now". **Done 2026-12-20 (RESEARCH 39): fails, also "now"; decided by the owner 2026-12-20: the NBM's cover from now on, "now" included** |
| T6 | NBM rain, snow and ice after hour 10 against the NWS grid's weather | The NWS grid's weather as the type source after hour 10, for map and timeline alike. **Done 2026-12-20 (RESEARCH 40): fails; the fallback applies, and where the NWS grid names no type the NBM's is used (owner, 2026-12-20)** |
| T7 | NBM snowfall against NDFD snowfall (the snow maps' source today), held out | The snow maps and the timeline both take NDFD snowfall. **Done 2026-12-20 (RESEARCH 41): about equal; decided by the owner 2026-12-20: the NBM's snowfall for maps and timeline, days 1 to 7** |
| T8 | NBM thunder, visibility and fog against the NWS grid | The NWS grid for those quantities, for every display. **Done 2026-12-20 (RESEARCH 42): the NBM passes for thunder (days 1 to 7) and for fog to about hour 78, where its visibility ends; decided by the owner 2026-12-20: no fog word past there** |
| T9 | How often a forecast wet radar step verifies, by lead (the record of published radar forecasts); the radar part carried 2 to 3 hours against the NBM (ship rule), and the handover's jumps in drawn area. **Done 2026-12-19 (RESEARCH 35):** a wet step verifies 65 to 69% now, about 55% at 2 hours and 50% at 3 (the rates replace "certain"); the carried radar beats the NBM for the hour after the radar part and on the grid at 150 minutes; neither handover tested is smooth (A replaces the drawn area at 2 hours, the linear fade B changes more in total): decision (D) in section 8 | A wet step counts at the lowest verified rate of its lead band; the handover ends at 2 hours |
| T10 | The day chance with radar hours (rule 4) against RESEARCH 25's NBM-only day chance, held out | The larger of the NBM day chance and the radar hours' combined chance |

## 6. Display rules carried over from 10.8

- NWS alerts: unaltered and labeled. An alert may disagree with our forecast.
- NWS forecast text: only in its own labeled place, never next to our numbers. The Week view today shows it under our day words
  (`docs/CONSISTENCY.md` row 10); it moves to its own labeled section.
- The raw radar: a layer the visitor chooses, labeled as the radar's reflectivity and its own type.
- A future wind layer draws the store's wind field (our correction), not the HRRR's raw wind.

## 7. Order of work

Each step is finished and tested before the next one starts; nothing is left half moved (10.2).

1. T1, then the manifest (10.5) and the 10.4 checks that already exist on paper, including "the map field equals the timeline".
2. T2, T3, T9 and T10 (the design depends on them), then T4 to T8.
3. The store and the compose job, filled from today's sources; the timeline built from it must give today's page, checked place by place.
4. The sources in the store switched as their tests pass, with their fallbacks where they fail.
5. The radar part into the timeline (section 3); every browser override removed.
6. The map draws the store: the model hours (rule 3), the cloud forecast, the snow maps; the cloud check of T5 (section 0: the NBM's cover against the satellite over the visible sky, large gaps flagged).
7. The Week view's NWS text into its own section.
8. A page test (Playwright): the page rendered for recorded inputs at many places, every display read back, any disagreement fails the
   deploy.
9. Docs and the About page, true to what was built; `docs/CONSISTENCY.md` closed row by row.

## 8. Decisions for the owner

- (A) Decided 2026-12-18: days 4 to 7 highs and lows (past our day 1 to 3 forecast) come from whichever source is more accurate on
  held-out dates, tested in T2 (the NBM beat the official forecast for hourly temperature on days 1 to 3, RESEARCH 13; days 4 to 7 and
  the highs and lows themselves are untested). Tested 2026-12-18 (RESEARCH 33): the NBM is more accurate for days 4 to 7 highs and lows, so they come
  from the NBM.
- (B) Decided 2026-12-18: 50% chance or more on the map (section 3, rule 3).
- (T2 fallback) Decided 2026-12-18: chance and amount stay together on the NBM.
- (D) Decided 2026-12-19: the radar part runs to 3 hours as states (section 3 rule 3a), after T9 (RESEARCH 35, 35a): ending it at 2
  hours replaced the drawn area in one frame, a fade (B) changed more in total, and a 50% area built from the carried radar (option 1)
  still replaced 81% in one frame and drew no better; the radar carried as states joined smoothly and drew best. Consequences: T3's fit is
  redone for the 3-hour edge; the nowcast job makes 12 more frames per run, measured against the C1 run-time target before it is built;
  the map's change from states to the 50% area happens at 3 hours in one frame. **Decided 2026-12-19: the owner accepts that one-frame
  change as a named exception to 10.7** ("every handover is blended, never switched in one step"), since no blend tested keeps the drawn
  area steady. It is the only exception: every other handover stays blended.
  Also for the owner: "now" counted as certain (rule 2) verifies 65 to 69% against station reports.
- (C) Decided 2026-12-18: leave them until the redesign replaces them (step 5). The mismatches live on the page now (`docs/CONSISTENCY.md` rows 1 to 4): leave them until step 5 replaces them, or hide the
  conflicting values in the meantime (itself a stopgap, so only with approval).

## Audit of revision 1 (2026-12-18), and where each finding is handled

1. Revision 1 restated Part 10 and dropped parts of it: this revision builds on 10.1 to 10.8 (preamble).
2. No answer to version skew: section 4 (the 10.5 manifest).
3. The 50% map rule conflicted with the 5-minute radar steps: section 3 rules 1 and 2 (radar hours shown as states).
4. Chances against pictures undefined: section 3 (states and chances, rule 3).
5. No fallback for a failed test: section 5.
6. A reversed owner decision not named: decision (A).
7. Missing tests (snowfall, thunder, visibility, fog): T7 and T8.
8. Alaska, Hawaii and Puerto Rico not covered: section 2 (built since, 2026-12-26).
9. Handovers not stated as blended: section 2, last paragraph; the 90-minute strip against the 2-hour radar part: section 3 rule 2.
10. The wind layer: section 6.
11. The Week view's NWS text next to our numbers (10.8): section 6 and step 7.
12. Caching of a timeline that changes every 5 minutes: section 4 and T1.

## Audit of revision 2 (2026-12-18), and where each finding is handled

1. A 50% threshold called "likely" broke the timeline's NWS words (50% is "chance"): rule 3 matches on the number at 50%, as the owner
   decided, and keeps the NWS words, the normal practice.
2. One wet radar step counted as 100% for the day: rules 2 and 4 use the verified rate by lead (T9).
3. The T2 fallback undid the tested NBM chance: the owner decided chance and amount stay together on the NBM (section 5).
4. The jump at 2 hours between radar states and the 50% area: rule 3a, tested in T9.
5. The station's reported weather against the radar's state: section 1.
6. A day amount from hidden hour amounts: rule 5 (every amount of 0.01 in or more is shown; the day is their sum).
7. "Rain" with 0.00 in: rule 5 and T4 (at least 0.01 in for a wet hour).
8. The satellite's cloud probability is not cloud cover: T5 (failed; the NBM's cover from now on, "now" included).
9. The crossing hour assumed independence: rule 2 (fitted and tested in T3).
10. Actions minutes and dispatches: T1.

## Audit of revision 3 (2026-12-18), and where each finding is handled

1. "Rain now" next to a day chance under 100%: first handled by counting "now" as certain (rule 2); replaced 2026-12-20 by the owner's
   decision after RESEARCH 37 (100% verified 78% and scored worse): "now" is a state of the moment, the day chance is the chance of 0.01 in
   or more in the rest of the day, two quantities, each with one value.
2. In-between map frames moved along the motion could draw rain where neither hour reaches 50%: rule 3 (blend in place, then draw);
   reversed by the owner 2026-12-21: the frames move along the motion and are read smoothly, and the map can differ from the place
   between hours and within about one cell of an edge (rule 3).
3. Carrying the radar part from 2 to 3 hours is new forecasting: rule 3a and T9 (against the NBM; else the handover ends at 2 hours).
4. The day chance with radar hours is an untested combination: rule 4 and T10.
5. An amount at a low chance: rule 5 (the expected amount, at any chance, as the NWS publishes it).
6. Snow amounts had no rules: rule 5.
7. Thunder now was lost: section 1 (station report and lightning data).
