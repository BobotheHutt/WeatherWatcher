# Handoff

**The snow maps' job and the storage's patience (2026-12-30; live by the owner's word).** RESEARCH 93. The check of the snow maps reads the pieces it needs, not 1 GB; sources outside have a time in all; old files are deleted 16 at a time. The hourly, days 1 to 3 and store jobs have the storage's patience too (`.github/actions/steady`), and it now covers `manifest.py`, which it had passed by in every job.
**The rule "no hour likelier than its 6 hours" (RESEARCH 87) begins 36 hours after the NBM's run (the owner's word).** Before that it lowered snow chances it should not, and the snow check refused one run's maps in three.

**The radar, the moving picture, Hawaii and Puerto Rico fetch a piece once (2027-01-01, by the owner's word).** Each run starts on a new machine and fetched the past hour's scans and the HRRR's and GFS's fields again. `pipeline/kept.py`: each job keeps what it used as one file, `kept/<job>.zip` in our storage, opened before the next run and saved after it (20 minutes for a piece nobody used); whole MRMS files and GRIB messages alone, never a listing or an index; a piece that is not whole is fetched again, and the file of a run that failed is removed. The same runs old and new: every file the same to the byte but for the run's own times, also with the file missing, cut, junk or damaged. From outside: the radar 20 MB a run, not 54; Hawaii 2.2, not 8.3; Puerto Rico 1.3, not 8.2; the picture 4.4, not 6.6: about 13 GB a day less. The measure of 2026-12-30 had missed the radar's scans, fetched by its helper processes. Left: Alaska's runs between and its HRRR (about 5 GB a day; the same way would do).

**The full disks are fetched once (2027-01-01, by the owner's word).** They come every 10 minutes and the two satellite jobs run every 5, so each was fetched twice. The run that fetches one saves it to `sat/disk/` (kept an hour) after its images are out; the next reads it there, NOAA for one that is missing or damaged (`opened` in `satellite.py`). Two runs in a row, old and new: every file the same to the byte; the second takes 16 MB from NOAA, not 66 (Alaska and Hawaii: 8, not 56); about 13 GB a day less. GOES-West's 5-minute sector is still fetched by both jobs, which start together (about 2 GB a day). The hourly run's `areas` step no longer fails in the 20 hours it has nothing to record.

**Alaska's map reads the saved NBM runs first (2026-12-31; live by the owner's word).** `region.py` for Alaska alone: `shelf.First` around its reader; NOAA for the runs between (01 to 05 UTC and so on), for what is missing or damaged, and for a field we do not save (`message`). It fetched the same 57 MB every 5 minutes, 276 times a day; 35 MB of it is now ours, about 9 GB a day less from NOAA. The same scan made old and new, and with our storage off, hanging or cut, and NOAA's copy of the saved runs off: every file the same to the byte (the airports' reports held fixed). With our storage hanging it takes 125 s, not 76; the job has 6 minutes.
What the other jobs still take from outside, measured 2026-12-30: about 85 GB a day, at least 40 of it fetched before: satellite (each full disk twice; fixed 2027-01-01, below), the HRRR in the radar job, GFS for Hawaii and Puerto Rico. Not decided.

