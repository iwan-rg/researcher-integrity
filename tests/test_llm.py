"""The Claude step, exercised with a fake client (no network, no cost)."""
import json
from types import SimpleNamespace as NS

from agent import llm
from agent.scoring import load_rubric

R = load_rubric()
IDS = [c["id"] for c in R["criteria"] if c["method"] == "llm"]


class FakeStream:
    def __init__(self, msg):
        self.msg = msg

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.msg


class FakeClient:
    def __init__(self, payload):
        self.calls = []
        text = json.dumps(payload)
        msg = NS(stop_reason="end_turn", model="claude-opus-5-5", content=[NS(type="text", text=text)],
                 usage=NS(input_tokens=10, output_tokens=5))
        self.beta = NS(messages=NS(stream=lambda **kw: (self.calls.append(kw), FakeStream(msg))[1]))


def test_draft_parses_and_clamps():
    payload = {"criteria": [{"id": i, "score": 9 if i == "1.3" else 2, "checked": False, "note": "not checked",
                             "evidence_urls": []} for i in IDS] + [{"id": "9.9", "score": 1, "checked": True,
                                                                     "note": "x", "evidence_urls": []}],
               "flags": [{"id": f, "value": "UNCHECKED", "note": "n"} for f in ("R2", "R3", "R5", "R6")],
               "summary": "s"}
    fc = FakeClient(payload)
    out = llm.draft(R, IDS, {"researcher": {"name": "Test"}}, web=False, client=fc)
    assert set(out["criteria"]) == set(IDS)  # unknown ids dropped
    assert out["criteria"]["1.3"]["score"] == 4  # clamped to 0-4
    assert all(v["method"] == "llm-draft" and v["needs_review"] for v in out["criteria"].values())
    kw = fc.calls[0]
    assert kw["model"] == "claude-opus-5-5" and "tools" not in kw
    assert kw["output_config"]["format"]["type"] == "json_schema"


def test_prompt_contains_anchors_and_rules():
    p = llm._prompt(R, IDS, {"x": 1}, web=True)
    assert "1.3 PubPeer post-publication commentary" in p and "4 = no threads" in p
    assert "suspicion-proven" in llm.SYSTEM and "given name" in llm.SYSTEM
