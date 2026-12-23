"""VC portfolios: read each fund's portfolio page, keep the companies based in Europe, and look up their latest
funding round. No AI: links on the portfolio page, the company's own homepage and Google News headlines.

State lives in data/portfolio.json:
  funds:     {fund name: {"checked", "url", "found", "status"}}         read again every 30 days
  companies: {domain: {"name", "site", "backers", "eu", "country", "about", "checked"}}   homepage read every 120 days
  rounds:    {company name: {"checked", "t", "u", "d", "round", "amount"}}   news looked up every 60 days
"""
import concurrent.futures as cf
import html
import re
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import date

from . import http
from .model import TODAY, company_domain, norm_company

EU_CC = set("HU PL CZ SK RO BG HR SI RS EE LV LT UA BA ME MK AL MD DE AT CH LI NL BE LU SE DK NO FI IS FR GB UK IE ES PT IT GR MT CY".split())
TLD_CC = {"hu": "HU", "de": "DE", "at": "AT", "ch": "CH", "nl": "NL", "be": "BE", "fr": "FR", "uk": "GB", "ie": "IE", "se": "SE",
          "dk": "DK", "no": "NO", "fi": "FI", "pl": "PL", "cz": "CZ", "sk": "SK", "ro": "RO", "es": "ES", "pt": "PT", "it": "IT",
          "ee": "EE", "lv": "LV", "lt": "LT", "hr": "HR", "si": "SI", "gr": "GR", "lu": "LU", "is": "IS", "bg": "BG", "eu": "EU"}
REGION_OF = {"HU": "Hungary", "EU": "Europe",
             **{c: "CEE & Baltics" for c in "PL CZ SK RO BG HR SI RS EE LV LT UA BA ME MK AL MD".split()},
             **{c: "DACH" for c in "DE AT CH LI".split()}, **{c: "Benelux" for c in "NL BE LU".split()},
             **{c: "Nordics" for c in "SE DK NO FI IS".split()}, "FR": "France", **{c: "UK & Ireland" for c in "GB UK IE".split()},
             **{c: "Southern Europe" for c in "ES PT IT GR MT CY".split()}}
# Places named on a homepage (footer address, "based in…"). Counted to tell European companies from others.
_EU_PLACES = {
    "GB": r"london|manchester|edinburgh|glasgow|bristol|cambridge, uk|oxford|united kingdom|\bu\.?k\.?\b|england|scotland|wales",
    "IE": r"dublin|ireland", "DE": r"berlin|munich|münchen|hamburg|cologne|köln|frankfurt|stuttgart|germany|deutschland|gmbh",
    "AT": r"vienna|wien|austria|österreich", "CH": r"zurich|zürich|geneva|lausanne|basel|switzerland|schweiz",
    "NL": r"amsterdam|rotterdam|utrecht|eindhoven|delft|netherlands|\bb\.v\.", "BE": r"brussels|antwerp|ghent|leuven|belgium",
    "LU": r"luxembourg", "FR": r"paris|lyon|marseille|toulouse|france|\bsas\b", "ES": r"madrid|barcelona|valencia|spain|españa",
    "PT": r"lisbon|lisboa|porto|portugal", "IT": r"milan|milano|rome|roma|turin|torino|italy|italia|s\.r\.l",
    "SE": r"stockholm|gothenburg|göteborg|malmö|sweden|sverige", "DK": r"copenhagen|københavn|aarhus|denmark|\baps\b",
    "NO": r"oslo|bergen|trondheim|norway|norge", "FI": r"helsinki|espoo|finland|\boy\b", "IS": r"reykjavik|iceland",
    "PL": r"warsaw|kraków|krakow|wrocław|poland|polska", "CZ": r"prague|praha|brno|czech", "HU": r"budapest|hungary|magyarország",
    "EE": r"tallinn|estonia", "LT": r"vilnius|lithuania", "LV": r"riga|latvia", "RO": r"bucharest|cluj|romania",
    "GR": r"athens|greece", "SK": r"bratislava|slovakia", "SI": r"ljubljana|slovenia", "HR": r"zagreb|croatia", "BG": r"sofia|bulgaria",
}
_OTHER = (r"san francisco|new york|boston|los angeles|seattle|austin|chicago|denver|california|texas|massachusetts|colorado|"
          r"united states|\busa\b|toronto|vancouver|montreal|canada|sydney|melbourne|australia|singapore|bangalore|bengaluru|"
          r"mumbai|india|tel aviv|israel|são paulo|brazil|\binc\.|\b[A-Z]{2} \d{5}\b")
