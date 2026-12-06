#!/usr/bin/env python3
"""The closing film: 90 seconds of what the room built, on the teaser's engine (make_teaser.py), in five parts.

    # in the break (tools/teaser/README.md, "The closing film"):
    python3 tools/day_bundle.py --day 2026-12-04 --course geneva                   # the day's logs and numbers
    python3 tools/teaser/make_film.py capture --day 2026-12-04 --course geneva --files gc
    open tools/teaser/out/film-<time>/contact.html                                 # pick the opening tool
    python3 tools/teaser/make_film.py render tools/teaser/out/film-<time> --hero <id> --label Geneva --upload

    # a rehearsal on Venice's verbatim finders (13 apps; no cost, nothing uploaded)
    python3 tools/teaser/make_film.py all --day 2026-11-13 --files gc --label Venice

The parts, in seconds:
   0-8   1991: a page with no styles, then the opening tool as the web looked then, then with its own look
   8-35  one tool: three studio screens (prompt, plan, build), then the tool with a moving camera: it types the
         query, shows the count and the first citation, clicks Copy citation; then that paragraph from the file
  35-56  the room: 1 -> 4 -> all tiles, then every other tool with the same query, one per beat
  56-74  the day in numbers (stats.json from tools/day_bundle.py; a card without data is left out)
  74-90  the tools and who built them (names only where the wall has one), then the end card
No voice: music made in code at 120 BPM, so every cut falls on a beat; or --music FILE (a prepared track).

Every run keeps its folder (out/film-<time>/), for the film and for finding what went wrong later:
  capture.json  each app: shown or skipped and why, page errors, how the query ran, what was found, its checks, seconds
  contact.html  the apps ranked for the opening, with their shots and the render command for each
  film.log      everything this script printed;  render.json  the choices and timings of each render
Seat codes are never read: the wall's `who` is a key the server makes, not a code.
"""
import argparse
import asyncio
import html as htmlmod
import json
import re
import shutil
import subprocess
import sys
import time
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

import make_teaser as mt          # same folder; it also puts tools/ on sys.path
import room_scores               # noqa: E402  (tools/room_scores.py: request_of, outcome)
from make_teaser import bakeoff  # noqa: E402

HERE, ROOT = mt.HERE, mt.ROOT
DURATION, FPS, SR = 90.0, 30, mt.SR
VIEW = {"width": 1440, "height": 810}   # 16:9, the film's own shape
DSF = 2                                 # the camera zooms to about 2x: shots of 2880x1620 stay sharp
# the studio's seven steps (Progress.LABELS in site/studio.js), each with its screen from the step-by-step page
STUDIO_SHOTS = [("Data", "01-data-card.png"), ("Prompt", "03-brief.png"), ("Plan read", "04-planner-and-decision.png"),
                ("Plan approved", "06-edit-the-plan.png"), ("App built", "08-the-app.png"), ("Tested", "09-test-your-app.png"),
                ("Improved", "10-three-ideas.png")]
NARRATION = HERE / "film90" / "narration.txt"   # the lines, their times and what is on screen; edited by hand
SARAH = "EXAVITQu4vr4xnSDxMaL"   # ElevenLabs "Sarah - Mature, Reassuring, Confident", as in the landing page's film
PRINCIPLES = ("no answer is generated", "the paragraph is the unit", "one click from the source")
LOG = None


def log(*a):
    print(*a, flush=True)
    if LOG:
        LOG.write(" ".join(str(x) for x in a) + "\n"); LOG.flush()


mt.log = log   # the teaser's own messages go to film.log too


def open_log(run: Path):
    global LOG
    LOG = (run / "film.log").open("a", encoding="utf-8")
    log(f"── {datetime.now().isoformat(timespec='seconds')} {' '.join(sys.argv[1:])}")


# ── running the apps ─────────────────────────────────────────────────────────

