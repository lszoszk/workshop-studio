#!/usr/bin/env python3
"""Records the README's GIFs (docs/media/) from the public demo, on recorded answers: no model, no key, no seat.

    python3 tools/readme_media.py              # every clip
    python3 tools/readme_media.py plan app     # some of them

Serves site/ on a free local port, drives the demo in headless Chromium (Playwright), takes its frames from the
DevTools screencast and makes a GIF per clip with ffmpeg. A drawn cursor shows where each click goes.
The Look inside clip switches the menu on for the recording (the demo's course.json has "look": false).
Needs playwright (with its Chromium) and ffmpeg; about three minutes for all four.
"""
import asyncio
import base64
import functools
import http.server
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
OUT = ROOT / "docs" / "media"
VIEW = {"width": 1200, "height": 750}
WIDTH = 960   # the GIF's width: about what a README shows

CURSOR = r"""
(() => {
  if (window.top !== window) return;
  const add = () => {
    if (document.getElementById('__cur')) return;
    const st = document.createElement('style');
    st.textContent = `#__cur{position:fixed;left:0;top:0;width:26px;height:26px;z-index:2147483647;pointer-events:none;
      transform:translate(640px,520px);transition:transform .6s cubic-bezier(.45,0,.2,1)}
      #__cur svg{filter:drop-shadow(0 1px 2px rgba(0,0,0,.45))}
      #__cur i{position:absolute;left:-15px;top:-15px;width:30px;height:30px;border-radius:50%;background:rgba(155,35,53,.38);
      transform:scale(0);opacity:0}
      #__cur.down i{animation:__rip .45s ease-out}
      @keyframes __rip{0%{transform:scale(.2);opacity:1}100%{transform:scale(1.5);opacity:0}}`;
    const c = document.createElement('div');
    c.id = '__cur';
    c.innerHTML = '<i></i><svg width="22" height="26" viewBox="0 0 22 26"><path d="M1 1 L1 20 L6 15.5 L9.5 24 L13 22.5 L9.5 14.5 L16 14.5 Z" fill="#111" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    document.documentElement.append(st, c);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', add); else add();
})();
"""


def serve():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    class Server(http.server.ThreadingHTTPServer):
        request_queue_size = 64

    srv = Server(("127.0.0.1", 0), functools.partial(Quiet, directory=str(SITE)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"


class Tape:
    """The DevTools screencast of one page: frames as they change, with their times. A pause cuts the wait out."""

    def __init__(self, page, folder):
        self.page, self.folder, self.frames, self.on, self.cut = page, folder, [], False, 0.0

    async def start(self):
        self.cdp = await self.page.context.new_cdp_session(self.page)
        self.cdp.on("Page.screencastFrame", self._frame)
        await self.cdp.send("Page.startScreencast", {"format": "png", "everyNthFrame": 1})
        self.on = True

    def _frame(self, ev):
        asyncio.ensure_future(self.cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]}))
        if not self.on:
            return
        p = self.folder / f"f{len(self.frames):05d}.png"
        p.write_bytes(base64.b64decode(ev["data"]))
        self.frames.append((ev["metadata"]["timestamp"] - self.cut, p))

    def pause(self):
        self.on, self.paused = False, time.time()

    def resume(self):
        self.cut += time.time() - self.paused
        self.on = True

    async def stop(self, hold=2.5):
        await asyncio.sleep(0.3)
        self.on = False
        await self.cdp.send("Page.stopScreencast")
        lines = []
        for i, (t, p) in enumerate(self.frames):
            nxt = self.frames[i + 1][0] if i + 1 < len(self.frames) else t + hold
            lines += [f"file '{p}'", f"duration {max(0.001, nxt - t):.4f}"]
        lines.append(f"file '{self.frames[-1][1]}'")   # the concat demuxer drops the last duration without this
        lst = self.folder / "list.txt"
        lst.write_text("\n".join(lines) + "\n")
        return lst


def encode(lst, name, fps=10):
    OUT.mkdir(parents=True, exist_ok=True)
    gif = OUT / f"{name}.gif"
    # 10 frames a second and 128 colours keep a 30-second clip under 5 MB; the ordered dither keeps still areas still
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-vf", f"fps={fps},scale={WIDTH}:-2:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff:max_colors=128[p];"
                           "[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle", str(gif)], check=True)
    return gif


# --- moving the drawn cursor with the real one ---

