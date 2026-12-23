"""Real publish dates for news links. Google News gives its own date, which can be years newer than the
article (it re-lists old stories), so every story is checked against the article page itself."""
import json
import time
import re
import urllib.parse
from datetime import date

from . import http

_GN = re.compile(r"^https://news\.google\.com/(?:rss/)?articles/([^?/#]+)")
_DATE_PATTERNS = [re.compile(p, re.I | re.S) for p in (
    r'<meta[^>]+(?:property|name|itemprop)=["\'](?:article:published_time|og:published_time|datePublished|pubdate|publishdate|'
    r'date|dc\.date|dc\.date\.issued|sailthru\.date|parsely-pub-date)["\'][^>]+content=["\']([^"\']{8,40})',
    r'<meta[^>]+content=["\']([^"\']{8,40})["\'][^>]+(?:property|name|itemprop)=["\'](?:article:published_time|og:published_time|datePublished)["\']',
    r'"datePublished"\s*:\s*"([^"]{8,40})"',
    r'<time[^>]+datetime=["\']([^"\']{8,40})',
)]
_ISO = re.compile(r"(20\d\d)-(\d\d)-(\d\d)")
_URL_DATE = re.compile(r"/(20\d\d)[/-](\d\d)(?:[/-](\d\d))?/")
_YEAR = re.compile(r"\b(20[12]\d)\b")


def resolve_google(url):
    """The publisher's URL behind a Google News link, or None."""
    m = _GN.match(url or "")
    if not m:
        return None
    aid = m.group(1)
    page = http.get_text(f"https://news.google.com/rss/articles/{aid}", accept="text/html", timeout=15, retries=0)
    sg = re.search(r'data-n-a-sg="([^"]+)"', page)
    ts = re.search(r'data-n-a-ts="([^"]+)"', page)
    if not (sg and ts):
        return None
    inner = json.dumps(["garturlreq", [["X", "X", ["X", "X"], None, None, 1, 1, "US:en", None, 1, None, None, None, None, None, 0, 1],
                                       "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0], aid, int(ts.group(1)), sg.group(1)])
    body = "f.req=" + urllib.parse.quote(json.dumps([[["Fbv4je", inner, None, "generic"]]]))
    text = http.fetch("https://news.google.com/_/DotsSplashUi/data/batchexecute", method="POST", data=body.encode(),
                      headers={"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"}, timeout=15, retries=0)[1]
    u = re.search(r'garturlres\\",\\"(https?://[^\\"]+)', text)
    return u.group(1) if u else None


def _valid(d):
    try:
        return date(2000, 1, 1) <= date.fromisoformat(d) <= date.today()
    except ValueError:
        return False


def page_date(page, url=""):
    """The article's publish date: its published-time tag first (meta, then JSON-LD, then <time>), in that order;
    a full date in its address only when the page has none. A month-only address date (/2024/06/) is used
    only to catch a page date that is clearly wrong (more than a month off)."""
    page = page[:400000]
    d = None
    # Pages often list other stories with their own <time>: read <time> only from the headline onwards.
    h1 = page.lower().find("<h1")
    for i, p in enumerate(_DATE_PATTERNS):
        if i == len(_DATE_PATTERNS) - 1 and h1 > 0:
            p = re.compile(p.pattern, re.I | re.S)
            tail = page[h1:]
            m = p.search(tail)
            vals = [m.group(1)] if m else []
        else:
            vals = p.findall(page)
        for v in vals:
            m = _ISO.search(v)
            if m and _valid(m.group(0)):
                d = m.group(0)
                break
        if d:
            break
    m = _URL_DATE.search(url or "")
    if m:
        y, mo, day = m.group(1), m.group(2), m.group(3)
        if day and _valid(f"{y}-{mo}-{day}"):
            return d if d and d[:7] == f"{y}-{mo}" else f"{y}-{mo}-{day}"
        if d and abs((date.fromisoformat(d) - date.fromisoformat(f"{y}-{mo}-15")).days) > 45:
            return f"{y}-{mo}-15"
        if not d and _valid(f"{y}-{mo}-15"):
            return f"{y}-{mo}"   # month only: the caller keeps its own date when it falls in this month
    return d


def check(url, title, feed_date):
    """(article URL, real date, how) for a news story. how: 'page' (read from the article), 'title' (a year
    in the headline is older than the feed date), or 'feed' (nothing better found)."""
    real = url
    if _GN.match(url or ""):
        for attempt in range(2):
            try:
                real = resolve_google(url) or url
            except Exception:
                pass
            if real != url:
                break
            time.sleep(3)
        if real == url:
            return url, feed_date, "unresolved"   # Google refused this time: try again on the next run
    d, how = None, "feed"
    if "news.google.com" not in real:
        try:
            page = http.get_text(real, accept="text/html", timeout=15, retries=0)
            d = page_date(page, real)
        except Exception:
            d = page_date("", real)
        if d:
            how = "page"
    if not d:
        years = [int(y) for y in _YEAR.findall(title or "")]
        if years and feed_date and min(years) < int(feed_date[:4]):
            d, how = f"{min(years)}-01-01", "title"
    if d and len(d) == 7:   # only the month is known (from the address)
        d = feed_date if feed_date and feed_date[:7] == d else d + "-15"
    if not d or (feed_date and d > feed_date):
        d, how = feed_date, "feed" if how != "page" else "page"
    return real, d, how
