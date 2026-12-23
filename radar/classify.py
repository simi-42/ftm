"""Role family, seniority, workplace, geography, Hungary eligibility, employment type, language needs."""
import re

from . import geo

PROFILE = None  # set by run.load_profile()


def set_profile(p):
    global PROFILE
    PROFILE = p


# ---------- title ----------

_PHYSICAL = ("industrial", "furniture", "jewel", "footwear", "apparel", "mechanical", "interior", "fashion", "packaging", "textile",
             "landscape", "kitchen", "bathroom", "hardware", "cad designer", "cad drafter", "electrical", "circuit", "toy ", "lighting designer")


# "Design engineer" in hardware, chips, aerospace, energy plants: engineering work, not product design.
_HW_ENGINEER = re.compile(
    r"\b(?:cad|emc|emi|mechanism|mechanical|thermal|rf|pcb|asic|fpga|analog|analogue|silicon|chip|soc|circuit|structural|civil|"
    r"piping|hvac|propulsion|avionics|optical|photonic|mechatronic|firmware|electronics?|power|battery|cell|process|tool(?:ing)?|"
    r"mou?ld|verification|layout|hardware|electrical|systems? engineering|satellite|spacecraft|vehicle|automotive|chassis|"
    r"powertrain|turbine|wind|solar|pv|grid|substation|reactor|nuclear|hydrogen|chemical|piping|instrumentation|controls?)\b", re.I)
_UI_WORDS = re.compile(r"\b(?:ui|ux|design systems?|product design|front-?end|web|interface|interaction|user)\b", re.I)


def title_family(title):
    """'core' | 'leadership' | 'adjacent' | None. Uses the profile's title lists."""
    t = " " + (title or "").lower().replace("–", "-") + " "
    t = re.sub(r"\s+", " ", t)
    tl = PROFILE["titles"]
    if any(x in t for x in _PHYSICAL):
        return None
    if "design engineer" in t and _HW_ENGINEER.search(t) and not _UI_WORDS.search(t):
        return None
    if any(x in t for x in tl["exclude"]):
        # 'ux researcher' etc. are out, but 'product designer' with 'graphic' in a long title is rare enough
        if not any(x in t for x in ("product designer", "ux designer", "ux/ui", "ui/ux")):
            return None
    if "design system" in t and re.search(r"engineer|developer|frontend|front-end", t):
        return "adjacent"
    if any(x in t for x in tl["leadership"]):
        return "leadership"
    if re.search(r"design engineer|design technologist|ux engineer|service designer|creative technologist", t):
        return "adjacent"
    if any(x in t for x in tl["core"]):
        return "core"
    if re.search(r"\b(ux|ux/ui|ui/ux|ui ux|ux ui|product)\b.{0,25}\bdesigner", t):
        return "core"
    if any(x in t for x in tl["adjacent"]):
        return "adjacent"
    if re.fullmatch(r"\s*(senior |sr\.? |lead |staff |principal |founding )?(digital )?designer\s*", t):
        return "adjacent"
    return None


_SEN = [
    ("intern", r"\bintern(ship)?\b|working student|werkstudent|trainee|praktikant|praktikum|apprentice|gyakornok|stagiaire|alternan|apprenti"),
    ("junior", r"\bjunior\b|\bjr\.?\b|entry[- ]level|graduate|\bassociate\b"),
    ("head", r"\bhead of\b|\bdirector\b|\bvp\b|vice president|\bchief\b"),
    ("principal", r"\bprincipal\b"),
    ("staff", r"\bstaff\b"),
    ("lead", r"\blead\b|\bmanager\b|team lead"),
    ("senior", r"\bsenior\b|\bsr\.?\b|\bsnr\b|\biii\b|\bexpert\b|\bsenior-"),
    ("mid", r"\bmid\b|\bmedior\b|\bintermediate\b|\bmid-level\b|\bii\b|\bregular\b"),
]


def seniority(title, hint=None):
    t = (title or "").lower()
    if re.search(r"mid\s*/\s*senior|mid-senior|medior/senior", t):
        return "senior"
    for name, pat in _SEN:
        if re.search(pat, t):
            return name
    h = (hint or "").lower()
    if h:
        for name, pat in _SEN:
            if re.search(pat, h):
                return name
    return "unspecified"


