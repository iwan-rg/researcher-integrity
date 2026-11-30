# Researcher Integrity Evaluator

A triage tool for screening a researcher's public record for research-integrity risk, based on the
**Researcher Integrity & Quality Evaluation Rubric** (`rubric/researcher_evaluation_rubric.xlsx`):
23 weighted criteria in 6 domains (0–4 each, total out of 100), verdict bands, and 7 red flags that override the score.

It flags records that need investigation. **It does not prove misconduct.**

**Live site:** https://iwan-rg.github.io/researcher-integrity/ — search by name, ORCID or OpenAlex ID on the
*Score a researcher* tab. No install, no server, no API key.

Two parts:

| Part | What it does | Where it runs |
|---|---|---|
| `site/` | Static website: the rubric, and a scoring form with **in-browser screening** (`screen.js`). The browser queries OpenAlex, Crossref and Semantic Scholar directly (all allow cross-origin requests), computes the 10 data criteria and R1/R4/R7, and gathers evidence and links for the 13 judgement criteria, which the reviewer scores. Results stay in the browser (localStorage); export to JSON or print to PDF. | GitHub Pages (public, no personal data stored) |
| `agent/` | Optional Python agent with the same checks, plus Retraction Watch reasons from the CSV export, and Claude drafting of the 13 judgement criteria (needs `ANTHROPIC_API_KEY`). Writes a private report whose `report.json` loads on the site. | Your machine |

The browser version cannot read Retraction Watch *reasons* (they are not in the open APIs), so any retraction
sets R1 to REVIEW rather than YES, and 1.1 to 1 until a reviewer reads the notice.

## Setup

```powershell
pip install -r requirements.txt
$env:OPENALEX_EMAIL = "you@example.org"      # optional: OpenAlex polite pool
$env:OPENALEX_API_KEY = "..."                 # optional: OpenAlex's keyless daily budget is small
$env:ANTHROPIC_API_KEY = "..."                # only for the Claude step
$env:RW_CSV = "C:\path\to\retraction_watch.csv"  # optional: Retraction Watch export, for retraction reasons
```

## Use

```powershell
python -m agent.evaluate --find "Full Name"          # list OpenAlex candidates; confirm affiliation/field/ORCID
python -m agent.evaluate --id 0000-0001-2345-6789     # ORCID or OpenAlex author id (A...)
python -m agent.evaluate --id 0000-0001-2345-6789 --no-llm    # data only; judgement criteria left for the reviewer
python -m agent.evaluate --id 0000-0001-2345-6789 --no-web    # Claude drafts from the evidence pack, no web search
```

Output in `reports/<openalex id>/` (gitignored; it names a real person):
`report.json` (load it on the website's Score tab), `report.html`, and `report.xlsx` (the original workbook filled in).

## How each criterion is filled

* **Computed** (`metrics.py`): 1.1 retractions and 1.2 notices on the person's own DOIs (Crossref `updates:` filter,
  OpenAlex `is_retracted`, Retraction Watch reasons); 2.1 citation velocity; 2.2 concentration; 2.3 ring test
  (share of citers of the top papers authored by the person's frequent co-authors, cross-checked with Semantic Scholar
  when OpenAlex coverage is low); 2.4 citing diversity; 3.1 author positions; 3.4 fixed co-author cluster across
  fields; 4.1 venue legitimacy; 4.3 venue retraction rate.
* **Claude draft** (`llm.py`, `claude-opus-5-5`, override with `RIE_MODEL`): 1.3, 1.4, 2.5, 3.2, 3.3, 3.5, 4.2, 4.4,
  5.1, 5.2, 6.1–6.3 and red flags R2, R3, R5, R6, with optional web search. Structured JSON output, adaptive thinking,
  server-side refusal fallback enabled.
* **Red flags**: R1 (integrity retraction), R4 (ring ≥ 20% → YES, 15–20% → REVIEW) and R7 (identity) are set from data.

Rules built in:

* Identity is fixed by ORCID/OpenAlex ID. The agent also checks whether the profile **merges namesakes**
  (disconnected co-author communities in different fields) and lists other same-name profiles (R7 → REVIEW).
* Screening signals never auto-score below 1. A 0 needs a documented finding.
* A run with unscored criteria is reported as **INCOMPLETE** with its possible range, not as a verdict
  (the workbook would count blanks as 0).
* Every score is tagged `auto`, `llm-draft` or `manual-needed`.

## Website

Plain HTML/CSS/JS, English/Arabic. Serve `site/` locally with `python -m http.server -d site` or publish it with
GitHub Pages: `.github/workflows/pages.yml` runs the tests and deploys `site/` (set Settings → Pages → Source to "GitHub Actions").
After editing the workbook, run `python tools/build_rubric.py` to regenerate both `rubric/rubric.json` and `site/rubric.json`.

## Tests

```powershell
python -m pytest -q
```

Includes: a reference example reproduces the workbook's **60.75 → ENHANCED DUE DILIGENCE**; band edges;
any YES flag → BLOCK; the Claude step with a fake client; and a guard that `site/` never contains a report.

## Limitations

OpenAlex author disambiguation is imperfect; citation counts differ from Google Scholar; PubPeer is not crawled;
predatory-venue lists are contested. Always separate *suspicion-shaped* from *suspicion-proven*.
