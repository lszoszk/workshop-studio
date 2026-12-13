<h1 align="center">Workshop Studio</h1>

<p align="center">
A chat that writes small web apps over UN human rights data, built for hands-on workshops on AI for human rights professionals.
</p>

<p align="center">
<a href="https://lszoszk.github.io/workshop-studio/?course=demo"><b>Try the demo</b></a> ·
<a href="https://lszoszk.github.io/workshop-studio/gallery/?via=replay">Gallery</a> ·
<a href="#run-it-locally">Run it locally</a> ·
<a href="LICENSE.md">Licence</a>
</p>

<p align="center">
<img src="docs/media/app.gif" width="960" alt="The studio builds a Verbatim finder from an approved plan: the code streams in, the app opens, a search for &quot;right to be heard&quot; child finds 61 paragraphs of General Comments, one goes to the draft list, and the view switches to the code the model wrote.">
</p>

Many of us lose hours on searching UN documents, for instance when looking for what a treaty body said on an issue, or checking whether a recommendation was really addressed to a given state. In the studio, participants describe in plain language a small tool for such a task, a model writes the code, and the code runs in their browser on the full dataset. Thus, generative AI writes the tool which shortens the way to the sources, and each finding links to the document and paragraph it comes from (reading those sources and judging them stays with the participant).