# ---------- seniority from the experience the ad asks for ----------
_NUMW = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
         "eleven": 11, "twelve": 12, "fifteen": 15}
_N = r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen)"
_YRS = re.compile(rf"\b{_N}\s*(\+|plus)?\s*(?:(?:-|–|—|to)\s*{_N}\s*\+?\s*)?(?:years?|yrs?)\b", re.I)
_AFTER = re.compile(r"^[’'s]*\s*(?:of\s+)?(?:\w+[\s,/&-]+){0,4}?(?:experience|exp\b|track record|working (?:as|in|on)|designing|in (?:a |an )?(?:product|ux|ui|design|similar|senior|digital|saas|b2b|tech))", re.I)
_BEFORE = re.compile(r"(?:experience|exp\.?)\s*(?:[:\-–]|of|with)?\s*(?:at least|minimum(?: of)?|over|more than)?\s*$", re.I)
_NOT_EXP = re.compile(r"^\s*(?:old|ago|in business|of (?:history|heritage|growth|operations)|now|running)", re.I)


def _num(x):
    return int(x) if x.isdigit() else _NUMW[x.lower()]


def years_required(text):
    """First 'X years of experience' style requirement in an ad -> (min years, wording), else None."""
    t = text or ""
    for m in _YRS.finditer(t):
        after, before = t[m.end():m.end() + 70], t[max(0, m.start() - 40):m.start()]
        if _NOT_EXP.match(after):
            continue
        if _AFTER.match(after) or _BEFORE.search(before):
            lo = _num(m.group(1))
            if lo > 25:
                continue
            return lo, re.sub(r"\s+", " ", m.group(0)).strip()
    return None


def level_from_years(lo):
    """Minimum years asked -> level. 2-3 years is mid, not senior."""
    return "junior" if lo <= 1 else "mid" if lo <= 3 else "senior"


# ---------- workplace ----------

def workplace(job, text_low):
    hint = (job.get("workplace_hint") or "").lower()
    locs = " ".join(job.get("locations") or []).lower()
    title = (job.get("title") or "").lower()
    if "hybrid" in hint or "hybrid" in locs:
        return "hybrid"
    if "remote" in hint:
        return "remote"
    if hint in ("onsite", "on-site", "on site", "office", "in-office", "in office"):
        return "onsite"
    if job.get("remote_flag") is True:
        return "remote"
    if "hybrid" in locs or "hybrid" in title:
        return "hybrid"
    if "remote" in locs or "remote" in title or "anywhere" in locs or "home office" in locs or "homeoffice" in locs:
        return "remote"
    if re.search(r"\b(fully|100%|completely|full) ?remote\b|remote[- ]first|work from anywhere|fully distributed", text_low):
        return "remote"
    if re.search(r"\bhybrid\b", text_low[:4000]):
        return "hybrid"
    if re.search(r"\bon[- ]?site\b|in[- ]office|office[- ]based", text_low[:4000]):
        return "onsite"
    if job.get("remote_flag") is False and locs:
        return "onsite"
    return "unknown"


# ---------- eligibility ----------

_NEG_COUNTRY = re.compile(
    r"(?:must|need to|needs to|required to|should|have to|you['’]?ll need to|expected to|obliged to|able to)\s+"
    r"(?:be\s+)?(?:currently\s+|physically\s+)?(?:based|located|living|resid\w*|live|working|situated)\s+(?:in|within|from)\s+(?:the\s+)?([a-zäöüß .,'/&()-]{2,40})")
_RESIDENT_OF = re.compile(
    r"(?:must|need to|needs to|have to|required to|be)\s+(?:a\s+)?(?:legal\s+|tax\s+)?resident\s+(?:of|in)\s+(?:the\s+)?([a-zäöüß .'-]{2,35})")
_OPEN_TO = re.compile(
    r"(?:open|limited|restricted|available)\s+(?:only\s+)?to\s+(?:candidates|applicants|residents|people|individuals|those)\s+"
    r"(?:in|within|based in|living in|residing in|located in|from)\s+(?:the\s+)?([a-zäöüß .,'/&()-]{2,40})")
_ONLY_HIRING = re.compile(
    r"only\s+(?:hiring|accepting|considering|open to)\s+(?:candidates|applicants|people|talent)?\s*(?:in|within|from|based in|living in|located in)\s+(?:the\s+)?([a-zäöüß .,'/&()-]{2,40})")