async def glide(page, x, y, ms=650):
    await page.evaluate("([x, y, ms]) => { const c = document.getElementById('__cur'); if (!c) return;"
                        " c.style.transitionDuration = ms + 'ms'; c.style.transform = `translate(${x}px, ${y}px)`; }", [x, y, ms])
    await page.mouse.move(x, y, steps=8)
    await asyncio.sleep(ms / 1000 + 0.05)


async def point(page, loc, dx=0.5, dy=0.5, ms=650):
    await loc.scroll_into_view_if_needed()
    b = await loc.bounding_box()
    x, y = b["x"] + b["width"] * dx, b["y"] + b["height"] * dy
    await glide(page, x, y, ms)
    return x, y


async def click(page, loc, after=0.5, dx=0.5, dy=0.5, ms=650):
    x, y = await point(page, loc, dx, dy, ms)
    await page.evaluate("() => { const c = document.getElementById('__cur'); c.classList.remove('down'); void c.offsetWidth; c.classList.add('down'); }")
    await page.mouse.click(x, y)
    await asyncio.sleep(after)


async def smooth_scroll(page, x, y, total, steps=24, pause=0.035):
    await glide(page, x, y, 400)
    for _ in range(steps):
        await page.mouse.wheel(0, total / steps)
        await asyncio.sleep(pause)


# --- the demo ---

async def opened(ctx, base, query="", look=False):
    page = await ctx.new_page()
    if look:   # Look inside, for its clip only: the demo's course.json keeps the menu off
        async def course(route):
            resp = await route.fetch()
            data = await resp.json()
            data["look"] = True
            await route.fulfill(response=resp, body=json.dumps(data))
        await page.route("**/courses/demo/course.json*", course)
    await page.goto(base + "?course=demo&reset=1" + query)
    await page.wait_for_function("() => /7,304 paragraphs/.test((document.querySelector('.data-card') || {}).textContent || '')", timeout=30000)
    await asyncio.sleep(0.8)
    return page


async def to_questions(page, field="migrant workers", show=True):
    """From the data card to the planner's first question."""
    btn = lambda name: page.get_by_role("button", name=name, exact=True)
    await click(page, btn("Write your prompt"), after=0.9)
    f = page.locator("#promptCard input").first
    await click(page, f, after=0.2, dx=0.3)
    await page.keyboard.type(field, delay=55 if show else 0)
    await asyncio.sleep(0.6 if show else 0)
    await click(page, page.locator("#promptUse"), after=1.2 if show else 0.2)
    await click(page, page.locator("#sendBtn"), after=0.5)


async def answer(page, show=True):
    """The planner's three questions, each with its recommended answer (the one recorded mode builds)."""
    for i in range(3):
        rec = page.locator("#log .msg.ask").nth(i).locator(".ask-opt:has(.rec)")
        await rec.wait_for(timeout=60000)
        await asyncio.sleep(1.1 if show else 0.1)
        await click(page, rec, after=0.6 if show else 0.2, dx=0.3, dy=0.35)
    await page.get_by_role("button", name="Build from this plan").last.wait_for(timeout=30000)


async def clip_plan(ctx, base, tmp):
    page = await opened(ctx, base, "&planpace=5")
    tape = Tape(page, tmp)
    await tape.start()
    await asyncio.sleep(1.0)
    await to_questions(page)
    await answer(page)
    await asyncio.sleep(1.2)
    doc = page.locator("#planScroll")
    b = await doc.bounding_box()
    await smooth_scroll(page, b["x"] + b["width"] * 0.6, b["y"] + b["height"] * 0.5, 480, steps=16)
    await asyncio.sleep(1.0)
    await point(page, page.get_by_role("button", name="Build from this plan").last)
    return await tape.stop(hold=1.8)


async def built(ctx, base, look=False):
    """Off camera: the demo up to its plan, and the app built from it."""
    page = await opened(ctx, base, "&planpace=1", look=look)
    await to_questions(page, show=False)
    await answer(page, show=False)
    return page


