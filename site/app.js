/* Researcher Integrity Rubric: rubric viewer + scoring form. Runs fully client-side; nothing is uploaded. */
(() => {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const KEY = "rie-state-v1";
  const FLAG_VALUES = ["UNCHECKED", "NO", "REVIEW", "YES"];

  const AR = {
    title: "معيار نزاهة الباحث", tab_rubric: "المعيار", tab_score: "تقييم باحث", tab_method: "المنهجية والوكيل",
    hero_h: "معيار فرز لنزاهة البحث العلمي",
    hero_p: "23 معيارًا موزونًا في ستة مجالات، يُقيَّم كل منها من 0 إلى 4 ليصل المجموع إلى 100، إضافةً إلى سبع إشارات حمراء تتجاوز الدرجة. الأداة تُبرز السجلات التي تحتاج إلى تحقيق، ولا تُثبت بذاتها سوء السلوك.",
    scale_h: "سلم الدرجات", bands_h: "نطاقات الحكم", flags_h: "الإشارات الحمراء المُلغية",
    flags_p: "أي إجابة «نعم» تجعل الحكم «إيقاف» بغض النظر عن الدرجة.", sources_h: "مصادر الأدلة",
    who: "الباحث (لمرجعك الخاص)", privacy: "كل شيء يبقى في هذا المتصفح، ولا يُرفع أي شيء تكتبه أو تستورده.",
    import: "تحميل تقرير الوكيل (‎.json)", export: "تصدير JSON", print: "طباعة / PDF", reset: "مسح",
    scored: "المُقيَّم", review: "يحتاج مراجعة", m_h: "المنهجية ووكيل التقييم",
    m_p1: "ابحث عن الباحث في تبويب التقييم. يجلب متصفحك السجل العام من OpenAlex وCrossref وSemantic Scholar ويحسب 10 معايير و3 إشارات حمراء. أما المعايير الـ13 الأخرى فتحتاج إلى تقدير بشري؛ تجمع الصفحة الأدلة والروابط لكل منها، وأنت تضع الدرجة.",
    m_auto: "يُحسب من البيانات (في متصفحك)", m_llm: "يقدّره المراجع، مع أدلة مجمّعة له", m_rules: "قواعد مدمجة في الأداة",
    m_opt: "اختياري: وكيل بايثون في المستودع يُجري الفحوص نفسها دون اتصال، ويقرأ أسباب السحب من ملف Retraction Watch، ويمكنه أن يجعل Claude يكتب مسودة المعايير الـ13 (يتطلب مفتاح Anthropic API). يمكن تحميل تقريره report.json هنا أيضًا. لا يلزم أي منهما لاستخدام الموقع.",
    r6: "لا تعطي الواجهات المفتوحة سبب السحب، لذا فأي سحب يجعل R1 «مراجعة» لا «نعم»، ويقرأ المراجع الإشعار.",
    find_h: "ابحث عن باحث", search: "بحث", stop: "إيقاف", screen: "فحص هذا الملف",
    find_p: "يستعلم متصفحك من OpenAlex وCrossref وSemantic Scholar مباشرة، بلا خادم ولا مفتاح API، وتبقى النتائج على هذا الجهاز. البحث بالاسم يعرض المرشحين فقط: تأكد من الشخص الصحيح عبر الجهة والتخصص وORCID.",
    none_found: "لم يُعثر على ملف مطابق في OpenAlex.", searching: "جارٍ البحث…", works: "عمل", cites: "استشهاد",
    screened: "اكتمل الفحص. حُسبت 10 معايير؛ قدّر المعايير الـ13 الموسومة «يحتاج مراجعًا» من الأدلة المعروضة تحت كل منها.",
    evidence: "الأدلة", judge_note: "معيار تقديري: ضع الدرجة من الأدلة أدناه.", llmd: "مسودة Claude", stopped: "توقف الفحص.",
    r1: "تُحدَّد الهوية عبر ORCID أو معرّف OpenAlex، والبحث بالاسم يعرض المرشحين فقط لتؤكد أنت.",
    r2: "تُطابَق حالات السحب والإشعارات مع معرّفات DOI الخاصة بالشخص، لا باسم العائلة.",
    r3: "مؤشرات الفرز (السرعة، التركّز، التأليف خارج التخصص) لا تنزل آليًا عن 1؛ الصفر يتطلب دليلًا موثقًا.",
    r4: "يتحقق الوكيل مما إذا كان ملف OpenAlex يخلط بين أشخاص متشابهي الأسماء، ويعرض الملفات الأخرى بالاسم نفسه (الإشارة R7).",
    r5: "كل درجة موسومة: محسوبة أو تحتاج مراجعًا. وحتى تُضبط الـ23 كلها تظهر النتيجة «غير مكتمل» مع نطاقها المحتمل لا حكمًا.",
    m_run: "تشغيل وكيل بايثون (اختياري)", m_out: "المخرجات: report.json (حمّله في تبويب التقييم) وreport.html والمصنف الأصلي معبّأً، في مجلد reports محلي.",
    m_lim: "القيود", l1: "لقواعد البيانات الببليومترية ثغرات وأخطاء في تمييز المؤلفين.", l2: "PubPeer يحجب الزواحف، فيجب أن يقرأه شخص.",
    l3: "قوائم المجلات المفترسة محل خلاف؛ مؤشرات أوعية النشر استدلالية.", l4: "افصل دائمًا بين «ما يشبه الشبهة» و«الشبهة المُثبتة» عند كتابة النتيجة.",
    foot: "أداة فرز لقرارات التوظيف والترقية والتعاون والتحكيم، وليست حكمًا بسوء السلوك.",
    weight: "الوزن", notes: "الملاحظات والأدلة", how: "طريقة التحقق", anchors: "مرتكزات الدرجة", blank: "—",
    incomplete: "غير مكتمل", range: "النطاق المحتمل", neutral: "لو كانت كلها محايدة (2)",
    imported: "تم تحميل تقرير الوكيل. راجع الدرجات الموسومة قبل الاعتماد عليها.", bad: "هذا الملف ليس تقرير وكيل صالحًا.",
    auto: "محسوب", llm: "تقدير المراجع", manual: "يحتاج مراجعًا", confirm_reset: "مسح كل الدرجات والملاحظات؟",
    override: "تجاوزته الإشارة", band_of: "نطاق المعيار",
  };
  const EN = {
    weight: "weight", notes: "Notes & evidence", how: "How to check", anchors: "Score anchors", blank: "—",
    incomplete: "INCOMPLETE", range: "Possible range", neutral: "if all blanks were neutral (2)",
    imported: "Agent report loaded. Review the tagged scores before relying on them.", bad: "That file is not a valid agent report.",
    auto: "computed", llm: "reviewer judgement", llmd: "Claude draft", manual: "needs reviewer",
    screen: "Screen this profile", none_found: "No matching OpenAlex profile.", searching: "Searching…", works: "works", cites: "citations",
    screened: "Screening done. 10 criteria computed; score the 13 tagged “needs reviewer” from the evidence shown under each.",
    evidence: "Evidence", judge_note: "Judgement criterion: score it from the evidence below.", stopped: "Screening stopped.", confirm_reset: "Clear all scores and notes?",
    override: "overridden by", band_of: "Rubric band",
  };
  const VERDICT_CLASS = { "CLEAR": "v-CLEAR", "CLEAR WITH NOTES": "v-NOTES", "ENHANCED DUE DILIGENCE": "v-EDD", "DO NOT PROCEED": "v-DNP" };

  let R = null;
  let lang = localStorage.getItem("rie-lang") || "en";
  let state = load();
  const enDefaults = {};

  const t = (k) => (lang === "ar" ? AR[k] : EN[k]) ?? EN[k] ?? k;
  const nm = (o, f = "name") => (lang === "ar" && o[f + "_ar"]) || o[f];
  const verdictLabel = (v) => {
    if (lang !== "ar") return v;
    const b = R.bands.find((b) => b.verdict === v);
    if (b) return b.verdict_ar;
    if (v === "INCOMPLETE") return AR.incomplete;
    if (v.startsWith("BLOCK")) return R.override_verdict_ar;
    return v;
  };

  function load() {
    try { return JSON.parse(localStorage.getItem(KEY)) || blank(); } catch { return blank(); }
  }
  function blank() { return { who: "", criteria: {}, flags: {}, researcher: null, meta: null, evidence: {} }; }
  function save() { localStorage.setItem(KEY, JSON.stringify(state)); }

  // ---------- scoring (mirrors agent/scoring.py and the workbook formulas)
  function compute() {
    let total = 0, blankWt = 0;
    const points = {}, blanks = [];
    for (const c of R.criteria) {
      const s = state.criteria[c.id]?.score;
      if (s === null || s === undefined || s === "") { blanks.push(c.id); blankWt += c.weight; points[c.id] = 0; continue; }
      points[c.id] = Math.round(c.weight * s / 4 * 100) / 100;
      total += points[c.id];
    }
    total = Math.round(total * 100) / 100;
    const band = (x) => (R.bands.find((b) => x >= b.min) || R.bands[R.bands.length - 1]).verdict;
    const yes = R.red_flags.filter((f) => state.flags[f.id]?.value === "YES").map((f) => f.id);
    const rubricVerdict = band(total);
    const verdict = yes.length ? R.override_verdict : blanks.length ? "INCOMPLETE" : rubricVerdict;
    const neutral = Math.round((total + blankWt / 2) * 100) / 100;
    return { total, points, blanks, yes, rubricVerdict, verdict, range: { min: total, max: Math.round((total + blankWt) * 100) / 100, neutral, neutralBand: band(neutral) } };
  }

  // ---------- rubric tab
  function renderRubric() {
    $("#principle").textContent = R.key_principle;
    $("#scale").innerHTML = ["4", "3", "2", "1", "0"].map((k) => `<li><b>${k}</b> = ${esc(R.scale[k])}</li>`).join("");
    $("#bands").innerHTML = R.bands.map((b, i) => {
      const hi = i === 0 ? 100 : R.bands[i - 1].min - 1;
      return `<li><span class="pill ${VERDICT_CLASS[b.verdict]}">${b.min}–${hi}</span><span><b>${esc(verdictLabel(b.verdict))}</b> · ${esc(b.meaning)}</span></li>`;
    }).join("") + `<li><span class="pill v-BLOCK">R1–R7</span><span><b>${esc(verdictLabel(R.override_verdict))}</b></span></li>`;
    $("#rubric-domains").innerHTML = R.domains.map((d) => {
      const cs = R.criteria.filter((c) => c.domain === d.id);
      const wt = cs.reduce((a, c) => a + c.weight, 0);
      return `<section class="domain"><div class="domain-h"><h2>${d.id}. ${esc(nm(d))}</h2><span class="muted">${wt} pts</span></div>` +
        cs.map((c) => `<div class="crit"><div class="id">${c.id}</div><div><b>${esc(nm(c))}</b>${methodTag(c.method)}
          <div class="anchors">${["4", "2", "0"].map((k) => `<div class="anchor a${k}"><b>${k}</b>${esc(c.anchors[k] || "")}</div>`).join("")}</div>
          <div class="small muted"><b>${t("how")}:</b> ${esc(c.evidence)}</div></div>
          <div class="wt">${c.weight}<small>${t("weight")}</small></div></div>`).join("") + `</section>`;
    }).join("");
    $("#rubric-flags").innerHTML = R.red_flags.map((f) => `<div class="flag"><div class="fid">${f.id}</div><div>${esc(lang === "ar" ? f.text_ar : f.text)}${lang === "ar" ? `<div class="fnote">${esc(f.text)}</div>` : ""}</div><div></div></div>`).join("");
    $("#sources").innerHTML = `<tr><th>Check</th><th>Tool / source</th><th>How</th><th>Pitfalls</th></tr>` +
      R.evidence_sources.map((s) => `<tr><td><b>${esc(s.check)}</b></td><td>${esc(s.tool)}</td><td>${esc(s.how)}</td><td>${esc(s.pitfalls)}</td></tr>`).join("");
    $("#auto-list").innerHTML = R.criteria.filter((c) => c.method === "auto").map((c) => `<li><b>${c.id}</b> ${esc(nm(c))}</li>`).join("");
    $("#llm-list").innerHTML = R.criteria.filter((c) => c.method === "llm").map((c) => `<li><b>${c.id}</b> ${esc(nm(c))}</li>`).join("");
  }
  const methodTag = (m) => m === "auto" ? `<span class="tagm">${t("auto")}</span>` : m === "llm" ? `<span class="tagm llm">${t("llm")}</span>` : m === "llm-draft" ? `<span class="tagm llm">${t("llmd")}</span>` : m === "manual-needed" ? `<span class="tagm manual">${t("manual")}</span>` : "";

  // ---------- score tab
  function renderForm() {
    $("#who").value = state.who || "";
    $("#form").innerHTML = R.domains.map((d) => `<h2>${d.id}. ${esc(nm(d))}</h2>` + R.criteria.filter((c) => c.domain === d.id).map((c) => {
      const v = state.criteria[c.id] || {};
      const cur = v.score === undefined || v.score === null ? "" : String(v.score);
      const opts = ["", "0", "1", "2", "3", "4"].map((s) => `<label class="${s === "" ? "sx" : "s" + s}" title="${s === "" ? "blank" : esc(c.anchors[s] || R.scale[s])}"><input type="radio" name="s-${c.id}" value="${s}" ${cur === s ? "checked" : ""}><span>${s === "" ? t("blank") : s}</span></label>`).join("");
      return `<div class="srow ${v.needs_review ? "review" : ""}" data-id="${c.id}">
        <div class="srow-h"><div class="nm"><span class="id">${c.id}</span>${esc(nm(c))} <span class="small muted">· ${t("weight")} ${c.weight}</span>${methodTag(v.method)}</div>
        <div class="seg" role="radiogroup" aria-label="${esc(c.name)}">${opts}</div></div>
        ${evidenceBlock(c.id)}
        <details><summary>${t("anchors")}</summary>${["4", "2", "0"].map((k) => `<div><b>${k}</b> = ${esc(c.anchors[k] || "")}</div>`).join("")}<div class="muted"><b>${t("how")}:</b> ${esc(c.evidence)}</div></details>
        <textarea aria-label="${t("notes")} ${c.id}" placeholder="${t("notes")}">${esc(v.note || "")}</textarea></div>`;
    }).join("")).join("");
    $("#flag-form").innerHTML = R.red_flags.map((f) => {
      const v = state.flags[f.id] || { value: "UNCHECKED" };
      return `<div class="flag ${v.value}" data-flag="${f.id}"><div class="fid">${f.id}</div><div>${esc(lang === "ar" ? f.text_ar : f.text)}${v.note ? `<div class="fnote">${esc(v.note)}</div>` : ""}</div>
        <select aria-label="${f.id}">${FLAG_VALUES.map((x) => `<option ${x === v.value ? "selected" : ""}>${x}</option>`).join("")}</select></div>`;
    }).join("");
    update();
  }

  function evidenceBlock(id) {
    const e = (state.evidence || {})[id];
    if (!e) return "";
    const lines = (e.lines || []).map((l) => `<li>${esc(l)}</li>`).join("");
    const table = e.table && e.table.length ? `<table class="evt">${e.table.map((r) => `<tr>${r.map((x) => `<td>${esc(x)}</td>`).join("")}</tr>`).join("")}</table>` : "";
    const links = (e.links || []).map(([l, u]) => /^https:\/\//.test(u) ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(l)}</a>` : "").join("");
    return `<details class="evid" open><summary>${t("evidence")}</summary><ul>${lines}</ul>${table}${links ? `<div class="evl">${links}</div>` : ""}</details>`;
  }

  function update() {
    const r = compute();
    $("#total").textContent = r.total;
    $("#meter-fill").style.width = r.total + "%";
    const mr = $("#meter-range");
    if (r.blanks.length && !r.yes.length) { mr.style.display = "block"; mr.style.insetInlineStart = r.range.min + "%"; mr.style.width = (r.range.max - r.range.min) + "%"; } else mr.style.display = "none";
    const v = $("#verdict");
    v.textContent = verdictLabel(r.verdict);
    v.className = "verdict " + (r.yes.length ? "v-BLOCK" : r.blanks.length ? "v-INC" : VERDICT_CLASS[r.verdict]);
    let sub = "";
    if (r.yes.length) sub = `${t("band_of")}: ${verdictLabel(r.rubricVerdict)} · ${t("override")} ${r.yes.join(", ")}`;
    else if (r.blanks.length) sub = `${t("range")} ${r.range.min}–${r.range.max}; ${t("neutral")}: ${r.range.neutral} → ${verdictLabel(r.range.neutralBand)}`;
    $("#verdict-sub").textContent = sub;
    $("#n-scored").textContent = `${R.criteria.length - r.blanks.length} / ${R.criteria.length}`;
    $("#n-review").textContent = Object.values(state.criteria).filter((c) => c.needs_review).length + R.red_flags.filter((f) => state.flags[f.id]?.value === "REVIEW").length;
    $("#domain-bars").innerHTML = R.domains.map((d) => {
      const cs = R.criteria.filter((c) => c.domain === d.id);
      const wt = cs.reduce((a, c) => a + c.weight, 0), got = cs.reduce((a, c) => a + r.points[c.id], 0);
      return `<div class="dbar"><div class="t"><span>${d.id} ${esc(nm(d))}</span><span>${Math.round(got * 100) / 100}/${wt}</span></div><div class="b"><i style="width:${got / wt * 100}%"></i></div></div>`;
    }).join("");
    $$("#flag-form .flag").forEach((el) => { el.className = "flag " + (state.flags[el.dataset.flag]?.value || "UNCHECKED"); });
    return r;
  }

  function bindForm() {
    $("#form").addEventListener("change", (e) => {
      const row = e.target.closest(".srow"); if (!row || e.target.type !== "radio") return;
      const c = state.criteria[row.dataset.id] ||= {};
      c.score = e.target.value === "" ? null : Number(e.target.value);
      if (c.method && c.method !== "manual") { c.method = "reviewed"; c.needs_review = false; row.classList.remove("review"); }
      save(); update();
    });
    $("#form").addEventListener("input", (e) => {
      if (e.target.tagName !== "TEXTAREA") return;
      const id = e.target.closest(".srow").dataset.id;
      (state.criteria[id] ||= {}).note = e.target.value; save();
    });
    $("#flag-form").addEventListener("change", (e) => {
      const id = e.target.closest(".flag").dataset.flag;
      state.flags[id] = { ...(state.flags[id] || {}), value: e.target.value }; save(); update();
    });
    $("#who").addEventListener("input", (e) => { state.who = e.target.value; save(); });
    $("#import").addEventListener("change", onImport);
    $("#lookup").addEventListener("submit", onSearch);
    $("#cands").addEventListener("click", onScreen);
    $("#stop").addEventListener("click", () => ctrl && ctrl.abort());
    $("#export").addEventListener("click", onExport);
    $("#print").addEventListener("click", () => window.print());
    $("#reset").addEventListener("click", () => { if (confirm(t("confirm_reset"))) { state = blank(); save(); renderForm(); msg(""); } });
  }

  function msg(text, cls = "") { const m = $("#import-msg"); m.hidden = !text; m.className = "msg " + cls; m.innerHTML = text; }

  function onImport(e) {
    const f = e.target.files[0]; if (!f) return;
    const rd = new FileReader();
    rd.onload = () => {
      try {
        const rep = JSON.parse(rd.result);
        if (rep.schema !== "rie-report/1" || !rep.criteria || !rep.flags) throw new Error("schema");
        applyReport(rep);
        const idn = (rep.identity?.notes || []).map((n) => `<br><b>R7:</b> ${esc(n)}`).join("");
        msg(`${t("imported")}${rep.summary ? `<br>${esc(rep.summary)}` : ""}${idn}`, idn ? "warn" : "");
      } catch { msg(t("bad"), "err"); }
      e.target.value = "";
    };
    rd.readAsText(f);
  }

  function applyReport(rep) {
        const crit = {};
        for (const c of R.criteria) {
          const v = rep.criteria[c.id];
          if (!v) continue;
          const s = v.score === null || v.score === undefined ? null : Math.max(0, Math.min(4, Number(v.score)));
          crit[c.id] = { score: s, note: v.note || "", method: v.method, needs_review: !!v.needs_review };
        }
        const flags = {};
        for (const fl of R.red_flags) { const v = rep.flags[fl.id]; if (v) flags[fl.id] = { value: FLAG_VALUES.includes(v.value) ? v.value : "UNCHECKED", note: v.note || "" }; }
        const r = rep.researcher || {};
        state = { who: [r.name, r.orcid && r.orcid.replace("https://orcid.org/", "ORCID ")].filter(Boolean).join(" · "), criteria: crit, flags, researcher: r,
          meta: { generated: rep.generated, tool_version: rep.tool_version, llm: rep.llm, source: rep.source }, evidence: rep.evidence || {} };
        save(); renderForm();
  }

  // ---------- in-browser lookup and screening (screen.js)
  let ctrl = null;
  function progress(text) { const p = $("#progress"); p.hidden = !text; p.textContent = text || ""; }
  function candCard(a) {
    const inst = (a.last_known_institutions || []).slice(0, 2).map((i) => i.display_name).join(", ");
    const topics = (a.topics || []).slice(0, 2).map((x) => x.display_name).join(" · ");
    const orcid = a.orcid ? RIE.short(a.orcid) : "";
    return `<div class="cand"><div><b>${esc(a.display_name)}</b> <span class="small muted">${esc(RIE.short(a.id))}${orcid ? " · ORCID " + esc(orcid) : ""}</span>
      <div class="small">${esc(inst || "—")}</div><div class="small muted">${a.works_count} ${t("works")} · ${a.cited_by_count} ${t("cites")}${topics ? " · " + esc(topics) : ""}</div></div>
      <button type="button" class="btn" data-aid="${esc(RIE.short(a.id))}">${t("screen")}</button></div>`;
  }
  async function onSearch(e) {
    e.preventDefault();
    const qv = $("#q").value.trim(); if (!qv || ctrl) return;
    $("#cands").innerHTML = ""; msg(""); progress(t("searching"));
    try {
      if (RIE.parseId(qv)) {
        const a = await RIE.resolveAuthor(qv);
        progress("");
        $("#cands").innerHTML = a ? candCard(a) : `<p class="small">${t("none_found")}</p>`;
      } else {
        const list = await RIE.findAuthors(qv, 8);
        progress("");
        $("#cands").innerHTML = list.length ? list.map(candCard).join("") : `<p class="small">${t("none_found")}</p>`;
      }
    } catch (err) { progress(""); msg(esc(err.message), "err"); }
  }
  async function onScreen(e) {
    const b = e.target.closest("button[data-aid]"); if (!b || ctrl) return;
    ctrl = new AbortController();
    $("#stop").hidden = false; $$("#cands button").forEach((x) => (x.disabled = true)); msg("");
    try {
      const author = await RIE.resolveAuthor(b.dataset.aid, { signal: ctrl.signal });
      const rep = await RIE.run(author, { log: progress, signal: ctrl.signal });
      for (const c of R.criteria) if (!rep.criteria[c.id]) rep.criteria[c.id] = { score: null, note: "", method: "manual-needed", needs_review: true };
      for (const f of R.red_flags) if (!rep.flags[f.id]) rep.flags[f.id] = { value: "UNCHECKED", note: "" };
      applyReport(rep);
      $("#cands").innerHTML = ""; progress("");
      const idn = (rep.identity?.notes || []).map((n) => `<br><b>R7:</b> ${esc(n)}`).join("");
      msg(t("screened") + idn, idn ? "warn" : "");
    } catch (err) {
      msg(err.name === "AbortError" ? t("stopped") : esc(err.message), "err");
      progress("");
    } finally {
      ctrl = null; $("#stop").hidden = true; $$("#cands button").forEach((x) => (x.disabled = false));
    }
  }

  function onExport() {
    const r = compute();
    const out = { schema: "rie-report/1", generated: new Date().toISOString().slice(0, 19), source: "website", reviewer_label: state.who,
      researcher: state.researcher, criteria: state.criteria, flags: state.flags,
      result: { total: r.total, rubric_verdict: r.rubricVerdict, verdict: r.verdict, flags_yes: r.yes, blank: r.blanks, range: r.range }, agent: state.meta };
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(out, null, 2)], { type: "application/json" }));
    a.download = "integrity-screen.json"; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  // ---------- tabs & language
  function showTab(name) {
    $$("nav button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === name)));
    $$(".tab").forEach((s) => (s.hidden = s.id !== "tab-" + name));
    history.replaceState(null, "", "#" + name);
  }
  function applyLang() {
    document.documentElement.lang = lang; document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    $$("[data-i18n]").forEach((el) => {
      const k = el.dataset.i18n;
      if (!(k in enDefaults)) enDefaults[k] = el.innerHTML;
      el.innerHTML = lang === "ar" && AR[k] ? esc(AR[k]) : enDefaults[k];
    });
    $("#lang").textContent = lang === "ar" ? "English" : "العربية";
    renderRubric(); renderForm();
  }

  fetch("rubric.json").then((r) => r.json()).then((rub) => {
    R = rub;
    $$("nav button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
    $("#lang").addEventListener("click", () => { lang = lang === "ar" ? "en" : "ar"; localStorage.setItem("rie-lang", lang); applyLang(); });
    bindForm(); applyLang();
    showTab(["rubric", "score", "method"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "rubric");
  });
})();
