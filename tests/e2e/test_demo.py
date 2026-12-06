"""The public site alone (6.12.2026): what GitHub Pages serves, without the events' packs of the private repository.

    python3 -m pytest tests/e2e/test_demo.py -q

The demo (?course=demo) plays recorded answers without a seat or a password and never offers the server; a course the
site does not have opens the demo and says so; no course at all opens the demo without a word. Serves site/ only.
"""
import functools
import http.server
import threading
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

SITE = Path(__file__).resolve().parents[2] / "site"
HAS = sorted(p.parent.name for p in (SITE / "courses").glob("*/course.json"))


@pytest.fixture(scope="module")
def base_url():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    class Server(http.server.ThreadingHTTPServer):
        request_queue_size = 64

    with Server(("127.0.0.1", 0), functools.partial(Quiet, directory=str(SITE))) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{srv.server_address[1]}/"
        srv.shutdown()


@pytest.fixture(scope="module")
def tab():
    with sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception:
            b = p.chromium.launch(channel="chrome")
        pg = b.new_context(viewport={"width": 1440, "height": 900}).new_page()
        yield pg
        b.close()


def opened(tab, url):
    tab.goto(url)
    tab.wait_for_selector(".data-card", timeout=20000)
    tab.wait_for_function("() => /7,304 paragraphs/.test(document.querySelector('.data-card').textContent)", timeout=20000)
    return tab.locator("#log").inner_text()


def test_the_demo_plays_recorded_answers_without_asking_for_anything(base_url, tab):
    log = opened(tab, base_url + "?course=demo&reset=1")
    assert tab.inner_text("#event") == "Garage Research · a demo with recorded answers"
    assert tab.inner_text("#routeBadge") == "Recorded answers"
    assert tab.is_visible("#progress") and not tab.is_visible("#genevaBtn")
    assert "could not reach its server" not in log and "does not have the course" not in log
    assert not tab.is_visible("#aboutSlidesLink")


@pytest.mark.skipif("venice" in HAS or "full" in HAS, reason="the event packs are still in the public site")
def test_a_course_the_site_does_not_have_opens_the_demo(base_url, tab):
    tab.evaluate("localStorage.clear()")
    log = opened(tab, base_url + "?course=venice&via=replay&reset=1")   # an event's link: its pack is in the private repository
    assert tab.inner_text("#event") == "Garage Research · a demo with recorded answers"
    assert "This site does not have the course venice, so it opens the demo" in log
    tab.evaluate("localStorage.clear()")
    log = opened(tab, base_url + "?reset=1")                             # no course: the default is not here either
    assert tab.inner_text("#event") == "Garage Research · a demo with recorded answers"
    assert "does not have the course" not in log


def test_a_geneva_card_opens_the_seats_saved_apps_on_recorded_answers(base_url, tab):
    """The participants' cards of 4.12.2026 (?course=geneva#s=CODE): the public geneva keeps the event's storeId (g1), so
    what a seat saved in this browser opens again, on recorded answers, with no seat check (the seats are off)."""
    tab.goto(base_url + "config.json")                       # the site's origin, before the studio starts
    tab.evaluate("localStorage.clear()")
    app = "<!doctype html><title>Verbatim finder</title><h1>K7Q2MA's finder</h1>"
    work = {"versions": [{"n": 1, "parent": None, "user": "Build this app.", "sent": "Build this app.", "files": ["gc"], "model": "claude",
                          "label": "Claude Sonnet 5.5", "seconds": 40, "recorded": False, "promptId": "g1-verbatim", "created": 1764838800000,
                          "reply": "Built.\n\n```html\n" + app + "\n```", "summary": "Built.", "html": app, "fix": False}],
            "current": 1, "talk": [], "trace": []}
    tab.evaluate("(w) => localStorage.setItem('ws:work:K7Q2MA:g1:G1', JSON.stringify(w))", work)
    tab.goto(base_url + "?course=geneva#s=K7Q2MA")                # the app comes back, not the data card
    tab.wait_for_selector("#versions [data-v]", state="attached", timeout=20000)
    tab.wait_for_function("() => document.getElementById('routeBadge').textContent === 'Recorded answers'", timeout=20000)
    assert tab.locator("#versions [data-v]").count() == 1 and not tab.is_visible("#seatDialog")
    tab.frame_locator(".viewport > iframe:not(.back)").get_by_text("K7Q2MA's finder").wait_for(timeout=10000)
    assert tab.evaluate("() => localStorage.getItem('ws:seat')") == "K7Q2MA"
    assert tab.inner_text("#event") == "AI for Human Rights Professionals · Geneva Human Rights Hub · ITU, 4 December 2026"   # the name they had
    log = tab.locator("#log").inner_text()
    assert "does not have the course" not in log and "could not reach its server" not in log
