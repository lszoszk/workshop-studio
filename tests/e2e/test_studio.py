"""End-to-end test of the studio in recorded mode (no model, no server, no cost).

    python3 -m pytest tests/e2e -q

Serves site/ on a free port, drives headless Chrome through a participant's path:
build the first request from its card (in plan mode: the recorded planning session, its
questions, the plan on the stage, Build), Run x3, Trace, saving the app and opening
it offline from disk, a reload; then what a
participant is shown at each step (Hick's law), recorded mode refusing free requests,
the phone hand-off page and the absence of technical jargon. A fake server stands in
for a live model to test what recorded mode cannot: switching country, asking the
model directly (with the paragraph that does not exist), changing a plan, and the
reference shelf's excerpts going out with a message.

?planpace=1 plays a planning session's notes in one second instead of 80 seconds.
"""
import functools
import os
import http.server
import urllib.parse
import importlib.util
import json
import re
import urllib.request
import threading
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

SITE = Path(__file__).resolve().parents[2] / "site"
# the events' packs (6.12.2026): the private repository's site/, laid over site/ as the studio's server does (deploy.sh).
# These tests use the event courses (full, venice, geneva); without the private repository next to this one they are
# skipped, and tests/e2e/test_demo.py covers what the public site alone serves.
PACKS = Path(os.environ.get("STUDIO_PACKS", SITE.parents[1] / "workshop-studio-events")) / "site"
pytestmark = pytest.mark.skipif(not PACKS.is_dir(), reason=f"the events' packs are not at {PACKS} (STUDIO_PACKS=path)")
TOOLS = SITE.parent / "tools"
SHELF_MOCK = Path(__file__).with_name("shelf_mock.json")   # three pages, served as data/shelf.json where a test needs the shelf
JARGON = re.compile(r"\b(tokens?|fingerprint|hash|regular expression|regex|JSON|HTML|SSE|API|iframe|sandbox)\b", re.I)


@pytest.fixture(scope="module")
def base_url():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def translate_path(self, path):   # a file site/ does not have comes from the packs' layer
            local = super().translate_path(path)
            other = PACKS / Path(local).relative_to(SITE) if Path(local).is_relative_to(SITE) else None
            return str(other) if other and not os.path.exists(local) and other.exists() else local

    class Server(http.server.ThreadingHTTPServer):
        request_queue_size = 64   # the default backlog of 5 resets Chrome's parallel loads at boot

    handler = functools.partial(Quiet, directory=str(SITE))
    with Server(("127.0.0.1", 0), handler) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{srv.server_address[1]}/"
        srv.shutdown()


APP = ("Here is the app.\n```html\n<!doctype html><html><head><title>Count</title></head><body>"
       "<h1 id=c></h1><a id=jump href=\"#below\">jump</a><div id=below style=\"margin-top:1500px\">below</div>"
       "<script>const u = WORKSHOP_DATA.uhri; document.getElementById('c').textContent = u.country + ' ' + u.count;"
       "</script></body></html>\n```")
# edit mode: a change that fits the app above, one that does not, and the whole file the studio then asks for
EDIT_FITS = ("Now it says how many in words.\n```edit\n<<<<<<< SEARCH\nu.country + ' ' + u.count;\n=======\n"
             "u.country + ': ' + u.count + ' records';\n>>>>>>> REPLACE\n```")
EDIT_MISSES = ("Added a footer.\n```edit\n<<<<<<< SEARCH\n<p>a line that is not in the app</p>\n=======\n"
               "<p>a line that is not in the app</p><footer>Source: UHRI</footer>\n>>>>>>> REPLACE\n```")
APP_FOOTER = APP.replace("</body>", "<footer>Source: UHRI</footer></body>")
# automatic repair: an app that fails as it opens, and the one-line edit that repairs it
APP_BROKEN = APP.replace("<script>const u", "<script>undefinedHelper();\nconst u")
EDIT_REPAIR = ("Removed the call to a function that does not exist.\n```edit\n<<<<<<< SEARCH\nundefinedHelper();\n=======\n"
               "\n>>>>>>> REPLACE\n```")
# an app on the participant's own file (own-files.js)
APP_OWN = ("Here is your table.\n```html\n<!doctype html><html><head><title>Mine</title></head><body><h1 id=c></h1>"
           "<script>const d = WORKSHOP_DATA.own_1; document.getElementById('c').textContent = d.count + ' rows, first: ' + d.records[0].Name;"
           "</script></body></html>\n```")
# a checker built as a form: one that stops the submission itself, one that does not (the frame's policy stops it)
APP_FORM = ("Here is the checker.\n```html\n<!doctype html><html><head><title>Form</title></head><body>"
            "<form id=f><textarea>x</textarea><button id=go>Check</button></form><p id=out>none</p>"
            "<form id=g><button id=go2>Check again</button></form><p id=out2>none</p>"
            "<script>document.getElementById('f').addEventListener('submit', (e) => { e.preventDefault(); document.getElementById('out').textContent = 'checked'; });"
            "document.getElementById('g').addEventListener('submit', () => { document.getElementById('out2').textContent = 'ran'; });"
            "</script></body></html>\n```")
# Geneva's Verbatim finder (it needs no country file) and a change to it; the "ideas" the fake model proposes ask for the second
APP_G1 = ("The finder.\n```html\n<!doctype html><html><head><title>Verbatim finder</title></head><body><h1 id=c>Verbatim finder</h1>"
          "<script>document.getElementById('c').textContent += ' ready';</script></body></html>\n```")
APP_G1_HINT = APP_G1.replace("Verbatim finder</title>", "Verbatim finder with hints</title>").replace("ready", "ready, with hints")
PLAN_V2 = ("Here is the revised plan.\n\n```markdown\n## Context\nThe same dashboard, revised.\n\n"
           "## The app, screen by screen\n1. A line chart of the records per year.\n2. The table of records.\n```")


FEEDBACK = []   # what the fake server received from the Feedback form
EVENTS = []     # the activity records it received (POST /events)
ROOM = []       # the facilitator's messages to the room that the fake server hands out (GET /room); empty by default
ROOM_IN = []    # what participants wrote to the facilitator (POST /room)
HEALTH = {"ok": True, "accepting": True, "mode": "live"}   # what the fake's /health reports; a test changes it (and puts it back)
FAIL = {"model_failed": False}                              # True: every chat request fails with model_failed (502), as when the provider is down


@pytest.fixture(scope="module")
def fake_api():
    """A stand-in for the studio server (docs/api-contract.md): one seat, canned answers, a wall."""
    calls, wall, busy_asks = [], [], []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def head(self, status, ctype):
            self.send_response(status)
            self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin") or "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Content-Type", ctype)
            self.end_headers()

        def do_OPTIONS(self):
            self.head(204, "text/plain")

        def do_GET(self):
            if self.path.endswith("/health"):
                body = dict(HEALTH)
            elif self.path.endswith("/seat/TEST22"):
                body = {"seat": "TEST22", "country": "Colombia", "budget_total": 8, "budget_left": 7.5, "disabled": False}
            elif self.path.endswith("/seat/OFF222"):   # a code switched off after its workshop
                body = {"seat": "OFF222", "country": "Colombia", "budget_total": 3, "budget_left": 1.2, "disabled": True}
            elif "/room?" in self.path:
                body = {"items": ROOM}
            elif urllib.parse.urlparse(self.path).path.endswith("/gallery"):
                course = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("course", [None])[0]
                body = [{k: v for k, v in w.items() if k != "html"} for w in reversed(wall) if not course or w.get("course") == course]
            elif "/gallery/" in self.path:
                page = next((w["html"] for w in wall if self.path.endswith("/" + w["id"])), None)
                if page is None:
                    return self.head(404, "text/html")
                self.head(200, "text/html")
                return self.wfile.write(page.encode())
            else:
                return self.head(404, "application/json")
            self.head(200, "application/json")
            self.wfile.write(json.dumps(body).encode())

        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path.endswith("/gallery"):
                name = req.get("name")
                if name is not None and not re.fullmatch(r"[\w .,'’()&-]{1,40}", name):   # the server's rule: 40 characters, no markup
                    self.head(400, "application/json")
                    return self.wfile.write(json.dumps({"code": "bad_name", "error": "Use up to 40 letters, digits and spaces for the name."}).encode())
                gid = f"1200{len(wall):02d}-{len(wall):08x}"
                wall.append({"id": gid, "who": "w-" + str(req.get("seat"))[::-1], "country": req.get("country") or "Colombia", "title": req.get("title"),
                             "name": name, "course": req.get("course"),
                             "model": req.get("model"), "prompt_id": req.get("prompt_id"), "files": req.get("files") or [],
                             "created": "2026-12-04T10:4%d:00" % len(wall), "html": req["html"]})
                self.head(200, "application/json")
                return self.wfile.write(json.dumps({"ok": True, "id": gid}).encode())
            if self.path.endswith("/events"):
                EVENTS.append(req)
                self.head(200, "application/json")
                return self.wfile.write(json.dumps({"ok": True}).encode())
            if self.path.endswith("/room"):
                ROOM_IN.append(req)
                self.head(200, "application/json")
                return self.wfile.write(json.dumps({"ok": True, "id": len(ROOM_IN)}).encode())
            if self.path.endswith("/feedback"):
                FEEDBACK.append(req)
                self.head(200, "application/json")
                return self.wfile.write(json.dumps({"ok": True, "id": "f1"}).encode())
            calls.append(req)
            last = req["messages"][-1]["content"]
            if HEALTH["mode"] == "recorded":   # the facilitator's switch: the server refuses the chat
                self.head(503, "application/json")
                return self.wfile.write(json.dumps({"error": "The facilitator has switched the studio to recorded answers.", "code": "recorded_mode"}).encode())
            if FAIL["model_failed"]:
                self.head(502, "application/json")
                return self.wfile.write(json.dumps({"error": "The model did not answer. Try again, or use the other model.", "code": "model_failed"}).encode())
            if req.get("fallback") is False and "busy please" in last:   # the 1st, 3rd... such request: the model is busy
                busy_asks.append(1)
                if len(busy_asks) % 2:
                    self.head(503, "application/json")
                    return self.wfile.write(json.dumps({"code": "model_busy", "error": "The model is busy right now. Try again in a minute, or use the other model."}).encode())
            self.head(200, "text/event-stream")
            events = []
            if "exactly three alternative improvements" in last:   # the g1-improve request: one idea for each perspective it names
                ids = re.findall(r"^- (\w+): ", last, re.M)
                ideas = [{"title": f"Idea about {i}", "perspective": i, "what": f"It changes something for {i}.", "why": f"It matters for {i}.",
                          "request": f"Add a hint about {i}."} for i in ids]
                events.append({"delta": "Here are three ideas.\n```json\n" + json.dumps({"ideas": ideas}) + "\n```"})
            elif req["purpose"] == "build" and "Add a hint about" in last:
                events.append({"delta": APP_G1_HINT})
            elif req["purpose"] == "build" and last.startswith(G1HEAD):
                events.append({"delta": APP_G1})
            elif req["purpose"] == "build" and "busy please" in last:
                events.append({"delta": APP_G1_HINT})
            elif req["purpose"] == "build" and "how are you" in last.lower():
                events.append({"delta": "I'm well, thank you! Ask me anything, or drag a file into the chat to build an app."})
            elif req["purpose"] == "build" and "how should a bar chart" in last.lower():
                events.append({"delta": "Sort the bars, label them directly and start the axis at zero."})
            elif req["purpose"] == "build" and "a counter that breaks" in last.lower():
                events.append({"delta": APP_BROKEN})
            elif req["purpose"] == "build" and "The app shows this error" in last and "undefinedHelper" in last:
                events.append({"delta": EDIT_REPAIR})
            elif req["purpose"] == "build" and "say how many in words" in last.lower():
                events.append({"delta": EDIT_FITS})
            elif req["purpose"] == "build" and "add a footer" in last.lower():
                events.append({"delta": EDIT_MISSES})
            elif req["purpose"] == "build" and "did not match the current code" in last:
                events.append({"delta": APP_FOOTER})
            elif req["purpose"] == "build" and "Reply with the whole revised plan" in last:
                events.append({"reasoning": "They want a line per year; add it to the screens."})
                events.append({"delta": PLAN_V2})
            elif req["purpose"] == "build" and "a query that breaks" in last.lower():
                events.append({"delta": "I will count them.\n```query\nreturn WORKSHOP_DATA.uhri.records.map((r) => r.nothere.length);\n```"})
            elif req["purpose"] == "build" and "a query with a typo" in last.lower():
                events.append({"delta": "I will count them.\n```query\nreturn {title: 'Count' columns: ['n'], rows: []};\n```"})
            elif req["purpose"] == "build" and "a query that awaits" in last.lower():
                events.append({"delta": "I will count them.\n```query\nconst n = await Promise.resolve(WORKSHOP_DATA.uhri.records.length);\nreturn {title: 'Count', columns: ['Records'], rows: [[n]], note: 'all records'};\n```"})
            elif req["purpose"] == "build" and "a checker with a form" in last.lower():
                events.append({"delta": APP_FORM})
            elif req["purpose"] == "build" and "WORKSHOP_DATA.own_1" in last:
                events.append({"delta": APP_OWN})
            elif req["purpose"] == "build":
                events.append({"reasoning": "Plan: read the country and the count from the data."})
                events.append({"delta": APP})
            elif "paragraph 97" in last:
                events.append({"delta": "Paragraph 97 calls on States Parties to integrate environmental impact assessments."})
            else:
                events.append({"delta": "About 2,000, most of them from the Universal Periodic Review."})
            for e in events:
                self.wfile.write(f"data: {json.dumps(e)}\n\n".encode())
            usage = {"model": req["model"], "model_label": "Mistral Large 3", "host": "Mistral", "zdr": True,
                     "prompt_tokens": 100, "completion_tokens": 50, "cost": 0.001, "seconds": 0.2, "budget_left": 7.4}
            self.wfile.write(f"event: usage\ndata: {json.dumps(usage)}\n\nevent: done\ndata: {{}}\n\n".encode())

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), H) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{srv.server_address[1]}/studio-api", calls
        srv.shutdown()


@pytest.fixture(scope="module")
def pw():
    with sync_playwright() as p:   # one per module: a second one cannot start while the first runs
        yield p


@pytest.fixture(scope="module")
def browser(pw):
    # STUDIO_BROWSER=chrome|msedge|firefox|webkit runs the tests in another browser (3.12.2026: the check before Geneva)
    which = os.environ.get("STUDIO_BROWSER", "")
    if which in ("chrome", "msedge"):
        b = pw.chromium.launch(channel=which)
    elif which in ("firefox", "webkit"):
        b = getattr(pw, which).launch()
    else:
        try:
            b = pw.chromium.launch()
        except Exception:
            b = pw.chromium.launch(channel="chrome")
    yield b
    b.close()


def started(page):
    page.wait_for_function("() => document.getElementById('countryCount').textContent !== '—' && document.querySelectorAll('#suggest button').length > 0", timeout=20000)


def built(page, n):
    page.wait_for_function(f"() => document.querySelectorAll('#versions [data-v]').length === {n} && document.getElementById('building').hidden", timeout=90000)


def app_frame(page):
    """The visible preview iframe (the studio double-buffers two)."""
    page.wait_for_selector(".viewport > iframe:not(.back)", state="attached")
    return page.frame_locator(".viewport > iframe:not(.back)")


def look(page, item):
    """Open the Look inside menu and pick an item."""
    page.click("#lookBtn")
    page.click(f"#{item}")


def add_file(page, key):
    """Put a file from the shelf into the chat: from the stage before the first app, or from the
    drawer after it."""
    if page.is_visible(f"#shelf .fcard[data-key={key}]"):
        page.click(f"#shelf .fcard[data-key={key}] [data-act=add]")
    else:
        page.click("#filesBtn")
        page.click(f"#drawerShelf .fcard[data-key={key}] [data-act=add]")
        page.click("#drawerClose")


def pick(page, title):
    """Pick a suggestion; it fills the message box (a workshop app's once its planning session has loaded)."""
    page.locator("#suggest button", has_text=title).click()
    page.wait_for_function("() => document.getElementById('input').value.trim().length > 0")


def plan_through(page, choose=()):
    """Answer each question card (option `choose[i]`, 0-based, or the recommended one) until the
    plan is offered for building."""
    i = 0
    while True:
        page.wait_for_selector(".msg.ask:not(.answered), .approve button.primary:not([disabled])", timeout=60000)
        card = page.locator(".msg.ask:not(.answered)")
        if not card.count():
            return
        k = choose[i] if i < len(choose) and choose[i] is not None else None
        (card.locator(".ask-opt").nth(k) if k is not None else card.locator(".ask-opt:has(.rec)")).click()
        i += 1


def build_plan(page):
    page.locator(".approve button.primary:not([disabled])").last.click()


# Geneva as it ran (?course=geneva-live, private pack): the participant writes a brief on a card instead of picking a suggestion
G1 = "?course=geneva-live&via=replay&planpace=1&reset=1"
G1PACK = json.loads((SITE / "data/planning/g1-verbatim.json").read_text())
G1HEAD = "Build this app. Follow my prompt and the plan; where they differ, the plan wins; where both are silent, keep it simple."


def g1_started(page):
    """Geneva has no suggestion buttons: the studio is ready when the data card, a plan put back after a reload or an app
    is up. From the data card, "Write your prompt" brings the prompt card (on the stage)."""
    page.wait_for_function("() => document.getElementById('countryCount').textContent !== '—' && (document.querySelector('.data-card, #promptView:not([hidden]), #versions [data-v]') || !document.getElementById('planView').hidden)", timeout=20000)
    if page.is_visible("#dataNext"):
        page.click("#dataNext")
        page.wait_for_selector(".brief-card", timeout=20000)


def test_geneva_starts_with_the_data(base_url, browser):
    """Data before the prompt: the chat opens on the file's counts with "Look inside the file", the bar starts with Data,
    and the prompt card waits. Looking inside marks Data and opens the file alone (the prompt opens only when asked for);
    skipping Data opens the prompt."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + G1)
    page.wait_for_selector(".data-card", timeout=20000)
    page.wait_for_function("() => /7,304 paragraphs/.test(document.querySelector('.data-card').textContent)", timeout=20000)
    assert page.locator("#progressSteps li .pl").all_inner_texts()[:2] == ["Data", "Prompt"]
    assert not page.is_visible("#promptView")
    assert page.locator("#log .msg").nth(0).inner_text().startswith("Hello! Start with the data")   # the greeting, then the card
    page.click("#dataLook")
    page.wait_for_selector("#drawer .json-view", timeout=20000)
    assert page.locator("#progressSteps li.done").count() == 1 and page.is_visible("#dataNext")
    page.click("#drawerClose")
    assert not page.is_visible("#promptView")
    page.goto(base_url + G1)                                 # a fresh start: skipping Data also brings the brief
    page.wait_for_selector("#dataNext", timeout=20000)
    page.click("#progressSteps .pskip")
    page.wait_for_selector(".brief-card", timeout=20000)
    assert page.locator("#progressSteps li.done").count() == 1
    ctx.close()


def test_nothing_starts_behind_the_password_gate(base_url, browser, fake_api):
    """On GitHub Pages gate.js asks for the preview's password first. The studio must not start behind it, or its seat question
    (a modal dialog) covers the password. The gate is off on localhost, so the test sets the gate's flag itself."""
    api, _ = fake_api
    url = f"{base_url}?api={api}&course=geneva-live&reset=1"
    ctx = browser.new_context()
    page = ctx.new_page()
    page.goto(url)
    page.wait_for_selector("#seatDialog[open]")               # no gate: the seat question, as before
    ctx.close()
    ctx = browser.new_context()
    ctx.add_init_script("window.wsGated = true")
    page = ctx.new_page()
    asked = []
    page.on("request", lambda r: asked.append(r.url) if "/health" in r.url or "/seat/" in r.url else None)
    page.goto(url)
    page.wait_for_timeout(1500)
    assert not page.evaluate("document.getElementById('seatDialog').open") and asked == []
    ctx.close()


# Geneva's quiet extras (course flag eggs, the footer's switch): see "Geneva's quiet extras" in studio.js
EGG_SEL = ".egg, .pk-walk, .v1991-note"


def eggs_page(browser, base_url, on=False, url=G1, reduced=False, width=1440):
    """A Geneva page whose browser already has the switch on (or off, the default); returns (context, page)."""
    ctx = browser.new_context(viewport={"width": width, "height": 900})
    if on:
        ctx.add_init_script("try { if (!localStorage.getItem('ws:geneva')) localStorage.setItem('ws:geneva', 'on'); } catch (e) {}")
    page = ctx.new_page()
    if reduced:
        page.emulate_media(reduced_motion="reduce")
    page.goto(base_url + url)
    page.wait_for_function("() => document.getElementById('footWho').textContent.length > 0", timeout=20000)
    return ctx, page


def shown_eggs(page):
    return page.eval_on_selector_all(EGG_SEL, "els => els.filter(e => e.getClientRects().length).map(e => e.id || e.className)")


def recorded_seven(page):
    """Recorded mode, the whole session: all seven steps done (no wall question: recorded mode has no wall)."""
    recorded_first_app(page)
    page.wait_for_selector(".test-card")
    for i in range(3):
        page.locator(".test-card .tline input").nth(i).check()
    page.locator("#suggest button", has_text="Suggest three improvements").click()
    page.wait_for_selector(".msg.ideas .idea")
    page.locator(".msg.ideas .idea").nth(1).locator("[data-a=build]").click()
    built(page, 2)
    page.wait_for_function("() => document.querySelectorAll('#progressSteps li.done').length === 7", timeout=30000)


def test_the_geneva_switch_is_for_geneva_only(base_url, browser):
    """Full and Venice show no switch and carry none of the extras; in Geneva the switch is there, off, and nothing shows."""
    for course in ("full", "venice"):
        ctx, page = eggs_page(browser, base_url, url=f"?course={course}&via=replay&reset=1")
        assert not page.is_visible("#genevaBtn") and page.locator(".egg, .pk-walk, .v1991-note").count() == 0
        assert page.evaluate("document.documentElement.dataset.geneva") is None
        ctx.close()
    ctx, page = eggs_page(browser, base_url)
    assert page.is_visible("#genevaBtn") and page.inner_text("#genevaBtn") == "Geneva: off" and page.get_attribute("#genevaBtn", "aria-pressed") == "false"
    assert page.evaluate("document.documentElement.dataset.geneva") is None and shown_eggs(page) == []
    ctx.close()


def test_geneva_switch_shows_the_jet_and_the_morse_and_is_remembered(base_url, browser, fake_api):
    """On: the Jet d'Eau stands at the end of the bar with --jet at the steps done out of seven, and the Morse button opens a bubble
    with one sentence and the ITU source (Escape or a click elsewhere closes it). The switch survives a reload; off hides at once."""
    api, _ = fake_api
    ctx, page = eggs_page(browser, base_url)
    page.click("#genevaBtn")
    assert page.inner_text("#genevaBtn") == "Geneva: on" and page.get_attribute("#genevaBtn", "aria-pressed") == "true"
    assert page.evaluate("document.documentElement.dataset.geneva") == "on"
    assert page.is_visible("#jetBtn") and page.is_visible(".egg.morse") and page.evaluate("localStorage.getItem('ws:geneva')") == "on"
    jet = lambda: float(page.eval_on_selector("#jetBtn", "e => getComputedStyle(e).getPropertyValue('--jet')"))
    assert jet() == 0 and page.get_attribute("#jetBtn", "aria-label") == "Jet d'Eau: 0 of 7 steps"
    assert page.locator(".egg.morse .mc b").all_inner_texts() == list("GENEVA")          # each letter over its code
    assert page.eval_on_selector_all(".egg.morse .mc i", "els => els.map(e => e.dataset.code)") == ["−−·", "·", "−·", "·", "···−", "·−"]
    assert page.get_attribute(".egg.morse", "aria-label") == "GENEVA in Morse code"
    page.click(".egg.morse")
    pop = page.locator(".fact-pop")
    assert "ITU, where you are today, was founded on 17 May 1865" in pop.inner_text()
    link = pop.locator("a")
    assert link.get_attribute("href") == "https://www.itu.int/en/history/Pages/ITUBorn1865.aspx" and link.get_attribute("target") == "_blank"
    assert link.get_attribute("rel") == "noopener" and link.inner_text() == "ITU, Born in 1865"
    page.keyboard.press("Escape")
    assert page.locator(".fact-pop").count() == 0
    page.click(".egg.morse")
    page.click("#log")
    assert page.locator(".fact-pop").count() == 0
    page.click("#jetBtn")
    assert "500 litres of water a second 140 metres into the air" in page.inner_text(".fact-pop") and page.locator(".fact-pop a").get_attribute("href") == "https://ww2.sig-ge.ch/en/node/94"
    page.reload()
    page.wait_for_function("() => document.getElementById('footWho').textContent.length > 0", timeout=20000)
    assert page.inner_text("#genevaBtn") == "Geneva: on" and page.is_visible("#jetBtn")
    page.click(".egg.morse")
    page.click("#genevaBtn")                                  # off: the bubble and every extra go at once
    assert page.inner_text("#genevaBtn") == "Geneva: off" and shown_eggs(page) == [] and page.locator(".fact-pop").count() == 0
    assert page.evaluate("document.documentElement.dataset.geneva") is None
    page.click("#genevaBtn")
    assert page.is_visible("#jetBtn")
    ctx.close()
    # the jet follows the steps done
    ctx, page = eggs_page(browser, base_url, on=True, url=f"?api={api}&course=geneva-live&planpace=1&reset=1#s=TEST22")
    g1_started(page)
    g1_plan(page)
    build_plan(page)
    built(page, 1)
    page.wait_for_function("() => document.querySelectorAll('#progressSteps li.done').length === 5", timeout=20000)
    assert abs(float(page.eval_on_selector("#jetBtn", "e => getComputedStyle(e).getPropertyValue('--jet')")) - 5 / 7) < 0.01
    assert page.get_attribute("#jetBtn", "aria-label") == "Jet d'Eau: 5 of 7 steps" and "full" not in page.get_attribute("#jetBtn", "class")
    ctx.close()


