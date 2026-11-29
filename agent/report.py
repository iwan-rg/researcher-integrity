"""Write report.json (website import format), report.html (readable) and report.xlsx (the original rubric filled in)."""
import html
import json
import shutil
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "rubric" / "researcher_evaluation_rubric.xlsx"
TAG = {"auto": "computed", "llm-draft": "Claude draft", "manual-needed": "needs reviewer"}


def write_all(rep, rubric, out):
    out = Path(out)
    j = out / "report.json"
    j.write_text(json.dumps(rep, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    h = out / "report.html"
    h.write_text(to_html(rep, rubric), encoding="utf-8")
    x = out / "report.xlsx"
    to_xlsx(rep, x)
    return [j, h, x]


def to_xlsx(rep, path):
    shutil.copy(TEMPLATE, path)
    wb = openpyxl.load_workbook(path)
    ws = wb["Scoring Rubric"]
    for r in range(2, 25):
        cid = str(ws.cell(r, 2).value)
        c = rep["criteria"].get(cid)
        if c:
            ws.cell(r, 5).value = c["score"]
            ws.cell(r, 9).value = f"[{TAG.get(c['method'], c['method'])}] {c['note']}"
    fl = wb["Red Flag Overrides"]
    for r in range(4, 11):
        f = rep["flags"].get(fl.cell(r, 1).value)
        if f:
            fl.cell(r, 3).value = f["value"]
            fl.cell(r, 4).value = f["note"]
    wb.save(path)


def esc(s):
    return html.escape(str(s if s is not None else ""))


def to_html(rep, rubric):
    res, r = rep["result"], rep["researcher"]
    rows = []
    for d in rubric["domains"]:
        rows.append(f'<tr class="dom"><td colspan="5">{esc(d["id"])}. {esc(d["name"])}</td></tr>')
        for c in [c for c in rubric["criteria"] if c["domain"] == d["id"]]:
            v = rep["criteria"].get(c["id"], {})
            s = v.get("score")
            rows.append(
                f'<tr><td>{c["id"]}</td><td>{esc(c["name"])}<div class="w">weight {c["weight"]}</div></td>'
                f'<td class="s s{"" if s is None else s}">{"&ndash;" if s is None else s}</td>'
                f'<td>{res["points"].get(c["id"], 0)}</td>'
                f'<td><span class="tag {esc(v.get("method"))}">{esc(TAG.get(v.get("method"), v.get("method")))}</span> '
                f'{esc(v.get("note"))}</td></tr>')
    flags = "".join(
        f'<tr><td>{f["id"]}</td><td class="fv {esc(rep["flags"][f["id"]]["value"])}">{esc(rep["flags"][f["id"]]["value"])}</td>'
        f'<td>{esc(f["text"])}<div class="w">{esc(rep["flags"][f["id"]]["note"])}</div></td></tr>' for f in rubric["red_flags"])
    links = " · ".join(f'<a href="{esc(u)}" rel="noreferrer">{esc(k)}</a>' for k, u in rep["manual_checks"].items())
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="robots" content="noindex">
<title>Integrity screen: {esc(r['name'])}</title><style>
body{{font:15px/1.5 system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#1d2430}}
h1{{margin-bottom:.2rem}} .meta{{color:#5b6472}} table{{border-collapse:collapse;width:100%;margin:1rem 0}}
td,th{{border-bottom:1px solid #e3e6ea;padding:.45rem;vertical-align:top;text-align:left}}
tr.dom td{{background:#f3f5f8;font-weight:600}} .w{{color:#5b6472;font-size:.85em}}
.s{{font-weight:700;text-align:center}} .s0,.s1{{color:#b42318}} .s2{{color:#9a6700}} .s3,.s4{{color:#1a7f37}}
.tag{{font-size:.75em;padding:.05rem .4rem;border-radius:4px;background:#eef1f5}} .tag.llm-draft{{background:#fff4d6}}
.tag.manual-needed{{background:#fde2e1}} .fv.YES{{color:#b42318;font-weight:700}} .fv.REVIEW{{color:#9a6700;font-weight:700}}
.verdict{{font-size:1.4rem;font-weight:700;padding:.8rem 1rem;border-radius:8px;background:#f3f5f8;display:inline-block}}
.note{{background:#fffbea;border-left:4px solid #e3b341;padding:.6rem 1rem}}</style></head><body>
<p class="note"><b>Confidential screening record.</b> Triage instrument: it flags records that need investigation and
does not by itself prove misconduct. Scores tagged “Claude draft” or “needs reviewer” must be confirmed.</p>
<h1>{esc(r['name'])}</h1>
<div class="meta">OpenAlex {esc(r['openalex_id'])} · ORCID {esc(r.get('orcid') or 'none')} · {esc(', '.join(r['institutions']))}
· {r['works_count']} works · {r['cited_by_count']} citations · generated {esc(rep['generated'])}</div>
<p><span class="verdict">{res['total']} / 100 &rarr; {esc(res['verdict'])}</span>
{('<br>Rubric band: ' + esc(res['rubric_verdict']) + '; overridden by red flag(s) ' + esc(', '.join(res['flags_yes']))) if res['flags_yes'] else ''}
{('<br>' + str(len(res['blank'])) + ' criteria unscored (' + esc(', '.join(res['blank'])) + '). Possible range '
  + str(res['range']['min']) + '&ndash;' + str(res['range']['max']) + '; if all were neutral (2): ' + str(res['range']['neutral']) + '.') if res['blank'] else ''}</p>
{''.join('<p class="note"><b>Identity:</b> ' + esc(n) + '</p>' for n in (rep.get('identity') or {}).get('notes', []))}
{('<p>' + esc(rep['summary']) + '</p>') if rep.get('summary') else ''}
<h2>Red-flag overrides</h2><table>{flags}</table>
<h2>Scores</h2><table><tr><th>#</th><th>Criterion</th><th>Score</th><th>Pts</th><th>Evidence &amp; note</th></tr>{''.join(rows)}</table>
<h2>Manual checks</h2><p>{links}</p>
<h2>Limitations</h2><ul>{''.join('<li>' + esc(x) + '</li>' for x in rep['limitations'])}</ul>
</body></html>"""
