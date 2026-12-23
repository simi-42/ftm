"""Funding news and freelance gigs. Word rules only: no scoring, no AI, no API keys.

Funding: Google News searches (one per category), startup news feeds and Hungarian business feeds.
Gigs: ReliefWeb (NGO and UN consultancies), Design Gigs for Good, and EU public tenders on TED.
Every lead keeps its link, date, source and categories; the site lists them newest first.
"""
import concurrent.futures as cf
import hashlib
import html
import re
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote_plus

from . import http
from .adapters.feeds import parse_feed
from .model import TODAY, parse_date

GNEWS = "https://news.google.com/rss/search?q={q}+when:7d&hl={hl}&gl={gl}&ceid={gl}:{hl}"
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")
_AMOUNT = re.compile(r"([€$£]\s?\d+(?:[.,]\d+)?\s?(?:bn|billion|m|mn|million|k)?\b|\d+(?:[.,]\d+)?\s?(?:million|billion|millió|milliárd)\s?(?:euros?|eur|dollars?|usd|forint|ft|huf)?|\d+(?:[.,]\d+)?\s?(?:m|mn|bn)\s?(?:€|eur|euros?|\$|usd|£))", re.I)
_FUND = re.compile(r"\b(?:closes?|raises?|launch(?:es)?|announces?)\b.{0,60}\b(?:fund|fund [ivx]+|vehicle)\b(?!ing)|\bfirst close\b|\bfinal close\b|\b(?:investor|vc|venture capital|venture firm|fund manager|asset manager)\b.{0,80}\b(?:raises?|closes?|launch(?:es)?)\b|\bto (?:back|invest in)\b.{0,40}\b(?:startups|companies|founders)\b", re.I)
_HU = re.compile(r"\b(hungar\w*|budapest|magyar\w*)\b", re.I)


def _clean(s):
    return _WS.sub(" ", html.unescape(_TAG.sub(" ", html.unescape(s or "")))).strip()


def _iso(v):
    d = parse_date(v) if v else None
    return d if d and d <= TODAY else (TODAY if d else None)


def _lid(*parts):
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:12]


def _norm_title(t):
    return re.sub(r"[^a-z0-9áéíóöőúüű]+", " ", (t or "").lower()).strip()[:70]


class Rules:
    def __init__(self, filters, cfg, companies, funders):
        self.cfg = cfg
        self.cats = {c: [re.compile(r"(?<![a-z0-9])" + re.escape(w.lower())) for w in ws] for c, ws in cfg["categories"].items()}
        fw = cfg["funding_words"]
        self.verbs, self.money = re.compile(fw["verbs"], re.I), re.compile(fw["money"], re.I)
        self.phrases, self.hu_words = re.compile(fw["phrases"], re.I), re.compile(fw["hungarian"], re.I)
        b = cfg["block"]
        self.block = [w.lower() for w in b["words"]] + [c.lower() for c in filters.get("exclude_companies", [])]
        self.hu_keeps = {w.lower() for w in b.get("hungary_keeps", [])}
        self.design = re.compile(cfg["gigs"]["design_words"], re.I)
        self.known = self._names([c["name"] for c in companies])
        self.funders = self._names(funders)

    @staticmethod
    def _names(names):
        out = []
        for n in names:
            short = re.split(r"\s*[(+·/]|\s+-\s+", n or "")[0].strip()
            if len(short) >= 4:
                out.append((n, re.compile(r"(?<![\w])" + re.escape(short) + r"(?![\w])", re.I)))
        return out

    def categories(self, text):
        low = text.lower()
        return [c for c, ws in self.cats.items() if any(p.search(low) for p in ws)]

    def is_funding(self, title):
        return bool((self.verbs.search(title) and self.money.search(title)) or self.phrases.search(title) or self.hu_words.search(title))

    def blocked(self, text, hungary):
        low = text.lower()
        for w in self.block:
            if re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", low):
                if hungary and w in self.hu_keeps:
                    continue
                return w
        return None

    def match(self, pats, text):
        return [n for n, p in pats if p.search(text)][:3]