_EU_RE = {cc: re.compile(r"(?<![\w.])(?:%s)(?!\w)" % p, re.I) for cc, p in _EU_PLACES.items()}
_OTHER_RE = re.compile(r"(?<![\w.])(?:%s)(?!\w)" % _OTHER, re.I)
_LEGAL = re.compile(r"[,\s]+(?:gmbh|ltd|limited|inc|llc|b\.?v\.?|ab|oy|as|aps|sas|sa|srl|s\.r\.l\.|ag|plc)\.?$", re.I)

# Domains on a portfolio page that are not portfolio companies.
_SKIP = re.compile(
    r"linkedin|twitter|x\.com|facebook|instagram|youtube|youtu\.be|medium\.com|google|apple\.com|substack|crunchbase|notion|"
    r"typeform|vimeo|github|spotify|wikipedia|calendly|hubspot|mailchimp|cookie|wix|squarespace|webflow|framer|tiktok|bit\.ly|"
    r"lnkd|eepurl|gstatic|cloudflare|jsdelivr|unpkg|fonts|schema\.org|w3\.org|bsky|threads|airtable|gov\.|europa\.eu|"
    r"techcrunch|bloomberg|reuters|ft\.com|forbes|wsj|nytimes|theguardian|bbc|cnbc|sifted|tech\.eu|eu-startups|businessinsider|"
    r"getro|workable|greenhouse|lever\.co|ashbyhq|teamtailor|personio|recruitee|wellfound|angel\.co|dealroom|pitchbook|"
    r"jquery|bootstrap|wp\.com|wordpress|gravatar|vercel|netlify|amazonaws|azure|microsoft|sentry|segment|hotjar|intercom|"
    r"zendesk|stripe|paypal|shopify|cdn|static|assets|images|media\.|player|podcasts|soundcloud|eventbrite|zoom\.us|"
    r"privacy|consent|onetrust|usercentrics|termly|iubenda|addtoany|sharethis|disqus|gmpg|ogp\.me|feedburner|rss|"
    r"\bw\.org|yoast|website-files|webflow\.io|hs-sites|typekit|maps\.|openstreetmap|mapbox|unsplash|pexels|giphy|imgix|cloudinary|prismic|contentful|sanity|storyblok|datocms|ghost\.io",
    re.I)
_URL = re.compile(r"""https?:(?://|\\/\\/)[^"'\s<>\\)]+""", re.I)
_FILE = re.compile(r"\.(?:png|jpe?g|gif|svg|webp|ico|css|js|json|xml|pdf|mp4|woff2?)(?:$|\?)", re.I)
_TAGS = re.compile(r"<script.*?</script>|<style.*?</style>|<[^>]+>", re.I | re.S)
_META = [re.compile(p, re.I | re.S) for p in (
    r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']{20,500})',
    r'<meta[^>]+content=["\']([^"\']{20,500})["\'][^>]+property=["\']og:description',
    r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']{20,500})',
    r'<meta[^>]+content=["\']([^"\']{20,500})["\'][^>]+name=["\']description',
)]
_SITE_NAME = re.compile(r'<meta[^>]+property=["\']og:site_name["\'][^>]+content=["\']([^"\']{2,60})', re.I)
_TITLE = re.compile(r"<title[^>]*>([^<]{2,120})</title>", re.I)
_JUNK = re.compile(r"cookie|javascript|access denied|just a moment|captcha|page not found|domain (?:is )?for sale|parked", re.I)