# After the search: where the camera can look. Boxes in CSS pixels of the 1440x810 view. The result count is the first
# short text "N paragraphs/results/matches" that is not the number searched; the citation, the deepest visible element
# with a treaty-body symbol; Copy, the first copy/cite button at or below it; mark, the first highlighted match.
FIND = r"""({total, q}) => {
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 4 && r.height > 4 && s.visibility !== 'hidden' && s.display !== 'none' && r.bottom > 0 && r.top < innerHeight; };
  const box = e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; };
  const own = e => [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join(' ');
  const all = [...document.body.querySelectorAll('*')].filter(e => !['SCRIPT', 'STYLE', 'TEMPLATE'].includes(e.tagName));
  const out = {};
  const input = [...document.querySelectorAll('input[type=search], input[type=text], input:not([type]), textarea')].find(vis);
  if (input) out.input = box(input);
  const COUNT = /\b(\d[\d,]*)\s+(?:of\s+[\d,]+\s+)?(?:matching\s+)?(paragraphs?|results?|matches|hits)\b/i;   // "5 paragraphs", "5 of 7,304 paragraphs"
  const control = e => e.closest('[role=tab], [role=tablist], button, a, nav, label, option, select');
  const counted = t => {   // the number of a "5 paragraphs" text; not a numbered tab ("02 Paragraphs"), not the file's total
    const m = (t || '').trim().match(COUNT);
    if (!m || /^0\d/.test(m[1]) || /searched|in the file|loaded|total/i.test(t)) return null;
    const n = +m[1].replace(/,/g, '');
    return n === total ? null : n;
  };
  for (const e of all) {
    const t = (e.innerText || '').trim();
    if (!t || t.length > 90 || !vis(e) || control(e) || [...e.children].some(c => counted(c.innerText) != null)) continue;
    const n = counted(t);
    if (n == null) continue;
    out.count = box(e); out.countText = t.replace(/\s+/g, ' '); out.countN = n; break;
  }
  if (!out.count) for (const e of all) {   // a big number with its label beside it, in no wrapper of their own: "5" + "matching paragraphs"
    const t = (e.innerText || '').trim(), nx = e.nextElementSibling;
    if (!/^\d[\d,]*$/.test(t) || !nx || !vis(e) || control(e) || !/^(?:matching\s+)?(?:paragraphs?|results?|matches|hits)\b/i.test((nx.innerText || '').trim())) continue;
    const n = counted(t + ' ' + nx.innerText);
    if (n == null) continue;
    const a = e.getBoundingClientRect(), b = nx.getBoundingClientRect(), x = Math.min(a.left, b.left), y = Math.min(a.top, b.top);
    out.count = [x, y, Math.max(a.right, b.right) - x, Math.max(a.bottom, b.bottom) - y];
    out.countText = (t + ' ' + nx.innerText).replace(/\s+/g, ' '); out.countN = n; break;
  }
  // a tab or button that shows the paragraphs (the count and a chart are often on another tab)
  const TAB = /\b(paragraphs?|results?|matches|passages|quotes)\b/i;
  const tab = [...document.querySelectorAll('[role=tab], button, a, nav *, [class*=tab]')].find(b => vis(b) && TAB.test(b.innerText || '') &&
    (b.innerText || '').length < 40 && b.getAttribute('aria-selected') !== 'true' && !/active|selected|current/.test(b.className || '') &&
    !/copy|download|clear|reset|export/i.test(b.innerText || ''));
  if (tab) { out.tab = box(tab); document.querySelectorAll('[data-film-tab]').forEach(x => x.removeAttribute('data-film-tab')); tab.setAttribute('data-film-tab', '1'); }
  const SYM = /\b(?:CRC|CCPR|CEDAW|CERD|CAT|CMW|CRPD|CED|HRI|E\/C\.12|E\/\d{4})\/[A-Za-z0-9.\/()\- ]{2,40}/;
  // the first symbol inside a result that holds the query (an example citation in the help text is not a result), else
  // the first symbol below the search box
  const below = input ? input.getBoundingClientRect().bottom : 0;
  const syms = all.filter(e => vis(e) && (e.innerText || '').length <= 160 && SYM.test(own(e)));
  const holds = e => { for (let a = e, i = 0; a && i < 7; a = a.parentElement, i++) if ((a.innerText || '').toLowerCase().includes(q)) return true; return false; };
  const cite = syms.find(e => q && holds(e)) || syms.find(e => e.getBoundingClientRect().top > below) || null;
  if (cite) {
    out.cite = box(cite); out.citeText = (cite.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 120);
    let a = cite;
    for (let i = 0; i < 6 && a.parentElement; i++) {
      a = a.parentElement;
      const m = (a.innerText || '').match(/\bpara(?:graph)?\.?\s*(\d+)/i);
      if (m) { out.citePara = +m[1]; break; }
    }
    const ct = cite.getBoundingClientRect().top;
    const copy = [...document.querySelectorAll('button, [role=button], a')].find(b => vis(b) &&
      /copy citation|^\s*copy\b|^\s*cite\b/i.test(b.innerText || b.getAttribute('aria-label') || '') && b.getBoundingClientRect().top >= ct - 60);
    if (copy) out.copy = box(copy);
  }
  const mark = [...document.querySelectorAll('mark, .hl, .highlight, [class*=highlight]')].find(vis);
  if (mark) out.mark = box(mark);
  return out;
}"""

SEARCH_BUTTON = r"""() => { const b = [...document.querySelectorAll('button, [role=button], input[type=submit]')].find(b => {
  const r = b.getBoundingClientRect(); return r.width > 10 && r.height > 10 && /^\s*(search|find|go)\b/i.test(b.innerText || b.value || ''); });
  if (b) { b.setAttribute('data-film-search', '1'); return true; } return false; }"""

STRIP_STYLES = """() => { document.querySelectorAll('style, link[rel~=stylesheet]').forEach(e => e.remove());
  document.querySelectorAll('[style]').forEach(e => e.removeAttribute('style')); }"""   # as the studio's "View as 1991"


def frac(b):
    """A box in CSS px of the view → fractions of the shot (x, y, w, h), which the film scales to any screen."""
    return [round(b[0] / VIEW["width"], 4), round(b[1] / VIEW["height"], 4), round(b[2] / VIEW["width"], 4), round(b[3] / VIEW["height"], 4)] if b else None


