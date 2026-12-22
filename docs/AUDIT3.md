# Audit of the redesign, from the planning of step 1 to now (2026-12-22)

Asked by the owner after step 6 went live and step 7 was pushed and taken off. Sources: the owner's messages in this session (from
2026-12-18 15:53 on), the git history of `docs/REDESIGN.md` (the plan was written by an earlier session, 2026-12-18 06:59 to 08:39), every
commit on main since then, and `docs/RESEARCH.md`. Nothing in the code was changed for this audit.


**Corrected 2026-12-22, after the owner asked for the plan to be traced from the start (`docs/PLAN.md`).** This audit began at the
redesign of 2026-12-18 and was wrong on three points:
1. The 50% rule was not only in the map after 5 hours. The A3 50 transition from 2 to 5 hours (step 5c) was designed to end at the NBM's
   50% area (`docs/TRANSITION.md` rule 1), so it carried the cutoff too. The owner took that off as well; the map is back to the radar
   forecast to 2 hours, then the blend of RESEARCH section 4 to 6 hours.
2. The Radar button was not unasked: the raw radar as a layer is in `SYSTEM.md` Part 5 and 10.8, accepted by the owner on 2026-12-13. It
   was removed by the owner's decision because, as built, it only repeated the observed scans.
3. The plan was lost before the redesign's steps: its first revision replaced the accepted design's learned, continuous blend of all
   sources (SYSTEM 4.1) with a switch to the NBM at 2 hours, and its recommended decision B (50%) contradicted the accepted
   probability-weighted map (SYSTEM Part 5). `docs/PLAN.md` traces every step.

## 1. What the redesign was for, in the owner's words

- 2026-12-18 16:08: "find things that break the rules like information not matching that I'm showing users. I'm looking for the best site
  I can make with those rules in mind. cost efficiency are important as well".
- 2026-12-19 01:22: "No user should ever see conflicting information from us."
- 2026-12-21 03:11: "treat weather like a gray area and use that to our advantage", not "digital 1's and 0's".
- 2026-12-21 22:01: smoothing and morphing were tuned on purpose; "weather is not in pixel blocks".
- 2026-12-22 03:17: "I'm not redesigning how the site looks. that was never a part of it. it was about ensuring that all the information
  we say is consistent (no conflicting info) and that we are being efficient."

None of these statements is written in `docs/REDESIGN.md` or `CLAUDE.md`. The plan says what to build, not what the owner wants it for, so
a session that has lost the conversation (after compression) follows the plan's wording and loses the intent.

## 2. How the plan was made

The earlier session wrote REDESIGN revisions 1 to 4 in under two hours on 2026-12-18, with three audits of its own text. It put four
decisions to the owner:

- (A) Days 4 to 7 highs and lows from the NBM or the NWS: decided by test (T2); the NBM won. Sound.
- (B) What the map draws after the radar part: "50% or more" or "the chance as shading". The plan recommended 50% "because it keeps the
  map a radar-like picture and makes the relation to the hours exact". The owner took the recommendation. At that time nothing had been
  measured about how much a 50% area draws.
- (C) Leave the known mismatches until step 5 replaces them: decided, sound.
- (D) Added later (2026-12-19): the radar part to 3 hours, then the blend to 5 hours. Decided by tests; sound.

The plan also carried, from SYSTEM.md 10.8, display rules that change the page's look without being decisions for the owner: "the raw
radar: a layer the visitor chooses" and "NWS forecast text: it moves to its own labeled section". These were treated as part of the plan
and built in steps 5c and 7.

## 3. Step by step

