# Teaser: a 30-second film of what the room built

Reads the Workshop Studio wall, runs the newest apps (one per person) offline with their data, screenshots each as it opens and after one search, and makes a 30 s, 1920×1080 film: title card, the apps with a slow push-in and a caption (title, model, builder's name when the wall has one), end card ("Retrieve, don't generate."), burned-in captions, narration, a synthesized music bed ducked under the voice, about -14 LUFS. Apps built on a participant's own file (`own_*`) are skipped. Apps that throw on open are logged and skipped.

Needs only `python3` with `playwright`, `httpx`, `numpy`, plus `ffmpeg` (all present on this laptop). Chrome is used if Playwright's Chromium is missing. Nothing is read from outside the repo. Seat codes are used in memory to pick one app per person and are never printed or written.

## The day

```bash
cd workshop-studio
# during the class: remake the teaser as apps arrive (first app, then every 3 more); scratch voice
python3 tools/teaser/teaser_watch.py --course geneva --day 2026-12-04 --label "Geneva" --date-text "4 December 2026"

# at the end: one run with the real voice, then put it on the server
python3 tools/teaser/teaser_watch.py --final --voice eleven --upload \
    --course geneva --day 2026-12-04 --label "Geneva" --date-text "4 December 2026"

# or a single run by hand (no watching, no upload)
python3 tools/teaser/make_teaser.py --day 2026-12-04 --label "Geneva" --date-text "4 December 2026" --voice eleven
```

Result: `tools/teaser/out/teaser-<time>.mp4` and `tools/teaser/out/latest.mp4`. Options: `--max-apps 5`, `--course` (only used once the wall has a `course` field; until then it is ignored with a note), `--day` (repeatable), `--out`, `--keep` (keep screenshots and frames in `out/work-*`).

`--upload` runs `ssh amuvmuser@150.254.115.204 mkdir -p …/server/state/teaser` and `scp`s `latest.mp4` to `/home/amuvmuser/workshop-studio/server/state/teaser/latest.mp4`. It needs your ssh key; the studio endpoint `/studio-api/teaser` has to serve that file.

## The projector page

`site/teaser.html` plays the video full screen on a black page: click or `F` toggles full screen (first click also turns the sound on; the video starts muted because browsers require that), `R` restarts, space pauses. It loads `https://150.254.115.204/studio-api/teaser`, or `?src=<url>` (e.g. `?src=../tools/teaser/out/latest.mp4` from a local server started in the repo root). If the video is missing it shows "The teaser is not ready yet" and retries every 30 s. When the server's file changes (ETag / Last-Modified, a HEAD request every 30 s) it shows "New version: click to reload" and does not reload by itself.

## Cost (ElevenLabs)

Six lines, about 400 characters (a few hundred; the run prints the exact number). A cached line costs nothing: takes are stored in `tools/teaser/cache/`, named by a hash of voice, model and text, so rerunning with the same lines and `--voice eleven` sends 0 characters. Any change to a line (a new name, a new count) sends that line again. The `scratch` voice (macOS `say -v Daniel`) is free and is the default: use it for every test. Voice id `JBFqnCBsd6RMkjVDRZzb`, model `eleven_v4`, key `ELEVENLABS_API_KEY` from `~/.env`.

Timing: the voice is trimmed of silences and sped up to at most 1.15x to fit 30 s; if it still does not fit, a warning is printed.

## Test on the Venice apps (no network cost, scratch voice)

```bash
python3 tools/teaser/make_teaser.py --day 2026-11-13 --label "Venice" --date-text "13 November 2026" --voice scratch --keep
```

About two to three minutes. Frames to look at: `ffmpeg -i tools/teaser/out/latest.mp4 -vf fps=1/5 tools/teaser/out/check/f%02d.png`. Then `python3 -m http.server 8000` in the repo root and open `http://localhost:8000/site/teaser.html?src=../tools/teaser/out/latest.mp4`.

## The closing film (90 s, made in the break)

`make_film.py` makes a 90-second film of what the room built, for the end of the day. It runs on the same engine as the teaser (HTML frames, Playwright, ffmpeg). A narrator reads `film90/narration.txt` (each line has its time and what is on screen; edit the text there), with burned-in subtitles; the music is made in code at 120 BPM and steps back under the voice. The film has these parts:

| Seconds | Part | Made from |
|---|---|---|
| 0–8 | **1991.** A page with no styles types the narration's first line ("In 1991, near Geneva, the first web pages had no styles at all…"), then the opening tool without its styles, as the studio's "View as 1991" shows it, then the tool with its own look. | The opening tool |
| 8–24 | **The seven steps.** The studio's progress bar (Data, Prompt, Plan read, Plan approved, App built, Tested, Improved) fills as the screen of each step passes. | `site/step-by-step/img/` |
| 24–37 | **One tool.** A moving camera: it types the query, zooms on the count, opens the paragraphs tab if there is one, zooms on the first citation and clicks Copy citation. Then that paragraph as the file stores it, with its symbol, paragraph number and link. | Its shots; `site/data/gc.json` |
| 37–56 | **The room and the three principles.** The tool becomes 1 of 4 tiles, then 1 of all, then every other tool runs the same query; as the narrator says each principle (No answer is generated · The paragraph is the unit · One click from the source), it appears as a big numbered caption, and the camera shows the count, the paragraph or the symbol. If every tool showed the same count, the grid says so, with the principles under it. | Every app's shots |
| 56–74 | **The day in numbers.** Up to five cards, in the narration's order: tools by model with the median time of a new tool, plans changed (or answers from the models), minutes from choosing the exercise to a working tool (median), paragraphs searched by every tool, tools built. A card with no data is left out. | `stats.json` (`tools/day_bundle.py`); the wall |
| 74–90 | **Credits and the end.** Each tool's title with its builders' signature and model (no signature: the model only), then "Find it. Cite it. Check it.", the three principles, the place and date, an optional thanks line. | The wall |

The narration takes the day's data: `{names}` (the opening tool's signature, "&" read as "and"; an unsigned tool: "This one finds…") and `{n}` (tools on the wall); `--pairs` keeps "Working in pairs". The voice (`--voice`): `eleven` is ElevenLabs, voice Sarah (Eleven v4, stability 50 %, similarity 75 %, as the landing page's film), at `--tempo 1.2`; it needs a working `ELEVENLABS_API_KEY` in `~/.env` (the key there was refused on 25.11.2026: "Invalid API key"). Takes are cached by their text in `cache/`, so on the day only the two lines with the day's data cost characters. A folder (`--voice path/to/folder`) takes lines recorded by hand in ElevenLabs' website, `v01.mp3` … `v09.mp3`, one per spoken line in order. `scratch` is the free macOS voice, for tests (its first line can take minutes while macOS starts its speech service). `none` leaves the voice out.

### In the break

```bash
cd workshop-studio
# 1. the day's logs and numbers: events, usage, server log, wall, feedback, stats.json (seat codes replaced by S01, S02, …)
python3 tools/day_bundle.py --day 2026-12-04 --course geneva
# 2. run every app of the wall and take its shots; ranks them for the opening (about 20 s an app with the checks)
python3 tools/teaser/make_film.py capture --day 2026-12-04 --course geneva --files gc
# 3. open out/film-<time>/contact.html: pick the opening tool (ask its builders), note any app to leave out
# 4. render (about a minute and a half) and put it on the projector page
python3 tools/teaser/make_film.py render tools/teaser/out/film-<time> --hero <id> --label Geneva --pairs \
    --voice eleven --thanks "With thanks to …" --upload
```

Stop `teaser_watch.py` before `--upload`: both write the server's one video (`/studio-api/teaser`), which `site/teaser.html` plays. Without `--upload`, play `tools/teaser/out/closing-film-latest.mp4`. The query typed into every tool is `toys` (five paragraphs of the CRC's General Comments, none with a numbering problem); `--query` changes it. `--hero auto` takes the first of the contact sheet. `--exclude id,id` leaves apps out. `--music FILE` uses a prepared track instead of the code's. `--data-only` writes `data.js` and stops: open `out/film-<time>/film/index.html?t=40` to see a frame.

