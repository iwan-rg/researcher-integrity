"""Claude drafts the judgement criteria from the evidence pack (and, optionally, a few targeted web searches).

Output is a DRAFT: every score is tagged `llm-draft` and must be confirmed by a human reviewer.
Credentials: the Anthropic SDK reads ANTHROPIC_API_KEY (or an `ant auth login` profile).
"""
import json
import os
import re

import anthropic

MODEL = os.environ.get("RIE_MODEL", "claude-opus-5-5")

SYSTEM = """You are a research-integrity screening assistant. You draft rubric scores for ONE researcher, whose
identity is already fixed by ORCID/OpenAlex ID. You are a triage instrument, not a judge.

Rules you must follow:
- Score each criterion 0-4 using ONLY its anchors: 4 exemplary/verified clean, 3 nothing adverse in a reasonable
  check, 2 neutral or unverifiable, 1 concern that warrants explanation, 0 documented adverse finding.
- Bibliometric anomalies (velocity, concentration, out-of-field authorship, clusters) are screening SIGNALS, never
  findings. Never give 0 on a signal alone. A 0 needs a formal notice, an institutional finding, or a demonstrated ring.
- If you could not actually check something, score 2 and say "not checked" and why. Do not guess.
- Write each note as evidence first, then the inference, and label it "suspicion-shaped" or "suspicion-proven"
  when it is adverse.
- Attribute nothing to this person on name alone. Shared names (e.g. common Arabic family names) cause false
  positives: anything found by web search must match given name AND field AND affiliation, otherwise ignore it and
  mention the namesake in the note.
- Red flags R2, R3, R5, R6: answer YES only with a specific source you found; NO only if you searched and found
  nothing; otherwise UNCHECKED. PubPeer usually blocks crawlers: say so when relevant.
- Keep each note under 70 words. Cite URLs you relied on in evidence_urls."""

SCHEMA = {
    "type": "object",
    "properties": {
        "criteria": {"type": "array", "items": {
            "type": "object",
            "properties": {"id": {"type": "string"}, "score": {"type": "integer"}, "checked": {"type": "boolean"},
                           "note": {"type": "string"}, "evidence_urls": {"type": "array", "items": {"type": "string"}}},
            "required": ["id", "score", "checked", "note", "evidence_urls"], "additionalProperties": False}},
        "flags": {"type": "array", "items": {
            "type": "object",
            "properties": {"id": {"type": "string"}, "value": {"type": "string", "enum": ["YES", "NO", "UNCHECKED"]},
                           "note": {"type": "string"}},
            "required": ["id", "value", "note"], "additionalProperties": False}},
        "summary": {"type": "string"},
    },
    "required": ["criteria", "flags", "summary"], "additionalProperties": False,
}


def _prompt(rubric, ids, pack, web):
    crit = [c for c in rubric["criteria"] if c["id"] in ids]
    lines = [f"- {c['id']} {c['name']} (weight {c['weight']}). Anchors: "
             + "; ".join(f"{k} = {v}" for k, v in sorted(c["anchors"].items(), reverse=True))
             + f". How to check: {c['evidence']}" for c in crit]
    flags = [f"- {f['id']}: {f['text']}" for f in rubric["red_flags"] if f["id"] in ("R2", "R3", "R5", "R6")]
    web_line = ("You may run a few targeted web searches (PubPeer, Retraction Watch, institutional or publisher "
                "notices, journal special-issue pages, data/code repositories). Search with the full name plus "
                "affiliation." if web else "You have no web access in this run: score what the evidence pack shows "
                "and mark everything else as not checked (score 2).")
    return (f"{web_line}\n\nCriteria to score:\n" + "\n".join(lines)
            + "\n\nRed flags to answer:\n" + "\n".join(flags)
            + "\n\nEvidence pack (computed from OpenAlex, Crossref, Retraction Watch, Semantic Scholar):\n"
            + json.dumps(pack, ensure_ascii=False, default=str)[:180_000]
            + "\n\nReturn every listed criterion and red flag exactly once, then a 3-sentence summary that keeps "
              "suspicion-shaped and suspicion-proven apart.")


def _extract_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else None


def draft(rubric, ids, pack, web=True, max_searches=8, client=None):
    """Return {"criteria": {id: result}, "flags": {id: {...}}, "summary": str, "usage": {...}}."""
    client = client or anthropic.Anthropic()
    tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": max_searches}] if web else []
    messages = [{"role": "user", "content": _prompt(rubric, ids, pack, web)}]
    kwargs = dict(model=MODEL, max_tokens=64000, system=SYSTEM, output_config={"effort": "high", "format": {
        "type": "json_schema", "schema": SCHEMA}}, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    if tools:
        kwargs["tools"] = tools
    usage = {"input_tokens": 0, "output_tokens": 0}
    for _ in range(6):  # a long web-search turn can pause; send it back to continue
        with client.beta.messages.stream(messages=messages, **kwargs) as stream:
            resp = stream.get_final_message()
        usage["input_tokens"] += resp.usage.input_tokens
        usage["output_tokens"] += resp.usage.output_tokens
        if resp.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": resp.content})
            continue
        break
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"Claude declined the request: {getattr(resp, 'stop_details', None)}")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("Claude hit max_tokens before finishing the JSON.")
    text = "".join(b.text for b in resp.content if b.type == "text")
    data = _extract_json(text)
    if not data:
        raise RuntimeError("Claude returned no JSON")

    out = {"criteria": {}, "flags": {}, "summary": data.get("summary", ""), "usage": usage, "model": resp.model}
    for c in data.get("criteria", []):
        if c["id"] in ids:
            score = max(0, min(4, int(c["score"])))
            out["criteria"][c["id"]] = {"score": score, "note": c["note"], "method": "llm-draft",
                                        "evidence": {"urls": c.get("evidence_urls", []), "checked": c.get("checked")},
                                        "needs_review": True}
    for f in data.get("flags", []):
        out["flags"][f["id"]] = {"value": f["value"], "note": f["note"], "source": "llm-draft"}
    return out
