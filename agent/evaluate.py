"""Researcher integrity evaluator: gather evidence, score the rubric, write private reports.

  python -m agent.evaluate --find "Full Name"              # list OpenAlex candidates (pick one, confirm it)
  python -m agent.evaluate --id 0000-0001-2345-6789         # ORCID or OpenAlex author id (A...)
  python -m agent.evaluate --id 0000-0001-2345-6789 --no-llm        # data-only, judgement rows left for the reviewer
  python -m agent.evaluate --id ... --no-web                # Claude drafts from the evidence pack only

Reports go to reports/<id>/ (gitignored). They name a real person: keep them private.
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from agent import metrics, report
from agent.scoring import band, evaluate, load_rubric
from agent.sources import openalex as oa, retractionwatch as rw

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.1.0"


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def find(name):
    for a in oa.find_authors(name):
        inst = ", ".join(i["display_name"] for i in (a.get("last_known_institutions") or [])[:2])
        topics = ", ".join(t["display_name"] for t in (a.get("topics") or [])[:2])
        print(f"{oa.short(a['id'])}\t{a['display_name']}\tORCID {oa.short(a.get('orcid') or '-')}\t"
              f"{a['works_count']} works\t{a['cited_by_count']} cites\t{inst}\t{topics}")
    print("\nConfirm the right person (affiliation, field, ORCID) before running --id.", file=sys.stderr)


def evidence_pack(author, works, ctx, auto, venue_rows):
    """Compact, model-readable view of the record for the judgement criteria."""
    pubs = []
    for w in sorted(works, key=lambda w: -(w.get("publication_year") or 0)):
        mine = next((a for a in w.get("authorships", []) if oa.short((a.get("author") or {}).get("id")) == ctx["aid"]), {})
        t = w.get("primary_topic") or {}
        pubs.append({"year": w.get("publication_year"), "title": w.get("title"), "type": w.get("type"),
                     "venue": ((w.get("primary_location") or {}).get("source") or {}).get("display_name"),
                     "field": (t.get("field") or {}).get("display_name"), "subfield": (t.get("subfield") or {}).get("display_name"),
                     "position": mine.get("author_position"), "n_authors": len(w.get("authorships", [])),
                     "cites": w.get("cited_by_count"), "doi": metrics.doi_of(w)})
    return {
        "researcher": {"name": author["display_name"], "orcid": author.get("orcid"),
                       "affiliations": [{"name": a["institution"]["display_name"], "years": a.get("years")[:3]}
                                        for a in (author.get("affiliations") or [])[:6]],
                       "works_count": author.get("works_count"), "cited_by_count": author.get("cited_by_count"),
                       "h_index": (author.get("summary_stats") or {}).get("h_index")},
        "computed_criteria": {k: {"score": v["score"], "note": v["note"]} for k, v in auto.items()},
        "topic_drift_by_period": metrics.topic_drift(works),
        "venues": venue_rows[:25],
        "publications": pubs[:150],
    }


def run(ident, use_llm=True, web=True, out_dir=None):
    rubric = load_rubric()
    author = oa.resolve_author(ident)
    if not author:
        raise SystemExit(f"No OpenAlex author for {ident!r}. Try --find \"name\".")
    log(f"Author: {author['display_name']} ({oa.short(author['id'])}), {author.get('works_count')} works")
    works = oa.author_works(author["id"])
    ctx = metrics.build_context(author, works)
    log(f"  {len(works)} works, cluster of {len(ctx['cluster'])} frequent co-authors")

    auto, flags = {}, {f["id"]: {"value": "UNCHECKED", "note": "Not checked automatically.", "source": "default"}
                       for f in rubric["red_flags"]}
    log("  formal record (Crossref, OpenAlex, Retraction Watch)...")
    d1, f1 = metrics.formal_record(author, works)
    auto.update(d1)
    for k, v in f1.items():
        flags[k] = {**v, "source": "auto"}
    log("  identity check (namesakes, merged profiles)...")
    ident_ev = metrics.identity_check(author, works)
    if ident_ev["split_profile"] or flags["R7"]["value"] == "REVIEW":
        flags["R7"] = {"value": "REVIEW", "source": "auto",
                       "note": " ".join(ident_ev["notes"] + ([] if flags["R7"]["value"] != "REVIEW" else [flags["R7"]["note"]]))
                       + " Resolve identity before relying on any score."}
    elif ident_ev["namesakes"]:
        flags["R7"]["note"] += " " + " ".join(ident_ev["notes"])
    auto["2.1"] = metrics.velocity(author, works)
    auto["2.2"] = metrics.concentration(works)
    log("  ring test (citers of top papers)...")
    auto["2.3"], auto["2.4"], r4 = metrics.ring_test(author, works, ctx)
    flags["R4"] = {**r4, "source": "auto"}
    auto["3.1"] = metrics.author_positions(ctx)
    auto["3.4"], _ = metrics.coauthor_cluster(ctx)
    log("  venues...")
    auto["4.1"], auto["4.3"], venue_rows = metrics.venues(works)

    criteria = dict(auto)
    llm_ids = [c["id"] for c in rubric["criteria"] if c["method"] == "llm"]
    summary, llm_meta = "", None
    pack = evidence_pack(author, works, ctx, auto, venue_rows)
    pack["identity"] = ident_ev
    if use_llm:
        from agent import llm
        log(f"  Claude ({llm.MODEL}) drafting {len(llm_ids)} judgement criteria{' with web search' if web else ''}...")
        d = llm.draft(rubric, llm_ids, pack, web=web)
        criteria.update(d["criteria"])
        for k, v in d["flags"].items():
            if k in ("R2", "R3", "R5", "R6"):
                flags[k] = v
        summary, llm_meta = d["summary"], {"model": d["model"], "usage": d["usage"], "web": web}
    for cid in llm_ids:
        criteria.setdefault(cid, {"score": None, "note": "Judgement criterion: score manually (agent ran with --no-llm).",
                                  "method": "manual-needed", "evidence": {}, "needs_review": True})

    scores = {k: v["score"] for k, v in criteria.items()}
    res = evaluate(scores, {k: v["value"] for k, v in flags.items()}, rubric)
    name = author["display_name"]
    rep = {
        "schema": "rie-report/1",
        "generated": dt.datetime.now().isoformat(timespec="seconds"),
        "tool_version": VERSION,
        "researcher": {"name": name, "openalex_id": oa.short(author["id"]), "orcid": author.get("orcid"),
                       "institutions": [i["display_name"] for i in (author.get("last_known_institutions") or [])],
                       "works_count": author.get("works_count"), "cited_by_count": author.get("cited_by_count")},
        "identity": ident_ev,
        "criteria": criteria,
        "flags": flags,
        "result": res,
        "summary": summary,
        "llm": llm_meta,
        "sources": {"openalex": True, "crossref": True, "retraction_watch_csv": rw.available(),
                    "semantic_scholar": "cross-check when OpenAlex citer coverage < 60%", "pubpeer": "manual"},
        "manual_checks": {
            "PubPeer": f"https://pubpeer.com/search?q={name.replace(' ', '+')}",
            "Retraction Watch Database": "https://retractiondatabase.org/RetractionSearch.aspx",
            "ORCID": author.get("orcid") or "https://orcid.org/orcid-search/search",
            "OpenAlex profile": f"https://openalex.org/authors/{oa.short(author['id'])}",
            "Google Scholar": f"https://scholar.google.com/scholar?q=author%3A%22{name.replace(' ', '+')}%22",
        },
        "limitations": [
            "Triage instrument: it flags records that need investigation; it does not prove misconduct.",
            "Author disambiguation in OpenAlex is imperfect; check that the work list is really this person's.",
            "Citations-by-year come from OpenAlex and differ from Google Scholar.",
            "PubPeer is not crawled; read it manually.",
            "Scores tagged llm-draft or manual-needed must be confirmed by a reviewer.",
        ],
    }
    out = Path(out_dir) if out_dir else ROOT / "reports" / oa.short(author["id"])
    out.mkdir(parents=True, exist_ok=True)
    paths = report.write_all(rep, rubric, out)
    log(f"\nScore {res['total']} -> {res['verdict']}" + (f" (flags YES: {', '.join(res['flags_yes'])})" if res["flags_yes"] else ""))
    if res["blank"]:
        log(f"  {len(res['blank'])} criteria unscored; possible range {res['range']['min']}–{res['range']['max']} "
            f"(all-neutral {res['range']['neutral']} → {band(res['range']['neutral'], rubric)})")
    review = [k for k, v in flags.items() if v["value"] == "REVIEW"]
    if review:
        log(f"  flags needing review: {', '.join(review)}")
    for p in paths:
        log(f"  wrote {p}")
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--id", help="ORCID or OpenAlex author id (A...)")
    g.add_argument("--find", help="search OpenAlex authors by name (prints candidates only)")
    ap.add_argument("--no-llm", action="store_true", help="skip Claude; judgement criteria left for the reviewer")
    ap.add_argument("--no-web", action="store_true", help="Claude drafts without web search")
    ap.add_argument("--out", help="output directory (default reports/<openalex id>/)")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    if a.find:
        return find(a.find)
    run(a.id, use_llm=not a.no_llm, web=not a.no_web, out_dir=a.out)


if __name__ == "__main__":
    main()
