# Consistency audit (2026-12-18)

The rule: nothing on the page contradicts anything else on the page. This audit lists every place where two parts of the page state the
same quantity for the same place and time from different sources, so they can disagree. It was started after a page in Richland, WA said
"Light rain for at least the next 90 minutes" while the 11 PM hour, entirely inside those 90 minutes, said 12%.

**Status 2026-12-21.** Step 5 of `docs/REDESIGN.md` (built and checked on the working branch, not yet live) removes the causes of rows 1 to 7
and 14: the radar part is in the timeline, the page reads only the timeline, and the map draws the same states, with the type and
level of the store cell the timeline reads at each point. Step 6 (live 2026-12-22 00:35Z) drew the store's 50% hours to 48 hours, and step 5c (live 2026-12-21) the change to the NBM from 2 to
5 hours, which ends at the NBM's 50% area. The owner took both off on 2026-12-22 (`docs/AUDIT3.md`): the map is back to the radar
forecast to 2 hours, then the radar handed over to the HRRR (RESEARCH sections 4 and 11) to about 6.5 hours. Since the same day the place's hours H+2 to H+5 take their chance from the blend's own frames (RESEARCH 49:
the strongest reflectivity of the frames bounding the hour at and near the place, with the NBM chance; better than what was live and than
the NBM on held-out dates), so the hour follows the map. **Row 11 remains for the map's last hour or so**: H+5 is read from the blend only
when it ends within 330 minutes of the issue (the reach of the stored test data), and the hour after it (to the map's end at about 6.5
hours) reads the NBM. The cloud cover to 48 hours and the snow maps of step 6 stay.

## The cause is the design

The timeline (`worker/timeline.js`, SYSTEM.md Part 10) was meant to be the one source of every number, word and icon. It is not:

1. **The browser still decides "now" itself.** `precipNow()` in `site/app.js` reads the radar strip (`/v1/soon`) and the station report and
   overrides the timeline for the current words, the precipitation tile, the "Now" column and the headline. The timeline never learns of it,
   so everything the timeline says about the same hours can disagree.
2. **Different quantities in one hour come from different sources.** Inside the timeline, an hour's chance is the NBM's, its amount the NWS
   grid's 6-hour amount spread evenly, its type ours (first 10 hours) or the NWS grid's, its cloud cover the NWS grid's. They are not made
   to agree with each other.
3. **The map layers are separate products.** The radar loop, its model hours, the cloud layer and the snow maps are built from their own
   sources and never read by the timeline, so the map at a place can disagree with the forecast for that place.

## Every mismatch found

