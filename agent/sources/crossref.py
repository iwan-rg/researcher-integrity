"""Crossref client: editorial notices (retraction, correction, expression of concern, withdrawal)
that point at the researcher's own DOIs. Matching is by DOI, never by author name."""
import os

from agent.http import get_json

API = "https://api.crossref.org/works"


def notices_for(dois, chunk=25):
    """List of {target_doi, type, notice_doi, source, date} for notices that update any of `dois`."""
    out = []
    dois = sorted({d.lower() for d in dois if d})
    mail = os.environ.get("OPENALEX_EMAIL")
    for i in range(0, len(dois), chunk):
        part = dois[i:i + chunk]
        params = {"filter": ",".join(f"updates:{d}" for d in part), "rows": 1000,
                  "select": "DOI,update-to,title"}
        if mail:
            params["mailto"] = mail
        d = get_json(API, params, host_delay=0.3)
        for item in (d or {}).get("message", {}).get("items", []):
            for u in item.get("update-to", []):
                tgt = (u.get("DOI") or "").lower()
                if tgt in part:
                    out.append({"target_doi": tgt, "type": (u.get("type") or "").lower().replace("_", "-"),
                                "notice_doi": item.get("DOI"), "source": u.get("source", "publisher"),
                                "date": ((u.get("updated") or {}).get("date-time") or "")[:10]})
    # publisher and Retraction Watch often assert the same notice; keep one per (paper, type)
    seen, uniq = set(), []
    for n in out:
        k = (n["target_doi"], n["type"])
        if k not in seen:
            seen.add(k)
            uniq.append(n)
    return uniq
