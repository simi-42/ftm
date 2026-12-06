"""Deterministic, zero-LLM job deduplication using canonical URLs, company variants, role titles, and descriptions."""
import re

from .model import canonical_job_url, company_domain, dedup_company, dedup_title, is_bad_company, norm_company

KIND_RANK = {"ats": 0, "board": 1, "search": 2}
HU_RANK = {"yes": 0, "maybe": 1, "no": 2}
# Staffing/aggregator accounts that post unrelated partner-company jobs under one board name: dedup by URL only.
_AGGREGATOR_COMPANIES = {"jobgether"}


def _desc_fingerprint(text):
    """Normalized description fingerprint for matching the same role across boards when company name differs
    (e.g. 'Sdg' vs 'Social Discovery Group', 'Prompt' vs 'Prompt Therapy Solutions Inc')."""
    s = re.sub(r"\s+", " ", (text or "").lower()).strip()
    if len(s) < 160:
        return ""
    return s[20:180]


def cluster(items, key_fn):
    """Group items connected by any shared key from key_fn(item). Preserves deterministic order."""
    n = len(items)
    if n <= 1:
        return [[x] for x in items]
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    seen = {}
    for i, item in enumerate(items):
        for k in key_fn(item):
            if not k:
                continue
            prev = seen.get(k)
            if prev is None:
                seen[k] = i
            else:
                union(prev, i)

    groups = {}
    for i, item in enumerate(items):
        groups.setdefault(find(i), []).append(item)
    return list(groups.values())


def _shared_domains(items, dom_fn):
    """Any domain attached to >= 3 distinct companies is a multi-tenant ATS/board, never a single-company dedup key."""
    dom_cos = {}
    for x in items:
        d = dom_fn(x)
        dc = dedup_company(x.get("company") or "")
        if d and dc:
            dom_cos.setdefault(d, set()).add(dc)
    return {d for d, cos in dom_cos.items() if len(cos) >= 3}


def _acronym(name):
    words = re.findall(r"[a-z0-9]+", (name or "").lower())
    return "".join(w[0] for w in words if w not in ("the", "of", "and", "for", "at", "in", "by"))


def _companies_compatible(co_a, co_b, desc=""):
    """True if two company strings plausibly refer to the same employer (acronym, prefix, missing name, or named in ad)."""
    a, b = dedup_company(co_a), dedup_company(co_b)
    if not a or not b or a == b:
        return True
    if a in b or b in a:
        return True
    if (len(a) >= 2 and a == _acronym(co_b)) or (len(b) >= 2 and b == _acronym(co_a)):
        return True
    # Only if the description text itself explicitly mentions BOTH names (e.g. 'Social Discovery Group ... SDG solves')
    dl = (desc or "").lower()
    if len(a) >= 3 and len(b) >= 3 and a in dl and b in dl:
        return True
    return False