_LIVING_OR_MOVING = re.compile(
    r"(?:already|currently)\s+(?:living|residing|located|based)\s+in\s+(?:the\s+)?([a-zäöüß .'-]{2,35})\s+"
    r"(?:or\s+(?:are\s+you\s+)?(?:in\s+the\s+process\s+of\s+|planning\s+to\s+|willing\s+to\s+)?(?:moving|relocating)\s+to|"
    r"and\s+(?:legally\s+)?(?:authori[sz]ed|eligible)\s+to\s+work)")
_COUNTRY_WIDE = re.compile(
    r"\b(germany|deutschland|uk|u\.k\.|united kingdom|us|u\.s\.|usa|united states|france|spain|italy|poland|netherlands|sweden|switzerland|austria|"
    r"belgium|ireland|portugal|canada|australia|india|denmark|norway|finland|czechia|czech republic|romania|greece|israel|brazil|mexico)[- ]wide\b")
_DE_WIDE = re.compile(r"\b(deutschlandweit|bundesweit)\b")
_AT_WIDE = re.compile(r"\b(österreichweit|oesterreichweit)\b")
_CH_WIDE = re.compile(r"\b(schweizweit|schweiz-weit)\b")
_REMOTE_IN_LOCK = re.compile(
    r"\b(?:work(?:ing)?\s+)?remote(?:ly)?\s*(?:role|position|job)?\s*(?:\(|\[|,|-|–|—|:|\s+)\s*"
    r"(?:from\s+anywhere\s+(?:in|within|across)|within|across|throughout|only\s+in|only\s+from)\s+(?:the\s+)?([a-zäöüß .'-]{2,35})")
_REMOTE_PAREN_LOCK = re.compile(r"\b(?:work(?:ing)?\s+)?remotely\s*\(\s*([a-zäöüß .'-]{2,35})\s*\)")
_COUNTRY_ONLY_BASED = re.compile(
    r"\b(us|u\.s\.|usa|united states|uk|u\.k\.|united kingdom|canada|india|australia|germany|deutschland|france|spain|italy|poland|netherlands|"
    r"sweden|switzerland|austria|belgium|ireland|portugal|denmark|norway|finland|czechia|romania|greece|dach|nordics|baltics|benelux)"
    r"(?:[- ](?:only|residents?)\b|\s+only\b|[- ]based\b(?!\s+(?:company|startup|scale-?up|firm|agency|studio|platform|business|org\w*|brand|venture|fintech|saas|provider|leader|marketplace|consultancy|group|hq|headquarters|office|client|customer|partner|tech|software|product|climate|energy|health|media|ai)\b))")
_LOC_LANG_LOCK = [
    ("DE", re.compile(r"wohnsitz\s+in\s+deutschland|innerhalb\s+deutschlands|mit\s+(?:wohn)?sitz\s+in\s+deutschland|in\s+deutschland\s+(?:ansässig|wohnhaft|gemeldet)|arbeitserlaubnis\s+(?:für|in)\s+deutschland")),
    ("AT", re.compile(r"wohnsitz\s+in\s+österreich|innerhalb\s+österreichs")),
    ("CH", re.compile(r"wohnsitz\s+in\s+der\s+schweiz|innerhalb\s+der\s+schweiz")),
    ("FR", re.compile(r"basé[e]?\s+en\s+france|résidant\s+en\s+france|en\s+france\s+uniquement")),
    ("NL", re.compile(r"woonachtig\s+in\s+nederland|gevestigd\s+in\s+nederland")),
]
_AUTH = re.compile(
    r"(?:authori[sz]ed|eligible|legally (?:able|allowed|authori[sz]ed)|right|permission|permit)\s+to\s+work\s+in\s+(?:the\s+)?([a-zäöüß .'-]{2,35})")
_US_ONLY = re.compile(r"\b(?:us|u\.s\.|usa|united states)[- ](?:based|only|residents?)\b|\bremote\s*[(,\-–]\s*(?:us|usa|united states|u\.s\.)\b"
                      r"|\b(?:us|usa|u\.s\.)\s+remote\b|\bremote\s+(?:us|usa|u\.s\.)\b|\b(?:north america|americas|us/canada|us and canada)[- ]?(?:only|based|remote)\b"
                      r"|\bremote\s*[(,\-–]\s*(?:north america|americas|latam)\b|\bwithin\s+the\s+(?:us|u\.s\.|united states)\b"
                      r"|\bremote\s*[(,\-–]\s*(?:uk|united kingdom|canada|india|australia)\b|\b(?:uk|canada)[- ](?:based|only)\b")