def test_geneva_drive_turns_while_the_model_works(base_url, browser):
    """While the planner works a small Geneva drive stands next to its label; a click opens its fact; it goes when the work ends."""
    ctx, page = eggs_page(browser, base_url, on=True)
    g1_started(page)
    page.fill("#briefTopic", "freedom of expression online")
    send_prompt(page)
    page.wait_for_selector(".msg .thought .egg.drive", timeout=20000)
    page.locator(".msg .thought .egg.drive").first.click(force=True)   # it turns, so it is never "stable" for Playwright in Firefox
    assert page.locator(".fact-pop a").get_attribute("href") == "https://en.wikipedia.org/wiki/Geneva_drive"
    assert "turns steady rotation into single steps" in page.inner_text(".fact-pop")
    page.keyboard.press("Escape")
    plan_through(page)
    page.wait_for_function("() => !document.querySelector('.msg .thought .egg.drive')", timeout=20000)
    ctx.close()


def test_view_as_1991_is_a_view_only(base_url, browser):
    """"1991" shows the app with no <style>, no stylesheet link and no style="" and says so; off, the original is back. The
    versions, the progress and the saved work are the same afterwards; a new version, or the switch, ends it."""
    from playwright.sync_api import expect
    ctx, page = eggs_page(browser, base_url, on=True)
    assert not page.is_visible("#v1991Btn")                   # no app on the stage yet
    recorded_first_app(page)
    assert page.is_visible("#v1991Btn") and not page.is_visible(".v1991-note")
    frame = app_frame(page)
    expect(frame.locator("style")).not_to_have_count(0)
    before = (saved_versions(page), steps_done(page), page.locator("#versions [data-v]").count(), page.inner_text("#versions"))
    page.click("#v1991Btn")
    expect(frame.locator("style")).to_have_count(0)
    page.wait_for_selector(".viewport > iframe:not(.back)")
    expect(app_frame(page).locator("style, link[rel=stylesheet], [style]")).to_have_count(0)
    expect(app_frame(page).locator("body *").first).to_be_attached()
    assert page.get_attribute("#v1991Btn", "aria-pressed") == "true"
    assert page.inner_text(".v1991-note").startswith("Viewing as 1991: no styles, only structure")
    page.click(".v1991-note [data-egg=web]")
    assert "The first website, info.cern.ch, had no styles at all" in page.inner_text(".fact-pop")
    assert [a.get_attribute("href") for a in page.locator(".fact-pop a").all()] == [
        "https://home.cern/science/computing/the-birth-of-the-web/short-history-web/", "https://info.cern.ch/hypertext/WWW/TheProject.html"]
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    assert (saved_versions(page), steps_done(page), page.locator("#versions [data-v]").count(), page.inner_text("#versions")) == before
    page.click("#v1991Btn")
    expect(app_frame(page).locator("style")).not_to_have_count(0)
    assert not page.is_visible(".v1991-note") and page.get_attribute("#v1991Btn", "aria-pressed") == "false"
    # the switch ends the view too
    page.click("#v1991Btn")
    expect(app_frame(page).locator("style")).to_have_count(0)
    page.click("#genevaBtn")
    expect(app_frame(page).locator("style")).not_to_have_count(0)
    assert not page.is_visible("#v1991Btn") and saved_versions(page) == before[0]
    ctx.close()


def test_the_peacock_walks_once_at_seven_of_seven_when_the_switch_is_on(base_url, browser):
    """At 7 of 7 with the switch on a peacock walks across the footer once, then stays at its left and opens its fact. With the
    switch off nothing walks; switched on later it just stands there."""
    ctx, page = eggs_page(browser, base_url, on=True)
    assert not page.is_visible("#peacockBtn")
    recorded_seven(page)
    page.wait_for_selector(".pk-walk", state="attached")
    assert page.locator(".pk-walk").count() == 1 and not page.is_visible("#peacockBtn")
    page.wait_for_selector(".pk-walk", state="detached", timeout=8000)
    assert page.is_visible("#peacockBtn") and page.evaluate("localStorage.getItem('ws:peacock')") == "1"
    assert page.evaluate("document.getElementById('peacockBtn').nextElementSibling.id") == "footWho"
    page.click("#peacockBtn")
    assert page.locator(".fact-pop a").get_attribute("href") == "https://www.ungeneva.org/en/about/palais-des-nations/ariana-park"
    assert "Peacocks roam freely in the Ariana Park" in page.inner_text(".fact-pop")
    page.keyboard.press("Escape")
    ctx.close()
    ctx, page = eggs_page(browser, base_url)                  # switch off at 7 of 7
    recorded_seven(page)
    page.wait_for_timeout(800)
    assert page.locator(".pk-walk").count() == 0 and not page.is_visible("#peacockBtn")
    page.click("#genevaBtn")
    assert page.is_visible("#peacockBtn") and page.locator(".pk-walk").count() == 0
    ctx.close()


def test_the_peacock_waits_for_the_wall_question(base_url, browser, fake_api):
    """With a wall to send to, "Show it to the room?" opens first; the peacock walks after it is closed."""
    api, _ = fake_api
    ctx, page = eggs_page(browser, base_url, on=True, url=f"?api={api}&course=geneva-live&planpace=1&reset=1#s=TEST22")
    g1_started(page)
    g1_plan(page)
    build_plan(page)
    built(page, 1)
    page.wait_for_selector(".test-card")
    for i in range(3):
        page.locator(".test-card .tline input").nth(i).check()
    page.fill("#input", "Add a hint about speed.")
    page.click("#sendBtn")
    built(page, 2)
    page.wait_for_selector("#wallDialog[open]")
    page.wait_for_timeout(600)
    assert page.locator(".pk-walk").count() == 0
    page.click("#wallDialog button:has-text('Not now')")
    page.wait_for_selector(".pk-walk", state="attached", timeout=3000)
    ctx.close()


def test_the_extras_stand_still_for_reduced_motion(base_url, browser):
    """With prefers-reduced-motion: reduce no extra has a running animation or transition: the jet shows its height, the drive
    stands still, the peacock stands in the footer for a few seconds instead of walking."""
    running = """() => document.getAnimations().filter(a => a.playState === 'running' && a.effect && a.effect.target &&
        a.effect.target.closest && a.effect.target.closest('.egg, .pk-walk, .progress-wrap')).map(a => a.animationName || a.transitionProperty)"""
    ctx, page = eggs_page(browser, base_url, on=True, reduced=True)
    g1_started(page)
    page.fill("#briefTopic", "freedom of expression online")
    send_prompt(page)
    page.wait_for_selector(".msg .thought .egg.drive", timeout=20000)
    assert page.evaluate(running) == []
    plan_through(page)
    ctx.close()
    ctx, page = eggs_page(browser, base_url, on=True, reduced=True)
    recorded_seven(page)
    assert "full" in page.get_attribute("#jetBtn", "class")
    page.wait_for_selector(".pk-walk", state="attached")
    assert page.evaluate(running) == []
    box = page.locator(".pk-walk").bounding_box()
    page.wait_for_timeout(500)
    assert page.locator(".pk-walk").bounding_box() == box     # it stands where it is
    page.wait_for_selector(".pk-walk", state="detached", timeout=8000)
    assert page.is_visible("#peacockBtn") and page.evaluate(running) == []
    ctx.close()


def test_recorded_mode_works_with_the_extras_on(base_url, browser):
    """The backup plan is untouched: with the switch on, the recorded session still goes through all seven steps with no page error."""
    ctx, page = eggs_page(browser, base_url, on=True)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    recorded_seven(page)
    assert page.inner_text(BADGE) == "Recorded answers" and not errors, errors
    ctx.close()


def test_geneva_file_drawer_switches_json_and_excel(base_url, browser):
    """"What is in the file" shows the first three records as JSON, as the file stores them; a switch shows the same three as
    a spreadsheet, every field a column, and back. No file sizes."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + G1)
    page.wait_for_selector("#dataLook", timeout=20000)
    page.click("#dataLook")
    page.wait_for_selector("#drawerBody .inside-seg", timeout=20000)
    gc = json.loads((SITE / "data/gc.json").read_text())["records"]
    tab = lambda v: page.get_attribute(f"#drawerBody .inside-seg [data-v={v}]", "aria-selected")
    assert page.locator("#drawerBody .inside-seg button").all_text_contents() == ["JSON", "Excel"] and tab("json") == "true"
    assert page.is_visible("#drawerBody pre.json-view") and not page.is_visible("#drawerBody .sheet")
    assert page.locator("#drawerBody pre.json-view").inner_text().count('"symbol"') == 3
    assert " MB" not in page.inner_text("#drawerBody") and page.locator("#drawerBody .compare").count() == 0
    page.click("#drawerBody .inside-seg [data-v=sheet]")
    assert tab("sheet") == "true" and tab("json") == "false"
    assert page.is_visible("#drawerBody .sheet") and not page.is_visible("#drawerBody pre.json-view")
    assert page.locator("#drawerBody .sheet thead th").all_inner_texts() == [""] + list(gc[0])
    assert "footnotes" in page.locator("#drawerBody dl.fields dt").all_inner_texts() and "[object Object]" not in page.inner_text("#drawerBody")
    assert page.locator("#drawerBody .sheet tbody tr").count() == 3
    row = dict(zip(gc[0], page.locator("#drawerBody .sheet tbody tr").first.locator("td").all_inner_texts()))
    assert [row["symbol"], row["paragraph"], row["committee"], row["year"]] == [gc[0]["symbol"], str(gc[0]["paragraph"]), gc[0]["committee"], str(gc[0]["year"])]
    assert row["text"].startswith(gc[0]["text"][:30]) and row["text"].endswith("…")   # clipped, as Excel shows a long cell
    page.click("#drawerBody .inside-seg [data-v=json]")
    assert page.is_visible("#drawerBody pre.json-view") and not page.is_visible("#drawerBody .sheet")
    ctx.close()


def test_geneva_highlight_examples_fill_the_message_box(base_url, browser, fake_api):
    """Change something asks how (four ways); Describe a change puts "Change the plan: " in the box with three examples to
    edit before sending. In recorded mode the ways that need a model are switched off and say why; Change my answers and
    Another look stay."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + G1)                                  # recorded
    g1_started(page)
    g1_plan(page, "freedom of expression online")
    assert not page.is_visible("#planTools")                 # the plan on the stage is a document
    page.locator(".approve button.ghost").last.click()       # Change something: how?
    how = page.locator(".how-card")
    assert how.locator("[data-how]").all_inner_texts()[0].startswith("Change my answers") and how.locator("select").is_enabled()
    assert how.locator("[data-how=describe]").is_disabled() and how.locator("[data-how=edit]").is_disabled()
    assert "no model is connected" in how.locator("[data-how=describe]").inner_text()
    api, calls = fake_api
    page.goto(base_url + f"?api={api}&course=geneva-live&planpace=1&reset=1#s=TEST22")   # live
    g1_started(page)
    g1_plan(page, "freedom of expression online")
    change_how(page, "describe")
    assert page.input_value("#input") == "Change the plan: " and page.locator(".hl-card").count() == 1 and page.locator(".how-card").count() == 0
    assert all(b.is_enabled() for b in page.locator(".hl-card button").all())
    page.locator(".hl-card button", has_text="Languages").click()
    assert page.input_value("#input") == ("Change the plan: add a short note in French and Spanish explaining how to search, for colleagues "
                                          "who work in those languages (the paragraphs stay in English).")
    page.locator(".hl-card button", has_text="Accessibility").click()
    assert page.input_value("#input") == "Change the plan: make the app fully usable with a keyboard, with strong contrast and larger text."
    page.locator(".hl-card button", has_text="Something else").click()
    assert page.input_value("#input") == "Change the plan: "
    assert page.evaluate("document.activeElement.id") == "input" and page.evaluate("document.getElementById('input').selectionStart") == len("Change the plan: ")
    ctx.close()


def test_the_introductions_slides_step_through_and_zoom_out(base_url, browser):
    """slides/geneva-intro.html (3.12.2026): nine slides, arrows and the address's #n; the third shows one tool, and its
    one step zooms out to the six (the other tiles appear only then); Session 8 has its own title slide, and the methods
    close the deck as an annex; the screenshots are all there."""
    ctx = browser.new_context(viewport={"width": 1600, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "slides/geneva-intro.html#2")                # the problem first; one click: three ways to try AI on it
    page.wait_for_selector(".slide.s1b.on")
    shown = lambda: page.evaluate("() => [...document.querySelectorAll('.s1b .ways > div')].filter((d) => getComputedStyle(d).visibility === 'visible').length")
    assert "one Ctrl+F at a time" in page.inner_text(".s1b h1") and shown() == 0 and not page.is_visible(".s1b .ask")
    for n in (1, 2, 3):                                                 # the numbers stay; one way per click
        page.keyboard.press("ArrowRight")
        page.wait_for_selector(f".slide.s1b.on.step{n}")
        page.wait_for_timeout(500)
        assert shown() == n and page.is_visible(".s1b .figs") and page.inner_text("#pos") == "2 / 9"
    assert page.is_visible(".s1b .ask") and "Today, Session 8" in page.inner_text(".s1b .ways .pick")
    page.goto(base_url + "slides/geneva-intro.html#3")
    page.reload()                                                       # a new #n alone does not reload the deck
    page.wait_for_selector(".slide.s3.on")
    assert page.locator(".slide").count() == 9 and page.inner_text("#pos") == "3 / 9"
    assert page.evaluate("() => getComputedStyle(document.querySelectorAll('.s3 .tile')[1]).opacity") == "0"
    # the first tile is a clip of the search (typing, then the paragraphs); it plays here and stops on the next slide
    assert page.get_attribute("#clip", "src") == "geneva-intro/unhrdb-search.mp4"
    assert page.request.get(base_url + "slides/geneva-intro/unhrdb-search.mp4").ok
    page.keyboard.press("ArrowRight")
    page.wait_for_selector(".slide.s3.on.step1")
    assert page.inner_text("#pos") == "3 / 9" and "Six tools" in page.inner_text(".s3 h1")
    assert [b.split(".")[0] for b in page.locator(".s3 .principles b").all_inner_texts()] == [
        "No answer is generated", "The paragraph is the unit", "One click from the source"]   # the one method
    page.keyboard.press("ArrowRight")
    page.wait_for_function("() => location.hash === '#4'")
    assert page.evaluate("() => document.getElementById('clip').paused") and page.is_visible(".s5")   # then Venice
    page.goto(base_url + "slides/geneva-intro.html#7")
    page.reload()
    page.wait_for_selector(".slide.s8.on")
    assert "Session 8" in page.text_content(".s8 .kicker") and page.inner_text("#pos") == "7 / 9"
    page.goto(base_url + "slides/geneva-intro.html#9")                # the methods, at the end as an annex
    page.reload()
    page.wait_for_selector(".slide.s2.on")
    assert "Annex" in page.text_content(".s2 .kicker") and not page.is_visible(".s2 .yours")   # one click: what your tool uses
    page.keyboard.press("ArrowRight")
    page.wait_for_selector(".s2.step1 .yours")
    assert page.locator(".s2 .chip:visible").count() == 3 and page.inner_text("#pos") == "9 / 9"
    broken = page.evaluate("() => [...document.images].filter((i) => !i.complete || !i.naturalWidth).map((i) => i.src)")
    assert broken == [], broken
    # dark for the projector (a bright room), ?theme=light or D for light; the wall too
    assert page.get_attribute("html", "data-theme") == "dark"
    page.keyboard.press("d")
    assert page.get_attribute("html", "data-theme") == "light"
    page.goto(base_url + "slides/geneva-intro.html?theme=light#1")
    assert page.get_attribute("html", "data-theme") == "light"
    page.goto(base_url + "wall.html?course=geneva")
    assert page.get_attribute("html", "data-theme") == "dark"
    assert page.evaluate("() => getComputedStyle(document.body).backgroundColor") == "rgb(25, 24, 22)"
    ctx.close()


def test_the_introduction_reads_on_a_phone_and_fits_a_laptop(base_url, browser):
    """slides/geneva-intro.html (8.12.2026): on a phone the nine slides stand one under another, each in its last step,
    with no sideways scroll and no slide controls; #n scrolls to slide n; on a laptop narrower than the slide (1280 px)
    the scaled slide is centred, not cut on the right."""
    ctx = browser.new_context(viewport={"width": 375, "height": 812})
    page = ctx.new_page()
    page.goto(base_url + "slides/geneva-intro.html#4")
    page.wait_for_load_state("load")
    assert page.evaluate("() => [...document.querySelectorAll('.slide')].filter((s) => getComputedStyle(s).display !== 'none').length") == 9
    assert page.evaluate("() => document.documentElement.scrollWidth") == 375
    assert page.is_visible(".s1b .ask") and page.is_visible(".s1b .ways .pick") and page.is_visible(".s2 .yours")
    assert "knowing the material" in page.inner_text(".s3 p.lead") and page.is_hidden(".ctl")
    assert abs(page.evaluate("() => document.querySelector('.s5').getBoundingClientRect().top")) < 2   # #4: Venice
    page.keyboard.press("ArrowRight")                                   # the keys scroll; they do not turn slides
    assert page.evaluate("() => location.hash") == "#4"
    ctx.close()
    ctx = browser.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    page.goto(base_url + "slides/geneva-intro.html#3")
    page.wait_for_selector(".slide.s3.on")
    box = page.evaluate("() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.right, r.top, r.bottom].map(Math.round); }")
    assert box == [0, 1280, 40, 760], box
    ctx.close()


def test_genevas_slides_are_in_about_and_the_cheatsheet_is_gone(base_url, browser):
    """Geneva's About has the introduction's slides (3.12.2026). Jennifer Scurrell's cheat sheet left the studio on
    6.12.2026: no Cheatsheet in the footer and no data/cheatsheet files. The other courses have no slides link."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + G1)
    g1_started(page)
    assert page.locator("#cheatBtn").count() == 0
    assert not (SITE / "data/cheatsheet.md").exists() and not (SITE / "data/cheatsheet.pdf.enc").exists()
    page.click("#takeHomeBtn")
    assert page.is_visible("#aboutSlidesLink") and page.get_attribute("#aboutSlidesLink", "href") == "slides/geneva-live-intro.html"   # as it ran, with the names
    page.goto(base_url + "?course=full&via=replay&planpace=1&country=Kenya")
    started(page)
    page.click("#takeHomeBtn")
    assert page.locator("#aboutSlidesLink").count() == 0
    ctx.close()


def test_geneva_shows_the_same_steps_in_copilot_or_chatgpt(base_url, browser, tmp_path):
    """About's "In Copilot or ChatGPT" (Geneva only, 3.12.2026) opens the seven steps from data/elsewhere.md, with the
    two films recorded that day, gc.json to download and the prompt to copy: the prompt card's blocks, with the data shown
    as two records and an app that opens the file itself. About puts the kit first and Geneva's tools in its order; the
    take-home kit carries the same prompt and saves gc.json."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
    page = ctx.new_page()
    page.goto(base_url + G1)
    g1_started(page)
    assert page.locator("#foot").get_by_text("Copilot").count() == 0      # in About, not the footer
    page.click("#feedbackBtn")                                             # Feedback: no country in a course without countries
    page.locator("#feedbackDialog summary").click()
    assert "model" in page.inner_text("#feedbackCtx") and "country" not in page.inner_text("#feedbackCtx")
    page.click("#feedbackDialog button[value=cancel]")
    page.click("#takeHomeBtn")                                             # About: the kit first, the tools in Geneva's order
    assert page.locator("#drawerBody > h4").all_inner_texts()[:3] == ["Take your work home", "What left this laptop", "Tools built this way"]
    assert page.locator("#drawerBody .tool-grid h4").all_inner_texts()[:2] == ["UN Human Rights Database", "HRC Voting"]
    assert not page.is_visible("#startOverBtn")                            # folded under More
    page.click("#aboutElsewhereBtn")
    assert page.inner_text("#drawerTitle") == "The same steps in Copilot or ChatGPT"
    page.wait_for_selector("#drawerBody .elsewhere video", timeout=10000)
    srcs = page.locator("#drawerBody video").evaluate_all("vs => vs.map(v => v.getAttribute('src'))")
    assert srcs == ["files/geneva-copilot.mp4", "files/geneva-chatgpt.mp4"] and all((SITE / s).stat().st_size > 100000 for s in srcs)
    body = page.inner_text("#drawerBody")
    assert "{{" not in body and "Seven steps" in body and "What leaves your laptop" in body
    assert page.get_attribute("#drawerBody a[download]", "href") == "data/gc.json"
    prompt = page.inner_text("#drawerBody pre.md-code")
    card = next(p for p in json.loads((SITE / "data/prompts.json").read_text())["prompts"] if p["id"] == "g1-verbatim")["prompt"]
    for block in card.split("\n\n"):
        if not block.startswith(("BEFORE YOU BUILD", "LIMITS")):
            assert block in prompt, block                                  # the card's other blocks, word for word
    assert "THE DATA" in prompt and "The app opens gc.json from my computer with a button" in prompt
    page.click("#takeHomeBtn")
    with page.expect_download(timeout=60000) as dl:
        page.click("#kitBtn")
    kit = tmp_path / dl.value.suggested_filename
    dl.value.save_as(kit)
    p = ctx.new_page()
    p.goto(kit.as_uri())
    p.click("#elsewhereBox summary")
    assert p.input_value("#elsewherePrompt").startswith("GOAL AND WHY") and "THE DATA" in p.input_value("#elsewherePrompt")
    with p.expect_download(timeout=20000) as d2:
        p.click("#saveGc")
    gc = json.loads(Path(d2.value.path()).read_text())
    assert d2.value.suggested_filename == "gc.json" and gc["count"] == len(gc["records"]) == 7304
    page.goto(base_url + "?course=full&via=replay&planpace=1&country=Kenya")
    started(page)
    page.click("#takeHomeBtn")
    assert page.locator("#aboutElsewhereBtn").count() == 0
    ctx.close()


def test_the_geneva_tour_starts_once_and_points_at_the_progress_bar(base_url, browser):
    """On a first visit (a browser that is not automated, which the test pretends to be) Geneva's tour starts by itself,
    lights the seven-step bar on its second step and the data card on its third, and does not come back after a reload;
    the other courses' tour is unchanged."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.add_init_script("Object.defineProperty(navigator, 'webdriver', { get: () => false })")
    page = ctx.new_page()
    page.goto(base_url + G1)
    page.wait_for_selector(".tour-card", timeout=20000)
    titles = [page.locator(".tour-card h3").inner_text()]
    assert titles[0] == "Welcome to Garage Research"
    page.click(".tour-card [data-t=next]")
    titles.append(page.locator(".tour-card h3").inner_text())
    page.wait_for_timeout(800)                                # the lit area glides to its place
    hole, bar = page.locator(".tour-hole").bounding_box(), page.locator("#progress").bounding_box()
    assert titles[1] == "Your seven steps" and hole["x"] <= bar["x"] and hole["y"] <= bar["y"] and hole["x"] + hole["width"] >= bar["x"] + bar["width"]
    for _ in range(10):
        if page.locator(".tour-card [data-t=next]").inner_text() == "Start":
            break
        page.click(".tour-card [data-t=next]")
        titles.append(page.locator(".tour-card h3").inner_text())
    assert titles[2:] == ["Your data", "Your prompt", "Your model", "The plan and the app", "Along the edges"], titles
    page.click(".tour-card [data-t=next]")
    assert page.locator(".tour").count() == 0 and page.evaluate("localStorage.getItem('ws:toured')") == "1"
    page.reload()
    g1_started(page)
    page.wait_for_timeout(500)
    assert page.locator(".tour").count() == 0
    page.click("#tourBtn")                                    # and from the footer
    assert page.locator(".tour-card").count() == 1
    ctx.close()


def saved_plan(page, key="guest"):
    """The plan of a free brief as the studio keeps it in this browser (None when there is none)."""
    return page.evaluate("(k) => { const d = JSON.parse(localStorage.getItem('ws:work:' + k + ':g1:G1') || 'null'); return d ? d.planning : null; }", key)


def g1_brief(topic=None, off=(), edits=None):
    """The prompt the card sends: the field's line first (MY FIELD, only when filled), then the included blocks as LABEL,
    newline, paragraph."""
    edits = edits or {}
    blocks = [f"{b['label']}\n{edits.get(b['id'], b['text'])}" for b in G1PACK["brief"] if b["id"] not in off]
    if topic:
        blocks.insert(0, "MY FIELD\n" + G1PACK["topic_line"].replace("[my topic]", topic))
    return "\n\n".join(blocks)


def send_prompt(page):
    """Put the prompt card's text in the message box, then Send it from there, as to a chatbot."""
    page.click("#promptUse")
    page.click("#sendBtn")


def change_how(page, way):
    """Change something under the latest plan, then one of the How card's ways: answers, describe or edit."""
    page.locator(".approve button.ghost").last.click()
    page.locator(f".how-card [data-how={way}]").click()


def pick_look(page, look):
    """Change something under the latest plan, then Another look."""
    page.locator(".approve button.ghost").last.click()
    page.locator(".how-card select").select_option(look)


def g1_plan(page, topic=None):
    """Name a topic on the brief card, send it and answer the planner's questions with the recommended answers."""
    if topic:
        page.fill("#briefTopic", topic)
    brief = page.evaluate("window.__studioTest.brief()")
    send_prompt(page)
    plan_through(page)
    return brief


def send(page, title, key=None, n=None):
    """Pick a suggestion, add the file it needs and send it. A workshop app in plan mode plays its
    planning session: the recommended answers, then Build from this plan."""
    pick(page, title)
    if key:
        add_file(page, key)
    # in Basic the Plan mode switch is not shown, but planning is on for a workshop app all the same
    planning = page.get_attribute("#planModeBtn", "hidden") is None and page.get_attribute("#planModeBtn", "aria-pressed") == "true"
    page.click("#sendBtn")
    if planning:
        plan_through(page)
        build_plan(page)
    if n:
        built(page, n)


def serve_shelf(page):
    page.route("**/data/shelf.json", lambda r: r.fulfill(status=200, content_type="application/json", body=SHELF_MOCK.read_text()))


def tool(name):
    """A module from tools/ (planning.py, shelf.py), loaded as the bake-off and the planner load it."""
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


DASHBOARD = "Your country's recommendations dashboard"
WIKI = "A research wiki on neurotechnology and justice"
PACK = json.loads((SITE / "data/planning/s7-1-dashboard.json").read_text())


def test_participant_path(base_url, browser, tmp_path):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + "?via=replay&planpace=1&country=Kenya")
    started(page)
    assert page.input_value("#countrySelect") == "Kenya"
    # plan mode: the short problem in the box, the planning session, the plan, then the build
    pick(page, DASHBOARD)
    assert page.input_value("#input") == PACK["problem"].replace("{country}", "Kenya")
    assert page.get_attribute("#planModeBtn", "hidden") is None and page.get_attribute("#planModeBtn", "aria-pressed") == "true"   # on; its switch is in Advanced
    add_file(page, "uhri")
    page.click("#sendBtn")
    page.wait_for_selector(".msg.ask:not(.answered)", timeout=30000)
    assert "Simulation: this plan was written beforehand by" in page.inner_text(".plan-msg .sim")
    assert "Looked at the data: Kenya, 2,264 records" in page.locator(".plan-msg .step-label").first.inner_text()   # counted from this file
    plan_through(page)
    assert "Kenya" in page.inner_text("#planDoc")
    build_plan(page)
    built(page, 1)
    assert "Build this app. Follow the plan below" in page.locator(".msg.user").last.inner_text()
    assert page.locator(".msg.user").last.locator(".filechip").count() == 1
    assert "Built as v1" in page.locator(".approve").last.inner_text()
    frame = app_frame(page)
    frame.locator("body").get_by_text("Kenya").first.wait_for(timeout=20000)
    assert "2264" in frame.locator("body").inner_text().replace(",", "")
    assert page.locator(".lesson").count() == 1

    # Run x3: three identical checksums
    look(page, "run3Btn")
    page.wait_for_selector(".verdict", timeout=60000)
    rows = page.locator(".runs3 tbody tr")
    assert rows.count() >= 3 and page.locator(".runs3 tr.differs").count() == 0   # the app's numbers, in words
    assert "2,264" in page.inner_text(".runs3") and not re.search(r"\b0\d [A-Z]", page.inner_text(".runs3"))   # no "01 OVERVIEW" labels
    assert "The same answer, three times" in page.inner_text(".verdict")
    page.click("#drawerClose")

    # Trace: one recorded build, nothing sent, data kept
    look(page, "traceBtn")
    body = page.inner_text("#drawerBody")
    assert "would be sent to a live model" in body.lower() and "2,264" in body
    page.click("#drawerClose")

    # Save as file: one file that runs offline from disk
    with page.expect_download() as dl:
        page.click("#keepBtn")
        page.click("#downloadBtn")
    path = tmp_path / dl.value.suggested_filename
    dl.value.save_as(path)
    html = path.read_text()
    assert "WORKSHOP_DATA" in html and "Content-Security-Policy" in html
    off = ctx.new_page()
    requests = []
    off.route("**/*", lambda r: (requests.append(r.request.url) if not r.request.url.startswith("file:") else None) or (r.continue_() if r.request.url.startswith("file:") else r.abort()))
    off.goto(path.as_uri())
    off.wait_for_timeout(1500)
    assert "Kenya" in off.inner_text("body")
    assert not requests, requests
    off.close()

    # a reload keeps the version, its thinking, its lesson and the trace
    page.reload()
    page.wait_for_function("() => document.querySelectorAll('#versions [data-v]').length === 1")
    if (SITE / "replay/claude/s7-1-dashboard.thought.md").exists():   # builds made in Claude Code have no recorded thinking
        assert page.locator(".thought summary").first.inner_text().startswith("Thought")
    assert page.locator(".lesson").count() == 1
    assert page.inner_text("#traceCount") == "1"

    assert not errors, errors
    ctx.close()


