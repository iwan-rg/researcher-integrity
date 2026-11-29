"""Generate rubric/rubric.json from the rubric workbook (single source of truth for agent + site).

Usage: python tools/build_rubric.py [path/to/researcher_evaluation_rubric.xlsx]
"""
import json
import re
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
XLSX = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "rubric" / "researcher_evaluation_rubric.xlsx"
OUT = ROOT / "rubric" / "rubric.json"

# Which criteria the agent can compute from bibliographic data vs. which need judgement.
AUTO = {"1.1", "1.2", "2.1", "2.2", "2.3", "2.4", "3.1", "3.4", "4.1", "4.3"}

DOMAIN_AR = {
    "D1": "السجل الرسمي للنزاهة",
    "D2": "تحليل ملف الاستشهادات",
    "D3": "ممارسات التأليف والتعاون",
    "D4": "جودة أوعية النشر",
    "D5": "اتساق السجل والخبرة",
    "D6": "العلم المفتوح وقابلية التكرار",
}
CRITERION_AR = {
    "1.1": "سجل السحب",
    "1.2": "كثافة التصحيحات وإبداء القلق",
    "1.3": "تعليقات ما بعد النشر في PubPeer",
    "1.4": "العقوبات التحريرية",
    "2.1": "سرعة الاستشهادات مقابل المرحلة المهنية",
    "2.2": "تركّز الاستشهادات",
    "2.3": "الاستشهاد الذاتي والعنقودي (اختبار الحلقة)",
    "2.4": "تنوع مصادر الاستشهاد",
    "2.5": "مؤشرات التلاعب بأوعية النشر",
    "3.1": "نمط موقع المؤلف",
    "3.2": "بيانات المساهمة (CRediT)",
    "3.3": "نطاق الموضوعات مقابل مجال التخصص",
    "3.4": "عنقود ثابت من المؤلفين المشاركين عبر مجالات غير مترابطة",
    "3.5": "أدلة التأليف الإهدائي/الخفي",
    "4.1": "مشروعية وعاء النشر",
    "4.2": "تركّز الأعداد الخاصة/المحرّرة من ضيوف",
    "4.3": "مناخ النزاهة في أوعية النشر",
    "4.4": "ملاءمة الوعاء للموضوع",
    "5.1": "تطور سردي للخبرة",
    "5.2": "تبرير التحولات خارج التخصص",
    "6.1": "إتاحة البيانات والشيفرة",
    "6.2": "تكرار/إعادة استخدام المخرجات",
    "6.3": "التسجيل المسبق حيث يكون معتادًا",
}
FLAG_AR = {
    "R1": "سحب بسبب سوء سلوك على ورقة يكون الشخص مؤلفًا فيها",
    "R2": "قرار مؤسسي بثبوت سوء سلوك يسمّي الشخص",
    "R3": "ظهور الشخص في قضية موثقة لمصانع الأوراق",
    "R4": "دليل على حلقة استشهاد",
    "R5": "سلسلة PubPeer غير محلولة عن تلاعب بالصور أو انتحال واسع",
    "R6": "تعارض مصالح غير مُفصح عنه",
    "R7": "غموض الهوية: لا يمكن نسبة السجلات السلبية للشخص",
}


def clean(s):
    if s is None:
        return ""
    s = str(s).strip()
    # The workbook has a few mis-encoded characters (e.g. "5㄁" for "5-10").
    s = s.replace("㄁", "–10").replace("�", "—")
    return s


def parse_anchors(text):
    out = {}
    for part in text.split("|"):
        m = re.match(r"\s*(\d)\s*=\s*(.+)", part)
        if m:
            out[m.group(1)] = m.group(2).strip()
    return out


def main():
    wb = openpyxl.load_workbook(XLSX)
    ws = wb["Scoring Rubric"]
    domains, criteria = {}, []
    for row in ws.iter_rows(min_row=2, max_row=24, values_only=True):
        dom, cid, name, wt, _s, _w, anchors, evidence, _n = row[:9]
        if not cid:
            continue
        did = dom.split(".")[0]
        domains.setdefault(did, {"id": did, "name": clean(dom.split(".", 1)[1]), "name_ar": DOMAIN_AR[did]})
        cid = str(cid)
        criteria.append({
            "id": cid,
            "domain": did,
            "name": clean(name),
            "name_ar": CRITERION_AR[cid],
            "weight": int(wt),
            "anchors": parse_anchors(clean(anchors)),
            "evidence": clean(evidence),
            "method": "auto" if cid in AUTO else "llm",
        })
    assert sum(c["weight"] for c in criteria) == 100, "weights must sum to 100"

    fl = wb["Red Flag Overrides"]
    flags = []
    for row in fl.iter_rows(min_row=4, max_row=10, values_only=True):
        fid, text = row[0], row[1]
        flags.append({"id": fid, "text": clean(text), "text_ar": FLAG_AR[fid],
                      "auto": fid in {"R1", "R4", "R7"}})

    ev = wb["Evidence Sources"]
    sources = [
        {"check": clean(r[0]), "tool": clean(r[1]), "how": clean(r[2]), "pitfalls": clean(r[3])}
        for r in ev.iter_rows(min_row=2, values_only=True) if r[0]
    ]

    rubric = {
        "title": "Researcher Integrity & Quality Evaluation Rubric",
        "scale": {"4": "Exemplary / verified clean with positive evidence",
                  "3": "Good / nothing adverse found in a reasonable check",
                  "2": "Neutral or unverifiable (check done, nothing conclusive)",
                  "1": "Concern (pattern or evidence that warrants explanation)",
                  "0": "Serious red flag (documented adverse finding)"},
        "bands": [
            {"min": 85, "verdict": "CLEAR", "verdict_ar": "سليم", "meaning": "proceed; record needs no special caution"},
            {"min": 70, "verdict": "CLEAR WITH NOTES", "verdict_ar": "سليم مع ملاحظات", "meaning": "proceed; document flagged items"},
            {"min": 50, "verdict": "ENHANCED DUE DILIGENCE", "verdict_ar": "تدقيق معمّق", "meaning": "run the deep checks (CRediT audit, direct PubPeer read, reference-network mapping) before any decision"},
            {"min": 0, "verdict": "DO NOT PROCEED", "verdict_ar": "لا تمضِ دون تحقيق", "meaning": "do not proceed without investigation"},
        ],
        "override_verdict": "BLOCK — investigate",
        "override_verdict_ar": "إيقاف — يلزم التحقيق",
        "key_principle": ("Bibliometric anomalies (velocity, concentration, out-of-field authorship) are screening "
                          "signals, NOT findings. Only formal notices (retraction, expression of concern, institutional "
                          "finding) or a demonstrated citation ring constitute evidence of misconduct. Always separate "
                          "\"suspicion-shaped\" from \"suspicion-proven\"."),
        "domains": list(domains.values()),
        "criteria": criteria,
        "red_flags": flags,
        "evidence_sources": sources,
    }
    OUT.write_text(json.dumps(rubric, ensure_ascii=False, indent=2), encoding="utf-8")
    (ROOT / "site" / "rubric.json").write_text(json.dumps(rubric, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {OUT} and site/rubric.json({len(criteria)} criteria, {len(flags)} flags, {len(sources)} sources)")


if __name__ == "__main__":
    main()
