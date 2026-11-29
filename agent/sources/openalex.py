"""OpenAlex client: author lookup, works, citing works, venue records and retraction counts.

Keyless use has a small daily budget; set OPENALEX_API_KEY for heavier use and OPENALEX_EMAIL for the polite pool.
"""
import os
import re

from agent.http import get_json

API = "https://api.openalex.org"
WORK_FIELDS = ("id,doi,title,publication_year,type,cited_by_count,is_retracted,authorships,"
               "primary_location,primary_topic,counts_by_year")
CITER_FIELDS = "id,doi,title,publication_year,authorships,primary_location,primary_topic"


def _params(extra=None):
    p = dict(extra or {})
    if os.environ.get("OPENALEX_API_KEY"):
        p["api_key"] = os.environ["OPENALEX_API_KEY"]
    if os.environ.get("OPENALEX_EMAIL"):
        p["mailto"] = os.environ["OPENALEX_EMAIL"]
    return p


def short(oa_id):
    return (oa_id or "").rsplit("/", 1)[-1]


def resolve_author(ident):
    """Accept an ORCID (0000-0000-0000-0000 or URL) or an OpenAlex author id (A123...)."""
    ident = ident.strip()
    m = re.search(r"(\d{4}-\d{4}-\d{4}-\d{3}[\dX])", ident)
    if m:
        path = f"orcid:{m.group(1)}"
    elif re.fullmatch(r"(https?://openalex\.org/)?A\d+", ident, re.I):
        path = short(ident).upper()
    else:
        raise ValueError("Give an ORCID or an OpenAlex author id (A...). Use --find to look one up by name.")
    return get_json(f"{API}/authors/{path}", _params(), ttl_days=3)


def find_authors(name, n=10):
    d = get_json(f"{API}/authors", _params({
        "search": name, "per_page": n,
        "select": "id,display_name,orcid,works_count,cited_by_count,last_known_institutions,topics"}), ttl_days=3)
    return d["results"] if d else []


def _paged(filter_, select, cap):
    out, page = [], 1
    while len(out) < cap:
        d = get_json(f"{API}/works", _params({"filter": filter_, "per_page": 200, "page": page, "select": select}),
                     ttl_days=3)
        if not d or not d["results"]:
            break
        out += d["results"]
        if len(out) >= d["meta"]["count"]:
            break
        page += 1
    return out[:cap]


def author_works(author_id, cap=2000):
    return _paged(f"author.id:{short(author_id)}", WORK_FIELDS, cap)


def citing_works(work_id, cap=1000):
    return _paged(f"cites:{short(work_id)}", CITER_FIELDS, cap)


def venue_retraction_counts(source_ids):
    """{source_id: number of retracted works in that venue}, one group_by call per 50 venues."""
    out = {}
    ids = [short(s) for s in source_ids if s]
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        d = get_json(f"{API}/works", _params({
            "filter": f"primary_location.source.id:{'|'.join(chunk)},is_retracted:true",
            "group_by": "primary_location.source.id", "per_page": 200}))
        for g in (d or {}).get("group_by", []):
            out[short(g["key"])] = g["count"]
    return out


def sources(source_ids):
    """{source_id: record} with works_count, is_in_doaj, is_core, listed_in, type, host organisation."""
    out = {}
    ids = [short(s) for s in source_ids if s]
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        d = get_json(f"{API}/sources", _params({
            "filter": f"openalex_id:{'|'.join(chunk)}", "per_page": 50,
            "select": "id,display_name,type,works_count,is_in_doaj,is_core,listed_in,host_organization_name"}))
        for s in (d or {}).get("results", []):
            out[short(s["id"])] = s
    return out
