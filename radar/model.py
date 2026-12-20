"""Job record, text cleaning, dates, keys."""
import hashlib
import html
import re
import unicodedata
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

TODAY = datetime.now(timezone.utc).date().isoformat()

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"[ \t\r\f\v]+")
_BLOCK = re.compile(r"</?(p|div|br|li|ul|ol|h\d|tr|section|article)[^>]*>", re.I)
_SCRIPT = re.compile(r"<(script|style|noscript)[^>]*>.*?</\1>", re.I | re.S)


def html_to_text(s, limit=None):
    if not s:
        return ""
    s = html.unescape(s) if "&lt;" in s else s
    s = _SCRIPT.sub(" ", s)
    s = _BLOCK.sub("\n", s)
    s = _TAG.sub(" ", s)
    s = html.unescape(s)
    s = "\n".join(_WS.sub(" ", line).strip() for line in s.splitlines())
    s = re.sub(r"\n{2,}", "\n", s).strip()
    return s[:limit] if limit else s


def parse_date(v):
    """ISO string, epoch seconds/ms, RFC 822, or relative 'Posted 3 Days Ago'. Returns YYYY-MM-DD or None."""
    if v in (None, "", 0):
        return None
    try:
        if isinstance(v, (int, float)) or (isinstance(v, str) and v.isdigit()):
            n = float(v)
            if n > 1e12:
                n /= 1000
            if n < 1e9:
                return None
            return datetime.fromtimestamp(n, timezone.utc).date().isoformat()
        s = str(v).strip()
        m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
        if m:
            return m.group(1)
        low = s.lower()
        if "today" in low or "just posted" in low:
            return TODAY
        if "yesterday" in low:
            return (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()
        m = re.search(r"(\d+)\+?\s*(day|week|month|hour)s?\s*ago", low)
        if m:
            n, unit = int(m.group(1)), m.group(2)
            days = {"hour": 0, "day": n, "week": 7 * n, "month": 30 * n}[unit]
            return (datetime.now(timezone.utc) - timedelta(days=days)).date().isoformat()
        return parsedate_to_datetime(s).date().isoformat()
    except Exception:
        return None


_GENDER = re.compile(r"\((?:[mwfdxhkn]\s*/\s*){1,3}[mwfdxhkn]\)|\(\s*/\s*n\s*\)|\b[mwfdxhkn]/[mwfdxhkn](?:/[mwfdxhkn])?\b|\(all genders?\)|\(gn\)|\(d/f/m\)|:in\b|\*in\b", re.I)
_CO_SUFFIX = re.compile(r"\b(gmbh|ag|ltd|limited|inc|llc|plc|kft|zrt|nyrt|bv|b\.v\.|sa|s\.a\.|sas|sl|ab|as|a/s|oy|oyj|srl|spa|s\.r\.o\.|sp\. z o\.o\.|co|corp|corporation|group|holding|technologies|labs|hq)\b\.?", re.I)


def clean_title(t):
    t = html.unescape(t or "")
    t = _GENDER.sub("", t)
    t = re.sub(r"\s+", " ", t).strip(" -–—|,")
    return t


_BAD_COMPANY = re.compile(
    r"^(?:[🌍🌎🌏📍🏢💼🌐\U0001F1E6-\U0001F1FF]|"
    r"(?:unknown|multiple|multiple locations|various locations|location not specified|not specified|n/a|"
    r"posted:?|job not on linkedin|estimated|\.\.\.\s*and many more|job is closed|position closed|expired|apply now|apply|"
    r"remote|hybrid|on[- ]?site|in[- ]?office|worldwide|anywhere|full[- ]?time|part[- ]?time|contract|freelance|"
    r"greenhouse|lever|ashby|teamtailor|workable|personio|recruitee|smartrecruiters|workday|bamboohr|breezy|pinpoint|"
    r"(?:senior |sr\.? |lead |staff |principal |junior |mid |entry[- ]?level & junior )?"
    r"(?:product|ux|ui|ux/ui|ui/ux|service|visual|brand|content|interaction|digital)[\w &/-]{0,25}designer?s?|"
    r"content design\s*&\s*ux writing|entry[- ]?level\s*&\s*junior\s+ux)$)", re.I)


def is_bad_company(c):
    s = (c or "").strip()
    return not s or bool(_BAD_COMPANY.search(s))


def norm_company(c):
    c = unicodedata.normalize("NFKC", c or "").lower()
    c = c.replace("&", "and")
    c = _CO_SUFFIX.sub(" ", c)
    c = re.sub(r"^the\s+", "", c)
    return re.sub(r"[^a-z0-9]+", "", c)


_CO_PREFIX = re.compile(r"^(?:careers?\s+at|jobs?\s+at|work\s+at|join|sas|gmbh)\s+", re.I)
_CO_DEDUP_TAIL = (
    "foundation", "international", "technologies", "technology", "financial", "solutions", "software",
    "services", "digital", "global", "bank", "tech", "europe", "romania", "germany", "france",
    "poland", "spain", "netherlands", "sweden", "switzerland", "austria", "ireland", "unitedkingdom",
    "usa", "uk", "us", "ou",
)


def dedup_company(c):
    """Canonical company key for deduplication across brand/entity variants ('Monzo Bank' == 'Monzo')."""
    if is_bad_company(c):
        return ""
    s = unicodedata.normalize("NFKC", c or "").strip()
    s = _CO_PREFIX.sub("", s)
    n = norm_company(s)
    for _ in range(2):
        changed = False
        for suf in _CO_DEDUP_TAIL:
            if n.endswith(suf) and len(n) - len(suf) >= 3:
                n = n[:-len(suf)]
                changed = True
                break
        if not changed:
            break
    return n


_REQ_ID = re.compile(r"\b(?:jr|req|job|ref)[-_ ]?\d{3,}\b|\br\d{5,}\b|#\d{3,}", re.I)
_NOISE_WORDS = (
    r"remote|hybrid|on[- ]?site|onsite|in[- ]?office|worldwide|anywhere|global|international|"
    r"european union|europe|eu|emea|eea|dach|uk|u\.k\.|united kingdom|us|u\.s\.|usa|united states|canada|"
    r"germany|deutschland|france|spain|italy|poland|portugal|netherlands|sweden|switzerland|austria|"
    r"ireland|belgium|denmark|norway|finland|czechia|romania|hungary|ukraine|serbia|croatia|estonia|"
    r"berlin|munich|münchen|hamburg|london|paris|amsterdam|warsaw|krakow|budapest|dublin|lisbon|porto|"
    r"barcelona|madrid|prague|vienna|zurich|stockholm|gothenburg|kyiv|new york|san francisco|toronto|"
    r"full[- ]?time|part[- ]?time|permanent|100%|fully|confirmed|all genders?|f/m/d|m/f/d|m/w/d|d/m/f|h/f"
)
_NOISE_TAG = re.compile(rf"^(?:(?:{_NOISE_WORDS}|[\W_])+)$", re.I)
_TRAILING_NOISE = re.compile(rf"(?:\s*(?:[-–—|/,]|at)\s*(?:(?:{_NOISE_WORDS})[\s,()/]*)+)+$", re.I)
_LEADING_NOISE = re.compile(r"^(?:[\W_]*\b(?:100%\s+|fully\s+)?(?:remote|hybrid|on[- ]?site|onsite|full[- ]?time|part[- ]?time)\b[\s,\-–—:|/]+)+", re.I)
_TRAILING_DATE = re.compile(r"(?:,\s*|\s+-\s+|\s+)(?:remote\s+)?job(?:,\s*|\s+)?(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\s+\d{4})?$", re.I)
_UNWRAP_LEVEL = re.compile(r"\(\s*(senior|sr\.?|lead|staff|principal|mid|mid/senior|confirmed/senior)\s*\)", re.I)


def norm_title(t):
    t = clean_title(t).lower()
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", t)
    t = re.sub(r"[^a-z0-9/ ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def dedup_title(t, company=""):
    """Canonical role title for deduplication: normalizes Sr./UI-UX, strips req IDs and location/remote tags,
    while keeping team/product qualifiers ('Banking' vs 'Payments')."""
    s = unicodedata.normalize("NFKC", clean_title(t or "")).lower()
    s = _UNWRAP_LEVEL.sub(r" \1 ", s)
    s = _REQ_ID.sub(" ", s)
    if company and not is_bad_company(company):
        co_low = unicodedata.normalize("NFKC", company).strip().lower()
        if len(co_low) >= 3:
            s = re.sub(r"\s*(?:[-–—|]|\bat\b)\s*" + re.escape(co_low) + r"\s*$", "", s)
    # Remove parenthetical blocks only when they are pure location/remote/noise tags (preserve team names like '(MyPassion)').
    def _drop_noise_paren(m):
        inner = m.group(1).strip()
        return " " if _NOISE_TAG.match(inner) else " " + inner + " "
    s = re.sub(r"[\(\[]([^\)\]]{1,60})[\)\]]", _drop_noise_paren, s)
    s = _LEADING_NOISE.sub("", s)
    s = _TRAILING_DATE.sub("", s)
    s = _TRAILING_NOISE.sub("", s)
    s = re.sub(r"\bsr\.?\b|\bsnr\.?\b", "senior", s)
    s = re.sub(r"\bjr\.?\b", "junior", s)
    s = re.sub(r"\bui\s*/\s*ux\b|\bui\s+ux\b|\bux\s+ui\b|\bux\s*/\s*ui\b", "ux/ui", s)
    s = re.sub(r"[^a-z0-9/ ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


_GENERIC_PATHS = {"", "/", "/authenticate", "/login", "/signin", "/careers", "/career", "/jobs", "/job",
                  "/apply", "/openings", "/positions", "/vacancies", "/search", "/en", "/de"}
_JOB_QKEYS = ("gh_jid", "jid", "jobid", "job_id", "ashby_jid", "id", "posting", "req")


def canonical_job_url(url):
    """Canonical URL for exact-posting deduplication, or None for generic/login/homepage URLs."""
    from urllib.parse import parse_qsl, urlparse
    if not url:
        return None
    try:
        p = urlparse(url.strip())
    except ValueError:
        return None
    if p.scheme not in ("http", "https") or not p.netloc:
        return None
    host = p.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    if host == "boards.greenhouse.io":
        host = "job-boards.greenhouse.io"
    elif host == "boards.eu.greenhouse.io":
        host = "job-boards.eu.greenhouse.io"
    elif host == "careers.smartrecruiters.com":
        host = "jobs.smartrecruiters.com"
    path = re.sub(r"/{2,}", "/", p.path).rstrip("/").lower()
    path = re.sub(r"/(?:apply|application)$", "", path)
    if path in _GENERIC_PATHS or host.startswith("account."):
        return None
    qkeep = [(k.lower(), v) for k, v in parse_qsl(p.query) if k.lower() in _JOB_QKEYS and v]
    if qkeep:
        qs = "&".join(f"{k}={v}" for k, v in sorted(qkeep))
        return f"{host}{path}?{qs}"
    return f"{host}{path}"


def job_key(company, title):
    return f"{norm_company(company)}|{norm_title(title)}"


def job_id(company, title):
    return hashlib.sha1(job_key(company, title).encode()).hexdigest()[:12]


def make_job(*, title, company, url, source, kind, locations=None, remote=None, workplace=None,
             posted=None, description="", emp=None, salary=None, apply_url=None, extra_geo=None,
             seniority_hint=None, board=None):
    """kind: 'ats' (company's own board), 'board' (aggregator/job board), 'search' (search engine)."""
    return {
        "title": clean_title(title),
        "company": (company or "").strip() or "Unknown",
        "url": url,
        "apply_url": apply_url,
        "source": source,
        "kind": kind,
        "board": board,
        "locations": [l for l in (locations or []) if l],
        "remote_flag": remote,
        "workplace_hint": workplace,
        "posted": parse_date(posted),
        "description": description or "",
        "emp_hint": emp or [],
        "salary": salary,
        "geo_hint": extra_geo or [],
        "seniority_hint": seniority_hint,
    }


# ---------- company website domains (for logos) ----------
_NOT_COMPANY = ("greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "recruitee.com", "personio.de", "personio.com", "smartrecruiters.com",
                "bamboohr.com", "teamtailor.com", "breezy.hr", "pinpointhq.com", "myworkdayjobs.com", "workday.com", "rippling.com", "jazz.co",
                "applytojob.com", "join.com", "linkedin.com", "indeed.com", "glassdoor.com", "google.com", "facebook.com", "twitter.com", "x.com",
                "instagram.com", "youtube.com", "github.com", "medium.com", "tiktok.com", "apple.com", "onetrust.com", "cookiebot.com",
                "remotive.com", "remoteok.com", "himalayas.app", "arbeitnow.com", "arbeitnow.nl", "jobicy.com", "weworkremotely.com", "workingnomads.com",
                "uxjobs.io", "hardproblems.com", "dribbble.com", "4dayweek.io", "remoterocketship.com", "getro.com", "ycombinator.com", "workatastartup.com",
                "welcometothejungle.com", "climatebase.org", "jobspresso.co", "euremotejobs.com", "berlinstartupjobs.com", "authenticjobs.com",
                "realworkfromanywhere.com", "hiring.cafe", "relomote.com", "stillhiring.today", "probablygood.org", "climatetechlist.com",
                "github.io", "githubusercontent.com", "gstatic.com", "googleapis.com", "cloudfront.net", "amazonaws.com", "w3.org", "schema.org",
                "gem.com", "dover.com", "notion.site", "typeform.com", "hubspot.com", "wix.com", "squarespace.com", "webflow.io", "framer.website",
                "builtin.com", "wellfound.com", "europa.eu", "oraclecloud.com", "careers-page.com", "weloveproduct.co", "eightfold.ai",
                "icims.com", "zohorecruit.com", "zohorecruit.eu", "csod.com", "talent-soft.com", "jobvite.com", "paylocity.com", "jobs.ch",
                "escapethecity.org", "arbeitsagentur.de", "traffit.com", "catsone.com", "gupy.io", "ixdf.org", "successfactors.com",
                "successfactors.eu", "manatal.com", "jobgether.com", "taleo.net", "dayforcehcm.com", "ultipro.com", "adp.com", "homerun.co",
                "factorialhr.com", "factorialhr.de", "factorialhr.es", "jobylon.com", "recruiterflow.com", "flexjobs.com", "dailyremote.com",
                "berfigyelo.hu", "nofluffjobs.com", "justjoin.it", "profession.hu", "anywhereroles.com", "productjobsanywhere.com", "impactpool.org")
_SUBS = re.compile(r"^(?:www\d?|careers?|jobs?|job|apply|talent|work|join|recruiting|karriere|hiring|team|about|en|de|hu)\.")


def registrable(host):
    host = (host or "").lower().split(":")[0].strip(".")
    parts = host.split(".")
    if len(parts) >= 3 and parts[-2] in ("co", "com", "org", "net", "ac", "gov", "edu") and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def company_domain(url):
    """Company website domain from a URL, or None if the URL is on a job board, ATS or social site."""
    from urllib.parse import urlparse
    try:
        host = urlparse(url if "//" in (url or "") else "https://" + (url or "")).netloc.lower()
    except ValueError:
        return None
    if not host or "." not in host:
        return None
    reg = registrable(host)
    if any(reg == d or host.endswith("." + d) or host == d for d in _NOT_COMPANY):
        return None
    return reg