def _company(title):
    """'Berlin-based circular startup Foo Bar raises €3M' -> 'Foo Bar'. Empty when unclear."""
    m = re.match(r"^(.{2,90}?)\s+(?:raises?|raised|secures?|secured|lands|bags|nabs|closes|receives|picks up|attracts|gets)\b", title, re.I)
    if not m:
        return ""
    head = m.group(1).split(":")[-1]
    words = [w for w in head.replace("’s", "").replace("'s", "").split() if not w.lower().endswith("-based")]
    tail = []
    for w in reversed(words):
        if w[:1].isupper() or w[:1].isdigit() or w in ("&", "de", "von", "of"):
            tail.insert(0, w)
        else:
            break
    name = " ".join(tail).strip(" ,:;'\"")
    return name if 1 < len(name) <= 40 and not re.search(r"\b(startup|company|firm|platform)\b", name, re.I) else ""


# ---------- funding ----------

def _gnews_items(entry, lang):
    hl, gl = ("hu", "HU") if lang == "hu" else ("en-GB", "GB")
    url = GNEWS.format(q=quote_plus(entry["q"]), hl=hl, gl=gl)
    out = []
    for it in parse_feed(http.get_text(url, accept="application/rss+xml, application/xml")):
        title = _clean(it["title"])
        src = ""
        m = re.match(r"^(.*)\s+-\s+([^-]{2,60})$", title)
        if m:
            title, src = m.group(1).strip(), m.group(2).strip()
        out.append({"title": title, "url": it["link"], "date": it["date"], "snip": "", "via": f"Google News{': ' + src if src else ''}",
                    "cat": entry.get("cat") or "", "needs_category": lang != "hu", "hungary_feed": lang == "hu"})
    return out


def _feed_items(feed):
    out = []
    for it in parse_feed(http.get_text(feed["url"], accept="application/rss+xml, application/xml")):
        out.append({"title": _clean(it["title"]), "url": it["link"], "date": it["date"], "snip": _clean(it["description"])[:400],
                    "via": feed["name"], "cat": "", "needs_category": feed.get("needs_category", True), "hungary_feed": feed.get("hungary", False)})
    return out


def funding(rules, log):
    cfg = rules.cfg
    jobs = [("gnews", e, "en") for e in cfg["google_news"]["en"]] + [("gnews", e, "hu") for e in cfg["google_news"]["hu"]] \
        + [("feed", f, None) for f in cfg["feeds"]]
    raw, health = [], {}

    def one(job):
        kind, e, lang = job
        name = f"Google News ({lang}): {e.get('cat') or e['q'][:40]}" if kind == "gnews" else e["name"]
        try:
            return name, (_gnews_items(e, lang) if kind == "gnews" else _feed_items(e)), None
        except Exception as ex:
            return name, [], f"{type(ex).__name__}: {str(ex)[:120]}"

    with cf.ThreadPoolExecutor(8) as ex:
        for name, items, err in ex.map(one, jobs):
            health[name] = {"ok": err is None, "count": len(items), "error": err}
            raw += items

    floor = (date.fromisoformat(TODAY) - timedelta(days=cfg["keep_days"]["funding"])).isoformat()
    out = []
    for r in raw:
        title, text = r["title"], r["title"] + " " + r["snip"]
        if not title or not rules.is_funding(title):
            continue
        hungary = bool(_HU.search(text)) or r["hungary_feed"]
        cats = rules.categories(text)
        if r["needs_category"] and not cats:
            continue
        if r["hungary_feed"] and not cats and not re.search(r"start-?up", text, re.I):
            continue   # general Hungarian business news: keep startups and sustainability only
        if rules.blocked(text, hungary):
            continue
        d = _iso(r["date"])
        if d and d < floor:
            continue
        am = _AMOUNT.search(title)
        out.append({"id": _lid("f", _norm_title(title)), "type": "funding", "title": title, "url": r["url"], "date": d or TODAY,
                    "via": r["via"], "cats": cats, "co": _company(title), "amount": am.group(0).strip() if am else "",
                    "fund": bool(_FUND.search(title)), "hu": hungary, "known": rules.match(rules.known, text), "funders": rules.match(rules.funders, text),
                    "snip": r["snip"][:280]})
    log(f"leads: funding {len(out)} of {len(raw)} news items kept")
    return out, health