_INVESTOR = re.compile(r"capital|ventures?\b|\bvc\b|fund\b|partners\b|invest|angels?\b|associat|federation|alliance|chamber", re.I)
_INVESTOR_ABOUT = re.compile(r"venture capital|we invest in|investment (?:fund|firm)|asset manager|private equity|business angels?|"
                             r"trade association|industry association|advertising choices|online choices", re.I)
ROUND = re.compile(r"\b(pre-?seed|seed|series\s+[a-f]\b|growth (?:round|equity|funding)|bridge round|grant)", re.I)
STAGE_OF = {"pre-seed": "Early", "preseed": "Early", "seed": "Early", "grant": "Early", "series a": "Growth", "series b": "Growth",
            "series c": "Scale", "series d": "Scale", "series e": "Scale", "series f": "Scale", "growth round": "Scale",
            "growth equity": "Scale", "growth funding": "Scale", "bridge round": "Growth"}


def round_of(text):
    m = ROUND.search(text or "")
    if not m:
        return None, None
    r = re.sub(r"\s+", " ", m.group(1).lower()).replace("preseed", "pre-seed")
    return r[:1].upper() + r[1:] if not r.startswith("series") else "Series " + r.split()[-1].upper(), STAGE_OF.get(r)


_VERB = r"(?:raises?|raised|secures?|secured|lands?|landed|closes?|closed|bags?|gets?|receives?|completes?|announces?|nabs?|snags?|scores?)"


def amount_eur_m(text):
    """Rough size of a round in millions (currency ignored), or None."""
    m = re.search(r"(\d+(?:[.,]\d+)?)\s?(bn|billion|milliárd|m\b|mn|million|millió|k\b)", text or "", re.I)
    if not m:
        return None
    n = float(m.group(1).replace(",", "."))
    u = m.group(2).lower()
    return n * 1000 if u in ("bn", "billion", "milliárd") else n / 1000 if u == "k" else n


def stage_of(round_name, amount):
    """Stage from the round's name, else estimated from its size."""
    if round_name:
        return STAGE_OF.get(round_name.lower()), False
    a = amount_eur_m(amount)
    if a is None or a < 0.05:
        return None, False
    return ("Early" if a < 3 else "Growth" if a <= 30 else "Scale"), True


_LEAD = (r"(?:(?:[\w-]+-based|startup|scale-?up|company|firm|platform|[a-z]*tech|sustainable|fashion|energy|climate|green|"
         r"german|british|french|dutch|swedish|danish|finnish|norwegian|spanish|italian|portuguese|hungarian|polish|czech|"
         r"austrian|swiss|irish|estonian|lithuanian|european|uk|eu)\s+){0,4}")


_MONEY_WORD = re.compile(r"\b(?:raises?|raised|funding|round|pre-?seed|seed|series [a-f]|investment|investors?|backing|financing|capital)\b", re.I)


def raised_by(name, title):
    """True when the headline says this company raised money: the name is followed by the verb
    ("Podero raises…", "Berlin-based Podero secures…"), or "invests in <name>"."""
    n = re.escape(name.strip())
    return bool(re.search(rf"^{_LEAD}{n}(?:'s)?(?:\s*\([^)]*\))?(?:,[^,]{{1,60}},)?\s+(?:has\s+|just\s+|officially\s+)?{_VERB}\b", title, re.I)
                or re.search(rf"\binvest(?:s|ment)? in {n}\b(?![\w-])|\bbacks {n}\b(?![\w-])", title, re.I))


def _days(a):
    try:
        return (date.fromisoformat(TODAY) - date.fromisoformat(a)).days
    except (TypeError, ValueError):
        return 10 ** 6


def portfolio_domains(url, page):
    """External company domains linked from a fund's portfolio page (also links kept in the page's scripts)."""
    own = (company_domain(url) or "").split(".")[0]
    out = []
    for u in _URL.findall(page):
        u = u.replace("\\/", "/")
        if _FILE.search(u.split("#")[0]):
            continue
        d = company_domain(u)
        if d and not _SKIP.search(d) and own and own not in d and d not in out:
            out.append(d)
    return out


