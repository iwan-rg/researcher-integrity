"""Semantic Scholar: citing papers of a DOI (cross-checks OpenAlex citer coverage in the ring test)."""
import os

from agent.http import get_json

API = "https://api.semanticscholar.org/graph/v1/paper"


def citing_papers(doi, cap=1000):
    headers = {"x-api-key": os.environ["S2_API_KEY"]} if os.environ.get("S2_API_KEY") else None
    out, offset = [], 0
    while offset < cap:
        d = get_json(f"{API}/DOI:{doi}/citations",
                     {"fields": "title,year,venue,authors", "limit": min(1000, cap - offset), "offset": offset},
                     host_delay=1.1, headers=headers)
        if not d or not d.get("data"):
            break
        out += [c["citingPaper"] for c in d["data"] if c.get("citingPaper")]
        if d.get("next") is None:
            break
        offset = d["next"]
    return out