_APPLY_Q = [
    re.compile(r"(?:are\s+you|do\s+you)\s+(?:currently\s+|already\s+|physically\s+)?(?:living|live|residing|reside|located|based|working)\s+(?:in|within)\s+(?:the\s+)?([a-zäöüß .,'/&()-]{2,45})"),
    re.compile(r"(?:already|currently)\s+(?:living|residing|located|based)\s+(?:in|within)\s+(?:the\s+)?([a-zäöüß .,'/&()-]{2,45})"),
    re.compile(r"(?:are\s+you|do\s+you)\s+(?:legally\s+)?(?:authori[sz]ed|authorised|eligible|permitted|entitled|allowed)\s+to\s+work\s+(?:in|within)\s+(?:the\s+)?([a-zäöüß .,'/&()-]{2,45})"),
    re.compile(r"(?:do\s+you\s+(?:have|hold)\s+(?:a\s+)?(?:valid\s+)?(?:work\s+permit|right\s+to\s+work|visa|residency)\s+(?:in|for)\s+)(?:the\s+)?([a-zäöüß .,'/&()-]{2,45})"),
    re.compile(r"(?:willing|planning|able|in\s+the\s+process)\s+(?:to\s+|of\s+)?(?:relocat\w*|mov\w*)\s+to\s+(?:the\s+)?([a-zäöüß .,'/&()-]{2,45})"),
    re.compile(r"(?:wohnen|leben)\s+sie\s+(?:aktuell\s+|derzeit\s+|bereits\s+)?in\s+(?:der\s+)?([a-zäöüß .'-]{2,35})"),
]
_ANYWHERE = re.compile(
    r"work(?:ing)?(?:\s+remotely)?\s+from\s+anywhere|"
    r"remote(?:ly)?\s+from\s+anywhere|"
    r"anywhere\s+in\s+the\s+world|"
    r"(?:based|located|live|living|hire|hiring)\s+(?:from\s+)?anywhere|"
    r"location[- ]independent|"
    r"fully\s+distributed|"
    r"remote[- ]worldwide|"
    r"globally\s+remote|"
    r"work\s+remotely\s+from\s+any\s+country")
_EUROPE_REMOTE = re.compile(
    r"(?:remote(?:ly)?|work(?:ing)?|hire|hiring|anywhere|based|located|living|residing|available|open|candidates?)\s+"
    r"(?:from\s+)?(?:in|within|across|throughout|from)\s+(?:the\s+)?(?:eu\b|europe\b|european union|emea\b|eea\b|cee\b|central europe|eastern europe)"
    r"|(?:european|cet|cest|emea|eu)\s+time ?zones?"
    r"|\bremote\s*[,(\-–:]\s*(?:eu|europe|emea|eea)\b")
_TZ = re.compile(r"(?:utc|gmt)\s*([+\-−–]\s*\d{1,2}(?::\d\d)?)\s*(?:to|-|–|—|and|through)\s*(?:utc|gmt)?\s*([+\-−–]\s*\d{1,2}(?::\d\d)?)")
_CET_PM = re.compile(r"\b(?:cet|cest)\s*(?:\+/-|±|\+-|plus or minus)\s*(\d)")
_US_TZ = re.compile(r"\b(?:est|edt|pst|pdt|cst|mst|eastern|pacific)\s+(?:time|hours|time ?zone|working hours|overlap)|overlap with (?:us|u\.s\.|est|pst|eastern|pacific)")

EU_TERMS = ("eu", "the eu", "european union", "europe", "emea", "eea", "eu/eea", "an eu country", "eu countries", "european")

_ANY_PREP = re.compile(r"^\s*(?:in|within|across|from|throughout|of)\s+(?:the\s+)?([a-zäöüß .'-]{2,40})")