def homepage(domain):
    """Name, description and country of a company, read from its own homepage."""
    site = f"https://{domain}"
    page = http.get_text(site, accept="text/html", timeout=15, retries=0)[:300000]
    about = None
    for p in _META:
        m = p.search(page)
        if m:
            d = re.sub(r"\s+", " ", html.unescape(m.group(1))).strip()
            if not _JUNK.search(d):
                about = d[:300]
            break
    m = _SITE_NAME.search(page) or _TITLE.search(page)
    name = html.unescape(m.group(1)).strip() if m else ""
    name = re.split(r"\s+[|–—:·-]\s+", name)[0].strip() if name else ""
    label = domain.split(".")[0]
    name = _LEGAL.sub("", name).strip()
    if not name or len(name) > 40 or _JUNK.search(name) or norm_company(label)[:4] not in norm_company(name):
        name = label.replace("-", " ").title() if len(label) > 3 else label.upper()
    if name.isupper() and len(name) > 5:
        name = name.title()
    text = _TAGS.sub(" ", page)
    eu_n = sum(len(rx.findall(text)) for rx in _EU_RE.values())
    return {"name": name, "site": site, "about": about, "country": country_of(domain, text),
            "tld_eu": domain.rsplit(".", 1)[-1] in TLD_CC, "eu_n": eu_n, "other_n": len(_OTHER_RE.findall(text))}


def country_of(domain, text):
    """European country of a company: website ending first, then the places its homepage names.
    'other' when it names only places outside Europe, None when it names none."""
    tld = domain.rsplit(".", 1)[-1]
    if tld in TLD_CC:
        return TLD_CC[tld]
    eu = {cc: len(rx.findall(text)) for cc, rx in _EU_RE.items()}
    eu = {cc: n for cc, n in eu.items() if n}
    other = len(_OTHER_RE.findall(text))
    if eu and sum(eu.values()) >= other:
        return max(eu, key=eu.get)
    return "other" if other else None


def _news_round(name, log):
    q = urllib.parse.quote(f'"{name}" (raises OR funding OR seed OR "series a" OR "series b" OR "series c") when:2y')
    xml = http.get_text(f"https://news.google.com/rss/search?q={q}&hl=en-GB&gl=GB&ceid=GB:en", timeout=15, retries=0)
    best = None
    for it in ET.fromstring(xml).iter("item"):
        t = (it.findtext("title") or "").rsplit(" - ", 1)[0]
        if not raised_by(name, t) or not _MONEY_WORD.search(t):
            continue
        r, _ = round_of(t)
        try:
            from email.utils import parsedate_to_datetime
            d = parsedate_to_datetime(it.findtext("pubDate")).date().isoformat()
        except Exception:
            d = None
        from .leads import _AMOUNT
        am = _AMOUNT.search(t)
        amount = am.group(0).strip() if am else None
        if not r and not amount:
            continue
        stage, est = stage_of(r, amount)
        cand = {"t": t, "u": it.findtext("link"), "d": d, "round": r, "stage": stage, "est": est, "amount": amount}
        if not best or (d or "") > (best.get("d") or ""):
            best = cand
    if best:
        from . import dates
        try:
            best["u"], best["d"], best["dated"] = dates.check(best["u"], best["t"], best.get("d"))
        except Exception:
            pass
    return best


