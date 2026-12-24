# The plan, traced from the start (2026-12-22)

Asked by the owner: "go figure out exactly what the plan was. Don't miss a single thing." Sources, in full: `docs/HANDOFF.md` (the
owner's redirections, newest first), `docs/DESIGN.md` (decided 2026-12-03 to 12-09), `docs/SYSTEM.md` (the clean-slate design of
2026-12-12, Part 10 accepted by the owner 2026-12-13), the git history from the first commit (2026-12-03, 375 commits), every revision
of `docs/REDESIGN.md`, `docs/TRANSITION.md`, `docs/AUDIT2.md`, `docs/CONSISTENCY.md`, `docs/RESEARCH.md` sections 4, 11, 12 and 35, and this
session's transcript from 2026-12-18 15:53 (every owner message and every proposal put to the owner). The planning session of
2026-12-18 06:59 to 08:39 left no transcript here; its work is read from its commits.

## 1. What the owner wants (in the owner's words, by date)

| Date | Words | Source |
|---|---|---|
| 12-03 | "The best weather site there is, with no half measures." | HANDOFF, "Read this first" |
| 12-04 | Answer the rest of today, tomorrow and the week; "better predictions from ideas not yet combined, not a particular platform." | HANDOFF |
| 12-12 | A clean-slate design of the whole system after light snow over the Mountain West was missing from the map and page. | HANDOFF, SYSTEM.md |
| 12-13 | Part 10 consistency rules accepted. | SYSTEM.md Part 10 |
| 12-18 16:08 | "Find things that break the rules like information not matching that I'm showing users. I'm looking for the best site I can make with those rules in mind. Cost efficiency are important as well and I prefer out of the box thinking." | transcript |
| 12-19 01:22 | "No user should ever see conflicting information from us." | transcript |
| 12-19 07:10 | "Maybe there is a mixed accuracy result we can use to morph from 3 to 5 hrs." | transcript |
| 12-19 17:36, 19:17 | The range: "slowly morph from one to another in a way that looks good as long as our data stays within the error range"; "the reason we are allowing a range is not to be more accurate, but to provide a smoother visual transition while still being accurate enough." | transcript |
| 12-20 05:55 | "We already have all the tests we need ... the way you are getting there is the exact opposite [of efficient]." | transcript |
| 12-21 03:11 | "Treat weather like a gray area and use that to our advantage", not "digital 1's and 0's". | transcript |
| 12-21 21:09 | "It's hard for me to make decisions on the grid design since I don't know if I even like it yet." | transcript |
| 12-21 22:01 | Smoothing and morphing were tuned on purpose; "weather is not in pixel blocks." | transcript |
| 12-22 03:17 | "I'm not redesigning how the site looks. That was never a part of it. It was about ensuring that all the information we say is consistent (no conflicting info) and that we are being efficient." | transcript |
| 12-22 | "The 50% is the shittiest thing we've ever done. It just makes it look like it doesn't rain in the US." "When we actually came up with the blend, 50% was not a thought." | transcript |

## 2. The plan as it was built up, in order