# ---------- gigs ----------

def _place(text):
    """yes / maybe / no for 'can you do it from Hungary', from the words the post uses."""
    low = text.lower()
    remote = re.search(r"\bremote\b|home[- ]based|work from home|anywhere", low)
    wide = re.search(r"worldwide|global|anywhere|europe|\beu\b|emea|\bcet\b|hungary|budapest|any location|international", low)
    if re.search(r"hungary|budapest", low):
        return "yes"
    if re.search(r"\bhybrid\b|on[- ]?site|in[- ]office", low):
        return "no"
    if remote and wide:
        return "yes"
    if remote:
        return "maybe"
    return "no" if re.search(r"based in|must be located|only .{0,20}based", low) else "maybe"


def _emp(text):
    low = text.lower()
    if re.search(r"freelanc|consultan|contract|project-based|short-term|\bpt\b|part[- ]time|\bgig\b", low):
        return "freelance" if re.search(r"freelanc|project|gig", low) else ("part-time" if re.search(r"part[- ]time|\bpt\b", low) else "contract")
    if re.search(r"\bft\b|full[- ]time|permanent|regular", low):
        return "full-time"
    return ""


def reliefweb(rules, url):
    out = []
    for it in parse_feed(http.get_text(url, accept="application/rss+xml, application/xml")):
        title, desc = _clean(it["title"]), _clean(it["description"])
        if not rules.design.search(title):
            continue
        org = re.search(r"Organization:\s*(.+?)\s+(?:Closing date|Country|Countries|$)", desc)
        close = re.search(r"Closing date:\s*(\d{1,2} \w{3} \d{4})", desc)
        country = re.search(r"Countr(?:y|ies):\s*(.+?)\s+Organization", desc)
        deadline = None
        if close:
            try:
                deadline = datetime.strptime(close.group(1), "%d %b %Y").date().isoformat()
            except ValueError:
                pass
        out.append({"title": title, "org": org.group(1).strip() if org else "", "url": it["link"], "date": _iso(it["date"]),
                    "deadline": deadline, "where": country.group(1).strip() if country else "", "text": desc, "via": "ReliefWeb"})
    return out


def design_gigs(rules, url):
    page = http.get_text(url, accept="text/html")
    out = []
    base = url.rstrip("/")
    for row in re.split(r'role="row"', page)[1:]:
        rid = re.search(r'data-rowid="([^"]+)"', row)
        if not rid:
            continue
        segs = [s for s in (html.unescape(x).strip() for x in re.split(r"<[^>]+>", row[:6000])) if s]
        i = next((k for k, x in enumerate(segs[:6]) if _GG_DATE.match(x)), None)
        if i is None or len(segs) < i + 3:
            continue
        posted, title, snip = segs[i], segs[i + 1], segs[i + 2]
        if title.lower().startswith("re:") or "guidelines" in title.lower() or not rules.design.search(title + " " + snip):
            continue
        title = re.sub(r"^\[DGFG\]\s*", "", title)
        tags = re.match(r"^\[([^\]]+)\]\s*(.*)$", title)   # "[FT, Remote, India] Product Designer"
        where, text = "", title + " " + snip
        if tags:
            bits = [b.strip() for b in re.split(r",", tags.group(1))]
            where = bits[-1] if len(bits) > 1 and not re.search(r"remote|hybrid|site|ft|pt|freelance|contract|volunteer|internship", bits[-1], re.I) else ""
            title = tags.group(2) or title
            text = tags.group(1).replace("FT", "full-time").replace("PT", "part-time") + " " + title + " " + snip
        out.append({"title": title, "org": "", "url": f"{base}/c/{rid.group(1)}", "date": _gg_date(posted),
                    "deadline": None, "where": where, "text": text, "via": "Design Gigs for Good"})
    return out


