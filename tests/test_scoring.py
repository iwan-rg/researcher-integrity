from pathlib import Path

import openpyxl
import pytest

from agent.scoring import evaluate, load_rubric, weighted_points

ROOT = Path(__file__).resolve().parents[1]
R = load_rubric()


# Scores from the rubric author's reference example; the workbook computes 60.75 -> ENHANCED DUE DILIGENCE.
REFERENCE = {"1.1": 4, "1.2": 4, "1.3": 3, "1.4": 4, "2.1": 1, "2.2": 1, "2.3": 4, "2.4": 3, "2.5": 2,
             "3.1": 2, "3.2": 2, "3.3": 1, "3.4": 2, "3.5": 2, "4.1": 3, "4.2": 2, "4.3": 2, "4.4": 2,
             "5.1": 2, "5.2": 1, "6.1": 2, "6.2": 2, "6.3": 2}


def worked_example_scores():
    return REFERENCE


def test_public_workbook_formulas_match_python():
    """Fill the public workbook's own formulas with the reference scores and compare (formula text, not cache)."""
    wb = openpyxl.load_workbook(ROOT / "rubric" / "researcher_evaluation_rubric.xlsx")
    ws = wb["Scoring Rubric"]
    assert ws["F2"].value == "=ROUND(D2*E2/4,2)" and ws["F26"].value == "=ROUND(SUM(F2:F24),2)"
    total = round(sum(round(ws.cell(r, 4).value * REFERENCE[str(ws.cell(r, 2).value)] / 4, 2) for r in range(2, 25)), 2)
    assert total == 60.75
    assert not any(s.startswith("Worked Example") for s in wb.sheetnames)  # named-person sheet stays private


def test_weights_sum_to_100():
    assert sum(c["weight"] for c in R["criteria"]) == 100
    assert len(R["criteria"]) == 23 and len(R["red_flags"]) == 7


def test_worked_example_reproduces_workbook():
    res = evaluate(worked_example_scores(), {f"R{i}": "NO" for i in range(1, 8)}, R)
    assert res["total"] == 60.75
    assert res["verdict"] == "ENHANCED DUE DILIGENCE"


@pytest.mark.parametrize("total,verdict", [(100, "CLEAR"), (85, "CLEAR"), (84.99, "CLEAR WITH NOTES"),
                                           (70, "CLEAR WITH NOTES"), (69.75, "ENHANCED DUE DILIGENCE"),
                                           (50, "ENHANCED DUE DILIGENCE"), (49.99, "DO NOT PROCEED"), (0, "DO NOT PROCEED")])
def test_bands(total, verdict):
    from agent.scoring import band
    assert band(total, R) == verdict


def test_any_yes_blocks():
    allfour = {c["id"]: 4 for c in R["criteria"]}
    res = evaluate(allfour, {"R4": "YES"}, R)
    assert res["total"] == 100 and res["rubric_verdict"] == "CLEAR"
    assert res["verdict"].startswith("BLOCK")


def test_blank_counts_zero():
    res = evaluate({}, {}, R)
    assert res["total"] == 0 and len(res["blank"]) == 23
    assert res["verdict"] == "INCOMPLETE" and res["range"] == {"min": 0, "neutral": 50.0, "max": 100}
    assert weighted_points(7, 3) == 5.25
    with pytest.raises(ValueError):
        weighted_points(5, 5)
