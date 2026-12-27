# WeatherWatcher: notes for Claude sessions

Start with `docs/REDESIGN.md` section 0, "Start here": it names the current step and exactly what to read for it (about 450 lines). Read the
other documents only when that section or the task names them; `docs/RESEARCH.md` (over 2,000 lines) is read one section at a time.
`docs/HANDOFF.md` holds the history, the state of everything built and the lessons; read its first paragraphs and look up the rest as needed.
Reading every document at the start fills the session's context before the work begins.

## What the owner wants (read before anything else; it overrides any plan or rule in the documents)

- The redesign (`docs/REDESIGN.md`) is about consistent information (no display contradicts another) and efficiency. It is not a
  redesign of how the site looks.
- Do not change the site's look or layout (buttons, sections, layers, wording, layout) unless the owner asks, even when a document says
  to. Ask first, with a picture.
- **Never remove anything without asking first.** That is code, files, data fields, pages, features, checks and old or "unused" leftovers. Before asking, list exactly what would go and everything that uses it, found by searching the whole repository
  (pipeline, worker, site, workflows, checks), not from memory. "Nothing uses it" is said only after that search. Replacing something with its new version is part of the work, but say what the old one was and what else used it. (The owner, 2026-12-26: a field called unused was
  taken out on 2026-12-23, and the snow forecast maps stood still for three days.)
- Weather is a gray area: chances and degrees, not yes-or-no cutoffs. Smoothing and motion on the map stay.
- A test result that undercuts an owner decision goes back to the owner, stated plainly with what visitors would see.
- A fix for something failing on the live site goes to main once the owner has said to make it.
- **Do not fix again what is fixed.** `docs/REDESIGN.md` section 0 lists what is settled, Alaska, Hawaii and Puerto Rico first: do not audit, refit or rebuild it unless the owner reports something, the alarm or the daily scoring does, or the owner asks. When a piece of work is done, say so and stop; do not end every message with
  another thing to do. (The owner, 2026-12-27: "you have been adding the same things over and over and over again".)
- `docs/AUDIT3.md` (2026-12-22) explains why these are written here.

## Project

A static weather site (weatherwatcher.net, GitHub Pages) plus pipelines that publish small files, triggered by a Cloudflare Worker. The first product is a radar-based nowcast built from NOAA MRMS. Sibling project: EarthTracker (BobotheHutt/EarthTracker), whose Worker-to-Actions pattern this repository reuses.

## How to approach this project

- The goal is the best weather site there is, with no half measures. Do not take the convenient default. For each part, find the best option, say what it is and why, and say plainly when something is only a stopgap.
- Before designing, read the sibling project (EarthTracker) end to end and use the good ideas there: it combines GitHub (builds, heavy jobs) and Cloudflare (Worker logic, state, relay, edge caching) and each does what it is good at. Do not reuse only the familiar part.
- Check premises with a test before building on them (cache behavior, limits, what a service really does).

## Working preferences (from earlier sessions on EarthTracker and this project)

- When the owner is discussing or asking a question, answer it. Do not edit files until they say to.
- Wait for a go-ahead before changing a workflow, the Worker, or the site.
- After the owner says a step on their side is finished (DNS, deploys, secrets, schedules), do not check at once. These take minutes: wait for their go-ahead or state a realistic wait before checking, and do not spend requests polling early.
- Do what the owner asks and nothing more. The owner checks the live site; do not check it or wait on deploys unless asked.
- Use American English spelling (color, neighborhood, license, analyze) in everything written for the owner and in the repository.
- Run things and report what happened, including failures and skipped steps, in plain terms. The owner checks details and has caught inconsistencies; state what was done and what was not.

## Site copy

- Plain, scientific wording. Do not use casual phrasing or slang.
- Welcome text is short.
- Do not put test numbers or "tested on N cases" on the public site. Results belong in `docs/RESEARCH.md`.
- Do not describe an experimental component as proven. Keep the disclaimer consistent between the site and the README.
- Do not add instructions about how to use tabs or similar filler.
- Do not add defensive statements about what the site does not do (no ads, no tracking, no accounts, privacy reassurances, "we do not collect..."). Say nothing unless it is something the visitor needs to use the site. Exception approved by the owner: the About page's Privacy paragraph (no accounts and no cookies, what is saved in the browser, where the location is sent, and that visit statistics come from Cloudflare Web Analytics). Keep it true to what the site does.

