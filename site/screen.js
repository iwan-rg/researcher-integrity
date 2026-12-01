/* In-browser screening: the same checks as agent/metrics.py, run against public APIs from the visitor's browser.
   OpenAlex, Crossref and Semantic Scholar allow cross-origin requests, so no server and no API key are needed.
   Nothing is sent anywhere except the API queries themselves, and nothing is stored except in this browser. */
(() => {
  "use strict";
  const OA = "https://api.openalex.org";
  const CR = "https://api.crossref.org/works";
  const S2 = "https://api.semanticscholar.org/graph/v1/paper";
  const YEAR = new Date().getFullYear();
  const WORK_FIELDS = "id,doi,title,publication_year,type,cited_by_count,is_retracted,authorships,primary_location,primary_topic,open_access";
  const CITER_FIELDS = "id,authorships,primary_location";

  const short = (id) => String(id || "").split("/").pop();
  const normDoi = (d) => String(d || "").trim().toLowerCase().replace(/^https?:\/\/(dx\.)?doi\.org\//, "");
  const doiOf = (w) => normDoi(w.doi) || null;
  const pct = (x) => Math.round(x * 100) + "%";
  const venueOf = (w) => ((w.primary_location || {}).source || {});
  const fieldOf = (w) => (((w.primary_topic || {}).field || {}).display_name) || null;
  const mineIn = (w, aid) => (w.authorships || []).find((a) => short((a.author || {}).id) === aid);
  const res = (score, note, extra = {}) => ({ score, note, method: "auto", needs_review: !!extra.needs_review, evidence: extra.evidence || null });
  const counter = () => new Map();
  const inc = (m, k, n = 1) => m.set(k, (m.get(k) || 0) + n);
  const top = (m, n) => [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, n);
  const sum = (m) => [...m.values()].reduce((a, b) => a + b, 0);

  function nameTokens(name) {
    return String(name || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().split(/[^a-z]+/).filter((t) => t.length > 1);
  }

  // ---------------------------------------------------------------- HTTP with pacing, retry and a session cache
  const last = {}, memo = new Map();
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  let calls = 0;
  async function getJSON(url, { gap = 120, tries = 4, signal } = {}) {
    if (memo.has(url)) return memo.get(url);
    const host = new URL(url).host;
    for (let i = 0; i < tries; i++) {
      const wait = (last[host] || 0) + gap - Date.now();
      if (wait > 0) await sleep(wait);
      last[host] = Date.now();
      if (signal?.aborted) throw new DOMException("stopped", "AbortError");
      let r;
      try { r = await fetch(url, { signal }); calls++; } catch (e) { if (e.name === "AbortError") throw e; await sleep(1500 * (i + 1)); continue; }
      if (r.status === 404) { memo.set(url, null); return null; }
      if (r.status >= 500) { await sleep(2000 * (i + 1)); continue; }
      if (r.status === 429) {
        const body = await r.json().catch(() => ({}));
        const budget = /budget|credit|limit/i.test(JSON.stringify(body)) && host.includes("openalex");
        if (budget && r.headers.get("x-ratelimit-remaining-usd") === "0") throw new Error(
          "OpenAlex's free daily budget for your network is used up (it is shared by everyone on the same IP address). It resets within 24 hours; try again later or from another network.");
        await sleep(2000 * (i + 1)); continue;
      }
      if (!r.ok) {
        const body = await r.json().catch(() => ({}));
        throw new Error(`${host} answered ${r.status}${body.message ? ": " + String(body.message).split(". An AI agent")[0] : ""}`);
      }
      const j = await r.json();
      memo.set(url, j);
      return j;
    }
    throw new Error(`${host} is not responding (rate limit or outage). Try again in a few minutes.`);
  }
  const q = (base, params) => base + "?" + new URLSearchParams(params).toString();

  // ---------------------------------------------------------------- OpenAlex
  function parseId(input) {
    const s = String(input || "").trim();
    const orcid = s.match(/(\d{4}-\d{4}-\d{4}-\d{3}[\dXx])/);
    if (orcid) return { kind: "orcid", path: "orcid:" + orcid[1].toUpperCase() };
    const a = s.match(/^(?:https?:\/\/(?:api\.)?openalex\.org\/(?:authors\/)?)?(A\d{5,})$/i);
    if (a) return { kind: "openalex", path: a[1].toUpperCase() };
    return null;
  }
  const AUTHOR_SELECT = "id,display_name,display_name_alternatives,orcid,works_count,cited_by_count,summary_stats,counts_by_year,affiliations,last_known_institutions,topics";
  async function resolveAuthor(input, opts) {
    const p = parseId(input);
    if (!p) return null;
    return getJSON(q(`${OA}/authors/${p.path}`, { select: AUTHOR_SELECT }), opts);
  }
  async function findAuthors(name, n = 10, opts) {
    const d = await getJSON(q(`${OA}/authors`, { search: name, per_page: n, select: "id,display_name,orcid,works_count,cited_by_count,last_known_institutions,topics,summary_stats" }), opts);
    return d ? d.results : [];
  }
  // Page-number paging: OpenAlex now requires an API key for cursor paging past page 1 (401), while
  // page=N works keyless up to 10,000 records. Caps here stay far below that.
  async function paged(filter, select, cap, opts) {
    let out = [];
    for (let page = 1; out.length < cap && page * 200 <= 10000; page++) {
      const d = await getJSON(q(`${OA}/works`, { filter, select, per_page: 200, page }), opts);
      if (!d || !d.results.length) break;
      out = out.concat(d.results);
      if (out.length >= d.meta.count) break;
    }
    return out.slice(0, cap);
  }
  async function sources(ids, opts) {
    const out = {};
    for (let i = 0; i < ids.length; i += 50) {
      const d = await getJSON(q(`${OA}/sources`, { filter: "openalex_id:" + ids.slice(i, i + 50).join("|"), per_page: 50,
        select: "id,display_name,type,works_count,is_in_doaj,is_core,host_organization_name" }), opts);
      for (const s of (d || {}).results || []) out[short(s.id)] = s;
    }
    return out;
  }
  async function venueRetractions(ids, opts) {
    const out = {};
    for (let i = 0; i < ids.length; i += 50) {
      const d = await getJSON(q(`${OA}/works`, { filter: `primary_location.source.id:${ids.slice(i, i + 50).join("|")},is_retracted:true`, group_by: "primary_location.source.id", per_page: 200 }), opts);
      for (const g of (d || {}).group_by || []) out[short(g.key)] = g.count;
    }
    return out;
  }

  // ---------------------------------------------------------------- Crossref notices on own DOIs
  async function notices(dois, opts) {
    const list = [...new Set(dois.map((d) => d.toLowerCase()))].sort();
    const out = [];
    for (let i = 0; i < list.length; i += 25) {
      const part = list.slice(i, i + 25), set = new Set(part);
      const d = await getJSON(q(CR, { filter: part.map((x) => "updates:" + x).join(","), rows: 1000, select: "DOI,update-to,title" }), { ...opts, gap: 250 });
      for (const it of ((d || {}).message || {}).items || []) {
        for (const u of it["update-to"] || []) {
          const tgt = (u.DOI || "").toLowerCase();
          if (set.has(tgt)) out.push({ target_doi: tgt, type: (u.type || "").toLowerCase().replace(/_/g, "-"), notice_doi: it.DOI, source: u.source || "publisher", date: ((u.updated || {})["date-time"] || "").slice(0, 10) });
        }
      }
    }
    const seen = new Set();
    return out.filter((n) => { const k = n.target_doi + "|" + n.type; if (seen.has(k)) return false; seen.add(k); return true; });
  }

  async function s2Citers(doi, opts) {
    const d = await getJSON(q(`${S2}/DOI:${doi}/citations`, { fields: "authors", limit: 1000 }), { ...opts, gap: 1100, tries: 2 });
    return ((d || {}).data || []).map((c) => c.citingPaper).filter(Boolean);
  }

  // ---------------------------------------------------------------- criteria (ports of agent/metrics.py)
  function context(author, works) {
    const aid = short(author.id);
    const recent = works.filter((w) => (w.publication_year || 0) >= YEAR - 5);
    const papers = counter(), names = {};
    for (const w of recent) for (const a of w.authorships || []) {
      const c = short((a.author || {}).id);
      if (c && c !== aid) { inc(papers, c); names[c] = a.author.display_name; }
    }
    const thresh = Math.max(2, Math.round(0.15 * recent.length));
    const cluster = new Set([...papers.entries()].filter(([, n]) => n >= thresh).map(([c]) => c));
    return { aid, recent, papers, names, cluster, clusterNames: [...cluster].map((c) => names[c]) };
  }

  function formalRecord(author, works, ns) {
    const dois = works.map(doiOf).filter(Boolean);
    const byDoi = Object.fromEntries(works.filter(doiOf).map((w) => [doiOf(w), w]));
    const retracted = {};
    for (const w of works) if (w.is_retracted) retracted[doiOf(w) || w.id] = { title: w.title, year: w.publication_year, sources: ["openalex"] };
    for (const n of ns) if (["retraction", "withdrawal", "removal"].includes(n.type)) {
      const w = byDoi[n.target_doi] || {};
      const r = (retracted[n.target_doi] ||= { title: w.title, year: w.publication_year, sources: [] });
      r.sources.push("crossref:" + n.source); r.notice_doi = n.notice_doi;
    }
    // Reasons are not in the open APIs, so every retraction is "reason not established" until a reviewer reads the notice.
    const unknown = Object.keys(retracted);
    const profile = new Set(nameTokens(author.display_name));
    for (const alt of author.display_name_alternatives || []) nameTokens(alt).forEach((t) => profile.add(t));
    const ambiguous = unknown.filter((doi) => {
      const w = byDoi[doi]; if (!w) return false;
      const mine = (w.authorships || []).filter((a) => short((a.author || {}).id) === short(author.id));
      const given = nameTokens(mine.map((a) => a.raw_author_name || a.author.display_name || "").join(" "))[0];
      return !mine.length || (given && !profile.has(given));
    });
    const share = dois.length / Math.max(1, works.length);
    const list = unknown.map((d) => ({ doi: d, ...retracted[d] }));
    const s11 = unknown.length
      ? res(1, `${unknown.length} retraction(s) on own DOIs: ${unknown.join(", ")}. The open APIs do not give the reason; read each notice (and the Retraction Watch Database) before scoring. 0 if any was for misconduct.`, { needs_review: true, evidence: { retractions: list } })
      : res(share >= 0.8 ? 4 : 3, `No retractions on the ${dois.length} DOIs attributed to this profile (Crossref update notices incl. Retraction Watch, OpenAlex is_retracted). Matched by DOI, not by name.` + (share >= 0.8 ? "" : ` Only ${pct(share)} of works have DOIs, so coverage is partial.`));
    const eoc = ns.filter((n) => n.type.includes("concern"));
    const corr = ns.filter((n) => ["correction", "erratum", "corrigendum", "addendum"].includes(n.type));
    const ev12 = { evidence: { expressions_of_concern: eoc, corrections: corr } };
    let s12;
    if (eoc.length >= 2) s12 = res(0, `${eoc.length} expressions of concern on own papers.`, ev12);
    else if (eoc.length === 1) s12 = res(1, "1 expression of concern on own papers" + (corr.length ? ` and ${corr.length} correction(s).` : "."), { ...ev12, needs_review: true });
    else if (!corr.length) s12 = res(4, `No corrections or expressions of concern on ${dois.length} DOIs (Crossref).`, ev12);
    else if (corr.length >= 3 && corr.length / Math.max(1, dois.length) > 0.05) s12 = res(1, `${corr.length} corrections across ${dois.length} DOIs (>5%); check whether they touch core results.`, { ...ev12, needs_review: true });
    else if (corr.length === 1 && dois.length >= 20) s12 = res(3, `1 correction across ${dois.length} DOIs (${corr[0].target_doi}).`, ev12);
    else s12 = res(2, `${corr.length} isolated correction(s): ${corr.map((c) => c.target_doi).join(", ")}`, ev12);
    return {
      crit: { "1.1": s11, "1.2": s12 },
      flags: {
        R1: unknown.length ? { value: "REVIEW", note: "Retraction reason not established: " + unknown.join(", ") + ". YES only if a notice gives misconduct." } : { value: "NO", note: "No retraction on own DOIs." },
        R7: ambiguous.length ? { value: "REVIEW", note: "Author name on these adverse records does not match the profile's given name: " + ambiguous.join(", ") } : { value: "NO", note: "Identity fixed by ORCID/OpenAlex ID; adverse records matched by DOI." },
      },
      retractions: list,
    };
  }

  async function identityCheck(author, works, opts) {
    const aid = short(author.id), parent = works.map((_, i) => i);
    const root = (i) => { while (parent[i] !== i) { parent[i] = parent[parent[i]]; i = parent[i]; } return i; };
    const first = {};
    works.forEach((w, i) => (w.authorships || []).forEach((a) => {
      const c = short((a.author || {}).id); if (!c || c === aid) return;
      if (c in first) parent[root(i)] = root(first[c]); else first[c] = i;
    }));
    const groups = {};
    works.forEach((w, i) => (groups[root(i)] ||= []).push(w));
    const comps = Object.values(groups).sort((a, b) => b.length - a.length).filter((g) => g.length >= 3).map((g) => {
      const f = counter(); g.forEach((w) => fieldOf(w) && inc(f, fieldOf(w)));
      const ys = g.map((w) => w.publication_year || 0);
      return { works: g.length, years: `${Math.min(...ys)}–${Math.max(...ys)}`, top_fields: top(f, 2).map(([k]) => k), example: (g[0].title || "").slice(0, 90) };
    });
    const split = comps.length >= 2 && !comps[0].top_fields.some((x) => comps[1].top_fields.includes(x));
    const toks = nameTokens(author.display_name), namesakes = [];
    if (toks.length >= 2) {
      for (const c of await findAuthors(author.display_name, 10, opts)) {
        const ct = nameTokens(c.display_name);
        if (short(c.id) !== aid && ct.length && ct[0] === toks[0] && ct[ct.length - 1] === toks[toks.length - 1])
          namesakes.push({ id: short(c.id), name: c.display_name, works: c.works_count, institution: ((c.last_known_institutions || [])[0] || {}).display_name || "" });
      }
    }
    const notes = [];
    if (split) notes.push(`Profile has ${comps.length} disconnected co-author communities in different fields (${comps.slice(0, 3).map((c) => c.years + ": " + c.top_fields.join("/")).join("; ")}): it may merge namesakes.`);
    if (namesakes.length) notes.push("Other OpenAlex profiles with the same given name and surname: " + namesakes.map((n) => `${n.name} (${n.id}, ${n.works} works, ${n.institution || "no affiliation"})`).join("; ") + ". The person's record may be split across profiles.");
    return { split_profile: split, components: comps, namesakes, notes };
  }

  function velocity(author, works) {
    const ys = Object.fromEntries((author.counts_by_year || []).map((c) => [c.year, c.cited_by_count]));
    const lifetime = author.cited_by_count || works.reduce((a, w) => a + (w.cited_by_count || 0), 0);
    const recent = (ys[YEAR] || 0) + (ys[YEAR - 1] || 0);
    const share = lifetime ? recent / lifetime : 0;
    const firstY = works.length ? Math.min(...works.map((w) => w.publication_year || YEAR)) : YEAR;
    const series = []; for (let y = YEAR - 6; y <= YEAR; y++) series.push(ys[y] || 0);
    const base = `Citations/yr ${series.join("→")} (${YEAR - 6}–${YEAR}); ${pct(share)} of ${lifetime} lifetime citations fall in ${YEAR - 1}–${YEAR}.`;
    if (lifetime < 30) return res(2, base + " Too few citations to judge velocity.");
    const young = YEAR - firstY <= 3;
    const s = share < 0.35 ? 4 : share < 0.45 ? 3 : (share < 0.55 || young) ? 2 : 1;
    let note = base + (young && share >= 0.45 ? " Early-career record, so a recent surge is expected." : "");
    if (s === 1) note += " Majority of lifetime citations are recent; lower to 0 only if no career explanation exists.";
    return res(s, note, { needs_review: s <= 1 });
  }

  function concentration(works) {
    const sorted = [...works].sort((a, b) => (b.cited_by_count || 0) - (a.cited_by_count || 0));
    const total = sorted.reduce((a, w) => a + (w.cited_by_count || 0), 0);
    if (total < 30) return res(2, `Only ${total} citations in total; concentration not meaningful.`);
    const c = sorted.map((w) => w.cited_by_count || 0);
    const top2 = (c[0] + (c[1] || 0)) / total, top3 = (c[0] + (c[1] || 0) + (c[2] || 0)) / total;
    const note = `Top-3 papers hold ${pct(top3)} of ${total} citations (top-2 ${pct(top2)}).`;
    if (top2 > 0.5) return res(1, note + " Over half in 1–2 papers.", { needs_review: true });
    if (top3 > 0.5) return res(1, note, { needs_review: true });
    return res(top3 >= 0.4 ? 2 : top3 >= 0.3 ? 3 : 4, note);
  }

  async function ringTest(author, works, ctx, opts, log) {
    const aid = ctx.aid, cluster = new Set([...ctx.cluster, aid]);
    const key = (n) => { const t = nameTokens(n); return t.length ? t[t.length - 1] + "|" + t[0] : ""; };
    const clusterKeys = new Set([...ctx.clusterNames, author.display_name].map(key));
    const tops = [...works].sort((a, b) => (b.cited_by_count || 0) - (a.cited_by_count || 0)).filter((w) => (w.cited_by_count || 0) >= 10).slice(0, 3);
    const per = [], venues = counter(), countries = counter();
    let all = 0;
    for (const [i, w] of tops.entries()) {
      log(`Ring test: citers of top paper ${i + 1}/${tops.length} (${w.cited_by_count} citations)…`);
      const citers = await paged("cites:" + short(w.id), CITER_FIELDS, 1000, opts);
      let self = 0, clus = 0;
      for (const c of citers) {
        const ids = new Set((c.authorships || []).map((a) => short((a.author || {}).id)));
        if (ids.has(aid)) self++;
        if ([...ids].some((x) => cluster.has(x))) clus++;
        const v = venueOf(c).display_name; if (v) inc(venues, v);
        for (const a of c.authorships || []) for (const cc of a.countries || []) inc(countries, cc);
      }
      const row = { title: w.title, doi: doiOf(w), cited_by_count: w.cited_by_count, citers_openalex: citers.length, self, cluster: clus, cluster_share: citers.length ? clus / citers.length : null };
      if (doiOf(w) && citers.length < 0.6 * (w.cited_by_count || 0)) {
        try {
          const sp = await s2Citers(doiOf(w), opts);
          const hits = sp.filter((p) => (p.authors || []).some((a) => clusterKeys.has(key(a.name)))).length;
          Object.assign(row, { citers_s2: sp.length, cluster_s2: hits, cluster_share_s2: sp.length ? hits / sp.length : null });
        } catch (e) { if (e.name === "AbortError") throw e; row.s2_error = String(e.message).slice(0, 100); }
      }
      per.push(row); all += citers.length;
    }
    if (!tops.length || all < 10) return { r23: res(2, "Too few citing works to run the ring test."), r24: res(2, "Too few citing works to judge diversity."), r4: { value: "NO", note: "Ring test not applicable (few citers)." } };
    const worst = Math.max(...per.map((p) => Math.max(p.cluster_share || 0, p.cluster_share_s2 || 0)));
    const desc = per.map((p) => `“${(p.title || "").slice(0, 60)}”: ${p.cluster}/${p.citers_openalex} cluster-authored` + (p.citers_s2 ? ` (S2 ${p.cluster_s2}/${p.citers_s2})` : "")).join("; ");
    const s = worst >= 0.15 ? 1 : worst >= 0.10 ? 2 : worst >= 0.05 ? 3 : 4;
    const r23 = res(s, `Ring test on top ${per.length} papers — ${desc}. Highest cluster share ${pct(worst)} (cluster = ${ctx.cluster.size} frequent co-authors + self).`, { needs_review: worst >= 0.15, evidence: { cluster_roster: ctx.clusterNames, papers: per } });
    const r4 = { value: worst >= 0.20 ? "YES" : worst >= 0.15 ? "REVIEW" : "NO", note: `Highest cluster-authored citer share ${pct(worst)} (investigate at 15–20%).` };
    const nv = sum(venues), nc = sum(countries);
    const tv = nv ? top(venues, 1)[0][1] / nv : 0, tc = nc ? top(countries, 1)[0][1] / nc : 0;
    const s24 = all < 25 ? 2 : (tv > 0.3 || tc > 0.6) ? 2 : (venues.size >= 0.6 * nv && countries.size >= 15) ? 4 : 3;
    const r24 = res(s24, `${all} citing works span ${venues.size} venues and ${countries.size} countries; largest venue holds ${pct(tv)}, largest country ${pct(tc)} of author-country mentions (${top(countries, 3).map(([k]) => k).join(", ")}).`);
    return { r23, r24, r4 };
  }

  function authorPositions(ctx) {
    const pos = { first: 0, middle: 0, last: 0 };
    for (const w of ctx.recent) { const a = mineIn(w, ctx.aid); if (a) pos[a.author_position || "middle"] = (pos[a.author_position || "middle"] || 0) + 1; }
    const n = pos.first + pos.middle + pos.last;
    if (n < 5) return res(2, `Only ${n} papers in the last 5 years; position pattern not meaningful.`);
    const mid = pos.middle / n;
    const note = `Last 5 years: first ${pos.first}, last ${pos.last}, middle ${pos.middle} of ${n} papers (${pct(mid)} middle).`;
    if (mid > 0.7) return res(2, note + " Mostly middle positions; compare with stated expertise (gift authorship is not shown by this alone).", { needs_review: true });
    return res(mid > 0.5 ? 3 : 4, note);
  }

  function coauthorCluster(ctx) {
    const recent = ctx.recent;
    if (recent.length < 5) return res(2, `Only ${recent.length} recent papers; cluster analysis not meaningful.`);
    const fieldsWith = {};
    for (const w of recent) {
      const f = fieldOf(w); if (!f) continue;
      for (const a of w.authorships || []) { const c = short((a.author || {}).id); if (ctx.cluster.has(c)) (fieldsWith[c] ||= new Set()).add(f); }
    }
    const core = top(ctx.papers, 5).filter(([, n]) => n >= 0.4 * recent.length).map(([c]) => c);
    const spread = Math.max(0, ...core.map((c) => (fieldsWith[c] || new Set()).size));
    const names = core.map((c) => ctx.names[c]).join(", ");
    if (core.length && spread >= 4) return res(1, `Core co-authors (${names}) appear on ≥40% of recent papers spanning ${spread} OpenAlex fields.`, { needs_review: true });
    if (core.length && spread >= 3) return res(2, `One stable cluster (${names}) recurs across ${spread} fields.`);
    if (core.length) return res(3, `Stable collaborators (${names}) but within ${spread} field(s).`);
    return res(4, `No co-author appears on ≥40% of the ${recent.length} recent papers; collaborations vary.`);
  }

  async function venues(works, opts) {
    const ids = counter(); let noVenue = 0;
    for (const w of works) { const s = venueOf(w).id; if (s) inc(ids, short(s)); else noVenue++; }
    const list = [...ids.keys()];
    const recs = await sources(list, opts), retr = await venueRetractions(list, opts);
    const rows = []; let legit = 0, rated = 0, repo = 0, wr = 0, wt = 0;
    for (const [sid, n] of top(ids, ids.size)) {
      const r = recs[sid] || {};
      const ok = !!(r.is_core || r.is_in_doaj);
      if (r.type === "repository") repo += n; else { if (ok) legit += n; rated += n; }
      const rate = r.works_count ? (retr[sid] || 0) / r.works_count : null;
      if (rate !== null) { wr += rate * n; wt += n; }
      rows.push({ venue: r.display_name || sid, type: r.type, papers: n, publisher: r.host_organization_name, is_core: r.is_core, in_doaj: r.is_in_doaj, retracted: retr[sid] || 0, works: r.works_count, retraction_rate: rate });
    }
    const share = rated ? legit / rated : 0;
    const note = `${pct(share)} of ${rated} venue-attributed works are in venues that are CWTS-core or in DOAJ` + (repo ? ` (${repo} preprint-repository records not counted)` : "") + (noVenue ? `; ${noVenue} works have no venue in OpenAlex.` : ".");
    const s41 = rated < 3 ? res(2, note + " Too few to judge.") : res(share >= 0.9 ? 4 : share >= 0.7 ? 3 : share >= 0.5 ? 2 : 1, note + " Not being listed is not proof of a predatory venue; check the low-share venues by hand.", { needs_review: share < 0.5 });
    const avg = wt ? wr / wt : null;
    const hot = rows.filter((r) => (r.retraction_rate || 0) >= 0.02 && r.retracted >= 20);
    const s43 = avg === null ? res(2, "No venue retraction data.")
      : res(avg < 0.002 ? 4 : avg < 0.005 ? 3 : avg < 0.02 ? 2 : 1, `Paper-weighted retraction rate of the person's venues: ${(avg * 100).toFixed(2)}%` + (hot.length ? `; mass-retraction venues: ${hot.map((r) => r.venue).join(", ")}.` : "."), { needs_review: !!hot.length });
    return { s41, s43, rows };
  }

  // ---------------------------------------------------------------- evidence for the judgement criteria
  function topicDrift(works) {
    const by = {};
    for (const w of works) {
      const y = w.publication_year, t = w.primary_topic; if (!y || !t) continue;
      const p = `${Math.floor(y / 3) * 3}–${Math.floor(y / 3) * 3 + 2}`;
      inc((by[p] ||= counter()), `${(t.field || {}).display_name} / ${(t.subfield || {}).display_name}`);
    }
    return Object.keys(by).sort().map((p) => ({ period: p, n: sum(by[p]), topics: top(by[p], 4) }));
  }

  function judgementEvidence(author, works, ctx, ven, drift) {
    const name = author.display_name, aid = ctx.aid;
    const enc = encodeURIComponent;
    const ps = (s) => `https://www.google.com/search?q=${enc(s)}`;
    const perYear = counter(); works.forEach((w) => w.publication_year && inc(perYear, w.publication_year));
    const yrs = []; for (let y = YEAR - 6; y <= YEAR; y++) yrs.push(`${y}: ${perYear.get(y) || 0}`);
    const oaN = works.filter((w) => (w.open_access || {}).is_oa).length;
    const datasets = works.filter((w) => ["dataset", "software"].includes(w.type));
    const topVenue = ven.rows[0];
    const recentTop = [...ctx.recent].sort((a, b) => (b.cited_by_count || 0) - (a.cited_by_count || 0)).slice(0, 8);
    const affs = (author.affiliations || []).slice(0, 6).map((a) => `${a.institution.display_name} (${(a.years || []).slice(-1)[0]}–${(a.years || [])[0]})`);
    const driftLines = drift.slice(-5).map((d) => `${d.period} (${d.n}): ` + d.topics.map(([k, n]) => `${k} ${n}`).join("; "));
    const paperLinks = recentTop.filter(doiOf).slice(0, 6).map((w) => [`${(w.title || "").slice(0, 55)}… (${w.publication_year})`, "https://doi.org/" + doiOf(w)]);
    const ev = {
      "1.3": { lines: ["PubPeer blocks automated access, so read it yourself. Search by the person's name and by the DOIs of their top papers."], links: [["PubPeer: name search", `https://pubpeer.com/search?q=${enc(name)}`]] },
      "1.4": { lines: ["Look for editorial-board removals, bans or sanctions naming the person."], links: [["Retraction Watch Database", "https://retractiondatabase.org/RetractionSearch.aspx"], ["Web: sanctions", ps(`"${name}" (banned OR sanctioned OR "removed from editorial board")`)]] },
      "2.5": { lines: [`Largest venue: ${topVenue ? `${topVenue.venue} (${topVenue.papers} papers, ${topVenue.publisher || "publisher unknown"})` : "none"}.`, "Check whether those papers sit in special issues edited by co-authors."], table: ven.rows.slice(0, 8).map((r) => [r.venue, r.publisher || "", r.papers]) },
      "3.2": { lines: ["Open the most-cited recent papers and read the CRediT / author-contribution section."], links: paperLinks },
      "3.3": { lines: ["Fields and subfields of the person's papers over time (OpenAlex primary topic):", ...driftLines] },
      "3.5": { lines: [ctx.clusterNames.length ? `Frequent co-authors: ${ctx.clusterNames.slice(0, 8).join(", ")}.` : "No frequent co-author cluster."], links: [["Web: authorship disputes", ps(`"${name}" (authorship dispute OR "gift authorship" OR COPE)`)]] },
      "4.2": { lines: ["OpenAlex does not mark special issues. Check the venues below for 'Special Issue' pages."], table: ven.rows.slice(0, 8).map((r) => [r.venue, r.type || "", r.papers]) },
      "4.4": { lines: ["Compare each paper's topic with the venue's scope:", ...driftLines.slice(-2)] },
      "5.1": { lines: ["Affiliation history: " + (affs.join("; ") || "none in OpenAlex"), ...driftLines], links: [["ORCID record", author.orcid || "https://orcid.org/orcid-search/search"]] },
      "5.2": { lines: ["Out-of-field papers should be explained by funding, acknowledgments or a move. Topic periods:", ...driftLines.slice(-3)] },
      "6.1": { lines: [`${oaN} of ${works.length} works are open access (OpenAlex).`, datasets.length ? `${datasets.length} dataset/software records on the profile.` : "No dataset or software records on the profile."] },
      "6.2": { lines: [datasets.length ? `Dataset/software records: ${datasets.slice(0, 5).map((w) => w.title).join("; ")}` : "No dataset or software records to check for reuse."], links: [["GitHub: name search", `https://github.com/search?q=${enc(name)}&type=users`]] },
      "6.3": { lines: ["Only scored where the field expects preregistration (clinical, psychology, some social science)."], links: [["OSF", `https://osf.io/search/?q=${enc(name)}`], ["ClinicalTrials.gov", `https://clinicaltrials.gov/search?term=${enc(name)}`]] },
    };
    ev["3.3"].lines.push(`Papers per year: ${yrs.join(", ")}.`);
    return ev;
  }

  // ---------------------------------------------------------------- run
  async function run(author, { log = () => {}, signal } = {}) {
    const opts = { signal };
    calls = 0;
    log(`Loading works of ${author.display_name} (${author.works_count} in OpenAlex)…`);
    const works = await paged("author.id:" + short(author.id), WORK_FIELDS, 2000, opts);
    const ctx = context(author, works);
    log(`${works.length} works, ${ctx.cluster.size} frequent co-authors. Checking Crossref for notices on ${works.filter(doiOf).length} DOIs…`);
    const ns = await notices(works.map(doiOf).filter(Boolean), opts);
    const fr = formalRecord(author, works, ns);
    log("Checking identity (namesakes, merged profiles)…");
    const ident = await identityCheck(author, works, opts);
    const crit = { ...fr.crit }, flags = { ...fr.flags };
    if (ident.split_profile || flags.R7.value === "REVIEW") {
      flags.R7 = { value: "REVIEW", note: [...ident.notes, ...(flags.R7.value === "REVIEW" ? [flags.R7.note] : [])].join(" ") + " Resolve identity before relying on any score." };
    } else if (ident.namesakes.length) flags.R7.note += " " + ident.notes.join(" ");
    crit["2.1"] = velocity(author, works);
    crit["2.2"] = concentration(works);
    const ring = await ringTest(author, works, ctx, opts, log);
    crit["2.3"] = ring.r23; crit["2.4"] = ring.r24; flags.R4 = ring.r4;
    crit["3.1"] = authorPositions(ctx);
    crit["3.4"] = coauthorCluster(ctx);
    log("Checking venues…");
    const ven = await venues(works, opts);
    crit["4.1"] = ven.s41; crit["4.3"] = ven.s43;
    const drift = topicDrift(works);
    const evidence = judgementEvidence(author, works, ctx, ven, drift);
    log(`Done: ${calls} API calls.`);
    return {
      schema: "rie-report/1", generated: new Date().toISOString().slice(0, 19), source: "website",
      researcher: { name: author.display_name, openalex_id: short(author.id), orcid: author.orcid, institutions: (author.last_known_institutions || []).map((i) => i.display_name), works_count: author.works_count, cited_by_count: author.cited_by_count },
      identity: ident, criteria: crit, flags, evidence, retractions: fr.retractions,
    };
  }

  window.RIE = { parseId, resolveAuthor, findAuthors, run, short };
})();
