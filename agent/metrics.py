"""Deterministic criteria: computed from bibliographic data, each returning a score + note + evidence.

Design rule (from the rubric's key principle): screening signals (velocity, concentration, out-of-field
authorship, clusters) never auto-score below 1. A 0 is only given for a documented finding
(e.g. a retraction whose Retraction Watch reason is misconduct, or repeated expressions of concern).
"""
import datetime as dt
import re
import unicodedata
from collections import Counter, defaultdict

from agent.sources import crossref, openalex as oa, retractionwatch as rw, semanticscholar as s2

THIS_YEAR = dt.date.today().year


def doi_of(w):
    return rw.norm_doi(w.get("doi")) or None


def result(score, note, evidence=None, method="auto", needs_review=False):
    return {"score": score, "note": note, "evidence": evidence or {}, "method": method, "needs_review": needs_review}


def name_tokens(name):
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return [t for t in re.split(r"[^a-z]+", s) if len(t) > 1]


# ---------------------------------------------------------------- context
def build_context(author, works):
    """Shared derived data used by several criteria."""
    aid = oa.short(author["id"])
    recent = [w for w in works if (w.get("publication_year") or 0) >= THIS_YEAR - 5]
    coauthor_papers = Counter()
    coauthor_names = {}
    for w in recent:
        for a in w.get("authorships", []):
            cid = oa.short((a.get("author") or {}).get("id"))
            if cid and cid != aid:
                coauthor_papers[cid] += 1
                coauthor_names[cid] = a["author"].get("display_name")
    # cluster roster: co-authors on >= 2 recent papers and >= 15% of them (min 2)
    thresh = max(2, round(0.15 * len(recent)))
    cluster = {c for c, n in coauthor_papers.items() if n >= thresh}
    return {"aid": aid, "recent": recent, "coauthor_papers": coauthor_papers, "coauthor_names": coauthor_names,
            "cluster": cluster, "cluster_names": {coauthor_names[c] for c in cluster}}