async def capture_app(browser, item, page_html, init, shots: Path, k: int, query: str, total: int) -> dict:
    """Every shot the film may need of one app, so any app can open the film without running it again."""
    rec = {"status": "skip", "reason": None, "errors": [], "how": None, "shots": {}, "boxes": {}}
    ctx = await browser.new_context(viewport=VIEW, device_scale_factor=DSF, permissions=["clipboard-read", "clipboard-write"])
    page = await ctx.new_page()
    errors = rec["errors"]
    page.on("pageerror", lambda e: errors.append(str(e)[:200]))

    async def block(route):   # offline, as in the studio's sandbox
        if route.request.url.startswith(("about:", "data:", "blob:")):
            await route.continue_()
        else:
            await route.abort()

    async def shot(name):
        p = shots / f"{k:02d}_{name}.jpg"
        await page.screenshot(path=p, type="jpeg", quality=90)
        return f"shots/{p.name}"

    async def load():
        await page.set_content(bakeoff.inject(page_html, init), wait_until="load", timeout=30000)
        await page.wait_for_timeout(1500)

    await page.route("**/*", block)
    try:
        await load()
        body = await page.inner_text("body")
        if errors or len(body.strip()) < 40 or mt.ERROR_TEXT.search(body):
            rec["reason"] = "error on open: " + (errors[0] if errors else "empty page or an error on screen")[:150]
            return rec
        rec["shots"]["open"] = await shot("open")
        found = await page.evaluate(FIND, {"total": total, "q": query.lower()})
        first_input = found.get("input")   # the box as it was before typing: the camera's first close-up
        if found.get("input"):
            box = "input[type=search]:visible, input[type=text]:visible, input:not([type]):visible, textarea:visible"
            await page.fill(box, "", timeout=3000)   # an example already in the box would be typed after
            await page.click(box, timeout=3000)
            rec["shots"]["typing"] = []
            for i, ch in enumerate(query):
                await page.keyboard.type(ch)
                await page.wait_for_timeout(140)
                rec["shots"]["typing"].append(await shot(f"type{i + 1:02d}"))
            await page.keyboard.press("Enter")
            await page.wait_for_timeout(900)
            rec["how"] = "typed"
            again = await page.evaluate(FIND, {"total": total, "q": query.lower()})
            if not again.get("cite") and not again.get("count") and await page.evaluate(SEARCH_BUTTON):
                await page.locator("[data-film-search]").first.click(timeout=3000)
                await page.wait_for_timeout(900)
                rec["how"] = "typed, then Search"
        else:   # no search box: an example button or a menu, as the teaser does
            picked = await page.evaluate(mt.PICK_BUTTON)
            if picked:
                await page.locator("[data-teaser-pick]").first.click(timeout=3000)
                await page.wait_for_timeout(1200)
                rec["how"] = f"button: {picked[:40]}"
        found = pre = await page.evaluate(FIND, {"total": total, "q": query.lower()})
        if rec["how"]:
            rec["shots"]["results"] = await shot("results")
        if rec["how"] and not found.get("cite") and found.get("tab"):   # the paragraphs are on another tab: open it
            await page.locator("[data-film-tab]").first.click(timeout=3000)
            await page.wait_for_timeout(700)
            found = await page.evaluate(FIND, {"total": total, "q": query.lower()})
            if found.get("cite"):
                rec["tab"] = True
            rec["how"] += ", then the tab"
        if found.get("cite") and found["cite"][1] > VIEW["height"] * 0.62:   # the first result is low: bring it up
            await page.evaluate(f"window.scrollBy(0, {found['cite'][1] - VIEW['height'] * 0.38})")
            await page.wait_for_timeout(350)
            found = await page.evaluate(FIND, {"total": total, "q": query.lower()})   # boxes as the results shot shows them
        if rec.get("tab") or found is not pre:   # a second view: the list with the citations (another tab, or scrolled)
            rec["shots"]["list"] = await shot("list")
        text = (await page.inner_text("body")).lower()
        rec["query_found"] = (rec["how"] or "").startswith("typed") and query.lower() in text
        rec["count"] = pre.get("countN"); rec["count_text"] = pre.get("countText")   # as the first view after the search shows it
        rec["cite_text"] = found.get("citeText"); rec["cite_para"] = found.get("citePara")
        # boxes as fractions of their own shot: input of the open shot; count and tab of results; cite and copy of the last view
        rec["boxes"] = {k2: frac(pre.get(k2)) for k2 in ("count", "tab") if pre.get(k2)}
        rec["boxes"].update({k2: frac(found.get(k2)) for k2 in ("cite", "copy", "mark") if found.get(k2)})
        if rec.get("tab") is None:
            rec["boxes"].pop("tab", None)
        if first_input:
            rec["boxes"]["input"] = frac(first_input)
        if found.get("copy"):
            n_err = len(errors)
            try:
                await page.mouse.click(found["copy"][0] + found["copy"][2] / 2, found["copy"][1] + found["copy"][3] / 2)
                await page.wait_for_timeout(450)
                rec["shots"]["copied"] = await shot("copied")
            except Exception as e:
                errors.append(f"copy: {type(e).__name__}")
            del errors[n_err:]   # a clipboard refusal in a headless page is the page's, not the app's
        await load()   # the app as the web looked in 1991: no styles, only structure
        await page.evaluate(STRIP_STYLES)
        await page.wait_for_timeout(250)
        rec["shots"]["plain"] = await shot("plain")
        rec["status"] = "ok"
        return rec
    except Exception as e:
        rec["reason"] = f"{type(e).__name__}: {str(e)[:150]}"
        return rec
    finally:
        await ctx.close()


async def capture_all(items, pages, shots: Path, prompts, index, labels, query, total, score=True):
    from playwright.async_api import async_playwright
    country_file = next(c["file"] for c in index["countries"] if c["name"] == bakeoff.COUNTRY)
    out = []
    async with async_playwright() as pw:
        browser = await bakeoff.launch(pw)
        for k, it in enumerate(items, 1):
            t0 = time.time()
            keys = set(it.get("files") or []) | {"uhri"}
            if it.get("prompt_id") in prompts and prompts[it["prompt_id"]].get("dataset"):
                keys.add(prompts[it["prompt_id"]]["dataset"])
            files = {x: country_file if x == "uhri" else index["datasets"][x]["file"] for x in keys if x == "uhri" or x in index["datasets"]}
            init = bakeoff.init_script(files)
            rec = await capture_app(browser, it, pages[it["id"]], init, shots, k, query, total)
            req = room_scores.request_of(it, prompts)
            if score and rec["status"] == "ok" and req and prompts[req].get("checks"):
                try:   # the bake-off's own checks for its request: they rank the candidates for the opening
                    checks, _, _ = await bakeoff.score(browser, pages[it["id"]], prompts[req]["checks"], init, shots / f"{k:02d}_score.png")
                    rec["score"] = {"request": req, "outcome": room_scores.outcome(checks), "failed": sorted(c for c, v in checks.items() if not v)}
                except Exception as e:
                    rec["score"] = {"request": req, "outcome": None, "error": f"{type(e).__name__}: {str(e)[:120]}"}
            rec.update(id=it["id"], k=k, title=(it.get("title") or "Untitled").strip(), model=it.get("model"),
                       model_label=labels.get(it.get("model"), it.get("model") or "an AI model"),
                       name=((it.get("name") or "").strip()[:40] or None), created=it.get("created") or "",
                       course=it.get("course"), files=it.get("files") or [], seconds=round(time.time() - t0, 1))
            s = rec.get("score") or {}
            log(f"  {rec['status']:4} {it['id']} {rec['title'][:44]!r:48} {rec['model_label'][:18]:18} "
                + (rec["reason"] or f"{rec['how'] or 'no search'}; count {rec.get('count')}; cite {bool(rec['boxes'].get('cite'))}; "
                   f"copy {bool(rec['boxes'].get('copy'))}; checks {s.get('outcome')}") + f" ({rec['seconds']} s)")
            out.append(rec)
        await browser.close()
    return out


def rank(apps):
    """Best candidates to open the film first: works with the checks, a citation found, a count, a name, Copy citation."""
    def key(a):
        s = a.get("score") or {}
        return (a["status"] == "ok", {"works": 2, "partly": 1}.get(s.get("outcome"), 0), bool(a["boxes"].get("cite")),
                bool(a["boxes"].get("count")), bool(a.get("name")), bool(a["boxes"].get("copy")), bool(a.get("query_found")), a["created"])
    return sorted(apps, key=key, reverse=True)


def rel(p: Path) -> str:
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return str(p)