**The gatherer, the rest of stage 4: the hourly forecast and the rain chances read what is saved (2026-12-30; live by the owner's word).** `store.py` and `pop.py`, by `shelf.first` as days 1 to 3; the store's `meta.json` has `read` (how many from where). The hourly correction, the type, the maps and their NBM runs of every hour are not gathered and go on reading NOAA themselves: they change too often.
Each source off in turn (our storage dead, NOAA dead, a third of ours missing, a third cut or junk) against the old way: the inputs of all four areas (every NBM field, the NWS grid) and the rain chances the same to the byte in every case. The lower 48 made whole with NOAA dead: made, its checks passed. The first live run, 14:17 UTC: 4,420 pieces from ours, 2 from NOAA (two NWS files not saved yet), 18 minutes. `pipeline/shelf_test.py`.

**Stage 5: the Worker starts what is missing (2026-12-30; live by the owner's word).** `worker/restart.js`, every 5 minutes beside the clock: a correction or type over 1.75 hours old starts `hourly.yml`, the hourly forecast alone over 2.25 `store.yml`, days 1 to 3, the rain chances or the areas' part not there an hour and a half after their time `days13.yml`; the alarm still writes at its own, later limits.
Never while a run of it goes, not within 20 minutes of the last start, at most 4 runs in 2 hours (hourly), 2 in 2 (store), 3 in 4 (days 1 to 3), the clock's own among them, read from GitHub's list; without the list nothing is started. The radar's jobs and the gatherer are started every 5 and 10 minutes as it is. `worker/restart.test.mjs` plays whole days: all well or all slow, nothing extra; a lost start is made good in the same hour; everything failing, 66 runs in a day of which 28 are the clock's.

**The three areas' maps go on to the end of the slider (2026-12-30; live by the owner's word).** They stopped 1 to 2 hours before it. RESEARCH 88, `later_` in pipeline/region.py; the page reads hours 6 to 8 from the map's file. Merged with main as it is now; the older branch `claude/relaxed-galileo-mmyzlf` is in it whole.

**Alaska's later hours are right as they are (2026-12-30).** They use the chance corrected toward snow while their fit was made on the NBM's own; tested, the NBM's own is worse (RESEARCH 92). Not a fault: do not change it.

**The gatherer, stage 4: days 1 to 3 read what is saved (2026-12-30; live by the owner's word).** `days13.py` and `outer.py` (`shelf.first`): a file of ours first, NOAA's for one that is not there or not whole, never the index of one with the messages of the other (ours hold only the messages we use). Which NWS file is the newest NOAA's listing says, for ours can be 12 minutes behind; without it, ours. After 3 failures our storage is left alone. The job writes what it read from where (`read` in corr/days/<id>/meta.json).
Whole jobs, the issue of 2026-12-29 21 UTC, each source off in turn: our storage dead; NOAA dead; a third of our files missing, cut or junk, or their indexes junk; the NWS listing dead: all the same to the byte as the live files, the lower 48 and the areas. Our storage and NOAA both dead: nothing written, the forecast before stays. `pipeline/shelf_test.py` (run by hand). The issue of 2026-12-30 03 UTC made from ours alone: the same to the byte in all four areas, Iowa not asked. The first run on GitHub, 2026-12-30 09:20 UTC: all of it from ours, in 2 minutes.
**The saved MOS was never whole:** the gatherer stopped asking at 97% of the stations, by name, so all of Hawaii's and Puerto Rico's and part of Alaska's were left out (the run of 2026-12-29 12 UTC: 49 of 2,065), and with Iowa dead those two had no days 1 to 3. It now asks to the last, those areas first.

**A day missing from the NWS files for 13 minutes each afternoon (2026-12-29; live by the owner's word).** A store made between 21:33 and 21:46 UTC had no high or low for the day after tomorrow, on most afternoons: it now takes them from the day 4 to 7 file before (`ndfd`, pipeline/store.py; RESEARCH 91).

**The last day is whole, to 6 AM (2026-12-29; live by the owner's word).** The store ended where the NWS temperature file ends (8 PM Pacific, 7 PM in Alaska), so the last day had no night, a wrong low (39 for 32 in Richland) or none (Alaska, Hawaii), and a click on it selected the day before. It now goes to 16 UTC (`day_end`, `last_night` in pipeline/store.py) with the NBM's values, and the Worker leaves out what follows a place's 6 AM (`wholeDays`). RESEARCH 90. The daily scoring keeps the days it had (`recordpop.mjs`).
The first such store, of 2026-12-30 01:15 UTC: made in 18 minutes, checks passed, the last day whole with a low in all four areas.

**No hour likelier than its own 6 hours (2026-12-29; live by the owner's word).** RESEARCH 87, `possible` in worker/timeline.js. Blocks of 6 hours for every hour were tried and refused.

**The day's chance is again its own tested number, and the hours theirs (2026-12-29, the owner's word; live).** For a day the hours were raised to the day, then the day was its highest hour; both were worse and are out (RESEARCH 86, 89). Never change an hour to suit its day. Open: how to show it when a day has rain and none of its hours does; talk it over with the owner first.

**A day is 6 AM to 6 AM everywhere (2026-12-29; live by the owner's word).** The owner had chosen this; the code and SYSTEM 10.3 still said midnight, and a session offered to change the page to match them. `dayOf` (Worker) and `dayAt` (page) are the one rule, `check` fails a forecast that breaks it.

**The gatherer, stage 1 (2026-12-28, the owner's design; live by the owner's word).** One place gathers what the forecast needs, one builds, and the builder knows what to do when a piece is missing. `pipeline/gather.py` (`gather.yml`; the Worker starts it every 10 minutes) saves under `gather/` on R2: the NBM runs of 00, 06, 12 and 18 UTC once (the store downloads each again with every version: 93 GB on 2026-12-27 for 11 GB that were new), Iowa's MOS, the NWS files, the airports' reports; and a list of how old each piece is, with where the radar, satellites and fast models can be had. The list is shown on `/radar-test/` alone. Nothing on the site read any of it then; since 2026-12-30 the forecast jobs do (the entries above).
Checked: 392 files of the run of 2026-12-28 00 UTC hold the same 4,618 fields as NOAA's, 60 of them compared byte for byte; Hawaii and Puerto Rico through `nbm.fetch` the same value for value; on GitHub a run is saved in 75 s and read back whole in 34 s. Iowa answers slowly there (438 to 642 stations in 6.7 minutes), so a run of MOS takes several rounds; each goes on where the last stopped, and it is out about 5 hours before it is needed.
**Stage 2 (2026-12-28; done, and taken out on 2027-01-01 by the owner's word, with `gathercheck.yml`, `gathercheck.py`, its part of `shelf.py` and of `/radar-test/`: the last copy is at 06cf59e. Every comparison since 2026-12-30 was the same; the one of 2026-12-29 22:46 UTC that was not had 1,883 stations' MOS against the site's 1,901, for the gatherer then stopped at 97%):** every 3 hours `gathercheck.yml` (`pipeline/gathercheck.py`, `shelf.py`) makes the newest hourly forecast and days 1 to 3 that the site showed again from what was gathered alone and compares them value by value; results on `/radar-test/`. The store of 07:15 UTC came out the same to the byte in all four areas (1.1 GB), days 1 to 3 of 03 UTC likewise in 1 minute instead of 8 (its pieces collected afterward). Keeping one official file an hour was up to 8.5 F off in the lower 48: every file is kept. Still to be shown: that every piece is there in time (`late` in the reports).
**The first thing the site reads of it (2026-12-28, live by the owner's word): Iowa's MOS**, `shelf.mos`, in `days13.py` and `outer.py`; Iowa is asked for the stations that are missing, for 15 (8) minutes at most. That day the 15 UTC job had waited 40 minutes on Iowa and was cut off (GitHub says "cancelled": no email), and from 19:16 the store had no days 1 to 3 (it takes none over 9 hours old; the alarm's limit is 14: for stage 3). Tried: saved or asked the same; half saved; junk; nothing saved and Iowa dead: a forecast in 72 s, 0.5 F off the full one on average, the plain model 0.8.
**The second (2026-12-28, live by the owner's word): the airports' reports.** `metars.text` asks aviationweather.gov first, for it is the freshest, and after two bad tries takes the gatherer's copy (`metars.ours`; not over an hour old); `corrlib.fetch_obs` stops after two requests without an answer and takes it too. That morning at 09:10 and 12:00 seven tries in a row were bad and the temperatures now and Alaska's map failed. With the service cut off, whole jobs: now 98.8% the same corrections, Alaska, the lower 48's radar with its checks, the hourly correction (98 to 99% the same readings).
**Our own storage's hiccups (2026-12-28, live by the owner's word):** at 21:36 UTC R2 answered "internal error, please try again" to two uploads and the radar and Alaska jobs failed. `pipeline/steady/aws`, put before the real command by the `pyenv` action, makes a read or write that fails for a passing reason again for up to 75 seconds, one clock a job; deletions and real answers (not there, condition not met) as before. The hourly, days 1 to 3 and store jobs do not use that action and do not have it yet.
**Stage 3, the alarm (2026-12-29; live by the owner's word).** `worker/alarm.js`: limits before the site itself gives a part up (days 1 to 3 at 8 hours, was 14, the site drops it at 9; correction and type 2.75, were 4, dropped at 3; the maps 36 minutes); the ages of the gathered pieces (`PIECES`), the gatherer itself, and an hourly forecast made without days 1 to 3, correction or type, for a forecast made anew from old pieces has a new date; each email says what the site does meanwhile. The limits against 298 rounds of 2026-12-28: no email. `watch.yml`: GitHub's own timer tells when the Worker's has stopped. Still by GitHub's emails for failed runs, so an email that something is back is not there yet; from Cloudflare it would be, and would work without GitHub: the owner has to set up Email Service and verify the address first.
The comparison (`gathercheck.py`, taken out since) then made a forecast from the same official files the site had, and tells apart what was saved late: a file is named for a time some minutes before it is put up.
The stages the owner agreed to: 1 gather; 2 a few days side by side, the store built both ways; 3 the alarm looks at the ages of the ingredients (a forecast made from old ones must not count as fresh), emails by a limit for each; 4 one job at a time reads what is saved, rehearsed whole with each source off, days 1 to 3 first, its own download kept for good as the way without the gatherer; 5 the Worker starts what is missing, with a limit. The checks that hold back good maps are a small piece of their own.

**Put back on 2026-12-28 (the owner's word).** The work on failing jobs (a second source for NOAA's files, jobs that end well when something outside is down, our own copy of the code) went live at 04:31 UTC and stopped the lower 48's map twice and the store once, all three by its own faults. The live code is again that of `b1526cb`. The work is commit `2975331`, with its notes (RESEARCH 84 and 85 there). It has six more known faults: Amazon is never asked when it was slow a moment ago and Google says 404; growth.py's list has no second source; junk from every source counts as our own fault; `ours()` stops days13.py without a wind file and ptype.py on an index cut short; store.py still fails when NOAA is down. Nothing of it goes live again before every job has run whole, the store and days 1 to 3 included.

Written so a new session can continue without the earlier conversation. First written 2026-12-03; the updates below are newest first.

**Start here (2026-12-26):** read `CLAUDE.md` ("What the owner wants" first), then `docs/REDESIGN.md` section 0, whose first list
says what is live and what is left. The entries below are a history: where two disagree, the newer one holds. `docs/PLAN.md` traces the plan from the
first commit and `docs/AUDIT3.md` records where the redesign departed from it on 2026-12-18 to 12-22 and what the owner changed back.
Do not read every document first.

**Alaska's map was gone for hours (2026-12-27; fixed, live by the owner's word).** A check made for the lower 48's storms refused its runs, and a map 30 minutes old is taken off the site, with all the area's precipitation. It now has a check of its own, and never goes without a map over it (RESEARCH 80, `radarfield.follows`).
Hawaii (6 hours) and Puerto Rico (3 hours 40) were without theirs the same day by another check, `against`: a fix (RESEARCH 81, `radarfield.alike`) is live by the owner's word. A failing area does not fail the run, so nobody is told.

**The daily scoring (2026-12-27; live by the owner's word; RESEARCH 82).** It had not finished since 2026-12-25: the station reports are now fetched once a day of data (`pipeline/iem.py`). Alaska, Hawaii and Puerto Rico are in it (`worker/recordareas.mjs`, `pipeline/score_areas.py`): first hours 3 days after it goes live, first days and nights after 7, a verdict after 10 scored days.

**The Week view's date of today (2026-12-27; live by the owner's word).** From noon it was tomorrow's, everywhere (12 hours after the hour in progress, `site/app.js`, since 2026-12-25 or before); now the date of the moment.

**Hawaii's days after today (2026-12-27; live by the owner's word).** The NBM's chance is far too low on the wet sides; refitted with how wet the place is (`worker/hawaii-wet.js`, made by `research/daychance/hawaii_map.py`), tested on new days, dry and wet places apart (RESEARCH 79). **It uses the Rainfall Atlas of Hawai‘i, which is for non-commercial use with a prominent credit: before any ads, sponsors, donations or payments on the site, read section 79.**

**Hawaii's hours after hour 5, its rest of today and tonight (2026-12-27; live by the owner's word).** As Puerto Rico's and Alaska's, tested (RESEARCH 78). Its days from tomorrow on are far too low on the wet sides, but one fit for all places made Honolulu, Kona and Kahului far too high: not built; it needs how often it rains at the place, and new test days.
**An average can hide this: score by place, dry and wet apart, before shipping a fit** (`hawaii_days.py places`). In the same change, a slip in Puerto Rico's live fit: from 7 PM on it was used for tomorrow too, which had not been tested and came out too low; now today and tonight alone.

**"Coming up" from 5:00 to 5:00 (2026-12-27; live by the owner's word).** One wet step alone in an hour's last minutes started, rounded up, where its hour ended (K1YT); the check then held back the place's whole forecast for its last good one. It now ends at least 5 minutes after it starts (`comingUp`; every minute and place tested in `timeline.test.mjs`).

**Two things the owner saw in the new areas (2026-12-27; live by the owner's word).** The storm arrows went out at 2 hours: they now stay to the end (RESEARCH 77). The tint over land without a radar map of ours knew only the lower 48's rectangle: Alaska's, Hawaii's and Puerto Rico's are cut out of it too, in both themes (`OVERLAY.around` in `site/app.js`). **Puerto Rico's rain after 2 hours ended in a square edge**, where the NBM's grid ends:
live by the owner's word (2026-12-27), it thins out over the sea and is blurred on past that edge (`Area.offshore`, `Grid.reach`, `ISLANDS` in `pipeline/region.py`, in place of `Grid.within`); the hours' chances on the islands do not change; in the first 2 hours, one moment tried, rain falling or not changed at 7 of 267,750 spots and steps there and "dry" or "possible" at 0.6% (the picture is compressed as a whole). How it looks was judged, not scored: over the sea nothing can be measured.

**The airports' reports, one checked download (2026-12-27; live by the owner's word).** The job "now" failed on 2026-12-26 16:55 and 12-27 03:45 UTC: aviationweather.gov's file came without its line of names (empty, or a page of words; a file cut in half gives another error). The last corrections stayed, so visitors saw nothing. But an empty file would have made the
main map's estimate without any airport and without a word. `pipeline/metars.py` (tests: `metars_test.py`, run by hand) now reads it for `now.py`, `present.py` and `alaska.py`: checked, asked for again for up to 20 seconds, the best copy used, what came written to the log. No good copy: "now" and Alaska fail and the last stays; the main map is made without airports, with a warning.

**Audit of the three areas (2026-12-27, asked for by the owner; live data of about 240 stations). Two faults fixed, live by the owner's word (2026-12-27):** (1) Puerto Rico's map drew stripes of rain to its edges: the NBM covers 40% of it and `Grid.model` repeats its last values beyond; the forecast chance now ends within 25 km past the NBM's grid
(`Grid.within`; the radar's echoes stay). Same moment, before and after: Hawaii and Alaska the same files, no hour changed at any station. (2) Airports: showers in the vicinity, thunder alone and blowing snow counted as rain or snow falling there (18% of such reports in Puerto Rico, 5% at 12 airports of Alaska, 0.3% in Hawaii, 2026); `gauges.falling`. How often it still falls an hour later hardly changes (46 / 42, 75 / 74,
58 / 58%), so the built shares stay; Alaska's weights were fitted with the old reading and are not refitted.
**The day's chance in Puerto Rico and the Virgin Islands** (it could be higher than all its hours together, at 21 of 26 places): today and tonight have our hours in them, tested (RESEARCH 73), live by the owner's word (2026-12-27). Hawaii had the same at a few places (4 of 61): RESEARCH 78.
**The hours after hour 5 in Puerto Rico and the Virgin Islands** are the NBM's refitted to its gauges, starting from where ours end (RESEARCH 74), live by the owner's word (2026-12-27). **Alaska's hours after hour 5 and its days and nights** (RESEARCH 75) pass and are live by the owner's word (2026-12-27). The owner's decision: a chance in Alaska is of any snow or rain falling, a few flakes too, all week, as in its first 5 hours and on its map; elsewhere it is of 0.01 in or more.
**Alaska's amounts of the first 6 hours** (RESEARCH 76): tested, live by the owner's word (2026-12-27). In Hawaii and Puerto Rico they are the NBM's times our chance over its own, tested and kept (RESEARCH 83).
**Found and still open, for the owner to decide:** Hawaii's days from tomorrow on are far too low on the wet sides (RESEARCH 78); Alaska's "past 24 hours" of snow can end 30 hours ago.

**Audit of 2026-12-26 (Alaska's and Hawaii's temperatures).** Found and fixed: a large correction lifted a stated high by the wrong hour's amount (Talkeetna 22.7 at 6 AM, 26.9 at 7 AM): the correction now goes on top of the curve its highs and lows shaped; the gust now moves with the wind and is the report's now; an airport report with an unreadable number no longer
stops Alaska's map. Known and older: the stated highs and lows of the NBM are taken for 12 to 00 and 00 to 12 UTC, in Alaska 3 AM to 3 PM, which leaves steps in its hours at 3 PM and 3 AM; settled with days 1 to 3 (RESEARCH 69).

**Puerto Rico and the Virgin Islands (2026-12-26; RESEARCH 70): the map, the words, the temperatures now, the hours ahead and days 1 to 3 are built, pass, and are live by the owner's word. Storm arrows and hail are in all three areas; hail everywhere goes by NOAA's expected size, not its flag (RESEARCH 71, `pipeline/hail.py`), live by the owner's word.**

**Clouds and snow of the three areas (RESEARCH 72): live by the owner's word (main, 2026-12-26 23:20 UTC); their forecast maps come with the first store after that, not yet seen live at 23:52.** Still missing there: our own cloud forecast over water, snow on the ground and past snowfall in Hawaii, ski areas in Alaska, town pages in Puerto Rico, and NOAA's own rain chance after 5 hours and amounts. HRRR, GFS, ACIS and SNOTEL are to be named among the
sources (About page, the map's credit line).

**The alarm for data that stops updating (the owner, 2026-12-26): live by the owner's word (2026-12-27).** `worker/alarm.js`, looked at by the Worker's 5-minute timer; late data starts `.github/workflows/alarm.yml`, which fails on purpose so that GitHub writes to the owner, for each new thing that is late, about the same thing at most once a day (the owner, 2026-12-27; once a day in all would have kept two of that day's three outages from them), at least an hour apart. Its letters in the run's title say what was told: a new entry goes at the end of `LIMIT`. A test email arrived (2026-12-27); a test by hand needs a title that ends in a letter not in use, [9], or the alarm is silent for a day. A new part of the manifest needs its limit in `LIMIT` there. Not watched: the daily scoring
(it ran out of its 60 minutes on 2026-12-24 and twice on 2026-12-26, not looked into), the weekly training, the station list and ski areas.

**The snow forecast maps stood still from 2026-12-23 19 UTC to 2026-12-26** for everyone: `snowmap.py` read a field ('base') taken out of the store's meta that day. Fixed; a forecast over 7 hours old is no longer named, and says so in the log.

**Weather is done the same way for every place (the owner, 2026-12-26).** A new place gets the correction by stations, now and the hours ahead, with everything else the lower 48 has. All three have it since 2026-12-26 (RESEARCH 59 to 72), with days 1 to 3, storm arrows, hail, clouds and snow. What a place still lacks is in the to-do list of `docs/REDESIGN.md` section 0.

**Hawaii on the one map (2026-12-26; RESEARCH 59 to 64). Live by the owner's word.** `pipeline/region.py` (job "hawaii", about a minute, on its own) makes a second picture in the lower 48's format from NOAA's Hawaii radar; `site/radar-field.js`
draws it as a piece of the same map and loads it only when it is in view. The radar misses about half of Hawaii's rain, so the chance of rain at the ground (`pipeline/ground.json`: NBM, radar, 135 gauges from HADS, airports; `pipeline/gauges.py` keeps 31 days in the bucket, `radar/region/hawaii/gauges.json`) fills it in and is the map after 2 hours.
The words read the same numbers (`regionPart` in `worker/index.js`, `hours.bin`); an area over half an hour old leaves the map and the words together. Tested on two sets of 48 unused days. Temperature, humidity and wind **now** come from Hawaii's own stations (`now_files`, `regionNow`, RESEARCH 65, live 2026-12-26); the hours ahead: RESEARCH 68. Not done: the sea (no gauges).
**Alaska on the one map (2026-12-26; RESEARCH 66, 67). Live by the owner's word.** `pipeline/alaska.py` (job "alaska", a minute): radar where it reaches, elsewhere the chance that rain or snow falls (HRRR-Alaska, NBM, about 154 airports, `alaska.json`), rain or snow told apart, ice only at an airport that reports it.
The words read the same numbers (`regionPart`; `hours.bin` with the share of snow). `TRIAL` and `REGIONS` in `worker/index.js` say which areas only the test page has. **What the areas may cost the lower 48 (the owner, 2026-12-26: "I'm not sure you truly considered the efficiency we had before"): nothing.** A corner of an area in view loads and draws nothing (`Area.seen`: what is looked at, half of it, or a twelfth of the screen); in a wide view its light picture (`region.light`, 0.3 MB for 1.9), after the lower 48 is
whole and sharp; its drawing works on its own piece of the screen; the working pictures are kept by size (`POOL`), or two areas throw out each other's; out of view it is let go. A page asks for its forecast again only for the map of its own place (`partsHere` in `app.js`; from the day Hawaii went live every page did for Hawaii's too).
**Measuring speed:** the radar lowers its own detail once after 90 slow frames; count only after that (`VR.state().detail`), or runs differ for no reason. Not done: freezing rain from a model, islands west of 176 W, how far from airports it holds.
**Words for how hard, hail and thunder (2026-12-26):** live, with "Small Chance" in place of "Slight"; how often NOAA's hail signal is right is to be tested later. **"Coming up" follows the radar's steps** (CONSISTENCY 7), live.

**The map stood still, and why it cannot for that reason again (2026-12-25, live by the owner's word).** From 16:14 to 17:08 UTC the map stayed at 16:08 while the words moved on. The hours' chances and the map after 2 hours were two calculations; the check that
compared them took the later field out of the run, and the picture cannot be made without it. Now: (1) the check (`pipeline/fieldcheck.py`) only reports; (2) one calculation: H+2 to H+5 are made from the map's own chance (`pipeline/hours.json`, `soon.py`,
RESEARCH 57), better on held-out dates; (3) storms no longer seem to jump (5 of 30 runs refused that day): the motion after 2 hours is measured on the map as drawn (`field.drawn_motion`, RESEARCH 58). Lining the radar's and the HRRR's storms up before joining
them was tried and left: under 1% better, no smoother. (4) an HRRR run is used only when every hour it needs is there and whole (`longrange.pick_run`, `source`), else the run before it: 13 of 1,147 radar runs of 2026-12-22 to 25 had no later field because an hour in the middle was missing, or was listed on NOMADS before it could be read. **Still open:** a shortened loop (`radarfield.py`, 105 minutes) ends in the picture but not on the page, whose clock runs on (`prepMeta` in `app.js`); with three HRRR runs unusable, a run without the later field still leaves the last picture up, and after 15 minutes the words come from the newer run (`radarOf` in `worker/index.js`).
**The owner on fixes:** no bandaids, the best design; the goal is not to deal with failures but not to have them. Their smooth radar is not to be put at risk: show a change on `/radar-test/` first.

**Better ways to draw the new radar (2026-12-24, brainstorm on the radar itself, as the owner asked; tests here without a graphics card):** (1) **frame generation as VR and games do** (now in `research/radar_field/field.js`, the switch "VR-style drawing" on the owner's page; `tests/slide.cjs`): the costly picture is worked out
about ten times a second for a moment just ahead, a strip a frame, over a slightly larger area, and every frame between slides two of them along the motion. Zoomed in 137 to 78 ms a frame at 1x and 133 to 93 at 4x (worst 206 to 114, 189 to 113), 0.03 and 0.19 dBZ from the
full drawing; no gain on the country view (41 to 46 ms). Hardened for real use: each frame is worked out in full until two pictures are ready (a start, a jump in time, zooming, a long drag), so no moment costs two;
in real play about a third less a frame, nothing gained while dragging or zooming, no frame-to-frame jumps in six cases. Keep. (2) **Storms as shared life curves in a frame that moves with them**, in place of pictures of moments (`tests/curves.py`, two summer days): 12 curves for 0 to 6 hours are 0.5 dBZ off where the
prototype keeps 23 pictures, the past hour needs 8 of 11: about half the memory for the forecast at several times the reading. Left; compressed picture formats give the same half for nothing. (3) Not tried: the radar on its own thread (OffscreenCanvas), compressed
textures (BC4 on PCs, EAC on phones), and with the memory saved every scan of the past hour for its edges. Judged not worth it now: WebGPU (not everywhere), a small neural network on the chip (training for every run), true video (pictures opened in time again).

**The test page (2026-12-24, asked for by the owner; on main, e97804d):** `weatherwatcher.net/radar-test/`, not linked, noindex: the prototype outside Claude, since in Claude's side panel the owner's PC stayed near 29 pictures a second with the new
drawing on or off. One saved summer run; its data is in R2 under `test/radar-field/1/` (put there by hand; a new set goes in a new number, the files are cached a day). Remove both when the new radar is on the site.
There, full window, the owner's PC made 17 to 18 pictures a second, 20 to 22 with the VR-style drawing (still "very smooth" to them), so the drawing holds it back; the page cannot name the chip there: they use Brave, which hides it, and think they keep hardware acceleration off because they game (not confirmed). If so, their PC draws and opens video without its graphics card,
as the tests here do, and the radar has to run well that way. **With the graphics card drawing (RTX 4070 Ti, 2026-12-24): 238 pictures a second, longest gap 4 ms, the same zoomed in or not and with every setting**, so as fast as a 240 Hz screen shows; loop ready in 1.3 s. Without the card, at 70%, about 30 (17 to 22 before the two cuts). Still to be seen:
a phone, and the live radar on the same setting. Then two cuts, measured here at 1900 x 950
without a graphics card: nothing is drawn outside the 32 km squares that can hold weather (country 101 to 59 ms a picture, zoomed in 144 to 140), and the storms are drawn on 70% of the points each way and stretched (34 and 74 ms; at 50%, 20 and 43, but small storms
fade on the country view). The picture is the same at 100%; at 70% 0.2 to 1.5% of the pixels differ by more than 24 of 255. The page's own button changes the detail.

**Step 2 (2026-12-24, on main since 77bd5c2 by the owner's word; read by everyone since step 4; its first live run, 21:38 UTC, took 69 s on GitHub and was published): one source for the map and the words.** `pipeline/radarfield.py` (the job "field" of `nowcast.yml`, beside the video) draws 34 keys of a run with `radarvideo.py`, writes the new radar's files, and from those files, read back,
`place.bin`: what the picture shows at every 1 km spot every 5 minutes to 2 hours, with the page's own arithmetic. A run whose picture is not the key it stands for (`LIMITS`) is not published. The Worker reads a place's steps from it (`placePart`, `worker/place.test.mjs`), the hours' chances as before.
A request with `&pic=1` reads it (the page's own do since step 4; `PICTURE` in `worker/index.js` stays false). Tested by tapping the map at every town with weather (`tests/one_source.mjs`): the words and the map exactly the same at 3,565 of 3,570 (summer) and 10,339 of 10,344 (winter, rain and snow), against 81% and 89% as it is
live; the rest are values on a threshold. The tap has to read the middle of the 1 km cell, as the words do (to do on the real map; it can read the file itself, which closes the rest). 130 to 134 s a run here (the video 136 s), 13 to 14 MB a run, five uploads.
The map after 2 hours and the hours' chances H+2 to H+5: checked later the same day, in step (step 4 below).

**Clouds moved instead of faded (2026-12-25).** The satellite hour fades 13 images in place. `research/cloud_motion/`: the image at t hidden and remade from those 5 minutes before and after (twice the real gap). Error of
what is drawn, held out (15ths of April to December 2025, 16 cases): fade 6.28, moved 4.08 (-2.21 [-2.38, -2.03], better in 16 of 16); CSI 0.937 to 0.955, POD 0.963 to 0.977, FAR 0.028 to 0.023, bias 0.99 to 1.00, FSS 0.998 to 0.999; fine detail kept 79% to 90%. The method: optical flow at full
resolution on opacity and shade together, smoothed over 3 cells, both neighbors moved along it and mixed, and the detail lost in between given back (gain 0.5 at the middle), so that the loop does not pulse (chosen on the 8ths and 22nds). The motion at 1/8 of the size, 1/16 pixel steps: about 0.1 MB an image.
**Built into the real map and live by the owner's word (2026-12-25; `/cloud-test/` is gone):** `pipeline/cloudmotion.py`, called by the satellite job (`sat/v2/mo/<earlier>_<later>.bin`, named by each frame of the "sat" entry; a size `m` of the images for phones; 21 s the first time, then one file a run);
`site/clouds.js` holds the hour and draws it (a new image joins once it is loaded, as sharp as the others; without a motion file the two images fade). The switched-off satellite forecast is taken out (`satfcst.py` moved to `research/`). Same pace as before without a graphics card (about 300 ms a picture:
the map draws itself anew for every picture of the clouds; the radar keeps it as two pictures, which the clouds could do too). A fault of the live site fixed with it: when the forecast's own check saw a new version first, the map did not take up its new satellite image until the next radar run (`taken` in `app.js`).
**The forecast hours' pulse (the owner saw it: slow, then "adjust" about every second; fixed and live 2026-12-25):** the hourly cloud cover faded in a straight line from hour to hour, so its change turned suddenly on every hour (7.8 points an hour, more than the change itself). Now a cubic curve through the
hours' own values (0.3 points; on the hour exactly the hour's value, as the written forecast; error at hidden hours 3.84 against 3.82). Moving the cover instead was tried: about 1% better, the NBM's cover hardly drifts (about 16 km an hour); a smoothing curve would be 1.3 points off the hours' own values. One store run.
Each hour was also unpacked on the page's main thread as it was needed (3.7 million cells, 10 hours kept, so again on every pass); the graphics chip reads it now, 6 hours ahead (half size on phones). `CL.cover` in `site/clouds.js`; the old drawing is out of `app.js`.

**Our own cloud forecast over water: tested, better than GFS, and built (2026-12-25; the owner's idea, live by their word).** `research/cloud_motion/water_get.py`, `water.py`: the satellite image carried along the motion of the 20 minutes before it (smoothed over 6 half-size cells), eased into GFS (share of ours 1 at
1 h, 0.95, 0.9, 0.85 at 4 h, 0.75 at 6, 0.6 at 8; chosen on 15 development days), judged by the satellite images that followed, water only, away from where a view ends. Held out, 16 cases (15ths of April to December 2025), error of the cloud as drawn and CSI against GFS: see `water.py ... held`; error 12 to 17 at 1 to 2 h
against 28, about 25 to 26 against 29 at 6 to 8 h; better on every day to 6 h. The truth is the satellite's own cloud mask, which favors a forecast made from it. As built: the satellite job sends where the clouds of the newest image go in 12 hours (`cloudmotion.ahead`, `sat/v2/mo/<20 min before>_<newest>a.bin`, 0.2 MB, with how well the satellites see each place), named as `ahead` in the "sat" entry; the page moves the newest image itself (`CL.cover`, `drift`), full to 1 h, eased
into the cover by 12 (past 8 h not tested), only over water: `site/clouds-water.webp` (made once by `pipeline/watermask.py`: from 0 at the coast to full 100 km out; the Great Lakes and the islands of the United States count as land). Without the file the page draws as before. Over land the NBM stays (RESEARCH 39). About page: the tag "experimental" on Clouds then.

**The cloud forecast beyond the United States (2026-12-25, live; the owner chose it from three ways):** the store's cover ends near the coast and at the borders, which showed as a ragged line once the clouds were drawn over water. `pipeline/cloudwide.py` (in the store job, 7 s, about 0.8 MB a version,
`cover_wide.webp`, named in the store's map entry as `cover_wide`) gives GFS cloud cover for the rest of the satellite rectangle, moved to meet the store's at its edge: its value there goes on over about 120 km, the difference fades over 400. Inside, the page draws the store's own values as before. One run, 12 hours:
with the store's outer 300 km hidden, error 21.1 points for GFS as it is, 13.0 moved; step across the edge 20 points before, 1.4 from cell to cell after (2.4 inside the store). Against the satellite at the first hour, outside: correlation 0.76 (the store inside: 0.87). A version without the file is drawn as before. **The store version of 03:44 UTC went out without it:** the newest GFS run was still coming out, not in the order of its hours (hour 41 missing, 56 there), and only the last hour was looked for. `cloudwide.fetch` now takes the newest run that has every hour (live 2026-12-25).

**The clouds without a graphics card (2026-12-25, live):** they had the map draw itself anew for every picture. They now use the radar's way (`between` in `site/radar-field.js`: what is under and over them kept as two pictures), and on a slow graphics chip are drawn on no more points
than the images have (`CL.paint`). The alerts were checked at every minute of the clock on the Clouds layer, which made the map draw itself each time; once a second while it plays now, as on the radar, and at once when it stops. Pictures a second here, no graphics card: satellite closer 3.7 to 28, forecast 3.5 to
14.7, radar 14.4. The clouds were never drawn over water before (the map's water covered them; the radar is drawn over it); they are now, the owner's decision. While the map was dragged or zoomed they vanished over water (the owner saw it): that way of drawing left the map's depth test on; fixed (`tests: research/cloud_motion/page_touch.cjs`, a touched map against a still one). Compare the moving map too, not only the still one.

**Memory on phones (2026-12-24, live by the owner's word).** The owner: PC comes first; a phone fix must not cost PC anything. Measured: a run is 215 to 245 MB of textures; when a new one comes both are held (458 MB), and all its images are opened at once (430 MB more). On phones only
(`PHONE` in `site/radar-field.js`, a coarse pointer): at most about 100 MB of opened images; the 1 km detail of the run shown is let go before the new run is loaded, and the new detail comes after the crossfade, in strips. Highest 246 MB of textures and 112 MB of images; 8 updates in a row end at the same
227 to 231 MB; longest upload 94 to 132 ms -> 23 to 31 ms with the processor slowed 6 times. Cost: zoomed in the picture is softer for about 7 s an update; the first load 0.3 s later. PC the same before and after. Not tried on a real iPhone. (`tests/page_memory.cjs`, `page_soft.cjs`)

**Step 5: the video radar is taken out (2026-12-24, the owner: "stop making the old radar"; rebuilt properly at their word, not patched).** `pipeline/radarmap.py` is the map's picture at any minute (the forecast science of `radarvideo.py`, without the video layout: no 12 overlapping areas, no
video rounding, no unpacking); `radarfield.py` packs it. The video job, `site/radar.js` and the encoding are gone; the cleanup job deletes the last sets. The video's own check that storms neither vanish nor jump from one picture to the next is kept (`steady`; at most 3 km and at least 0.87 left on five runs,
limits 8 km and 0.6). Against the version before: the drawings differ by rounding (at most 0.17 dBZ) except in a strip of one pixel at the right edge, which the areas did not cover; words and map the same at 3,563 of 3,570. 80 to 89 s and 10 to 11 GB of memory here, as before (GitHub's machines for a public
repository have 16 GB and are free). **To go back** now means reverting the commit. **The daily map scoring is dropped by the owner:** the map is drawn from the data that is already scored; its code was taken off the branch.

**Step 4: the new radar is live for everyone (2026-12-24, the owner: "push it live now").** `site/index.html` loads `radar-field.js`; the page's forecast requests carry `&pic=1`, so the words are read from the same picture (the Worker's `PICTURE` stays false: pages still open with the video keep the words that go
with it). (The video radar was taken out later the same day: step 5.) `/radar-test/` is gone (404.html sends it to the front page). Fixed on the way: a first download that failed was not asked for again, and a new run without its 1 km detail would have held back
every later one (`tests/page_faults.cjs`). **The hours after 2, checked the same day on the live page (`tests/page_hours.cjs`; the owner asked whether it is a problem or an old note): not a contradiction.** The
chances of H+2 to H+5 are fitted from the map's own frames (`pipeline/soon.py`); only the last step (a percentage, or how solid the color) differs. 320 towns, 960 town-hours: where the map says it falls (374), the chance was never under 10%, once under 20%, 6 times under 30%, mostly rain that only touches the hour's
edge; where the chance was 50% or more the map was never dry. The three summer runs: never under 10%; under 20% at 0 to 1.4% of spots, 4 and 6.9% at two of 15 moments. The earlier figures (2 to 31% under 20%) counted half-solid color, which the tap calls "possible". The sixth hour's chance is the NBM's alone.
**Still open:** the comments in `nowcast.yml` and `worker/index.js` that call the picture unused; the prototype's files `test/radar-field/1/` on R2; when to stop making the video (step 5, the owner's word).

**Step 3 (2026-12-24): the hidden page `/radar-test/` is the real page with the new radar.** `site/radar-field.js` takes the place of `radar.js` (the same calls, so `app.js` stays; it draws in the map's own WebGL). `pipeline/make_pages.py trial()` makes the page from the shell at every deploy.
By the owner's word nothing of the prototype's controls is in it: no detail button, no VR switch, no lightning, no storm lighting, no readouts. The sliding between pictures is always on; the storms are drawn on all of the screen's points, on phones and slow chips on 70%. A new run is loaded beside the
one shown and fades in (0.6 s). The words come with `&pic=1`. Tested on live data: against today's radar on the same page, mean difference 0.4 to 1.5 of 255; tapping against the written forecast through the Worker the same at 270 of 270 (45 towns, 0 to 90 minutes); a new run while playing, no picture missing;
layers, themes, tilt, phone, a lost graphics chip. Not in it: `?look=steps`. The clock and the motion file are those of the picture's run (`rev`), all else of the newest manifest.

**The owner's phone (2026-12-24):** the test page ran at 60 pictures a second in Brave at 70% detail, zoomed out and in.

**Is the new radar in sync and accurate? (2026-12-24, the owner asked; `tests/in_sync.py`, `accuracy.py`; the three summer runs and one winter run, the page's own pixels.)** *In sync with the place forecast (soon.bin):* from 15 to 90 minutes no rain is drawn where the
forecast has none within 10 km and no place it calls wet is dry on the map, but at the edges of rain they differ: 5 to 13% of the rainy spots in summer, 1 to 2% in winter. The strength word differs at 8 to 22% (summer) and 4 to 8% (winter), almost always by one step. At "now" 1 to 3% in the
summer runs only, whose past hour is the MRMS flag. After 2 hours: drawn clearly with the hour's chance under 10% at 0 to 1.5%, under 20% at 2 to 31%; nothing missing at 60% or more (at most 0.9%). **The owner's rule is no conflicts, so this is a known break. The cause: the map and
the words are worked out apart from the same run. The fix, built as step 2 and live since step 4:** make the place's file (soon.bin) from the finished pictures the map draws, so both read one value; for the hours after 2 the chance and the map are two fits, and one has to come from the other, tested first.
*Accurate against stations:* live, our estimate over 12 days (2026-12-12 to 23): caught 79% now, 77% at 35 to 60 minutes, 70% at 95 to 120; false 32, 35, 40%; drawn 1.16 to 1.18 times the real area to 2 hours (the 1.5 to 1.8 seen on 8 runs of one morning was not typical). Summer, three runs, about 160 to 670 wet reports a
row, counted only where the map says rain without "possible": caught 60% now, 59% at 15 to 30, 43% at 45 to 60, 19% at 90 to 120, 12 to 15% after; the last picture left still does worse at every lead. Colors mean what they should: rain at 9 to 13% of the places drawn faint and 49 to 67% of those in full color (36% at 90 to
120 minutes).

**Ideas for the new radar (2026-12-24, brainstorm with the owner; **set aside by the owner the same day: outside the goal, do not propose them again**):** (1) the map at this very minute, storms carried on from the last scan (`research/radar_field/nowtest.py`, 6 development days: right place, CSI at 20 / 40 dBZ,
0.58 / 0.32 for the scan left as it is and 0.70 / 0.42 carried 10 minutes, 0.53 / 0.25 and 0.65 / 0.36 at 15; better on every day). (2) The stations' own sweeps as they happen: `unidata-nexrad-level2-chunks` (public) had pieces 0 to 2 s old, a new one every 2 to
4 s; quality control, joining stations and the way to the browser are not looked into. (3) "What is coming to you": the path the weather takes to a place, drawn on the map with its minutes, so no loop has to be played. A single line is too sure: the one
example (Ann Arbor, 2026-08-22 22:04Z, a strong storm due in 60 to 70 minutes) stayed dry, the storm passed within about 20 km; it has to be a widening fan with chances, tested first. (4) A view that rides along with one storm. Left: 3D of the country (too heavy), a phone
view of the sky (exists: Radar Vision POV, Tornado Vision).

**Prototype 2026-12-24 (the radar as one moving picture; not on the site):** the owner still feels the loop loading: `site/radar.js` keeps 40 of about 145 opened pictures (30 on phones), so every pass opens them again. True video (tests 1
and 2 of 2026-12-23) was left because it wobbled zoomed in; the causes were the scans' jitter and outlines and colors from two videos, both since solved, so it is still open too. `research/radar_field/`: `pack.py` draws
the newest run's keys with `radarvideo.py` and keeps 29 to 31 of them soft (4 km), the past hour's scans at 1 km as tiles, the motion and each place's path since the newest scan; `index.html` and `field.js` work out any moment from
that on the graphics chip, so nothing is opened while it plays, one set serves every zoom, and what loads late only sharpens. Page pixels against today's keys at 7 moments not kept: 0.27 to 0.51 dBZ, at most 0.1% off by 5 or more, wet or
dry different at 0.5 to 2.8% of the wet area. The strongest cores were 0.73 to 0.90 of today's area (blending flattens them); with a curve of strengths for every time (`curves` in pack.py) 0.91 to 1.05 over the country and 1.00 to 1.13
zoomed in, one moment of ten 0.69 (195 minutes, between two pictures 30 minutes apart: open). Lowering the storms' resolution on slow devices was tried and left: no clear gain. The owner (PC, in Claude's side panel): smoother than the live
radar, 29 pictures a second, the same as here without a graphics card, so whether their chip draws it is not known (the page now names the chip). Lightning: not needed now; perhaps alone with the storms hidden. 5.1 MB for the country at 1 km (today 4.2 MB, plus up to 3.5 for each area); 238 MB of graphics memory.
**Summer storms (2026-12-24, passed):** `summer.py` makes a past
run again with the live pipeline (development dates; the past hour's outlines from the MRMS flag). 2026-07-08 20:05Z, 08-08 20:05Z and 08-22 22:05Z against today's keys, first with 31 times kept: 0.36 to 0.93 dBZ, at most 1% off by 5 or more, the 40 dBZ area
0.95 to 1.02 except 0.78 and 0.88 at 195 minutes; wet or dry different by 5 to 10% just after now and near 2 hours. With 34 times (`KEPT`; 07-08 and 08-22): 3% and 2 to 4%, cores 0.94 to 1.02 everywhere; the past hour stays at 7 to 8% (storms between two scans 6
minutes apart). The page itself on 08-22: 0.53 to 1.10 dBZ, cores 0.99 to 1.06. 5.8 MB, 263 MB of graphics memory. 50,000 to 80,000 lightning flashes an hour (0.5 MB): `flash.bin`, read only when switched on.
Two switches the owner asked to see: light and shadow from the storms' heights (MRMS echo tops), and GOES lightning of the past hour. One winter run; no live updates, alerts or arrows; its own plain map. Shown to the owner as a private page
to try on their PC and phone; their word decides. `base.cjs` makes the map lines from us-atlas, world-atlas and all-the-cities.

**Update 2026-12-24 (scoring what the map shows; DROPPED by the owner the same day, its code is gone):** the daily scores after 2 hours graded pictures the map stopped drawing on
2026-12-22, and the video was never graded. `pipeline/radarvideo.py` now also writes what its keys show at every station (`record/map/`, about 32 times a run, 84 KB, 25 MB a day), read
where the page reads a place; `pipeline/score_map.py` grades it daily against station reports (`scores/map/`): faint color as a part, by lead and region, how often it rained by how solid it
was drawn, the kind, against staying put and against the pictures of before 2026-12-22. The videos are the same to the byte with and without the record; a failed record never stops the video.
Tested on made-up maps and on 8 runs of one morning; the first day's score is final a day after the day ends (`--last 2`).
It found the dry places of the next update.

**Update 2026-12-24 (dry places on the map, fixed):** from about 30 to 105 minutes ahead the map's place card said "possible light rain" at every dry place under radar, over a very faint tint. The estimate's stored
values are the chance + 0.5 - the model's threshold (0.375), so a chance of 0 is 0.125, and the video began to draw at 0.1. It now begins at a chance of 10% (0.225; `radarvideo.py` `self.low`, from the
threshold in the run's meta.json), as the owner chose for the later hours. On 8 days of station reports precipitation fell at 8% of the places at 0.20 and 12% at 0.25. The faint edges around real rain are narrower;
where it says rain or snow, the storms' strength and everything after about 2.5 hours are unchanged (one run compared at 11 moments).

**Update 2026-12-23 (radar loop and the store's reads):** The radar loop flickered and stuttered on every pass: it holds about 58 radar images and 38
of our frames but kept 48 and 16 as textures, went on without ours when they were not ready (the raw radar showed, snow in green), and made each image on the
page's own thread (about 43 ms). Now the next 7 of each are made ahead, the clock never passes a moment whose frames of ours are missing, the pixels are made in
two background threads (`DEC` in `site/app.js`), the whole-country images are all kept, and the loop starts when its first frames are ready (at most 8 s).
Measured in a headless browser: our picture missing in 11 to 51% of drawn frames before, 0% after. The Worker: one failed read of the store sent a place to
the parts before the store (about 1 request in 100; other numbers, and since RESEARCH 53 the old snow chances). Now 3 tries, 2.5 s each request; then the
place's last timeline from the store when under an hour old; else those parts as before. `versions.why` in the timeline holds the reason; what sets it off
is not known.

**Radar as one video, a test (2026-12-23):** the owner asked for a smarter way than building the loop in the browser. `site/radar-test/` (not linked, noindex) plays
one stored run as one video of data: `research/radar_video/make.py` makes 468 frames, one a minute, each holding reflectivity, how solid it is drawn and the
shares of snow and ice as gray pictures; the page colors them on the map in a small shader. H.264 5.4 MB (the live map: 10 MB for the whole country, 51 MB
zoomed in, in 40 s), made in 80 s with both formats here; against the pictures it was made from 0.6 dBZ and 0.4 to 1.7% of the drawn cells differ. Files in R2 under `test/radar-video/` (put there by hand; remove them with the page). Not
in it: hail, updates. The owner found it smooth on their device, with a small jump each second. Version 2 the same day (`v2/`): the jump was the full
picture stored every second (3 to 6 times the change of the frames around it), so now one at the start only, and a second small video for dragging the time
bar; 60 frames a second in place of 30; the two switches at 2 hours and the sharper frames at each radar image evened out (no frame changes more than 1.5 times its neighbors).
Zoomed in, a third video holds the 1 km reflectivity of the area in view, -60 to 105 minutes (`detail.py`, 12 overlapping areas, 0.05 to 0.7 MB each).
Making it all took about 7 minutes here on 4 cores, too long for a run every 5 minutes as it is.
Version 3 (`v3/`, `keys.py`), after the owner found it wobbly zoomed in and asked for the best techniques: a key picture every 3 minutes (144) and the storms'
motion, not every frame; the browser's video chip opens the keys (WebCodecs) and a shader makes each picture in between from the keys before and after, moved along the
motion, at the screen's own rate. One complete set is drawn: the country, or from zoom 5.4 the area in view at 1 km (reflectivity, how solid, snow, ice). Each key blends the scans around
its time moved along a steadied motion (about 8 minutes of them; closer to the one scan at the newest). The wobble was the scans differing from one to the next (points 0.234 km a frame uneven, 0.179 the
whole storm; now 0.088 and 0.046; one picture slid along reads 0.054 and 0.027), and the outline and the colors coming from two videos; more frames a second did not
change it. Made in 104 s here with every area to 6 hours. Smooth colors with light from the upper left, or the live map's bands; a dark map. Needs WebCodecs (Safari 16.4 or
later, not Firefox on Android). Not in it: hail, alerts, updates.
Version 4, live: `pipeline/radarvideo.py`, the job "video" of `nowcast.yml` after each radar run (its own job, so it never holds the radar up; a failure leaves the
last set), to `radar/video/<issue>/`, named by `radar/video/latest.json`, kept two hours. The page looks every 30 seconds, opens the new run's keys at the moment shown while the old
run plays on, then changes over at the same clock time. Hail is drawn as on the live map (from 40 dBZ, 85 to 100% of its cells), as far as the radar forecast carries it. Alerts are the live
map's list, zones and colors, those in effect at the moment shown; which are drawn is a state of the shapes, so nothing is rebuilt while the loop plays. The owner saw red storms vanish and come
back at 1:40: the 1 km forecast had faded out (85 to 105 minutes) before the later field had faded in (554 cells of 45 dBZ to 0 to 204). Both are now moved to the key's time and
passed over between 106 and 126 minutes, and a run whose storms drop by more than 40% from one key to the next is not published. The strongest storms still weaken over that
half hour (631 to 200 cells), as the later field itself is weaker. The shading of the land is under the water's fill.
Every run checks the storms' positions by itself: at 117 minutes the 1 km forecast against the later field (4 to 6 km apart in 6 runs of one evening; pushed 24 km apart on purpose it read 23). Over
14 km the loop ended at 105 minutes (taken out 2026-12-26: on a quiet night two boxes of four had no match, read as 26 km, and the lower 48 stopped at 105 minutes for one run; it is only logged now). A run whose storms jump more than 8 km from one key to the next is not published. Not yet tried on other days or in summer storms.
Test 5 (the owner found now to 90 minutes cartoon-like next to the rest and chose this from pictures): the newest scan's own detail is carried along the motion and added to the smooth 1 km
forecast, by bands of size, only as much as makes it vary as real radar does (`detail()`); and how solid it is drawn follows the chance from 10% to 50%, as after 2 hours, instead of a
step at 50% (fully from 30 minutes on). Scored on 5 runs of one evening against the scans that followed (30, 45, 60 minutes; 3 runs at 60): 30 dBZ CSI 0.533, 0.476, 0.419 smooth and 0.531, 0.471, 0.410
with detail; 40 dBZ 0.326, 0.272, 0.226 and 0.324, 0.265, 0.216; FSS (28 km) equal or slightly higher; the area of 40 dBZ over the observed 0.87, 0.87, 0.81 and 0.90, 0.99, 0.99. One run at 75
minutes: 40 dBZ CSI 0.221 and 0.198, area 0.74 and 0.99. No interval, no other days, nothing past 75 minutes: needed before the live map uses it. That evening misled: its storms were growing.
Test 6: the area of 40 dBZ halved at the 2-hour handover (4,700 to 2,400 cells). On 48 development cases of 2025 (`research/radar_video/first2h.py`) the detail made it 1.74, 1.83 and 1.92 times the
observed at 60, 90 and 120 minutes (1.27, 1.29, 1.35 smooth), and blending the later field's pictures flattened its storms, whose own strength is about right (44 development runs, 40 dBZ:
1.12 at 130 minutes, 0.90 at 145 to 180). So every forecast key is now set to the newest scan's strengths (`level()`: as much drawn area at each). First two hours: 40 dBZ area 0.92 to 0.98, FSS 0.654, 0.343, 0.186,
0.126 at 30, 60, 90, 120 minutes (0.579, 0.288, 0.154, 0.102 smooth), CSI within 0.003; 30 dBZ CSI 0.009 to 0.014 lower than smooth (a real loss), FSS higher. Later field: 40 dBZ area 0.94 to 1.00 to 6 hours, CSI
within 0.002, FSS from 0.008 higher to 0.006 lower; 45 dBZ FSS lower by up to 0.017. When storms grow or die as a whole it is off: that evening 0.54 of the observed at 90 minutes. The detail now
goes on past 2 hours, fading out by 4, and the later field's steps of 5 dBZ are smoothed; those two are for the look and are not scored. The strong area now holds from 2,700 to 2,900 cells to 6 hours.
Test 7: where strong storms grow and fade in the first two hours (`pipeline/growth.py`, `growth.json`; the owner asked for it). Clues: the last two hours of radar and the HRRR's own change, against where the storms would be
had they only moved. On 47 development days (6 issue times each, months left out in turn) the regressions explain 0.23 of the squared error of the strong area near a place at 1 hour and 0.39 at 2 (3 to 6 hours 0.50 to 0.67),
0.12 and 0.20 of it just by fading toward the mean, which is not used. The country's total could hardly be foreseen at these leads (0.03 and 0.10), so it is left alone: a night when storms grow everywhere is still drawn too weak.
On the picture, half of the change to the storms over 30 dBZ, boxes within 1.5 degrees, chosen on 141 development forecasts (FSS 28 km at 40 dBZ +0.009 to +0.017 at 1 hour, +0.008 to +0.016 at 2). The bar was set before
the one look at the 15ths of 2025 (36 forecasts, 12 days): FSS up with an interval above zero and CSI not down more than 0.003. It passed: 40 dBZ FSS 0.393 to 0.407 (+0.003 to +0.027) and 0.171 to 0.185
(+0.009 to +0.019); CSI 0.096 to 0.095 and 0.038 to 0.038. The size of a region's strong area is off by 1.77 times instead of 2.01, and 2.62 instead of 3.11. Cost: the 45 dBZ area 0.94 to 0.89 and 0.87 to 0.77 of the observed. Past 2 hours
it fades out by 3 (the later field has the HRRR's growth already; not scored). Small to the eye. The same 15ths: test 6 against the smooth forecast, 40 dBZ FSS 0.393 against 0.345 and 0.171 against 0.136; 30 dBZ CSI 0.300
against 0.316 and 0.185 against 0.197. A download that fails leaves the strengths as in the newest scan. Scripts: `research/radar_video/growth/` (run in an empty folder with `m`, `h`, `c`, `px`: get, carry, px, fit2, app, held, coef).
Build time (the owner: find the best technique, no loss of quality): 188 s to 112 s here. About a tenth of the country has echo, so the 1 km steps work on blocks of 64 pixels that can hold some (`blend`, `spans`); and each
process draws and compresses whole groups of 12 keys (`group`), since threads in one program waited on each other. Against the version before, 8 keys: no pixel differs by more than 1 of 219, 0.002% by 1. Tried and left: faster
compression presets (files 1.9 times larger for a tenth to a quarter less time). Not done: keeping the past hour's keys from run to run, 20 of about 150, about 10 s less what fetching them takes.
**The new radar inside the real page (preview, 2026-12-23):** `/radar-test/` is now the site's own page (a copy of `site/index.html` with `site/radar.js` loaded before `app.js`; copy it again when index.html changes). `app.js` has hooks
(`VID`, `vid()`) that do nothing on a page without radar.js; the main page has none. Only the Precipitation layer's picture is replaced: clouds, snow, ski areas, alerts, cards, arrows and full screen are app.js's. Differences the
owner asked for: smooth colors, brighter ones on the dark map (the legend too), no sea floor; the card of a double click says what falls there at the moment shown. The page holds every view to one run: the newest manifest whose radar has its
video (`latest.json` names a manifest `rev`), unless the video is over 15 minutes behind. An old browser gets a message, no fallback (the owner). **Live on the main page and the place pages
since 2026-12-23 (the owner)**. Cleaned up the same day (the owner): the old map's drawing code is out of app.js (280 to 213 KB; every layer the same to the pixel), and so are `site/preview/` and `site/radar-test/` (404.html sends them to the main page; the deploy no longer builds a second set of 6,753 place pages). To go back to the old radar: the commit before. Each radar run uploads 5 files, not 232: soon.bin, meta.json,
motion.json, precip/regional/o0.png and `frames.tar`, the frames the video step reads (`pipeline/bundle.py`; the videos came out identical to the byte); the rest is still made, for the steps and checks of the run itself. So `/v1/regional/` and `/v1/national/` of the Worker, for pages loaded before
2026-12-18, lead nowhere now. The owner saw it less smooth, with the graphics card working
hard: the whole map drew itself again for every picture of the loop. Now, while the map stands still, what is under the radar and what is over it are kept as two pictures and only the radar is drawn between them (`radar.js` `show`, the layer
`radar-top`, which must stay the last layer; it uses `map.painter` and `map._frameRequest` of MapLibre 4.7.1, so test it when that version changes). The radar is drawn at one point a CSS pixel, fewer when zoomed in past its cells; at the screen's own rate;
the words and alerts change with the minute; which alerts are drawn is a feature state, not a filter. 93 drawing calls a picture became 9 to 11, the pictures the same to the pixel. Not measured on a real graphics card. The owner still found it less smooth than the test page: a limit
of 72 pictures a second gave uneven steps on 75 and 144 Hz screens (removed); the panels blurred the map behind them, again for every picture (removed; the panels are 98.5% solid instead of 94%); near the edge of an area storms were drawn twice, from the area and the
country, so their strength changed with what was open (now one or the other). The radar is drawn in two steps, values then colors: 58 reads a point became about 20, 152 ms to 100 ms a picture without a graphics card, within 1 of 255 of the picture before at seven zooms (compare
with the version before, not only with itself: one draft was wrong past zoom 4.6 and passed the other checks). The motion arrows were drawn a quarter turn clockwise: the
style's own icons have an 'arrow' that points right, and it was used in place of ours, now 'ww-arrow' (the data was right, 3 degrees off the scans' own movement at 100 places). They follow the moment shown and are drawn by radar.js itself, so they redraw nothing else. They no longer hide place names, and the dark map's highways are light. With animations turned off in the system nothing was fetched until
play was pressed (the owner waited 30 s): `pre` now asks for the run itself. First picture 6.9 s to 2.9 s here without a video chip: the run is fetched while the map's script loads, and a group of keys is 10, so the newest scan is the first of its
group and two keys are opened, not ten. Watched live for 8 minutes: the
map, the page and Today on one run at 43 of 44 checks (the other while Today reloaded); the page was a run behind the newest radar at 28 of them, waiting for the loop. **The About page says what the site does and claims nothing it cannot back; it does not list weaknesses (the owner, 2026-12-23: a line like "still misses summer storms" is a bad review we write ourselves).** The Limits section was removed that day; limits belong in RESEARCH. **The written rain strength is the spot's own, as on the map** (2026-12-23, the owner; RESEARCH 55): before, the strongest 1 km cell of a 4 x 4 block, which said heavy 2.6 times as often as it was. **The cloud forecast's images for the page are WebP** (2026-12-23, the owner): 56 hours 21.9 to 4.0 MB, within 11 of 255 shades on the screen; `cover_webp` in pipeline/store.py, named by `map.cover_webp`. The exact PNGs are still made for the
checks of the run and are uploaded only when the small ones are missing (store.yml; the owner, the same day). **The map's place card says "possible" wherever the estimate is under 0.5** (2026-12-23, the owner), as the written forecast counts wet; before, it said "light rain" from about 0.3 (73% of the spots at 0.3 to 0.5 in one run, 3% now). **The loop loads ahead** (2026-12-23, the owner: "still feels like its loading and slows"): the groups of keys were fetched and opened about a second before they were needed, so the loop stopped at almost every group (30 minutes of
weather, a second of play). Now, while it plays, the rest of the loop is fetched at once (`fill`), 2.5 seconds of it are kept open (`reach`), the country is not opened under an area that covers the screen (`alone`), and a new run takes over
once its next keys are open. Tested in slow motion (12 times), where this machine opens video about as a real one does. **The clock never runs ahead of the storms** (2026-12-23, the owner): while playing, `can()` in radar.js is true only when every picture on the screen is ready for that moment; before, an open country key counted as ready while an
older picture of the area stayed on the screen (up to 27 minutes behind on a slow device). An area more than 1.5 s behind gives way to the country at the right time. Summer storms: RESEARCH 54.

**Update 2026-12-18:** live on main. The manifest (REDESIGN step 1b, `docs/SYSTEM.md` 10.5): each publishing job writes its own entry of
`manifest/latest.json` in R2 (`pipeline/manifest.py`, conditional writes, RESEARCH 32); the radar run's frames, motion and meta are in R2
under `radar/v3/<issue>/`; the page reads `/v1/manifest` and names its version in every request; the Worker no longer reads the `data` branch
or the GitHub API on page views (its token is used only for the dispatches). The `data` branch is left in place, no longer written; it can
be deleted. The old pointers `radar/soon/latest.json` and `sat/latest.json` are no longer written or read; `corr/`, `type/`, `corr/days/` and
`pop/latest.json` are still written (each workflow compares its new issue with its pointer) but no display reads them. Also: the nowcast workflow split into
four jobs and the compute in threads (AUDIT2 C1, RESEARCH 31; the radar job about 140 s instead of about 215 s); checks for gust, thunder and
the nights (AUDIT2 A1, A2, A7).

**Update 2026-12-17:** site and pipeline changes, all live on main. Today: our own short today and tonight
lines under the headline and a "Coming up" box with up to three later changes; the NWS text is only in the Week tab's day details. Place
menu: favorites (up to five, starred, never pushed out) and the last five recent places; names as "City, ST" (`placeName()`). The refresh
indicator is a thin bar on the header's bottom edge, so the page does not move. Map: a double click opens a card with the spot's name and
weather and "Make this my place" (DESIGN.md, Map place card). Workflows: `hourly.yml` and `days13.yml` upload `latest.json` only when the
new issue is not older than the current one (a manual rerun of an old hour had pointed the page back to it; checked working on the 19Z run).
Worker: each NWS request gets 4 seconds, then a new try (3 at most), after a card once waited about 10 seconds (not reproduced).
The owner declined, for now: a 30 fps cap on the radar loop, a new look for the light precipitation the radar misses, and building the
Almanac ahead of time. The open list below is unchanged.

**Update 2026-12-13:** live on main the same day: the one-timeline forecast (`SYSTEM.md` 10.11); precipitation type to
10 hours from our models (`pipeline/ptype.py`, RESEARCH 23); the NBM chance of precipitation in the timeline (`pipeline/pop.py`, RESEARCH 25;
Alaska, Hawaii and Puerto Rico still use the NWS blocks); map fixes (dark rings at 10 dBZ edges in the forecast loop; range requests skip
the browser cache); snow maps (NOHRSC reissues are read again; past 24/48/72 h move forward every 6 hours from the 6-hour analyses,
RESEARCH 26; the Snow tab opens on Past 24 hours; snow on the ground is striped where NOHRSC shows at least 0.5 in fallen since its
analysis, with the amount since at the place). Open, in the order the owner and Claude agreed:
1. **Snow on the ground kept current (done 2026-12-13).** Live: RESEARCH 28's weather candidate passed on held-out data and is now the map (`snowmap.py` `estimate()`; the `since` product and stripes removed) (SNODAS carried forward in 3-hour steps with NOHRSC 6-hour snowfall and HRRR skin temperature, 2 m temperature and rain). Earlier: RESEARCH 27: SNODAS + 0.85 x new snowfall was better on development dates but its
   held-out interval included zero (9 winter days). The owner wants a real fix ("if it just snowed 6 inches, zero is wrong"). Plan:
   candidates (a) SNODAS + k x new; (b) the same with the weather since: new snow counts on bare ground only when the HRRR ground/skin
   or top-soil temperature is near or below freezing or the snowfall rate is high (threshold on development dates), settling by
   temperature, melt by degree-hours, and rain on snow; (c) the HRRR's own snow depth analysis. Truth: the ACIS daily depth (already in
   `research/snow_depth.py`) plus SNOTEL hourly depth and METAR 4/sss at 12 UTC, so each held-out day is scored at several times. Score
   inches (MAE, bias) and snow cover yes/no (POD, FAR, CSI at 1 in), the case the owner cares about. Adding held-out days beyond the
   15ths is the owner's decision.
2. **The 90-minute radar part into the Worker (done 2026-12-18).** `pipeline/soon.py` writes the frames' values to 90 minutes by tile each
   radar run; the Worker's `/v1/soon` reads them at a place (`SYSTEM.md` 10.11). Still in the browser: the strip's and the headline's words
   (from those values), and the radar's type within 2 hours is not yet the timeline's.
3. **Edge caching of the 1 km radar `.bin` (resolved, checked 2026-12-16).** The files are cached at Cloudflare's edge: repeat requests, whole or by range and with the page's own headers, are `cf-cache-status: HIT` (`cache-control: public, max-age=86400, immutable`), and a live page load of the radar got 136 of 143 `.bin` responses from the cache (the misses: frames published moments before). The earlier `DYNAMIC` reading is no longer seen; its cause is unknown.
4. **Cleaner labels for the estimate of precipitation now (tested 2026-12-18, not shipped; RESEARCH 29).** Stations that never report
   precipitation were already left out (section 20). Leaving out, or relabeling, reports whose remarks show precipitation earlier in the
   hour does not beat the live model on held-out dates (-0.003 [-0.006, -0.001] CSI); the live model stays. No further work planned here.
**Next (2026-12-18): finish SYSTEM.md Part 10 before any other building.** `docs/CONSISTENCY.md` lists the 15 places the page can contradict itself; `docs/REDESIGN.md` (revision 4, audited three times, every owner decision made: A, B, C and the T2 fallback) is the plan. Start at its section 7, step 1 (T1, then the manifest and the 10.4 checks). The live mismatches stay until step 5 replaces them (decision C).

**Parked 2026-12-18: a wind layer for the map.** Mockups only (not in the repository): HRRR 10 m wind drawn as moving streaks, ribbons, or a speed-colored "flow" field with a texture carried by the wind, on dark and light maps. The owner liked the streak speed (0.35 px per frame at 60 steps a second per m/s, time-based, not per frame) and the flow field, found surface wind dull over land, and looked at jet-stream maps (Turbli) before parking it. When it returns it must draw the store's wind field (our correction), REDESIGN section 6. Edge speeds were checked against 11 NDBC buoys (mostly within a few mph; worst at the far Atlantic edge). Also unanswered: whether "Coming up" should mention gusts from 30 mph (now 35).

Done 2026-12-18: one rain-or-snow call for the first 2 hours (RESEARCH 30): the radar part now takes its type from the hourly model the timeline uses, which was the better call on held-out dates; map, strip, headline and hours agree.

Fixed 2026-12-18: the snow forecast had no 72-hour map when the NDFD file held fewer than 12 six-hour periods after its issue (it ends at
00 UTC of its third day until the NWS extends it). The longest map now holds 9 to 12 periods and the page labels it with its hours (54 to 72).

**Update 2026-12-12:** the owner asked for a clean-slate design of the whole system after a light-snow gap in the Mountain West. Draft in `SYSTEM.md`. The owner approved steps 1 and 2 of its Part 9: the premise tests (done, `RESEARCH.md` section 16) and the record (started: each radar run's forecast at every station goes to `record/radar/` in R2, `pipeline/record.py`). Scoring what is live against the record is next.

**Update 2026-12-03 (later):** steps 1 and 2 below (study EarthTracker, survey Cloudflare) are done and the proposal for step 3 is in `AUDIT.md`. It ends with the decisions the owner must make before building. Nothing was built.

**Update 2026-12-04:** the owner redirected the project: the main questions visitors ask are the rest of today, tomorrow and the week, and the aim is better predictions from ideas not yet combined, not a particular platform. The first idea tested is correcting the HRRR's position with radar (`RESEARCH.md` section 4): a small real gain at 1 to 3 hours, and a radar-to-model hand-over that beats both sources from 3 hours on. Checked against the fresher HRRR run: the gain holds. Second idea (section 5): adding the temperature error stations show now to NOAA's National Blend cuts its error by 43% at 1 hour and 19% at 3 hours at stations (23% and 13% between stations); carrying the error with the wind added nothing. Not yet built into the site.

**Update 2026-12-04 (1 km loop):** zoomed in (map zoom 6 and up) the radar loop now uses every MRMS scan of the last hour and a 1 km forecast, and plays as continuous motion. `pipeline/fine.py` writes one file per scan (`radar/v2/scan/`, written once, kept 3 hours) and one forecast file per run (`radar/v2/fcst/`, kept 1 hour) to R2: an index, then 544 px gray+alpha PNG tiles (512 px plus a 16 px apron; half-dBZ values, coverage) and a motion field. The page reads the tiles on screen by range requests, keeps the compressed tiles, makes textures a few frames ahead, smooths with a cubic B-spline and blends neighboring frames moved along the motion. The scans' motion is found between each scan and the one about 4 minutes earlier; the forecast frames use the forecast's own motion. Tested in `docs/RESEARCH.md` section 10 (the 1 km forecast is better than the 4.4 km one at 10 and 30 minutes and even at 60 to 90 minutes, held out). The old per-frame detail files (`radar/detail/`) are no longer written. Open: the 4.4 km images used zoomed out show 1.4 to 2.1 times the rain area (4 x 4 maximum); the national and regional views still step between 5-minute frames.

**Update 2026-12-05 (1 km radar):** observed frames now have 1 km detail when zoomed in (map zoom 6 and up). `nowcast.py --detail` writes each observed frame once as `radar/detail/YYYYmmddHHMM.bin` in R2 (Web Mercator tiles, zoom 6, 512 px, grayscale PNG codes; an 8-digit index length, a JSON index, then the tiles; empty tiles left out; about 0.5 MB and 60 tiles per frame on a busy day, about 0.25 s per frame), so one frame costs one write. meta.json lists the file per observed frame. The page reads the index and only the tiles on screen by range requests and colors them on the GPU through a 256-entry table; forecast frames stay at 4.4 km. The workflow deletes detail files older than three hours; the owner added an R2 lifecycle rule (`radar-1-day`, prefix `radar/`, delete after 1 day) in the dashboard on 2026-12-04 as a backstop.

**Update 2026-12-05 (site):** the forecast page replaced the map-only home page (`site/index.html`; `/preview/` now redirects to `/`). Layout: a frozen two-row header (place, alert marker, section links, settings; then today: temperature, condition, feels-like, high, low, precipitation, wind), the "what is ahead" lines (a radar line first when precipitation is here or approaching), a full-width radar map (the wheel scrolls the page until the map is clicked or Ctrl/Command is held), the hours (day chips, one strip from now to the end of the week, a week rail under it, details of the day in view) and the week for comparison (warnings, all precipitation chances, wind). Current conditions use a station only within 30 km and 300 m of the grid cell's elevation. About was rewritten to cover the forecast, current conditions and the hourly correction. The corrected hours are live since `data.weatherwatcher.net` was connected.

**Update 2026-12-04 (later):** sections 6 and 7 of `RESEARCH.md`. Combining both models (NBM and HRRR) with several groups of nearby stations in a
learned model (gradient-boosted trees) beats the single-signal corrections at every lead; between stations the error against the NBM is 27% lower at
1 hour, 17% at 3 hours, 9% at 6 hours and 4% at 12 hours. Part of that gain comes from latitude, longitude and elevation, which needs a test on
another year. Snow cover (SNODAS against HRRR snow) added nothing to the next-12-hours correction; forecast cloud cover added about 1%. Not yet built.

**Update 2026-12-04 (evening):** `RESEARCH.md` section 8: the same correction helps dew point (between stations 17% lower error at 3 hours, 12% at 6)
and wind (9% and 8%). The gust test is not valid (the observed gust is missing unless gusts are strong, which the NBM's hourly gust does not match);
gusts stay with the NBM. Site changes the same day: the map scrolls around the world without end with our data drawn once (EarthTracker's rule),
zooms to street level with house numbers, has a Satellite option (USGS imagery), more contrast up close, blue water, terrain shading, woods and
parks. `DESIGN.md` records what we compute versus what we take from NOAA, and the Today, Tomorrow, Week layout.

**Update 2026-12-04 (night):** `RESEARCH.md` section 9. The correction beats the official NWS forecast (which is itself slightly worse than
the NBM) for temperature, dew point and wind at every lead; it holds on 2024 dates never used in development, also without latitude, longitude
and elevation; 48 training days help slightly over 24; ECMWF adds under 1% and is left out of the next-12-hours correction. The Open-Meteo
ranking was stopped. Architecture decided (`DESIGN.md`, Architecture): EarthTracker's split, compute on GitHub Actions, scheduling, R2 storage,
KV and point answers on Cloudflare, target extra cost $0; the forecast frames are to be drawn in the browser from the motion field. The NBM
version 5 check on 2026 dates passed (section 9): the correction holds, and training on the current NBM version matters more than the number of
days, so the live correction retrains weekly on recent days. The owner approved building it. Built the same night (see `DESIGN.md`,
Architecture, "Built so far"): the hourly job, the weekly retraining, the R2 bucket `ww-data` with the starting model, and the Worker's
hourly schedule. **Owner steps before it runs:** (1) Cloudflare dashboard, R2, Manage API tokens: create a token with Object Read & Write
on bucket `ww-data` only; (2) GitHub repository secrets `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` and `R2_ENDPOINT` (the S3 endpoint the
token page shows); (3) paste the new `worker/index.js` into the Worker. Until (1) and (2) are done the workflows skip quietly.

## Read this first: what the owner said, and what must happen before any more building

The owner wants the best weather site there is, with no half measures. Their criticism of the first build, in their words and mine:

- EarthTracker combines GitHub **and** Cloudflare, using each for what it is good at. In this project the Cloudflare half was barely used: the Worker only starts a workflow and proxies files, and everything that should live on Cloudflare (storing and serving images, state, logic near the user) was put on GitHub (a force-pushed `data` branch read through raw.githubusercontent.com).
- The first session did not study EarthTracker end to end. It read the Worker's dispatch code and routing and reused them. It did not study how EarthTracker's Worker uses KV, its per-minute fast lane, the live buoy relay or its event detection, nor what else is in that repository, so most of what is there was not used.
- The default (GitHub) was chosen for convenience and speed of setup, not because it fit. R2 was named as an "open decision" and the cheap path was built first. The owner has to do extra work now because of that.
- The map looks soft and blocky when zoomed in, although the design promised more detail as you zoom. MRMS is about 1 km; the build pooled it to 4.4 km and draws that one image at every zoom.

**Do this before writing more code (the owner agreed this is the plan):**

1. **Study EarthTracker properly.** Read `worker/index.js`, `worker/wrangler.toml`, every workflow, the site code that consumes the data, and its docs. List each Cloudflare feature it uses (KV, cron, relay, rate rules, caching) and each good idea, and say which ones apply here.
2. **Survey the Cloudflare platform for this workload** from current documentation, not memory: R2 with a public bucket on a custom domain, KV, Durable Objects, Queues, Cron Triggers and the limits of the free plan (requests per day, CPU time), Python or container options. Decide what can run on Cloudflare and what needs real compute (GRIB decoding and optical flow need native libraries, so GitHub Actions or a container).
3. **Propose one complete architecture to the owner, get approval, then build it.** The direction already discussed: all frames and tiles in an R2 bucket served from a custom domain such as `data.weatherwatcher.net` (so browsers never go through the Worker or GitHub for data), tiled 1 km observations for real detail at local zoom, forecast frames kept smooth at 4.4 km, the Worker only for scheduling and light logic, Actions for the numerics. Measure Actions queue delay and report it.
4. Keep the owner's time in mind: they set up the Worker, DNS and secrets by hand in the Cloudflare dashboard. Give exact steps, and where the session already has a Cloudflare connection (see the environment notes) say what it can do itself, and ask before doing it.

## The owner and the two projects

- The owner is the GitHub user BobotheHutt. Two repositories matter:
  - **EarthTracker** (`BobotheHutt/EarthTracker`, earthtracker.net): a live earthquake, volcano, tsunami and space-weather site. Static GitHub Pages site, a Cloudflare Worker (`api.earthtracker.net`) and GitHub Actions data pipelines. **Weather work does not go into this repository.**
  - **WeatherWatcher** (`BobotheHutt/weatherwatcher`, weatherwatcher.net): this repository. Public. Early development.
- The weather project grew out of a discussion of what a weather site could do differently, followed by experiments on free NOAA data. All experiments are in `RESEARCH.md`; the broader idea catalogue is in `IDEAS.md`.

## State of WeatherWatcher (as of this note)

| Item | State |
|---|---|
| Repository | Public, branch `main`. |
| Site | Live at https://weatherwatcher.net (valid certificate, `www` redirects to the root). The map is the home page (`site/index.html`); About is at `/about/`. `/app/` redirects to the root. |
| Pages | Source is **GitHub Actions**. Workflow `.github/workflows/pages.yml` ("Deploy site") deploys `site/`. |
| DNS | Cloudflare. Four GitHub A records for the root plus a `www` CNAME to `bobothehutt.github.io`. |
| Worker | **Deployed by the owner** from the dashboard (pasted code, not connected to the repository) at `api.weatherwatcher.net`, with secret `GH_TOKEN` and a `*/5 * * * *` cron. Later changes to `worker/index.js` must be pasted into the Worker again. The owner reported pasting the new version that reads files by commit id; this was not verified (check that `https://api.weatherwatcher.net/v1/meta.json` contains a `rev` field). Tests: `node worker/test.mjs`. |
| Pipeline | **Running.** `pipeline/nowcast.py`, workflow `nowcast.yml`, started every 5 minutes by the Worker (about 8 s per run); publishes to the `data` branch. **This storage choice is under review (see the top of this note).** |
| Map | **Live as the home page** (MapLibre, vector basemap from OpenFreeMap). Radar images are 4.4 km (regional) and 17.6 km (national), so it is soft when zoomed in. Labels are outlined for legibility; the area outside the MRMS rectangle is tinted; coverage gaps inside the rectangle are not shown (owner's choice). Tested in a headless browser against real data; not yet checked on real phones. |
| Research | Done and documented. Results files are in `research/results/` (see below). |

Not confirmed by the owner: whether "Enforce HTTPS" is ticked in the Pages settings, and the license.

## State of EarthTracker (separate repository, for context)

EarthTracker's data pipelines are healthy as of 2026-12-03 21:40 UTC:

- Four Actions workflows (`buoys.yml`, `gauges.yml`, `magnetometers.yml`, `volcanoes.yml`) each publish a single overwritten orphan commit to `data`, `data-gauges`, `data-magnetometers` and `data-volcanoes`. Plus `pages.yml` for the site.
- **GitHub never started a scheduled run for these workflows** (zero `schedule` events, including a bare-minimum test workflow; the owner's other repository's `*/15` cron fires only every few hours). The fix, working since 2026-12-03: the Cloudflare Worker (`worker/index.js`, per-minute cron) starts each workflow through `workflow_dispatch`: buoys every 5 minutes, gauges at :05/:20/:35/:50, magnetometers at :10/:25/:40/:55, volcanoes at :10 past 00, 06, 12 and 18 UTC. The `schedule:` lines remain in the workflow files as a backup.
- The Worker needs a Worker secret `GH_TOKEN`: a fine-grained personal access token, EarthTracker only, Actions read and write. **It expires** (the owner chose a date; ask what it is). When it expires the data branches stop updating and the site falls back to the browser's direct feeds. The fix is a new token saved over the secret in Cloudflare.
- All five workflows use Node 24 action versions (`checkout@v5`, `setup-node@v5`, `upload-pages-artifact@v5`, `deploy-pages@v5`).
- Pages deploy there uses a per-attempt artifact name (`github-pages-${{ github.run_attempt }}`) to avoid the "multiple artifacts named github-pages" error on re-runs.
- Open items on EarthTracker (none urgent): an optional GitHub support ticket about the zero scheduled runs; the browser's per-buoy fallback trips a Cloudflare rate-limit rule (30 requests per 10 s), which slowing the fallback or loosening the rule would address, probably unnecessary now that the data branches are fresh; an optional on-site stale-data warning; the coastal-gauge layer and the GUARDIAN relay are untested against a live qualifying quake; `worker/wrangler.toml` says `*/5` for the cron while the live dashboard cron is per-minute (dispatch timing works with either).

If asked to put a handoff in EarthTracker, ask first; the owner said nothing from the weather work should go there.

## Decisions made

- **Scope:** United States first. MRMS covers the contiguous US. Global is a later question (no free global radar; alerts are fragmented by country).
- **Data:** NOAA MRMS merged reflectivity composite (`noaa-mrms-pds` on AWS) is the radar source. Delay of a few minutes is acceptable to the owner ("live enough").
- **Method:** the default nowcast is the tracing + light blur + probability-matching method (`trpm`, c = 0.04): comparable to the pysteps S-PROG tool and about 60 times faster. The gradient-boosted correction (`hgb`) is the upgrade path, after training on all hours and about two years of data and re-tuning to bias near 1.
- **Supplements** (surface stations, lightning, satellite, terrain, GPS water vapour) are tested as ablations on top of the radar baseline, one at a time, not as stand-alone detectors. The first stand-alone test (surface pressure array) was the wrong framing; see `RESEARCH.md` section 2.
- **Pipelines are triggered by the Cloudflare Worker**, not by GitHub `schedule:`.
- **Superseded:** the earlier decision to serve files from a `data` branch through the Worker. Replace it with R2 after the architecture review above.
- **Map design (owner decisions):** the whole US is the first-visit view; zooming out omits data and zooming in adds detail (the in-detail part is not built yet); the area outside the radar rectangle is tinted and gaps inside it are not shown; American English spelling; plain site copy with no defensive statements about what the site does not do (no privacy or no-ads claims); no test results on the site.
- **Forecast frames** stay smooth at 4.4 km; only observations get the 1 km tiles.
- **Evaluation rule:** development dates are the 8th and 22nd of each month in 2025; the 15th is held out and must not be used for tuning. Report CSI with FSS, POD, FAR and bias, with bootstrap intervals over dates.
- **Site copy:** plain, scientific, no test results on the public site, disclaimer matches the README.

## Next steps (in order)

**Done 2026-12-09 (was the owner reminder for 2026-12-21):** the training gate in `pipeline/train.py` (the newest week held out; a variable's
model is replaced only if the new one beats the live model and the NBM with an interval that excludes zero) and the daily scoring of the
published correction (`pipeline/score.py`, `score.yml` at 13:20 UTC; `hourly.py` now stores the published values at the stations in the
archive). See `docs/DESIGN.md`, "Training gate" and "Daily scoring". The first retraining that can run is Monday 2026-12-21 03:10 UTC; its
gate report will be in `models/gate/20261221.json` and in the job summary.

1. The architecture review and approval described at the top.
2. Build the approved storage and serving (R2 or what the review decides), then 1 km tiled observations so detail increases with zoom.
3. Look at the site on real phones and fix what is found. Known rough edges: motion arrows from the raw smoothed flow are noisy at the edges of echoes; the national level is a block maximum and may want a gentler look; horizon is 90 minutes because verification covers 15 to 90; the pipeline re-downloads 13 frames each cycle; the 2.2 km or 1 km local level is not built.
4. Model work (phases 2 and 3): train `hgb` on all hours and about two years; add time of day, month and terrain height; add GOES cloud-top cooling and GLM lightning; keep each only if it beats the baseline on held-out data. Score against rain gauges and arrival time at a point, and against NOAA's own nowcast products in the same bucket (`ANC_*`, not yet looked at).
5. Alerts, observed-vs-forecast and trust indicators (phases 4 and 5 in `DESIGN.md`).

## Verified-reachable data (from this container)

- `noaa-mrms-pds.s3.amazonaws.com` (list and download, virtual-host style URLs). Files about every 2 minutes, about 1.45 MB gzipped. Other products in the bucket include `ANC_ConvectiveLikelihood` and `ANC_FinalForecast` (not inspected), echo tops, and QPE.
- `noaa-goes18.s3.amazonaws.com` (listing worked; `GLM-L2-LCFA` lightning is netCDF4). Needs `netCDF4`.
- Iowa Environmental Mesonet: `cgi-bin/request/asos1min.py` (1-minute ASOS), `cgi-bin/request/asos.py`, `geojson/network/<NET>.geojson`, and 5-minute radar composite PNGs at `archive/data/YYYY/MM/DD/GIS/uscomp/n0q_YYYYMMDDHHMM.png`.
- `api.weather.gov` stations endpoint worked. `aviationweather.gov` returned 502 once.
- GitHub's REST API for **repository-scoped** paths works through `gh api`. Blocked in this environment: GraphQL, the Pages API, Actions permissions and secrets, the users API, and the releases API of other repositories.
- Action versions and runtimes: `git ls-remote --tags https://github.com/actions/<name>.git` and the raw `action.yml` (`using: node24`) work when the releases API does not.

## Lessons and pitfalls (made in this project; do not repeat)

- **Re-run a workflow run by its workflow name, not "the latest run".** In this repository the latest run can be GitHub's automatic "pages build and deployment" (Jekyll) run. I re-ran that by mistake and reported it as the deploy passing. Always filter by `name == "Deploy site"`.
- When Pages is first enabled with the default source, GitHub runs its own Jekyll build and serves the README. The Actions deploy replaced it once the source was "GitHub Actions" and the right run was re-run. The URL path is case-sensitive: `/WeatherWatcher/`.
- `deploy-pages` can fail once with "No artifacts named ... were found" right after upload; the artifact exists a moment later. A re-run fixes that kind of failure; the 404 "Ensure GitHub Pages has been enabled" error means the Pages setting.
- 1-minute ASOS wind data contains sensor spikes (109 to 125 kt next to a 15 to 20 kt gust). Drop wind more than 8 kt above the gust, then apply a 3-minute median. Without this the first analysis scored glitches as storms.
- The first stand-alone surface-array test compared the wrong things. The question is what a sensor adds to a radar baseline.
- Pixel-level CSI overstates gains compared with neighborhood FSS. A model tuned to maximize CSI over-forecasts (area bias 1.30 for `hgb`). Always report bias, FAR and FSS next to CSI.
- Do not tune on held-out dates. Say which dates were used for what.
- The `sleep` command is blocked in this environment; wait with the Monitor tool and an until-loop. Background commands that exit non-zero (such as `grep -c` with no matches) make a Monitor report "failed".
- `python -I` ignores the script directory, which breaks local imports. The research scripts are trusted code; run them without `-I`, but pass untrusted downloads only as data.
- Commit identity: set the repository's local identity to the owner's account. The clone's default `Claude <noreply@anthropic.com>` credits commits to an unrelated GitHub account.
- Do not edit when the owner is only discussing. Do not paste a result from memory when it can be run. Report failures plainly. The owner reads closely.
- **raw.githubusercontent.com ignores the query string for caching.** A changing `?cb=` does not bypass its 5-minute cache (tested: different values returned the same cached object). Read files by commit id instead (see DESIGN.md, Decisions). Verify cache assumptions with `curl -D -` and the `x-cache` and `source-age` headers before building on them.
- Check the owner's browser console output when they report a problem. `ERR_NAME_NOT_RESOLVED` for the API host meant their resolver had cached the missing name before the record existed; it cleared on its own. The owner's ad blocker blocks some third-party requests (harmless).
- Use American English spelling.
- **Study the sibling project before designing.** Reusing one part of EarthTracker because it was familiar (and not understanding the rest) led to the wrong architecture. Read it end to end, then choose the best tool for each job, and say when a default is only a convenience.
- **Do not build on an untested premise.** The branch-path cache assumption (query strings bypass the cache) was wrong; test with headers first.
- **After the owner finishes a step on their side (DNS, deploys, secrets, schedules), wait.** Do not poll straight away; the owner called this out. State a realistic wait or wait for their go-ahead.
- **Owner feedback on site copy:** statements about what the site does not do (no tracking, no ads, privacy reassurances) read worse than silence and were removed. Do not add them.
- **Brave Shields (Aggressive by default for this owner)** can look like a broken site. In this case the failure was a stale DNS lookup in the browser that cleared when Shields was toggled; the site was not at fault. Ask for the Network-tab error before changing code.
- **Privacy hook:** a command that names the owner's email address is refused. The repository's local git identity is already the owner's; commit without `-c user.email`.
- The sandbox proxy port can change when a session resumes (it was 35329, then 32901); read `HTTPS_PROXY` from the environment before launching a browser with a proxy.
- Never put the owner's tokens, account identifiers, location or email addresses in files or requests. The commit email already visible in this repository's history is the owner's own, kept for consistency with EarthTracker.

## Environment notes

- The session runs in an ephemeral cloud container. Things worth keeping go into the repository. Downloaded frames (several GB) and the Python virtual environment lived in the session scratchpad and will not survive; the small results files are in `research/results/`.
- `research/results/` holds `results*.json` (contingency counts per method, lead, threshold, region and date), `stations.json`, `loo.csv`, `targets.csv`, `warnings.csv` and `arrivals.json`. The trained `hgb` model (4.9 MB) was not committed; `python3 hgb.py train` rebuilds it in about a minute once the dev frames are downloaded.
- Check the held-out table without downloading anything: `WW_DATA=research/results python3 research/compare.py resultsA.json,resultsAown.json,resultsAhgb.json,resultsAsprog.json dis4s 'sprog;trpm@{"c":0.04};hgb;persist'`.
- The previous session's full transcript was at `/root/.claude/projects/-home-user-EarthTracker/33592205-ff9c-5530-97ef-75b7d9528b1f.jsonl` inside that container; do not rely on it being there.
- Tools used and installed in the session: Python 3.13, numpy, pandas, scipy, pillow, opencv-python-headless, pygrib, scikit-learn, pysteps, netCDF4. Four cores and 15 GB of memory were enough.
- The session proxy may inject Cloudflare credentials limited to the R2 API path of the owner's account (see the session's own instructions for what is allowed). That could create a bucket or attach a custom domain, but not Workers bindings or the S3-style access keys the pipeline would need; ask the owner before using it. Do not commit account identifiers.

## Open questions for the owner

1. License (none chosen).
2. Approval of the architecture the review produces.
3. Location handling beyond browser geolocation and place search.
4. Alaska, Hawaii and Canada.
5. Terms of use for every data source before launch.
6. The expiry date of the `GH_TOKEN` secrets (EarthTracker and WeatherWatcher), and calendar reminders.
