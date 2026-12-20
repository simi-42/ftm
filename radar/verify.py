"""Preliminary research on a job's real page, ATS API, and application form before publishing."""
import json
import re
from urllib.parse import urljoin, urlparse

from . import geo, http
from .adapters.boards import jsonld_jobs
from .model import TODAY, html_to_text, is_bad_company, parse_date

DESC_LIMIT = 10000

CLOSED = re.compile(
    r"no longer accepting applications|no longer available|position has been filled|job has expired|this job (?:has )?(?:been )?closed|"
    r"position is closed|posting (?:has )?closed|applications? (?:are|is) (?:now )?closed|job not found|vacancy has been filled|"
    r"this job is no longer|role has been filled|nicht mehr verfügbar|stelle ist (?:bereits )?besetzt|job you are looking for (?:is|was) not found|"
    r"this posting is no longer|page you(?:'re| are) looking for (?:doesn't|does not) exist|"
    r"(?:job|position|vacancy|role|posting) is (?:now )?closed|(?:job|vacancy|position|posting) (?:has )?expired|deadline (?:has )?passed|"
    r"no longer open|closed for applications|not accepting applications", re.I)

_NOISE_BLOCK = re.compile(r"<(script|style|noscript|svg|nav|header|footer|aside|template)\b[^>]*>.*?</\1>", re.I | re.S)
_MAIN_BLOCK = re.compile(r"<(main|article)\b[^>]*>(.*?)</\1>", re.I | re.S)
_LABEL = re.compile(r"<(?:label|legend)\b[^>]*>(.*?)</(?:label|legend)>", re.I | re.S)
_Q_RELEVANT = re.compile(
    r"\b(?:liv(?:e|ing)|resid(?:e|ing|ency|ent)|locat(?:ed|ion)|based\s+in|country|countries|city|cities|"
    r"relocat\w*|mov(?:e|ing)\s+to|work\s+(?:in|from|permit|authori[sz]ation|visa|rights?)|"
    r"authori[sz](?:ed|ation)|eligible\s+to\s+work|right\s+to\s+work|visa|sponsorship|citizenship|"
    r"time\s*zone|timezone|office|hybrid|on-?site|commut\w*|wohnsitz|wohnen|leben|arbeitserlaubnis|standort)\b", re.I)

_AGGREGATOR_HOSTS = (
    "uxjobs.io", "remoterocketship.com", "weloveproduct.co", "hardproblems.com", "arbeitnow.com", "arbeitnow.nl",
    "himalayas.app", "dribbble.com", "4dayweek.io", "remotive.com", "remoteok.com", "weworkremotely.com",
    "workingnomads.com", "jobicy.com", "welcometothejungle.com", "wellfound.com", "builtin.com", "escapethecity.org",
    "productjobsanywhere.com", "realworkfromanywhere.com", "jobspresso.co", "berlinstartupjobs.com", "impactpool.org",
)

# Specific single-job ATS URL patterns
_ATS_JOB_PATTERNS = [
    ("personio", re.compile(r"https?://([a-z0-9-]+)\.jobs\.personio\.(de|com)/job/(\d+)", re.I)),
    ("greenhouse", re.compile(r"https?://(?:job-boards|boards)(\.eu)?\.greenhouse\.io/([A-Za-z0-9_-]+)/jobs/(\d+)", re.I)),
    ("lever", re.compile(r"https?://jobs(\.eu)?\.lever\.co/([A-Za-z0-9_.-]+)/([0-9a-f]{8}-[0-9a-f-]{20,})", re.I)),
    ("ashby", re.compile(r"https?://jobs\.ashbyhq\.com/([A-Za-z0-9_.%-]+)/([0-9a-f]{8}-[0-9a-f-]{20,})", re.I)),
    ("smartrecruiters", re.compile(r"https?://(?:jobs|careers)\.smartrecruiters\.com/([A-Za-z0-9_-]+)/(\d+)", re.I)),
    ("recruitee", re.compile(r"https?://([a-z0-9-]+)\.recruitee\.com/o/([A-Za-z0-9_-]+)", re.I)),
    ("workable", re.compile(r"https?://apply\.workable\.com/([A-Za-z0-9_-]+)/j/([A-Za-z0-9]+)", re.I)),
    ("bamboohr", re.compile(r"https?://([a-z0-9-]+)\.bamboohr\.com/careers/(\d+)", re.I)),
]
_HREF = re.compile(r"""href=["'](https?://[^"'\s<>]+)["']""", re.I)


