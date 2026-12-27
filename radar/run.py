"""Daily run: collect from every angle, classify, verify, alert, publish. Nothing is scored: the site lists by date.

python -m radar.run            # normal daily run
python -m radar.run --full     # also run the weekly site searches and re-detect company boards
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import re
import sys
import time
import traceback
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from . import alert, classify, dedup, detect, geo, http, leads, places, portfolio, verify
from .adapters import ats, boards, search, stapply
from .model import TODAY, canonical_job_url, company_domain, is_bad_company, job_key, norm_company

ROOT = Path(__file__).resolve().parent.parent
CFG, DATA, PUB = ROOT / "config", ROOT / "data", ROOT / "docs" / "data"
KIND_RANK = {"ats": 0, "board": 1, "search": 2}
HU_RANK = {"yes": 0, "maybe": 1, "no": 2}
RESEARCH_VERSION = 2
PLACES_VERSION = 2   # raise when geo.countries_in reads places differently
_VAGUE_LOC = re.compile(r"^(?:[🌍🌎🌏📍]\s*)?(?:remote(?:\s+job)?|multiple locations|various locations|anywhere|worldwide|global|flexible|not stated|n/a)$", re.I)


def load(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        if default is None:
            raise
        return default


def save(path, obj, pretty=False):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    txt = json.dumps(obj, ensure_ascii=False, indent=1 if pretty else None, separators=None if pretty else (",", ":"))
    Path(path).write_text(txt + "\n", encoding="utf-8")


def log(*a):
    print(*a, flush=True)


def days_between(a, b):
    try:
        return (date.fromisoformat(b) - date.fromisoformat(a)).days
    except (TypeError, ValueError):
        return 999


_JUNK_TITLE = re.compile(r"\b\d+\s*(?:days?|weeks?|hours?|months?|[hdwm])\s+ago\b|[$€£]\s?\d", re.I)
_PAY_TAIL = re.compile(r"\s*(?:[|·•]|\s-\s)\s*[^|·•]*?[$€£]\s?\d[^|·•]*$|\s*\([^()]*[$€£]\s?\d[^()]*\)")


def clean_title(t):
    """'Design Systems Specialist - Fully Remote | Upto $80/hr' -> 'Design Systems Specialist - Fully Remote'."""
    return _PAY_TAIL.sub("", t or "").strip(" -|·") or t


def _with_countries(leads):
    """Country codes for gigs and tenders, so the site's country filter covers them too."""
    for l in leads:
        if l.get("type") == "gig":
            l["cc"] = geo.countries_in(l.get("where"))
    return leads


def _usable(res):
    """Saved page research counts for a week, unless its countries came from an older way of reading the same places."""
    if not isinstance(res, dict) or res.get("v") != RESEARCH_VERSION or days_between(res.get("at"), TODAY) >= 7:
        return False
    if res.get("live") == "closed" or res.get("pv") == PLACES_VERSION:
        return True
    now = {c for l in res.get("locs") or [] for c in geo.countries_in(l)}
    return not now or now == set(res.get("cc") or [])


def loc_label(locs, cc):
    """Short place text for the card. A remote job open to 150 countries shouldn't read 'Afghanistan · Albania · Algeria'."""
    if len(locs) <= 4:
        return " · ".join(locs)
    if "HU" in (cc or []):
        return f"Hungary and {len(locs) - 1} other places"
    return f"{len(locs)} places"


