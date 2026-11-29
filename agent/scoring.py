"""Rubric scoring: weighted total, verdict band, red-flag override. Mirrors the workbook formulas."""
import json
from pathlib import Path

RUBRIC_PATH = Path(__file__).resolve().parents[1] / "rubric" / "rubric.json"


def load_rubric(path=RUBRIC_PATH):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def weighted_points(weight, score):
    """=ROUND(Wt*Score/4, 2); blank score counts as 0 points."""
    if score is None:
        return 0.0
    if not 0 <= score <= 4:
        raise ValueError(f"score must be 0-4, got {score}")
    return round(weight * score / 4, 2)


def band(total, rubric):
    for b in rubric["bands"]:  # ordered high -> low
        if total >= b["min"]:
            return b["verdict"]
    return rubric["bands"][-1]["verdict"]


def evaluate(scores, flags, rubric=None):
    """scores: {criterion_id: 0-4 or None}; flags: {R1..R7: 'YES'|'NO'|'UNCHECKED'}.

    Returns total, rubric verdict, final verdict (BLOCK if any flag is YES), and per-criterion points.
    """
    rubric = rubric or load_rubric()
    points = {c["id"]: weighted_points(c["weight"], scores.get(c["id"])) for c in rubric["criteria"]}
    total = round(sum(points.values()), 2)
    rubric_verdict = band(total, rubric)
    yes = [f for f, v in (flags or {}).items() if str(v).upper() == "YES"]
    blanks = [c["id"] for c in rubric["criteria"] if scores.get(c["id"]) is None]
    blank_wt = sum(c["weight"] for c in rubric["criteria"] if c["id"] in blanks)
    # The workbook counts blanks as 0. For a partial (e.g. data-only) run that would read as a verdict, so the
    # final verdict says INCOMPLETE and the possible range is reported instead.
    if yes:
        final = rubric["override_verdict"]
    elif blanks:
        final = "INCOMPLETE"
    else:
        final = rubric_verdict
    return {"total": total, "rubric_verdict": rubric_verdict, "verdict": final,
            "flags_yes": yes, "points": points, "blank": blanks,
            "range": {"min": total, "neutral": round(total + blank_wt / 2, 2), "max": round(total + blank_wt, 2)}}
