# The change from the radar part to the NBM on the map: candidate design

Status: design for the owner's review (2026-12-19). Nothing here is built or tested yet. Results so far are in `docs/RESEARCH.md`
sections 35 to 35d; decision D is in `docs/REDESIGN.md` section 8.

## 1. The problem

The map plays frames every 5 minutes. To about 2.5 hours the radar part (the learned estimate carried along the radar's motion) is the
better map; from about 4.5 hours the NBM's chance is (RESEARCH 35b). The two disagree about where the precipitation is, so any change from
one to the other changes the drawn area. What we know:

| Way of changing | Largest change between frames | Accuracy, 3 to 4.5 h | Source |
|---|---|---|---|
| Switch at 3 hours (decision D as recorded) | 109% | the baseline | 35c |
| Fade (radar part out, 50% area in) | 10 to 22% per frame, area dips | no better than the switch | 35 |
| Mix, unmatched | 9% | better, but the area thins | 35b, 35c |
| Mix matched to the larger-weight source (P1) | 36% at 4 h | slightly better than P2 to 4 h | 35c |
| **Mix matched to weighted quantiles (P2)** | **9%** | **better than the switch at every lead** | 35c |
| Range with "keep the last state" (H) | 14% (typical 4.1%) | better than the switch; 0.000 to 0.039 below P2 | 35d |

Inside the radar part the map changes about 4 to 5% per frame, and that is the target: a visitor should not be able to see where the
change happens. The aim of this work is the smoothest change that is still accurate enough (section 3), not the most accurate map:
P2 is the most accurate rule found so far and serves as the reference for "accurate enough".

**Why H failed** (the lessons for this design):
- a pixel kept showing precipitation only because it showed it a frame before, so the map drifted away from both forecasts;
- the range narrowed to the NBM at the end, and the pixels it had held all changed together (the 14% jump);
- nothing in the rule spread the changes evenly over the frames, which is the thing to minimize.

## 2. Rules every candidate must keep (hard constraints)

1. **Seamless ends.** At 2.5 hours and before, the map is the radar part exactly; at 5 hours and after, it is the NBM's 50% area exactly.
2. **On track (the owner's anchors).** At fixed anchor times inside the change the map equals the best single estimate (P2, or the best
   estimate found by the search). Between anchors the map may differ from it only inside a range, so it can never drift far. With anchors,
   a held state cannot build up for long and be released at once (H's failure).
3. **One value per place and time** (`docs/CONSISTENCY.md`, `docs/SYSTEM.md` 10.7). A candidate must give a value at every pixel and
   frame, not only a picture: the map draws where the value is 0.5 or more, and the hour shown at a place is read from the same frames,
   by the existing rule that the hour shows 50% or more exactly when a frame in it is drawn at the place (REDESIGN section 3 rules 2 and
   3). A rule that only decides wet or dry, with no value behind it, cannot give the hour a number and is ruled out.
4. **Computed at issue time** from the run's own data, inside the run-time budget (radar job median at most 150 s, max at most 240 s:
   about 30 s of the 150 s are left today).
5. **No tuning on the held-out dates.** Every setting is chosen on the development dates (the 8th and 22nd); the 15th is used once, for
   the winner.

## 3. What "best" means (decided before any scoring)

The range exists to buy a smoother change with a little accuracy, so accuracy is a pass mark and smoothness is the ranking.

**Accurate enough** (both, at every lead from 2.5 to 5 hours):
1. **Better than the switch at 3 hours** (decision D as recorded): on the development dates for the search, and on the held-out dates for
   the winner with 95% intervals over dates that exclude zero.
2. **Within the tolerance of the best estimate (P2).** The tolerance is the difference the data could not tell apart: how much worse the
   neighboring weights (0.25 either side of the chosen weight) were than the chosen weight on the development dates in RESEARCH 35b.
   The candidate's mean shortfall from P2 on the development dates may not exceed it:

   | Lead | Chosen weight | FSS 33 km tolerance | Station CSI tolerance |
   |---|---|---|---|
   | 3 h | 0.75 | 0.013 | 0.007 |
   | 3.5 h | 0.75 | 0.009 | 0.008 |
   | 4 h | 0.5 | 0.011 | 0.015 |
   | 4.5 h | 0.25 | 0.003 | 0.003 |

   At 2.5 hours and before and at 5 hours and after, the map is fixed (section 2 rule 1). Also reported, not ranked: FSS at 120 km, CSI,
   POD, FAR and bias against the MRMS precipitation flag, and the **hour** each frame set implies (a station's hour shown wet against
   0.01 in measured, T3's truth), because a rule that moves rain sweeps it over more places within an hour.

**Then the smoothest**, in this order, among the rules that are accurate enough:
1. **The smallest largest change between frames**, over all runs (the 95th percentile of runs as well as the total).
2. **No flicker:** a pixel should change at most once in any 60 minutes. Counted as the share of pixels that change twice or more.
3. **The smallest typical change between frames**, and an area that moves steadily from the radar part's to the NBM's.

By this measure the quick range rule of RESEARCH 35d was accurate enough at 4.5 hours and too far below P2 at 3 to 4 hours (0.014 to
0.039), and it was not smoother where it matters: its largest change was 14% against P2's 9%.

## 4. The candidate families

Each family is a different idea; each has a few settings. The search runs all of them, alone and in sensible combinations.

**A. Anchors and in-between frames** (the owner's idea). Anchors every K minutes (K = 15, 30, 45, 60, or at the hour boundaries so the
hour readout is simple) are the best estimate exactly. The frames between two anchors are made by:
- A1, *value interpolation*: the value field is interpolated in time between the two anchors, then drawn at 0.5. Each pixel then crosses
  0.5 at its own time inside the interval, which spreads the changes out. Cheap; gives a value (rule 3).
- A2, *motion between anchors*: optical flow from one anchor to the next (DIS on the regional grid, as `pair` motion in RESEARCH section
  10), both anchors moved part of the way and blended, as the page already does between frames. A rain band then slides to its new place
  instead of fading out in one place and in at another. What only one anchor has (new or ending rain) still fades.
- A3, *scheduled changes*: the pixels that differ between two anchors change one by one, ordered so that the edge of the area moves
  (by distance from the edge, or by the time the interpolated value crosses 0.5), with an equal number in each frame. This minimizes the
  largest change by construction. The value behind it is the interpolated value nudged within the range so that it crosses 0.5 at the
  scheduled time (rule 3).

**B. The range** (the owner's idea, done properly). At each pixel and frame a range of values the data cannot tell apart, and inside it the
smoothest path in time, pinned at the anchors (rule 2). Definitions of the range: weights within 0.125 or 0.25 of the ramp (RESEARCH 35b
found weights 0.25 apart indistinguishable); the value within 0.05 or 0.10 of P2; or anywhere between the radar part and the NBM. Ways to
pick the path: the best estimate smoothed in time (a moving window of 15, 30 or 60 minutes) and then clipped into the range; or A3's
schedule restricted to the range. Unlike H, nothing is kept from a frame before unless the range allows it at that frame and the next
anchor agrees.

**C. Smoothing in time alone.** The best estimate's values smoothed over 15 to 60 minutes, with the ends kept (rule 1). The simple
version of B without a range, to show how much the range itself adds.

**D. Better weights.** The ramp from RESEARCH 35b is one weight for the whole map. Variants: a smoother ramp shape (an S-curve rather than
straight lines); a weight per pixel by how far the two sources agree there (where they agree nothing needs to change; where they
disagree the radar part may be trusted longer or shorter); a weight by the radar part's value (strong echoes are carried better than
weak ones). These change accuracy more than smoothness and are scored first on accuracy.

**E. Move the NBM toward the radar first** (the cause, not the drawing). Most of the change at the handover is the same rain in two
places. RESEARCH section 4 measured the HRRR's position error against the radar at issue time and moved the model's later hours by that
offset, shrinking it over a few hours; it helped at every lead. The same for the NBM: optical flow from the NBM's first hour to the radar
part's area at issue time, applied to the NBM's later hours with a decay of 1, 2, 3 or 6 hours. If the two sources then agree more, every
family above has less to hide. This changes the NBM's own hours too, so it must also be scored on the hours after 5 hours (it must not
make them worse) and kept consistent with the hourly chances shown (rule 3).

**Ruled out on paper** (already tested, or breaking a rule above): a switch at any single time (the jump); the fade (the area dips and
it is no more accurate); matching to the larger-weight source (a step where the weight crosses one half); keeping the last state
without anchors (T9e); any rule with no value behind the picture (rule 3).

## 5. How the search runs

1. **Inputs stored once**: for each run, the radar part's value and the NBM chance every 5 minutes from 2 to 5.5 hours, the MRMS flag at
   the scoring times and the station reports (`research/t9f.py`). Development and held-out runs are stored apart; the held-out files are
   read only by the final check.
2. **Screen**: about 20 development runs (about 12 minutes to store), every family and setting, alone and combined: A (4 anchor spacings
   x 3 ways) x B (5 ranges x 2 paths, or none) x D (3 weight rules) x E (4 decays or none) is about 1,500 combinations, plus C. Each is a
   few seconds per run from the stored fields, except the motion in A2 and E (about a second per frame pair; computed once per run and
   reused). A candidate is dropped as soon as it is clearly outside the accuracy pass mark of section 3.
3. **Narrow**: the best 5 to 10 on all 168 development runs, with the intervals of section 3.
4. **Check**: the one winner on the 84 held-out runs, against P2 and against the switch. It ships only if it beats the switch with
   intervals that exclude zero, stays within section 3's tolerance of P2, and is smoother than P2 (its largest change between frames).

## 6. What I expect, and what to try first

Expectations, to be checked by the search, not assumed:
- **E first.** If the NBM is moved toward the radar, the two sources overlap more and the change is smaller whatever the drawing. It
  is also the only family that can make the forecast itself better, not only the look.
- **A2 next** (motion between anchors at 30 minutes, with A1 for what only one anchor has). It turns most of the change into movement,
  which the eye reads as weather rather than as a seam.
- **A3 or B for the last few percent.** They spread what remains evenly over the frames; with anchors they cannot drift.
- P2 is likely to stay the most accurate drawing; the gain of this work is in how the change looks, and E is the
  only part likely to add accuracy.

## 7. Open points for the owner

- The hour readout during the change (rule 3) is the same for every candidate; it needs T3 refitted for the new edge, as already planned.
- The radar part carried to 5 hours costs about 24 more frames per run than carrying it to 3 hours; the run-time check (RESEARCH 31)
  comes before any pipeline change.
- Whether anchors at whole hours (simplest for the hour readout) are required, or any spacing may be chosen by the search.
