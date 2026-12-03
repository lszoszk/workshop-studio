#!/usr/bin/env python3
"""Load test of the live studio: the room pressing Build at once (Geneva, 3.12.2026).

Each seat sends the Geneva build request (the default plan of the Verbatim finder, tools/planning.py compose) to
/studio-api/chat at the same moment, as the studio sends it (Claude, fallback false, the course's file). Seats come
from a git-ignored file, one code per line (temporary test seats, never the participants' cards); their codes are
never printed. It reports, for each request, the status, the seconds to the first byte and to the end, the host that
answered (Anthropic, or Amazon Bedrock through OpenRouter when Anthropic was busy) and the cost.

    python3 tools/loadtest.py --seats tools/out/seats-loadtest.txt            # one build per seat, all at once
    python3 tools/loadtest.py --seats tools/out/seats-loadtest.txt --n 5 --model glm-eu

It spends real money (about $0.15-0.30 a Claude build).
"""
import argparse
import asyncio
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
API = "https://150.254.115.204/studio-api"


def build_text() -> str:
    plan = subprocess.run([sys.executable, str(ROOT / "tools" / "planning.py"), "compose", "g1-verbatim"],
                          capture_output=True, text=True, check=True).stdout
    return plan.strip() + "\n\nThe file in this conversation: WORKSHOP_DATA.gc (the General Comments, paragraph by paragraph)."


async def one(client: httpx.AsyncClient, api: str, seat: str, model: str, text: str, t_go: float) -> dict:
    body = {"seat": seat, "model": model, "purpose": "build", "fallback": False, "datasets": ["gc"],
            "messages": [{"role": "user", "content": text}]}
    out = {"status": None, "first_s": None, "total_s": None, "host": None, "model": None, "cost": None, "error": None,
           "app": None, "chars": 0}
    await asyncio.sleep(max(0.0, t_go - time.monotonic()))
    t0 = time.monotonic()
    try:
        async with client.stream("POST", api + "/chat", json=body) as r:
            out["status"] = r.status_code
            if r.status_code != 200:
                out["error"] = (await r.aread()).decode(errors="replace")[:160]
            else:
                event, text = None, []
                async for line in r.aiter_lines():
                    if out["first_s"] is None and line.strip():
                        out["first_s"] = round(time.monotonic() - t0, 1)
                    if not line.strip():
                        event = None                         # an SSE block ends
                    elif line.startswith("event:"):
                        event = line[6:].strip()
                    elif line.startswith("data:"):
                        d = json.loads(line[5:].strip())
                        if event == "usage":
                            out.update(host=d.get("host"), model=d.get("model"), cost=d.get("cost"))
                        elif event == "error":
                            out["error"] = str(d.get("error"))[:160]
                        elif event is None and isinstance(d, dict) and d.get("delta"):
                            text.append(d["delta"])
                app = "".join(text)
                # a whole app: an HTML document that reads the course's file (cut off, it has no </html>)
                out["chars"] = len(app)
                out["app"] = ("<html" in app.lower() and "</html>" in app.lower() and "WORKSHOP_DATA" in app)
    except Exception as e:   # noqa: BLE001 — a test reports every failure
        out["error"] = type(e).__name__
    out["total_s"] = round(time.monotonic() - t0, 1)
    return out


async def main_async(a) -> list[dict]:
    seats = [s.strip() for s in a.seats.read_text().split() if s.strip()][: a.n or None]
    text = build_text()
    print(f"{len(seats)} builds at once on {a.model}, request of {len(text):,} characters", flush=True)
    limits = httpx.Limits(max_connections=len(seats) + 5)
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, read=400.0), limits=limits) as client:
        t_go = time.monotonic() + 1.0
        return await asyncio.gather(*(one(client, a.api, s, a.model, text, t_go) for s in seats))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seats", type=Path, required=True, help="a git-ignored file with one test seat code per line")
    ap.add_argument("--n", type=int, default=0, help="how many (default: every seat in the file)")
    ap.add_argument("--model", default="claude")
    ap.add_argument("--api", default=API)
    ap.add_argument("--out", type=Path, help="write the results as JSON (no seat codes)")
    a = ap.parse_args()
    res = asyncio.run(main_async(a))
    ok = [r for r in res if r["status"] == 200 and not r["error"]]
    for i, r in enumerate(res, 1):
        print(f"{i:2d}  {r['status']}  first {r['first_s']} s  total {r['total_s']} s  {r['host'] or '-'}  "
              f"${(r['cost'] or 0):.3f}  app {'whole' if r['app'] else 'NOT whole' if r['app'] is False else '-'} ({r['chars']:,} chars)  {r['error'] or ''}")
    hosts = {}
    for r in ok:
        hosts[r["host"]] = hosts.get(r["host"], 0) + 1
    tot = [r["total_s"] for r in ok]
    print(f"\n{len(ok)}/{len(res)} answered, {sum(1 for r in ok if r['app'])} with a whole app; hosts {hosts}; "
          f"total cost ${sum(r['cost'] or 0 for r in res):.2f}")
    if tot:
        print(f"seconds to the end: median {statistics.median(tot):.0f}, slowest {max(tot):.0f}; "
              f"first byte median {statistics.median([r['first_s'] for r in ok if r['first_s'] is not None]):.1f}")
    if a.out:
        a.out.write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
