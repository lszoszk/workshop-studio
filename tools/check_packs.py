#!/usr/bin/env python3
"""Check the course packs of the site as served: the public site/ with the private repository's site/ laid over it.

    python3 tools/check_packs.py                               # site/ and ../workshop-studio-events/site when it is there
    python3 tools/check_packs.py site ../workshop-studio-events/site

Each site/courses/<id>/course.json must parse, have an id the studio accepts, an event title, and a course it extends
that exists (one level). The files it names (slides, preload) must exist in the merged site. No file may be in both
layers: the private one would silently replace the public one on the server. Exits 1 with the problems listed.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COURSE_ID = re.compile(r"[a-z0-9-]{1,20}")   # as studio.js COURSE_ID and the server's COURSE_SLUG


def files(layer: Path) -> set[str]:
    return {str(p.relative_to(layer)) for p in layer.rglob("*") if p.is_file() and p.name != ".DS_Store"}


def check(layers: list[Path]) -> list[str]:
    problems, seen = [], {}
    for layer in layers:
        for f in sorted(files(layer)):
            if f in seen:
                problems.append(f"{f}: in both {seen[f]} and {layer}")
            seen[f] = layer
    courses = {}
    for f in seen:
        m = re.fullmatch(r"courses/([^/]+)/course\.json", f)
        if m:
            try:
                courses[m.group(1)] = json.loads((seen[f] / f).read_text(encoding="utf-8"))
            except ValueError as e:
                problems.append(f"{f}: not JSON ({e})")
    for cid, c in sorted(courses.items()):
        if not COURSE_ID.fullmatch(cid):
            problems.append(f"courses/{cid}: the studio refuses this id")
        parent = c.get("extends")
        if parent and parent not in courses:
            problems.append(f"courses/{cid}: extends {parent}, which is not on the site")
        if parent and courses.get(parent, {}).get("extends"):
            problems.append(f"courses/{cid}: extends {parent}, which extends another (one level only)")
        merged = {**courses.get(parent, {}), **c}
        if not merged.get("event"):
            problems.append(f"courses/{cid}: no event title")
        named = ([merged["slides"]] if merged.get("slides") else []) + [u for u, _ in merged.get("preload") or []]
        for path in named:
            if path not in seen:
                problems.append(f"courses/{cid}: names {path}, which is not on the site")
    if "demo" not in courses:
        problems.append("courses/demo: missing (the studio falls back to it)")
    return problems


def main() -> None:
    args = [Path(a) for a in sys.argv[1:]]
    layers = args or [ROOT / "site"] + [p for p in [ROOT.parent / "workshop-studio-events" / "site"] if p.is_dir()]
    problems = check(layers)
    for p in problems:
        print("✗", p)
    if problems:
        sys.exit(1)
    print(f"✓ course packs in {', '.join(str(l) for l in layers)}")


if __name__ == "__main__":
    main()