def _anywhere(desc):
    for m in _ANYWHERE.finditer(desc):
        tail = desc[m.end():m.end() + 55]
        if re.search(r"\b(for|up to)\b.{0,25}\b(days?|weeks?|months?)\b|\d+\s*(days?|weeks?)|\bworkation\b|\bper year\b|\bannually\b", tail):
            continue  # 'work from anywhere for 4 weeks a year' is a perk, not a remote policy
        pm = _ANY_PREP.match(tail)
        if pm:
            phrase = _first_words(pm.group(1), 4)
            if any(w in phrase for w in ("world", "globe", "earth", "planet")):
                return True
            if geo.has_any(phrase, geo.EUROPE_WORDS):
                continue  # 'anywhere in Europe' is Europe-remote, not worldwide
            tc = geo.countries_in(phrase)
            if (tc and "HU" not in tc) or geo.non_hu_subregions(phrase) or geo.has_any(phrase, geo.AMERICAS_WORDS + geo.APAC_WORDS):
                continue  # 'anywhere in Ireland' / 'anywhere in North America' is NOT worldwide
        return True
    return False


def _tz_num(s):
    s = s.replace("−", "-").replace("–", "-").replace(" ", "")
    try:
        return float(s.split(":")[0])
    except ValueError:
        return None


def _first_words(s, n=3):
    return " ".join(s.strip(" .,;:()[]").split()[:n])


def _target_lock(target):
    """Interpret a phrase like 'Germany', 'the US', 'DACH', 'the EU'. Returns (label, codes) if it locks out Hungary, else (None, [])."""
    t = _first_words(target, 4)
    if not t:
        return None, []
    tc = geo.countries_in(t)
    if "HU" in tc:
        return None, []
    if any(re.search(r"(?<![a-z])" + re.escape(eu) + r"(?![a-z])", t) for eu in EU_TERMS):
        return None, []
    sr = geo.non_hu_subregions(t)
    if sr:
        return sr[0], tc
    if tc:
        return ", ".join(geo.label(c) for c in tc[:2]), tc
    return None, []


def _country_lock(desc, loc_low, questions, known_countries):
    """Find explicit country or non-HU subregion restrictions in apply questions, description, or location text.
    Returns (label, codes, kind) or (None, [], None)."""
    # 1. Application screening questions (strongest signal: direct residency / work-auth gate)
    for q in questions or []:
        ql = (q or "").lower()
        for pat in _APPLY_Q:
            for m in pat.finditer(ql):
                lab, codes = _target_lock(m.group(1))
                if lab:
                    return lab, codes, "apply_form"

    # 2. Explicit country-wide / domestic remote phrasing
    for text in (loc_low, desc):
        m = _COUNTRY_WIDE.search(text)
        if m:
            lab, codes = _target_lock(m.group(1))
            if lab:
                return lab, codes, "country_wide"
        if _DE_WIDE.search(text):
            return "Germany", ["DE"], "country_wide"
        if _AT_WIDE.search(text):
            return "Austria", ["AT"], "country_wide"
        if _CH_WIDE.search(text):
            return "Switzerland", ["CH"], "country_wide"
        for pat in (_REMOTE_IN_LOCK, _REMOTE_PAREN_LOCK):
            for m in pat.finditer(text):
                lab, codes = _target_lock(m.group(1))
                if lab:
                    return lab, codes, "country_wide"

    # 3. Explicit residency / living / based-in / relocation clauses
    for pat in (_LIVING_OR_MOVING, _NEG_COUNTRY, _RESIDENT_OF, _OPEN_TO, _ONLY_HIRING):
        for m in pat.finditer(desc):
            lab, codes = _target_lock(m.group(1))
            if lab:
                return lab, codes, "residency"

    for code, pat in _LOC_LANG_LOCK:
        if pat.search(desc):
            return geo.label(code), [code], "residency"

    for text in (loc_low, desc[:5000]):
        for m in _COUNTRY_ONLY_BASED.finditer(text):
            lab, codes = _target_lock(m.group(1))
            if lab:
                return lab, codes, "only"

    if re.search(r"\bnationwide\b", desc[:4000]) and len(known_countries) == 1 and known_countries[0] != "HU":
        return geo.label(known_countries[0]), [known_countries[0]], "country_wide"

    return None, [], None