# ---------------------------------------------------------------- D1 formal record
def formal_record(author, works):
    """1.1 retractions, 1.2 corrections/EoC, plus R1 and R7 evidence."""
    dois = [doi_of(w) for w in works if doi_of(w)]
    notices = crossref.notices_for(dois)
    by_doi = {doi_of(w): w for w in works if doi_of(w)}
    retracted = {}
    for w in works:
        if w.get("is_retracted"):
            retracted[doi_of(w) or w["id"]] = {"title": w.get("title"), "year": w.get("publication_year"),
                                               "sources": ["openalex"]}
    for n in notices:
        if n["type"] in ("retraction", "withdrawal", "removal"):
            r = retracted.setdefault(n["target_doi"], {"title": (by_doi.get(n["target_doi"]) or {}).get("title"),
                                                       "year": (by_doi.get(n["target_doi"]) or {}).get("publication_year"),
                                                       "sources": []})
            r["sources"].append(f"crossref:{n['source']}")
            r["notice_doi"] = n["notice_doi"]
    rw_on = rw.available()
    misconduct, errors, unknown = [], [], []
    for doi, r in retracted.items():
        rows = [x for x in (rw.lookup(doi) if rw_on else []) if "retraction" in x["nature"].lower()]
        r["rw_reason"] = "; ".join(x["reason"] for x in rows) or None
        kind = rw.classify(r["rw_reason"])
        r["kind"] = kind
        {"misconduct": misconduct, "error": errors, "unknown": unknown}[kind].append(doi)

    # R7: is each adverse record really this person? Compare the author-string on the paper with the profile.
    profile_tokens = set(name_tokens(author["display_name"]))
    for alt in author.get("display_name_alternatives", []) or []:
        profile_tokens |= set(name_tokens(alt))
    ambiguous = []
    for doi, r in retracted.items():
        w = by_doi.get(doi)
        if not w:
            continue
        mine = [a for a in w.get("authorships", []) if oa.short((a.get("author") or {}).get("id")) == oa.short(author["id"])]
        raw = " ".join(a.get("raw_author_name") or a["author"].get("display_name", "") for a in mine)
        given = name_tokens(raw)[:1]
        if not mine or (given and given[0] not in profile_tokens):
            ambiguous.append(doi)

    # 1.1
    n_doi_share = len(dois) / max(1, len(works))
    if misconduct:
        s11 = result(0, f"{len(misconduct)} retraction(s) for integrity reasons on own DOIs "
                        f"(Retraction Watch: {', '.join(retracted[d]['rw_reason'] for d in misconduct)}).",
                     {"retractions": retracted})
    elif unknown:
        s11 = result(1, f"{len(unknown)} retraction(s) on own DOIs with reason not established"
                        f"{'' if rw_on else ' (Retraction Watch CSV not loaded)'}. Read the notice(s) before scoring.",
                     {"retractions": retracted}, needs_review=True)
    elif errors:
        s11 = result(2, f"{len(errors)} retraction(s) for honest error per Retraction Watch; check that they are "
                        "explained and unrelated to integrity.", {"retractions": retracted}, needs_review=True)
    else:
        s11 = result(4 if n_doi_share >= 0.8 else 3,
                     f"No retractions on the {len(dois)} DOIs attributed to this profile (Crossref update notices, "
                     f"OpenAlex is_retracted{', Retraction Watch' if rw_on else ''}). Matched by DOI, not by name."
                     + ("" if n_doi_share >= 0.8 else f" Only {n_doi_share:.0%} of works have DOIs, so coverage is partial."),
                     {"dois_checked": len(dois)})

    # 1.2
    eoc = [n for n in notices if "concern" in n["type"]]
    corr = [n for n in notices if n["type"] in ("correction", "erratum", "corrigendum", "addendum")]
    ev12 = {"expressions_of_concern": eoc, "corrections": corr}
    if len(eoc) >= 2:
        s12 = result(0, f"{len(eoc)} expressions of concern on own papers.", ev12)
    elif len(eoc) == 1:
        s12 = result(1, "1 expression of concern on own papers" + (f" and {len(corr)} correction(s)." if corr else "."), ev12,
                     needs_review=True)
    elif not corr:
        s12 = result(4, f"No corrections or expressions of concern on {len(dois)} DOIs (Crossref).", ev12)
    elif len(corr) >= 3 and len(corr) / max(1, len(dois)) > 0.05:
        s12 = result(1, f"{len(corr)} corrections across {len(dois)} DOIs (>5%); check whether they touch core results.", ev12,
                     needs_review=True)
    elif len(corr) == 1 and len(dois) >= 20:
        s12 = result(3, f"1 correction across {len(dois)} DOIs ({corr[0]['target_doi']}).", ev12)
    else:
        s12 = result(2, f"{len(corr)} isolated correction(s): " + ", ".join(c["target_doi"] for c in corr), ev12)

    r1 = "YES" if misconduct else ("REVIEW" if unknown else "NO")
    r7 = "REVIEW" if ambiguous else "NO"
    return {"1.1": s11, "1.2": s12}, {
        "R1": {"value": r1, "note": ("Integrity retraction(s): " + ", ".join(misconduct)) if misconduct else
               ("Retraction reason not established: " + ", ".join(unknown)) if unknown else
               "No integrity retraction on own DOIs."},
        "R7": {"value": r7, "note": ("Author name on these adverse records does not match the profile's given name: "
                                     + ", ".join(ambiguous)) if ambiguous else
               "Identity fixed by ORCID/OpenAlex ID; adverse records matched by DOI."},
    }