def _cn(code):
    return geo.COUNTRY_NAMES.get((code or "").upper(), code or "")


def _clean_question(text):
    t = re.sub(r"\s*\(required\)\s*|\s*\*+\s*$", "", html_to_text(text or "")).strip()
    t = re.sub(r"\s+", " ", t)
    if 12 <= len(t) <= 280 and _Q_RELEVANT.search(t):
        return t
    return None


def filter_questions(raw_list):
    """Keep unique location/residency/work-authorization screening questions."""
    out, seen = [], set()
    for q in raw_list or []:
        c = _clean_question(q)
        if c and c.lower() not in seen:
            seen.add(c.lower())
            out.append(c)
    return out[:6]


def extract_questions_from_html(page):
    """Extract location/residency screening questions from HTML <label>/<legend> elements."""
    raw = [m.group(1) for m in _LABEL.finditer(page or "")]
    return filter_questions(raw)


def extract_page_text(page):
    """Extract readable body text from a job page, preferring <main>/<article> and stripping nav/footer/scripts."""
    if not page:
        return ""
    cleaned = _NOISE_BLOCK.sub(" ", page)
    m = _MAIN_BLOCK.search(cleaned)
    body = m.group(2) if m and len(m.group(2)) > 400 else cleaned
    return html_to_text(body, DESC_LIMIT)


def _parse_ats_job_url(url):
    if not url:
        return None, None
    for kind, pat in _ATS_JOB_PATTERNS:
        m = pat.search(url)
        if m:
            return kind, m.groups()
    return None, None


def _find_ats_job_url(page, base_url):
    """Find a direct outbound ATS single-job link on an aggregator page."""
    base_host = urlparse(base_url).netloc.lower()
    if not any(base_host == h or base_host.endswith("." + h) for h in _AGGREGATOR_HOSTS):
        return None
    for m in _HREF.finditer(page or ""):
        u = m.group(1)
        kind, _ = _parse_ats_job_url(u)
        if kind:
            return u
    return None


def _extract_ashby_appdata(page):
    """Parse window.__appData JSON embedded in Ashby job pages (includes full description and applicationForm)."""
    m = re.search(r"window\.__appData\s*=\s*(\{.*?\});\s*</script>", page or "", re.S)
    if not m:
        return {}
    try:
        data = json.loads(m.group(1))
    except json.JSONDecodeError:
        return {}
    posting = data.get("posting") if isinstance(data, dict) else None
    if not isinstance(posting, dict):
        return {}
    fill = {}
    org = data.get("organization") if isinstance(data.get("organization"), dict) else {}
    if org.get("name"):
        fill["company"] = org["name"]
    locs = []
    if posting.get("locationName"):
        locs.append(posting["locationName"])
    for sec in posting.get("secondaryLocationNames") or []:
        if sec and sec not in locs:
            locs.append(sec)
    addr = ((posting.get("address") or {}).get("postalAddress") or {})
    if addr.get("addressCountry"):
        fill["geo_hint"] = [addr["addressCountry"]]
    if locs:
        fill["locations"] = locs
    if posting.get("workplaceType"):
        fill["workplace_hint"] = str(posting["workplaceType"]).lower()
    if isinstance(posting.get("isRemote"), bool):
        fill["remote_flag"] = posting["isRemote"]
    desc = posting.get("descriptionPlain") or html_to_text(posting.get("descriptionHtml") or "", DESC_LIMIT)
    if desc:
        fill["description"] = desc[:DESC_LIMIT]
    if posting.get("employmentType"):
        fill["emp_hint"] = [posting["employmentType"]]
    if posting.get("publishedDate"):
        fill["posted"] = parse_date(posting["publishedDate"])
    qs = []
    for sec in ((posting.get("applicationForm") or {}).get("sections") or []):
        for f in (sec.get("fields") or []):
            fld = f.get("field") if isinstance(f, dict) else None
            if isinstance(fld, dict) and fld.get("title"):
                qs.append(fld["title"])
    qs = filter_questions(qs)
    if qs:
        fill["screening_questions"] = qs
    return fill