**2026-12-03, `DESIGN.md`.** Principles: observations first; say how much to trust a forecast ("a forecast likely to be wrong should
look different"); a component ships only if it beats the baseline on held-out data. The map design (owner): the whole US first,
detail grows with zoom, forecast frames smooth at 4.4 km.

**2026-12-04, RESEARCH section 4, the blend.** The radar extrapolation handed over to the HRRR, with the HRRR first moved to where the
radar shows the rain now ("model displacement") and its values matched to the radar's distribution now; the radar's weight
exp(-L / 3 h); the result probability-matched to the member with the larger weight, so storms do not wash out. Held out, to 12 hours: as
good as the radar at 1 to 2 hours, better than both from 3 hours, never worse than the model. Its caveat: the area bias stays high (1.3 at
30 dBZ) and "a bias target near 1 ... should be decided by how the forecast is displayed (probabilities rather than a yes/no area)".
`DESIGN.md` then lists as ours: "Rain location, 3 to 12 hours (as chance of rain in an area, not exact cells): radar plus HRRR,
hand-over with position correction", and as improvement step 3: "probabilities and conformal ranges instead of yes/no output". **There is
no 50% anywhere in this plan.**

**2026-12-09, RESEARCH 11 and 12.** The blend on the map at whole hours to 6 hours, frozen settings, moved along the motion between
frames (the map the owner was proud of). Clouds: the satellite image moved along the cloud motion to 6 hours; a hand-over to the HRRR's
simulated satellite scored much worse and stayed off.

**2026-12-12, `SYSTEM.md` Parts 1 to 9 (clean slate).**
- One weather state: every field with its uncertainty; precipitation as a probability; "there is no weather mode".
- The forecast (4.1): one continuous field from now to 14 days, a **learned, calibrated combination** of the sources at each lead (our
  present carried by motion, the HRRR and RRFS corrected for position, the NBM, the official forecast, MOS, ECMWF and AI models), with
  weights learned from verification, "continuous in time ... no visible jump where one source hands over to another", sources that add
  nothing getting weight zero.
- The map (Part 5): "**precipitation drawn as the probability-weighted rate with its type colors**, so light snow appears as light snow
  where the state says it is likely, not only where the radar echo passes a threshold. The radar itself stays available as a layer for
  those who want the raw view."
- Part 8 on the 2 to 6 hour blend: "Replace with 4.1: learned weights by lead; RRFS added; position correction kept as an input where it
  helps." Site layout: "no layout change required by this design".
- Part 9 order: the record, scoring what is live, the precipitation present, type probabilities, the weekly error search, the
  temperature present on RTMA-RU, **the learned blend for precipitation chance 0 to 72 hours**, the same for days 3 to 14, generated words
  and ranges.

**2026-12-13, `SYSTEM.md` Part 10 (accepted by the owner).** One timeline per place is the only source of what the page shows (10.1);
day values defined once (10.3); checks fail the build (10.4); one version per page load (10.5); seams blended, never switched (10.7);
the allowed disagreements (10.8): NWS alerts, NWS text "in a clearly labeled place, never next to our numbers", and the raw radar as a
layer the visitor chooses. 10.9: build the timeline first, then continue Part 9 (the learned blend) inside it.

**2026-12-18 06:59 to 08:39, `REDESIGN.md` revisions 1 to 4 (the planning session).** Written to finish Part 10, in under two hours with
three audits of its own text. Two departures from the accepted design, neither stated as a departure:
1. **The source table** (revision 1): "2 to 10 hours: **NBM chance and amount, handed over from the radar at 2 hours**". The learned
   blend of 4.1 and the position-corrected HRRR (Part 8: "kept") are gone; the radar-to-HRRR blend is dropped from the plan. The reason
   given later (AUDIT2 C1): the HRRR frames are 26 s of the 5-minute job, and the map and the hours would read one source.
2. **Decision B** (revision 1, decided in revision 3): "What the map draws for a future hour. (a) Precipitation where it is most
   likely (chance 50% or more) ... or (b) the chance itself as shading. **Recommended: (a)**, because a radar-like picture is what
   visitors read and the threshold makes the rule exact." This contradicts Part 5's probability-weighted map. Nothing about how much a
   50% area draws had been measured. The owner took the recommendation.

**2026-12-18 to 12-19, this session: T9 and the handover.**
- T9 (12-19 05:39): the radar carried to 3 hours beats the NBM; **"every chance map at 50% halves the drawn area"**.
- 12-19 06:44: the report put three options to the owner; "revisit decision B" was the third, after "extend the radar to 3 hours"
  (recommended). The owner chose 3 hours. B was not raised again as a decision.
- 12-19 07:06 to 10:47: the owner asked why the two maps differ so much at 3 hours and proposed a mixed result to morph from 3 to 5 hours.
  Every map in these tests ended at "the NBM 50% area"; the reports noted "every map draws too little rain area ... a separate problem
  with the 50% rule" but did not say that the end picture itself was the problem.
- 12-19 17:36 to 19:19: the owner's range idea; the candidate design (`TRANSITION.md`) fixed as its rule 1 "**at 5 hours and after,
  it is the NBM's 50% area exactly**". Family E, "move the NBM toward the radar first: the position correction from RESEARCH section 4",
  was the owner's original blend's idea applied to the NBM.
- 12-20: the search chose A3 50 (smoothest within the accuracy tolerance); held out it passed against the switch. The report said it
  draws half to two thirds of the rain area by 4 to 4.5 hours, "a separate problem in the mix itself". The original blend was scored
  beside it as "the live map" and came out far below, with the note that "much of this is its definition of a drawn pixel" (10 dBZ
  reflectivity against the MRMS precipitation flag): not a like-for-like comparison.
- 12-20 05:57: "the page keeps its current loop until the map switches to drawing states. That switch is open point 2, planned for step
  6, so it's your decision when it comes up."

**2026-12-21, steps 5 and 6.**
- Step 5 plan (06:09): "do step 6's precipitation layer (open point 2: the map draws our states, with the raw radar as a layer the
  visitor can choose) in the same release as 5c. I recommend that." Approved ("Approve the plan"). No picture was shown of what the map
  would look like from 2 to 5 hours. 5c then drew A3 50 from 2 to 5 hours, ending at the 50% area, and added the Radar button (10.8).