async def clip_app(ctx, base, tmp):
    page = await built(ctx, base)
    tape = Tape(page, tmp)
    await tape.start()
    await asyncio.sleep(0.8)
    await click(page, page.get_by_role("button", name="Build from this plan").last, after=0.4)
    app = page.frame_locator(".viewport > iframe:not(.back)")
    box = app.locator("input[type=search], input[type=text]").first
    await box.wait_for(timeout=60000)
    await asyncio.sleep(2.2)
    await click(page, box, after=0.2, dx=0.25)
    await page.keyboard.type('"right to be heard" child', delay=60)
    await page.keyboard.press("Enter")
    await asyncio.sleep(1.6)
    b = await page.locator(".viewport").bounding_box()
    await smooth_scroll(page, b["x"] + b["width"] * 0.55, b["y"] + b["height"] * 0.6, 420)
    await asyncio.sleep(0.8)
    add = app.get_by_role("button", name="Add to draft").first
    if await add.count():
        await click(page, add, after=1.2)
    await click(page, page.locator("#viewCode"), after=1.8)
    cb = await page.locator("#codeView").bounding_box()
    await smooth_scroll(page, cb["x"] + cb["width"] * 0.5, cb["y"] + cb["height"] * 0.6, 900, steps=30)
    await asyncio.sleep(1.2)
    await click(page, page.locator("#viewApp"), after=1.0)
    await click(page, page.locator("#keepBtn"), after=2.4)
    await page.keyboard.press("Escape")
    return await tape.stop(hold=1.5)


async def clip_look(ctx, base, tmp):
    page = await built(ctx, base, look=True)
    await page.get_by_role("button", name="Build from this plan").last.click()
    app = page.frame_locator(".viewport > iframe:not(.back)")
    await app.locator("input").first.wait_for(timeout=60000)
    await asyncio.sleep(1.5)
    tape = Tape(page, tmp)
    await tape.start()
    await asyncio.sleep(0.8)
    await click(page, page.locator("#lookBtn"), after=1.2)
    await click(page, page.locator("#run3Btn"), after=0.5)
    await page.locator("#runVerdict .verdict").wait_for(timeout=60000)
    await asyncio.sleep(3.2)
    await click(page, page.locator("#lookBtn"), after=0.9)
    await click(page, page.locator("#traceBtn"), after=2.0)
    d = await page.locator("#drawerBody").bounding_box()
    await smooth_scroll(page, d["x"] + d["width"] * 0.5, d["y"] + d["height"] * 0.5, 600)
    await asyncio.sleep(2.5)
    return await tape.stop(hold=1.5)


async def clip_gallery(ctx, base, tmp):
    page = await ctx.new_page()
    await page.goto(base + "gallery/")
    await page.locator(".card").first.wait_for(timeout=30000)
    await asyncio.sleep(1.0)
    tape = Tape(page, tmp)
    await tape.start()
    await asyncio.sleep(1.4)
    tabs = page.locator("nav.tabs button")
    for i in (1, 2):
        if await tabs.count() > i:
            await click(page, tabs.nth(i), after=1.6)
    await click(page, tabs.nth(0), after=1.0)
    await smooth_scroll(page, 700, 500, 520)
    await asyncio.sleep(1.6)
    await point(page, page.locator(".card").nth(1), dy=0.3)
    await asyncio.sleep(0.8)
    await point(page, page.locator(".card").nth(2), dy=0.3)
    await asyncio.sleep(1.2)
    # Open the app: here in the same tab (the gallery opens a new one), without the seconds the full data takes to load
    await page.evaluate("() => document.querySelectorAll('a[target=_blank]').forEach((a) => a.removeAttribute('target'))")
    await click(page, page.get_by_role("link", name="Open the app →").first, after=0.1)
    tape.pause()
    app = page.frame_locator("#frame")
    await app.get_by_text("What has the UN said").wait_for(timeout=60000)
    await asyncio.sleep(1.0)
    tape.resume()
    await asyncio.sleep(1.6)
    await smooth_scroll(page, 700, 520, 560, steps=20)
    await asyncio.sleep(2.0)
    return await tape.stop(hold=1.5)


CLIPS = {"plan": clip_plan, "app": clip_app, "look": clip_look, "gallery": clip_gallery}


async def main(names):
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is needed")
    srv, base = serve()
    try:
        async with async_playwright() as p:
            try:
                browser = await p.chromium.launch()
            except Exception:
                browser = await p.chromium.launch(channel="chrome")
            for name in names:
                ctx = await browser.new_context(viewport=VIEW, device_scale_factor=2, color_scheme="light",
                                                reduced_motion="no-preference")
                await ctx.add_init_script("try { localStorage.setItem('ws:toured', '1'); } catch (e) {}")
                await ctx.add_init_script(CURSOR)
                with tempfile.TemporaryDirectory() as t:
                    lst = await CLIPS[name](ctx, base, Path(t))
                    gif = encode(lst, name)
                print(f"{name}: {gif.relative_to(ROOT)}, {gif.stat().st_size / 1e6:.1f} MB")
                await ctx.close()
            await browser.close()
    finally:
        srv.shutdown()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or list(CLIPS)))