def test_what_is_shown_grows_with_progress(base_url, browser):
    """Hick's law: one card and no tools before the first app; tools after it."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 720})
    page = ctx.new_page()
    page.goto(base_url + "?via=replay&planpace=1&country=Kenya")
    started(page)
    assert not page.is_visible("#toolbar")
    assert page.is_visible("#composer") and page.locator("#shelf .fcard[data-key]").count() == len([f for f in json.loads((SITE / "config.json").read_text())["files"] if "venice" not in f])
    assert page.locator("#suggest button").count() <= 3
    send(page, DASHBOARD, "uhri", 1)
    assert page.is_visible("#toolbar") and not page.is_visible("#shelf")
    assert page.locator("#suggest button").count() <= 3
    page.click("#lookBtn")
    assert page.is_visible("#run3Btn") and page.is_visible("#traceBtn") and not page.is_visible("#ask3Btn")   # Ask directly: Session 2
    assert page.locator("#layersBtn, #linkBtn").count() == 0 and page.locator("#lookBtn .count").count() == 0
    page.keyboard.press("Escape")
    # the toolbar fits on one row at 1280 px
    assert page.evaluate("() => document.getElementById('toolbar').getBoundingClientRect().height") < 60
    ctx.close()


TOP_OVERLAPS = """() => {
  const b = document.getElementById('budget'); b.hidden = false; b.textContent = '$7.50 left';
  document.getElementById('roomBtn').hidden = false; document.getElementById('courseLink').hidden = false;   // every item at once (4.12.2026)
  const r = ['.brand', '.session', '#countryChip', '.model-pick', '#modelBadge', '#courseLink', '#roomBtn', '.top-right a[href="gallery/"]', '#routeBadge', '#budget']
    .map((s) => document.querySelector(s)).filter((e) => getComputedStyle(e).display !== 'none')
    .map((e) => [e.className || e.id, e.getBoundingClientRect()]).filter((x) => x[1].width > 0);
  const bad = [];
  for (let i = 0; i < r.length - 1; i++) if (r[i][1].right > r[i + 1][1].left + 0.5) bad.push(r[i][0] + ' > ' + r[i + 1][0]);
  if (r[r.length - 1][1].right > innerWidth) bad.push('off screen');
  return bad;
}"""

SQUEEZED = "() => [...document.querySelectorAll('#log > *')].filter((e) => e.getBoundingClientRect().height < Math.min(e.scrollHeight, 120) - 2).map((e) => e.className)"


@pytest.mark.parametrize("engine", ["chromium", "webkit"])
def test_layout_holds_on_a_small_laptop(base_url, pw, browser, engine):
    """At 1000, 1152, 1280 and 1512 px, in Chrome and Safari's engine: nothing in the top bar overlaps (with Course page, Messages
    and the budget all shown: on 4.12.2026 the country and the model spilled over the sessions and Course page), and a
    full chat log scrolls instead of squeezing a message to a sliver."""
    if engine == "webkit":
        try:
            b = pw.webkit.launch()
        except Exception as e:
            pytest.skip(f"WebKit not installed: {e}")
    else:
        b = browser
    for w, h in ((1000, 560), (1152, 700), (1280, 720), (1512, 860)):
        page = b.new_page(viewport={"width": w, "height": h})
        page.goto(base_url + "?via=replay&planpace=1&country=United%20Kingdom%20of%20Great%20Britain%20and%20Northern%20Ireland")
        started(page)
        assert page.evaluate(TOP_OVERLAPS) == [], (engine, w)
        send(page, DASHBOARD, "uhri", 1)
        assert page.evaluate(SQUEEZED) == [], (engine, w)
        # the conversation, not the chips and the box, gets most of the column
        share = page.evaluate("() => document.getElementById('log').clientHeight / document.querySelector('.chat').clientHeight")
        assert share >= 0.45, (engine, w, round(share, 2))
        page.close()
    if engine == "webkit":
        b.close()


def test_extraction_from_pdf(base_url, browser):
    """The recorded 'Paragraphs out of a PDF' app runs on the converter's page text, checks itself against
    the reference shipped with it and flags the paragraphs where footnote text may sit; picking it switches
    the studio to the model it runs on best."""
    if not (SITE / "replay/claude/s7-4-extract.md").exists():
        pytest.skip("no recording for s7-4-extract yet")
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + "?via=replay&planpace=1&stage=s8&country=Kenya")   # the extraction is in Session 8
    started(page)
    page.select_option("#modelSelect", "mistral")                       # someone who picked another model
    send(page, "Paragraphs out of a PDF", "pdf_text", 1)
    assert page.locator("#modelSelect").input_value() == "claude"
    assert "This exercise runs on Claude Sonnet 5.5" in page.inner_text("#log")
    body = app_frame(page).locator("body")
    body.get_by_text("E/C.12/GC/27").first.wait_for(timeout=20000)
    text = body.inner_text()
    assert re.search(r"90\s*(paragraphs\s*)?(/|of)\s*90", text, re.I), text[:400]
    assert "141" in text, text[:400]                                     # the footnotes, not separated
    assert re.search(r"paragraphs? flagged|flagged paragraphs?", text, re.I), text[:400]
    assert page.locator(".lesson").inner_text().count("format decides") == 1
    # the PDF's next steps are hidden: the extraction ends here, with Suggest improvements when live
    nexts = page.locator("#suggest button b").all_inner_texts()
    assert "Add a second document" not in nexts and "A model for the pages that fail" not in nexts, nexts
    assert not errors, errors
    ctx.close()


def test_live_country_switch_and_asking_directly(base_url, browser, fake_api):
    api, calls = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + f"?advanced=1&api={api}&planpace=1#s=TEST22")
    started(page)
    assert page.input_value("#countrySelect") == "Colombia"   # the seat's country
    assert "Live" in page.inner_text("#routeBadge") and "7.50" in page.inner_text("#budget")
    assert page.locator("#countrySelect option").count() > 150
    send(page, DASHBOARD, "uhri", 1)
    frame = app_frame(page)
    frame.get_by_text("Colombia 2150").wait_for(timeout=10000)
    frame.locator("#jump").click()   # an in-page link must stay in the app, not load the studio inside it
    page.wait_for_timeout(500)
    assert app_frame(page).locator("#c").inner_text() == "Colombia 2150"
    assert calls[-1]["purpose"] == "build" and all(m["role"] != "system" for m in calls[-1]["messages"])
    assert page.locator(".msg.assistant:not(.plan-msg) .thought summary").first.inner_text().startswith("Thought")   # the build's thinking

    # another country: the same code runs on other records, and no model is asked
    n = len(calls)
    page.select_option("#countrySelect", "Kenya")
    app_frame(page).get_by_text("Kenya 2264").wait_for(timeout=10000)
    assert "same code, different data" in page.locator(".msg.note").last.inner_text()
    assert len(calls) == n and page.locator("#versions [data-v]").count() == 1

    # a chatbot: small talk gets an answer in words, and no new version
    page.fill("#input", "How are you?")
    page.keyboard.press("Enter")
    page.wait_for_function("() => [...document.querySelectorAll('.msg.assistant .answer-md')].some((e) => e.textContent.includes('well, thank you'))", timeout=15000)
    assert page.locator("#versions [data-v]").count() == 1
    assert "(Attached:" in calls[-1]["messages"][0]["content"]   # the file named earlier is still in the conversation

    # Session 8: a new conversation (the country file goes in again); asking the model directly, a number, then a
    # paragraph that does not exist
    page.get_by_role("tab", name="Session 2").click()
    assert page.locator("#versions [data-v]").count() == 0 and page.locator(".msg.assistant").count() == 0
    add_file(page, "uhri")
    page.fill("#input", "Build a counter")
    page.click("#sendBtn")
    built(page, 1)
    look(page, "ask3Btn")
    page.wait_for_function("() => document.getElementById('truth').textContent.includes('records in total')")
    page.get_by_role("tab", name="A quotation").click()
    page.wait_for_function("() => document.getElementById('askNote').textContent.includes('no paragraph 97')", timeout=15000)
    page.wait_for_function("() => document.getElementById('truth').textContent.includes('There is no paragraph 97: E/C.12/GC/27 has 90 numbered paragraphs')", timeout=15000)
    assert sum(1 for c in calls if c["purpose"] == "question" and "paragraph 97" in c["messages"][-1]["content"]) == 3
    assert page.inner_text("#traceCount") == "7"   # this session's: one build, three counts, three quotations
    page.click("#drawerClose")

    # the app in a tab of its own: still sandboxed, and its model requests still go through the studio
    with ctx.expect_page() as tab_info:
        page.click("#tabBtn")
    tab = tab_info.value
    tab.wait_for_function("() => document.getElementById('title').textContent.startsWith('v1')", timeout=15000)
    assert tab.get_attribute("#frame", "sandbox").startswith("allow-scripts") and "allow-same-origin" not in tab.get_attribute("#frame", "sandbox")
    tab.frame_locator("#frame").get_by_text("Kenya 2264").wait_for(timeout=10000)
    answer = tab.frames[1].evaluate("() => studio.ask('Say hello')")
    assert "2,000" in answer
    assert page.inner_text("#traceCount") == "8"
    assert not errors, errors
    ctx.close()


def test_session8_offers_its_apps_first(base_url, browser):
    """Session 8 starts with the PDF extraction, the Verbatim finder and the research wiki; the
    briefing check is an extra that appears once they are built (Hick's law: the plan's apps first)."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + "?advanced=1&via=replay&planpace=1&stage=s8&country=Kenya")
    started(page)
    titles = page.locator("#suggest button b").all_inner_texts()
    assert titles[:3] == ["Paragraphs out of a PDF", "Verbatim finder for General Comments", "A research wiki on neurotechnology and justice"], titles
    assert "Check an AI briefing" not in titles
    send(page, "Paragraphs out of a PDF", "pdf_text", 1)
    send(page, "Verbatim finder", "gc", 2)
    send(page, "A research wiki", "wiki", 3)
    send(page, "Check an AI briefing", "hrc", 4)
    body = app_frame(page).locator("body")
    body.locator("select, h1").first.wait_for(timeout=20000)
    assert "51/27" in body.inner_text() + " ".join(body.locator("option:checked").all_inner_texts())
    assert not errors, errors
    ctx.close()


def test_a_request_needs_its_file_and_a_drag_gives_it(base_url, browser):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "?via=replay&planpace=1&country=Kenya")
    started(page)
    pick(page, DASHBOARD)
    problem = page.input_value("#input")
    assert page.is_visible("#needs") and "Kenya" in page.inner_text("#needs")
    page.click("#sendBtn")
    assert page.locator(".plan-msg").count() == 0 and "needs the file" in page.locator(".msg.note").last.inner_text()
    assert "needed" in page.get_attribute("#shelf .fcard[data-key=uhri]", "class")
    # a real drag from the shelf into the chat
    page.drag_and_drop("#shelf .fcard[data-key=uhri]", "#input")
    assert page.locator("#attach .filechip").count() == 1 and not page.is_visible("#needs")
    assert page.input_value("#input") == problem   # dropped as a file, not as text
    page.click("#sendBtn")
    plan_through(page)
    build_plan(page)
    built(page, 1)
    ctx.close()


def test_open_a_file_code_view_and_dark_mode(base_url, browser):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
    page = ctx.new_page()
    page.goto(base_url + "?via=replay&planpace=1&country=Kenya")
    started(page)
    # a country file opens as a spreadsheet: one header row and one row per record
    with page.expect_download() as dl:
        page.click("#shelf .fcard[data-key=uhri] [data-act=open]")
    csv = Path(dl.value.path()).read_text(encoding="utf-8-sig")
    assert csv.startswith("id,symbol,doc_url") and csv.count("\r\nfa") + 1 > 0
    assert dl.value.suggested_filename == "un-recommendations-kenya.csv"
    # the UN document is the PDF; it opens in the browser
    assert page.locator("#shelf .fcard[data-key=pdf_text] .ficon").inner_text() == "PDF"
    send(page, DASHBOARD, "uhri", 1)
    page.click("#viewCode")
    assert page.is_visible("#codeView") and "<!doctype html>" in page.inner_text("#codeText").lower()
    assert page.locator("#codeText .tk-tag").count() > 20
    page.click("#viewApp")
    assert not page.is_visible("#codeView")
    page.click("#themeBtn")
    assert page.evaluate("() => document.documentElement.dataset.theme") == "dark"
    assert page.evaluate("() => getComputedStyle(document.body).backgroundColor") != "rgb(242, 244, 247)"
    assert "Szoszkiewicz" in page.inner_text("#foot")
    page.click("#takeHomeBtn")
    assert "github.com/lszoszk" in page.input_value("#tfPrompt")
    ctx.close()


def test_the_divider_is_dragged_kept_and_reset(base_url, browser):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "?via=replay&planpace=1&country=Kenya")
    started(page)
    width = lambda: page.evaluate("() => document.querySelector('.chat').getBoundingClientRect().width")
    w0 = width()
    box = page.locator("#splitter").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + 200
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 180, y, steps=6)
    page.mouse.up()
    assert abs(width() - (w0 + 180)) < 6
    page.reload()
    started(page)
    assert abs(width() - (w0 + 180)) < 6   # kept in this browser
    page.dblclick("#splitter")
    assert abs(width() - w0) < 2
    page.mouse.move(x, y)                  # never narrower than the minimum, never wider than 65 %
    page.mouse.down()
    page.mouse.move(5, y, steps=4)
    page.mouse.up()
    assert 279 <= width() <= 281
    ctx.close()


def test_a_pdf_opens_next_to_the_app(base_url, browser):
    """studio.openSource from inside an app opens the PDF at its page in the studio's drawer, with
    the printed page where it differs and the quoted passage marked; the library card lists every PDF
    in the library."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "?via=replay&planpace=1&country=Kenya")
    started(page)
    page.click("#shelf .fcard[data-key=library] [data-act=open]")
    page.wait_for_selector("#drawerBody .tool-card")
    assert page.locator("#drawerBody .tool-card").count() == len(json.loads((SITE / "data/library.json").read_text())["records"])
    page.click("#drawerClose")
    send(page, DASHBOARD, "uhri", 1)
    app_frame(page).locator("body").wait_for()
    frame = page.locator(".viewport > iframe:not(.back)").element_handle().content_frame()   # the app on stage
    frame.evaluate("() => studio.openSource('CCPR/C/GC/32', 5)")
    page.wait_for_selector("#drawer.wide .pdfpage canvas")   # drawn by PDF.js
    assert page.locator(".src-head a").first.get_attribute("href") == "files/CCPR_C_GC_32.pdf#page=5"
    assert "PDF page 5 of" in page.inner_text("#pdfNote") and page.locator("#drawer .pdfmark").count() == 0
    assert page.request.get(base_url + "files/CCPR_C_GC_32.pdf").status == 200
    frame.evaluate("() => studio.openSource('Szoszkiewicz-Yuste-2025', 3)")
    page.wait_for_function("() => document.getElementById('drawerTitle').textContent.includes('p. 3471')")
    page.wait_for_selector("#drawer.wide .pdfpage canvas")
    assert page.locator(".src-head a").first.get_attribute("href") == "files/Szoszkiewicz-Yuste-2025.pdf#page=3"
    assert page.request.get(base_url + "files/Szoszkiewicz-Yuste-2025.pdf").status == 200
    # with a quote: the passage is marked, across a line break and curly quotes
    frame.evaluate("() => studio.openSource('A/81/351', 3, 'defined as \u201cqualitative and quantitative data about the structure, activity and function of the nervous system')")
    page.wait_for_function("() => /is marked/.test(document.getElementById('pdfNote').textContent)")
    assert page.locator("#drawer .pdfmark").count() >= 2
    page.click("#pdfNote button[data-to='4']")
    page.wait_for_function("() => /PDF page 4 of/.test(document.getElementById('pdfNote').textContent)")
    ctx.close()


def test_the_wiki_links_every_paragraph_to_its_pdf_page(base_url, browser):
    if not (SITE / "replay/claude/s8-5-wiki.md").exists():
        pytest.skip("no recording for s8-5-wiki yet")
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "?advanced=1&via=replay&planpace=1&stage=s8&country=Kenya")
    started(page)
    send(page, "A research wiki", "wiki", 1)
    frame = app_frame(page)
    frame.get_by_text(re.compile(r"^\s*mental privacy", re.I)).first.click()
    frame.get_by_text(re.compile(r"(para\.\s*\d+|p\.\s*\d{4})")).first.click()
    opener = frame.get_by_role("button", name=re.compile(r"open the pdf", re.I))   # a pin may open a card first
    if opener.count():
        opener.first.click()
    page.wait_for_selector("#drawer.wide .pdfpage canvas")   # PDF.js draws the page; the pin's quote is marked on it
    assert re.fullmatch(r"files/[\w.\-]+\.pdf#page=\d+", page.locator(".src-head a").first.get_attribute("href"))
    page.wait_for_function("() => /marked|not found/.test(document.getElementById('pdfNote').textContent)")
    assert "is marked" in page.inner_text("#pdfNote") and page.locator("#drawer .pdfmark").count() > 0
    if (SITE / "replay/claude/s8-6-wiki-map.md").exists():   # the follow-up: a map of the pages' links
        page.click("#drawerClose")
        send(page, "A map of the wiki")
        built(page, 2)
        app_frame(page).get_by_role("tab", name=re.compile("map", re.I)).click()
        assert app_frame(page).locator("svg circle, svg rect, svg polygon, svg path").count() >= 40   # 40 pages, any shape
    ctx.close()


def test_the_wall_shows_what_participants_sent(base_url, browser, fake_api):
    """Send to wall puts an app on the facilitator's wall with the country and files it ran on; the wall
    draws each as a live thumbnail, and a click opens it full screen on the same data."""
    api, _ = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + f"?advanced=1&api={api}&planpace=1#s=TEST22")
    started(page)
    send(page, DASHBOARD, "uhri", 1)
    page.click("#keepBtn")
    page.click("#wallBtn")
    page.wait_for_function("() => /Sent to the wall/.test(document.getElementById('log').innerText)")
    # a second participant's app, given two files in the chat
    app = re.search(r"```html\s*(.*?</html>)", (SITE / "replay/claude/s7-5-second-document.md").read_text(), re.S).group(1)
    req = urllib.request.Request(api + "/gallery", method="POST", headers={"Content-Type": "application/json"},
                                 data=json.dumps({"seat": "TEST22", "title": "Two General Comments", "model": "claude", "country": "Kenya",
                                                  "files": ["pdf_text", "pdf_text_2"], "html": app}).encode())
    urllib.request.urlopen(req).read()
    # a third built on a participant's own file, which never reaches the server: drawn without it, with a note
    req = urllib.request.Request(api + "/gallery", method="POST", headers={"Content-Type": "application/json"},
                                 data=json.dumps({"seat": "TEST22", "title": "Own notes and two General Comments", "model": "claude", "country": "Kenya",
                                                  "files": ["own_1", "pdf_text", "pdf_text_2"], "html": app}).encode())
    urllib.request.urlopen(req).read()
    page.goto(base_url + f"wall.html?api={api}")
    page.wait_for_function("() => document.querySelectorAll('.tile').length === 3")
    page.wait_for_function("() => document.querySelectorAll('.thumb iframe').length === 3", timeout=30000)
    assert "Could not draw" not in page.inner_text("#tiles")
    assert "own file" in page.locator(".tile").first.inner_text()
    page.locator(".tile").first.click()
    page.wait_for_url("**/gallery/view.html?wall=*")
    page.frame_locator("#frame").locator("body").get_by_text("CCPR/C/GC/32").first.wait_for(timeout=20000)
    assert "own file" in page.inner_text(".bar")
    page.goto(base_url + f"wall.html?api={api}")
    page.wait_for_function("() => document.querySelectorAll('.tile').length === 3")
    page.locator(".tile").nth(1).scroll_into_view_if_needed()
    caps = page.locator(".tile .cap").all_inner_texts()
    assert "COLOMBIA" in caps[2].upper() and "KENYA" in caps[1].upper(), caps   # newest first; the studio sent the seat's country
    page.wait_for_function("() => document.querySelectorAll('.thumb iframe').length === 3", timeout=30000)
    page.locator(".tile").nth(1).click()
    page.wait_for_url("**/gallery/view.html?wall=*")
    body = page.frame_locator("#frame").locator("body")
    body.get_by_text("CCPR/C/GC/32").first.wait_for(timeout=20000)   # the second file reached the app
    assert "Two General Comments" in page.inner_text(".bar")
    assert not errors, errors
    ctx.close()


def test_a_tester_sends_feedback_with_its_context(base_url, browser, fake_api):
    """Feedback in the footer: the tester's words go to the server with the page's context (version,
    model, the app on stage), shown before sending; never data or an app's code."""
    api, _ = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + f"?api={api}&planpace=1#s=TEST22")
    started(page)
    send(page, DASHBOARD, "uhri", 1)
    page.click("#feedbackBtn")
    page.locator("#feedbackDialog summary").click()
    shown = page.inner_text("#feedbackCtx")
    assert "model" in shown and "app" in shown and "v1" in shown
    page.fill("#feedbackText", "The chart labels overlap on a small screen")
    page.click("#feedbackSend")
    page.wait_for_function("() => /Thank you/.test(document.getElementById('log').innerText)")
    sent = FEEDBACK[-1]
    assert sent["seat"] == "TEST22" and sent["text"] == "The chart labels overlap on a small screen"
    payload = json.dumps(sent)
    assert sent["context"]["version"] and "v1" in sent["context"]["app"]
    assert "<!doctype" not in payload.lower() and "WORKSHOP_DATA" not in payload   # no app code, no data
    page.click("#feedbackBtn")                                            # the box unticked (3.12.2026): the words alone
    page.uncheck("#feedbackWithCtx")
    page.fill("#feedbackText", "Without the details, please")
    page.click("#feedbackSend")
    page.wait_for_function("() => document.getElementById('log').innerText.split('Thank you').length > 2")
    assert FEEDBACK[-1]["text"] == "Without the details, please" and FEEDBACK[-1]["context"] == {}
    ctx.close()