class Portfolios:
    def __init__(self, state, funders, log=print):
        # A fund counts as European when its "where" names a European place; its unplaced companies are kept.
        self.eu_funds = {f["name"] for f in funders if f.get("cc") in EU_CC or country_of("x.com", f.get("where") or "") in EU_CC}
        self.st = state
        self.st.setdefault("funds", {})
        self.st.setdefault("companies", {})
        self.st.setdefault("rounds", {})
        self.funders = funders
        self.log = log

    def read_funds(self, limit=12):
        """Read up to `limit` portfolio pages that are due (never read, or read 30+ days ago)."""
        due = [f for f in self.funders if f.get("portfolio") and f.get("type") not in ("Programme", "Community")
               and _days((self.st["funds"].get(f["name"]) or {}).get("checked")) >= 30][:limit]
        if not due:
            return 0

        def one(f):
            url = f["portfolio"]
            try:
                page = http.get_text(url, accept="text/html", timeout=20, retries=1)
            except Exception as e:
                return f, url, None, f"error {type(e).__name__}"
            doms = portfolio_domains(url, page)
            return f, url, doms, "ok" if len(doms) >= 8 else ("needs_js" if len(page) > 2000 else "unclear")

        n = 0
        with cf.ThreadPoolExecutor(8) as ex:
            for f, url, doms, status in ex.map(one, due):
                ok = status == "ok"
                self.st["funds"][f["name"]] = {"checked": TODAY, "url": url, "found": len(doms or []) if ok else 0, "status": status}
                if not ok:
                    continue
                n += 1
                for d in doms[:250]:
                    c = self.st["companies"].setdefault(d, {"backers": []})
                    if f["name"] not in c["backers"]:
                        c["backers"].append(f["name"])
        self.log(f"portfolios: read {n} of {len(due)} fund pages")
        return n

    def read_homepages(self, limit=150):
        due = [d for d, c in self.st["companies"].items() if _days(c.get("checked")) >= 120][:limit]
        if not due:
            return 0

        def one(d):
            try:
                return d, homepage(d)
            except Exception:
                return d, None

        with cf.ThreadPoolExecutor(16) as ex:
            for d, info in ex.map(one, due):
                c = self.st["companies"][d]
                c["checked"] = TODAY
                if info:
                    c.update(info)
                    cc = info["country"]
                    if any(b in self.eu_funds for b in c["backers"]):
                        c["eu"] = cc in EU_CC or cc == "EU" or cc is None
                    else:   # a fund outside Europe: only clearly European companies (US firms often list a London office)
                        c["eu"] = info["tld_eu"] or (cc in EU_CC and info["eu_n"] >= 3 and info["other_n"] == 0)
                else:
                    c["eu"] = False
                    c["dead"] = True
        kept = sum(1 for d in due if self.st["companies"][d].get("eu"))
        self.log(f"portfolios: read {len(due)} company homepages, {kept} based in Europe")
        return len(due)

    def companies(self):
        """European portfolio companies, ready to join the company list. Left out: other funds' websites, investor-like
        names, and links found on 4+ fund pages (shared partners and associations rather than portfolio companies)."""
        funder_doms = {company_domain(f.get("site")) for f in self.funders} | {company_domain(f.get("portfolio")) for f in self.funders}
        out = []
        for d, c in self.st["companies"].items():
            if d in funder_doms or len(c.get("backers", [])) >= 4 or _INVESTOR.search(d.split(".")[0] + " " + (c.get("name") or "")) \
                    or _INVESTOR_ABOUT.search(c.get("about") or ""):
                continue
            if c.get("eu") and c.get("name"):
                out.append({"name": c["name"], "site": c["site"], "about": c.get("about"), "backers": c["backers"],
                            "region": REGION_OF.get(c.get("country")) or "Europe (likely)", "tags": ["ftm", "vc-portfolio"], "found_via": "VC portfolio"})
        return out

    def look_up_rounds(self, names, limit=40):
        """Latest funding round from news for companies with none on record (each looked up every 60 days)."""
        due = [n for n in names if _days((self.st["rounds"].get(n) or {}).get("checked")) >= 60][:limit]
        if not due:
            return 0

        def one(n):
            try:
                return n, _news_round(n, self.log)
            except Exception:
                return n, None

        got = 0
        with cf.ThreadPoolExecutor(6) as ex:
            for n, r in ex.map(one, due):
                self.st["rounds"][n] = {"checked": TODAY, **(r or {})}
                got += bool(r)
        self.log(f"rounds: looked up {len(due)} companies, found funding news for {got}")
        return got

    def manual(self):
        """Funds whose portfolio page can't be read automatically: for the 'check yourself' list."""
        out = []
        for f in self.funders:
            s = self.st["funds"].get(f["name"])
            if s and s["status"] != "ok":
                out.append({"name": f"{f['name']} portfolio", "url": s["url"], "why": "needs_js" if s["status"] == "needs_js" else
                            ("blocked" if s["status"].startswith("error") else "unclear")})
        return out