_GG_DATE = re.compile(r"^(\d{1,2}/\d{1,2}/\d{2}|[A-Z][a-z]{2} \d{1,2}|\d{1,2}:\d{2}\s?[AP]M)$")


def _gg_date(s):
    """Google Groups shows 'Dec 16' this year, '5/8/25' for older posts."""
    today = date.fromisoformat(TODAY)
    for fmt in ("%b %d", "%m/%d/%y"):
        try:
            d = datetime.strptime(s, fmt).date()
            if fmt == "%b %d":
                d = d.replace(year=today.year)
                if d > today:
                    d = d.replace(year=today.year - 1)
            return d.isoformat()
        except ValueError:
            continue
    return TODAY   # 'today' posts show a time instead


_WEB = re.compile(r"web\s?site|webseite|internetseite|internetauftritt|web\s?portal|webportal|honlap|weboldal|website|ux|user experience|benutzer|design system|redesign|relaunch|grafik|graphic|arculat|corporate design|webdesign", re.I)


def ted(cfg):
    since = (date.fromisoformat(TODAY) - timedelta(days=cfg["days"])).strftime("%Y%m%d")
    q = (f"classification-cpv IN ({' '.join(cfg['cpv'])}) AND buyer-country IN ({' '.join(cfg['countries'])}) "
         f"AND notice-type IN (cn-standard cn-social cn-desg pin-cfc-standard pin-cfc-social) AND publication-date>={since}")
    body = {"query": q, "fields": ["notice-title", "buyer-name", "publication-date", "deadline-receipt-tender-date-lot", "buyer-country", "classification-cpv"],
            "limit": 100, "page": 1}
    data = http.get_json("https://api.ted.europa.eu/v3/notices/search", method="POST", data=body, timeout=40)
    want = set(cfg["cpv"])
    out = []
    for n in data.get("notices", []):
        if not want & set(n.get("classification-cpv") or []):
            continue   # the API also matches sub-codes: keep only the exact design codes
        t = n.get("notice-title") or {}
        title = t.get("eng") or next(iter(t.values()), "")
        parts = [p.strip() for p in re.split(r"\s+–\s+", title, maxsplit=2)]
        subject, name = (parts[1], parts[2]) if len(parts) == 3 else ("", title)
        if not (re.search(r"site design|graphic design|web page", subject, re.I) or _WEB.search(name)):
            continue
        buyer = n.get("buyer-name") or {}
        buyer = (buyer.get("eng") or next(iter(buyer.values()), [""]))
        dl = n.get("deadline-receipt-tender-date-lot") or []
        cc = (n.get("buyer-country") or [""])[0]
        out.append({"title": _clean(title), "org": _clean(buyer[0] if isinstance(buyer, list) else buyer), "url": f"https://ted.europa.eu/en/notice/-/detail/{n['publication-number']}",
                    "date": (n.get("publication-date") or "")[:10] or TODAY, "deadline": (dl[0] if dl else "")[:10] or None,
                    "where": cc, "text": "", "via": "EU tenders (TED)", "tender": True})
    return out


def gigs(rules, log):
    g = rules.cfg["gigs"]
    tasks = {"ReliefWeb": lambda: reliefweb(rules, g["reliefweb"]),
             "Design Gigs for Good": lambda: design_gigs(rules, g["design_gigs_for_good"]),
             "EU tenders (TED)": lambda: ted(g["ted"])}
    raw, health = [], {}
    with cf.ThreadPoolExecutor(3) as ex:
        futs = {ex.submit(fn): name for name, fn in tasks.items()}
        for f in cf.as_completed(futs):
            name = futs[f]
            try:
                items = f.result()
                health[name] = {"ok": True, "count": len(items), "error": None}
                raw += items
            except Exception as e:
                health[name] = {"ok": False, "count": 0, "error": f"{type(e).__name__}: {str(e)[:120]}"}
    floor = (date.fromisoformat(TODAY) - timedelta(days=rules.cfg["keep_days"]["gig"])).isoformat()
    out = []
    for r in raw:
        if r.get("deadline") and r["deadline"] < TODAY:
            continue
        if r.get("date") and r["date"] < floor:
            continue
        text = " ".join([r["title"], r.get("where", ""), r.get("text", "")])
        hu = "yes" if r.get("tender") and r.get("where") == "HUN" else ("maybe" if r.get("tender") else _place(text))
        out.append({"id": _lid("g", r["url"]), "type": "gig", "title": r["title"], "org": r.get("org", ""), "url": r["url"],
                    "date": r.get("date") or TODAY, "deadline": r.get("deadline"), "where": r.get("where", ""), "via": r["via"],
                    "emp": "tender" if r.get("tender") else _emp(text), "hu": hu, "cats": rules.categories(text),
                    "snip": _clean(r.get("text", ""))[:280]})
    counts = ", ".join("%s %d" % (k, v["count"]) for k, v in health.items())
    log(f"leads: gigs {len(out)} kept ({counts})")
    return out, health