### The About page (the owner's wishes; read all of this before touching or judging the page)

**What it is for: it sells what we do.** It is where the owner brags about the methods behind the site. It is not documentation, not a change log and not a list of facts to keep from being false.

**Every feature has two parts, always in this order:**

1. **The simple part.** The feature's name, one short line, then one or two sentences that anyone understands at a glance. Vague is fine; no jargon and no explaining how it works.
2. **The brag.** "The method:" and one quick phrase of about ten to fifteen words, made of the real technical names of the methods we use. It should sound impressive and be exactly right. No explaining.

The model to copy (the radar map, approved by the owner 2026-12-24):

> Storms glide across the map in one smooth motion, and new radar fades in while you watch. We add the light rain and snow radar misses, and fade echoes that don't appear to reach the ground.
>
> **The method:** GPU-accelerated semi-Lagrangian advection, motion-vector frame synthesis and sparse-tile rendering of 1 km MRMS radar.

**When something new is built or the site changes, ask two questions, not one:**

1. Is any line now untrue? Fix it.
2. **Did we build something worth bragging about that the page does not brag about?** If so, propose a new simple part and a new method phrase, without being asked. "Nothing on the page is false" is not an answer to "is the page right?".

**How to write the brag:** list the methods really used in the new work, read from the code, not from memory. Take the two to four most impressive. Give each its proper technical name (what an engineer or scientist would call it). Join them in one phrase, with what they work on at the end. Check that every
term is literally true of the code. A method that another feature already brags about can be left out.

**Mistakes made on 2026-12-24, not to be repeated:**

- After the radar was completely rebuilt, saying that the page was correct because no line was false.
- Proposing a four-sentence simple part. One or two sentences.
- Then adding only "real-time GPU" to the old phrase. The brag names the new methods.
- Making the owner explain the page again. Everything needed is here.

**Other rules:**

- Natural and plain, for people. No AI word salad. Every word is true. Correct comes before short: use more words only when it would otherwise be wrong.
- Say what the site does. Do not list weaknesses, limits or what it misses: a search engine quotes them as a bad review. If it cannot do something, simply do not claim it.
- Do not repeat what the site itself shows, such as the map's legend.
- Leave the entries of features that did not change alone, unless something is really wrong. Some older entries are longer than this; that is not a reason to write long ones, and not a reason to rewrite them unasked.
- "How it is tested" names the methods and states the comparisons in words, without numbers or definitions; keep it true to `docs/RESEARCH.md`.
- The Privacy paragraph and the safety notice at the bottom stay.
- Show the owner the new wording before pushing it: only the wording itself, as it will read on the page, not an essay about it.

## Engineering rules

- Design comes first, and no shortcuts. Nothing on the page may contradict anything else on the page: for each quantity, place and time there is one value, and every display reads it (`docs/CONSISTENCY.md`). A known break of this or any other rule is never left in place as a documented stopgap: stop and tell the owner, with the fix, before building anything else. When two rules pull against each other, ask the owner; do not pick one quietly.

- A component ships only if it beats the baseline on held-out data with a bootstrap interval that excludes zero. Report neighborhood skill (FSS), POD, FAR and bias next to CSI.
- Never tune on the held-out dates (the 15th of each month in 2025). Development dates are the 8th and 22nd.
- Public-sensor data needs quality control. 1-minute ASOS wind data contains spikes of 109 to 125 kt next to a 15 to 20 kt gust; drop wind more than 8 kt above the gust, then apply a 3-minute median.
- GitHub's `schedule:` trigger is not reliable here (see `docs/DESIGN.md`). Start pipelines from the Cloudflare Worker with `workflow_dispatch`.
- Use the current action versions (`checkout@v5`, `setup-node@v5`, `upload-pages-artifact@v5`, `deploy-pages@v5`); older ones run on Node 20.
- Commit identity is the owner's account. Do not leave the default `Claude <noreply@anthropic.com>`, which GitHub credits to an unrelated account.
- Do not create pull requests unless asked.
- Do not commit downloaded data, model files or `.env` files. Scripts re-fetch from public sources.

## Running the research code

`export WW_DATA=$PWD/data` and run the scripts from `research/` (see the end of `docs/RESEARCH.md`). Four cores and about 15 GB of memory are enough; frames need about 8 GB of disk.