def test_the_facilitator_writes_to_the_room_and_a_participant_answers(base_url, browser, fake_api):
    """A message to the room shows at the top of the studio with its link, until it is closed, and stays under
    Messages; a participant writes back from there. A newer message shows again; a reload does not bring back
    what was closed."""
    api, _ = fake_api
    ROOM[:] = [{"id": 1, "at": "2026-12-04T09:00:00+00:00", "text": "Slides for today: https://example.org/day2."}]
    try:
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.goto(base_url + f"?api={api}&planpace=1#s=TEST22")
        started(page)
        page.wait_for_selector("#roomStrip:not([hidden])", timeout=10000)
        strip, chat = page.locator("#roomStrip").bounding_box(), page.locator(".chat").bounding_box()
        assert strip["x"] >= chat["x"] and strip["x"] + strip["width"] <= chat["x"] + chat["width"]   # never over the app's toolbar (audit, 2.12.2026)
        x, lab = page.locator("#roomClose").bounding_box(), page.locator("#roomStrip .room-lab").bounding_box()
        assert x["x"] > lab["x"] + lab["width"] and abs((x["y"] + x["height"] / 2) - (lab["y"] + lab["height"] / 2)) < 12   # × top right, beside the label
        link = page.locator("#roomText a")
        assert link.get_attribute("href") == "https://example.org/day2" and link.get_attribute("target") == "_blank"
        assert page.is_visible("#roomDot")
        page.click("#roomClose")
        assert not page.is_visible("#roomStrip") and not page.is_visible("#roomDot")
        page.reload()
        started(page)
        page.wait_for_timeout(1500)
        assert not page.is_visible("#roomStrip")                                  # closed stays closed
        page.click("#roomBtn")
        assert "Slides for today" in page.inner_text("#roomList")
        page.fill("#roomInput", "The link to the slides does not open")
        page.press("#roomInput", "Enter")
        page.wait_for_function("() => document.querySelectorAll('#roomList .room-msg.mine').length === 1")
        sent = ROOM_IN[-1]
        assert sent["text"] == "The link to the slides does not open" and sent["seat"] == "TEST22" and sent["sid"] and sent["course"]
        assert page.input_value("#roomInput") == ""
        page.click("#drawerClose")
        ROOM.append({"id": 2, "at": "2026-12-04T09:05:00+00:00", "text": "Fixed: https://example.org/day2-slides"})
        page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")   # as when the tab comes back
        page.wait_for_selector("#roomStrip:not([hidden])", timeout=10000)
        assert "day2-slides" in page.inner_text("#roomText")
        ctx.close()
    finally:
        ROOM.clear()


def test_the_tour_from_the_footer(base_url, browser):
    """The tour lights one part of the studio at a time; Tour in the footer starts it again. It does not
    start by itself in an automated browser, so it never stands in the way of the other tests."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "?via=replay&planpace=1&country=Kenya")
    started(page)
    assert page.locator(".tour").count() == 0
    page.click("#tourBtn")
    titles = []
    for _ in range(8):
        titles.append(page.locator(".tour-card h3").inner_text())
        page.locator(".tour-card [data-t=next]").click()
    assert titles[0] == "Welcome to Garage Research" and len(set(titles)) == 8
    assert page.locator(".tour").count() == 0 and page.evaluate("localStorage.getItem('ws:toured')") == "1"
    page.click("#tourBtn")
    page.keyboard.press("Escape")
    assert page.locator(".tour").count() == 0
    ctx.close()


def test_the_library_stands_for_the_wiki(base_url, browser):
    """The wiki request needs the wiki, which brings the library with it: a participant who drags the
    library gets the wiki attached instead, with a note, and can send."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "?via=replay&planpace=1&stage=s8&country=Kenya")
    started(page)
    pick(page, "A research wiki")
    add_file(page, "library")
    assert [c.get_attribute("data-key") for c in page.locator("#attach .filechip button").all()] == ["wiki"]
    assert page.is_hidden("#needs")
    assert "brings" in page.locator(".msg").last.inner_text()
    ctx.close()


def plain_md(s):
    """A Markdown fragment as the plan on the stage shows it: no list marks, bold or code marks."""
    return re.sub(r"^\s*([-*]|\d+\.)\s+", "", re.sub(r"[*`_]", "", s)).strip()


def test_plan_mode_in_recorded_mode(base_url, browser):
    """The planning session plays without a model: Stop gives the request back; a question is a card
    with fixed answers; each answer is the participant's message; the plan is a document on the stage
    with the facilitator's brief beside it; recorded mode builds only the recommended answers and
    cannot change a plan."""
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + "?advanced=1&via=replay&planpace=6&country=Kenya")
    started(page)
    pick(page, DASHBOARD)
    page.click("#planModeBtn")
    assert page.get_attribute("#planModeBtn", "aria-pressed") == "false"
    page.click("#planModeBtn")
    assert page.get_attribute("#planModeBtn", "aria-pressed") == "true"
    add_file(page, "uhri")
    page.click("#sendBtn")
    page.wait_for_selector(".plan-msg .step")
    assert page.is_visible("#mind") and "is planning" in page.inner_text("#mindTitle")
    page.click("#stopBtn")
    page.wait_for_function("() => document.querySelector('.plan-msg .msg.err')")
    assert "back in the box" in page.inner_text(".plan-msg .msg.err")
    assert page.input_value("#input") == PACK["problem"] and page.locator("#attach .filechip").count() == 1
    ctx.close()

    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + "?advanced=1&via=replay&planpace=1&country=Kenya")
    started(page)
    pick(page, DASHBOARD)
    add_file(page, "uhri")
    page.click("#sendBtn")
    card = page.locator(".msg.ask:not(.answered)")
    card.wait_for(timeout=30000)
    q = PACK["questions"][0]
    assert card.locator(".ask-chip").inner_text() == q["header"] and q["question"] in card.inner_text()
    assert f"Question 1 of {len(PACK['questions'])}" in card.inner_text()
    assert card.locator(".ask-opt").count() == len(q["options"]) and card.locator(".ask-opt .rec").count() == 1
    assert card.locator(".ask-opt small").all_inner_texts() == [o["description"] for o in q["options"]]
    assert card.locator("input, textarea").count() == 0   # fixed answers, no free text
    assert "Recorded mode builds only the recommended answers" in card.inner_text()
    other = next(k for k, o in enumerate(q["options"]) if not o.get("default"))
    plan_through(page, [other])
    assert page.locator(".msg.user").nth(1).inner_text() == q["options"][other]["label"]   # the answer, as the participant's message
    assert page.locator(".msg.ask.answered").count() == len(PACK["questions"]) and page.locator(".msg.ask .ask-opt").count() == 0
    # the plan on the stage: the version that answer chose, to read, not a form
    doc = page.inner_text("#planDoc")
    assert plain_md(q["options"][other]["fragments"][0]["text"])[:40] in doc
    assert page.locator("#planDoc input, #planDoc select, #planDoc textarea, #planDoc [contenteditable]").count() == 0
    assert "written beforehand" in page.text_content("#planKicker")
    page.click("#planBrief")
    assert page.inner_text("#drawerTitle") == "Facilitator's brief" and PACK["facilitator_brief"][:60] in page.inner_text("#drawerBody")
    page.click("#drawerClose")
    # Build: recorded mode has only the app built from the recommended answers
    build_plan(page)
    assert "only the plan with the recommended answers" in page.locator(".msg.note").last.inner_text()
    page.locator(".approve button.ghost:not(.ans)").last.click()   # Change something
    assert "no model is connected" in page.locator(".msg.note").last.inner_text()
    page.wait_for_timeout(300)
    assert page.locator("#versions [data-v]").count() == 0 and page.is_visible("#planView")
    # closed, the plan opens again from its card in the chat
    page.click("#planClose")
    page.locator(".plan-card").last.click()
    assert page.is_visible("#planView")
    assert not errors, errors
    ctx.close()


def test_a_plan_is_changed_live_and_built(base_url, browser, fake_api):
    """Build sends the composed plan, word for word what tools/planning.py composes; Change something
    goes live to the participant's model with the plan, and plan v2 goes on the stage and is built."""
    api, calls = fake_api
    compose = tool("planning").compose
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + f"?api={api}&planpace=1#s=TEST22")
    started(page)
    send(page, DASHBOARD, "uhri", 1)
    sent = calls[-1]["messages"][-1]["content"]
    assert sent.startswith(compose(PACK, {}, "Colombia") + "\n\n(Attached: Colombia: UN recommendations"), sent[:300]
    ctx.close()

    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + f"?api={api}&planpace=1#s=TEST22")
    started(page)
    pick(page, DASHBOARD)
    add_file(page, "uhri")
    page.click("#sendBtn")
    plan_through(page)
    n = len(calls)
    page.locator(".approve button.ghost:not(.ans)").last.click()   # Change something
    assert page.input_value("#input") == "Change the plan: "
    page.keyboard.type("add a line chart of the records per year.")
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.getElementById('planKicker').textContent.startsWith('Plan v2 · changed')", timeout=15000)
    assert len(calls) == n + 1 and calls[-1]["purpose"] == "build" and len(calls[-1]["messages"]) == 1
    asked = calls[-1]["messages"][0]["content"]
    assert compose(PACK, {}, "Colombia").split("\n\n", 1)[1] in asked and "Change the plan: add a line chart" in asked
    assert "changed live by GLM-5.3 (run in the EU)" in page.text_content("#planKicker")
    assert "A line chart of the records per year." in page.inner_text("#planDoc") and "revised plan" not in page.inner_text("#planDoc")
    assert page.locator(".plan-msg .thought").last.inner_text().startswith("Thought")
    assert page.locator(".approve button.primary[disabled]").count() == 1   # v1's Build is retired
    build_plan(page)
    built(page, 1)
    assert calls[-1]["messages"][-1]["content"].startswith(
        "Build this app. Follow the plan below; where it says nothing, keep it simple.\n\n## Context\nThe same dashboard, revised.")
    look(page, "traceBtn")
    assert "The plan you asked to change (v1" in page.inner_text("#drawerBody")
    assert not errors, errors
    ctx.close()


def test_the_reference_shelf_goes_out_with_a_message(base_url, browser, fake_api):
    """A message that matches the shelf takes its best passages along, scored as tools/shelf.py
    scores them; the step opens each page in the drawer and the trace lists what went out. Small
    talk takes nothing."""
    api, calls = fake_api
    shelf = tool("shelf")
    records = json.loads(SHELF_MOCK.read_text())["records"]
    shelf.load = lambda: records
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    serve_shelf(page)
    page.goto(base_url + f"?api={api}&planpace=1#s=TEST22")
    started(page)
    page.fill("#input", "Build me a small app that counts my records.")   # an app first: the trace is under Look inside
    page.keyboard.press("Enter")
    built(page, 1)
    question = "How should a bar chart show its labels, and what contrast do the bars need?"
    page.fill("#input", question)
    page.keyboard.press("Enter")
    page.wait_for_function("() => [...document.querySelectorAll('.answer-md')].some((e) => e.textContent.includes('label them directly'))", timeout=15000)
    step = page.locator(".msg.assistant .step").last
    titles = step.locator(".step-pages button").all_inner_texts()
    ranked = [h["title"] for h in shelf.search(question)]
    assert len(titles) >= 2 and titles == ranked[:len(titles)], (titles, ranked)
    assert f"Searched the reference shelf · {len(titles)} pages" in step.inner_text()
    sent = calls[-1]["messages"][-1]["content"]
    assert sent.startswith(question + "\n\nReference shelf excerpts (offline copies)")
    assert all(f"] {t}." in sent for t in titles)
    step.locator(".step-pages button").first.click()
    assert page.inner_text("#drawerTitle") == titles[0]
    drawer = page.inner_text("#drawerBody").lower()
    assert "sent to the model with your message" in drawer and "offline copy" in drawer
    look(page, "traceBtn")
    assert "excerpts from the workshop reference shelf" in page.inner_text("#drawerBody")
    page.click("#drawerClose")
    # small talk takes nothing from the shelf
    steps = page.locator(".msg.assistant .step").count()
    page.fill("#input", "How are you?")
    page.keyboard.press("Enter")
    page.wait_for_function("() => [...document.querySelectorAll('.answer-md')].some((e) => e.textContent.includes('well, thank you'))", timeout=15000)
    assert page.locator(".msg.assistant .step").count() == steps and "Reference shelf" not in calls[-1]["messages"][-1]["content"]
    # the step is kept with the conversation
    page.reload()
    started(page)
    assert page.locator(".msg.assistant .step").count() == 1
    assert not errors, errors
    ctx.close()


def test_recorded_mode_refuses_free_requests(base_url, browser):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "?via=replay&planpace=1&country=Kenya")
    started(page)
    send(page, DASHBOARD, "uhri", 1)
    page.fill("#input", "Make the chart red.")
    page.click("#sendBtn")
    assert "recorded answers" in page.locator(".msg.note").last.inner_text()
    assert page.input_value("#input") == "Make the chart red."
    page.wait_for_timeout(500)
    assert page.locator("#versions [data-v]").count() == 1
    ctx.close()


def test_phone_gets_the_handoff_page(base_url, browser):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    page = ctx.new_page()
    page.goto(base_url + "#s=K7Q2MA")
    page.wait_for_selector("#handoff:not([hidden])")
    assert page.inner_text("#handoffCode") == "K7Q2MA"
    assert "#s=K7Q2MA" in page.get_attribute("#handoffMail", "href").replace("%23", "#").replace("%3D", "=")
    assert not page.is_visible(".work")
    assert page.evaluate("() => localStorage.getItem('ws:seat')") is None
    # Geneva's cards: the link for the laptop keeps the course (Gemini's audit, 2.12.2026: it opened the course "full")
    page.goto(base_url + "?course=geneva#s=K7Q2MA")
    page.wait_for_selector("#handoff:not([hidden])")
    assert "?course=geneva#s=K7Q2MA" in urllib.parse.unquote(page.get_attribute("#handoffMail", "href"))
    assert page.inner_text("#handoffUrl").endswith("?course=geneva")
    ctx.close()


def test_no_jargon_in_the_studio_itself(base_url, browser):
    """The words a participant reads around their app (not the model's own summary or code)."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "?via=replay&planpace=1&country=Kenya")
    started(page)
    send(page, DASHBOARD, "uhri", 1)
    texts = [page.inner_text(".top"), page.inner_text("#toolbar"), page.inner_text("#suggest"), page.inner_text(".lesson")]
    page.click("#lookBtn")
    texts.append(page.inner_text("#lookPanel"))
    page.click("#run3Btn")
    page.wait_for_selector(".verdict", timeout=60000)
    texts.append(page.inner_text("#drawerBody"))
    look(page, "traceBtn")
    texts.append(page.locator("#drawerBody").evaluate("b => { const c = b.cloneNode(true); c.querySelectorAll('details').forEach(d => d.remove()); return c.innerText; }"))
    hits = [m.group(0) for t in texts for m in JARGON.finditer(t)]
    assert not hits, hits
    ctx.close()


def test_a_gallery_app_comes_into_the_studio(base_url, browser):
    """The back-up when a plan or a build fails: Improve it in the studio brings a gallery app in as v1, in its
    session, with the plan it was built from as the request the model will see before the next change."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "?via=replay&country=Kenya&from=sonnet-tabs%2Fs7-4-extract")
    started(page)
    built(page, 1)
    assert "from=" not in page.url
    assert page.get_attribute("#sessionSwitch [data-session=S8]", "aria-selected") == "true"
    assert "From the gallery: Paragraphs out of a PDF" in page.inner_text("#log")
    app_frame(page).get_by_text(re.compile(r"paragraphs? flagged|flagged paragraphs?", re.I)).first.wait_for(timeout=20000)
    work = page.evaluate("JSON.parse(localStorage.getItem('ws:work:guest:geneva:S8'))")   # the conversation of its session
    assert work["versions"][0]["sent"].startswith("Build this app.") and "```html" in work["versions"][0]["reply"]
    page.goto(base_url + "?via=replay&country=Kenya&from=nobody%2Fnothing")
    started(page)
    assert "could not be loaded" in page.inner_text("#log")
    ctx.close()


def test_geneva_gallery_is_its_app_by_its_two_models(base_url, browser):
    """Geneva's Gallery (geneva.json) shows the session's Verbatim finder, built from the same prompt and plan by Sonnet 5.5 and
    GLM-5.3, each app running on the whole file; the other courses keep the gallery of every exercise. Improve it in the studio
    brings a Geneva build in as v1."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + G1)
    page.wait_for_function("() => document.getElementById('footWho').textContent.length > 0", timeout=20000)
    assert page.get_attribute("header a.top-link:has-text('Gallery')", "href") == "gallery/?course=geneva"
    page.goto(base_url + "gallery/?course=geneva")
    page.wait_for_selector(".card")
    assert page.locator(".card h2").all_inner_texts() == ["Claude Sonnet 5.5", "GLM-5.3"]
    assert all(t.startswith("6 of 6 checks") for t in page.locator(".card .checks").all_inner_texts())
    assert not page.is_visible("#tabs") and not page.is_visible(".frontier") and page.inner_text(".hero h1") == "One exercise, two models"
    assert page.inner_text("#askText").startswith("When I write a submission on the rights of the child")
    assert all("course=geneva" in h for h in page.eval_on_selector_all(".card a.btn:not([href$='.plan.html'])", "as => as.map(a => a.getAttribute('href'))"))
    page.goto(base_url + "gallery/view.html?app=glm-eu%2Fg1-verbatim&course=geneva")
    page.wait_for_function("() => document.getElementById('what').textContent !== 'Loading…'", timeout=20000)   # Firefox loads the page sooner
    assert page.inner_text("#what") == "GLM-5.3 · Verbatim finder for General Comments"
    page.frame_locator("#frame").get_by_text(re.compile(r"7,?304")).first.wait_for(timeout=20000)   # the whole file, in the app
    page.goto(base_url + "gallery/")                          # the other courses: every exercise, as before
    page.wait_for_selector(".card")
    assert page.is_visible("#tabs") and page.locator("#tabs button").count() == 4 and page.is_visible(".frontier")
    page.goto(base_url + "?course=geneva&via=replay&reset=1&from=claude%2Fg1-verbatim")
    built(page, 1)
    assert "From the gallery: Verbatim finder for General Comments" in page.inner_text("#log")
    ctx.close()


def test_edit_mode_changes_only_what_was_asked(base_url, browser, fake_api):
    """A change comes back as edits: the studio applies them to the app on the stage, says how much changed, and
    sends the model the whole new code next time. Edits that do not fit make it ask once for the whole file."""
    api, calls = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + f"?api={api}&planpace=1#s=TEST22")
    started(page)
    send(page, DASHBOARD, "uhri", 1)
    app_frame(page).get_by_text("Colombia 2150").wait_for(timeout=10000)
    page.fill("#input", "Say how many in words.")
    page.click("#sendBtn")
    built(page, 2)
    app_frame(page).get_by_text("Colombia: 2150 records").wait_for(timeout=10000)
    assert "changed 1 of" in page.locator(".msg.assistant .code .bar").last.inner_text()
    n = len(calls)
    page.fill("#input", "Add a footer.")
    page.click("#sendBtn")
    built(page, 3)
    assert len(calls) == n + 2                                         # the edits, then the whole file
    assert "did not match the current code" in calls[-1]["messages"][-1]["content"]
    assert "u.country + ': ' + u.count" in calls[-1]["messages"][-4]["content"]   # v2's whole code went with the request
    app_frame(page).get_by_text("Source: UHRI").wait_for(timeout=10000)
    assert "did not fit your app" in page.locator(".retry-note").last.inner_text()
    assert not errors, errors
    ctx.close()


def venice_hrc_app(browser, base_url, reset=True):
    """Venice, Session 2, the voting app from its recording; returns the context, the page and the app's frame."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "?course=venice&via=replay&planpace=1&country=Kenya" + ("&reset=1" if reset else ""))
    started(page)
    page.get_by_role("tab", name="Session 2").click()
    send(page, "How two States vote at the Human Rights Council", "hrc", 1)
    return ctx, page, app_data_frame(page)


def app_data_frame(page):
    for _ in range(100):
        for f in page.frames:
            try:
                if f != page.main_frame and f.parent_frame == page.main_frame and not f.is_detached() and f.evaluate("() => !!window.WORKSHOP_DATA"):
                    return f
            except Exception:   # a frame replaced while it is asked
                pass
        page.wait_for_timeout(100)
    raise AssertionError("no app frame")


def test_an_apps_messages_cannot_put_markup_in_the_studio(base_url, browser):
    """An app speaks to the studio through postMessage, so a PDF's name and an error's line come from it: neither becomes
    markup in the studio's page (Gemini's audit, 2.12.2026: an app on the wall could have read the viewer's seat code)."""
    ctx, page, frame = venice_hrc_app(browser, base_url)
    bad = '"><img src=x onerror="window.top.__pwned=1">'
    frame.evaluate("(bad) => parent.postMessage({ type: 'studio:error', message: 'boom', line: bad }, '*')", bad)
    page.wait_for_selector("#appError:not([hidden])")
    frame.evaluate("(bad) => parent.postMessage({ type: 'studio:open-source', symbol: 'A/HRC' + bad, page: 2 }, '*')", bad)
    page.wait_for_selector("#drawer:not([hidden]) .src-head a")
    page.wait_for_timeout(800)
    assert page.evaluate("() => window.__pwned") is None
    assert page.locator("#appError img, #drawerBody img").count() == 0 and "boom" in page.text_content("#appError")
    href = page.get_attribute("#drawerBody .src-head a", "href")
    assert href.startswith("files/A_HRC__") and not re.search(r'["<> ]', href)
    ctx.close()


def test_after_two_fixes_a_working_version_is_still_offered(base_url, browser):
    """Run sheet item 2: an app that still breaks after two fixes offers Start again and Load a working version (Gemini's
    audit, 2.12.2026: the second was gone); Start again names the button to press, Send."""
    ctx, page, _ = venice_hrc_app(browser, base_url)
    page.evaluate("""() => {   // two fixes on top of the first app, as if both had been asked for
      const k = Object.keys(localStorage).find((x) => x.startsWith('ws:work:') && (JSON.parse(localStorage.getItem(x)).versions || []).length);
      const w = JSON.parse(localStorage.getItem(k)), v1 = w.versions[0];
      w.versions.push({ ...v1, n: 2, parent: 1, fix: true }, { ...v1, n: 3, parent: 2, fix: true });
      w.current = 3;
      localStorage.setItem(k, JSON.stringify(w));
    }""")
    page.goto(base_url + "?course=venice&via=replay&planpace=1&country=Kenya")
    started(page)
    page.get_by_role("tab", name="Session 2").click()
    app_data_frame(page).evaluate("() => setTimeout(() => { throw new Error('boom'); }, 0)")
    page.wait_for_selector("#appError:not([hidden])")
    assert "still breaks after two fixes" in page.inner_text("#appError")
    page.locator("#appError button.recorded").wait_for(timeout=10000)
    assert page.locator("#appError button.recorded").inner_text() == "Load a working version"
    page.locator("#appError button", has_text="Start again").click()
    assert "then press Send" in page.locator(".msg.note").last.inner_text()
    ctx.close()


def test_the_network_ban_cannot_hide_in_a_comment(base_url, browser):
    """The Content-Security-Policy goes after the first <head> outside a comment (audit, 2.12.2026: "<!--<head>-->" took it)."""
    ctx = browser.new_context()
    page = ctx.new_page()
    page.goto(base_url + "?via=replay")
    started(page)
    out = page.evaluate("() => PreviewDoc.inject('<!--<head>--><html><head><title>x</title></head><body></body></html>', '<meta name=ban>')")
    assert out == '<!--<head>--><html><head><meta name=ban><title>x</title></head><body></body></html>'
    ctx.close()