If anything fails: the 30-second teaser (`out/latest.mp4`) or the last rehearsal film.

The network: the wall and the app pages come over HTTPS. `day_bundle.py` needs the admin key (the `STUDIO_ADMIN_KEY` variable, or it reads it over ssh) and ssh for the usage table and the server log; `--upload` needs scp. If a guest network blocks ssh (port 22), set `STUDIO_ADMIN_KEY` in the shell before the break, and the bundle still gets the events and the numbers; play the film from the laptop instead of uploading it.

### What it keeps, for later

Every capture folder (`out/film-<time>/`) keeps `wall.json` (the wall as it was frozen), `capture.json` (each app: shown or skipped and why, its page errors, how the query ran, the count and citation it found, its bake-off checks, seconds), `contact.html`, `film.log` (all output) and `render.json` (each render's choices and timings). `tools/out/days/<day>-<course>/` keeps the day's `events.jsonl`, `usage.csv`, `server-log.jsonl`, `wall.json`, `admin.json` (with feedback), `report.txt` (`tools/events_report.py` plus summaries) and `stats.json`. All of it is under `tools/out/` or `tools/teaser/out/`, which git ignores.

### Rehearsal on Venice's verbatim finders

```bash
python3 tools/day_bundle.py --day 2026-11-13 --course venice
python3 tools/teaser/make_film.py all --day 2026-11-13 --files gc --label Venice --stats tools/out/days/2026-11-13-venice/stats.json
```

Rehearsal of 24.11.2026 on this laptop: 13 of 13 apps ran; each found the five `toys` paragraphs and a citation (the counts were found on the first view, the citations on the paragraphs tab). Capture with the checks took 4 min 7 s (about 19 s an app); a render took 75–97 s; the film is 90.0 s, −14 LUFS, 54 MB. With 15 apps, count on about 5 minutes for capture and 2 for the render.

## Files

`make_teaser.py` (everything), `teaser_watch.py` (polling, `--final`, `--upload`), `film/` (HTML film: `index.html`, `engine.js`, `film.js`, fonts; `data.js` and `shots/` are generated per run), `out/` and `cache/` (generated, ignored by git). The film is a pure function of time (`window.seek(t)`), as in the garage film studio. The closing film: `make_film.py` and `film90/` (`index.html`, `film.js`; it borrows `film/engine.js` and the fonts at render time).