class Run:
    def __init__(self, full=False, budget_s=40 * 60):
        self.t0 = time.time()
        self.budget = budget_s
        self.full = full or datetime.now(timezone.utc).weekday() == 0
        self.profile = load(CFG / "filters.json")
        classify.set_profile(self.profile)
        self.sources = load(CFG / "sources.json")["sources"]
        self.companies = load(CFG / "companies.json")["companies"]
        self.search_cfg = load(CFG / "search.json")
        self.state = load(DATA / "state.json", {"jobs": {}, "runs": [], "search": {}})
        self.bstate = load(DATA / "boards.json", {"companies": {}, "discovered": {}})
        prev = load(PUB / "jobs.json", {"jobs": []})
        self.prev = {j["id"]: j for j in prev.get("jobs", [])}
        self.first_run = not self.prev
        self.raw = []
        self.src_health = {}
        self.board_health = {}
        self.ok_boards = set()
        self.stapply_ok = self.stapply_fresh = False
        self.stapply_boards, self.stapply_sources, self.stapply_skipped = set(), set(), 0
        self.search_stats = {"provider": search.provider(), "queries": 0, "results": 0, "boards_found": 0, "jobs": 0, "errors": 0}
        self.hidden = {norm_company(c) for c in self.profile.get("hidden_companies", [])}   # "Not interested" on the site
        self.excluded = {norm_company(c) for c in self.profile.get("exclude_companies", [])} | self.hidden
        self.site_url = os.environ.get("SITE_URL", "")
        self.known_domains = {norm_company(c["name"]): company_domain(c.get("site")) for c in self.companies if c.get("site")}
        self.funders = load(CFG / "funders.json", {"funders": []})["funders"]
        self.pstate = load(DATA / "portfolio.json", {})
        self.port = portfolio.Portfolios(self.pstate, self.funders, log=log)

    # ---------- 0. VC portfolios: European companies backed by the funds you follow join the company list ----------
    def portfolios(self):
        if self.time_left() > 1800:
            self.port.read_funds(limit=25)
            self.port.read_homepages(limit=400)
        rules = leads.Rules(self.profile, load(CFG / "leads.json"), [], [])
        by_dom = {company_domain(c.get("site")): c for c in self.companies if c.get("site")}
        by_name = {norm_company(c["name"]): c for c in self.companies}
        added = 0
        for p in self.port.companies():
            dom = company_domain(p["site"])
            if norm_company(p["name"]) in self.excluded:
                continue
            c = by_dom.get(dom) or by_name.get(norm_company(p["name"]))
            if c:   # already followed: note who backs it; VC-backed companies belong to Follow the Money
                c["backers"] = sorted(set(c.get("backers", [])) | set(p["backers"]))
                c["tags"] = c.get("tags", []) + [t for t in ("ftm", "vc-portfolio") if t not in c.get("tags", [])]
                continue
            p["cats"] = rules.categories(p.get("about") or "") or None
            self.companies.append(p)
            by_dom[dom] = by_name[norm_company(p["name"])] = p
            added += 1
        log(f"portfolios: {added} European portfolio companies on the company list")

    # ---------- latest funding round for Follow the Money companies without funding news ----------
    def rounds(self):
        news = [x for x in load(PUB / "leads.json", {"leads": []}).get("leads", []) if x.get("type") == "funding"]
        covered = {n for x in news for n in x.get("known") or []}
        names = [c["name"] for c in self.companies if "ftm" in c.get("tags", []) and c["name"] not in covered
                 and norm_company(c["name"]) not in self.hidden]
        if self.time_left() > 300:
            self.port.look_up_rounds(names, limit=40)

    def time_left(self):
        return self.budget - (time.time() - self.t0)

    # ---------- 0. Stapply's open dataset ----------
    def read_stapply(self):
        """Read Stapply's daily snapshot once; boards and job boards it covers are then not read by the radar itself."""
        st = self.state.setdefault("stapply", {})
        try:
            man = http.get_json(stapply.MANIFEST, timeout=60)
        except Exception as e:
            log(f"stapply: manifest failed ({type(e).__name__}: {str(e)[:120]}); reading all boards directly")
            return
        gen = man.get("generated_at")
        if st.get("generated_at") == gen and st.get("ok") and not self.full:
            log(f"stapply: snapshot {gen} already read; its jobs carry over")
            self.stapply_ok = True
            self.stapply_sources = set(st.get("sources", []))
        else:
            try:
                jobs, stats = stapply.read(man, log=log)
            except Exception as e:
                log(f"stapply: read failed ({type(e).__name__}: {str(e)[:200]}); reading all boards directly")
                st["ok"] = False
                return
            tagmap = {norm_company(c["name"]): c.get("tags", []) for c in self.companies}
            for j in jobs:
                self.raw.append((j, list(tagmap.get(norm_company(j["company"]), []))))
            self.ok_boards.add("stapply")
            self.stapply_ok = self.stapply_fresh = True
            self.stapply_sources = {stapply.BOARD_SOURCES[k] for k, n in stats["by_source"].items() if k in stapply.BOARD_SOURCES and n}
            st.update(generated_at=gen, ok=True, read=TODAY, jobs=stats["jobs"], rows=stats["rows"], seconds=stats["seconds"],
                      sources=sorted(self.stapply_sources), by_source=dict(sorted(stats["by_source"].items(), key=lambda x: -x[1])[:25]))
        try:
            self.stapply_boards = stapply.covered_boards()
        except Exception as e:
            log(f"stapply: couldn't read its company lists ({type(e).__name__}); reading those boards directly")
        log(f"stapply: covers {len(self.stapply_boards)} company boards and job boards {sorted(self.stapply_sources)}")

    def stapply_covers(self, key):
        return self.stapply_ok and stapply.norm_key(key) in self.stapply_boards

    # ---------- 1. find each company's job board ----------
    def detect_companies(self, limit=500):
        todo = []
        for c in self.companies:
            rec = self.bstate["companies"].get(c["name"])
            if c.get("ats"):
                if not rec or rec.get("board") != c["ats"]:
                    self.bstate["companies"][c["name"]] = {"board": c["ats"], "method": "hint", "checked": TODAY}
                continue
            stale = rec and rec.get("board") is None and days_between(rec.get("checked"), TODAY) >= (7 if self.full else 30)
            if not rec or stale:
                todo.append(c)
        todo = todo[:limit]
        if not todo:
            return
        log(f"detecting job boards for {len(todo)} companies")
        with cf.ThreadPoolExecutor(16) as ex:
            futs = {ex.submit(detect.detect_company, c): c for c in todo}
            for f in cf.as_completed(futs):
                c = futs[f]
                try:
                    board, method = f.result()
                except Exception as e:
                    board, method = None, f"error {type(e).__name__}"
                self.bstate["companies"][c["name"]] = {"board": board, "method": method, "checked": TODAY}
        found = sum(1 for c in todo if self.bstate["companies"][c["name"]]["board"])
        log(f"  found {found} of {len(todo)}")

    def discover(self, key, company, origin, tags=None):
        d = self.bstate["discovered"]
        if key in d:
            for t in tags or []:
                if t not in d[key].setdefault("tags", []):
                    d[key]["tags"].append(t)
            return False
        if any(r.get("board") == key for r in self.bstate["companies"].values()) or self.stapply_covers(key):
            return False
        if len(d) >= 1500:
            return False
        d[key] = {"company": company or ats.guess_company(key), "origin": origin, "added": TODAY, "fails": 0, "tags": list(tags or [])}
        return True

    # ---------- 2. job boards and aggregators ----------
    def run_sources(self):
        def one(src):
            adapter, key = boards.resolve_adapter(src)
            if adapter == "board":
                name = re.sub(r"\s*(careers|jobs|job board|board|vacancies)$", "", src.get("name") or "", flags=re.I).strip()
                self.discover(key, name, f"added: {src['name']}")
                return src, adapter, [], None
            if adapter == "none":
                return src, adapter, [], None
            if src["id"] in self.stapply_sources:
                boards.DIAG[src["id"]] = {"reason": "covered", "via": "Stapply"}
                return src, "stapply", [], None
            fn = boards.NAMED.get(adapter)
            if not fn:
                return src, adapter, [], f"unknown adapter {adapter}"
            try:
                return src, adapter, fn(src), None
            except Exception as e:
                code = getattr(e, "status", None)
                boards.DIAG[src["id"]] = {"reason": "blocked" if code in (401, 403, 429, 451) else "error", "status": code}
                return src, adapter, [], f"{type(e).__name__}: {str(e)[:160]}"

        active = [s for s in self.sources if s.get("enabled", True)]
        log(f"reading {len(active)} boards and aggregators")
        with cf.ThreadPoolExecutor(12) as ex:
            for src, adapter, jobs, err in ex.map(one, active):
                for j in jobs:
                    j["source_name"] = src["name"]
                    if src.get("impact"):
                        j["impact_src"] = src["name"]
                    self.raw.append((j, []))
                why = boards.DIAG.get(src["id"]) or {"reason": "skipped" if adapter == "none" else ("ok" if jobs else "no_match")}
                self.src_health[src["id"]] = {"ok": err is None, "count": len(jobs), "error": err, "adapter": adapter, "why": why}
                log(f"  {src['id']:<20} {adapter:<12} {'ok' if not err else 'FAIL'} {len(jobs):>4} {why['reason']:<9} {err or ''}")

    # ---------- 3. search engines ----------
    def run_search(self):
        cfg = self.search_cfg
        prov = self.search_stats["provider"]
        queries = list(cfg.get("daily", []))
        if prov == "duckduckgo":
            queries = queries[:6]
        queries = queries[: cfg.get("max_daily", 30)]
        # The radar runs twice a day; searching once a day is enough and halves the use of paid search credits.
        # A newly added search key (e.g. Serper after DuckDuckGo found nothing) gets a fresh start straight away.
        st = self.state.setdefault("search", {})
        new_provider = st.get("provider") != prov
        if st.get("last_daily") == TODAY and not self.full and not new_provider:
            queries = []
        else:
            st["last_daily"] = TODAY
        st["provider"] = prov
        last_weekly = st.get("last_weekly")
        site_days = cfg.get("site_pass_days", 7) if prov != "duckduckgo" else 7
        if self.full or new_provider or days_between(last_weekly, TODAY) >= site_days:
            hosts = []
            # Prioritize impact boards first when slicing site-search queries.
            ordered_srcs = sorted(self.sources, key=lambda s: not s.get("impact"))
            for s in ordered_srcs:
                if s.get("search"):
                    h = urlparse(s["url"]).netloc.replace("www.", "")
                    if h and h not in hosts:
                        hosts.append(h)
            n = cfg.get("sites_per_query", 5)
            weekly = [f"{cfg['weekly_site_terms']} (" + " OR ".join(f"site:{h}" for h in hosts[i:i + n]) + ")" for i in range(0, len(hosts), n)]
            if prov == "duckduckgo":
                weekly = weekly[:4]
            queries += weekly[: cfg.get("max_weekly", 40)]
            self.state["search"]["last_weekly"] = TODAY
        if not queries:
            return
        log(f"search: {len(queries)} queries via {prov}")
        impact_hosts = {urlparse(s["url"]).netloc.replace("www.", ""): s["name"] for s in self.sources if s.get("impact")}
        for q in queries:
            if self.time_left() < 600:
                break
            try:
                results = search.query(q, cfg.get("freshness_days", 7))
            except Exception as e:
                self.search_stats["errors"] += 1
                why = (getattr(e, "body", "") or "").strip()
                self.search_stats["last_error"] = f"{getattr(e, 'status', '') or type(e).__name__} {why[:160]}".strip()
                log(f"  search failed: {type(e).__name__} {str(e)[:120]} {why[:200]}")
                if prov == "duckduckgo" or self.search_stats["errors"] >= 3 and not self.search_stats["queries"]:
                    break   # the same failure on every query (no credits, bad key): stop and report it
                continue
            self.search_stats["queries"] += 1
            self.search_stats["results"] += len(results)
            for r in results:
                key, job = search.to_job(r)
                if key and self.discover(key, "", "search"):
                    self.search_stats["boards_found"] += 1
                if job:
                    job["source_name"] = "LinkedIn (search)" if job["source"] == "linkedin" else f"Search: {job['source']}"
                    if job["source"] in impact_hosts:
                        job["impact_src"] = impact_hosts[job["source"]]
                    self.raw.append((job, []))
                    self.search_stats["jobs"] += 1

    # ---------- 4. company boards ----------
    def harvest(self):
        n = 0
        if self.stapply_ok:   # boards found earlier that Stapply covers, or that came from its rows, aren't needed
            d = self.bstate["discovered"]
            for k in [k for k, v in d.items() if self.stapply_covers(k) or "Stapply" in v.get("origin", "") or "job-finder" in v.get("origin", "")]:
                d.pop(k)
        for j, _ in self.raw:
            if j.get("source") == "stapply":
                continue
            for u in (j.get("apply_url"), j.get("url")):
                key = detect.parse_ats_url(u)
                if key and self.discover(key, j.get("company") if j.get("company") != "Unknown" else "", f"via {j.get('source_name')}",
                                         ["impact"] if j.get("impact_src") else None):
                    n += 1
        for u, company in boards.BOARD_LINKS:
            key = detect.parse_ats_url(u)
            if key and self.discover(key, company, "via a jobs roundup", ["impact"]):
                n += 1
        log(f"harvested {n} new company job boards from listings")

    def find_sites(self, limit=250):
        """Find the website (for the logo) of company boards the radar discovered."""
        todo = [(k, d) for k, d in self.bstate["discovered"].items()
                if not d.get("site") and days_between(d.get("site_checked"), TODAY) >= 30][:limit]
        if not todo:
            return
        with cf.ThreadPoolExecutor(16) as ex:
            for (k, d), site in zip(todo, ex.map(lambda kd: detect.find_site(kd[0], kd[1]["company"]), todo)):
                d["site_checked"] = TODAY
                if site:
                    d["site"] = site
        log(f"websites: found {sum(1 for k, d in todo if d.get('site'))} of {len(todo)} discovered companies")

    def run_boards(self):
        owners, sites = {}, {}
        for c in self.companies:
            rec = self.bstate["companies"].get(c["name"]) or {}
            if rec.get("board"):
                owners[rec["board"]] = (c["name"], c.get("tags", []))
                sites[rec["board"]] = company_domain(c.get("site"))
        impact_names = {f"via {x['name']}" for x in self.sources if x.get("impact")}
        for key, d in self.bstate["discovered"].items():
            tags = ["discovered"] + list(d.get("tags", []))
            if d.get("origin") in impact_names and "impact" not in tags:
                tags.append("impact")
            if key not in owners and (d.get("fails", 0) < 6 or self.full):
                owners[key] = (d["company"], tags)  # boards failing 6 runs in a row are retried weekly
                sites[key] = d.get("site")
        covered = [k for k in owners if self.stapply_covers(k)]
        for k in covered:
            owners.pop(k)
        self.stapply_skipped = len(covered)
        log(f"reading {len(owners)} company job boards ({len(covered)} more come from Stapply)")

        def one(item):
            key, (company, tags) = item
            try:
                if key.startswith("generic:"):
                    jobs = boards.generic({"id": f"careers:{company}", "url": key[8:]})
                    for j in jobs:
                        j["kind"] = "ats"
                        if not j["company"] or j["company"] in ("Unknown", urlparse(key[8:]).netloc):
                            j["company"] = company
                else:
                    jobs = ats.fetch_board(key, company)
                return key, company, tags, jobs, None
            except Exception as e:
                return key, company, tags, [], f"{type(e).__name__}: {str(e)[:120]}"

        with cf.ThreadPoolExecutor(20) as ex:
            for key, company, tags, jobs, err in ex.map(one, owners.items()):
                self.board_health[key] = {"company": company, "ok": err is None, "count": len(jobs), "error": err}
                d = self.bstate["discovered"].get(key)
                if err is None:
                    self.ok_boards.add(key)
                    if d:
                        d["fails"] = 0
                        d["last_ok"] = TODAY
                elif d:
                    d["fails"] = d.get("fails", 0) + 1
                for j in jobs:
                    j["board_key"] = key
                    j["source_name"] = f"{company} careers"
                    j["company_domain"] = sites.get(key)
                    self.raw.append((j, tags))
        ok = sum(1 for h in self.board_health.values() if h["ok"])
        log(f"  {ok} boards ok, {len(self.board_health) - ok} failed, {sum(h['count'] for h in self.board_health.values())} design jobs")

    # ---------- 5. classify and merge ----------
    def process(self):
        drop = set(self.profile["seniority"]["drop"])
        valid = []
        for j, tags in self.raw:
            if norm_company(j["company"]) in self.excluded:
                continue
            fam = classify.title_family(j["title"])
            if not fam:
                continue
            sen = classify.seniority(j["title"], j.get("seniority_hint"))
            if sen in drop:
                continue
            text_low = (j["title"] + "\n" + j.get("description", "")).lower()
            wp = classify.workplace(j, text_low)
            g = classify.geo_and_eligibility(j, text_low, wp)
            if g["region"] in ("North America", "Other") and wp != "remote":
                continue
            j.update(fam=fam, sen=sen, wp=wp, **g, tags=tags)
            valid.append(j)
        recs = {}
        for items in dedup.cluster_raw(valid, self.known_domains):
            # Prefer company ATS, non-junk company name, and (for multi-region ATS siblings) a Hungary-eligible copy.
            urls = {canonical_job_url(x.get("url")) for x in items if canonical_job_url(x.get("url"))}
            multi_region = len(urls) > 1 and any(x["kind"] == "ats" and x["hu"] == "yes" for x in items)
            items.sort(key=lambda x: (
                KIND_RANK[x["kind"]],
                HU_RANK[x["hu"]] if multi_region else 0,
                1 if is_bad_company(x["company"]) else 0,
                -len(x.get("description", "")),
            ))
            p = items[0]
            key = ("url|" + p["url"]) if is_bad_company(p["company"]) else job_key(p["company"], p["title"])
            desc = p.get("description") if (multi_region and p.get("description")) else max((x.get("description", "") for x in items), key=len)
            best = dict(countries=p["countries"], region=p["region"], hu=p["hu"], hu_why=p["hu_why"], wp=p["wp"]) if (multi_region and p["hu"] == "yes") else self._merged_eligibility(items, p, desc)
            locs, hints, cc, tags, srcs, emp = [], [], [], [], [], []
            for x in items:
                if not (multi_region and p["hu"] == "yes" and x is not p):
                    for l in x["locations"]:
                        if l and l not in locs:
                            locs.append(l)
                    for h in x.get("geo_hint") or []:
                        if h and h not in hints:
                            hints.append(h)
                    for c in x["countries"]:
                        if c not in cc:
                            cc.append(c)
                for t in x["tags"]:
                    if t not in tags:
                        tags.append(t)
                s = {"n": x.get("source_name") or x["source"], "u": x["url"], "k": x["kind"]}
                if x.get("board_key"):
                    s["b"] = x["board_key"]
                if not any(o["n"] == s["n"] for o in srcs):
                    srcs.append(s)
            text_low = (p["title"] + "\n" + desc).lower()
            for x in items:
                for e in classify.employment(x, text_low):
                    if e not in emp:
                        emp.append(e)
            lf = classify.language_flags(text_low)
            imp = None
            if "ftm" in tags:
                imp = "On your Follow the Money list"
            elif "impact" in tags:
                imp = "Impact company"
            else:
                src = next((x["impact_src"] for x in items if x.get("impact_src")), None)
                if src:
                    imp = f"Found on {src}"
                else:
                    t = classify.impact_text(text_low)
                    if t:
                        imp = "Ad " + t
            if imp and "impact" not in tags:
                tags.append("impact")
            sen, senw = p["sen"], None
            if sen == "unspecified":   # no level in the title: use the experience the ad asks for
                yr = classify.years_required(desc)
                if yr:
                    sen, senw = classify.level_from_years(yr[0]), f"Ad asks for {yr[1]} of experience"
                    if sen in drop:
                        continue
            flags = classify.flags(text_low, lf)
            jid = hashlib.sha1(key.encode()).hexdigest()[:12]
            dom = next((x["company_domain"] for x in items if x.get("company_domain")), None) or self.known_domains.get(norm_company(p["company"]))
            if not dom:
                for x in items:
                    dom = company_domain(x.get("apply_url")) or company_domain(x.get("url"))
                    if dom:
                        break
            floor = (date.fromisoformat(TODAY) - timedelta(days=400)).isoformat()   # older "posted" dates are placeholders
            posted = min((x["posted"] for x in items if x.get("posted") and x["posted"] >= floor), default=None)
            if posted and posted > TODAY:
                posted = TODAY
            recs[jid] = {
                "id": jid, "title": clean_title(p["title"]), "company": "" if is_bad_company(p["company"]) else p["company"],
                "url": p["url"], "apply": p.get("apply_url"), "sources": srcs, "kind": p["kind"],
                "loc": loc_label(locs, best["countries"]), "cc": best["countries"], "region": best["region"], "wp": best["wp"], "hu": best["hu"], "huw": best["hu_why"],
                "emp": emp, "sen": sen, "senw": senw, "fam": p["fam"],
                "flags": flags, "posted": posted, "tags": tags, "salary": next((x["salary"] for x in items if x.get("salary")), None),
                "snip": desc[:320], "live": "verified" if p["kind"] == "ats" else "listed", "checked": TODAY, "imp": imp, "dom": dom,
                "_desc": desc, "_locs": locs, "_hints": hints, "_board": p.get("board"),
            }
        self.cur = recs
        log(f"{len(self.raw)} raw listings → {len(recs)} unique design jobs")

    def _merged_eligibility(self, items, p, desc):
        """One Hungary decision from everything the sources say about a job. A source that leaves the place
        out must not outvote one that names a hybrid office in another country."""
        locs, hints, tags = [], [], []
        for x in items:
            for l in x.get("locations") or []:
                if l and l not in locs:
                    locs.append(l)
            for h in x.get("geo_hint") or []:
                if h and h not in hints:
                    hints.append(h)
            tags += [t for t in x.get("tags") or [] if t not in tags]
        known = [x["wp"] for x in items if x["wp"] != "unknown"]
        own = [x["wp"] for x in items if x["kind"] == "ats" and x["wp"] != "unknown"]   # the company's own board knows best
        wp = own[0] if own else next((w for w in ("hybrid", "onsite", "remote") if w in known), "unknown")
        if "hungary" in tags and not any(geo.countries_in(l) for l in locs + hints):
            hints.append("Hungary")   # a Hungarian company that doesn't name the city
        g = classify.geo_and_eligibility({"locations": locs, "geo_hint": hints}, (p["title"] + "\n" + desc).lower(), wp)
        return dict(g, wp=wp)

    # ---------- 6. lifecycle ----------
    def lifecycle(self):
        meta = self.state["jobs"]
        # The day each source was first read: jobs without a posting date that were already there that day
        # have no real date, so they are kept out of the "posted in the last N days" filters.
        src_first = self.state.setdefault("src_first", {})
        seen_by = {}
        for jid, r in self.cur.items():
            f = meta.get(jid, {}).get("first", TODAY)
            for s in r.get("sources", []):
                seen_by[s.get("n")] = min(seen_by.get(s.get("n"), TODAY), f)
        for n, f in seen_by.items():
            src_first.setdefault(n, f)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for jid, r in self.cur.items():
            m = meta.setdefault(jid, {"first": TODAY, "first_at": now})
            m.pop("closed", None)
            m["last"] = TODAY
            r["first"], r["last"] = m["first"], TODAY
            r["seen"] = m.get("first_at") or m["first"] + "T00:00:00+00:00"   # when the radar first found it; the site's "New" badge
            if not r.get("posted"):
                start = min((src_first.get(s.get("n"), TODAY) for s in r.get("sources", [])), default=TODAY)
                if r["first"] <= start:
                    r["undated"] = True
            res = m.get("res")
            if _usable(res):
                self._apply_cached_research(r, res)
            elif r["kind"] != "ats" and m.get("live") and days_between(m.get("checked"), TODAY) < 3 and r.get("hu") == "no":
                r["live"], r["checked"] = m["live"], m["checked"]
            m.pop("llm", None)
        carried = closed = dropped = 0
        for jid, old in self.prev.items():
            if jid in self.cur:
                continue
            m = meta.get(jid, {})
            if not classify.title_family(old.get("title", "")):   # role rules changed since it was collected
                dropped += 1
                meta.pop(jid, None)
                continue
            if old.get("live") == "closed":
                if days_between(old.get("closed"), TODAY) <= 14:
                    self.cur[jid] = old
                else:
                    dropped += 1
                    meta.pop(jid, None)
                continue
            if old.get("kind") == "ats":
                keys = [s.get("b") for s in old.get("sources", []) if s.get("b")]
                gone_from_stapply = self.stapply_fresh and any(k == "stapply" or self.stapply_covers(k) for k in keys)
                if keys and (any(k in self.ok_boards for k in keys) or gone_from_stapply):
                    old.update(live="closed", closed=TODAY)
                    m["closed"] = TODAY
                    closed += 1
                else:
                    carried += 1
                res = m.get("res")
                if _usable(res):
                    self._apply_cached_research(old, res)
                self.cur[jid] = old
            else:
                if old.get("posted") and old["posted"] < (date.fromisoformat(TODAY) - timedelta(days=400)).isoformat():
                    old.pop("posted")
                if days_between(old.get("last"), TODAY) > 5 or _JUNK_TITLE.search(old.get("title", "")) \
                        or (old.get("kind") == "search" and search.junk(old.get("title"), old.get("url"))):
                    dropped += 1
                    meta.pop(jid, None)
                    continue
                res = m.get("res")
                if _usable(res):
                    self._apply_cached_research(old, res)
                self.cur[jid] = old
                carried += 1
        log(f"lifecycle: {closed} closed, {carried} carried over, {dropped} dropped")

    def _apply_cached_research(self, r, res):
        """Re-apply persisted preliminary research so subsequent runs don't lose verified location data."""
        r["_researched"] = True
        if r.get("kind") != "ats" and res.get("live"):
            r["live"] = res["live"]
        if res.get("at"):
            r["checked"] = res["at"]
        if res.get("live") == "closed":
            r["live"] = "closed"
            r["closed"] = res.get("closed") or res.get("at") or TODAY
            return
        for k in ("company", "dom", "loc", "cc", "region", "wp", "hu", "huw", "emp", "sen", "senw",
                  "flags", "posted", "imp", "snip", "rq"):
            if k in res and res[k] is not None:
                r[k] = res[k]
        if res.get("locs"):
            r["_locs"] = res["locs"]
        if res.get("rurl"):
            r["_resolved_url"] = res["rurl"]
        if res.get("ok"):
            r["res"] = True

    # ---------- 7. preliminary research & verification on real job pages ----------
    def verify(self, limit=500):
        """Research candidate jobs on their real page, ATS API and apply form before publishing."""
        def needs_research(r):
            if r.get("live") == "closed":
                return False
            if r.get("hu") in ("yes", "maybe"):
                if not r.get("_researched"):
                    return True
                return r.get("kind") != "ats" and days_between(r.get("checked"), TODAY) >= 3
            return r.get("kind") != "ats" and (r.get("live") == "listed" or days_between(r.get("checked"), TODAY) >= 3)

        todo = [r for r in self.cur.values() if needs_research(r)]
        # Always research Hungary "yes" first (catch false positives), then "maybe", then remaining board liveness checks.
        todo.sort(key=lambda r: (HU_RANK.get(r.get("hu"), 2), r.get("kind") == "ats"))
        todo = todo[:limit]
        if not todo or self.time_left() < 300:
            return
        log(f"researching {len(todo)} jobs on their own pages and apply forms")

        def one(r):
            try:
                return r, verify.check({"url": r["url"], "apply_url": r.get("apply"), "source": r["sources"][0]["n"] if r.get("sources") else ""})
            except Exception:
                return r, ("unverified", {})

        reclassified = closed = 0
        with cf.ThreadPoolExecutor(16) as ex:
            for r, (live, fill) in ex.map(one, todo):
                old_hu = r.get("hu")
                m = self.state["jobs"].setdefault(r["id"], {"first": TODAY})
                if live == "closed":
                    r["live"], r["checked"], r["closed"] = "closed", TODAY, TODAY
                    m["live"], m["checked"], m["closed"] = "closed", TODAY, TODAY
                    m["res"] = {"v": RESEARCH_VERSION, "at": TODAY, "live": "closed", "closed": TODAY, "ok": True}
                    closed += 1
                    continue
                if r.get("kind") != "ats":
                    r["live"] = live
                r["checked"] = TODAY
                m["live"], m["checked"] = r["live"], TODAY
                self._apply_research(r, live, fill)
                if r.get("hu") != old_hu:
                    reclassified += 1
                self._save_research(m, r, ok=(live == "page live"))
        log(f"  research: {reclassified} eligibility changes, {closed} closed")

    def _save_research(self, m, r, ok=False):
        rec = {"v": RESEARCH_VERSION, "pv": PLACES_VERSION, "at": TODAY, "live": r.get("live"), "ok": ok}
        for k in ("company", "dom", "loc", "cc", "region", "wp", "hu", "huw", "emp", "sen", "senw",
                  "flags", "posted", "imp", "snip", "rq"):
            v = r.get(k)
            if v not in (None, "", [], {}):
                rec[k] = v
        if r.get("_locs"):
            rec["locs"] = r["_locs"][:8]
        if r.get("_resolved_url") and r["_resolved_url"] != r.get("url"):
            rec["rurl"] = r["_resolved_url"]
        m["res"] = rec

    def _apply_research(self, r, live, fill):
        """Merge researched page/ATS/apply-form data and re-run location and eligibility."""
        from .model import make_job
        r["_researched"] = True
        fill = fill or {}
        if fill.get("resolved_url"):
            r["_resolved_url"] = fill["resolved_url"]
        if fill.get("company") and is_bad_company(r.get("company")) and not is_bad_company(fill["company"]):
            r["company"] = fill["company"]
        if fill.get("org_url") and not r.get("dom"):
            r["dom"] = company_domain(fill["org_url"])
        if fill.get("posted") and not r.get("posted"):
            floor = (date.fromisoformat(TODAY) - timedelta(days=400)).isoformat()
            if fill["posted"] >= floor:
                r["posted"] = min(fill["posted"], TODAY)

        orig_desc = r.get("_desc") or r.get("snip") or ""
        new_desc = fill.get("description") or ""
        desc = new_desc if len(new_desc) > len(orig_desc) else orig_desc
        if new_desc and len(new_desc) >= 300 and r.get("kind") != "ats":
            desc = new_desc  # real job page text beats aggregator summary
        if desc:
            r["_desc"] = desc
            r["snip"] = desc[:320]

        qs = fill.get("screening_questions") or r.get("rq") or []
        if qs:
            r["rq"] = qs[:4]

        # If we couldn't verify a board/search listing on its real page, don't leave it in "From Hungary: Yes".
        if live == "unverified":
            if r.get("hu") == "yes" and (r.get("kind") != "ats" or len(desc) < 120):
                r["hu"] = "maybe"
                huw = r.get("huw") or "Listed as remote"
                if "unverified" not in huw.lower():
                    r["huw"] = f"{huw} (page couldn't be verified)"
            return

        r["res"] = True
        orig_locs = list(r.get("_locs") or ([r["loc"]] if r.get("loc") else []))
        fill_locs = [l for l in (fill.get("locations") or []) if l]
        has_concrete_fill = any(geo.countries_in(l) for l in fill_locs)
        if has_concrete_fill:
            # Drop vague aggregator placeholders ("Remote", "Multiple locations", "Anywhere") once the real page gives concrete places.
            kept = [l for l in orig_locs if not _VAGUE_LOC.match(l.strip())] if r.get("kind") != "ats" else orig_locs
            locs = list(dict.fromkeys(fill_locs + kept))
        else:
            locs = list(dict.fromkeys(orig_locs + fill_locs))

        hints = list(dict.fromkeys((r.get("_hints") or []) + (fill.get("geo_hint") or [])))
        if "hungary" in (r.get("tags") or []) and not any(geo.countries_in(l) for l in locs + hints):
            hints.append("Hungary")

        wp_hint = fill.get("workplace_hint") or (None if r.get("wp") in (None, "unknown") else r.get("wp"))
        j = make_job(title=r["title"], company=r.get("company", ""), url=r["url"], source="verify", kind=r.get("kind", "board"),
                     locations=locs, remote=fill.get("remote_flag"), workplace=wp_hint, description=desc,
                     emp=fill.get("emp_hint") or r.get("emp") or [], extra_geo=hints)
        if qs:
            j["screening_questions"] = qs

        low = (r["title"] + "\n" + desc).lower()
        wp = classify.workplace(j, low)
        g = classify.geo_and_eligibility(j, low, wp)

        hu, huw = g["hu"], g["hu_why"]
        if hu == "yes" and r.get("kind") != "ats" and len(desc) < 120:
            hu = "maybe"
            huw = f"{huw} (page had no readable description)"

        r.update(wp=wp, hu=hu, huw=huw, region=g["region"], cc=g["countries"], _locs=locs, _hints=hints)
        if locs:
            r["loc"] = loc_label(locs, g["countries"])

        # Re-run employment, language flags, seniority from experience and impact on the full researched text.
        if len(desc) > len(orig_desc) or fill.get("emp_hint"):
            emp = list(r.get("emp") or [])
            for e in classify.employment(j, low):
                if e not in emp:
                    emp.append(e)
            r["emp"] = emp
            lf = classify.language_flags(low)
            tags = list(r.get("tags") or [])
            if not r.get("imp"):
                it = classify.impact_text(low)
                if it:
                    r["imp"] = "Ad " + it
                    if "impact" not in tags:
                        tags.append("impact")
                        r["tags"] = tags
            sen, senw = r.get("sen", "unspecified"), r.get("senw")
            if sen == "unspecified":
                yr = classify.years_required(desc)
                if yr:
                    sen, senw = classify.level_from_years(yr[0]), f"Ad asks for {yr[1]} of experience"
                    r["sen"], r["senw"] = sen, senw
            r["flags"] = classify.flags(low, lf)

    # ---------- 7b. post-research deduplication ----------
    def dedup(self):
        """Merge duplicates across carried-over listings and newly researched company names/ATS URLs."""
        groups = dedup.cluster_records(list(self.cur.values()))
        meta = self.state["jobs"]
        out = {}
        merged = 0
        for g in groups:
            primary, dropped = dedup.merge_records(g)
            out[primary["id"]] = primary
            merged += len(dropped)
            pm = meta.setdefault(primary["id"], {"first": primary.get("first") or TODAY})
            for did in dropped:
                dm = meta.get(did) or {}
                if dm.get("alerted") and not pm.get("alerted"):
                    pm["alerted"] = dm["alerted"]
        self.cur = out
        log(f"dedup: merged {merged} duplicate listings ({len(self.cur)} unique)")
        self.tidy()

    # ---------- 7c. checks before publishing (every run) ----------
    def tidy(self):
        """Three checks on every run, after research:
        1. The same company posting the same title more than once (other regions, other boards) becomes one card.
        2. A copy from a job board or search is closed when the company's own job board was read fine this run
           and no longer lists that title.
        3. Board and search listings that still have no company name after research are dropped.
        4. The listed places are cleaned (repeats, misread places) and joined with the verdict into one place text."""
        meta = self.state["jobs"]
        # 0. a search result's page title in the company field: the place in it belongs to the location
        for r in self.cur.values():
            r.pop("posts", None)   # counted again below
            if r.get("kind") == "search" and r.get("company"):
                r["company"], place = places.split_company(r["company"])
                if place and not r.get("loc"):
                    r["loc"] = place
        # 1. same company + same title
        groups = {}
        for r in self.cur.values():
            if r.get("live") == "closed" or is_bad_company(r.get("company")):
                continue
            groups.setdefault((norm_company(r["company"]), _title_key(r["title"])), []).append(r)
        merged = 0
        for g in groups.values():
            if len(g) < 2:
                continue
            primary, dropped = dedup.merge_records(g)
            self.cur[primary["id"]] = primary   # merge_records returns a new record
            primary["posts"] = len({dedup.canonical_job_url(r.get("url")) for r in g})   # the same page found twice is one posting
            for did in dropped:
                self.cur.pop(did, None)
                dm = meta.get(did) or {}
                if dm.get("alerted"):
                    meta.setdefault(primary["id"], {"first": primary.get("first") or TODAY})["alerted"] = dm["alerted"]
            merged += len(dropped)
        # 2. stale copies: compare with what the company's own board lists today
        read_ok = lambda k: k in self.ok_boards or (self.stapply_fresh and self.stapply_covers(k))
        on_board = {}
        for r in self.cur.values():
            if r.get("kind") == "ats" and r.get("live") != "closed":
                k = detect.parse_ats_url(r.get("url")) or detect.parse_ats_url(r.get("apply"))
                if k:
                    on_board.setdefault(k, set()).add(_title_key(r["title"]))
        stale = 0
        for r in self.cur.values():
            if r.get("kind") == "ats" or r.get("live") == "closed":
                continue
            keys = {detect.parse_ats_url(u) for u in (r.get("apply"), r.get("url"), r.get("_resolved_url"))} - {None}
            for k in keys:
                if read_ok(k) and not any(_same_title(_title_key(r["title"]), t) for t in on_board.get(k, set())):
                    r.update(live="closed", closed=TODAY, gone="No longer on the company's own job board")
                    m = meta.setdefault(r["id"], {"first": r.get("first") or TODAY})
                    m["closed"] = TODAY
                    stale += 1
                    break
        # 2b. a company field that is really a page notice ("Job is closed:") means the posting is gone
        for r in self.cur.values():
            if r.get("live") != "closed" and verify.CLOSED.search(r.get("company") or ""):
                r.update(live="closed", closed=TODAY, company="", gone="The job page says it is closed")
                stale += 1
        # 3. no company after research
        nameless = [jid for jid, r in self.cur.items() if r.get("kind") != "ats" and is_bad_company(r.get("company"))
                    and (r.get("_researched") or r.get("res") or r.get("live") == "unverified")]
        for jid in nameless:
            self.cur.pop(jid)
        # 4. one readable place per job; a country only visible in the listed place still counts for the verdict
        replaced = 0
        for r in self.cur.values():
            listed = [p for p in places.parts(r.get("loc")) if not places.misread(p)]
            here = {c for p in listed for c in geo.countries_in(p)}
            # An office job is where its places are. A remote job's countries can also come from the ad text, so those stay.
            vague = re.search(r"\d+ (?:other )?places\b", r.get("loc") or "") or geo.has_any((r.get("loc") or "").lower(), geo.WORLDWIDE)
            misread = r.get("wp") != "remote" and set(r.get("cc") or []) != here and not vague
            if here and r.get("live") != "closed" and (not r.get("cc") or misread):
                text = (r.get("title", "") + "\n" + (r.get("_desc") or r.get("snip") or "")).lower()
                g = classify.geo_and_eligibility({"locations": listed, "geo_hint": r.get("_hints")}, text, r.get("wp") or "unknown")
                r.update(hu=g["hu"], huw=g["hu_why"], region=g["region"], cc=g["countries"])
                replaced += 1
            r["loc"] = places.tidy(r.get("loc"))
            r["place"] = places.badge(r.get("huw"), r["loc"], r.get("cc"))
        self.tidy_stats = {"merged": merged, "stale": stale, "nameless": len(nameless)}
        log(f"tidy: {merged} repeat postings merged, {stale} stale board copies closed, {len(nameless)} listings without a company dropped, "
            f"{replaced} verdicts corrected from the listed place")

    # ---------- 8. leads: funding news and gigs ----------
    def leads(self):
        """Funding news and freelance gigs. Read once a day; the second run of the day reuses them."""
        st = self.state.setdefault("leads", {})
        prev = load(PUB / "leads.json", {"leads": []})
        if st.get("last") == TODAY and not self.full and prev.get("leads"):
            self.lead_stats = st.get("stats", {})
            log("leads: already read today")
            if any(l.get("type") == "gig" and "cc" not in l for l in prev["leads"]):
                save(PUB / "leads.json", dict(prev, leads=_with_countries(prev["leads"])))
            return
        funders = [x["name"] for x in load(CFG / "funders.json", {"funders": []})["funders"]]
        items, stats = leads.collect(self.profile, load(CFG / "leads.json"), self.companies, prev.get("leads", []), funders, log=log)
        save(PUB / "leads.json", {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "count": len(items), "leads": _with_countries(items)})
        st.update(last=TODAY, stats=stats)
        self.lead_stats = stats

    # ---------- 9. alerts ----------
    def alerts(self):
        cfg = self.profile["alerts"]
        meta = self.state["jobs"]
        fresh = []
        for r in self.cur.values():
            m = meta.get(r["id"], {})
            if m.get("alerted") or r.get("live") == "closed" or r.get("first") != TODAY or r.get("undated") \
                    or (r.get("posted") and days_between(r["posted"][:10], TODAY) > 14):
                continue
            ok_place = r["hu"] in cfg["hu"] or (cfg.get("also_hungary_onsite") and "HU" in r.get("cc", []))
            if ok_place:
                fresh.append(r)
        fresh.sort(key=lambda r: r.get("posted") or "", reverse=True)
        fresh.sort(key=lambda r: "impact" not in (r.get("tags") or []))   # stable: impact jobs first
        # First run: everything is "new", so send one digest of the top matches and mark the rest as seen.
        batch = fresh[: cfg["max_per_run"]]
        payload = [{"title": r["title"], "company": r["company"] or "Unknown", "hu_why": r["huw"], "impact": "impact" in (r.get("tags") or []),
                    "loc": r["loc"], "url": r["url"], "apply_url": r.get("apply")} for r in batch]
        sent = alert.send(payload, self.site_url)
        for r in (fresh if self.first_run else batch):
            meta[r["id"]]["alerted"] = TODAY
        self.alert_count = sent
        log(f"alerts: {sent} sent ({len(fresh)} qualified)")

    # ---------- 10. publish ----------
    def publish_companies(self, open_jobs):
        news = [x for x in load(PUB / "leads.json", {"leads": []}).get("leads", []) if x.get("type") == "funding"]
        rows = _company_rows(self.companies, self.bstate["companies"], open_jobs, news, self.hidden, self.pstate.get("rounds", {}))
        save(PUB / "companies.json", {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "count": len(rows), "companies": rows})

    def publish(self):
        jobs = []
        for r in self.cur.values():
            out = {k: v for k, v in r.items() if not k.startswith("_") and v not in (None, "", [], {})}
            if out.get("sources"):
                out["sources"] = [{k: v for k, v in x.items() if not (k == "u" and v == out.get("url"))} for x in out["sources"]]
            jobs.append(out)
        jobs.sort(key=lambda r: r.get("seen") or r.get("first") or "", reverse=True)   # newest first
        jobs.sort(key=lambda r: r.get("live") == "closed")   # stable: closed ones last
        save(PUB / "jobs.json", {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "count": len(jobs), "jobs": jobs})

        src_rows = []
        for s in self.sources:
            h = self.src_health.get(s["id"], {})
            src_rows.append({"id": s["id"], "name": s["name"], "url": s["url"], "origin": s.get("origin", ""), "enabled": s.get("enabled", True),
                             "search": s.get("search", False), "adapter": h.get("adapter") or s.get("adapter"), "ok": h.get("ok"),
                             "count": h.get("count", 0), "error": h.get("error"), "note": s.get("note"),
                             "impact": bool(s.get("impact")), "direct": s.get("direct") or s["url"], "closed": bool(s.get("closed")),
                             "why": (h.get("why") or {}).get("reason") or ("paused" if not s.get("enabled", True) else None),
                             "via": (h.get("why") or {}).get("via")})
        for i, m in enumerate(self.port.manual()):   # portfolio pages that can't be read automatically
            src_rows.append({"id": f"vc{i}:{m['name']}", "name": m["name"], "url": m["url"], "direct": m["url"], "why": m["why"],
                             "impact": True, "enabled": True, "count": 0})
        comp = self.bstate["companies"]
        open_jobs = [j for j in jobs if j.get("live") != "closed"]
        meta = {
            "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "duration_s": round(time.time() - self.t0),
            "full": self.full,
            "counts": {"open": len(open_jobs), "new_today": sum(1 for j in open_jobs if j.get("first") == TODAY),
                       "hu_yes": sum(1 for j in open_jobs if j.get("hu") == "yes"), "alerts": getattr(self, "alert_count", 0),
                       "closed_recent": len(jobs) - len(open_jobs)},
            "sources": src_rows,
            "stapply": dict(self.state.get("stapply", {}), covered_boards=len(self.stapply_boards), skipped_boards=self.stapply_skipped,
                            on=self.stapply_ok),
            "boards": {"tracked": len(self.board_health), "ok": len(self.ok_boards),
                       "failed": [{"key": k, "company": h["company"], "error": h["error"]} for k, h in self.board_health.items() if not h["ok"]][:80],
                       "discovered": len(self.bstate["discovered"])},
            "portfolios": {"funds_read": sum(1 for x in self.pstate.get("funds", {}).values() if x.get("status") == "ok"),
                           "funds": len(self.pstate.get("funds", {})),
                           "companies_found": len(self.pstate.get("companies", {})),
                           "european": sum(1 for x in self.pstate.get("companies", {}).values() if x.get("eu"))},
            "companies": {"total": len(self.companies), "with_board": sum(1 for c in self.companies if (comp.get(c["name"]) or {}).get("board"))},
            "search": self.search_stats,
            "leads": getattr(self, "lead_stats", {}),
            "tidy": getattr(self, "tidy_stats", {}),
            "countries": geo.COUNTRY_NAMES,
            "hidden": self.profile.get("hidden_companies", []),
            "hidden_jobs": self.profile.get("hidden_jobs", []),
        }
        save(PUB / "meta.json", meta, pretty=True)
        self.publish_companies(open_jobs)
        # state: keep job meta for 60 days after last sighting
        jm = self.state["jobs"]
        for jid in list(jm):
            if jid not in self.cur and days_between(jm[jid].get("last"), TODAY) > 60:
                del jm[jid]
        self.state["runs"] = (self.state.get("runs", []) + [{"date": TODAY, "s": meta["duration_s"], **meta["counts"]}])[-60:]
        save(DATA / "state.json", self.state)
        save(DATA / "boards.json", self.bstate, pretty=True)
        save(DATA / "portfolio.json", self.pstate, pretty=True)
        log(f"published {len(jobs)} jobs ({meta['counts']['open']} open, {meta['counts']['new_today']} new, {meta['counts']['hu_yes']} doable from Hungary)")


