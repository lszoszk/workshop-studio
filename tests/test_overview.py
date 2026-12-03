"""site/data/gc-overview.json (tools/overview.py) must say what site/data/gc.json says: the studio's Data step shows it."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import overview  # noqa: E402


def test_the_overview_matches_the_file():
    full = json.loads((ROOT / "site/data/gc.json").read_text(encoding="utf-8"))["records"]
    ov = json.loads((ROOT / "site/data/gc-overview.json").read_text(encoding="utf-8"))
    assert {k: v for k, v in ov.items() if k != "file"} == overview.overview(full), "run python3 tools/overview.py"
    assert ov["count"] == 7304 and ov["records"] == full[:3]


def test_every_paragraph_has_its_footnotes():
    """3.12.2026: each record carries its paragraph's footnotes from the UN Human Rights Database, `[{n, text}]`, empty when
    it has none; [[fn:n]] in text marks where note n is cited."""
    full = json.loads((ROOT / "site/data/gc.json").read_text(encoding="utf-8"))["records"]
    assert all(isinstance(r["footnotes"], list) for r in full)
    noted = [r for r in full if r["footnotes"]]
    assert len(noted) == 1915 and sum(len(r["footnotes"]) for r in noted) == 3311
    assert all(set(f) == {"n", "text"} and isinstance(f["n"], int) and f["text"].strip() for r in noted for f in r["footnotes"])
    r = next(r for r in full if r["id"] == "ccpr-c-21-rev-1-add-5-0003")
    assert "[[fn:1]]" in r["text"] and r["footnotes"][0]["text"].startswith("See Official Records of the General Assembly, Thirty-ninth Session")