def contact_sheet(run: Path, apps, query):
    """A page to choose the opening tool: ranked, with its shots, its checks and the command that renders it."""
    e = htmlmod.escape
    ok = [a for a in rank(apps) if a["status"] == "ok"]
    rows = []
    for i, a in enumerate(ok, 1):
        s = a.get("score") or {}
        cmd = f"python3 tools/teaser/make_film.py render {rel(run)} --hero {a['id']}"
        rows.append(f"""<section><div class="n">{i:02d}</div><div class="shots"><img src="film/{e(a['shots'].get('open', ''))}">
<img src="film/{e(a['shots'].get('results') or a['shots'].get('open', ''))}"></div><div class="meta"><h2>{e(a['title'])}</h2>
<p>{e(a['model_label'])} · {e(a['name'] or 'no name')} · {e(a['created'])} · <code>{e(a['id'])}</code></p>
<p>checks: <b>{e(str(s.get('outcome')))}</b> {e(', '.join(s.get('failed') or []))} · search: {e(a['how'] or 'none')} · count: {e(str(a.get('count_text')))}
· citation: {e(str(a.get('cite_text')))} · copy button: {'yes' if a['boxes'].get('copy') else 'no'}</p>
<pre>{e(cmd)}</pre></div></section>""")
    skipped = "".join(f"<li><code>{e(a['id'])}</code> {e(a['title'])}: {e(a['reason'] or '')}</li>" for a in apps if a["status"] != "ok")
    page = f"""<!doctype html><meta charset="utf-8"><title>Closing film: pick the opening tool</title>
<style>body{{font:16px/1.45 Georgia,serif;background:#f4f0e8;color:#1d1b18;margin:32px auto;max-width:1240px;padding:0 16px}}
h1{{font-weight:500}} code,pre{{font:13px Menlo,monospace}} pre{{background:#fff;border:1px solid #d9d2c3;padding:8px;white-space:pre-wrap;user-select:all}}
section{{display:grid;grid-template-columns:48px 560px 1fr;gap:16px;border-top:1px solid #d9d2c3;padding:16px 0}}
.n{{font:600 28px Georgia;color:#9b2335}} .shots img{{width:270px;border:1px solid #d9d2c3;margin-right:6px}} h2{{margin:0;font-weight:500;font-size:20px}}</style>
<h1>Pick the tool that opens the film</h1><p>{len(ok)} apps ran, {len(apps) - len(ok)} skipped. Query: <code>{e(query)}</code>. Ranked by the checks,
a citation found, a count, a name. Ask the builders before their tool opens the film. Leave an app out with <code>--exclude id,id</code>.</p>
<pre>python3 tools/teaser/make_film.py render {e(rel(run))} --hero auto</pre>{''.join(rows)}
<h2 style="margin-top:32px">Skipped</h2><ul>{skipped or '<li>none</li>'}</ul>"""
    (run / "contact.html").write_text(page, encoding="utf-8")


def capture(a) -> Path:
    t0 = time.time()
    out = Path(a.out).resolve(); out.mkdir(parents=True, exist_ok=True)
    run = out / f"film-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    shots = run / "film" / "shots"; shots.mkdir(parents=True)
    open_log(run)
    wall = mt.filter_wall(mt.fetch_wall(), a.day, a.course)
    if a.files:
        wall = [i for i in wall if a.files in (i.get("files") or [])]
    if a.ids:
        wall = [i for i in wall if i["id"] in a.ids.split(",")]
    wall = [i for i in wall if not any(str(k).startswith("own_") for k in i.get("files") or [])]   # their own file stayed with them
    wall = sorted(wall, key=lambda i: i.get("created") or "")
    (run / "wall.json").write_text(json.dumps(wall, ensure_ascii=False, indent=1), encoding="utf-8")   # the wall as it was frozen
    if not wall:
        sys.exit("no apps on the wall for these filters")
    if len(wall) > a.max_apps:   # keep each seat's newest app first, then the newest others (the teaser's rule)
        keep = {i["id"] for i in mt.candidates(wall, a.max_apps)[: a.max_apps]}
        wall = [i for i in wall if i["id"] in keep]
    log(f"wall: {len(wall)} apps to run ({a.course or 'any course'}, {', '.join(a.day) or 'any day'}{', files ' + a.files if a.files else ''})")
    with mt.http() as c:
        pages = {i["id"]: c.get(f"{mt.API}/gallery/{i['id']}").raise_for_status().text for i in wall}
    raw = json.loads((ROOT / "site" / "data" / "prompts.json").read_text())
    prompts = {p["id"]: p for p in (raw["prompts"] if isinstance(raw, dict) else raw)}
    index = json.loads((ROOT / "site" / "data" / "index.json").read_text())
    total = len(json.loads((ROOT / "site" / "data" / "gc.json").read_text())["records"])
    apps = asyncio.run(capture_all(wall, pages, shots, prompts, index, mt.model_labels(), a.query, total, score=not a.no_score))
    meta = {"query": a.query, "day": a.day, "course": a.course, "files": a.files, "total_records": total,
            "captured": datetime.now().isoformat(timespec="seconds"), "seconds": round(time.time() - t0, 1)}
    (run / "capture.json").write_text(json.dumps({"meta": meta, "apps": apps}, ensure_ascii=False, indent=1), encoding="utf-8")
    contact_sheet(run, apps, a.query)
    n_ok = sum(1 for x in apps if x["status"] == "ok")
    log(f"captured {n_ok} of {len(apps)} apps in {meta['seconds']:.0f} s -> {run / 'contact.html'}")
    if n_ok:
        log(f"next: python3 tools/teaser/make_film.py render {rel(run)} --hero {rank(apps)[0]['id']}  (or --hero auto)")
    return run


# ── what the film says ───────────────────────────────────────────────────────

