"""The public site must never contain a named-person report."""
import json
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "site"


def test_site_has_no_reports():
    for f in SITE.rglob("*"):
        if f.is_file():
            assert not f.name.startswith("report"), f"report file in site/: {f}"
            if f.suffix == ".json":
                d = json.loads(f.read_text(encoding="utf-8"))
                assert "researcher" not in d and d.get("schema") != "rie-report/1", f"report data in {f}"


def test_site_rubric_in_sync():
    a = json.loads((SITE / "rubric.json").read_text(encoding="utf-8"))
    b = json.loads((SITE.parent / "rubric" / "rubric.json").read_text(encoding="utf-8"))
    assert a == b, "run tools/build_rubric.py"