def test_the_qr_codes_seat_is_kept_when_the_studio_starts_on_recordings(base_url, browser):
    """A seat code from the QR code leaves the address bar at once, so it is kept at once: a studio that starts on the
    recordings (server paused or out of reach) and is reloaded still knows it (audit, 2.12.2026)."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "?course=geneva&via=replay#s=TEST22")
    page.wait_for_selector(".data-card", timeout=20000)
    assert page.evaluate("() => localStorage.getItem('ws:seat')") == "TEST22" and "#s=" not in page.url
    ctx.close()


def test_an_app_that_fails_as_it_opens_is_repaired_once(base_url, browser, fake_api):
    """A new live version that throws in its first seconds goes back to the model once, as an edit, with a note in
    the chat; the repaired version is never repaired automatically again."""
    api, calls = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + f"?advanced=1&api={api}&planpace=1#s=TEST22")
    started(page)
    send(page, DASHBOARD, "uhri", 1)
    app_frame(page).get_by_text("Colombia 2150").wait_for(timeout=10000)
    page.fill("#input", "Make it a counter that breaks.")
    page.click("#sendBtn")
    built(page, 3)                                                     # the broken version, then its repair
    assert "The app shows this error" in calls[-1]["messages"][-1]["content"] and "undefinedHelper" in calls[-1]["messages"][-1]["content"]
    assert "sends it back to the model to fix, once" in page.locator(".msg.note").last.inner_text()
    app_frame(page).get_by_text("Colombia 2150").wait_for(timeout=10000)
    assert page.is_hidden("#appError")
    ctx.close()


# ---------- the participant's own files ----------

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def own_fixtures(tmp):
    """One small file of each kind the studio reads, written the way Excel and Word write them (zip of XML)."""
    import zipfile
    (tmp / "mine.csv").write_bytes('\ufeffName;Count;Code\n"Smith; J.";12;007\nŁódź;3;\n'.encode("utf-8"))
    (tmp / "mine.json").write_text('[{"a": 1, "b": "x"}, {"a": 2, "b": null}]')
    with zipfile.ZipFile(tmp / "mine.xlsx", "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   '<sheet name="Recs" sheetId="1" r:id="rId1"/><sheet name="Notes" sheetId="2" r:id="rId2"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Target="/xl/worksheets/sheet2.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<si><t>Country</t></si><si><t>Date</t></si><si><t>Kenya</t></si><si><r><t>Ma</t></r><r><t>li</t></r></si></sst>')
        z.writestr("xl/styles.xml", '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>')
        z.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                   '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="inlineStr"><is><t>Votes</t></is></c></row>'
                   '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" s="1"><v>46000</v></c><c r="C2"><v>12</v></c></row>'
                   '<row r="4"><c r="A4" t="s"><v>3</v></c><c r="C4"><v>7.5</v></c></row></sheetData></worksheet>')
        z.writestr("xl/worksheets/sheet2.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                   '<row r="1"><c r="A1" t="inlineStr"><is><t>Note</t></is></c></row>'
                   '<row r="2"><c r="A2" t="b"><v>1</v></c></row></sheetData></worksheet>')
    with zipfile.ZipFile(tmp / "mine.docx", "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", f'<w:document {W}><w:body>'
                   '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>I. Introduction</w:t></w:r></w:p>'
                   '<w:p><w:r><w:t xml:space="preserve">1. A clean environment</w:t></w:r><w:r><w:footnoteReference w:id="2"/></w:r>'
                   '<w:r><w:t xml:space="preserve"> matters.</w:t></w:r></w:p><w:p></w:p>'
                   '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Cell text</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
                   '<w:p><w:del><w:r><w:delText>gone </w:delText></w:r></w:del><w:r><w:t>2. Second</w:t></w:r></w:p></w:body></w:document>')
        z.writestr("word/footnotes.xml", f'<w:footnotes {W}><w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:t>---</w:t></w:r></w:p></w:footnote>'
                   '<w:footnote w:id="2"><w:p><w:r><w:t>See E/C.12/GC/27.</w:t></w:r></w:p></w:footnote></w:footnotes>')
    (tmp / "old.xls").write_bytes(b"\xd0\xcf\x11\xe0")
    return [tmp / n for n in ("mine.csv", "mine.json", "mine.xlsx", "mine.docx", "old.xls")]


def test_own_files_are_read_in_the_browser(base_url, browser, tmp_path):
    """CSV, JSON, Excel and Word files from the participant's computer land on the shelf, read in the browser
    and kept there; an old .xls is refused with what to do; the model's note has values only when asked."""
    import datetime
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + "?advanced=1&via=replay&country=Kenya")
    started(page)
    with page.expect_file_chooser() as fc:
        page.click("#shelf .add-own [data-act=pick]")
    fc.value.set_files([str(p) for p in own_fixtures(tmp_path)])
    page.wait_for_function("() => document.querySelectorAll('#shelf .fcard.own').length === 4", timeout=20000)
    assert "old Excel format" in page.inner_text("#log")
    files = {e["name"]: e for e in page.evaluate("OwnFiles.load()")}
    assert [files[n]["key"] for n in ("mine.csv", "mine.json", "mine.xlsx", "mine.docx")] == ["own_1", "own_2", "own_3", "own_4"]
    csv = json.loads(files["mine.csv"]["text"])
    assert csv["fields"] == ["Name", "Count", "Code"] and csv["records"] == [
        {"Name": "Smith; J.", "Count": 12, "Code": "007"}, {"Name": "Łódź", "Count": 3, "Code": None}]
    assert json.loads(files["mine.json"]["text"]) == {"dataset": "own_2", "title": "mine.json",
        "source": "Added by the participant from their own computer; kept in this browser", "count": 2, "records": [{"a": 1, "b": "x"}, {"a": 2, "b": None}]}
    xl = json.loads(files["mine.xlsx"]["text"])
    day = (datetime.date(1899, 12, 30) + datetime.timedelta(days=46000)).isoformat()
    assert xl["records"] == [{"Country": "Kenya", "Date": day, "Votes": 12}, {"Country": "Mali", "Date": None, "Votes": 7.5}], xl["records"]
    assert xl["sheet"] == "Recs" and xl["sheets"]["Notes"] == [{"Note": True}]
    doc = json.loads(files["mine.docx"]["text"])
    assert [(r["style"], r["heading"], r["text"], r["in_table"], r["footnotes"]) for r in doc["records"]] == [
        ("Heading1", True, "I. Introduction", False, []), ("Normal", False, "1. A clean environment matters.", False, [2]),
        ("Normal", False, "Cell text", True, []), ("Normal", False, "2. Second", False, [])]
    assert doc["footnotes"] == [{"id": 2, "text": "See E/C.12/GC/27."}]
    # what the model gets: the fields and types, values only when the box is ticked
    note = page.evaluate("(e) => OwnFiles.describe(e, e.name)", files["mine.csv"])
    assert "WORKSHOP_DATA.own_1" in note and "`Name` (text)" in note and "`Count` (number)" in note and "No values were sent" in note
    assert "Smith" not in note and "Łódź" not in note
    page.check("#shelf .fcard[data-key=own_1] [data-act=samples]")
    page.wait_for_function("async () => (await OwnFiles.load()).find((e) => e.key === 'own_1').samples")
    note = page.evaluate("async () => { const e = (await OwnFiles.load()).find((x) => x.key === 'own_1'); return OwnFiles.describe(e, e.name); }")
    assert "Smith; J." in note and "chose to send" in note
    # the drawer shows what is inside and exactly what would be sent
    page.click("#shelf .fcard[data-key=own_3] [data-act=open]")
    assert "Kenya" in page.inner_text("#drawerBody") and "2 sheets" in page.inner_text("#drawerBody")
    page.click("#drawerClose")
    # kept in this browser: still there after a reload
    page.reload()
    started(page)
    assert page.locator("#shelf .fcard.own").count() == 4
    page.once("dialog", lambda d: d.accept())
    page.click("#shelf .fcard[data-key=own_2] [data-act=remove]")
    page.wait_for_function("() => document.querySelectorAll('#shelf .fcard.own').length === 3")
    assert not errors, errors
    ctx.close()


def test_an_app_on_your_own_file(base_url, browser, fake_api, tmp_path):
    """Dropped into the chat, a file from the computer goes onto the shelf and into the message; the app reads
    all of it; the model got the field names, not the values; What left this laptop says so."""
    api, calls = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + f"?advanced=1&api={api}&planpace=1#s=TEST22")
    started(page)
    path = own_fixtures(tmp_path)[0]
    # a drop from the computer onto the chat column, as the browser delivers it
    page.evaluate("""async ({ name, b64 }) => {
      const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
      const dt = new DataTransfer();
      dt.items.add(new File([bytes], name, { type: 'text/csv' }));
      document.querySelector('.chat').dispatchEvent(new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true }));
    }""", {"name": path.name, "b64": __import__("base64").b64encode(path.read_bytes()).decode()})
    page.wait_for_selector("#attach .filechip", timeout=20000)
    assert "mine.csv" in page.inner_text("#attach")
    n = len(calls)
    page.fill("#input", "Build a table of my file")
    page.click("#sendBtn")
    built(page, 1)
    app_frame(page).get_by_text("2 rows, first: Smith; J.").wait_for(timeout=20000)
    sent = calls[n]["messages"][-1]["content"]
    assert "WORKSHOP_DATA.own_1" in sent and "`Name` (text)" in sent and "Smith" not in sent, sent
    look(page, "traceBtn")
    trace = page.inner_text("#drawerBody")
    assert 'Your spreadsheet "mine.csv": its name, its field names and their types, no values' in trace, trace
    assert 'All 2 records of "mine.csv" stay in this browser' in trace
    assert not errors, errors
    ctx.close()


def test_a_screenshot_goes_with_the_message(base_url, browser, fake_api):
    """A picture pasted into the box shows as a chip, goes to the model with the message (scaled, whole), and the
    trace says so; with a model that cannot read pictures (GLM), that one message goes to Claude."""
    api, calls = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + f"?api={api}&planpace=1#s=TEST22")
    started(page)
    paste = """async () => {
      const c = document.createElement('canvas'); c.width = 2400; c.height = 1200;
      const g = c.getContext('2d'); g.fillStyle = '#9b2335'; g.fillRect(0, 0, 2400, 1200);
      const blob = await new Promise((r) => c.toBlob(r, 'image/png'));
      const dt = new DataTransfer(); dt.items.add(new File([blob], 'shot.png', { type: 'image/png' }));
      document.getElementById('input').dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
    }"""
    page.select_option("#modelSelect", "glm-cn")
    page.evaluate(paste)
    page.wait_for_selector("#attach .filechip.pic")
    assert "Picture 1568×784" in page.inner_text("#attach")          # scaled to 1568 on the long side
    assert "cannot read pictures" in page.inner_text("#log")
    n = len(calls)
    page.fill("#input", "What is wrong here?")
    page.click("#sendBtn")                                               # GLM cannot read it: this message goes to Claude
    page.wait_for_function(f"() => document.querySelectorAll('.msg.user img.pic').length === 1", timeout=20000)
    page.wait_for_function("() => document.getElementById('building').hidden", timeout=30000)
    last = calls[n]["messages"][-1]
    assert calls[n]["model"] == "claude" and page.input_value("#modelSelect") == "glm-cn"   # the menu stays as chosen
    assert last["content"].startswith("What is wrong here?") and last["images"][0]["media_type"] == "image/png"
    assert len(last["images"][0]["data"]) > 100
    look(page, "traceBtn")
    assert "Your picture (1568×784): the whole image, with everything on it" in page.inner_text("#drawerBody")
    assert not errors, errors
    ctx.close()


def test_the_extraction_runs_on_ten_documents(base_url, browser):
    """Recorded: the PDF app, then the same rules on ten General Comments (where they hold, where they break),
    then the panel with the lines that broke them and the Copy for the model button; Fix needs a live model."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + "?via=replay&planpace=1&stage=s8&country=Kenya")
    started(page)
    send(page, "Paragraphs out of a PDF", "pdf_text", 1)
    send(page, "Run it on ten General Comments", "pdf_ten", 2)
    frame = app_frame(page)
    frame.get_by_role("tab", name=re.compile("03", re.I)).click()
    body = frame.locator("body")
    body.get_by_text("CEDAW/C/GC/35").first.wait_for(timeout=20000)
    text = body.inner_text()
    assert all(s in text for s in ("E/C.12/GC/24", "CRC/C/GC/25", "CAT/C/GC/4")), text[:400]
    assert "hypothesis" in page.locator(".lesson").last.inner_text()       # each answer brings its own lesson
    send(page, "Show what broke the rules", None, 3)
    frame = app_frame(page)
    frame.get_by_role("tab", name=re.compile("03", re.I)).click()
    frame.get_by_role("button", name=re.compile("copy for the model", re.I)).wait_for(timeout=20000)
    assert "CCPR/C/GC/32" in frame.locator("body").inner_text()
    assert not errors, errors
    ctx.close()


def test_a_question_about_the_data_is_answered_by_a_query(base_url, browser, fake_api):
    """Recorded: after the dashboard, a question about the data comes back as a query; the browser runs it on all
    the records and shows the table and the code, and the trace says the numbers stayed here. Live: a query that
    fails says so, with no table."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + "?via=replay&planpace=1&country=Kenya")
    started(page)
    send(page, DASHBOARD, "uhri", 1)
    pick(page, "Ask your data a question")
    page.click("#sendBtn")
    page.wait_for_selector(".qcard table", timeout=30000)
    card = page.locator(".qcard").last
    assert "Total" in card.inner_text() and "nothing was sent to a model" in card.inner_text()
    assert "WORKSHOP_DATA.uhri" in card.locator("pre").text_content()   # closed until opened
    assert page.locator("#versions [data-v]").count() == 1                     # an answer, not a new version of the app
    look(page, "traceBtn")
    assert "never saw the numbers" in page.inner_text("#drawerBody")
    page.click("#drawerClose")
    page.reload()                                                            # the table is computed again after a reload
    started(page)
    page.wait_for_selector(".qcard table", timeout=30000)
    assert not errors, errors
    ctx.close()

    api, _ = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + f"?api={api}&planpace=1#s=TEST22")
    started(page)
    add_file(page, "uhri")
    page.fill("#input", "Count with a query that breaks")
    page.click("#sendBtn")
    page.wait_for_selector(".qcard .qerr", timeout=30000)
    assert "The query failed" in page.inner_text(".qcard")
    # code that does not parse says so at once, not after the 15-second timeout (13.11.2026: 29 of 30 queries)
    page.fill("#input", "Count with a query with a typo")
    page.click("#sendBtn")
    page.wait_for_function("() => document.querySelectorAll('.qcard .qerr').length === 2", timeout=8000)
    assert "SyntaxError" in page.locator(".qcard .qerr").last.inner_text()
    # and a body that awaits runs
    page.fill("#input", "Count with a query that awaits")
    page.click("#sendBtn")
    page.wait_for_function("() => document.querySelectorAll('.qcard').length === 3 && document.querySelectorAll('.qcard')[2].querySelector('table')", timeout=8000)
    assert "Records" in page.locator(".qcard").last.inner_text()
    ctx.close()


def test_activity_is_recorded_without_content(base_url, browser, fake_api):
    """The page records what was done (a build, its model and seconds, a tool opened) for calibration, and sends it
    when the page is hidden; no message text, no code and no data go with it."""
    api, _ = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + f"?api={api}&planpace=1#s=TEST22")
    started(page)
    n = len(EVENTS)
    add_file(page, "uhri")
    page.fill("#input", "Build a counter of my secret words")
    page.click("#sendBtn")
    built(page, 1)
    look(page, "traceBtn")
    page.goto("about:blank")                                            # hidden: the queue goes out with sendBeacon
    page.wait_for_function("() => true")
    import time
    for _ in range(50):
        if len(EVENTS) > n:
            break
        time.sleep(0.1)
    evs = [e for batch in EVENTS[n:] for e in batch["events"]]
    names = [e["t"] for e in evs]
    assert "open" in names and "build" in names and "look" in names, names
    assert next(e for e in evs if e["t"] == "open")["course"] == "full"   # the facilitator's dashboard counts a page load for its course
    b = next(e for e in evs if e["t"] == "build")
    assert b["kind"] == "app" and b["files"] == 1 and isinstance(b["s"], int)
    assert "secret" not in json.dumps(EVENTS[n:])
    assert EVENTS[n]["seat"] == "TEST22" and re.fullmatch(r"[0-9a-f]{16}", EVENTS[n]["sid"])
    ctx.close()


def test_an_error_of_the_studio_page_is_recorded_without_its_message(base_url, browser, fake_api):
    """studio_error: the error's name and where it was thrown (file:line), never its message; an error from a file that
    is not one of the studio's own scripts (an extension) is ignored. The queue is not reachable from outside the page,
    so the error events are dispatched on window and read where the page sends them."""
    api, _ = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + f"?api={api}&planpace=1#s=TEST22")
    started(page)
    n = len(EVENTS)
    page.evaluate("""() => {
      const fire = (filename, lineno, error) => window.dispatchEvent(new ErrorEvent('error', { filename, lineno, error, message: error.message }));
      fire(location.origin + '/studio.js?v=9', 2213, new TypeError('secret words typed by a participant'));
      fire('chrome-extension://abc/content.js', 5, new RangeError('not ours'));
    }""")
    page.goto("about:blank")
    import time
    for _ in range(50):
        if len(EVENTS) > n:
            break
        time.sleep(0.1)
    errs = [e for batch in EVENTS[n:] for e in batch["events"] if e["t"] == "studio_error"]
    assert [(e["kind"], e["at"]) for e in errs] == [("TypeError", "studio.js:2213")], errs
    assert "secret" not in json.dumps(EVENTS[n:])
    ctx.close()


def test_the_take_home_kit_works_offline(base_url, browser, tmp_path):
    """About → Download the take-home kit: one HTML file with every workshop request ready for any chatbot, the data
    and the participant's apps. Opened from disk, it runs an app of the participant's, an answer pasted from a
    chatbot and a query, with no network; the template on its own says where to get a kit."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
    page = ctx.new_page()
    page.goto(base_url + "?via=replay&planpace=1&country=Kenya")
    started(page)
    send(page, DASHBOARD, "uhri", 1)
    page.click("#takeHomeBtn")
    with page.expect_download(timeout=60000) as dl:
        page.click("#kitBtn")
    kit = tmp_path / dl.value.suggested_filename
    dl.value.save_as(kit)
    assert kit.name == "garage-research-kit-kenya.html"

    p = ctx.new_page()
    net = []
    p.on("request", lambda r: net.append(r.url) if r.url.startswith("http") else None)
    p.goto(kit.as_uri())
    assert p.locator(".req").count() == 8 and "KENYA" in p.inner_text("#kicker").upper()   # the label is in capitals
    first, follow = p.locator(".req textarea").nth(0).input_value(), p.locator(".req textarea").nth(4).input_value()
    assert "Build this app" in first and "WORKSHOP_DATA.uhri" in first and "studio.ask(" not in first and "```edit" not in first
    assert "WORKSHOP_DATA.pdf_ten" in follow and "You are helping a participant" not in follow   # same conversation, new data only
    p.click("[data-app='0']")                                             # the participant's own app, on the kit's data
    p.frame_locator(".stage iframe").locator("body").get_by_text(re.compile("Kenya")).first.wait_for(timeout=20000)
    p.fill("#answer", (SITE / "replay/claude/s7-1-dashboard.md").read_text())
    p.click("#run")
    p.frame_locator(".stage iframe").locator("body").get_by_text(re.compile("2,264")).first.wait_for(timeout=20000)
    assert p.is_enabled("#save")
    p.fill("#answer", (SITE / "replay/claude/s7-1b-ask-data.md").read_text())
    p.click("#run")
    p.wait_for_selector(".qbox table", timeout=20000)
    assert "Total" in p.inner_text(".qbox")
    assert not net, net                                                   # nothing went to the internet
    p.goto((SITE / "kit/kit.html").as_uri())                              # the template, opened by mistake
    assert p.is_visible("#template") and "Download the take-home kit" in p.inner_text("#template")
    ctx.close()


def test_basic_shows_one_path_and_advanced_the_rest(base_url, browser, fake_api):
    """Basic (the default): Session 1 offers the dashboard or the Council votes, Session 2 the PDF, the Verbatim
    finder and the wiki; no own files, no Plan mode switch. Advanced (footer) shows the rest, and is remembered.
    Suggest improvements offers five ways to review an app, each filling the box."""
    api, _ = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + f"?api={api}&planpace=1#s=TEST22")
    started(page)
    assert page.locator("#suggest button b").all_inner_texts()[:2] == [DASHBOARD, "How two States vote at the Human Rights Council"]
    assert not page.is_visible("#shelf .add-own") and page.inner_text("#advBtn") == "Advanced: off"
    page.get_by_role("tab", name="Session 2").click()
    assert page.locator("#suggest button b").all_inner_texts()[:3] == ["Paragraphs out of a PDF", "Verbatim finder for General Comments", "A research wiki on neurotechnology and justice"]
    page.click("#advBtn")
    assert page.is_visible("#shelf .add-own") and "Check an AI briefing" not in page.inner_text("#suggest")   # three at a time before an app
    page.reload()
    started(page)
    assert page.inner_text("#advBtn") == "Advanced: on"
    page.click("#advBtn")
    page.get_by_role("tab", name="Session 1").click()
    add_file(page, "uhri")
    page.fill("#input", "Build a counter")
    page.click("#sendBtn")
    built(page, 1)
    page.locator("#suggest button", has_text="Suggest improvements").click()
    page.wait_for_selector(".msg.lenses button")
    assert page.locator(".msg.lenses button").count() == 5
    page.locator(".msg.lenses button", has_text="Pre-mortem").click()
    assert "pre-mortem" in page.input_value("#input").lower()
    ctx.close()


def test_versions_sit_in_one_menu(base_url, browser, fake_api, tmp_path):
    """Hick's law for versions: one button names the app and the version on the stage, arrows step between versions,
    and the menu lists them grouped by app with one line on each."""
    api, _ = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + f"?api={api}&planpace=1#s=TEST22")
    started(page)
    add_file(page, "uhri")
    page.fill("#input", "Build a counter")
    page.click("#sendBtn")
    built(page, 1)
    page.fill("#input", "Now say how many in words")
    page.click("#sendBtn")
    built(page, 2)
    assert "v2" in page.inner_text("#versions .vcur") and "of 2" in page.inner_text("#versions .vcur")
    assert page.is_disabled("#versions .vnav[data-dir='1']")
    page.click("#versions .vnav[data-dir='-1']")
    page.wait_for_function("() => document.querySelector('#versions .vcur').textContent.includes('v1')")
    page.click("#versions .vcur")
    assert page.is_visible("#versions .vmenu") and page.locator("#versions .vmenu .vgroup").count() == 1
    assert page.locator("#versions .vmenu [data-v]").count() == 2
    page.screenshot(path=str(tmp_path / "menu.png"))
    page.locator("#versions .vmenu [data-v='2']").click()
    page.wait_for_function("() => document.querySelector('#versions .vcur').textContent.includes('v2')")
    assert not page.is_visible("#versions .vmenu")
    ctx.close()


def test_the_venice_course_has_three_sessions(base_url, browser):
    """?course=venice (the Global Campus): three sessions, one set of data each: the General Comments with the
    Verbatim finder and a quotation checker, the Council votes with the blocs, then the recommendations or one's
    own idea, with one's own files on the shelf without Advanced. ?course=full goes back to two sessions."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "?course=venice&via=replay&planpace=1&country=Kenya")
    started(page)
    assert page.locator("#sessionSwitch button").count() == 3
    assert page.locator("#suggest button b").all_inner_texts() == ["Verbatim finder for General Comments"]
    page.get_by_role("tab", name="Session 2").click()
    assert page.locator("#suggest button b").all_inner_texts() == ["How two States vote at the Human Rights Council"]
    assert not page.is_visible("#shelf .add-own")
    page.get_by_role("tab", name="Session 3").click()
    assert page.locator("#suggest button b").all_inner_texts() == [DASHBOARD]   # the wiki and "Your own idea" need a live model
    assert page.is_visible("#shelf .add-own")                                    # own files without Advanced
    send(page, DASHBOARD, "uhri", 1)
    assert "Ask your data a question" in page.inner_text("#suggest") and "Check a quotation" not in page.inner_text("#suggest")
    page.goto(base_url + "?course=full&via=replay&planpace=1&country=Kenya")
    started(page)
    assert page.locator("#sessionSwitch button").count() == 2
    ctx.close()


def test_venice_shows_only_what_its_sessions_use(base_url, browser, tmp_path):
    """The Venice course without Geneva's leftovers: each session's shelf holds only its own file, the country picker
    shows only where the recommendations are used, two models, no Advanced, no Facilitator's brief, its own
    header line, and a take-home kit with the Venice requests."""
    ctx = browser.new_context(viewport={"width": 1600, "height": 900}, accept_downloads=True)
    page = ctx.new_page()
    page.goto(base_url + "?course=venice&via=replay&planpace=1&country=Kenya&reset=1")
    started(page)
    shelf = lambda: page.eval_on_selector_all("#shelf .fcard[data-key]", "cs => cs.filter(c => c.offsetParent).map(c => c.dataset.key)")
    assert "Venice" in page.inner_text("#event") and "Geneva" not in page.get_attribute("#brand", "title")
    assert sorted(page.eval_on_selector_all("#modelSelect option", "os => os.map(o => o.value)")) == ["claude", "glm-eu"]
    assert not page.is_visible("#advBtn")
    assert shelf() == ["gc"] and not page.is_visible("#countryChip")
    assert "your country is" not in page.inner_text("#log")
    # the General Comments as published in JSON: the first records, laid out as a code editor shows them
    corpus = '[' + ','.join(json.dumps({"id": f"p{i}", "n": i, "text": "A paragraph with \"quotes\".", "year": 2020}) for i in range(30)) + ']'
    page.route("**/generalcomments/corpus.json", lambda r: r.fulfill(status=206, body=corpus[:900], headers={"Content-Range": f"bytes 0-899/{len(corpus)}", "Access-Control-Allow-Origin": "*", "Access-Control-Expose-Headers": "Content-Range"}))
    page.click("#shelf .fcard[data-key=gc] a[data-json]")
    page.wait_for_selector("#drawerBody .json-view .tk-attr")
    assert "The first" in page.inner_text("#drawerBody") and page.locator("#drawerBody .json-view").inner_text().count('"id"') >= 5
    page.click("#drawerClose")
    page.get_by_role("tab", name="Session 2").click()
    assert shelf() == ["hrc", "hrc_all", "un_hr_all"] and not page.is_visible("#countryChip")   # Session 2's three files (13.11.2026)
    assert "Hugging Face" in page.inner_text("#shelf .fcard[data-key=hrc]")
    page.get_by_role("tab", name="Session 3").click()
    assert shelf() == ["uhri", "pdfs"] and page.is_visible("#countryChip")
    send(page, DASHBOARD, "uhri", 1)
    assert page.get_attribute("#planBrief", "hidden") is not None
    page.click("#lookBtn")
    assert page.is_visible("#traceBtn")
    page.keyboard.press("Escape")
    page.click("#takeHomeBtn")
    with page.expect_download(timeout=60000) as dl:
        page.click("#kitBtn")
    kit = tmp_path / dl.value.suggested_filename
    dl.value.save_as(kit)
    k = ctx.new_page()
    k.goto(kit.as_uri())
    reqs = k.locator(".req").all_inner_texts()
    assert len(reqs) == 6 and any("Where every State stands" in r for r in reqs) and not any("Who votes with" in r for r in reqs)
    assert not any("PDF" in r for r in reqs)
    data = k.text_content("#datalist")   # in a folded section
    assert "WORKSHOP_DATA.hrc" in data and "wiki" not in data and "pdf_t" not in data
    ctx.close()