- Step 6 plan (20:24), choice 1: "The map draws precipitation where the chance is 50% or more ... I recommend 48 hours." Approved ("I'm
  good with that. go ahead"). After the first recordings the owner said it was hard to decide without knowing whether they liked it.
  The one plain statement that the 50% map draws less than the HRRR frames (21:58) came after the build, inside a long message.

**2026-12-22.** Step 7 (the NWS text in its own section, from 10.8) was built, pushed and reverted. The 50% map after 5 hours, the Radar
button and then the 2-to-5-hour A3 50 drawing were taken off by the owner; the map is the radar forecast to 2 hours, then the blend of
section 4 to 6 hours, as from 2026-12-09 to 2026-12-21.

## 3. Where the plan was lost

1. **The learned, continuous blend of all sources (SYSTEM 4.1) became a fixed switch to the NBM at 2 hours** in the redesign's first
   revision. Everything after (decision D, the crossover, A3 50) was work to smooth a switch the accepted design never had.
2. **The probability-weighted map (SYSTEM Part 5) became a 50% cutoff** (decision B), recommended without a measurement, against the
   design the owner had accepted and against DESIGN.md's "probabilities ... instead of yes/no output".
3. **When T9 measured the cost of 50%** (half the rain area), it was offered as the last of three options instead of being brought back
   as "the decision you made is undercut by this result".
4. **The transition the owner asked for** (morph the radar picture into the model's picture over 3 to 5 hours) was built with the 50%
   picture as its fixed end, so it inherited the cutoff.
5. **The original blend was set aside on an unequal comparison** and on run time, not on a like-for-like test.
6. **Look changes were approved as plan items, not as looks**: drawing states from 2 to 5 hours, the 48-hour 50% map, the Radar button,
   the NWS text section. No picture came before the approval.
7. **The owner's intent was never written into the plan**, so after the session's context was compressed the plan's wording won.

## 4. Every planned item and its state now

| Item | Planned in | State |
|---|---|---|
| One timeline per place; page reads only it | SYSTEM 10.1, REDESIGN steps 3 to 5 | **Built, live** |
| Manifest, one version per page load | 10.5, step 1b | **Built, live** |
| Checks fail the build | 10.4, step 1c, gates | **Built, live** (store, regional, radar, map, snow gates) |
| NBM as the backbone for numbers (tested T2) | REDESIGN | **Built, live** |
| Our hourly and day 1 to 3 corrections | DESIGN, RESEARCH 5 to 9, 13 | **Live** (before the redesign) |
| The radar part in the timeline, fitted chances (T3, T9, T10) | REDESIGN step 5 | **Built, live**; since 2026-12-22 its steps end at 2 hours and the hours H+2 to H+5 read the blend the map draws (RESEARCH 49) |
| The precipitation present (learned) | SYSTEM 3.2, Part 9 step 3 | **Live** (RESEARCH 20) |
| Type probabilities | Part 9 step 4 | **Live** to 10 hours (RESEARCH 23); type shares after (4c) |
| The record of published forecasts | Part 9 step 1 | **Live** |
| Map: radar to 2 h, then the section 4 blend to 6 h | DESIGN, RESEARCH 4 and 11 | **Live again** (2026-12-22), with the ramp at 2 hours (RESEARCH 50) and one playback rate |
| Map: probability-weighted rate (gray area) | SYSTEM Part 5 | **Not built** (50% built instead, removed) |
| Learned blend of all sources, 0 to 72 h, continuous weights | SYSTEM 4.1, Part 9 step 7 | **Not built** (replaced by the NBM switch, then A3 50) |
| RRFS / REFS as sources | SYSTEM 4.1 | **Not built** (recorded for scoring only) |
| Temperature present on RTMA-RU (15 min) | Part 9 step 6 | **Not built** |
| Weekly error search (gap log) | SYSTEM 6.3, Part 9 step 5 | **Not built** |
| Ranges (quantiles) shown | SYSTEM Part 2 and 5, DESIGN | **Not built** |
| Days 3 to 14 blend with ECMWF, AI ensembles | Part 9 step 8 | **Not built** |
| Raw radar as a layer | SYSTEM Part 5, 10.8 | Built in 5c, removed 2026-12-22 by the owner |
| NWS text in its own labeled place | 10.8, REDESIGN step 7 | Built and reverted; the owner keeps the Week view as designed (row 10 accepted) |
| Cloud cover forecast from the NBM (T5) to 48 h | REDESIGN step 6 | **Live**; the owner finds it static for 6 hours, then fast (to revisit) |
| Snow maps from the store (T7) | REDESIGN step 6 | **Live** |
| Page test (Playwright) | REDESIGN step 8 | **Not built** |
| Docs and About true to what is built | REDESIGN step 9 | In progress |
| Efficiency: radar job off the critical path, threads (C1) | AUDIT2 | **Built** |
| Efficiency: radar run per new MRMS scan (C2) | AUDIT2 | **Not built** |
| Efficiency: station and alert files by the Worker's cron (C4; fixes A5, A8) | AUDIT2 | **Not built** (needs an R2 binding, owner step) |
| Efficiency: Worker caches keyed by grid cell (C5) | AUDIT2 | **Not built** |
| Efficiency: one file per radar run (C6) | AUDIT2 | **Not built** |
| Efficiency: store map files no longer drawn (chance, motion, about 11 MB an hour) | this audit | **Removed** 2026-12-23: 99 files, 12.7 MB an hour; a full run here passed both checks, 655 s |
| Map's last hour (H+5 for issues before :35, and the hour after it) reads the NBM, not the blend | RESEARCH 49 | **Solved**, checked 2026-12-24: it still reads the NBM, and the map agrees with it (CONSISTENCY row 11) |
| Rain outside the HRRR area disappears at 2 hours (about 7% of the drawn area) | RESEARCH 50 | **Open** |
| Radar gate on GitHub checks the hours shown (needs timelines; runs locally only) | this session | **Open** |
| Retire `site/preview/` (a second public copy of the site) | AUDIT2 | **Done** 2026-12-23 |
| Owner decisions pending: A4 (day chance windows), A6 (one "high" label) | AUDIT2 | **Not decided** |

## 5. What follows for the map (for the owner to decide)

The accepted design (SYSTEM 4.1 and Part 5) and the owner's words agree: one continuous forecast blended from all sources with weights
that change smoothly by lead, drawn as a gray area (probability-weighted rate), with no cutoff and no visible handover. The section 4
blend (radar into the position-corrected HRRR, probability-matched) is the tested piece of that already live. The NBM enters as one more
source of the blend (as 4.1 says), not as a picture the map switches to. Consistency then comes from the hours reading the same blended
field the map draws, not from the map adopting the hours' 50% line.