| # | What the page shows | Source | Contradicted by | Source | Can they disagree? |
|---|---|---|---|---|---|
| 1 | Headline "rain for at least the next 90 minutes", 90-minute bars | radar (`/v1/soon`) | the chance of the hours inside those 90 minutes (12% at 11 PM) | NBM 1-hour chance | Yes: seen 2026-12-18 |
| 2 | Precipitation tile "Rain now ... for at least the next 90 min" | radar | "rest of today: 14% chance" in the same tile | NBM, day chance | Yes: seen |
| 3 | "Rain now" | radar | "Coming up: A 30% chance of rain tonight", "Tonight: Chance of Rain" | timeline `next`, night word (NBM) | Yes: seen |
| 4 | "Now" column label "Rain" with drops | radar (`d.pn`) | the "Now" column's icon (partly cloudy) | timeline hour icon | Yes: seen |
| 5 | Current words ("Light Rain") | radar or station | the timeline's current-hour word | NWS grid weather | Yes; the page overrides, the timeline still holds the other |
| 6 | Intensity now (Light, Moderate, Heavy) | radar dBZ | the hour's amount and rate symbol | NWS 6-hour amount spread | Yes |
| 7 | Rain end time "ending in about N min" | radar | the timeline's spell end in "Coming up" ("ending around ...") | timeline hours (NBM chance) | Yes. Since 2026-12-26 on `/radar-test/` it follows the steps (REDESIGN section 3 rule 1; `comingUp` and its check `checkFollows` in `worker/timeline.js`); the other pages still have it |
| 8 | Hour chance | NBM | the hour's amount (drops) and the day's amount | NWS QPF, spread evenly over 6 hours | Yes: a low chance with an amount, or a high chance with none |
| 9 | Hour type, first 10 hours | ours (`ptype`) | the hour type after that, and the NWS words for the day | NWS grid weather | Yes, at the handover |
| 10 | Day and night words in the Week view | timeline | the NWS written forecast quoted beside them (kept by the owner 2026-12-22, REDESIGN step 7) | NWS forecast office text | Yes (the text is labeled as the NWS's) |
| 11 | Radar map, the last hour or so before its end at about 6.5 hours (H+2 to H+5 follow it since 2026-12-22, RESEARCH 49) | The finished field (RESEARCH 51) | the hours' chance at the place | NBM | No longer: since 2026-12-25 H+2 to H+5 are made from the map's own chance (RESEARCH 57). Before that they were a separate fit, and on 2026-12-25 the two drifted apart and the map stood still for an hour. The hour after H+5 is still the NBM's (2026-12-24: 3 runs of one December morning, about 1,200 stations: of the places drawn half solid or more in the last hours, none had a chance under 10% and 1.3% under 20%; nothing was missing where the chance was 60% or more). Not checked in summer; the gate (`pipeline/fieldcheck.py`) skips these hours |
| 12 | Cloud layer forecast | satellite images moved along their motion | the hours' cloud cover and sky words | NWS grid sky cover | Yes (closed: on land the forecast hours draw the store's cover, the hours' own; over water, where there is no hourly forecast, our own since 2026-12-25) |
| 13 | Snow map, next 24/48/72 h, and ski area amounts | NDFD file (`snowmap.py`) | the hours' and days' snow amounts | NWS grid via api.weather.gov | Usually close (same NDFD), but different issues and timing |
| 14 | Map card words (double click) | timeline now word, replaced by sky words where radar is dry | the radar at the spot shown under the card | radar | Partly fixed: dry case only; wet radar with a dry timeline is not handled |
| 15 | Wind now | station report | the hours after it | our correction, then NWS | Expected: an observation, then a forecast; not a contradiction |

Not mismatches (one source each, or observations only): humidity, dew point, pressure, visibility now (station); sunrise and sunset
(computed); the Almanac and climate (station records); alerts (NWS, merged with the grid's hazards in one list); the type on the map and
in the hours for the first 2 hours (one call since 2026-12-18, RESEARCH 30).

## What the design must be

One rule, enforced in one place: **for each quantity, place and time there is exactly one value, and every display reads it.**

- **One field per quantity.** For precipitation (chance, type, amount, start and end), cloud cover and snow, the pipeline builds one
  gridded field over time, from now to day 7: the radar and the learned estimate for the first 2 hours, then the models, with tested
  handovers. Sources update on different schedules; each update rebuilds the field, so the field is always internally consistent.
- **The map draws the field, and the Worker reads the same field at the place.** The radar loop's colors, the model hours and the cloud
  layer are drawings of these fields, not separate products, so the map at a place and the forecast for that place cannot differ. (This
  is how the type already works for the first 10 hours since today.)
- **The timeline holds "now" and the 5-minute steps.** The radar part goes into the timeline: its 5-minute steps for 2 hours, and the
  hours they cover take their chance, type, amount and timing from them. The browser decides nothing; `precipNow()` and every other
  override go away, and each display (headline, tile, strip, "Now" column, Coming up, Week) reads the timeline.
- **Within an hour, the values are made from each other.** The chance, the amount and the words of an hour come from one model, or are
  checked against each other by the timeline's checks (a 12% hour cannot carry the headline's rain; a dry hour cannot carry an amount).
- **The checks run on every build and on the page.** The timeline's checks (10.4) extend to the 5-minute part, and a check fails the build
  when two displays would disagree.
- **Quoted NWS text stays quoted.** It is the forecast office's own words, labeled as such; where it disagrees with ours, that is a
  difference between two forecasters, shown as one, not a contradiction inside ours.

What needs testing before it ships (ship rule): a calibrated chance from the radar for the hours it covers (scored against station reports
from the record of published radar forecasts), and a chance and amount from one source for the hours after (NBM chance with NBM amount
instead of the NWS amount spread evenly).