def test_the_tour_and_the_country_picker_follow_the_course(base_url, browser):
    """The two-session course (full) keeps two sessions in the tour and the country picker in Session 1, without it in Session 2 (Basic);
    Venice's tour says three sessions and skips the country step where the picker is not shown."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "?course=full&via=replay&planpace=1&country=Kenya&reset=1&advanced=0")
    started(page)
    assert page.is_visible("#countryChip")
    page.get_by_role("tab", name="Session 2").click()
    assert not page.is_visible("#countryChip")
    page.click("#tourBtn")
    page.click(".tour-card [data-t=next]")
    assert page.inner_text(".tour-card h3") == "Two sessions"
    page.click(".tour-card [data-t=next]")
    assert page.inner_text(".tour-card h3") == "Your model"          # the country step is skipped where it is hidden
    page.click(".tour-card [data-t=skip]")
    page.goto(base_url + "?course=venice&via=replay&planpace=1&country=Kenya")
    started(page)
    page.get_by_role("tab", name="Session 1").click()
    page.click("#tourBtn")
    page.click(".tour-card [data-t=next]")
    assert page.inner_text(".tour-card h3") == "Three sessions"
    ctx.close()


def test_start_over_clears_the_work_and_keeps_the_settings(base_url, browser):
    """About → Start a new conversation (two steps: what goes, with Save my app first and Cancel; then Clear everything),
    and ?reset=1: the apps and the conversation in this browser go; the course, the settings and the seat stay."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "?course=venice&via=replay&planpace=1&country=Kenya")
    started(page)
    page.get_by_role("tab", name="Session 3").click()
    send(page, DASHBOARD, "uhri", 1)
    page.goto(base_url + "?via=replay&planpace=1&country=Kenya&reset=1")
    started(page)
    assert page.locator("#versions [data-v]").count() == 0 and "reset" not in page.url
    assert page.locator("#sessionSwitch button").count() == 3                 # still the Venice course
    send(page, DASHBOARD, "uhri", 1)
    page.click("#takeHomeBtn")
    page.click("#aboutMore summary")                                          # folded under More since 3.12.2026
    page.click("#startOverBtn")                                               # step 1 only says what goes, and offers to save
    assert page.is_visible("#startOverAsk") and page.is_visible("#startOverSave") and page.locator("#versions [data-v]").count() == 1
    page.click("#startOverNo")                                                # Cancel changes nothing
    assert not page.is_visible("#startOverAsk") and page.is_visible("#startOverBtn")
    page.click("#startOverBtn")
    page.click("#startOverYes")
    page.wait_for_load_state()
    started(page)
    assert page.locator("#versions [data-v]").count() == 0
    ctx.close()


def test_a_button_in_a_form_works_in_the_app(base_url, browser, fake_api):
    """A model often builds a checker as a form. Without allow-forms Chrome never fires its submit event, so the
    button did nothing (11.11.2026). A form that does not stop its own submission reloads the app, as on any page;
    the frame's policy (form-action 'none') keeps a submission from reaching another address."""
    api, calls = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + f"?api={api}&planpace=1&reset=1#s=TEST22")
    started(page)
    page.fill("#input", "Build a checker with a form")
    page.click("#sendBtn")
    built(page, 1)
    app = app_frame(page)
    app.locator("#go").click()
    app.locator("#out", has_text="checked").wait_for(timeout=5000)
    app.locator("#go2").click()   # submits: the app may reload, too fast to read its line, but it stays on the stage
    page.wait_for_timeout(500)
    app.locator("#go").wait_for(timeout=5000)
    ctx.close()


def test_each_session_is_a_conversation_of_its_own(base_url, browser):
    """Switching sessions opens a clean chat and an empty stage; the other session's apps wait there and come
    back with it. Start over clears every session."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "?course=venice&via=replay&planpace=1&country=Kenya&reset=1")
    started(page)
    page.get_by_role("tab", name="Session 3").click()
    send(page, DASHBOARD, "uhri", 1)
    page.get_by_role("tab", name="Session 1").click()
    assert page.locator("#versions [data-v]").count() == 0 and page.locator(".msg.assistant").count() == 0
    assert page.is_visible("#shelf") and not page.is_visible("#toolbar")
    assert "A new conversation" in page.locator(".msg.note").last.inner_text()
    page.get_by_role("tab", name="Session 3").click()
    assert page.locator("#versions [data-v]").count() == 1 and page.locator(".msg.assistant").count() >= 1
    app_frame(page).locator("body").get_by_text("Kenya").first.wait_for(timeout=20000)
    page.reload()
    started(page)
    assert page.locator("#versions [data-v]").count() == 1   # still there after a reload
    ctx.close()


def test_venice_session2_adds_the_alignment_map(base_url, browser):
    """Session 2 in recorded mode: the two-State comparison, then "Where every State stands" offered first, built on
    it as a map of every State by its agreement with the two (dots coloured by regional group)."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + "?course=venice&via=replay&planpace=1&country=Kenya&reset=1")
    started(page)
    page.get_by_role("tab", name="Session 2").click()
    send(page, "How two States vote at the Human Rights Council", "hrc", 1)
    assert page.locator("#suggest button b").all_inner_texts() == ["Where every State stands"]   # recorded mode: no Suggest improvements
    send(page, "Where every State stands", None, 2)
    app = app_frame(page)
    app.get_by_role("tab", name=re.compile("map", re.I)).click()
    app.locator("svg circle").nth(40).wait_for(state="attached", timeout=10000)
    assert "African States" in app.locator("body").inner_text() and "adopted without a vote" in app.locator("body").inner_text()
    assert not errors, errors
    ctx.close()


def test_venice_sends_to_the_wall_without_advanced(base_url, browser, fake_api):
    """Venice has no Advanced, so Send to wall is in Save & share for everyone there (the two-session course keeps it in Advanced)."""
    api, _ = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + f"?course=venice&api={api}&planpace=1&reset=1#s=TEST22")
    started(page)
    page.get_by_role("tab", name="Session 3").click()
    send(page, DASHBOARD, "uhri", 1)
    page.click("#keepBtn")
    assert page.is_visible("#wallBtn")
    page.click("#wallBtn")
    page.wait_for_function("() => /Sent to the wall/.test(document.getElementById('log').innerText)")
    page.goto(base_url + f"?course=full&api={api}&planpace=1&advanced=0#s=TEST22")
    started(page)
    send(page, DASHBOARD, "uhri", 1)
    page.click("#keepBtn")
    assert not page.is_visible("#wallBtn")
    ctx.close()


def test_a_broken_app_offers_a_working_version(base_url, browser):
    """An app that breaks after it opened shows, next to Ask the model to fix it, Load a working version: the build
    of the same exercise recorded before the class comes in as a new version."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + "?course=venice&via=replay&planpace=1&country=Kenya&reset=1")
    started(page)
    page.get_by_role("tab", name="Session 2").click()
    send(page, "How two States vote at the Human Rights Council", "hrc", 1)
    page.wait_for_timeout(9000)   # past the window in which the studio repairs by itself
    frame = next(f for f in page.frames if f != page.main_frame and f.parent_frame == page.main_frame and not f.is_detached() and f.evaluate("() => !!window.WORKSHOP_DATA"))
    frame.evaluate("() => setTimeout(() => { throw new Error('boom'); }, 0)")
    page.locator("#appError button.recorded").click()
    page.wait_for_function("() => document.querySelectorAll('#versions [data-v]').length === 2")
    assert "recorded beforehand" in page.inner_text("#log")
    app_frame(page).locator("select").first.wait_for(timeout=10000)
    ctx.close()


def test_the_seat_dialog_takes_enter_and_keeps_escape(base_url, browser, fake_api):
    """Without a code in the link the studio asks for one. Typing it and pressing Enter starts the live studio (in
    Venice on 12.11.2026 Enter picked "Continue without a model", the form's first button, and three laptops never
    got in). Escape and an empty field keep the dialog; a wrong code shows why and is not kept; only the
    "Continue without a model" button leads to recorded answers."""
    api, _ = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + f"?course=venice&api={api}&planpace=1")
    page.wait_for_selector("#seatDialog[open]")
    page.keyboard.press("Escape")
    page.keyboard.press("Enter")                                   # an empty field: nothing happens
    page.wait_for_timeout(400)
    assert page.is_visible("#seatDialog[open]")
    page.fill("#seatInput", "WRONG2")
    page.keyboard.press("Enter")
    page.wait_for_function("() => !document.getElementById('seatErr').hidden")
    assert "not recognised" in page.inner_text("#seatErr") and page.evaluate("localStorage.getItem('ws:seat')") is None
    page.fill("#seatInput", "test22")                              # lower case is fine
    page.keyboard.press("Enter")
    started(page)
    assert page.inner_text("#routeBadge") == "Live model" and "7.5" in page.inner_text("#budget")
    assert page.evaluate("localStorage.getItem('ws:seat')") == "TEST22"
    # the button on the right is still Start, and the other one still gives recorded answers
    ctx2 = browser.new_context(viewport={"width": 1440, "height": 900})
    p2 = ctx2.new_page()
    p2.goto(base_url + f"?course=venice&api={api}&planpace=1")
    p2.wait_for_selector("#seatDialog[open]")
    box = lambda sel: p2.locator(sel).bounding_box()["x"]
    assert box("#seatOk") > box("#seatSkip")
    p2.click("#seatSkip")
    started(p2)
    assert p2.inner_text("#routeBadge") == "Recorded answers"
    ctx.close(); ctx2.close()


def test_geneva_is_one_session(base_url, browser):
    """?course=geneva-live (4 December): one session, no country picker, two models (Claude first), no Advanced, only the
    General Comments on the shelf, the seven-step bar, and no tour unasked. Writing a brief on the card and building the
    Verbatim finder in recorded mode marks Brief, Data, Plan read, Plan approved and App built; a reload keeps them and
    ?reset=1 clears them."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + G1)
    g1_started(page)
    assert page.evaluate("document.body.dataset.course") == "geneva-live"
    assert not page.is_visible("#sessionSwitch") and not page.is_visible("#countryChip") and not page.is_visible("#lookBtn")
    assert page.eval_on_selector_all("#modelSelect option", "os => os.map(o => o.value)") == ["claude", "glm-eu"]
    assert not page.is_visible("#advBtn")
    assert page.locator("#shelf .fcard[data-key]").evaluate_all("els => els.map(e => e.dataset.key)") == ["gc"]
    assert page.is_visible("#progress") and page.locator("#progressSteps li").count() == 7
    assert page.get_attribute("#progressStatus", "role") == "progressbar" and page.get_attribute("#progressStatus", "aria-valuenow") == "0"
    assert page.locator("#progressSteps li.done").count() == 0
    assert not page.is_visible(".tour-card")
    assert page.locator("#suggest button").count() == 0       # the card, not a suggestion, offers the Verbatim finder
    page.click("#progressSteps .pskip")                      # a skip marks the current step (1) as done, once
    assert page.locator("#progressSteps li.done").count() == 1
    page.goto(base_url + G1)
    g1_started(page)
    assert page.locator("#progressSteps li.done").count() == 0
    send_prompt(page)
    plan_through(page)
    build_plan(page)
    built(page, 1)
    page.wait_for_function("() => document.querySelectorAll('#progressSteps li.done').length === 5", timeout=20000)
    def done():
        return page.eval_on_selector_all("#progressSteps li", "els => els.map(e => e.classList.contains('done'))")
    assert done() == [True, True, True, True, True, False, False]
    assert page.get_attribute("#progressStatus", "aria-valuenow") == "5"
    page.reload()
    g1_started(page)
    assert done() == [True, True, True, True, True, False, False]
    page.goto(base_url + G1)
    g1_started(page)
    assert done() == [False] * 7
    ctx.close()


def test_geneva_kit_has_my_brief_and_the_home_dashboard(base_url, browser, tmp_path):
    """The Geneva take-home kit, named for the course and with no country: first the participant's own brief and plan
    as they built them (their topic), then "At home": the Human Rights Council dashboard on the 2006–2026 file, a new
    conversation with [my topic] left for them to fill in."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
    page = ctx.new_page()
    page.goto(base_url + G1)
    g1_started(page)
    g1_plan(page, "freedom of expression")
    build_plan(page)
    built(page, 1)
    page.click("#takeHomeBtn")
    with page.expect_download(timeout=60000) as dl:
        page.click("#kitBtn")
    kit = tmp_path / dl.value.suggested_filename
    dl.value.save_as(kit)
    assert kit.name == "garage-research-kit-geneva.html"
    p = ctx.new_page()
    p.goto(kit.as_uri())
    assert p.locator(".req").count() == 2 and "KENYA" not in p.inner_text("#kicker").upper()
    mine, home = (p.locator(".req textarea").nth(i).input_value() for i in (0, 1))
    assert G1HEAD in mine and "freedom of expression" in mine and "The plan:" in mine and "WORKSHOP_DATA.gc" in mine
    assert "Reference shelf excerpts (offline copies)" not in mine        # the studio's shelf stays in the studio
    assert "AT HOME" in p.inner_text("#reqs").upper() and "You are helping a participant" in home
    assert "WORKSHOP_DATA.hrc_all" in home and "[my topic]" in home and "Do not build anything until I approve the plan" in home
    p.click("[data-app='0']")                                             # their Verbatim finder, on the kit's data
    p.frame_locator(".stage iframe").locator("body").first.wait_for(timeout=20000)
    ctx.close()


def test_the_prompt_card_is_on_the_stage_and_the_box_is_a_chat(base_url, browser):
    """The card "Write your prompt" opens above the message box, with its own Send; the message box stays empty, for questions. The
    field is optional and adds its own line (MY FIELD) only when filled; a block switched off or a changed paragraph is
    what is sent. Sending starts the recorded planning with the file, shows the prompt in the chat and puts the card away;
    the planner's first step shows the live counts of the file, "Look inside the file" opens three records as pretty,
    coloured text with the Hugging Face link, and Prompt, Data and Plan read are marked. The plan has one title for all the
    General Comments; the field only names the example searches."""
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + G1)
    g1_started(page)
    assert page.is_visible("#promptView") and page.is_visible("#promptUse")
    card = page.locator("#promptCard")
    assert "Write your prompt" in page.inner_text("#promptView") and card.locator(".brief-block").count() == 5
    assert card.locator(".brief-asks").all_inner_texts() == [b["asks"] for b in G1PACK["brief"]]
    assert page.input_value("#input") == "" and page.locator("#attach .filechip").count() == 0   # the box is a chat
    assert page.evaluate("window.__studioTest.brief()") == g1_brief()
    assert "every paragraph of all ten committees" in page.inner_text("#briefTopicNote")
    card.locator('.brief-block[data-id="before"] input[type=checkbox]').uncheck()
    assert page.evaluate("window.__studioTest.brief()") == g1_brief(off=("before",))
    page.fill("#briefTopic", "freedom of expression online")
    assert "I work on freedom of expression online" in page.inner_text("#briefTopicNote")
    extra = G1PACK["brief"][2]["text"] + " Cite only General Comments from 2011 on."
    page.fill('.brief-block[data-id="limits"] textarea', extra)
    assert page.evaluate("window.__studioTest.brief()") == g1_brief("freedom of expression online", off=("before",), edits={"limits": extra})
    page.click("#promptUse")                                              # into the message box, marked, with the file attached
    assert page.input_value("#input") == g1_brief("freedom of expression online", off=("before",), edits={"limits": extra})
    assert page.is_visible("#promptChip") and "General Comments" in page.inner_text("#attach") and not page.is_visible("#promptView")
    page.click("#sendBtn")
    page.wait_for_selector(".msg.ask:not(.answered)", timeout=30000)
    assert not page.is_visible("#promptView") and page.input_value("#input") == "" and not page.is_visible("#promptChip")
    first = page.locator(".msg.user").first
    assert first.evaluate("e => e.lastChild.textContent").startswith("MY FIELD\nI work on freedom of expression online: make the three example searches about it.\n\nGOAL AND WHY\nWhen I write a submission, I need")
    assert "General Comments" in first.inner_text()                     # the file goes with it
    gc = json.loads((SITE / "data/gc.json").read_text())["records"]
    docs = len({(r["symbol"], r["title"]) for r in gc})
    years = [r["year"] for r in gc]
    step = page.locator(".plan-msg .step-label").first.inner_text()
    assert step == (f"Looked at the data: {len(gc):,} paragraphs from {docs} documents of {len({r['committee'] for r in gc})} committees, "
                    f"{min(years)}–{max(years)}"), step
    page.locator(".plan-msg .step-pages button", has_text="Look inside the file").click()
    assert page.inner_text("#drawerTitle") == "What is in the file"
    view = page.inner_text("#drawerBody")
    assert f"{len(gc):,} paragraphs" in view and page.locator("#drawerBody pre.json-view").first.inner_text().count('"symbol"') == 3
    assert page.locator("#drawerBody pre.json-view .tk-attr").count() >= 30 and page.locator("#drawerBody pre.json-view").first.inner_text().startswith("[\n  {")
    assert page.locator("#drawerBody dt").all_inner_texts() == ["id", "symbol", "paragraph", "committee", "year", "title", "short_title", "doc_url", "text", "cited_articles", "footnotes"]
    assert page.locator('#drawerBody a[href^="https://huggingface.co/datasets/"]').count() == 1 and page.is_visible("#insideCsv")
    page.click("#drawerClose")
    plan_through(page)
    assert "Verbatim finder for General Comments" in page.inner_text("#planDoc") and "three example searches about freedom of expression online" in page.inner_text("#planDoc")
    assert page.locator("#planDoc input, #planDoc select, #planDoc textarea, #planDoc [contenteditable]").count() == 0
    assert page.eval_on_selector_all("#progressSteps li", "els => els.map(e => e.classList.contains('done'))")[:4] == [True, True, True, False]
    # the box emptied, then the prompt pasted back: its labels still make it the prompt (not a chat the model answers in words)
    page.goto(base_url + G1)
    g1_started(page)
    page.click("#promptUse")
    text = page.input_value("#input")
    page.fill("#input", "")
    page.locator("#input").dispatch_event("input")
    assert not page.is_visible("#promptChip") and page.is_visible("#promptBar")
    page.fill("#input", text)
    page.click("#sendBtn")
    page.wait_for_selector(".msg.ask:not(.answered)", timeout=30000)
    assert page.locator(".plan-msg").count() >= 1
    # a prompt switched down to too little cannot be sent
    page.goto(base_url + G1)
    g1_started(page)
    for k in range(5):
        page.locator(".brief-block input[type=checkbox]").nth(k).uncheck()
    assert not page.is_enabled("#promptUse") and page.locator(".msg.ask").count() == 0
    assert not errors, errors
    ctx.close()


def test_skip_to_the_plan_and_a_look_for_each_seat(base_url, browser):
    """"Skip to the plan" ends the planner's log and its steps at once, so the first question card is up long before a slow
    replay would show it; a seat's first look is a stable hash of its code, and two codes can start with different looks."""
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    page.goto(base_url + G1.replace("planpace=1", "planpace=60"))
    g1_started(page)
    send_prompt(page)
    page.wait_for_selector(".plan-msg .skip-plan")
    page.click(".plan-msg .skip-plan")
    page.wait_for_selector(".msg.ask:not(.answered)", timeout=8000)
    assert page.locator(".plan-msg .skip-plan").count() == 0 and page.locator(".plan-msg .step").count() == len(G1PACK["steps"])
    looks = lambda key: page.evaluate("([p, k]) => window.__studioTest.defaultLook(p, k)", [G1PACK, key])
    assert looks("AAAAAA") == looks("AAAAAA") != looks("BBBBBB")
    assert {looks(k) for k in ("TEST22", "K7Q2MA", "ABC123", "XYZ789", "AAAAAA", "BBBBBB")} <= {x["id"] for x in G1PACK["looks"]}
    ctx.close()


def test_composePlan_in_the_page_is_the_text_planning_py_composes(base_url, browser):
    """For the Geneva pack, the page's composePlan gives word for word what tools/planning.py compose() gives, with a topic and
    each look, and with the pack's defaults."""
    compose = tool("planning").compose
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    page.goto(base_url + G1)
    g1_started(page)
    for topic, look in (("freedom of expression online", "paper"), ("the rights of older persons", "night"), ("a topic with $& and {look} in it", "cards"), (None, None)):
        got = page.evaluate("([p, t, l]) => window.__studioTest.composePlan(p, {}, {topic: t, look: l})", [G1PACK, topic, look])
        assert got == compose(G1PACK, {}, "Kenya", topic, look), (topic, look)
    ctx.close()


def test_a_plan_is_edited_by_hand_and_by_chat_and_built(base_url, browser, fake_api):
    """Live: Edit the plan swaps it for a text box; Done makes v2 "edited by you" (a text without a # heading keeps the box open);
    the Look menu changes only the look line, as a new version by you; a change by chat then gets the brief, the plan as edited
    and the line that says the participant edited it, and its answer is v3; Build sends the head line, the brief, the latest plan
    and the file line, in that order, and the trace says so."""
    api, calls = fake_api
    compose = tool("planning").compose
    plan_of = lambda look: compose(G1PACK, {}, "Colombia", "freedom of expression online", look).split("\n\n", 1)[1]
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + f"?api={api}&course=geneva-live&planpace=1&reset=1#s=TEST22")
    g1_started(page)
    brief = g1_plan(page, "freedom of expression online")
    first = page.evaluate("([p, k]) => window.__studioTest.defaultLook(p, k)", [G1PACK, "TEST22"])
    assert "v1 · the planner" in page.text_content("#planKicker") and not page.is_visible("#planTools")
    page.locator(".approve button.ghost").last.click()
    assert page.locator(".how-card select").input_value() == first      # Another look shows the seat's own
    # the look: only its line changes, and the plan is the one planning.py composes for that look
    other = next(x["id"] for x in G1PACK["looks"] if x["id"] != first)
    page.locator(".how-card select").select_option(other)
    assert "v2 · edited by you" in page.text_content("#planKicker") and page.locator(".how-card").count() == 0
    change_how(page, "edit")
    assert page.input_value("#planEdit") == plan_of(other) and not page.is_visible("#planDoc") and page.is_visible("#planDone")
    # an edit without a heading is not accepted; with one it is v3
    page.fill("#planEdit", "just a line")
    page.click("#planDone")
    assert page.is_visible("#planEditMsg") and page.is_visible("#planEdit")
    page.fill("#planEdit", plan_of(other).replace("- No translation: English only.", "- No translation: English only.\n- No tracking of any kind."))
    page.click("#planDone")
    assert not page.is_visible("#planEdit") and "v3 · edited by you" in page.text_content("#planKicker")
    assert "No tracking of any kind." in page.inner_text("#planDoc")
    change_how(page, "edit")
    page.click("#planCancel")                                               # Cancel changes nothing
    assert "v3 · edited by you" in page.text_content("#planKicker") and page.locator(".approve button.primary:not([disabled])").count() == 1
    # a change by chat
    n = len(calls)
    change_how(page, "describe")
    page.keyboard.type("add a line chart of the records per year.")
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.getElementById('planKicker').textContent.startsWith('v4 · changed by')", timeout=15000)
    asked = calls[-1]["messages"][0]["content"]
    assert len(calls) == n + 1 and f"My prompt:\n{brief}" in asked and "No tracking of any kind." in asked
    assert "I edited this plan myself; keep my edits and change only what I ask." in asked and "Change the plan: add a line chart" in asked
    assert asked.index("No tracking") < asked.index("My prompt:") < asked.index("I edited this plan myself")
    assert "changed by" in page.text_content("#planKicker") and "A line chart of the records per year." in page.inner_text("#planDoc")
    # Build
    build_plan(page)
    built(page, 1)
    sent = calls[-1]["messages"][-1]["content"]
    latest = "## Context\nThe same dashboard, revised.\n\n## The app, screen by screen\n1. A line chart of the records per year.\n2. The table of records."
    assert sent.startswith(f"{G1HEAD}\n\nMy prompt:\n{brief}\n\nThe plan:\n{latest}\n\n(Attached: General Comments"), sent[:200] + " … " + sent[-300:]
    assert [sent.index(x) for x in (G1HEAD, "My prompt:", brief, "The plan:", latest, "(Attached:")] == sorted(sent.index(x) for x in (G1HEAD, "My prompt:", brief, "The plan:", latest, "(Attached:"))
    work = page.evaluate("JSON.parse(localStorage.getItem('ws:work:TEST22:g1:G1'))")
    assert any("Your prompt and the plan you approved (v4, changed by" in line for line in work["trace"][-1]["sent"]) and work["planning"] is None
    assert not errors, errors
    ctx.close()


def test_recorded_mode_refuses_an_edit_and_a_reload_keeps_the_plan(base_url, browser):
    """Without a model the Edit button is off (the Look menu stays: it picks the recorded app), with the note that changes are made live; a reload puts the
    latest plan back on the stage with Build and no replay; Start over and ?reset=1 clear it."""
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + G1)
    g1_started(page)
    g1_plan(page, "freedom of expression online")
    page.locator(".approve button.ghost").last.click()                       # recorded: a look needs no model (it picks the recorded app); an edit does
    assert page.locator(".how-card [data-how=edit]").is_disabled() and page.locator(".how-card select").is_enabled()
    page.locator(".how-card").evaluate("e => e.remove()")
    kicker = page.text_content("#planKicker")
    doc = page.inner_text("#planDoc")
    assert "Verbatim finder for General Comments" in doc and "about freedom of expression online" in doc
    page.reload()
    g1_started(page)
    assert page.is_visible("#planView") and page.inner_text("#planDoc") == doc and page.text_content("#planKicker") == kicker
    assert page.locator(".approve button.primary:not([disabled])").count() == 1 and page.locator(".plan-msg .step").count() == 0
    assert not page.is_visible("#promptView")
    build_plan(page)
    built(page, 1)
    assert saved_plan(page) is None   # built: the plan is not kept
    # a second plan, then ?reset=1
    page.goto(base_url + G1)
    g1_started(page)
    g1_plan(page, "the rights of older persons")
    assert saved_plan(page)["topic"] == "the rights of older persons"
    page.goto(base_url + G1)
    g1_started(page)
    assert page.is_visible("#promptView") and not page.is_visible("#planView")
    assert saved_plan(page) is None
    assert not errors, errors
    ctx.close()