def _merge_fill(base, extra):
    """Merge researched details from `extra` (typically a direct ATS source) into `base`."""
    out = dict(base or {})
    for k, v in (extra or {}).items():
        if v in (None, "", [], {}):
            continue
        if k == "description":
            if len(str(v)) > len(str(out.get("description") or "")):
                out["description"] = v
        elif k == "locations":
            cur = list(out.get("locations") or [])
            for loc in v:
                if loc and loc not in cur:
                    cur.append(loc)
            out["locations"] = cur
        elif k == "geo_hint":
            cur = list(out.get("geo_hint") or [])
            for g in v:
                if g and g not in cur:
                    cur.append(g)
            out["geo_hint"] = cur
        elif k == "screening_questions":
            out["screening_questions"] = filter_questions((out.get("screening_questions") or []) + list(v))
        elif k == "company":
            if is_bad_company(out.get("company")) and not is_bad_company(v):
                out["company"] = v
        elif not out.get(k):
            out[k] = v
    return out


def _research_ats(url):
    """Fetch structured single-job details + apply-form screening questions from a known ATS.
    Returns (live, fill) or None if not a known single-job ATS URL or if API needs HTML fallback."""
    kind, parts = _parse_ats_job_url(url)
    if not kind:
        return None
    try:
        if kind == "greenhouse":
            eu, slug, jid = parts
            host = "boards-api.eu.greenhouse.io" if eu else "boards-api.greenhouse.io"
            d = http.get_json(f"https://{host}/v1/boards/{slug}/jobs/{jid}?questions=true", timeout=18, retries=1)
            if not isinstance(d, dict) or not d.get("title"):
                return None
            locs = [(d.get("location") or {}).get("name", "")] + [o.get("name", "") for o in d.get("offices") or []]
            locs = list(dict.fromkeys(l for l in locs if l))
            qs = filter_questions([q.get("label") for q in d.get("questions") or [] if isinstance(q, dict)])
            meta = [str(m.get("value")) for m in d.get("metadata") or [] if m.get("value")]
            fill = {
                "locations": locs,
                "description": html_to_text(d.get("content", ""), DESC_LIMIT),
                "posted": parse_date(d.get("first_published") or d.get("updated_at")),
                "emp_hint": meta,
                "screening_questions": qs,
                "resolved_url": d.get("absolute_url") or url,
                "researched": True,
            }
            return "page live", {k: v for k, v in fill.items() if v not in (None, "", [])}

        if kind == "lever":
            eu, slug, jid = parts
            api = "api.eu.lever.co" if eu else "api.lever.co"
            web = "jobs.eu.lever.co" if eu else "jobs.lever.co"
            p = http.get_json(f"https://{api}/v0/postings/{slug}/{jid}?mode=json", timeout=18, retries=1)
            if not isinstance(p, dict) or not p.get("text"):
                return None
            cats = p.get("categories") or {}
            locs = list(dict.fromkeys(l for l in ([cats.get("location", "")] + list(cats.get("allLocations") or [])) if l))
            desc = (p.get("descriptionPlain", "") + "\n" + "\n".join(
                (l.get("text", "") + "\n" + html_to_text(l.get("content", ""))) for l in p.get("lists") or []) +
                "\n" + p.get("additionalPlain", "")).strip()
            qs = []
            try:
                _, apply_html, _ = http.fetch(f"https://{web}/{slug}/{jid}/apply", timeout=15, retries=0)
                qs = extract_questions_from_html(apply_html[:200000])
            except http.FetchError:
                pass
            fill = {
                "locations": locs,
                "workplace_hint": p.get("workplaceType"),
                "geo_hint": [_cn(p.get("country"))] if p.get("country") else [],
                "description": desc[:DESC_LIMIT],
                "posted": parse_date(p.get("createdAt")),
                "emp_hint": [cats.get("commitment")] if cats.get("commitment") else [],
                "screening_questions": qs,
                "resolved_url": p.get("hostedUrl") or url,
                "researched": True,
            }
            return "page live", {k: v for k, v in fill.items() if v not in (None, "", [])}

        if kind == "smartrecruiters":
            slug, jid = parts
            d = http.get_json(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{jid}", timeout=18, retries=1)
            if not isinstance(d, dict) or not d.get("name"):
                return None
            loc = d.get("location") or {}
            secs = ((d.get("jobAd") or {}).get("sections") or {})
            desc = "\n".join(html_to_text((secs.get(k) or {}).get("text", ""))
                             for k in ("jobDescription", "qualifications", "additionalInformation", "companyDescription")).strip()
            full_loc = loc.get("fullLocation") or ", ".join(x for x in (loc.get("city"), loc.get("region"), _cn(loc.get("country"))) if x)
            wp = "remote" if loc.get("remote") else ("hybrid" if loc.get("hybrid") else None)
            fill = {
                "company": (d.get("company") or {}).get("name"),
                "locations": [full_loc] if full_loc else [],
                "geo_hint": [_cn(loc.get("country"))] if loc.get("country") else [],
                "workplace_hint": wp,
                "remote_flag": loc.get("remote") if isinstance(loc.get("remote"), bool) else None,
                "description": desc[:DESC_LIMIT],
                "posted": parse_date(d.get("releasedDate")),
                "emp_hint": [(d.get("typeOfEmployment") or {}).get("label")] if (d.get("typeOfEmployment") or {}).get("label") else [],
                "resolved_url": d.get("postingUrl") or url,
                "researched": True,
            }
            return "page live", {k: v for k, v in fill.items() if v not in (None, "", [])}

        if kind == "recruitee":
            slug, offer = parts
            data = http.get_json(f"https://{slug}.recruitee.com/api/offers/{offer}", timeout=18, retries=1)
            o = data.get("offer") if isinstance(data, dict) and isinstance(data.get("offer"), dict) else data
            if not isinstance(o, dict) or not o.get("title"):
                return None
            wp = "remote" if o.get("remote") else ("hybrid" if o.get("hybrid") else ("onsite" if o.get("on_site") else None))
            locs = list(dict.fromkeys(x for x in (o.get("location", ""), ", ".join(p for p in (o.get("city"), o.get("country")) if p)) if x))
            qs = filter_questions([q.get("body") or q.get("title") for q in o.get("open_questions") or [] if isinstance(q, dict)])
            fill = {
                "company": o.get("company_name"),
                "locations": locs,
                "geo_hint": [_cn(o.get("country_code"))] if o.get("country_code") else [],
                "workplace_hint": wp,
                "remote_flag": o.get("remote") if isinstance(o.get("remote"), bool) else None,
                "description": html_to_text((o.get("description") or "") + "\n" + (o.get("requirements") or ""), DESC_LIMIT),
                "posted": parse_date(o.get("published_at") or o.get("created_at")),
                "screening_questions": qs,
                "resolved_url": o.get("careers_url") or url,
                "researched": True,
            }
            return "page live", {k: v for k, v in fill.items() if v not in (None, "", [])}

        if kind == "workable":
            slug, code = parts
            d = http.get_json(f"https://apply.workable.com/api/v2/accounts/{slug}/jobs/{code}", timeout=18, retries=1)
            if not isinstance(d, dict) or not d.get("title"):
                return None
            locs = [", ".join(x for x in (l.get("city"), l.get("region"), l.get("country")) if x) for l in d.get("locations") or []]
            loc = d.get("location") or {}
            if not locs and isinstance(loc, dict):
                locs = [", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x)]
            desc = "\n".join(html_to_text(d.get(k) or "") for k in ("description", "requirements", "benefits")).strip()
            wp = d.get("workplace") or ("remote" if d.get("remote") or d.get("telecommuting") else None)
            fill = {
                "locations": [l for l in locs if l],
                "workplace_hint": wp,
                "remote_flag": d.get("remote") if isinstance(d.get("remote"), bool) else None,
                "description": desc[:DESC_LIMIT],
                "posted": parse_date(d.get("published")),
                "emp_hint": [d.get("type")] if d.get("type") else [],
                "resolved_url": url,
                "researched": True,
            }
            return "page live", {k: v for k, v in fill.items() if v not in (None, "", [])}

        if kind == "bamboohr":
            slug, jid = parts
            d = http.get_json(f"https://{slug}.bamboohr.com/careers/{jid}/detail", timeout=18, retries=1)
            jo = (d.get("result") or {}).get("jobOpening") or {}
            if not jo:
                return None
            loc = jo.get("location") or {}
            locs = [", ".join(x for x in (loc.get("city"), loc.get("state"), loc.get("country")) if x)]
            lt = str(jo.get("locationType", ""))
            wp = {"1": "remote", "2": "hybrid", "0": "onsite"}.get(lt)
            fill = {
                "locations": [l for l in locs if l],
                "workplace_hint": wp,
                "remote_flag": jo.get("isRemote") if isinstance(jo.get("isRemote"), bool) else None,
                "description": html_to_text(jo.get("description", ""), DESC_LIMIT),
                "emp_hint": [jo.get("employmentStatusLabel")] if jo.get("employmentStatusLabel") else [],
                "resolved_url": url,
                "researched": True,
            }
            return "page live", {k: v for k, v in fill.items() if v not in (None, "", [])}

        if kind == "personio":
            slug, tld, jid = parts
            base = f"https://{slug}.jobs.personio.{tld}/job/{jid}"
            live, fill = _research_page(base, "personio", follow_ats=False)
            if live == "closed":
                return "closed", {}
            try:
                _, apply_html, _ = http.fetch(f"{base}/apply", timeout=15, retries=0)
                qs = extract_questions_from_html(apply_html[:200000])
                if qs:
                    fill["screening_questions"] = filter_questions((fill.get("screening_questions") or []) + qs)
            except http.FetchError:
                pass
            if live == "page live":
                fill["researched"] = True
            return live, fill

        if kind == "ashby":
            slug, jid = parts
            base = f"https://jobs.ashbyhq.com/{slug}/{jid}"
            return _research_page(base, "ashby", follow_ats=False)

    except http.FetchError as e:
        if e.status in (404, 410):
            return "closed", {}
        return None
    return None


def _research_page(url, source="verify", follow_ats=True):
    """Fetch an HTML job page, check if live, extract JSON-LD, embedded app data, visible text, and screening questions."""
    try:
        status, text, final = http.fetch(url, timeout=20, retries=1)
    except http.FetchError as e:
        if e.status in (404, 410):
            return "closed", {}
        return "unverified", {}
    head = text[:250000]
    fill = {}
    src = {"id": source or "verify", "url": final}
    for j in jsonld_jobs(head, final, src):
        vt = parse_date(j.get("valid_through"))
        if vt and vt < TODAY:
            return "closed", {}
        fill = {k: j[k] for k in ("company", "locations", "description", "workplace_hint", "posted", "emp_hint", "org_url")
                if j.get(k) and not (k == "company" and is_bad_company(j[k]))}
        break
    if "ashbyhq.com" in final:
        fill = _merge_fill(fill, _extract_ashby_appdata(head))
    visible_head = re.sub(r"<[^>]+>", " ", _NOISE_BLOCK.sub(" ", head[:120000]))
    if CLOSED.search(visible_head):
        return "closed", {}
    if final.rstrip("/").count("/") <= 2 and url.rstrip("/").count("/") > 3:
        return "closed", {}  # redirected to a homepage
    if len(fill.get("description") or "") < 300:
        body_text = extract_page_text(head)
        if len(body_text) > len(fill.get("description") or ""):
            fill["description"] = body_text
    qs = extract_questions_from_html(head)
    if qs:
        fill["screening_questions"] = filter_questions((fill.get("screening_questions") or []) + qs)
    if follow_ats:
        ats_url = _find_ats_job_url(head, final)
        if ats_url and ats_url != url and ats_url != final:
            ats_res = _research_ats(ats_url)
            if ats_res:
                ats_live, ats_fill = ats_res
                if ats_live == "closed":
                    return "closed", {}
                fill = _merge_fill(fill, ats_fill)
    fill["resolved_url"] = fill.get("resolved_url") or final
    fill["researched"] = True
    return "page live", fill


def check(job):
    """Research a job on its real ATS API / web page / apply form.
    Returns (live, details). live: 'page live' | 'closed' | 'unverified'."""
    url = job.get("apply_url") or job.get("url")
    if not url or "linkedin.com" in url:
        return "unverified", {}
    ats_res = _research_ats(url)
    if ats_res is not None:
        return ats_res
    # If apply_url wasn't an ATS, also check if primary url is a known ATS (e.g. Personio/Greenhouse)
    alt = job.get("url")
    if alt and alt != url and "linkedin.com" not in alt:
        ats_res = _research_ats(alt)
        if ats_res is not None:
            return ats_res
    return _research_page(url, source=job.get("source", "verify"), follow_ats=True)


research = check