def source_paragraph(hero, query):
    """The paragraph the opening tool cited first, from the file itself; else the file's first paragraph with the query."""
    recs = json.loads((ROOT / "site" / "data" / "gc.json").read_text())["records"]
    q = query.lower()
    hit = None
    sym = re.search(r"\b(?:CRC|CCPR|CEDAW|CERD|CAT|CMW|CRPD|CED|HRI|E/C\.12|E/\d{4})/[A-Za-z0-9./()\-]+", hero.get("cite_text") or "")
    if sym and hero.get("cite_para"):
        s = re.sub(r"\s+", "", sym.group(0)).rstrip(".,;")
        hit = next((r for r in recs if re.sub(r"\s+", "", r["symbol"]) == s and str(r["paragraph"]) == str(hero["cite_para"])), None)
    hit = hit or next((r for r in recs if q in r["text"].lower()), None)
    if not hit:
        return None
    t = hit["text"]
    i = t.lower().find(q)
    if i < 0:   # cited, but the query is not in it: the paragraph's opening
        a, b = 0, min(len(t), 300)
    else:
        a, b = max(0, i - 170), min(len(t), i + len(q) + 170)
        a = t.rfind(" ", 0, a) + 1 if a > 0 else 0
        b = t.find(" ", b) if t.find(" ", b) > 0 else len(t)
    return {"symbol": hit["symbol"], "paragraph": hit["paragraph"], "short_title": hit.get("short_title") or "",
            "url": hit.get("doc_url") or "", "before": ("… " if a > 0 else ""), "text": t[a:b].strip(), "after": (" …" if b < len(t) else ""),
            "matched": i >= 0}


def cards(stats, apps, total, models):
    """The numbers of the day. Each card holds a number the logs or the wall can back; the rest are left out."""
    s = stats or {}
    out = [{"n": len(apps), "label": "tools built in this room" if len(apps) != 1 else "tool built in this room",
            "note": "each sent to the wall by the people who built it"}]
    if s.get("plans_changed"):
        out.append({"n": s["plans_changed"], "label": "plans changed before the build", "note": "from the studio's activity log; no content is recorded"})
    elif s.get("requests"):
        out.append({"n": s["requests"], "label": "answers from the models", "note": "from the studio's usage table"})
    if s.get("first_app_min_median"):
        out.append({"n": round(float(s["first_app_min_median"]), 1), "dec": 1, "label": "minutes from choosing the exercise to a working tool",
                    "note": "the median, from the studio's activity log"})
    out.append({"n": total, "label": "paragraphs searched by every tool", "note": "General Comments of the UN treaty bodies, as the file stores them"})
    by = {}
    for a in apps:
        by.setdefault(a["model"], []).append(a)
    if len(by) >= 2:
        sides = []
        for key, xs in sorted(by.items(), key=lambda kv: -len(kv[1]))[:2]:
            m = models.get(key, {})
            secs = ((s.get("by_model") or {}).get(key) or {}).get("median_new_s")   # a new tool, not an edit
            sides.append({"label": xs[0]["model_label"], "n": len(xs), "origin": " · ".join(x for x in (m.get("maker"), m.get("origin")) if x),
                          "weights": m.get("weights", ""), "host": f"run in {m['host_region']}" if m.get("host_region") else "", "secs": secs})
        out.append({"split": sides, "label": "tools on the wall, by model"})
    # in the order the narration speaks: the models first, then the decisions and the time, the paragraphs, the tools last
    return [c for c in out if c.get("split")] + [c for c in out[1:] if not c.get("split")] + out[:1]


# ── the narration ───────────────────────────────────────────────────────────

def narration(names: str, n: int, pairs: bool) -> list[dict]:
    """The spoken lines of narration.txt with the day's data in them: [{at, text}]. "(music)" lines are pauses."""
    out = []
    for raw in NARRATION.read_text(encoding="utf-8").splitlines():
        if raw.startswith("#") or raw.count("|") < 2:
            continue
        at, _, text = (x.strip() for x in raw.split("|", 2))
        if not text or text.startswith("("):
            continue
        if "{names}" in text and not names:   # an unsigned tool
            text = text.replace("{names} built this one, which finds", "This one finds").replace("{names}", "Its builders")
        if not pairs:
            text = text.replace("Working in pairs, you", "You")
        mm, ss = at.split(":")
        out.append({"at": int(mm) * 60 + float(ss), "text": text.replace("{names}", names).replace("{n}", str(n))})
    return out


def make_voice(lines, mode: str, work: Path, tempo: float):
    """Each line at its time, or just after the line before it. mode: scratch (macOS say, free), eleven (ElevenLabs,
    Sarah; takes are cached by text, so only a changed line costs characters), or a folder with v01.mp3, v02.mp3, …
    recorded by hand, one per spoken line in order. Returns the voice track and each line's start and end."""
    track = np.zeros(int(DURATION * SR), np.float32)
    timing, prev_end, sent = [], 0.0, 0
    folder = None if mode in ("scratch", "eleven") else Path(mode)
    mt.VOICE_ID = SARAH
    for i, l in enumerate(lines):
        if folder:
            f = folder / f"v{i + 1:02d}.mp3"
            if not f.exists():
                sys.exit(f"--voice {mode}: {f.name} is missing (one file per spoken line of narration.txt, in order)")
        else:
            f, c = mt.take(l["text"], mode, work, i)
            sent += c
        w = work / f"vo{i:02d}.wav"
        mt.to_wav(f, w, 1.0 if mode == "scratch" else tempo)
        y = mt.trim(mt.read_wav(w))
        start = max(l["at"], prev_end + 0.25)
        if start > l["at"] + 0.6:
            log(f"note: line {i + 1} starts {start - l['at']:.1f} s late (the line before it is long)")
        room = int((DURATION - 0.4 - start) * SR)
        if len(y) > room:
            log(f"warning: line {i + 1} does not fit before the end; cut by {(len(y) - room) / SR:.1f} s")
            y = y[:max(0, room)]
        a = int(start * SR)
        track[a:a + len(y)] += y
        prev_end = start + len(y) / SR
        timing.append({"text": l["text"], "start": round(start, 2), "end": round(prev_end, 2)})
    if mode == "eleven":
        log(f"ElevenLabs: {sent} characters sent this run (cached lines cost nothing)")
    return track, timing


def pieces(text: str, width: int = 88) -> list[str]:
    """A line cut for the screen: at most about two rows, at a comma, colon or semicolon when one is near."""
    out, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > width:
            out.append(cur); cur = w
        else:
            cur = f"{cur} {w}".strip()
            if cur[-1] in ",:;" and len(cur) > width * 0.5:
                out.append(cur); cur = ""
    return out + ([cur] if cur else [])