def test_course_parameter_and_the_old_key(base_url, browser):
    """?course=full and ?course=geneva-full both give the two sessions; the course of the old key (ws:course='geneva',
    which used to mean the two-session path) is ignored: no parameter gives full, not the one-session course."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    for q in ("?course=full", "?course=geneva-full", "?course=nonsense"):
        page.goto(base_url + q + "&via=replay&planpace=1")
        started(page)
        assert page.locator("#sessionSwitch button").count() == 2 and not page.is_visible("#progress")
    page.goto(base_url + "?course=venice&via=replay&planpace=1")
    started(page)
    page.evaluate("localStorage.setItem('ws:course', 'geneva')")
    page.goto(base_url + "?via=replay&planpace=1")           # the new key says venice, the old one is not read
    started(page)
    assert page.locator("#sessionSwitch button").count() == 3
    page.evaluate("localStorage.removeItem('ws:course2')")
    page.goto(base_url + "?via=replay&planpace=1")           # only the old key: the two-session path
    started(page)
    assert page.locator("#sessionSwitch button").count() == 2 and page.evaluate("localStorage.getItem('ws:course2')") == "full"
    ctx.close()


# ---- Geneva: the test card, three ideas, the busy model, the question about the wall, the wall with names ----

def g1_app(browser, base_url, api, width=1440, height=900):
    """A Geneva participant with a seat: brief, plan and the first Verbatim finder built by the fake model (steps 1 to 5)."""
    ctx = browser.new_context(viewport={"width": width, "height": height})
    page = ctx.new_page()
    page.goto(base_url + f"?api={api}&course=geneva-live&planpace=1&reset=1#s=TEST22")
    g1_started(page)
    g1_plan(page)
    build_plan(page)
    built(page, 1)
    page.wait_for_function("() => document.querySelectorAll('#progressSteps li.done').length === 5", timeout=20000)
    return ctx, page


def steps_done(page):
    return page.eval_on_selector_all("#progressSteps li", "els => els.map(e => e.classList.contains('done'))")


def events_since(page, n):
    """The activity records sent from this page: the page is hidden (about:blank), so the queue goes out."""
    import time
    page.goto("about:blank")
    for _ in range(50):
        if len(EVENTS) > n:
            break
        time.sleep(0.1)
    return [e for batch in EVENTS[n:] for e in batch["events"]]


def test_the_test_card_marks_step_6_and_survives_a_reload(base_url, browser, fake_api):
    """After the first finder opens without an error a card asks for three checks; the third marks Tested, the note stays in
    the browser, and a reload brings the card back as it was left."""
    api, _ = fake_api
    n = len(EVENTS)
    ctx, page = g1_app(browser, base_url, api)
    page.wait_for_selector(".test-card")
    assert "Test your app" in page.inner_text(".test-card")
    texts = page.locator(".test-card .tline").all_inner_texts()
    assert texts == ["I searched a phrase I know and it appears word for word", "I opened the source of one result and the paragraph is the same",
                     "I pasted a copied citation and it has the symbol and the paragraph number"]
    assert "one thing i would change" in page.inner_text(".test-card").lower() and steps_done(page)[5] is False
    page.locator(".test-card .tline input").nth(0).check()
    page.locator(".test-card .tline input").nth(1).check()
    assert steps_done(page)[5] is False
    page.fill(".test-card .tnote input", "show the year of each result")
    page.locator(".test-card .tline input").nth(2).check()
    assert steps_done(page) == [True] * 6 + [False] and page.get_attribute("#progressStatus", "aria-valuenow") == "6"
    page.reload()
    g1_started(page)
    page.wait_for_selector(".test-card")
    assert page.locator(".test-card .tline input:checked").count() == 3 and page.input_value(".test-card .tnote input") == "show the year of each result"
    assert steps_done(page) == [True] * 6 + [False]
    evs = events_since(page, n)
    assert any(e["t"] == "test_done" and e["n"] == 3 for e in evs)
    assert any(e["t"] == "progress" and e["step"] == 6 and e["course"] == "geneva" for e in evs)
    assert "show the year" not in json.dumps(EVENTS[n:])
    ctx.close()


def test_three_ideas_become_cards_and_one_builds(base_url, browser, fake_api):
    """"Suggest three improvements" replaces the five lenses: one request, three of nine perspectives drawn at random (when the
    footnotes are among them, the request carries the studio's note on the field), three cards. Not this folds
    one, Edit first and My own idea fill the box, Three other ideas asks again with three other perspectives, Build this sends the
    idea's request as a change and marks Improved."""
    api, calls = fake_api
    n = len(EVENTS)
    ctx, page = g1_app(browser, base_url, api)
    chips = page.locator("#suggest button").all_inner_texts()
    assert any("Suggest three improvements" in c for c in chips) and not any(c.startswith("Suggest improvements") for c in chips)
    traced = int(page.inner_text("#traceCount") or 0)
    page.locator("#suggest button", has_text="Suggest three improvements").click()
    page.wait_for_selector(".msg.ideas .idea")
    assert page.locator(".msg.ideas .idea").count() == 3
    assert int(page.inner_text("#traceCount")) == traced + 1   # in What left this laptop, as every request (audit, 2.12.2026)
    ask = calls[-1]["messages"][-1]["content"]
    first = re.findall(r"^- (\w+): ", ask, re.M)
    assert len(first) == 3 and len(set(first)) == 3 and set(first) <= {"first_user", "trust", "premortem", "access", "hurry", "citation", "language", "judge", "footnotes"}
    assert ("(Studio note on the file: in WORKSHOP_DATA.gc every record also has `footnotes`" in ask) == ("footnotes" in first)
    assert "exactly three alternative improvements" in ask and "Do not write any code for the app" in ask and "{perspectives}" not in ask
    assert calls[-1]["fallback"] is False
    card = page.locator(".msg.ideas .idea")
    assert card.nth(0).locator(".ititle").inner_text() == f"Idea about {first[0]}" and "Add a hint about" in card.nth(0).inner_text()
    assert [b.inner_text() for b in card.nth(0).locator("button").all()] == ["Build this", "Edit first", "Not this"]
    assert steps_done(page)[6] is False
    # Not this folds a card; Edit first puts its request in the box
    card.nth(2).locator("[data-a=no]").click()
    assert "folded" in card.nth(2).get_attribute("class")
    card.nth(1).locator("[data-a=edit]").click()
    assert page.input_value("#input") == f"Add a hint about {first[1]}."
    page.fill("#input", "")
    # My own idea: the note from the test card, after "Change the app: "
    page.fill(".test-card .tnote input", "show the year of each result")
    page.click(".msg.ideas [data-a=own]")
    assert page.input_value("#input") == "Change the app: show the year of each result"
    page.fill("#input", "")
    # Three other ideas: three other perspectives, and the first set is set aside
    page.click(".msg.ideas:not(.old) [data-a=more]")
    page.wait_for_selector(".msg.ideas.old")
    page.wait_for_function("() => document.querySelectorAll('.msg.ideas:not(.old) .idea').length === 3")
    second = re.findall(r"^- (\w+): ", calls[-1]["messages"][-1]["content"], re.M)
    assert len(second) == 3 and not set(second) & set(first), (first, second)
    assert ("Studio note on the file" in calls[-1]["messages"][-1]["content"]) == ("footnotes" in second)
    # Build this: the request goes as a change to the app on the stage
    page.locator(".msg.ideas:not(.old) .idea").nth(0).locator("[data-a=build]").click()
    built(page, 2)
    sent = calls[-1]["messages"][-1]["content"]
    assert sent.startswith(f"Add a hint about {second[0]}.") and len(calls[-1]["messages"]) > 2   # the earlier app goes with it: a change, not a new app
    page.wait_for_function("() => document.querySelectorAll('#progressSteps li.done').length === 6", timeout=20000)
    assert steps_done(page) == [True] * 5 + [False, True]
    evs = events_since(page, n)
    assert any(e["t"] == "ideas_shown" and e["n"] == 3 for e in evs) and len([e for e in evs if e["t"] == "ideas_shown"]) == 2
    assert any(e["t"] == "idea_built" and e["perspective"] == second[0] for e in evs)
    assert "show the year" not in json.dumps(EVENTS[n:]) and "Add a hint" not in json.dumps(EVENTS[n:])
    ctx.close()


def test_a_busy_model_is_never_swapped_silently(base_url, browser, fake_api):
    """In Geneva a chat request says fallback:false; a busy model's own message shows with Try again and Use GLM-5.3. Use switches
    the menu and resends to that model; Try again resends to the same one. The other courses send no such field."""
    api, calls = fake_api
    n = len(EVENTS)
    ctx, page = g1_app(browser, base_url, api)
    assert page.input_value("#modelSelect") == "claude"
    page.fill("#input", "Please change the title, busy please")
    page.click("#sendBtn")
    page.wait_for_selector(".msg.err .choice")
    err = page.inner_text(".msg.err")
    assert "The model is busy right now. Try again in a minute, or use the other model." in err
    assert [b.inner_text() for b in page.locator(".msg.err .choice button").all()] == ["Try again", "Use GLM-5.3 (run in the EU)", "Continue with recorded answers"]
    assert calls[-1]["fallback"] is False and calls[-1]["model"] == "claude"
    page.click(".msg.err .choice [data-c=other]")
    built(page, 2)
    assert page.input_value("#modelSelect") == "glm-eu" and calls[-1]["model"] == "glm-eu" and calls[-1]["messages"][-1]["content"].startswith("Please change the title, busy please")
    assert page.locator(".msg.err").count() == 0 and page.locator("#log .msg.user", has_text="busy please").count() == 1   # the failed turn gave way
    page.fill("#input", "Please change the colour, busy please")
    page.click("#sendBtn")
    page.wait_for_selector(".msg.err .choice")
    page.click(".msg.err .choice [data-c=again]")
    built(page, 3)
    assert calls[-1]["model"] == "glm-eu" and "colour" in calls[-1]["messages"][-1]["content"]
    evs = events_since(page, n)
    assert [e["choice"] for e in evs if e["t"] == "model_retry"] == ["other", "again"]
    ctx.close()


def test_the_other_courses_keep_the_model_swap(base_url, browser, fake_api):
    api, calls = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + f"?api={api}&planpace=1#s=TEST22")
    started(page)
    add_file(page, "uhri")
    page.fill("#input", "Build a counter")
    page.click("#sendBtn")
    built(page, 1)
    assert "fallback" not in calls[-1]
    ctx.close()


def test_at_100_percent_the_room_is_asked_once_and_a_name_signs_the_app(base_url, browser, fake_api):
    """When the seventh step is done the first time, "Show it to the room?" opens: a bad name is refused with the server's words
    and the dialog stays; a good one goes to the server with the course; it is never offered again. Send to wall in Save & share
    asks for the name in a small card in the chat."""
    api, _ = fake_api
    n = len(EVENTS)
    ctx, page = g1_app(browser, base_url, api)
    for i in range(3):
        page.locator(".test-card .tline input").nth(i).check()
    page.fill("#input", "Add a hint about speed.")
    page.click("#sendBtn")
    built(page, 2)
    page.wait_for_selector("#wallDialog[open]")
    assert steps_done(page) == [True] * 7
    d = page.inner_text("#wallDialog")
    assert "Show it to the room?" in d and "Your app goes on the wall on the projector." in d and "film" not in d
    assert page.get_attribute("#wallName", "maxlength") == "40" and page.get_attribute("#wallName", "placeholder") == "Your name, or a name for your app"
    assert [b.inner_text() for b in page.locator("#wallDialog button").all()] == ["Send to wall", "Not now"]
    page.fill("#wallName", "Ana <b>")
    page.click("#wallSend")
    page.wait_for_selector("#wallErr:not([hidden])")
    assert "Use up to 40 letters" in page.inner_text("#wallErr") and page.is_visible("#wallDialog")
    page.fill("#wallName", "Ana M.")
    page.press("#wallName", "Enter")                  # Enter sends, as the first button of the form does
    page.wait_for_function("() => !document.getElementById('wallDialog').open")
    page.wait_for_function("() => /Sent to the wall/.test(document.getElementById('log').innerText)")
    assert page.locator(".telegram").count() == 0                     # Geneva's extras are off: no telegram
    mine = json.loads(urllib.request.urlopen(api + "/gallery?course=geneva").read())
    assert mine[0]["name"] == "Ana M." and mine[0]["course"] == "geneva" and mine[0]["title"] == "Verbatim finder with hints"
    # once only: another change does not open it again
    page.fill("#input", "Add a hint about colour.")
    page.click("#sendBtn")
    built(page, 3)
    page.wait_for_timeout(1200)
    assert not page.is_visible("#wallDialog")
    assert page.evaluate("JSON.parse(localStorage.getItem('ws:work:TEST22:g1:G1')).wallAsked") is True
    # Save & share: the name is asked in the chat, and an empty one sends it unsigned
    page.click("#keepBtn")
    page.click("#wallBtn")
    page.wait_for_selector(".signcard")
    assert page.input_value(".signcard input") == "Ana M."          # last time's, as a convenience
    page.fill(".signcard input", "")
    page.click(".signcard button[type=submit]")
    page.wait_for_function("() => document.querySelectorAll('#log .msg.note').length > 0 && (document.getElementById('log').innerText.match(/Sent to the wall/g) || []).length === 2")
    mine = json.loads(urllib.request.urlopen(api + "/gallery?course=geneva").read())
    assert mine[0]["name"] in (None, "")
    evs = events_since(page, n)
    assert any(e["t"] == "wall_dlg" and e["named"] == 1 for e in evs) and "Ana" not in json.dumps(EVENTS[n:])
    ctx.close()


def test_the_geneva_wall_shows_names_and_each_seats_newest_app(base_url, browser, fake_api):
    """?course=geneva asks the server for that course only and shows each seat's newest app, as "title · by Name · model · time";
    the seat itself is never on screen; the plain wall still shows the country."""
    api, _ = fake_api
    def post(seat, title, name=None, course="geneva"):
        html = f"<!doctype html><html><head><title>{title}</title></head><body><h1>{title}</h1></body></html>"
        body = {"seat": seat, "title": title, "model": "claude", "country": "Kenya", "html": html, "files": [], "course": course}
        if name:
            body["name"] = name
        urllib.request.urlopen(urllib.request.Request(api + "/gallery", method="POST", headers={"Content-Type": "application/json"}, data=json.dumps(body).encode())).read()
    post("SEATAA", "Old app", "Ana")
    post("SEATBB", "Unsigned app")
    post("SEATAA", "New app", "Ana")
    post("SEATCC", "Other course app", "Cy", course="full")
    expected = len({w["who"] for w in json.loads(urllib.request.urlopen(api + "/gallery?course=geneva").read())})
    ctx = browser.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    page.goto(base_url + f"wall.html?api={api}&course=geneva")
    page.wait_for_function(f"() => document.querySelectorAll('.tile').length === {expected}")
    titles = page.locator(".tile .cap b").all_text_contents()
    assert "New app" in titles and "Unsigned app" in titles and "Old app" not in titles and "Other course app" not in titles, titles
    cap = page.locator(".tile", has_text="New app").locator(".cap")
    assert re.fullmatch(r"by Ana · Claude Sonnet 5\.5 · \d\d:\d\d", cap.locator("span").first.text_content()), cap.text_content()
    assert " · " in page.locator(".tile", has_text="Unsigned app").locator(".cap span").first.text_content()
    assert "by " not in page.locator(".tile", has_text="Unsigned app").locator(".cap span").first.text_content()
    assert "SEATAA" not in page.inner_text("body") and "Kenya" not in page.inner_text("#tiles")
    page.locator(".tile", has_text="New app").click()
    page.wait_for_url("**/gallery/view.html?wall=*")
    page.wait_for_selector(".bar b")
    assert "New app" in page.inner_text(".bar") and "by Ana" in page.inner_text(".bar")
    page.goto(base_url + f"wall.html?api={api}")
    page.wait_for_function("() => document.querySelectorAll('.tile').length >= 4")   # this test's four; other tests may add more
    assert "KENYA" in page.locator(".tile", has_text="Old app").locator(".cap span").first.inner_text().upper()
    ctx.close()


# ---- Geneva's backup plan: recorded mode for the whole session ----

RDIR = SITE / "replay/claude"
LOOK_IDS = [l["id"] for l in G1PACK["looks"]]
LIVE_G1 = lambda api, extra="": f"?api={api}&course=geneva-live&planpace=1&reset=1{extra}#s=TEST22"
BADGE = "#routeBadge"


def rec_html(name):
    """The app in a recording: what the studio takes from its first ```html block."""
    return re.search(r"```html\n(.*?</html>)\s*```", (RDIR / name).read_text(), re.S).group(1).strip()


def saved_versions(page, seat="guest"):
    return json.loads(page.evaluate(f"localStorage.getItem('ws:work:{seat}:g1:G1')"))["versions"]


def recordings_ready(page):
    page.wait_for_selector("body[data-recorded=ready]", state="attached", timeout=60000)


def recorded_first_app(page, topic="the rights of the child"):
    g1_started(page)
    g1_plan(page, topic)
    build_plan(page)
    built(page, 1)
    page.wait_for_function("() => document.querySelectorAll('#progressSteps li.done').length === 5", timeout=20000)


def test_geneva_model_failed_box_offers_the_recorded_app(base_url, browser, fake_api):
    """In Geneva a model_failed box has a third button, Continue with recorded answers: the badge says Recorded answers, the
    failed turn gives way, and Build plays the recorded app of the plan's look (here Night desk), with the note that says what
    recorded mode builds. The version remembers its look."""
    api, calls = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + LIVE_G1(api))
    g1_started(page)
    g1_plan(page, "freedom of expression")
    pick_look(page, "night")
    FAIL["model_failed"] = True
    try:
        build_plan(page)
        page.wait_for_selector(".msg.err .choice")
        assert [b.inner_text() for b in page.locator(".msg.err .choice button").all()] == ["Try again", "Use GLM-5.3 (run in the EU)", "Continue with recorded answers"]
        assert page.inner_text(BADGE) == "Live model"
        page.click(".msg.err .choice [data-c=recorded]")
        built(page, 1)
    finally:
        FAIL["model_failed"] = False
    assert page.inner_text(BADGE) == "Recorded answers" and page.locator(".msg.err").count() == 0
    log = page.inner_text("#log")
    assert "Recorded mode builds the app recorded beforehand from the recommended answers (its example searches are about the rights of the child). Changes to the plan need a live model." in log
    v = saved_versions(page, "TEST22")
    assert len(v) == 1 and v[0]["look"] == "night" and v[0]["recorded"] and v[0]["html"] == rec_html("g1-verbatim.night.md")
    page.wait_for_selector(".test-card")   # the first finder brings the test card, recorded or not
    ctx.close()


def test_geneva_recorded_mode_from_the_server(base_url, browser, fake_api):
    """The facilitator's mode on the server (503 recorded_mode) gives the box one button, and the badge toggle keeps the work."""
    api, calls = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + LIVE_G1(api))
    g1_started(page)
    g1_plan(page)
    HEALTH.update(mode="recorded", accepting=False)
    try:
        build_plan(page)
        page.wait_for_selector(".msg.err")
        assert "The facilitator has switched the studio to recorded answers." in page.inner_text(".msg.err")
        assert [b.inner_text() for b in page.locator(".msg.err button").all()] == ["Continue with recorded answers"]
        page.click(".msg.err [data-c=recorded]")
        built(page, 1)
    finally:
        HEALTH.update(mode="live", accepting=True)
    assert page.inner_text(BADGE) == "Recorded answers"
    v = saved_versions(page, "TEST22")[0]
    assert v["html"] == rec_html(f"g1-verbatim.{v['look']}.md")
    ctx.close()


def test_geneva_follows_the_facilitators_switch_and_the_server(base_url, browser, fake_api):
    """While on the server route the page polls /health (?healthpoll=1 here). Mode recorded, or a pause, switches it to recorded
    answers with a note naming the reason; when the server is live again a note offers Back to the live model and nothing
    switches back by itself. Two failed polls in a row offer Continue with recorded answers and switch nothing."""
    api, calls = fake_api
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + LIVE_G1(api, "&healthpoll=1"))
    g1_started(page)
    assert page.inner_text(BADGE) == "Live model"
    note = lambda: page.locator("#log .msg.note").all_inner_texts()
    try:
        HEALTH.update(mode="recorded", accepting=False)
        page.wait_for_function("() => document.getElementById('routeBadge').textContent === 'Recorded answers'", timeout=15000)
        assert any("The facilitator has switched the studio to recorded answers" in n for n in note())
        assert page.locator("#log .msg.note button", has_text="Back to the live model").count() == 0
        HEALTH.update(mode="live", accepting=True)
        page.wait_for_selector("#log .msg.note button:has-text('Back to the live model')", timeout=15000)
        assert page.inner_text(BADGE) == "Recorded answers"          # no automatic switch back
        page.wait_for_timeout(2500)
        assert page.inner_text(BADGE) == "Recorded answers" and page.locator("#log .msg.note button", has_text="Back to the live model").count() == 1
        page.click("#log .msg.note button:has-text('Back to the live model')")
        page.wait_for_function("() => document.getElementById('routeBadge').textContent === 'Live model'", timeout=15000)
        # a pause names itself
        HEALTH.update(mode="live", accepting=False)
        page.wait_for_function("() => document.getElementById('routeBadge').textContent === 'Recorded answers'", timeout=15000)
        assert any("paused by the facilitator" in n for n in note())
    finally:
        HEALTH.update(mode="live", accepting=True)
    page.wait_for_selector("#log .msg.note button:has-text('Back to the live model')", timeout=15000)
    # the server goes away: two failed polls, a note with a button, no switch of its own
    page.click("#log .msg.note button:has-text('Back to the live model')")
    page.wait_for_function("() => document.getElementById('routeBadge').textContent === 'Live model'", timeout=15000)
    page.route("**/studio-api/health", lambda r: r.abort())
    page.wait_for_selector("#log .msg.note button:has-text('Continue with recorded answers')", timeout=20000)
    assert page.inner_text(BADGE) == "Live model"
    page.click("#log .msg.note button:has-text('Continue with recorded answers')")
    assert page.inner_text(BADGE) == "Recorded answers"
    ctx.close()


def test_geneva_badge_switches_to_recorded_answers_and_back(base_url, browser, fake_api):
    """The route badge is a button: on the live route its popover explains recorded answers and offers the switch, which keeps
    the versions; in recorded mode it offers Back to the live model (the seat is still there)."""
    api, calls = fake_api
    ctx, page = g1_app(browser, base_url, api)
    assert page.get_attribute(BADGE, "role") == "button" and page.inner_text(BADGE) == "Live model"
    page.click(BADGE)
    pop = page.locator("#routePop")
    assert "Your requests go to the model you chose." in pop.inner_text() and "Nothing is sent" not in pop.inner_text()   # audit, 2.12.2026
    assert [b.inner_text() for b in pop.locator("button").all()] == ["Switch to recorded answers"]
    pop.locator("button").click()
    assert page.inner_text(BADGE) == "Recorded answers" and page.locator("#routePop").count() == 0
    assert page.locator("#versions [data-v]").count() == 1 and page.locator(".test-card").count() == 1   # the work stays
    assert page.locator("#wallBtn").is_disabled()
    page.click(BADGE)
    assert [b.inner_text() for b in page.locator("#routePop button").all()] == ["Back to the live model"]
    page.keyboard.press("Escape")
    assert page.locator("#routePop").count() == 0
    page.click(BADGE)
    page.click("#routePop button")
    page.wait_for_function("() => document.getElementById('routeBadge').textContent === 'Live model'", timeout=15000)
    assert "7.5" in page.inner_text("#budget") or page.is_visible("#budget")
    assert not page.locator("#wallBtn").is_disabled()
    ctx.close()


def test_geneva_recorded_mode_covers_the_whole_session(base_url, browser):
    """From the start in recorded mode: data, prompt, plan, the recorded app for the plan's look (with its note), the test card,
    Suggest three improvements (three recorded cards), Build this (a recorded change to that app, v2): all seven steps are
    done, no wall question, Send to wall is off; ideas that need a live model say so and the cards stay."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + G1)
    recorded_first_app(page)
    assert page.inner_text(BADGE) == "Recorded answers"
    assert "Recorded mode builds the app recorded beforehand from the recommended answers" in page.inner_text("#log")
    v1 = saved_versions(page)[0]
    assert v1["look"] in LOOK_IDS and v1["html"] == rec_html(f"g1-verbatim.{v1['look']}.md") and v1["label"].endswith("(recorded)")
    page.wait_for_selector(".test-card")
    for i in range(3):
        page.locator(".test-card .tline input").nth(i).check()
    assert steps_done(page)[5] is True
    page.locator("#suggest button", has_text="Suggest three improvements").click()
    page.wait_for_selector(".msg.ideas .idea")
    ideas = json.loads(re.search(r"```json\n(.*?)\n```", (RDIR / "g1-improve.md").read_text(), re.S).group(1))["ideas"]
    assert page.locator(".msg.ideas .idea").count() == 3
    assert page.locator(".msg.ideas .idea .ititle").all_inner_texts() == [x["title"] for x in ideas]
    assert [t.lower() for t in page.locator(".msg.ideas .ipersp").all_inner_texts()] == ["a first-time user", "can i trust the results?", "a careful drafter"]
    # what needs a live model says so, and the cards stay
    for act, words in (("edit", "needs a live model"), ("own", "needs a live model"), ("more", "needs a live model")):
        page.locator(f".msg.ideas:not(.old) [data-a={act}]").first.click()
        assert words in page.locator("#log .msg.note").last.inner_text()
    assert page.locator(".msg.ideas:not(.old) .idea").count() == 3 and page.locator(".msg.ideas.old").count() == 0
    page.locator(".msg.ideas .idea").nth(1).locator("[data-a=build]").click()
    built(page, 2)
    page.wait_for_function("() => document.querySelectorAll('#progressSteps li.done').length === 7", timeout=30000)
    v2 = saved_versions(page)[1]
    assert v2["parent"] == 1 and v2["look"] == v1["look"] and v2["html"] != v1["html"] and "data checks" in v2["html"].lower() and v2["recorded"]
    page.wait_for_timeout(1500)
    assert page.locator("#wallDialog[open]").count() == 0
    assert page.locator("#wallBtn").is_disabled() and "in recorded mode your app stays here" in page.locator("#wallBtn").inner_text()
    assert not errors, errors
    ctx.close()


def test_geneva_recorded_mode_needs_no_network_once_preloaded(base_url, browser):
    """After boot the recordings, the planning pack and the data are in memory: with every request aborted the page still builds
    the recorded app, shows the recorded ideas and builds a recorded improvement."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + G1)
    g1_started(page)
    recordings_ready(page)
    blocked = []
    page.route("**/*", lambda r: (blocked.append(r.request.url), r.abort()))
    g1_plan(page, "the rights of the child")
    build_plan(page)
    built(page, 1)
    page.locator("#suggest button", has_text="Suggest three improvements").click()
    page.wait_for_selector(".msg.ideas .idea")
    page.locator(".msg.ideas .idea").nth(0).locator("[data-a=build]").click()
    built(page, 2)
    v = saved_versions(page)
    assert len(v) == 2 and v[1]["html"] != v[0]["html"]
    assert not [u for u in blocked if "replay/" in u or "data/planning" in u or "data/gc" in u or "shelf" in u], blocked
    ctx.close()


