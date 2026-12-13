#!/usr/bin/env python3
"""site/data/gc_refs.json: every reference to a general comment found in the treaty bodies' decisions and general
comments, with the catalogue and the text of the comments themselves. One self-contained file for the exercise
"is this corpus citable?" (IHRL class, 14 December 2026).

Reads the citation audit's extraction (no verdicts, no candidate lists: the class finds its own) and the UN-HRDB
build the audit read:
    AUDIT   ~/Desktop/inne/ihrl_citation_audit_2026-12/data/all   refs.jsonl, structure.json
    UNHRDB  ~/Desktop/generalcomments-repo/docs                    documents.json, corpus.json

    python3 tools/build_refs.py            # writes site/data/gc_refs.json and prints the counts
"""
import collections, json, os, pathlib, re
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parent.parent
AUDIT = pathlib.Path(os.environ.get("AUDIT_ALL", pathlib.Path.home() / "Desktop/inne/ihrl_citation_audit_2026-12/data/all"))
UNHRDB = pathlib.Path(os.environ.get("UNHRDB_DOCS", pathlib.Path.home() / "Desktop/generalcomments-repo/docs"))
OUT = ROOT / "site" / "data" / "gc_refs.json"

VOICE = {"committee": "committee", "parties": "parties", "individual opinion": "individual opinion"}


def clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def joined(context, after):
    """The audit keeps the words up to a little past the reference and the words after it: the two overlap."""
    a, b = context or "", after or ""
    k = next((k for k in range(min(len(a), len(b)), 0, -1) if a.endswith(b[:k])), 0)
    return clean(a + b[k:])


def main():
    structure = json.load(open(AUDIT / "structure.json"))
    docs = {d["docId"]: d for d in json.load(open(UNHRDB / "documents.json")) if d["type"] == "gc"}
    by_doc = collections.defaultdict(list)
    for p in json.load(open(UNHRDB / "corpus.json")):
        if p["docId"] in docs and p.get("n") and str(p["n"]).isdigit():
            by_doc[p["docId"]].append((int(p["n"]), p["text"]))

    comments, paragraphs = [], []
    for c in structure:
        d = docs[c["docs"][0]]
        comments.append({
            "body": c["body"], "number": c["num"], "years": c["years"],
            "title": clean(d["name"]),   # as the database names it: the number, then the subject
            "symbol": d.get("signature"), "doc_url": d.get("link"), "paragraphs": c["paras"], "articles": c["articles"],
            "joint": c["joint"],
            "replaced_by": ({"body": c["replaced_by"][0], "number": c["replaced_by"][1], "year": c["replaced_year"]}
                            if c.get("replaced_by") else None)})
        seen = set()
        for doc in c["docs"]:
            for n, text in sorted(by_doc[doc]):
                if n not in seen:   # a comment held in two documents (original and revision): the first wins
                    seen.add(n)
                    paragraphs.append({"body": c["body"], "number": c["num"], "paragraph": n, "text": text})

    records = []
    for line in open(AUDIT / "refs.jsonl"):
        r = json.loads(line)
        if r.get("status") != "checked":   # the audit set these aside (other bodies, OCR residue, lost dashes)
            continue
        records.append({
            "id": f"r{len(records) + 1:05d}",
            "citing_document": r["signature"], "citing_title": r["doc_title"], "citing_body": r["citing_body"],
            "citing_type": "decision" if r["doc_type"] == "jur" else "general comment",
            "citing_year": r["doc_year"], "communication_year": r.get("comm_year"),
            "citing_paragraph": None if r.get("para") is None else str(r["para"]),
            "section": " > ".join(r["section"]) if isinstance(r.get("section"), list) else r.get("section"),
            "voice": VOICE.get(r.get("voice"), "unknown"),
            "where": "footnote" if r.get("where") == "footnote" else "text", "footnote": r.get("fn"),
            "doc_url": r.get("link"),
            "cited_body": r["body"], "cited_number": r["num"], "cited_year": r.get("year"),
            "cited_paragraphs": r.get("paras") or [],
            "quote": clean(r.get("quote")) or None,
            "context": joined(r.get("context"), r.get("after")),
        })

    pack = {
        "dataset": "gc_refs",
        "title": "References to general comments in the treaty bodies' decisions and general comments",
        "source": "UN Human Rights Database (lszoszk.github.io/generalcomments), from OHCHR documents; references "
                  "extracted by a parser, not read by hand",
        "source_url": "https://lszoszk.github.io/generalcomments/",
        "built": date.today().isoformat(),
        "count": len(records),
        "records": records,
        "comments": comments,
        "paragraphs": paragraphs,
    }
    OUT.write_text(json.dumps(pack, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {len(records)} references, {len(comments)} comments, {len(paragraphs)} paragraphs, "
          f"{OUT.stat().st_size / 1e6:.1f} MB")
    print("  with a quote:", sum(1 for r in records if r["quote"]), "· with paragraphs:",
          sum(1 for r in records if r["cited_paragraphs"]))


if __name__ == "__main__":
    main()
