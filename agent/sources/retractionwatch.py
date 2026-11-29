"""Retraction Watch database (local CSV export) indexed by original-paper DOI, for retraction reasons.

Set RW_CSV to the path of retraction_watch.csv (distributed by Crossref). Without it, reasons are unknown and
retractions are flagged for manual review rather than auto-classified.
"""
import csv
import os
import re
from functools import lru_cache
from pathlib import Path

csv.field_size_limit(10 ** 8)

# Reasons that make a retraction an integrity finding (rubric R1 / criterion 1.1 = 0)
MISCONDUCT = re.compile(
    r"plagiari|fabricat|falsif|paper mill|fake peer|compromised peer|rogue editor|citation manipulation|"
    r"manipulation of (images|results)|duplication|euphemisms for|authorship|misconduct|randomly generated|"
    r"computer-aided content|third party involvement|concerns/issues with peer review", re.I)
HONEST_ERROR = re.compile(r"error|results not reproducible|contamination", re.I)

DEFAULT = Path(__file__).resolve().parents[3] / "ccis-retractions" / "raw" / "rw" / "retraction_watch.csv"


def norm_doi(d):
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", (d or "").strip().lower())


@lru_cache(maxsize=1)
def index():
    path = Path(os.environ.get("RW_CSV") or DEFAULT)
    if not path.exists():
        return None
    idx = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for row in csv.DictReader(f):
            d = norm_doi(row.get("OriginalPaperDOI"))
            if d and d != "unavailable":
                idx.setdefault(d, []).append({
                    "nature": row.get("RetractionNature", ""), "reason": (row.get("Reason") or "").strip(";"),
                    "date": row.get("RetractionDate", ""), "record_id": row.get("Record ID", ""),
                    "authors": row.get("Author", ""), "notice_doi": row.get("RetractionDOI", "")})
    return idx


def available():
    return index() is not None


def lookup(doi):
    idx = index()
    return [] if idx is None else idx.get(norm_doi(doi), [])


def classify(reason):
    """'misconduct' | 'error' | 'unknown' for a Retraction Watch reason string."""
    if not reason:
        return "unknown"
    if MISCONDUCT.search(reason):
        return "misconduct"
    if HONEST_ERROR.search(reason):
        return "error"
    return "unknown"