| Step | What it did | Tested? | Matches the intent? | Visible change |
|---|---|---|---|---|
| AUDIT2 A1, A2, A7 (12-18) | Gust kept above the wind, thunder within the chance, nights' checks | Checks | Yes (consistency) | Small. A1's "same factor" gust rule made a 346 mph gust on 12-21 (stopped a store run); changed to "same amount" 12-22 |
| 1a, C1 (12-18) | Radar job faster (only the radar on its path, threads) | Measured | Yes (efficiency) | None |
| 1b (12-18) | Manifest: every display reads one version | Checks | Yes (consistency) | None |
| 1c (12-18) | Remaining 10.4 checks | Checks | Yes | None |
| T2 (12-18) | NBM against the official grid, days 1 to 7 | Held out: NBM better or equal for temperature, dew point, wind, cloud cover, amount | Yes | None by itself |
| T3, T9, T10, A3 50 (12-19 to 12-20) | The radar part to 3 hours, the blend to the NBM by 5 hours, fitted chances | Held out, passes; the blend beats the old live map by a wide margin at 3 to 4.5 hours (FSS about 0.61 against 0.35; RESEARCH 35e) | Yes | Map from 2 to 5 hours (step 5c) |
| T4 to T8 (12-20) | Amount, cloud cover, type, snowfall, thunder and fog | Held out; T4, T6, T7 fail or tie, their fallbacks or the owner's choice applied | Yes | None by itself |
| 3 (12-20) | The store, built from today's sources, checked place by place | Gate | Yes (one source for every display) | None |
| 4a to 4c (12-21) | The store's numbers from the NBM (tested in T2); type as shares (owner, "gray") | Gate; T2, T6 shares | Yes | None intended |
| 5a, 5b (12-21) | The timeline reads the radar part | Gate, tests | Yes | Wording and chances follow the tested rules |
| 5c (12-21) | Every display reads the timeline; the map draws the blend 2 to 5 hours; **a new "Radar" layer button** | Gates | The blend yes; **the Radar button no** (from 10.8 wording, not asked for; it shows only the observed scans, which the Precipitation layer already shows) | **Yes: a fourth map button** |
| 6 (12-21) | After 5 hours the map draws the NBM hour's **50% area** instead of the HRRR's simulated radar; the cloud forecast from the NBM cover instead of the satellite extrapolation; snow maps from the store instead of NDFD; lighter alerts drawn while in effect | Cloud cover: T5 (NBM better). Snowfall: T7 (equal). **The 50% area against the HRRR frames after 5 hours: never compared** | Consistency yes; **the 50% cutoff is the "1's and 0's" the owner rejected on 12-21** | **Yes: much less precipitation drawn after 5 hours; new titles and legend words** |
| 7 (12-22) | NWS forecast text moved to its own section, every period | None needed | **No**: a layout change; taken off, then the Week view restored exactly | Reverted |

## 4. Where it went wrong

1. **The 50% map (decision B) was never revisited with the evidence.** T9 (12-19) measured that a 50% area draws only about half of where
   precipitation falls, at every lead (bias about 0.5). The message of 12-19 06:44 listed "revisit decision B" as the third of three
   options and leaned toward extending the radar part; the owner chose that, which solved the 2-to-3-hour handover but left decision B in
   place for the hours after 5. When step 6 was planned (12-21 20:26) the plan was approved without stating plainly that the map after
   5 hours would draw about half as much precipitation as the weather has, and far less than the HRRR frames it replaced. The one mention
   (12-21 21:58) was a paragraph inside a long message, after the build.
2. **The plan's display rules were built as if the owner had asked for them**: the Radar button (5c) and the NWS text section (7). Both
   change the look; neither was put to the owner as a look change.
3. **Untested, and presented as a step**: whether the 50% area after 5 hours is better or worse than the HRRR frames. The old live map
   over-draws (about 3 times the observed area at 3 to 4.5 hours, RESEARCH 35e); the 50% area under-draws (about half). Neither is right,
   and the choice between them was made by the plan's wording, not by a test.
4. **The owner's intent was not written where every session reads it**, so after compression the plan's wording won.
5. Smaller: the A1 gust rule (a ratio) was not checked for a near-zero wind; the step 6 store upload had no retry; NOAA listings had no
   pause between tries. All three are fixed on main.

## 5. What is and is not worse for forecasting

- **Better than before, by held-out tests**: the hourly numbers at a place (NBM with our corrections beat the official grid, T2), the radar
  forecast and its blend to 5 hours (beats the NBM to about 4 hours and the old live map by a wide margin), the chances of a dry radar hour
  and of the rest of today (T3, T10), the cloud cover (T5).
- **Worse to look at, and untested for accuracy**: the map after 5 hours. It now shows only where an hour's chance reaches 50%, so a storm
  with an 80% chance for the day can draw nothing. This is the change visitors see most.
- **Not useful**: the Radar button.
- The forecast at places did not get worse from the redesign; the map did, after 5 hours.

## 6. Ways forward (for the owner to choose; nothing changed yet)

1. **The map after 5 hours as a gray area**: draw the chance itself (faint at low chances, solid at high), from the same store values the
   hours read. The map and the place then still read one number, and nothing under 50% disappears. A test against the stations decides the
   shading scale (development dates), checked on held-out dates.
2. **Remove the Radar button** (the Precipitation layer already shows the observed scans).
3. **Roll back** the map after 5 hours to the HRRR frames (before step 6, c908590) while 1 is built, keeping the fixes since (upload and
   listing retries, the gust fix, the icons). The store, the radar job and the page go back together.
4. **Write the owner's intent into REDESIGN section 0 and CLAUDE.md**: consistency and efficiency only; no change to the look or layout
   unless the owner asks; weather as a gray area; a plan rule that conflicts with these goes to the owner before anything is built; a
   fix for a live failure goes to main once the owner has said to make it.