# ---------- together ----------

def check_dates(items, limit=80, log=print):
    """Replace each story's feed date with the article's own publish date (Google News re-lists old stories with
    a new date). Also swaps Google News links for the publisher's URL. Returns (checked, found older)."""
    from . import dates
    todo = items[:limit]

    def one(x):
        try:
            return x, dates.check(x["url"], x["title"], x.get("date"))
        except Exception:
            return x, None

    older = 0
    with cf.ThreadPoolExecutor(3) as ex:   # Google News refuses many link lookups at once
        for x, res in ex.map(one, todo):
            if not res:
                continue
            url, d, how = res
            if how == "unresolved":
                continue
            if d and x.get("date") and d < x["date"]:
                older += 1
            x.update(url=url, feed_date=x.get("date"), date=d or x.get("date"), dated=how)
    if todo:
        log(f"leads: checked dates of {len(todo)} stories, {older} were older than the feed said")
    return len(todo), older


def collect(filters, cfg, companies, prev, funders=(), log=print):
    rules = Rules(filters, cfg, companies, funders)
    f, fh = funding(rules, log)
    g, gh = gigs(rules, log)
    fresh = {x["id"]: x for x in f + g}
    seen_titles = {_norm_title(x["title"]) for x in fresh.values()}
    keep = cfg["keep_days"]
    # Carry over earlier leads (feeds only show the latest items) until they age out or pass their deadline.
    for x in prev:
        if x["id"] in fresh:
            fresh[x["id"]]["first"] = x.get("first") or x.get("date")
            if x.get("dated"):   # date already checked on an earlier run
                fresh[x["id"]].update({k: x[k] for k in ("url", "date", "dated", "feed_date") if k in x})
            continue
        limit = (date.fromisoformat(TODAY) - timedelta(days=keep.get(x.get("type"), 60))).isoformat()
        if (x.get("deadline") and x["deadline"] < TODAY) or (x.get("first") or x.get("date") or TODAY) < limit:
            continue
        if _norm_title(x["title"]) in seen_titles:
            continue
        fresh[x["id"]] = x
    items = list(fresh.values())
    for x in items:
        x.setdefault("first", TODAY)
    checked, old = check_dates([x for x in items if x["type"] == "funding" and not x.get("dated")], log=log)
    limit = (date.fromisoformat(TODAY) - timedelta(days=keep.get("funding", 60))).isoformat()
    items = [x for x in items if not (x["type"] == "funding" and (x.get("date") or TODAY) < limit)]
    # The same round reported by several outlets: keep the first copy per company and amount.
    items.sort(key=lambda x: (x.get("first") or "", x.get("date") or ""))
    seen, out = set(), []
    for x in items:
        k = (x["type"], (x.get("co") or "").lower(), (x.get("amount") or "").lower().replace(" ", "")) if x.get("co") and x.get("amount") else None
        if k and k in seen:
            continue
        if k:
            seen.add(k)
        out.append(x)
    out.sort(key=lambda x: x.get("date") or "", reverse=True)
    stats = {"funding": sum(1 for x in out if x["type"] == "funding"), "gigs": sum(1 for x in out if x["type"] == "gig"),
             "dates_checked": checked, "old_stories_dropped": old,
             "sources": dict(fh, **gh)}
    return out, stats