def _desc_merge_groups(groups, text_fn, co_fn, title_fn):
    """Merge clusters that have the exact same canonical title AND identical description fingerprint
    when their company names are compatible (abbreviations/acronyms like 'Sdg' vs 'Social Discovery Group')."""
    buckets = {}
    for idx, g in enumerate(groups):
        for x in g:
            co = co_fn(x) or ""
            dc = dedup_company(co)
            if dc in _AGGREGATOR_COMPANIES:
                continue
            dt = dedup_title(title_fn(x) or "", co)
            fp = _desc_fingerprint(text_fn(x))
            if dt and fp:
                buckets.setdefault((dt, fp), []).append((idx, co, text_fn(x)))
    parent = list(range(len(groups)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for entries in buckets.values():
        if len(entries) < 2:
            continue
        for i in range(len(entries)):
            idx_a, co_a, txt_a = entries[i]
            for j in range(i + 1, len(entries)):
                idx_b, co_b, _ = entries[j]
                ra, rb = find(idx_a), find(idx_b)
                if ra != rb and _companies_compatible(co_a, co_b, txt_a):
                    if ra < rb:
                        parent[rb] = ra
                    else:
                        parent[ra] = rb
    merged = {}
    for idx, g in enumerate(groups):
        merged.setdefault(find(idx), []).extend(g)
    return list(merged.values())


def raw_keys(j, known_domains=None, ignore_domains=None):
    """Dedup keys for a raw listing before processing."""
    keys = []
    for u in (j.get("url"), j.get("apply_url")):
        cu = canonical_job_url(u)
        if cu:
            keys.append("url:" + cu)
    co = j.get("company") or ""
    dc = dedup_company(co)
    dt = dedup_title(j.get("title") or "", co)
    if dc and dt and dc not in _AGGREGATOR_COMPANIES:
        keys.append(f"co:{dc}|{dt}")
    dom = j.get("company_domain") or ((known_domains or {}).get(norm_company(co)) if dc else None)
    if not dom:
        dom = company_domain(j.get("apply_url")) or company_domain(j.get("url"))
    if dom and dt and dc not in _AGGREGATOR_COMPANIES and dom not in (ignore_domains or ()) and company_domain(dom):
        keys.append(f"dom:{dom}|{dt}")
    return keys


def record_keys(r, ignore_domains=None):
    """Dedup keys for a processed/verified dashboard record."""
    keys = []
    urls = [r.get("url"), r.get("apply"), r.get("_resolved_url")] + [s.get("u") for s in (r.get("sources") or []) if isinstance(s, dict)]
    for u in urls:
        cu = canonical_job_url(u)
        if cu and ("url:" + cu) not in keys:
            keys.append("url:" + cu)
    co = r.get("company") or ""
    dc = dedup_company(co)
    dt = dedup_title(r.get("title") or "", co)
    if dc and dt and dc not in _AGGREGATOR_COMPANIES:
        keys.append(f"co:{dc}|{dt}")
    dom = r.get("dom")
    if dom and dt and dc not in _AGGREGATOR_COMPANIES and dom not in (ignore_domains or ()) and company_domain(dom):
        keys.append(f"dom:{dom}|{dt}")
    return keys


def cluster_raw(items, known_domains=None):
    def _dom(j):
        co = j.get("company") or ""
        return j.get("company_domain") or ((known_domains or {}).get(norm_company(co)) if co else None) or company_domain(j.get("apply_url")) or company_domain(j.get("url"))
    ignore = _shared_domains(items, _dom)
    groups = cluster(items, lambda j: raw_keys(j, known_domains, ignore))
    return _desc_merge_groups(groups, lambda j: j.get("description") or "", lambda j: j.get("company"), lambda j: j.get("title"))


def cluster_records(items):
    ignore = _shared_domains(items, lambda r: r.get("dom"))
    groups = cluster(items, lambda r: record_keys(r, ignore))
    return _desc_merge_groups(groups, lambda r: r.get("_desc") or r.get("snip") or "", lambda r: r.get("company"), lambda r: r.get("title"))


def _is_multi_region_siblings(group):
    """True when open records are distinct ATS postings for the same role across different countries/regions
    (e.g. 'Product Designer - Remote Europe' vs 'Product Designer - Germany'), and one explicitly allows Hungary."""
    open_items = [r for r in group if r.get("live") != "closed"]
    if len(open_items) < 2:
        return False
    if not any(r.get("hu") == "yes" for r in open_items):
        return False
    # If all items share a canonical URL, they're the same single posting, not multi-region siblings.
    url_sets = [{cu for cu in (canonical_job_url(r.get("url")), canonical_job_url(r.get("apply"))) if cu} for r in open_items]
    if url_sets[0] and all(u & url_sets[0] for u in url_sets[1:]):
        return False
    yes_ats = [r for r in open_items if r.get("hu") == "yes" and (r.get("kind") == "ats" or r.get("res"))]
    if not yes_ats:
        return False
    # Ensure the 'yes' sibling isn't contradicted by an authoritative ATS/researched record in the exact same country set.
    yes_ccs = {tuple(sorted(r.get("cc") or [])) for r in yes_ats}
    no_ats = [r for r in open_items if r.get("hu") == "no" and (r.get("kind") == "ats" or r.get("res"))]
    for nr in no_ats:
        ncc = tuple(sorted(nr.get("cc") or []))
        if ncc and ncc in yes_ccs:
            return False
    return True


def _rank_record(r, prefer_yes=False):
    is_closed = 1 if r.get("live") == "closed" else 0
    hu_ord = HU_RANK.get(r.get("hu"), 2) if prefer_yes else 0
    kind_ord = KIND_RANK.get(r.get("kind"), 2)
    # Prefer researched records and records with apply-form evidence over unverified copies.
    not_res = 0 if r.get("res") else 1
    not_live = 0 if r.get("live") in ("verified", "page live") else 1
    bad_co = 1 if is_bad_company(r.get("company")) else 0
    has_rq = 0 if r.get("rq") else 1
    # When two researched/ATS records disagree on the exact same posting, explicit 'no' beats vague 'maybe'.
    vague_maybe = 1 if (not prefer_yes and r.get("hu") == "maybe") else 0
    desc_len = -len(r.get("_desc") or r.get("snip") or "")
    score = -(r.get("score") or 0)
    return (is_closed, hu_ord, kind_ord, not_res, not_live, bad_co, has_rq, vague_maybe, desc_len, score)


def merge_records(group):
    """Merge duplicate dashboard records into one primary record, keeping all source links and richest metadata."""
    if len(group) == 1:
        return group[0], []
    prefer_yes = _is_multi_region_siblings(group)
    ordered = sorted(group, key=lambda r: _rank_record(r, prefer_yes=prefer_yes))
    primary = dict(ordered[0])
    dropped_ids = [r["id"] for r in ordered[1:]]

    # Copy mutable lists before mutating
    srcs = [dict(s) for s in (primary.get("sources") or [])]
    tags = list(primary.get("tags") or [])
    emp = list(primary.get("emp") or [])
    rq = list(primary.get("rq") or [])

    # Ensure primary's own URL is preserved on its source entry if needed
    def _add_src(s, fallback_url):
        entry = dict(s)
        u = entry.get("u") or fallback_url
        if u and u != primary.get("url"):
            entry["u"] = u
        if not any(o.get("n") == entry.get("n") and (o.get("u") or primary.get("url")) == (entry.get("u") or primary.get("url")) for o in srcs):
            if not any(o.get("n") == entry.get("n") for o in srcs) or (u and canonical_job_url(u) != canonical_job_url(primary.get("url"))):
                srcs.append(entry)

    for other in ordered[1:]:
        for s in other.get("sources") or []:
            _add_src(s, other.get("url"))
        for t in other.get("tags") or []:
            if t not in tags:
                tags.append(t)
        for e in other.get("emp") or []:
            if e not in emp:
                emp.append(e)
        for q in other.get("rq") or []:
            if q not in rq:
                rq.append(q)
        if other.get("first") and (not primary.get("first") or other["first"] < primary["first"]):
            primary["first"] = other["first"]
        if other.get("seen") and (not primary.get("seen") or other["seen"] < primary["seen"]):
            primary["seen"] = other["seen"]
        if other.get("last") and (not primary.get("last") or other["last"] > primary["last"]):
            primary["last"] = other["last"]
        if other.get("posted") and (not primary.get("posted") or other["posted"] < primary["posted"]):
            primary["posted"] = other["posted"]
        if not primary.get("salary") and other.get("salary"):
            primary["salary"] = other["salary"]
        if not primary.get("dom") and other.get("dom"):
            primary["dom"] = other["dom"]
        if not primary.get("imp") and other.get("imp"):
            primary["imp"] = other["imp"]
        if is_bad_company(primary.get("company")) and not is_bad_company(other.get("company")):
            primary["company"] = other["company"]
        if not primary.get("loc") and other.get("loc"):
            primary["loc"] = other["loc"]
        if not primary.get("snip") and other.get("snip"):
            primary["snip"] = other["snip"]
        if len(other.get("_desc") or "") > len(primary.get("_desc") or ""):
            primary["_desc"] = other["_desc"]
        if not primary.get("llm") and other.get("llm"):
            primary["llm"] = other["llm"]

    if primary.get("posted"):
        primary.pop("undated", None)
    primary["sources"] = srcs
    primary["tags"] = tags
    primary["emp"] = emp
    if rq:
        primary["rq"] = rq[:4]
    return primary, dropped_ids


def dedup_records(recs):
    """Deduplicate a dict {jid: record}. Returns (deduped_dict, merged_count, dropped_ids)."""
    items = list(recs.values())
    groups = cluster_records(items)
    out = {}
    dropped = []
    for g in groups:
        primary, drop = merge_records(g)
        out[primary["id"]] = primary
        dropped.extend(drop)
    return out, len(dropped), dropped