def subtitles(timing) -> list[dict]:
    """Burned-in captions, each piece on screen for its share of its line's time. The first line is the 1991 page itself."""
    out = []
    for l in timing:
        if l["start"] < 4:
            continue
        ps = pieces(l["text"])
        t, d, total = l["start"], l["end"] - l["start"], sum(len(x) for x in ps)
        for x in ps:
            e = t + d * len(x) / total
            out.append({"text": x, "start": round(t, 2), "end": round(e, 2)})
            t = e
    return out


def principle_times(timing) -> list[float]:
    """When each of the three principles is said: its place in the line, as a share of the line's time."""
    for l in timing:
        low = l["text"].lower()
        if all(k in low for k in PRINCIPLES):
            d = l["end"] - l["start"]
            return [round(l["start"] + d * low.index(k) / len(low), 2) for k in PRINCIPLES]
    return [44.0, 47.0, 50.0]


# ── music: 120 BPM in A minor, after make_teaser.music(), arranged for the five parts ──

def film_music(dur=DURATION):
    BEAT, N = 0.5, int(dur * SR)
    mix = np.zeros((N, 2), np.float32)
    rng = np.random.default_rng(76)
    noise = (rng.random(SR * 2) * 2 - 1).astype(np.float32)

    def midi(n):
        return 440.0 * 2 ** ((n - 69) / 12)

    def place(buf, t, gain=1.0, pan=0.0):
        i = int(round(t * SR)); j = min(N, i + len(buf))
        if j <= i:
            return
        mix[i:j, 0] += buf[: j - i] * np.cos((pan + 1) * np.pi / 4) * gain
        mix[i:j, 1] += buf[: j - i] * np.sin((pan + 1) * np.pi / 4) * gain

    def felt(freq, d=1.4):
        t = np.arange(int(d * SR)) / SR
        out = np.zeros_like(t, dtype=np.float32)
        for k in range(1, 8):
            f = freq * k * (1 + 0.0004 * k * k)
            if f > 9000:
                break
            out += (1.0 / k ** 1.6) * np.sin(2 * np.pi * f * t) * np.exp(-t * (2.2 + 1.4 * k))
        return (out * np.minimum(1, t / 0.006)).astype(np.float32)

    def pad(freqs, d, att=0.9, rel=1.2):
        t = np.arange(int(d * SR)) / SR
        out = np.zeros_like(t, dtype=np.float32)
        for f0 in freqs:
            for det in (-0.12, 0.0, 0.11):
                for k in range(1, 7):
                    out += (1.0 / k ** 2.1) * np.sin(2 * np.pi * f0 * 2 ** (det / 12) * k * t + k * 0.7)
        env = np.minimum(1, t / att) * np.minimum(1, np.maximum(0, d - t) / rel)
        return (out * env / (3 * len(freqs))).astype(np.float32)

    def kick():
        t = np.arange(int(0.35 * SR)) / SR
        ph = 2 * np.pi * np.cumsum(46 + 70 * np.exp(-t * 32)) / SR
        return (np.sin(ph) * np.exp(-t * 9) + noise[: len(t)] * np.exp(-t * 400) * 0.25).astype(np.float32)

    def hat():
        t = np.arange(int(0.05 * SR)) / SR
        return (np.diff(np.concatenate([[0], noise[1000:1000 + len(t)]])) * np.exp(-t * 90) * 0.5).astype(np.float32)

    def clap():
        t = np.arange(int(0.22 * SR)) / SR
        hp = np.diff(np.concatenate([[0], noise[5000:5000 + len(t)]]))
        env = sum(np.exp(-np.maximum(0, t - o) * 60) * (t >= o) for o in (0, 0.011, 0.023)) * np.exp(-t * 14)
        return (hp * env * 0.6).astype(np.float32)

    def swell(d):   # rising noise before a part begins
        t = np.arange(int(d * SR)) / SR
        hp = np.diff(np.concatenate([[0], noise[: len(t)]]))
        return (hp * (t / d) ** 2.5 * 0.5).astype(np.float32)

    def bass(freq, d):
        t = np.arange(int(d * SR)) / SR
        s = np.sin(2 * np.pi * freq * t) + 0.25 * np.sin(4 * np.pi * freq * t)
        return (s * np.minimum(1, t / 0.02) * np.exp(-t * 1.1) * np.minimum(1, (d - t) / 0.08)).astype(np.float32)

    chords = [([57, 60, 64, 71], 45), ([53, 57, 60, 64], 41), ([48, 52, 55, 62], 48), ([55, 59, 62, 69], 43)]
    arp = [0, 2, 1, 3, 2, 1, 3, 2]
    bar = 4 * BEAT
    nbars = int(np.ceil(dur / bar))
    for b in range(nbars):
        t0 = b * bar
        notes, root = chords[b % 4] if b < 42 else ([48, 52, 55, 60], 36)   # the last chord: C major, held to the end
        if t0 < 6:          # 1991: a felt piano alone, then the pad comes in
            for q in (0, 2):
                place(felt(midi(notes[(b + q) % 4] + 12)), t0 + q * BEAT, gain=0.12)
            if b >= 1:
                place(pad([midi(n) for n in notes], bar + 1.2), t0, gain=0.06)
            continue
        if t0 >= 84:        # the end card: one held chord
            if b == 42:
                place(pad([midi(n) for n in notes], dur - t0 + 0.5, att=0.4, rel=3.5), t0, gain=0.12)
                for i, n in enumerate(notes):
                    place(felt(midi(n + 12), 3.0), t0 + i * 0.06, gain=0.09)
                place(bass(midi(root), 4.0), t0, gain=0.2)
            continue
        room = 36 <= t0 < 56
        numbers = 56 <= t0 < 74
        credits = 74 <= t0 < 84
        place(pad([midi(n) for n in notes], bar + 1.2), t0, gain=0.065 if room else 0.08)
        for i, idx in enumerate(arp):
            g = (0.12 if i % 2 == 0 else 0.08) * (0.7 if credits else 1.0)
            place(felt(midi(notes[idx] + (24 if room else 12))), t0 + i * BEAT / 2, gain=g, pan=-0.35 if i % 2 else 0.35)
        if room:   # the bass in eighths under the cuts
            for q in range(8):
                place(bass(midi(root), BEAT / 2 * 0.95), t0 + q * BEAT / 2, gain=0.2)
        else:
            place(bass(midi(root), bar * 0.95), t0, gain=0.22 * (0.7 if credits else 1.0))
        for q in range(4):
            tb = t0 + q * BEAT
            if room or (q in (0, 2) and not numbers and not credits) or (q == 0 and (numbers or credits)):
                place(kick(), tb, gain=0.30)
            if room and q in (1, 3) or numbers and q == 2:
                place(clap(), tb, gain=0.22, pan=0.1)
            if room:
                place(hat(), tb + BEAT / 2, gain=0.10, pan=0.25)
                place(hat(), tb, gain=0.05, pan=-0.25)
            elif t0 >= 14 and not numbers and not credits:
                place(hat(), tb + BEAT / 2, gain=0.09, pan=0.25)
        if numbers and b % 2 == 0:   # a high note when each card turns
            place(felt(midi(notes[3] + 24), 1.0), t0, gain=0.10)
    for t_end, d in ((6.0, 1.5), (36.0, 1.8), (56.0, 1.0)):
        place(swell(d), t_end - d, gain=0.25)
    fade = int(2.5 * SR)
    mix[-fade:] *= np.linspace(1, 0, fade)[:, None] ** 1.5
    return mix / max(1e-9, np.abs(mix).max()) * 0.7