def identity_check(author, works):
    """R7 support: does the profile look like it merges namesakes, and do other same-name profiles exist?

    Works are linked when they share a co-author (other than the person). Two or more sizeable, disconnected
    co-author communities working in different fields suggest the profile mixes different people.
    """
    aid = oa.short(author["id"])
    parent = list(range(len(works)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first_seen = {}
    for i, w in enumerate(works):
        for a in w.get("authorships", []):
            cid = oa.short((a.get("author") or {}).get("id"))
            if not cid or cid == aid:
                continue
            if cid in first_seen:
                parent[root(i)] = root(first_seen[cid])
            else:
                first_seen[cid] = i
    groups = defaultdict(list)
    for i in range(len(works)):
        groups[root(i)].append(works[i])
    comps = []
    for g in sorted(groups.values(), key=len, reverse=True):
        if len(g) < 3:
            continue
        fields = Counter(((w.get("primary_topic") or {}).get("field") or {}).get("display_name") for w in g)
        fields.pop(None, None)
        insts = Counter(i["display_name"] for w in g for a in w.get("authorships", [])
                        if oa.short((a.get("author") or {}).get("id")) == aid for i in a.get("institutions", []))
        comps.append({"works": len(g), "years": f"{min(w.get('publication_year') or 0 for w in g)}–"
                                                  f"{max(w.get('publication_year') or 0 for w in g)}",
                      "top_fields": [f for f, _ in fields.most_common(2)],
                      "affiliations_on_papers": [i for i, _ in insts.most_common(2)],
                      "example": (g[0].get("title") or "")[:90]})
    split = len(comps) >= 2 and not set(comps[0]["top_fields"]) & set(comps[1]["top_fields"])

    toks = name_tokens(author["display_name"])
    namesakes = []
    if len(toks) >= 2:
        for c in oa.find_authors(author["display_name"], n=10):
            ct = name_tokens(c["display_name"])
            if oa.short(c["id"]) != aid and ct and ct[0] == toks[0] and ct[-1] == toks[-1]:
                namesakes.append({"id": oa.short(c["id"]), "name": c["display_name"], "works": c["works_count"],
                                  "orcid": oa.short(c.get("orcid") or "") or None,
                                  "institution": ", ".join(i["display_name"] for i in (c.get("last_known_institutions") or [])[:1])})
    notes = []
    if split:
        notes.append(f"Profile has {len(comps)} disconnected co-author communities in different fields "
                     f"({'; '.join(c['years'] + ': ' + '/'.join(c['top_fields']) for c in comps[:3])}): it may merge namesakes.")
    if namesakes:
        notes.append("Other OpenAlex profiles with the same given name and surname: "
                     + "; ".join(f"{n['name']} ({n['id']}, {n['works']} works, {n['institution'] or 'no affiliation'})"
                                 for n in namesakes) + ". The person's record may be split across profiles.")
    return {"split_profile": split, "components": comps, "namesakes": namesakes, "notes": notes}


# ---------------------------------------------------------------- D2 citation forensics
def velocity(author, works):
    years = {c["year"]: c["cited_by_count"] for c in author.get("counts_by_year", [])}
    lifetime = author.get("cited_by_count") or sum(w.get("cited_by_count", 0) for w in works)
    recent = years.get(THIS_YEAR, 0) + years.get(THIS_YEAR - 1, 0)
    share = recent / lifetime if lifetime else 0
    first = min((w.get("publication_year") or THIS_YEAR) for w in works) if works else THIS_YEAR
    series = [years.get(y, 0) for y in range(THIS_YEAR - 6, THIS_YEAR + 1)]
    ev = {"citations_by_year": {y: years.get(y, 0) for y in range(THIS_YEAR - 6, THIS_YEAR + 1)},
          "lifetime": lifetime, "last_2_calendar_years": recent, "share": round(share, 3), "first_pub_year": first}
    trend = "→".join(str(x) for x in series)
    base = f"Citations/yr {trend}; {share:.0%} of {lifetime} lifetime citations fall in {THIS_YEAR - 1}–{THIS_YEAR}."
    if lifetime < 30:
        return result(2, base + " Too few citations to judge velocity.", ev)
    young = THIS_YEAR - first <= 3
    if share < 0.35:
        s = 4
    elif share < 0.45:
        s = 3
    elif share < 0.55 or young:
        s = 2
    else:
        s = 1
    note = base + (" Early-career record, so a recent surge is expected." if young and share >= 0.45 else "")
    if s == 1:
        note += " Majority of lifetime citations are recent; lower to 0 only if no career explanation exists."
    return result(s, note, ev, needs_review=s <= 1)


def concentration(works):
    cites = sorted((w.get("cited_by_count", 0) for w in works), reverse=True)
    total = sum(cites)
    if total < 30:
        return result(2, f"Only {total} citations in total; concentration not meaningful.", {"total": total})
    top2, top3 = sum(cites[:2]) / total, sum(cites[:3]) / total
    tops = sorted(works, key=lambda w: -w.get("cited_by_count", 0))[:3]
    ev = {"total": total, "top2_share": round(top2, 3), "top3_share": round(top3, 3),
          "top_papers": [{"title": w.get("title"), "year": w.get("publication_year"), "cites": w.get("cited_by_count"),
                          "venue": ((w.get("primary_location") or {}).get("source") or {}).get("display_name")} for w in tops]}
    note = f"Top-3 papers hold {top3:.0%} of {total} citations (top-2 {top2:.0%})."
    if top2 > 0.5:
        return result(1, note + " Over half in 1–2 papers.", ev, needs_review=True)
    if top3 > 0.5:
        return result(1, note, ev, needs_review=True)
    if top3 >= 0.4:
        return result(2, note, ev)
    if top3 >= 0.3:
        return result(3, note, ev)
    return result(4, note, ev)


def ring_test(author, works, ctx, n_papers=3, use_s2=True):
    """2.3 + 2.4 + R4: who cites the person's top papers?"""
    aid = ctx["aid"]
    cluster = ctx["cluster"] | {aid}
    cluster_name_keys = {tuple(name_tokens(n)[-1:]) + tuple(name_tokens(n)[:1]) for n in ctx["cluster_names"] | {author["display_name"]}}
    tops = [w for w in sorted(works, key=lambda w: -w.get("cited_by_count", 0)) if w.get("cited_by_count", 0) >= 10][:n_papers]
    per_paper, venues, countries, all_citers = [], Counter(), Counter(), 0
    for w in tops:
        citers = oa.citing_works(w["id"], cap=1000)
        self_c = clus_c = 0
        for c in citers:
            ids = {oa.short((a.get("author") or {}).get("id")) for a in c.get("authorships", [])}
            if aid in ids:
                self_c += 1
            if ids & cluster:
                clus_c += 1
            v = ((c.get("primary_location") or {}).get("source") or {}).get("display_name")
            if v:
                venues[v] += 1
            for a in c.get("authorships", []):
                for cc in a.get("countries", []) or []:
                    countries[cc] += 1
        row = {"title": w.get("title"), "doi": doi_of(w), "cited_by_count": w.get("cited_by_count"),
               "citers_openalex": len(citers), "self": self_c, "cluster": clus_c,
               "cluster_share": round(clus_c / len(citers), 3) if citers else None}
        # Cross-check with Semantic Scholar when OpenAlex sees few of the citers
        if use_s2 and doi_of(w) and len(citers) < 0.6 * (w.get("cited_by_count") or 0):
            try:
                sp = s2.citing_papers(doi_of(w))
                hits = 0
                for p in sp:
                    keys = {tuple(name_tokens(a.get("name"))[-1:]) + tuple(name_tokens(a.get("name"))[:1]) for a in p.get("authors", [])}
                    if keys & cluster_name_keys:
                        hits += 1
                row.update({"citers_s2": len(sp), "cluster_s2": hits,
                            "cluster_share_s2": round(hits / len(sp), 3) if sp else None})
            except Exception as e:  # S2 is a best-effort cross-check
                row["s2_error"] = str(e)[:120]
        per_paper.append(row)
        all_citers += len(citers)

    ev = {"cluster_roster": sorted(ctx["cluster_names"]), "papers": per_paper,
          "top_citing_venues": venues.most_common(8), "top_citing_countries": countries.most_common(8)}
    if not tops or all_citers < 10:
        r23 = result(2, "Too few citing works to run the ring test.", ev)
        r24 = result(2, "Too few citing works to judge diversity.", ev)
        return r23, r24, {"value": "NO", "note": "Ring test not applicable (few citers)."}

    shares = [max(p["cluster_share"] or 0, p.get("cluster_share_s2") or 0) for p in per_paper]
    worst = max(shares)
    desc = "; ".join(f"“{(p['title'] or '')[:60]}”: {p['cluster']}/{p['citers_openalex']} cluster-authored"
                     + (f" (S2 {p['cluster_s2']}/{p['citers_s2']})" if p.get('citers_s2') else "") for p in per_paper)
    if worst >= 0.20:
        s = 1  # 0 needs a human to confirm the ring; the R4 flag carries the block
    elif worst >= 0.15:
        s = 1
    elif worst >= 0.10:
        s = 2
    elif worst >= 0.05:
        s = 3
    else:
        s = 4
    r23 = result(s, f"Ring test on top {len(per_paper)} papers — {desc}. Highest cluster share {worst:.0%} "
                    f"(cluster = {len(ctx['cluster'])} frequent co-authors + self).", ev, needs_review=worst >= 0.15)
    r4 = {"value": "YES" if worst >= 0.20 else "REVIEW" if worst >= 0.15 else "NO",
          "note": f"Highest cluster-authored citer share {worst:.0%} (investigate at 15–20%)."}

    n_v = sum(venues.values())
    top_v_share = venues.most_common(1)[0][1] / n_v if n_v else 0
    n_c = sum(countries.values())
    top_c_share = countries.most_common(1)[0][1] / n_c if n_c else 0
    if all_citers < 25:
        s24 = 2
    elif top_v_share > 0.3 or top_c_share > 0.6:
        s24 = 2
    elif len(venues) >= 0.6 * n_v and len(countries) >= 15:
        s24 = 4
    else:
        s24 = 3
    r24 = result(s24, f"{all_citers} citing works span {len(venues)} venues and {len(countries)} countries; "
                      f"largest venue holds {top_v_share:.0%}, largest country {top_c_share:.0%} of author-country mentions "
                      f"({', '.join(c for c, _ in countries.most_common(3))}).", ev)
    return r23, r24, r4


# ---------------------------------------------------------------- D3 authorship
def author_positions(ctx):
    recent = ctx["recent"]
    pos = Counter()
    for w in recent:
        for a in w.get("authorships", []):
            if oa.short((a.get("author") or {}).get("id")) == ctx["aid"]:
                pos[a.get("author_position", "middle")] += 1
                break
    n = sum(pos.values())
    ev = {"positions_last_5y": dict(pos), "papers": n}
    if n < 5:
        return result(2, f"Only {n} papers in the last 5 years; position pattern not meaningful.", ev)
    mid = pos["middle"] / n
    note = (f"Last 5 years: first {pos['first']}, last {pos['last']}, middle {pos['middle']} of {n} papers "
            f"({mid:.0%} middle).")
    if mid > 0.7:
        return result(2, note + " Mostly middle positions; compare with stated expertise (gift authorship is not shown by this alone).",
                      ev, needs_review=True)
    if mid > 0.5:
        return result(3, note, ev)
    return result(4, note, ev)


def coauthor_cluster(ctx):
    """3.4: does one stable co-author group recur across unrelated fields?"""
    recent = ctx["recent"]
    if len(recent) < 5:
        return result(2, f"Only {len(recent)} recent papers; cluster analysis not meaningful.", {}), {}
    fields_with = defaultdict(set)
    for w in recent:
        f = ((w.get("primary_topic") or {}).get("field") or {}).get("display_name")
        ids = {oa.short((a.get("author") or {}).get("id")) for a in w.get("authorships", [])}
        for c in ctx["cluster"] & ids:
            if f:
                fields_with[c].add(f)
    fields_all = Counter(((w.get("primary_topic") or {}).get("field") or {}).get("display_name") for w in recent)
    fields_all.pop(None, None)
    core = [c for c, n in ctx["coauthor_papers"].most_common(5) if n >= 0.4 * len(recent)]
    spread = max((len(fields_with[c]) for c in core), default=0)
    ev = {"fields_last_5y": dict(fields_all.most_common()), "core_coauthors": [
        {"name": ctx["coauthor_names"][c], "papers": ctx["coauthor_papers"][c], "fields": sorted(fields_with[c])} for c in core]}
    names = ", ".join(ctx["coauthor_names"][c] for c in core)
    if core and spread >= 4:
        return result(1, f"Core co-authors ({names}) appear on ≥40% of recent papers spanning {spread} OpenAlex fields.",
                      ev, needs_review=True), ev
    if core and spread >= 3:
        return result(2, f"One stable cluster ({names}) recurs across {spread} fields.", ev), ev
    if core:
        return result(3, f"Stable collaborators ({names}) but within {spread} field(s).", ev), ev
    return result(4, f"No co-author appears on ≥40% of the {len(recent)} recent papers; collaborations vary.", ev), ev


def topic_drift(works):
    """Evidence for 3.3 / 5.1 / 5.2 (scored by the LLM step): fields and subfields per period."""
    by_period = defaultdict(Counter)
    for w in works:
        y = w.get("publication_year")
        t = w.get("primary_topic") or {}
        if not y or not t:
            continue
        period = f"{(y // 3) * 3}–{(y // 3) * 3 + 2}"
        by_period[period][f"{(t.get('field') or {}).get('display_name')} / {(t.get('subfield') or {}).get('display_name')}"] += 1
    return {p: dict(c.most_common(6)) for p, c in sorted(by_period.items())}


# ---------------------------------------------------------------- D4 venues
def venues(works):
    """4.1 legitimacy and 4.3 venue retraction climate."""
    src_ids = Counter()
    no_venue = 0
    for w in works:
        s = ((w.get("primary_location") or {}).get("source") or {}).get("id")
        if s:
            src_ids[oa.short(s)] += 1
        else:
            no_venue += 1
    recs = oa.sources(list(src_ids))
    retr = oa.venue_retraction_counts(list(src_ids))
    rows, legit, rated, repo = [], 0, 0, 0
    weighted_rate, weight = 0.0, 0
    for sid, n in src_ids.most_common():
        r = recs.get(sid, {})
        listed = r.get("listed_in") or []
        ok = bool(r.get("is_core") or r.get("is_in_doaj") or listed)
        if r.get("type") == "repository":  # preprint servers are not venues in the rubric's sense
            repo += n
        else:
            legit += n if ok else 0
            rated += n
        rate = retr.get(sid, 0) / r["works_count"] if r.get("works_count") else None
        if rate is not None:
            weighted_rate += rate * n
            weight += n
        rows.append({"venue": r.get("display_name", sid), "type": r.get("type"), "papers": n,
                     "publisher": r.get("host_organization_name"), "is_core": r.get("is_core"),
                     "in_doaj": r.get("is_in_doaj"), "listed_in": listed[:6], "retracted": retr.get(sid, 0),
                     "works": r.get("works_count"), "retraction_rate": round(rate, 5) if rate is not None else None})
    share = legit / rated if rated else 0
    ev = {"venues": rows, "no_venue_works": no_venue}
    note = (f"{share:.0%} of {rated} venue-attributed works are in venues that are CWTS-core, DOAJ, or on national "
            f"quality lists" + (f" ({repo} preprint-repository records not counted)" if repo else "")
            + (f"; {no_venue} works have no venue in OpenAlex." if no_venue else "."))
    if rated < 3:
        s41 = result(2, note + " Too few to judge.", ev)
    else:
        s41 = result(4 if share >= 0.9 else 3 if share >= 0.7 else 2 if share >= 0.5 else 1, note, ev,
                     needs_review=share < 0.5)
    avg = weighted_rate / weight if weight else None
    hot = [r for r in rows if (r["retraction_rate"] or 0) >= 0.02 and (r["retracted"] or 0) >= 20]
    if avg is None:
        s43 = result(2, "No venue retraction data.", ev)
    else:
        n43 = (f"Paper-weighted retraction rate of the person's venues: {avg:.2%}"
               + (f"; mass-retraction venues: {', '.join(r['venue'] for r in hot)}." if hot else "."))
        s = 4 if avg < 0.002 else 3 if avg < 0.005 else 2 if avg < 0.02 else 1
        s43 = result(s, n43, ev, needs_review=bool(hot))
    return s41, s43, rows