def geo_and_eligibility(job, text_low, wp):
    """Returns dict: countries, region, hu ('yes'|'maybe'|'no'), hu_why."""
    locs = job.get("locations") or []
    loc_low = " | ".join(locs).lower() + " " + " ".join(job.get("geo_hint") or []).lower()
    countries = []
    for l in locs + (job.get("geo_hint") or []):
        for c in geo.countries_in(l):
            if c not in countries:
                countries.append(c)
    worldwide = geo.has_any(loc_low, geo.WORLDWIDE)
    europe_word = geo.has_any(loc_low, geo.EUROPE_WORDS)
    americas_word = geo.has_any(loc_low, geo.AMERICAS_WORDS)
    loc_subregions = geo.non_hu_subregions(loc_low)

    home = PROFILE["home"]
    desc = text_low[:12000]
    questions = job.get("screening_questions") or []

    # Check explicit restrictions early so we can also surface the country if locations only said "Remote".
    lock_lab, lock_codes, lock_kind = _country_lock(desc, loc_low, questions, countries) if wp == "remote" else (None, [], None)
    if not countries and lock_codes:
        countries = list(lock_codes)

    eu_countries = [c for c in countries if geo.is_europe(c)]
    if "HU" in countries:
        region = "Hungary"
    elif eu_countries or europe_word or loc_subregions:
        region = "Europe"
    elif worldwide:
        region = "Worldwide"
    elif any(c in ("US", "CA") for c in countries) or americas_word:
        region = "North America"
    elif countries:
        region = "Other"
    else:
        region = "Not stated"

    lab = ", ".join(geo.label(c) for c in countries[:3])

    if "HU" in countries:
        return dict(countries=countries, region=region, hu="yes",
                    hu_why={"remote": "Remote, Hungary listed", "hybrid": "Hybrid in Hungary", "onsite": "Office in Hungary"}.get(wp, "Based in Hungary"))

    if wp != "remote":
        if wp == "unknown" and not countries and not worldwide and not europe_word and not loc_subregions:
            return dict(countries=countries, region=region, hu="maybe", hu_why="Location and remote policy not stated")
        if wp == "unknown" and (worldwide or europe_word) and not countries:
            return dict(countries=countries, region=region, hu="maybe", hu_why="Europe-wide listing, remote policy not stated")
        if not lab and not loc_subregions and region == "Not stated":
            return dict(countries=countries, region=region, hu="no",
                        hu_why={"hybrid": "Hybrid, office location not stated", "onsite": "Office job, location not stated"}.get(wp, "Not listed as remote"))
        where = lab or (loc_subregions[0] if loc_subregions else region)
        return dict(countries=countries, region=region, hu="no",
                    hu_why={"hybrid": f"Hybrid in {where}", "onsite": f"Office in {where}"}.get(wp, f"In {where}, not listed as remote"))

    # --- remote ---
    auth_eu = False
    auth_neg = None
    for m in _AUTH.finditer(desc):
        target = _first_words(m.group(1), 4)
        if any(re.search(r"(?<![a-z])" + re.escape(t) + r"(?![a-z])", target) for t in EU_TERMS):
            auth_eu = True
            continue
        al, ac = _target_lock(target)
        if al and not auth_neg:
            auth_neg = al
            if not countries and ac:
                countries = list(ac)
                eu_countries = [c for c in countries if geo.is_europe(c)]
                lab = ", ".join(geo.label(c) for c in countries[:3])
                if eu_countries:
                    region = "Europe"
                elif any(c in ("US", "CA") for c in countries):
                    region = "North America"
                elif countries:
                    region = "Other"

    us_only = bool(_US_ONLY.search(loc_low + " " + desc))

    tz_ok = None
    m = _TZ.search(desc) or _TZ.search(loc_low)
    if m:
        a, b = _tz_num(m.group(1)), _tz_num(m.group(2))
        if a is not None and b is not None:
            lo, hi = min(a, b), max(a, b)
            tz_ok = lo <= home["utc_offset"] <= hi or lo <= home["utc_offset"] + 1 <= hi
    if _CET_PM.search(desc) or _CET_PM.search(loc_low):
        tz_ok = True

    # Strongest explicit locks (apply form question, country-wide remote, explicit residency lock) override vague aggregator tags.
    if lock_lab:
        if lock_kind == "apply_form":
            return dict(countries=countries, region=region, hu="no", hu_why=f"Remote, apply form asks for {lock_lab} residency")
        if lock_kind == "country_wide":
            return dict(countries=countries, region=region, hu="no", hu_why=f"Remote, {lock_lab}-wide only")
        if lock_kind == "only":
            return dict(countries=countries, region=region, hu="no", hu_why=f"Remote, {lock_lab} only")
        if worldwide or europe_word:
            return dict(countries=countries, region=region, hu="maybe", hu_why=f"Listed as remote Europe, but asks to be in {lock_lab}")
        return dict(countries=countries, region=region, hu="no", hu_why=f"Remote, must be in {lock_lab}")

    if loc_subregions and not (worldwide or europe_word):
        return dict(countries=countries, region=region, hu="no", hu_why=f"Remote, {loc_subregions[0]} only")

    non_eu_only = bool(countries) and not eu_countries
    if (americas_word or non_eu_only) and not europe_word:
        # Location restricted to the Americas or other non-European countries
        if us_only or not worldwide:
            if tz_ok is True:
                return dict(countries=countries, region=region, hu="maybe", hu_why=f"Remote in {lab or 'the Americas'}; your time zone listed, residency may be required")
            return dict(countries=countries, region=region, hu="no", hu_why=f"Remote, {lab or 'Americas'} only")
        return dict(countries=countries, region=region, hu="maybe", hu_why=f"Listed as worldwide and {lab}; check residency")

    if auth_neg and not (worldwide or europe_word):
        return dict(countries=countries, region=region, hu="no", hu_why=f"Remote, must be in {auth_neg}")
    if auth_neg:
        return dict(countries=countries, region=region, hu="maybe", hu_why=f"Listed as remote Europe, but asks to be in {auth_neg}")

    if worldwide or _anywhere(desc):
        if us_only and not worldwide:
            return dict(countries=countries, region=region, hu="no", hu_why="Remote, US only")
        return dict(countries=countries, region="Worldwide" if region in ("Not stated", "Other", "North America") else region,
                    hu="yes", hu_why="Remote, worldwide")
    if europe_word or _EUROPE_REMOTE.search(desc) or (auth_eu and home.get("eu_citizen")):
        return dict(countries=countries, region="Europe" if region in ("Not stated", "Other") else region,
                    hu="yes", hu_why="Remote, Europe" + (" (EU work rights)" if auth_eu and not europe_word else ""))
    if tz_ok is True:
        if countries:
            return dict(countries=countries, region=region, hu="maybe", hu_why=f"Remote in {lab}; your time zone fits, check if Hungary works")
        return dict(countries=countries, region=region, hu="yes", hu_why="Remote, your time zone allowed")
    if us_only or tz_ok is False:
        return dict(countries=countries, region=region, hu="no", hu_why=f"Remote, {lab or 'US/UK'} only" if us_only else "Remote, time zone outside yours")
    if countries:
        non_eu = [c for c in countries if not geo.is_europe(c)]
        if non_eu and not eu_countries:
            return dict(countries=countries, region=region, hu="no", hu_why=f"Remote in {lab}")
        return dict(countries=countries, region=region, hu="maybe", hu_why=f"Remote in {lab}; check if Hungary works")
    return dict(countries=countries, region=region, hu="maybe", hu_why="Remote, country not stated")