The studio (called *Garage Research* in the browser) was built for the hands-on sessions of *AI for Human Rights Professionals* (Geneva Human Rights Hub, ITU, 4 December 2026, Sessions 7 and 8). Earlier versions ran at the Global Campus of Human Rights in Venice (November 2026), and the Geneva exercise is also used in a class at Adam Mickiewicz University in Poznań. The [demo](https://lszoszk.github.io/workshop-studio/?course=demo) is the one-session exercise of the Geneva training, with answers recorded beforehand with Claude Sonnet 5.5, so it needs no account and calls no model.

## How a session goes

<p align="center">
<img src="docs/media/plan.gif" width="960" alt="The demo from the data card to the plan: the participant writes migrant workers as their field, puts the prompt in the message box and sends it; the planner's log streams on the stage; three question cards get their recommended answers; the plan appears on the right with the Build from this plan button under it.">
</p>

The bar at the top counts seven steps, and the chat suggests the next one:

1. *Data*: the chat opens with the file, before any prompt. *Look inside the file* shows its records and fields (in the demo, the General Comments of ten treaty bodies, 7,304 paragraphs).
2. *Prompt*: *Write your prompt* gives five paragraphs to read, change or switch off (goal and why, before you build, limits, what done looks like, what to check before finishing) and one line for the participant's own field.
3. *Plan read*: a planner looks at the data and at the reference shelf (offline copies of good-practice pages, e.g., the Dag Hammarskjöld Library on citing UN documents), writes a log of what it did and why, and asks three questions (what counts as a match, how a citation reads, which results come first).
4. *Plan approved*: the plan composed from the answers goes on the stage. The participant reads it, asks for a change in their own words or builds from it.
5. *App built*, *Tested* and *Improved*: the model writes the app, the app runs on the whole file, and the chat lists what to check (for instance, whether a copied citation has the symbol and the paragraph number).

In the demo, the planning session is a replay of one recorded beforehand with Claude Fable 5.1, and the chat says so. Recorded mode builds an app only from the recommended answers, while the other answers show their plan. Moreover, *App / Code* switches between the app and what the model wrote, *Save as file* gives a single HTML file that opens with a double-click (also offline), and the *Take-home kit* puts every workshop request, the data and the participant's apps in one file for their own chatbot.

## Look inside

<p align="center">
<img src="docs/media/look.gif" width="960" alt="Look inside, Run it three times: the studio opens the app three times and the three runs show the same numbers. Then What left this laptop lists what a live model would get (the message, the plan and three reference excerpts) and what stays in the browser (the whole file of 7,304 paragraphs).">
</p>

The studio is built to make four things visible while participants work, all under *Look inside*:

- **Where the model is and where the script is.** *Layers* colours what the model wrote once, what the code computes from the data every time, and what a model produced while the app ran. *Run it three times* shows that the app gives the same result three times; *Ask the model directly* (Session 8) shows that the model, asked the same question without the data, does not.
- **What leaves the laptop.** The model receives the participant's words, the studio's instructions, a description of the data and three sample records. The full datasets stay in the browser. *What left this laptop* lists every request, what was sent and what was not.
- **Who runs the model.** Participants choose a European, US or Chinese model, and see who made it and whose servers run it. Every request is pinned to one provider with zero data retention.
- **What still works offline.** *Cut the model link* (Session 8) cuts the model, and the app keeps working. *Save as file* gives a single HTML file that opens without internet.

The public demo keeps *Look inside* off (`"look": false` in `site/courses/demo/course.json`). For this reason, the menu was switched on only for the recording of the clip above.

## Same plan, different models

<p align="center">
<img src="docs/media/gallery.gif" width="960" alt="The gallery: tabs for four workshop apps, cards for Claude Sonnet 5.5, Mistral Large 3 and GLM-5.3 with their checks, lines and cost, and the dashboard of UN recommendations for Kenya that Claude Sonnet 5.5 built, opened on the full data.">
</p>

The [gallery](https://lszoszk.github.io/workshop-studio/gallery/?via=replay) shows what each model built from the same plan. Each model got exactly what the studio sends (the plan, the studio's instructions, a description of the data and a few sample records, never the data itself), and the apps run there on the full data for Kenya. Although the checks are automatic, how good an app is remains the participant's call. The 334 builds of three models are summed up on one slide, which shows how often each model built a working app (the so-called 'jagged frontier' of Dell'Acqua et al., [doi:10.1287/orsc.2025.21838](https://doi.org/10.1287/orsc.2025.21838)).

## Run it locally

```bash
python3 -m http.server 8766 --bind 127.0.0.1 --directory site
```

Open `http://localhost:8766/?course=demo` for the demo, or `http://localhost:8766/?via=replay` for recorded answers in any course. For live models, run the server locally (`server/RUNBOOK.md`) and open `http://127.0.0.1:8766/?api=http://127.0.0.1:8011/studio-api#s=CODE` (`?api=` is honoured only on a local page, for a local server).

Other switches in the address:

- `?via=<route id>` forces a route, and `#s=CODE` passes a seat code.
- `?stage=s8` opens Session 8, and `?wall=1` shows the app alone, for the projector.
- `?planpace=20` plays a planning session's notes in 20 seconds instead of two minutes (for rehearsals, while the tests use 1).
- `?reset=1` clears the work saved in this browser and starts again.

After changing `studio.css`, `studio.js` or `preview-doc.js`, bump the `?v=` date on their links in `index.html` and `gallery/*.html`, so no browser keeps an old copy.

The browser tests in `tests/e2e/test_studio.py` use the event courses, so they need the private repository of the events' packs checked out next to this one (or `STUDIO_PACKS=path`) and are skipped without it. `tests/e2e/test_demo.py` tests what this repository serves alone:

```bash
python3 -m pytest tests/e2e/test_demo.py -q
```

## Layout

```
site/                  the studio (GitHub Pages): index.html, studio.js, runtime.js, config.json
site/data/             data pack, schema.md, samples.json, system_prompt.md, prompts.json
site/replay/           recorded answers for the no-model fallback
site/gallery/          the same plans built by different models, with their checks
site/courses/<id>/     course packs: course.json (what differs between courses; see the comment above CFG in studio.js).
                       This repository has the demo; the events' packs live in a private repository and are served
                       only by the studio's server, which lays its site/ over this one (server/deploy.sh)
server/, worker/       the proxy to OpenRouter (VM) and its Cloudflare stand-in
docs/api-contract.md   the contract between the studio and both servers
docs/media/            the GIFs of this README (tools/readme_media.py)
tools/check_packs.py   checks the course packs of the site as served (the deploy runs it)
tools/build_data.py    rebuilds site/data from UHRI+, the UN Human Rights Database and HRC votes
tools/bakeoff.py       every model on every workshop prompt, scored in headless Chrome
tools/make_seats.py    seat codes and printable badge cards (tools/out/, git-ignored)
tools/wiki_probe.py    uses a built research wiki as a participant would: a concept, a PDF link, a summary
tools/briefing_probe.py  tests a built briefing checker on a briefing with planted errors
tools/draft_plans.py     drafts the plans for the four workshop apps (Fable 5.1), or writes their briefs
tools/readme_media.py    records the GIFs of this README from the demo
```

## Data

- UHRI+: the OHCHR Universal Human Rights Index, cleaned (one file per country).
- General Comments: the UN Human Rights Database, paragraph by paragraph.
- Human Rights Council recorded votes since 2021.
- Raw PDF text: CESCR General comment No. 27, 20 pages exactly as `pdftotext` gives them, with the reference (90 paragraphs, 141 footnotes) for the extraction exercise.
- Library: neurotechnology in the administration of justice, nine documents of six kinds (`tools/sources/` and the book wiki's UN PDFs, copied to `site/files/`), 945 passages, each with the PDF page it starts on and the page printed there. Apps open a PDF at its page with `studio.openSource(id, page)`, in a drawer next to the app. `python3 tools/build_data.py --pdf-only` rebuilds the PDF text and the library alone (needs PyMuPDF and Ghostscript).
- Plan mode: the four workshop apps replay a planning session recorded beforehand with Claude Fable 5.1 (`site/data/planning/<id>.json`, named by `planning` in `prompts.json`; format in `tools/planning/FORMAT.md`), and the chat says it is a simulation. The planner's log (an account written for participants) streams like thinking, with its steps between them (its looks at the data recomputed from the participant's own file); its questions come as cards with fixed answers; the plan composed from the answers goes on the stage, with the facilitator's brief beside it. *Build from this plan* sends the plan to the participant's model; *Change something* sends their change and the plan to it, live, and plan v2 replaces the first. Recorded mode builds only the recommended answers. Without a package, a request goes as written. `tools/bakeoff.py` builds from the plan with the recommended answers (`tools/planning.py compose`, which the studio matches).
- Reference shelf: `site/data/shelf.json` (`tools/shelf.py build`), offline copies of good-practice pages. The studio searches it on every message (BM25 over passages of about 150 words, as `tools/shelf.py` scores them); up to three passages that match well go with the message under "Reference shelf excerpts (offline copies)", the chat shows the search as a step whose pages open in the drawer, and *What left this laptop* lists them.

Rebuild with `python3 tools/build_data.py --countries "Kenya,Tunisia,…"` once the participants' countries are known.

## The GIFs of this README

```bash
python3 tools/readme_media.py              # all four, about three minutes
python3 tools/readme_media.py plan app     # some of them
```

The script serves `site/` on a free local port, drives the demo in headless Chromium (Playwright) on recorded answers, and makes each GIF with ffmpeg (960 px wide, 10 frames a second, under 5 MB). Nothing in the clips comes from an event: no seat code, no key and no participant's work.

## Licence

The code is under the [PolyForm Noncommercial License 1.0.0](LICENSE.md), which allows any noncommercial use, including by universities, NGOs and public institutions. Documents and data in `site/data` and `site/files` keep the terms of their sources (for instance, the [General Comments dataset](https://huggingface.co/datasets/lszoszk/treaty-bodies-general-comments) is CC BY-NC-SA 4.0). `site/vendor` holds [Chart.js](https://www.chartjs.org) (MIT) and [PDF.js](https://mozilla.github.io/pdf.js/) (Apache 2.0).

## Credits

The studio is made by [Łukasz Szoszkiewicz](https://lszoszk.github.io/) (Adam Mickiewicz University, Poznań). Its data comes from open tools built the same way: the [UN Human Rights Database](https://lszoszk.github.io/generalcomments/) (with Zuzanna Kowalska), [UHRI+](https://lszoszk.github.io/UnitedNations_recommendations/) over the OHCHR Universal Human Rights Index, and [HRC Voting](https://lszoszk.github.io/hrc-voting/).