def _title_key(t):
    """'Senior Product Designer - Remote (EMEA)' -> 'senior product designer'. Keeps the level, drops places and notes."""
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", (t or "").lower())
    t = re.split(r"\s+[-–—|/]\s+|,\s", t)[0]
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _same_title(a, b):
    """Loose match, so a board's rewording of a title doesn't close a job that is still open."""
    if not a or not b:
        return False
    if a == b or a in b or b in a:
        return True
    wa, wb = set(a.split()), set(b.split())
    return len(wa & wb) / len(wa | wb) >= 0.6


def _company_rows(companies, comp_state, open_jobs, news=(), hidden=frozenset(), rounds=None):
    """One row per followed company for the site's Companies tab (the site shows Follow the Money and newly funded
    companies by default): what it does, funding news, open design jobs. Hidden companies are left out.
    Funding news feeds the list: a story about a followed company is attached to it (and marks it recently
    funded); a funded company that isn't followed yet is added with the tag 'funding-news'."""
    recent = (date.fromisoformat(TODAY) - timedelta(days=90)).isoformat()
    by_name, extra = {}, {}
    for x in news:
        r, _ = portfolio.round_of(x["title"])
        stage, est = portfolio.stage_of(r, x.get("amount"))
        item = {"t": x["title"], "u": x["url"], "d": x.get("date"), "a": x.get("amount") or None, "r": r, "s": stage, "e": est or None}
        if x.get("dated") == "feed" and "news.google.com" in x["url"]:
            item["dq"] = 1   # date not confirmed on the article
        for n in x.get("known") or []:
            by_name.setdefault(n, []).append(item)
        if not x.get("known") and x.get("co") and not x.get("fund") and norm_company(x["co"]) not in hidden:
            e = extra.setdefault(norm_company(x["co"]), {"n": x["co"], "cats": [], "news": [], "hu": False})
            e["news"].append(item)
            e["cats"] += [c for c in x.get("cats") or [] if c not in e["cats"]]
            e["hu"] = e["hu"] or bool(x.get("hu"))
    count = {}
    for j in open_jobs:
        k = norm_company(j.get("company"))
        if k:
            count[k] = count.get(k, 0) + 1
    rows = []
    for c in companies:
        if norm_company(c["name"]) in hidden:
            continue
        st = comp_state.get(c["name"]) or {}
        row = {"n": c["name"], "site": c.get("site"), "careers": c.get("careers") or None, "tags": c.get("tags", []),
               "cats": c.get("cats"), "region": c.get("region"), "loc": c.get("loc"), "type": c.get("type"), "offer": c.get("offer"),
               "about": c.get("about"), "funding": c.get("funding"), "bcorp": c.get("bcorp"), "board": bool(st.get("board")),
               "jobs": count.get(norm_company(c["name"]), 0), "dom": company_domain(c.get("site")), "backers": c.get("backers")}
        items = sorted(by_name.get(c["name"], []), key=lambda i: i.get("d") or "", reverse=True)[:5]
        lr = (rounds or {}).get(c["name"]) or {}
        if not items and lr.get("t"):   # funding news found by the per-company lookup
            items = [{"t": lr["t"], "u": lr["u"], "d": lr.get("d"), "a": lr.get("amount"), "r": lr.get("round"), "s": lr.get("stage"),
                      "e": lr.get("est") or None}]
        last = next((i for i in items if i.get("s")), None)
        if last:
            row["round"] = {"r": last.get("r"), "s": last["s"], "a": last.get("a"), "d": last.get("d"), "e": last.get("e")}
        if items:
            row["news"] = items
            row["recent"] = (items[0].get("d") or "") >= recent
        extra.pop(norm_company(c["name"]), None)
        rows.append({k: v for k, v in row.items() if v not in (None, "", [], False)} | {"jobs": row["jobs"]})
    for k, e in extra.items():
        items = sorted(e["news"], key=lambda i: i.get("d") or "", reverse=True)[:5]
        last = next((i for i in items if i.get("s")), None)
        rows.append({"n": e["n"], "tags": ["ftm", "funding-news"] + (["hungary"] if e["hu"] else []), "cats": e["cats"], "news": items,
                     "round": {"r": last.get("r"), "s": last["s"], "a": last.get("a"), "d": last.get("d"), "e": last.get("e")} if last else None,
                     "recent": (items[0].get("d") or "") >= recent, "region": "Hungary" if e["hu"] else None, "jobs": count.get(k, 0)})
        rows[-1] = {k2: v for k2, v in rows[-1].items() if v not in (None, "", [], False)} | {"jobs": rows[-1]["jobs"]}
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="weekly extras: site searches, re-detect boards")
    ap.add_argument("--no-search", action="store_true")
    ap.add_argument("--no-boards", action="store_true")
    args = ap.parse_args(argv)
    r = Run(full=args.full)
    steps = [("portfolios", r.portfolios), ("detect", r.detect_companies), ("stapply", r.read_stapply), ("sources", r.run_sources)]
    if not args.no_search:
        steps.append(("search", r.run_search))
    steps.append(("harvest", r.harvest))
    if not args.no_boards:
        steps += [("sites", r.find_sites), ("boards", r.run_boards)]
    steps += [("process", r.process), ("lifecycle", r.lifecycle), ("verify", r.verify), ("dedup", r.dedup), ("leads", r.leads), ("rounds", r.rounds), ("alerts", r.alerts), ("publish", r.publish)]
    for name, fn in steps:
        t = time.time()
        try:
            fn()
        except Exception:
            log(f"step {name} crashed:\n{traceback.format_exc()}")
            if name in ("process", "publish"):
                sys.exit(1)
        log(f"[{name}] {time.time() - t:.1f}s")


if __name__ == "__main__":
    main()