# ---------- employment type ----------

_EMP = [
    ("full-time", r"full[- ]?time|\bvollzeit\b|\bpermanent\b|\bcdi\b|\bfulltime\b|teljes munkaid"),
    ("part-time", r"part[- ]?time|\bteilzeit\b|\bparttime\b|részmunkaid"),
    ("contract", r"\bcontract(or)?\b|fixed[- ]term|\btemporary\b|\bcdd\b|befristet|\bb2b\b|interim|maternity cover|parental leave cover|határozott"),
    ("freelance", r"freelanc|freiberuf|\bself[- ]employed\b|\bgig\b|vállalkozói"),
    ("internship", r"\binternship\b|\bintern\b|werkstudent|working student"),
]


def employment(job, text_low):
    hints = " ".join(job.get("emp_hint") or []).lower()
    title = (job.get("title") or "").lower()
    out = []
    for name, pat in _EMP:
        if re.search(pat, hints) or re.search(pat, title):
            out.append(name)
    if not out:
        head = text_low[:2500]
        for name, pat in _EMP:
            if name in ("full-time", "part-time", "freelance") and re.search(pat, head):
                out.append(name)
        if not out and re.search(r"\b(?:contract|contractor)\s+(?:role|position|basis|engagement)\b", text_low):
            out.append("contract")
    return out