def read_stereo(p: Path):
    with wave.open(str(p)) as w:
        y = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        return y.reshape(-1, w.getnchannels())


def master_audio(work: Path, music_file=None, voice=None) -> Path:
    raw = work / "music.wav"
    if music_file:   # a prepared track: cut to the film's length, faded out
        mt.run(["ffmpeg", "-v", "error", "-y", "-i", music_file, "-ac", 2, "-ar", SR,
                "-af", f"atrim=0:{DURATION},afade=t=out:st={DURATION - 3}:d=3,apad", "-t", DURATION, "-c:a", "pcm_s16le", raw])
        bed = read_stereo(raw)[: int(DURATION * SR)]
    else:
        bed = film_music()
    if voice is not None:   # the music steps back under the voice, as in the teaser
        bed = bed[: len(voice)] * 0.55 * mt.duck_curve(voice)[: len(bed), None]
        bed = bed + np.stack([voice[: len(bed)]] * 2, 1)
    mt.write_wav(raw, bed)
    out = work / "master.wav"
    p = subprocess.run(["ffmpeg", "-hide_banner", "-y", "-i", str(raw), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True, check=True)
    m = json.loads(re.findall(r"\{[^{}]*\}", p.stderr)[-1])
    af = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
          f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,aresample={SR},apad,atrim=0:{DURATION}")
    mt.run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-af", af, "-ar", SR, "-c:a", "pcm_s16le", out])
    return out


# ── render ───────────────────────────────────────────────────────────────────

def render(a) -> Path:
    t0 = time.time()
    run = Path(a.run).resolve()
    open_log(run)
    cap = json.loads((run / "capture.json").read_text())
    meta, apps = cap["meta"], cap["apps"]
    out_dir = run.parent
    exclude = {x.strip() for x in (a.exclude or "").split(",") if x.strip()}
    ok = [x for x in apps if x["status"] == "ok" and x["id"] not in exclude]
    if not ok:
        sys.exit("no app to show")
    hero = rank(ok)[0] if a.hero in (None, "auto") else next((x for x in ok if x["id"] == a.hero), None)
    if not hero:
        sys.exit(f"--hero {a.hero}: not among the apps that ran (see contact.html)")
    order = [hero] + [x for x in sorted(ok, key=lambda x: x["created"]) if x is not hero]
    stats_path = Path(a.stats) if a.stats else None
    if not stats_path and meta.get("day") and len(meta["day"]) == 1:
        guess = ROOT / "tools" / "out" / "days" / f"{meta['day'][0]}-{meta.get('course') or ''}" / "stats.json"
        stats_path = guess if guess.exists() else None
    stats = json.loads(stats_path.read_text()) if stats_path else None
    log(f"render: {len(order)} apps, opening with {hero['id']} {hero['title'][:50]!r}; stats {stats_path or 'none (only the wall counts)'}")
    # the models as the studio runs them (site/config.json: maker, origin, where it runs); open or closed weights from the
    # Geneva gallery, the one place that says it
    models = json.loads((ROOT / "site" / "config.json").read_text())["models"]
    for k, v in (json.loads((ROOT / "site" / "gallery" / "geneva.json").read_text()).get("models") or {}).items():
        if k in models and v.get("weights"):
            models[k]["weights"] = v["weights"]
    days = meta.get("day") or []
    date_text = a.date_text if a.date_text is not None else (datetime.strptime(days[0], "%Y-%m-%d").strftime("%-d %B %Y") if len(days) == 1 else "")

    film = run / "film"
    for f in (HERE / "film90").iterdir():
        shutil.copy(f, film / f.name)
    shutil.copy(HERE / "film" / "engine.js", film / "engine.js")
    shutil.copytree(HERE / "film" / "fonts", film / "fonts", dirs_exist_ok=True)
    for i, (_, f) in enumerate(STUDIO_SHOTS):
        shutil.copy(ROOT / "site" / "step-by-step" / "img" / f, film / "shots" / f"studio{i + 1}.png")
    names = re.sub(r"\s*&\s*", " and ", hero.get("name") or "")   # spoken and shown: "Dom, Jen and Milica"
    lines = narration(names, len(order), a.pairs)
    voice, timing = (None, [{"text": l["text"], "start": l["at"], "end": l["at"] + len(l["text"].split()) / 2.8} for l in lines]) \
        if a.voice == "none" else make_voice(lines, a.voice, run, a.tempo)
    for l in timing:
        log(f"  {l['start']:5.1f}-{l['end']:5.1f}  {l['text']}")
    voiced = {"none": "", "scratch": "Rehearsal voice (macOS)", "eleven": "Narration voiced with AI (ElevenLabs)"}.get(a.voice, "Narration voiced with AI (ElevenLabs)")
    keep = ("id", "title", "model", "model_label", "name", "shots", "boxes", "count", "count_text", "cite_text", "how")
    data = {"duration": DURATION, "label": a.label, "dateText": date_text, "query": meta["query"], "thanks": a.thanks or "",
            "studio": [{"k": k, "img": f"shots/studio{i + 1}.png"} for i, (k, _) in enumerate(STUDIO_SHOTS)],
            "line91": lines[0]["text"] if lines and lines[0]["at"] < 4 else "", "subs": subtitles(timing) if a.voice != "none" else [],
            "principles": principle_times(timing), "voiced": voiced,
            "apps": [{x: app.get(x) for x in keep} for app in order],
            "source": source_paragraph(hero, meta["query"]) if (hero.get("how") or "").startswith("typed") else None,
            "cards": cards(stats, order, meta.get("total_records") or 0, models)}
    counts = {x["count"] for x in order if x.get("count") is not None}
    data["sameCount"] = counts.pop() if len(counts) == 1 and all(x.get("count") is not None for x in order) else None
    (film / "data.js").write_text("window.FILM = " + json.dumps(data, ensure_ascii=False) + ";\n", encoding="utf-8")
    if a.data_only:
        log(f"data written: {film / 'data.js'}; open {film / 'index.html'}?t=40 to look at a frame")
        return film / "index.html"

    t_a = time.time()
    master = master_audio(run, a.music, voice)
    log(f"sound: {'file ' + a.music if a.music else 'music made in code'}, voice {a.voice} ({time.time() - t_a:.0f} s)")
    mt.DURATION = DURATION   # the teaser's frame renderer reads its module's DURATION
    t_r = time.time()
    frames = asyncio.run(mt.render_frames(run, workers=a.workers))
    log(f"frames: {int(DURATION * FPS)} in {time.time() - t_r:.0f} s")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    mp4 = out_dir / f"closing-film-{stamp}.mp4"
    mt.run(["ffmpeg", "-v", "error", "-y", "-framerate", FPS, "-i", frames / "%05d.jpg", "-i", master,
            "-c:v", "libx264", "-preset", "medium", "-crf", 18, "-vf", "scale=in_range=pc:out_range=tv,format=yuv420p", "-r", FPS,
            "-c:a", "aac", "-b:a", "192k", "-t", DURATION, "-movflags", "+faststart", mp4])
    shutil.copy(mp4, out_dir / "closing-film-latest.mp4")
    dur = float(mt.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", mp4]).stdout)
    if not a.keep_frames:
        shutil.rmtree(frames, ignore_errors=True)
    rec = {"at": datetime.now().isoformat(timespec="seconds"), "mp4": str(mp4), "seconds_long": dur, "hero": hero["id"],
           "excluded": sorted(exclude), "order": [x["id"] for x in order], "stats": str(stats_path) if stats_path else None,
           "cards": [c.get("label") for c in data["cards"]], "same_count": data["sameCount"], "music": a.music or "code", "voice": a.voice, "lines": timing,
           "seconds": {"total": round(time.time() - t0, 1), "frames": round(time.time() - t_r, 1)}}
    hist = json.loads((run / "render.json").read_text()) if (run / "render.json").exists() else []
    (run / "render.json").write_text(json.dumps(hist + [rec], ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"{mp4}  ({dur:.2f} s, {len(order)} apps, {time.time() - t0:.0f} s in all)")
    if a.upload:
        import teaser_watch   # same folder: the projector page plays the server's latest.mp4
        teaser_watch.upload(out_dir / "closing-film-latest.mp4")
    return mp4


def parse_args():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = argparse.ArgumentParser(add_help=False)
    c.add_argument("--course", help="only apps of this course (the wall's `course` field)")
    c.add_argument("--day", action="append", default=[], help="only apps created on this day (YYYY-MM-DD); repeat for more")
    c.add_argument("--files", help="only apps that ran on this dataset, e.g. gc (Venice's wall mixes several exercises)")
    c.add_argument("--query", default="toys", help="typed into every tool (default: toys, five paragraphs of CRC General Comments)")
    c.add_argument("--max-apps", type=int, default=20)
    c.add_argument("--ids", help="only these wall ids, comma-separated (to try a few again)")
    c.add_argument("--no-score", action="store_true", help="skip the bake-off checks (faster; the ranking then has less to go on)")
    c.add_argument("--out", default=str(HERE / "out"))
    r = argparse.ArgumentParser(add_help=False)
    r.add_argument("--hero", default="auto", help="the wall id of the tool that opens the film (contact.html), or auto")
    r.add_argument("--exclude", help="wall ids to leave out, comma-separated")
    r.add_argument("--stats", help="stats.json of tools/day_bundle.py (default: tools/out/days/<day>-<course>/stats.json if it exists)")
    r.add_argument("--label", default="", help="the room, e.g. Geneva")
    r.add_argument("--date-text", default=None, help="the date as shown (default: from a single --day)")
    r.add_argument("--thanks", help="one line on the end card, e.g. 'With Jennifer, Milica, Ilya and Domenico'")
    r.add_argument("--music", help="a prepared track instead of the music made in code")
    r.add_argument("--voice", default="scratch", help="the narration (film90/narration.txt): scratch (macOS, free; for tests), "
                   "eleven (ElevenLabs, Sarah; needs ELEVENLABS_API_KEY in ~/.env), a folder of v01.mp3 … recorded by hand, or none")
    r.add_argument("--tempo", type=float, default=1.2, help="speed of the ElevenLabs voice (Sarah reads slowly; the landing film used 1.27)")
    r.add_argument("--pairs", action="store_true", help="the room worked in pairs (Geneva): the narration says so")
    r.add_argument("--workers", type=int, default=6)
    r.add_argument("--upload", action="store_true", help="copy the film to the studio server (the projector page plays it)")
    r.add_argument("--keep-frames", action="store_true")
    r.add_argument("--data-only", action="store_true", help="write data.js and stop (to look at frames in a browser)")
    sub.add_parser("capture", parents=[c], help="run every app and take its shots")
    p = sub.add_parser("render", parents=[r], help="make the film from a capture folder")
    p.add_argument("run", help="the capture folder, out/film-<time>")
    sub.add_parser("all", parents=[c, r], help="capture, then render with the best-ranked opening tool")
    return ap.parse_args()


if __name__ == "__main__":
    args = parse_args()
    if args.cmd == "capture":
        capture(args)
    elif args.cmd == "render":
        render(args)
    else:
        args.run = str(capture(args))
        render(args)
