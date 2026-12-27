"""One readable place per job. Boards write the same place in several ways ("Berlin, Germany", "Germany",
"🇩🇪 Berlin"), and some turn words into places: Built In reads "Remote Office" as "Office, Machaze, Manica, MOZ"."""
import re

from . import geo

FLAG = re.compile("[\U0001F1E6-\U0001F1FF]{2}")
_SPLIT = re.compile(r"\s+·\s+|\s*;\s*|\s+\|\s+")
# Countries that so far only ever appeared as misread words ("Remote Office", "Nous"), never as a real job place.
_MISREAD = re.compile(r",\s*(?:MOZ|COD)$")
_COUNTRY_WORDS = {"deutschland", "österreich", "schweiz", "suisse", "svizzera", "españa", "italia", "brasil", "polska", "česko", "sverige",
                  "danmark", "norge", "suomi", "nederland", "belgique", "belgië", "magyarország", "portugal", "méxico", "perú", "turkey",
                  "uk", "england", "scotland", "wales", "northern ireland", "great britain", "usa", "czech republic", "the netherlands",
                  "united arab emirates", "republic of ireland"}
_VAGUE = re.compile(r"\b(?:remote|multiple|various|several|anywhere|hybrid|office|on-?site|home|locations?|places?|region|area|hub|hq|headquarters)\b", re.I)
_CITY = re.compile(r"^[^\W\d_][^\d_/|()]{1,28}$")


def parts(loc):
    return [p.strip(" ,") for p in _SPLIT.split(loc or "") if p.strip(" ,")]


def misread(part):
    return bool(_MISREAD.search(part))


def _bare(part):
    return re.sub(r"\s+", " ", FLAG.sub("", part)).strip(" ,-–")


def _city(part):
    """The town in 'Munich, Bavaria, Germany'; None for a country, a region word, an address or a site code."""
    head = _bare(part).split(",")[0].strip()
    if " - " in head or re.search(r"\.\S", head):   # "United Kingdom - London", "GB.London.Nova North"
        return None
    if not _CITY.match(head) or _VAGUE.search(head) or (len(head) <= 3 and head.isupper()):
        return None
    low = head.lower()
    if any(low == name.lower() for name in geo.COUNTRY_NAMES.values()) or low in _COUNTRY_WORDS:
        return None
    if geo.has_any(low, geo.WORLDWIDE) or geo.has_any(low, geo.EUROPE_WORDS) or geo.has_any(low, geo.AMERICAS_WORDS):
        return None
    return head.title() if head.isupper() else head


_TITLE_TAIL = re.compile(r"\s+[-–—|]\s+(?:jobs?|careers?|linkedin)\s*$", re.I)
_NAME_SPLIT = re.compile(r"\s+[-–—|·]\s+")


def split_company(name):
    """Search results carry whole page titles: 'BJAK — Greater Dublin', 'Pro Integrate — United States - Jobs'.
    Returns (company, place); the place is '' when the part after the dash is not a known place."""
    name = (name or "").strip()
    while _TITLE_TAIL.search(name):
        name = _TITLE_TAIL.sub("", name)
    bits = _NAME_SPLIT.split(name, maxsplit=1)
    if len(bits) == 2 and bits[0].strip() and geo.countries_in(bits[1]):
        return bits[0].strip(), bits[1].strip()
    return name, ""


def tidy(loc):
    """The listed places without repeats and misread ones; the fullest spelling of each town is kept."""
    keep = [p for p in parts(loc) if not misread(p)]
    by_key, order = {}, []
    for p in keep:
        k = (_city(p) or _bare(p)).lower()
        if k not in by_key:
            order.append(k)
            by_key[k] = p
        elif len(_bare(p)) > len(_bare(by_key[k])):
            by_key[k] = p
    towns = {c for k in order if _city(by_key[k]) for c in geo.countries_in(by_key[k])}
    out = []
    for k in order:
        p = by_key[k]
        cc = geo.countries_in(p)
        if not _city(p) and cc and set(cc) <= towns and not _VAGUE.search(p):
            continue   # "Germany" next to "Berlin, Germany"
        plain = _bare(p)
        out.append(plain if plain and (geo.countries_in(plain) or not cc) else p)   # keep a flag that is the only country given
    return " · ".join(out)


def badge(why, loc, countries):
    """The single place text on the card: the Hungary verdict, with the town when there is exactly one."""
    if not why or len(countries or []) != 1:
        return why
    towns = {c.lower(): c for c in (_city(p) for p in parts(loc)) if c}
    if len(towns) != 1:
        return why
    town = next(iter(towns.values()))
    country = geo.label(countries[0])
    if town.lower() == country.lower():
        return why
    m = re.match(rf"^(Office in|Hybrid in|Based in|In) {re.escape(country)}(?=$|,| \()", why)
    return f"{m.group(1)} {town}, {country}{why[m.end():]}" if m else why