# ---------- languages ----------

_LANGS = ["french", "dutch", "swedish", "danish", "norwegian", "finnish", "spanish", "italian", "polish", "czech", "portuguese", "romanian", "greek",
          "japanese", "mandarin", "chinese", "hebrew", "arabic", "turkish", "russian", "ukrainian", "slovak", "croatian", "serbian", "bulgarian",
          "lithuanian", "latvian", "estonian", "catalan", "flemish", "icelandic", "slovenian"]
_LANG_RE = re.compile(r"(?:fluent|fluency|native|proficien\w*|business[- ]level|excellent|strong|professional|written and spoken|c1|c2)\s+(?:\w+\s+){0,4}?(" + "|".join(_LANGS) + r")"
                      r"|(" + "|".join(_LANGS) + r")\s+(?:\w+\s+){0,3}?(?:is\s+)?(?:required|a must|mandatory|essential|necessary|needed)")
_GER_HIGH = re.compile(r"(?:fluent|native|c1|c2|verhandlungssicher|fließend|muttersprach)\w*\s+(?:\w+\s+){0,3}?(?:german|deutsch)|(?:german|deutsch)\w*\s+(?:\w+\s+){0,3}?(?:c1|c2|verhandlungssicher|fließend|muttersprach)")
_STOP = {
    "German": [" und ", " die ", " der ", " wir ", " sie ", " mit ", " für ", " eine ", " ist "],
    "French": [" et ", " les ", " des ", " nous ", " vous ", " pour ", " une ", " avec "],
    "Dutch": [" en ", " het ", " een ", " wij ", " voor ", " met ", " je ", " van "],
    "Spanish": [" y ", " los ", " las ", " para ", " con ", " una ", " nuestro "],
    "Italian": [" e ", " gli ", " per ", " con ", " una ", " nostro ", " della "],
    "Polish": [" oraz ", " jest ", " dla ", " się ", " oraz ", " jako "],
    "Swedish": [" och ", " att ", " för ", " med ", " som ", " vi "],
    "Hungarian": [" és ", " az ", " hogy ", " egy ", " vagy ", " számára "],
}
_EN = [" and ", " the ", " you ", " with ", " for ", " our ", " are "]


def language_flags(text_low):
    flags = []
    m = _LANG_RE.search(text_low)
    if m:
        flags.append(("needs " + (m.group(1) or m.group(2)).title(), PROFILE["language_penalty"]))
    if _GER_HIGH.search(text_low):
        flags.append(("asks for fluent German (you have B2)", 4))
    sample = " " + text_low[:3000] + " "
    if len(sample) > 400:
        en = sum(sample.count(w) for w in _EN)
        best, best_n = None, 0
        for lang, words in _STOP.items():
            n = sum(sample.count(w) for w in words)
            if n > best_n:
                best, best_n = lang, n
        if best and best_n > en * 1.3 and best_n > 12:
            if best.lower() in PROFILE["language_ok"]:
                flags.append((f"ad written in {best}", 0 if best == "Hungarian" else 2))
            else:
                flags.append((f"ad written in {best}", PROFILE["language_penalty"]))
    return flags


# ---------- impact ----------

_IMP = {}


def _imp_patterns():
    if not _IMP:
        sig = PROFILE.get("impact_signals", {})
        for kind in ("strong", "weak"):
            _IMP[kind] = [(t, re.compile(r"(?<![a-z])" + re.escape(t))) for t in sig.get(kind, [])]
    return _IMP


def impact_text(text_low):
    """Return a short reason if the text shows impact work (one strong signal or two weak ones), else None."""
    pats = _imp_patterns()
    head = text_low[:6000]
    for t, pat in pats.get("strong", []):
        if pat.search(head):
            return f"mentions {t}"
    weak = [t for t, pat in pats.get("weak", []) if pat.search(head)]
    if len(weak) >= 2:
        return f"mentions {weak[0]} and {weak[1]}"
    return None


# ---------- warning labels ----------

def flags(text_low, lang_flags):
    """Short warnings shown on a job: a language it needs, or a topic you'd rather avoid. They never hide a job."""
    out = [label for label, _ in lang_flags]
    for k in PROFILE.get("avoid", []):
        if re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", text_low):
            out.append(f"mentions {k}")
            break
    return out