def test_geneva_kit_holds_the_five_recorded_apps(base_url, browser, tmp_path):
    """The Geneva kit lists the participant's own app and then the five recorded apps (titled by look); each opens on the kit's
    data with no network."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
    page = ctx.new_page()
    page.goto(base_url + G1)
    recorded_first_app(page)
    page.click("#takeHomeBtn")
    with page.expect_download(timeout=60000) as dl:
        page.click("#kitBtn")
    kit = tmp_path / dl.value.suggested_filename
    dl.value.save_as(kit)
    p = ctx.new_page()
    net = []
    p.on("request", lambda r: net.append(r.url) if r.url.startswith("http") else None)
    p.goto(kit.as_uri())
    assert p.locator("[data-app]").count() == 6
    rows = p.locator("#apps .row span").all_inner_texts()
    for label in (l["label"] for l in G1PACK["looks"]):
        assert any(r.startswith(f"Recorded app: {label}") and "recorded beforehand with Claude Sonnet 5.5" in r for r in rows), (label, rows)
    p.click("[data-app='3']")
    p.frame_locator(".stage iframe").locator("h1").first.wait_for(timeout=20000)
    assert "Verbatim finder" in p.frame_locator(".stage iframe").locator("h1").first.inner_text()
    assert not net, net
    ctx.close()


def answer_again(page, choose):
    """Answer the question cards of "Change my answers" one by one (option `choose[i]`, 0-based)."""
    for k in choose:
        card = page.locator(".msg.ask:not(.answered)")
        card.wait_for(timeout=20000)
        card.locator(".ask-opt").nth(k).click()


def test_a_done_step_on_the_bar_takes_you_back(base_url, browser):
    """Recorded mode, after the first app: Data opens the file; Plan read brings back the plan the app was built from, with
    Change my answers (the answer given before is marked); new answers make the planner's next version, and building it is a
    new app beside the first one. Prompt brings the prompt card back on the stage with what was sent (a paragraph switched
    off stays off) and leaves the message box alone; Cancel puts it away; after a reload the way back still works."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + G1)
    g1_started(page)
    page.locator(".brief-block").nth(3).locator("input[type=checkbox]").uncheck()   # "done" switched off
    g1_plan(page, "the rights of older persons")
    build_plan(page)
    built(page, 1)
    page.wait_for_function("() => document.querySelectorAll('#progressSteps li.done').length === 5", timeout=20000)
    assert page.locator("#progressSteps [data-go]").count() == 5 and page.locator("#progressSteps li.current [data-go]").count() == 0
    # Data
    page.click("#progressSteps [data-go='1']")
    page.wait_for_selector("#drawer .json-view", timeout=20000)
    page.keyboard.press("Escape")
    # Plan read: the plan comes back, live again
    page.click("#progressSteps [data-go='3']")
    page.wait_for_function("() => !document.getElementById('planView').hidden && /v1/.test(document.getElementById('planKicker').textContent)", timeout=20000)
    assert page.locator(".approve button.primary:not([disabled])").count() == 1
    change_how(page, "answers")                                                # Change something → Change my answers
    page.wait_for_selector(".msg.ask:not(.answered) .rec.mine", timeout=20000)
    assert "Words and phrases" in page.locator(".msg.ask:not(.answered) .ask-opt:has(.rec.mine)").inner_text()
    answer_again(page, (0, 0, 0))                                              # Exact phrase instead of Words and phrases
    page.wait_for_function("() => /v2 · the planner/.test(document.getElementById('planKicker').textContent)", timeout=20000)
    assert page.locator(".approve button.primary:not([disabled])").count() == 1
    build_plan(page)
    built(page, 2)
    work = page.evaluate("JSON.parse(localStorage.getItem('ws:work:guest:g1:G1'))")
    assert [v["parent"] for v in work["versions"]] == [None, None]             # a new app, not a change of the first
    assert work["versions"][1]["planning"]["answers"]["q1"] == 0 and work["planning"] is None
    # Prompt: the card again, with what was sent; Cancel
    page.fill("#input", "half a thought")
    page.click("#progressSteps [data-go='2']")
    page.wait_for_selector("#promptView:not([hidden])", timeout=20000)
    assert page.input_value("#briefTopic") == "the rights of older persons"
    assert page.input_value("#input") == "half a thought"                    # the box is left alone
    page.click("#promptHide")                                                 # a new prompt put away: nothing waits in the bar
    assert not page.is_visible("#promptView") and not page.is_visible("#promptBar") and page.input_value("#input") == "half a thought"
    # after a reload: the card is made again from what was kept, the switched-off paragraph still off
    page.reload()
    g1_started(page)
    page.click("#progressSteps [data-go='2']")
    page.wait_for_selector("#promptView:not([hidden])", timeout=20000)
    assert page.input_value("#briefTopic") == "the rights of older persons"
    assert page.locator(".brief-block").nth(3).evaluate("e => e.classList.contains('off')")
    page.fill("#briefTopic", "the right to health")
    send_prompt(page)
    plan_through(page)
    assert "about the right to health" in page.inner_text("#planDoc") and not page.is_visible("#promptView")
    assert not errors, errors
    ctx.close()


def test_a_skipped_step_can_be_undone(base_url, browser):
    """A skipped step on the bar is a button too: it is no longer skipped, and doing it marks it done (✓, not –)."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base_url + G1)
    page.wait_for_selector("#dataNext", timeout=20000)
    page.click("#progressSteps .pskip")
    page.wait_for_selector("#progressSteps li.skipped [data-go='1']", timeout=20000)
    assert page.get_attribute("#progressSteps [data-go='1']", "title").startswith("Skipped")
    page.click("#progressSteps [data-go='1']")
    page.wait_for_selector("#drawer .json-view", timeout=20000)
    first = page.locator("#progressSteps li").first
    assert "done" in first.get_attribute("class") and "skipped" not in first.get_attribute("class")
    assert first.locator(".pn").inner_text() == "✓"
    ctx.close()


def test_ihrl_is_genevas_exercise_under_its_own_name(base_url, browser, fake_api):
    """?course=ihrl (Poznań, 7.12.2026): Geneva's exercise (the data first, the prompt card, the same file) for Łukasz's
    students, under a course of its own: the header names their course, no Geneva switch or slides, its own room and
    wall, and the model's note says a university class, not the Geneva workshop."""
    api, calls = fake_api
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    page.goto(base_url + f"?api={api}&course=ihrl&planpace=1&reset=1#s=TEST22")
    g1_started(page)
    assert page.get_attribute("body", "data-course") == "ihrl"
    assert "Międzynarodowa ochrona praw człowieka w świecie cyfrowym" in page.text_content("#event")
    assert page.is_visible(".brief-card") and not page.is_visible("#genevaBtn") and not page.is_visible("#slidesLink")
    n = len(calls)
    page.fill("#input", "Hi, how are you? What can you do for me here, and where do I start?")
    page.click("#sendBtn")
    page.wait_for_function("() => /I'm well, thank you/.test(document.getElementById('log').textContent) && document.getElementById('building').hidden", timeout=20000)
    asked = calls[-1]["messages"][-1]["content"]
    assert len(calls) == n + 1 and calls[-1].get("datasets") == ["gc"]
    assert "(Studio note: University class. The participant has one file" in asked and "Geneva" not in asked
    assert page.evaluate("() => Object.keys(localStorage).some((k) => k.startsWith('ws:work:') && k.includes(':ihrl:'))")
    ctx.close()


def test_geneva_footnotes_reach_the_model_only_when_asked(base_url, browser, fake_api):
    """3.12.2026: gc.json has each paragraph's footnotes, but the model's description of the file does not name them, so apps
    are built as before; a message about footnotes (or one that quotes a [[fn:n]] mark) carries the studio's note on the
    field, and any other message does not."""
    api, calls = fake_api
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    page.goto(base_url + f"?api={api}&course=geneva-live&planpace=1&reset=1#s=TEST22")
    g1_started(page)
    n = len(calls)
    page.fill("#input", "Hi, how are you? What does [[fn:12]] mean in a paragraph, and where is its footnote?")
    page.click("#sendBtn")
    page.wait_for_function("() => /I'm well, thank you/.test(document.getElementById('log').textContent) && document.getElementById('building').hidden", timeout=20000)
    asked = calls[-1]["messages"][-1]["content"]
    assert len(calls) == n + 1 and asked.startswith("Hi, how are you? What does [[fn:12]] mean in a paragraph, and where is its footnote?")
    assert "(Studio note on the file: in WORKSHOP_DATA.gc every record also has `footnotes`" in asked and "never write a text for it" in asked
    assert calls[-1].get("datasets") == ["gc"]
    ctx.close()


def test_geneva_box_is_a_chat_before_the_first_app(base_url, browser, fake_api):
    """Live: a question in the message box before the prompt is sent goes to the model as a chat, with the studio's note
    that there is no app yet (an app comes only from the prompt and its plan); the answer is shown, no planning starts and
    the prompt card stays on the stage. In recorded mode the same question gets a note that points to the prompt."""
    api, calls = fake_api
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + f"?api={api}&course=geneva-live&planpace=1&reset=1#s=TEST22")
    g1_started(page)
    assert "Ask me anything" in page.get_attribute("#input", "placeholder")
    n = len(calls)
    page.fill("#input", "Hi, how are you? What can you do for me here, and where do I start?")
    page.click("#sendBtn")
    page.wait_for_function("() => /I'm well, thank you/.test(document.getElementById('log').textContent) && document.getElementById('building').hidden", timeout=20000)
    asked = calls[-1]["messages"][-1]["content"]
    assert len(calls) == n + 1 and calls[-1]["purpose"] == "build"
    assert asked.startswith("Hi, how are you?") and "(Studio note: Geneva workshop." in asked and "There is no app yet" in asked and "write no app and no code" in asked
    assert "Never tell them to drag or attach a file" in asked and "The paragraphs stay in English" in asked
    assert "You are Claude Sonnet 5.5, by Anthropic, made in USA" in asked and "Their next step: look inside the file." in asked
    assert calls[-1].get("datasets") == ["gc"] and "Reference shelf excerpts" not in asked   # only Geneva's file; no shelf in a chat
    assert "Studio note on the file" not in asked                       # no word of footnotes: the model is not told of them
    page.click("#takeHomeBtn")                                           # What left this laptop: this course's file, not another's
    page.click("#aboutTraceBtn")
    trace = page.inner_text("#drawerBody")
    assert "7,304" in trace and "General Comments" in trace and "Kenya" not in trace and "Council votes" not in trace
    page.click("#drawerClose")
    assert page.locator(".plan-msg, .msg.ask").count() == 0 and page.is_visible("#promptView")
    assert page.locator("#versions [data-v]").count() == 0
    g1_plan(page, "freedom of expression online")
    page.fill("#input", "And how are you now?")                          # a chat while the plan waits: the plan stays on the stage
    page.click("#sendBtn")
    page.wait_for_function("() => document.querySelectorAll('#log .msg.assistant').length >= 2 && document.getElementById('building').hidden", timeout=20000)
    assert "Their plan is on the right" in calls[-1]["messages"][-1]["content"] and page.is_visible("#planView")
    page.fill("#input", "Change the plan: add a line chart of the records per year.")   # a change typed as to a chatbot changes the plan
    page.click("#sendBtn")
    page.wait_for_function("() => document.getElementById('planKicker').textContent.startsWith('v2 · changed by')", timeout=15000)
    assert "Change the plan: add a line chart" in calls[-1]["messages"][0]["content"]
    assert not errors, errors
    page.goto(base_url + G1)                                             # recorded mode: no model to chat with
    g1_started(page)
    page.fill("#input", "Hi, how are you? What can you do for me here, and where do I start?")
    page.click("#sendBtn")
    assert "To start the plan, press Write your prompt" in page.locator(".msg.note").last.inner_text()
    assert page.locator(".plan-msg, .msg.ask").count() == 0 and page.is_visible("#promptView")
    ctx.close()


def test_the_prompt_opens_on_request_hides_and_keeps_its_draft(base_url, browser):
    """The prompt opens only when asked for (Write your prompt, or Next on the bar); Hide puts it away and the line above the
    message box opens it again as it was left; a draft not sent yet survives a reload and waits in that line."""
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + G1)
    page.wait_for_selector("#dataLook", timeout=20000)
    page.click("#dataLook")
    page.wait_for_selector("#drawer .json-view", timeout=20000)
    page.click("#drawerClose")
    assert not page.is_visible("#promptView") and page.inner_text("#progressNext") == "Next: write your prompt and send it"
    page.click("#progressNext")                                               # Next on the bar opens it
    page.wait_for_selector("#promptView:not([hidden])", timeout=20000)
    page.fill("#briefTopic", "detention")
    page.click("#promptHide")
    assert not page.is_visible("#promptView") and "not sent yet" in page.inner_text("#promptBar")
    page.click("#promptOpen")
    assert page.is_visible("#promptView") and page.input_value("#briefTopic") == "detention"
    page.wait_for_timeout(500)                                                # the draft is written a moment after typing
    page.reload()
    page.wait_for_selector("#promptBar:not([hidden])", timeout=20000)
    assert not page.is_visible("#promptView")
    page.click("#promptOpen")
    page.wait_for_selector("#promptView:not([hidden])", timeout=20000)
    assert page.input_value("#briefTopic") == "detention"
    send_prompt(page)                                                 # sent: the draft is gone
    plan_through(page)
    page.reload()
    page.wait_for_function("() => !document.getElementById('planView').hidden", timeout=20000)
    assert not page.is_visible("#promptBar") and not page.is_visible("#promptView")
    assert not errors, errors
    ctx.close()


def test_geneva_a_request_for_a_tool_in_the_box_is_offered_as_the_prompt(base_url, browser, fake_api):
    """Live, before any prompt: a request for a tool typed in the box (no card labels) is not sent at once; one card asks
    whether it is the prompt. Just ask the model sends it as a chat (with the Geneva note); Use it as my prompt starts the
    planner with that text and the file."""
    api, calls = fake_api
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + f"?api={api}&course=geneva-live&planpace=1&reset=1#s=TEST22")
    g1_started(page)
    ask = "How are you? Build me a tool that finds every paragraph on solitary confinement, with citations I can paste."
    n = len(calls)
    page.fill("#input", ask)
    page.press("#input", "Enter")
    page.wait_for_selector(".msg.as-prompt")
    assert len(calls) == n and page.input_value("#input") == ask             # nothing sent yet
    page.click(".msg.as-prompt [data-a=ask]")
    page.wait_for_function("() => /I'm well, thank you/.test(document.getElementById('log').textContent) && document.getElementById('building').hidden", timeout=20000)
    assert len(calls) == n + 1 and "(Studio note: Geneva workshop." in calls[-1]["messages"][-1]["content"] and page.locator(".msg.as-prompt").count() == 0
    page.fill("#input", ask)
    page.press("#input", "Enter")
    page.click(".msg.as-prompt [data-a=prompt]")
    page.wait_for_selector(".msg.ask:not(.answered)", timeout=30000)
    first = page.locator(".msg.user").last
    assert ask in first.inner_text() and "General Comments" in first.inner_text() and page.input_value("#input") == ""
    assert not errors, errors
    ctx.close()


def test_geneva_a_reload_while_the_planner_works_puts_the_prompt_back(base_url, browser):
    """A reload while the recorded planner works: the prompt that was sent goes back in the message box, marked, with the
    file; the Prompt step is open again and a note says why; Send starts the planner again, with the field."""
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    page.goto(base_url + G1.replace("planpace=1", "planpace=60"))
    g1_started(page)
    page.fill("#briefTopic", "climate change")
    sent = page.evaluate("window.__studioTest.brief()")
    send_prompt(page)
    page.wait_for_selector(".plan-msg", timeout=20000)
    page.reload()
    page.wait_for_function("() => /The planning stopped when the page was reloaded/.test(document.getElementById('log').textContent)", timeout=20000)
    assert page.input_value("#input") == sent and page.is_visible("#promptChip") and "General Comments" in page.inner_text("#attach")
    assert not page.is_visible("#promptBar")
    assert not page.locator("#progressSteps li").nth(1).evaluate("e => e.classList.contains('done')")
    page.goto(base_url + G1.replace("&reset=1", ""))                      # the default pace for the rest
    page.wait_for_function("() => /The planning stopped/.test(document.getElementById('log').textContent)", timeout=20000)
    page.click("#sendBtn")
    plan_through(page)
    assert "about climate change" in page.inner_text("#planDoc")
    page.reload()                                                          # the plan exists: nothing comes back in the box
    page.wait_for_function("() => !document.getElementById('planView').hidden", timeout=20000)
    assert page.input_value("#input") == "" and page.locator(".msg.note", has_text="The planning stopped").count() == 0
    ctx.close()


def test_geneva_the_prompt_card_and_the_keyboard(base_url, browser):
    """Opening the prompt puts the keyboard in its first field; Cmd/Ctrl+Enter puts it in the message box; Escape hides it
    (the line opens it again). About shows What left this laptop before any app; Save & share offers a new conversation
    (About, at its first of two steps)."""
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    page.goto(base_url + G1)
    g1_started(page)
    assert page.evaluate("document.activeElement.id") == "briefTopic"
    assert page.get_attribute("#promptUse", "title") == "Cmd/Ctrl+Enter" and page.is_visible(".kbd-hint")
    page.keyboard.press("Escape")
    assert not page.is_visible("#promptView") and page.is_visible("#promptBar")
    page.click("#promptOpen")
    page.keyboard.press("Control+Enter")
    assert page.input_value("#input") == page.evaluate("window.__studioTest.brief()") and page.is_visible("#promptChip")
    page.click("#takeHomeBtn")
    page.click("#aboutTraceBtn")
    assert page.inner_text("#drawerTitle") == "What left this laptop"
    page.click("#drawerClose")
    page.fill("#input", "")
    page.locator("#input").dispatch_event("input")
    recorded_first_app(page)
    page.click("#keepBtn")
    page.click("#newConvBtn")
    assert page.is_visible("#startOverAsk") and page.locator("#versions [data-v]").count() == 1   # it asks first
    ctx.close()


def test_geneva_a_telegram_when_the_app_reaches_the_wall(base_url, browser, fake_api):
    """With Geneva's extras on, an app sent to the wall brings a telegram: its tape spells the words in Morse, letter over code,
    then YOUR APP IS ON THE WALL STOP, the ITU fact and its source; × closes it."""
    api, _ = fake_api
    ctx, page = eggs_page(browser, base_url, on=True, url=f"?api={api}&course=geneva-live&planpace=1&reset=1#s=TEST22")
    g1_started(page)
    g1_plan(page)
    build_plan(page)
    built(page, 1)
    page.wait_for_selector(".test-card")
    for i in range(3):
        page.locator(".test-card .tline input").nth(i).check()
    page.fill("#input", "Add a hint about speed.")
    page.click("#sendBtn")
    built(page, 2)
    page.wait_for_selector("#wallDialog[open]")
    page.click("#wallSend")
    page.wait_for_selector(".telegram", timeout=8000)
    tg = page.locator(".telegram")
    assert "YOUR APP IS ON THE WALL STOP" in tg.inner_text() and "founded on 17 May 1865" in tg.inner_text()
    assert tg.locator(".mc b").all_inner_texts()[:4] == ["Y", "O", "U", "R"] and tg.locator(".mc i").first.get_attribute("data-code") == "−·−−"
    assert tg.locator("a").get_attribute("href") == "https://www.itu.int/en/history/Pages/ITUBorn1865.aspx"
    page.click(".telegram .tg-close")
    assert page.locator(".telegram").count() == 0
    ctx.close()


def test_geneva_start_retries_the_server_then_says_why_it_plays_recordings(base_url, browser, fake_api):
    """At the start Geneva tries its server three times in some five seconds: one missed check does not send anyone to the
    recordings. When all three miss, the studio says so in the chat (not only on the badge), and offers the live model again
    within seconds once the server answers."""
    api, _ = fake_api
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    missed = {"n": 0}

    def miss(times):
        def handle(route):
            if missed["n"] < times:
                missed["n"] += 1
                route.abort()
            else:
                route.continue_()
        return handle

    page.route("**/studio-api/health", miss(1))                       # one miss: still live
    page.goto(base_url + LIVE_G1(api))
    page.wait_for_function("() => document.getElementById('countryCount').textContent !== '—'", timeout=20000)
    assert page.inner_text(BADGE) == "Live model" and missed["n"] == 1
    assert page.locator(".msg.note", has_text="could not reach its server").count() == 0
    ctx.close()
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    missed["n"] = 0
    page.route("**/studio-api/health", miss(3))                       # three misses: recordings, said in the chat
    page.goto(base_url + LIVE_G1(api))
    page.wait_for_selector(".msg.note:has-text('could not reach its server')", timeout=20000)
    assert page.inner_text(BADGE) == "Recorded answers"
    page.wait_for_selector("#log .msg.note button:has-text('Back to the live model')", timeout=15000)   # the server answers again
    page.click("#log .msg.note button:has-text('Back to the live model')")
    page.wait_for_function("() => document.getElementById('routeBadge').textContent === 'Live model'", timeout=15000)
    ctx.close()


def test_geneva_the_file_comes_once_and_its_drawer_opens_at_once(base_url, browser):
    """The General Comments file is fetched once however many parts of the page need it (the data card, the recordings'
    preload, the drawer); Look inside the file opens its drawer at once, with a loading line, and says so if the file
    cannot come (no Wi-Fi)."""
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    got = []
    page.on("request", lambda r: got.append(r.url) if r.url.split("?")[0].endswith("/data/gc.json") else None)
    page.goto(base_url + G1)
    page.wait_for_function("() => document.querySelector('.data-card') && /7,304 paragraphs/.test(document.querySelector('.data-card').textContent)", timeout=30000)
    page.click("#dataLook")
    page.wait_for_selector("#drawer .json-view", timeout=20000)
    page.wait_for_timeout(1500)
    assert len(got) == 1, got
    ctx.close()
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    page.route("**/data/gc.json", lambda r: r.abort())                   # the big file does not come: the overview is enough here
    page.goto(base_url + G1)
    page.wait_for_function("() => document.querySelector('.data-card') && /7,304 paragraphs/.test(document.querySelector('.data-card').textContent)", timeout=20000)
    page.click("#dataLook")
    page.wait_for_selector("#drawer .json-view", timeout=5000)
    assert page.locator("#drawerBody pre.json-view").first.inner_text().count('"symbol"') == 3
    ctx.close()
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    page.route("**/data/gc*.json", lambda r: r.abort())                  # no Wi-Fi at all for the data
    page.goto(base_url + G1)
    page.wait_for_selector("#dataLook", timeout=20000)
    page.click("#dataLook")
    assert page.is_visible("#drawer") and page.inner_text("#drawerTitle") == "What is in the file"
    page.wait_for_selector("#drawerBody :text('could not be loaded')", timeout=15000)
    ctx.close()


def test_the_site_files_come_from_the_other_host_when_one_fails(base_url, browser):
    """A file of the site that fails on its own host comes from the other one (GitHub Pages and the studio's server; here a
    stand-in named by ?mirror=, honoured on a laptop only); a file that is not there is not looked for elsewhere."""
    ctx = browser.new_context(viewport={"width": 1366, "height": 800})
    page = ctx.new_page()
    mirrored = []
    def from_mirror(route):
        path = route.request.url.split("https://mirror.test/", 1)[1].split("?")[0]
        mirrored.append(path)
        f = SITE / path
        if f.is_file():
            route.fulfill(path=str(f), headers={"Access-Control-Allow-Origin": "*"})
        else:
            route.fulfill(status=404, body="", headers={"Access-Control-Allow-Origin": "*"})
    page.route("https://mirror.test/**", from_mirror)
    page.route(base_url + "data/gc*.json", lambda r: r.abort())          # this host fails for the data
    page.goto(base_url + G1 + "&mirror=https://mirror.test/")
    page.wait_for_function("() => document.querySelector('.data-card') && /7,304 paragraphs/.test(document.querySelector('.data-card').textContent)", timeout=20000)
    page.click("#dataLook")
    page.wait_for_selector("#drawer .json-view", timeout=10000)
    assert "data/gc-overview.json" in mirrored
    ctx.close()


def test_a_switched_off_seat_opens_its_work_on_recorded_answers(base_url, browser, fake_api):
    """After the workshop the codes are switched off, and the card's link still opens the studio: the code's saved work comes
    back, the studio plays recorded answers with a note that says why, no seat dialog asks for another code, and nothing
    goes to the model (6.12.2026, for Geneva's participants)."""
    api, calls = fake_api
    ctx, page = g1_app(browser, base_url, api)
    page.evaluate("""() => Object.keys(localStorage).filter((k) => k.includes(':TEST22:') || k.startsWith('ws:work:TEST22:'))
      .forEach((k) => localStorage.setItem(k.replace('TEST22', 'OFF222'), localStorage.getItem(k)))""")
    n = len(calls)
    page.goto(base_url + f"?api={api}&course=geneva-live&planpace=1#s=OFF222")
    page.reload()   # the address differs from the last one only by its hash
    page.wait_for_selector("#versions [data-v]", state="attached", timeout=20000)
    assert page.inner_text(BADGE) == "Recorded answers" and not page.is_visible("#seatDialog")
    assert "This seat code no longer reaches a model" in page.inner_text("#log")
    assert page.locator("#versions [data-v]").count() == 1 and len(saved_versions(page, "OFF222")) == 1
    page.wait_for_timeout(1000)
    assert len(calls) == n
    ctx.close()
