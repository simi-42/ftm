"""Country, city and region lookup for location strings."""
import re

EUROPE = {
    "AL": ["albania", "tirana"], "AD": ["andorra"], "AT": ["austria", "österreich", "vienna", "wien", "graz", "linz", "salzburg", "innsbruck"],
    "BY": ["belarus", "minsk"], "BE": ["belgium", "belgië", "belgique", "brussels", "bruxelles", "brussel", "antwerp", "antwerpen", "ghent", "gent", "leuven", "liège"],
    "BA": ["bosnia", "sarajevo"], "BG": ["bulgaria", "sofia", "plovdiv", "varna"], "HR": ["croatia", "hrvatska", "zagreb", "split", "rijeka"],
    "CY": ["cyprus", "nicosia", "limassol"], "CZ": ["czechia", "czech republic", "česko", "prague", "praha", "brno", "ostrava"],
    "DK": ["denmark", "danmark", "copenhagen", "københavn", "aarhus", "odense"], "EE": ["estonia", "tallinn", "tartu"],
    "FI": ["finland", "suomi", "helsinki", "espoo", "tampere", "oulu", "turku"],
    "FR": ["france", "paris", "lyon", "marseille", "toulouse", "bordeaux", "lille", "nantes", "nice", "montpellier", "rennes", "strasbourg", "grenoble", "sophia antipolis"],
    "DE": ["germany", "deutschland", "berlin", "munich", "münchen", "muenchen", "hamburg", "frankfurt", "cologne", "köln", "koeln", "düsseldorf", "duesseldorf", "dusseldorf",
           "stuttgart", "leipzig", "dresden", "hannover", "hanover", "nuremberg", "nürnberg", "bonn", "karlsruhe", "freiburg", "mannheim", "heidelberg", "potsdam", "essen", "dortmund", "bremen", "münster", "aachen"],
    "GR": ["greece", "athens", "thessaloniki"], "HU": ["hungary", "magyarország", "magyarorszag", "budapest", "debrecen", "szeged", "pécs", "pecs", "győr", "gyor", "miskolc", "kecskemét", "székesfehérvár"],
    "IS": ["iceland", "reykjavik", "reykjavík"], "IE": ["ireland", "dublin", "cork", "galway", "limerick"],
    "IT": ["italy", "italia", "rome", "roma", "milan", "milano", "turin", "torino", "bologna", "florence", "firenze", "naples", "napoli", "genoa", "padua", "verona"],
    "XK": ["kosovo", "pristina", "prishtina"], "LV": ["latvia", "riga"], "LI": ["liechtenstein"], "LT": ["lithuania", "vilnius", "kaunas"],
    "LU": ["luxembourg"], "MT": ["malta", "valletta"], "MD": ["moldova", "chisinau", "chișinău"], "MC": ["monaco"], "ME": ["montenegro", "podgorica"],
    "NL": ["netherlands", "nederland", "holland", "amsterdam", "rotterdam", "utrecht", "the hague", "den haag", "eindhoven", "groningen", "delft", "leiden", "haarlem", "arnhem", "nijmegen"],
    "MK": ["north macedonia", "macedonia", "skopje"], "NO": ["norway", "norge", "oslo", "bergen", "trondheim", "stavanger"],
    "PL": ["poland", "polska", "warsaw", "warszawa", "krakow", "kraków", "cracow", "wroclaw", "wrocław", "gdansk", "gdańsk", "poznan", "poznań", "lodz", "łódź", "katowice", "gdynia", "lublin", "szczecin"],
    "PT": ["portugal", "lisbon", "lisboa", "porto", "braga", "coimbra", "aveiro"],
    "RO": ["romania", "românia", "bucharest", "bucurești", "bucuresti", "cluj", "iasi", "iași", "timisoara", "timișoara", "brasov", "brașov"],
    "RS": ["serbia", "belgrade", "beograd", "novi sad"], "SK": ["slovakia", "bratislava", "košice", "kosice"], "SI": ["slovenia", "ljubljana", "maribor"],
    "ES": ["spain", "españa", "espana", "madrid", "barcelona", "valencia", "seville", "sevilla", "malaga", "málaga", "bilbao", "palma", "zaragoza", "alicante"],
    "SE": ["sweden", "sverige", "stockholm", "gothenburg", "göteborg", "goteborg", "malmö", "malmo", "uppsala", "lund", "linköping"],
    "CH": ["switzerland", "schweiz", "suisse", "svizzera", "zurich", "zürich", "geneva", "genève", "basel", "bern", "lausanne", "zug", "lucerne", "luzern"],
    "UA": ["ukraine", "kyiv", "kiev", "lviv", "kharkiv", "odesa", "odessa", "dnipro"],
    "GB": ["united kingdom", "uk", "u.k.", "england", "scotland", "wales", "northern ireland", "great britain", "london", "manchester", "edinburgh", "glasgow",
           "bristol", "birmingham", "leeds", "cambridge", "oxford", "belfast", "brighton", "liverpool", "newcastle", "sheffield", "nottingham", "reading", "cardiff", "bath"],
    "TR": ["turkey", "türkiye", "turkiye", "istanbul", "ankara", "izmir"],
}
EU_MEMBERS = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"}
COUNTRY_NAMES = {
    "AL": "Albania", "AD": "Andorra", "AT": "Austria", "BY": "Belarus", "BE": "Belgium", "BA": "Bosnia", "BG": "Bulgaria", "HR": "Croatia", "CY": "Cyprus",
    "CZ": "Czechia", "DK": "Denmark", "EE": "Estonia", "FI": "Finland", "FR": "France", "DE": "Germany", "GR": "Greece", "HU": "Hungary", "IS": "Iceland",
    "IE": "Ireland", "IT": "Italy", "XK": "Kosovo", "LV": "Latvia", "LI": "Liechtenstein", "LT": "Lithuania", "LU": "Luxembourg", "MT": "Malta", "MD": "Moldova",
    "MC": "Monaco", "ME": "Montenegro", "NL": "Netherlands", "MK": "North Macedonia", "NO": "Norway", "PL": "Poland", "PT": "Portugal", "RO": "Romania",
    "RS": "Serbia", "SK": "Slovakia", "SI": "Slovenia", "ES": "Spain", "SE": "Sweden", "CH": "Switzerland", "UA": "Ukraine", "GB": "United Kingdom", "TR": "Türkiye",
    "US": "United States", "CA": "Canada", "IN": "India", "IL": "Israel", "SG": "Singapore", "AU": "Australia", "NZ": "New Zealand", "JP": "Japan",
    "AE": "UAE", "BR": "Brazil", "MX": "Mexico", "AR": "Argentina", "CO": "Colombia", "CL": "Chile", "ZA": "South Africa", "NG": "Nigeria", "KE": "Kenya",
    "EG": "Egypt", "PH": "Philippines", "KR": "South Korea", "CN": "China", "HK": "Hong Kong", "TW": "Taiwan", "GE": "Georgia", "AM": "Armenia",
    "PK": "Pakistan", "GH": "Ghana", "VN": "Vietnam", "ID": "Indonesia", "TH": "Thailand", "MY": "Malaysia", "PE": "Peru", "UY": "Uruguay",
    "CR": "Costa Rica", "MA": "Morocco", "SA": "Saudi Arabia", "QA": "Qatar", "LK": "Sri Lanka", "BD": "Bangladesh", "TN": "Tunisia", "EC": "Ecuador",
    "PA": "Panama", "JO": "Jordan", "LB": "Lebanon", "SN": "Senegal",
}
OTHER = {
    "US": ["united states", "usa", "u.s.", "u.s.a", "new york", "nyc", "san francisco", "sf bay", "bay area", "los angeles", "seattle", "austin", "boston",
           "chicago", "denver", "atlanta", "miami", "washington, dc", "washington dc", "portland, or", "san diego", "san jose", "palo alto", "mountain view",
           "menlo park", "brooklyn", "philadelphia", "dallas", "houston", "salt lake", "minneapolis", "pittsburgh", "raleigh", "nashville", "phoenix",
           "playa vista", "santa monica", "redwood city", "sunnyvale", "cupertino", "san mateo", "oakland", "boulder", "charlotte", "detroit", "columbus"],
    "CA": ["canada", "toronto", "vancouver", "montreal", "montréal", "ottawa", "calgary", "waterloo", "edmonton", "quebec"],
    "IN": ["india", "bangalore", "bengaluru", "mumbai", "delhi", "gurgaon", "gurugram", "noida", "hyderabad", "pune", "chennai", "kolkata", "ahmedabad"],
    "IL": ["israel", "tel aviv", "tel-aviv", "jerusalem", "haifa"], "SG": ["singapore"], "AU": ["australia", "sydney", "melbourne", "brisbane", "perth", "adelaide"],
    "NZ": ["new zealand", "auckland", "wellington", "christchurch"], "JP": ["japan", "tokyo", "osaka"], "AE": ["uae", "united arab emirates", "dubai", "abu dhabi"],
    "BR": ["brazil", "brasil", "são paulo", "sao paulo", "rio de janeiro", "florianópolis", "belo horizonte", "curitiba"],
    "MX": ["mexico", "méxico", "mexico city", "guadalajara", "monterrey"], "AR": ["argentina", "buenos aires", "córdoba"],
    "CO": ["colombia", "bogota", "bogotá", "medellin", "medellín"], "CL": ["chile", "santiago"], "ZA": ["south africa", "cape town", "johannesburg", "pretoria"],
    "NG": ["nigeria", "lagos", "abuja"], "KE": ["kenya", "nairobi"], "EG": ["egypt", "cairo", "alexandria"], "PH": ["philippines", "manila", "cebu"],
    "KR": ["south korea", "korea", "seoul", "busan"], "CN": ["china", "shanghai", "beijing", "shenzhen", "hangzhou", "guangzhou"],
    "HK": ["hong kong"], "TW": ["taiwan", "taipei"], "GE": ["tbilisi"], "AM": ["armenia", "yerevan"],
    "PK": ["pakistan", "lahore", "karachi", "islamabad"], "GH": ["ghana", "accra"], "VN": ["vietnam", "viet nam", "ho chi minh", "hanoi"],
    "ID": ["indonesia", "jakarta", "bali", "bandung"], "TH": ["thailand", "bangkok", "chiang mai"], "MY": ["malaysia", "kuala lumpur", "penang"],
    "PE": ["peru", "perú", "lima"], "UY": ["uruguay", "montevideo"], "CR": ["costa rica"], "MA": ["morocco", "casablanca", "rabat"],
    "SA": ["saudi arabia", "riyadh", "jeddah"], "QA": ["qatar", "doha"], "LK": ["sri lanka", "colombo"], "BD": ["bangladesh", "dhaka"],
    "TN": ["tunisia", "tunis"], "EC": ["ecuador", "quito"], "PA": ["panama", "panama city"], "JO": ["jordan", "amman"], "LB": ["lebanon", "beirut"],
    "SN": ["senegal", "dakar"],
}
US_STATES = {"AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS",
             "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "DC"}
US_STATE_NAMES = ["california", "texas", "florida", "massachusetts", "illinois", "colorado", "washington state", "oregon", "north carolina", "virginia",
                  "pennsylvania", "new jersey", "michigan", "minnesota", "utah", "arizona", "ohio", "tennessee", "maryland", "connecticut", "delaware"]

WORLDWIDE = ["worldwide", "anywhere", "global", "remote - global", "location independent", "work from anywhere", "earth", "all countries", "international"]
# Only European regions that actually include Hungary (not DACH, Nordics, Baltics, Benelux).
EUROPE_WORDS = ["europe", "european", "emea", "eu", "eea", "cet", "cest", "eet", "cee",
                "european union", "central europe", "eastern europe", "western europe", "european timezone", "european time zone"]
AMERICAS_WORDS = ["americas", "north america", "latam", "latin america", "us only", "usa only", "us-only", "united states only", "canada only", "us timezone",
                  "us time zone", "est timezone", "pst timezone"]
APAC_WORDS = ["apac", "asia pacific", "asia-pacific", "oceania", "anz"]

# European subregions that do NOT include Hungary.
NON_HU_SUBREGIONS = [
    ("DACH", re.compile(r"(?<![a-z])(?:dach|d-a-ch)(?![a-z])", re.I)),
    ("Nordics", re.compile(r"(?<![a-z])(?:nordics?|scandinavi\w*)(?![a-z])", re.I)),
    ("Baltics", re.compile(r"(?<![a-z])(?:baltics?|baltic states)(?![a-z])", re.I)),
    ("Benelux", re.compile(r"(?<![a-z])benelux(?![a-z])", re.I)),
    ("UK & Ireland", re.compile(r"(?<![a-z])(?:uk\s*(?:&|and|/)\s*ireland|uki)(?![a-z])", re.I)),
    ("Iberia", re.compile(r"(?<![a-z])(?:iberia|iberian)(?![a-z])", re.I)),
]

_PAT = []
for code, words in list(EUROPE.items()) + list(OTHER.items()):
    for w in words:
        _PAT.append((re.compile(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])"), code))

_ALL_ISO = set(EUROPE) | set(OTHER)
_ISO_ONLY = _ALL_ISO - US_STATES
# Match ", XX" uppercase state/country suffix even when followed by " or Remote", ";", "|", "(", etc.
_FLAG = re.compile("([\U0001F1E6-\U0001F1FF])([\U0001F1E6-\U0001F1FF])")
_COMMA_CODE = re.compile(r",\s*([A-Z]{2})(?=$|[\s,;|/)\-–—])")
_TRAILING_LOW_ISO = re.compile(r",\s*(" + "|".join(sorted(c.lower() for c in ("US", "GB", "UK", "DE", "FR", "NL", "PL", "ES", "IT", "CH", "AT", "SE", "IE", "HU", "CA", "AU", "PT", "BE", "DK", "NO", "FI", "CZ", "RO"))) + r")\s*$")
_ISO_LIST_SEP = re.compile(r"\s*[|/,;]\s*")

_WORD_CACHE = {}


def _word_re(w):
    pat = _WORD_CACHE.get(w)
    if pat is None:
        s = w.strip()
        pat = re.compile(r"(?<![a-z])" + re.escape(s) + r"(?![a-z])")
        _WORD_CACHE[w] = pat
    return pat


ISO3 = {"ALB": "AL", "AND": "AD", "AUT": "AT", "BLR": "BY", "BEL": "BE", "BIH": "BA", "BGR": "BG", "HRV": "HR", "CYP": "CY", "CZE": "CZ", "DNK": "DK",
        "EST": "EE", "FIN": "FI", "FRA": "FR", "DEU": "DE", "GRC": "GR", "HUN": "HU", "ISL": "IS", "IRL": "IE", "ITA": "IT", "LVA": "LV", "LIE": "LI",
        "LTU": "LT", "LUX": "LU", "MLT": "MT", "MDA": "MD", "MCO": "MC", "MNE": "ME", "NLD": "NL", "MKD": "MK", "NOR": "NO", "POL": "PL", "PRT": "PT",
        "ROU": "RO", "SRB": "RS", "SVK": "SK", "SVN": "SI", "ESP": "ES", "SWE": "SE", "CHE": "CH", "UKR": "UA", "GBR": "GB", "TUR": "TR", "USA": "US",
        "CAN": "CA", "IND": "IN", "ISR": "IL", "SGP": "SG", "AUS": "AU", "NZL": "NZ", "JPN": "JP", "ARE": "AE", "BRA": "BR", "MEX": "MX", "ARG": "AR",
        "COL": "CO", "CHL": "CL", "ZAF": "ZA", "NGA": "NG", "KEN": "KE", "EGY": "EG", "PHL": "PH", "KOR": "KR", "CHN": "CN", "HKG": "HK", "TWN": "TW",
        "GEO": "GE", "ARM": "AM", "PAK": "PK", "GHA": "GH", "VNM": "VN", "IDN": "ID", "THA": "TH", "MYS": "MY", "PER": "PE", "URY": "UY", "CRI": "CR",
        "MAR": "MA", "SAU": "SA", "QAT": "QA", "LKA": "LK", "BGD": "BD", "TUN": "TN", "ECU": "EC", "PAN": "PA", "JOR": "JO", "LBN": "LB", "SEN": "SN"}
_PLACE_SEP = re.compile(r"\s*(?:[;|\n]|\s/\s|\s·\s)\s*")
_POSTCODE = re.compile(r"^(?=.*\d)[A-Za-z0-9 -]{3,10}$")
_NAMES = {n.lower(): c for c, n in COUNTRY_NAMES.items()}
_NAMES.update({"deutschland": "DE", "nederland": "NL", "the netherlands": "NL", "españa": "ES", "italia": "IT", "united states of america": "US",
               "brasil": "BR", "méxico": "MX", "czech republic": "CZ", "schweiz": "CH", "österreich": "AT", "sverige": "SE", "danmark": "DK", "polska": "PL"})


def _address_country(place):
    """(country, how it is written: 'code' or 'name') when a comma-separated address ends in its country, else (None, None).
    'Berlin, BE, DE' is in Germany: BE is the state. ', DE' is Germany, not Delaware, unless the address goes on with the US."""
    segs = [s.strip() for s in place.split(",") if s.strip()]
    while len(segs) > 1 and _POSTCODE.match(segs[-1]):
        segs.pop()
    if len(segs) < 2 or re.fullmatch(r"[A-Z]{2}", segs[0]):   # "MK, RO, HR" is a list of countries
        return None, None
    last = segs[-1]
    if last in ISO3:
        return ISO3[last], "code"
    if last == "UK" or (re.fullmatch(r"[A-Z]{2}", last) and last in _ALL_ISO and (last not in US_STATES or last == "DE")):
        return ("GB" if last == "UK" else last), "code"
    if last.lower() in _NAMES:
        return _NAMES[last.lower()], "name"
    return None, None


def countries_in(text):
    """Return ordered unique ISO2 codes found in a location string."""
    found = []
    for place in _PLACE_SEP.split(text or ""):
        code, how = _address_country(place)
        segs = [s.strip() for s in place.split(",")]
        if how == "code" and not any(s.lower() in _NAMES for s in segs[:-1]):
            got = [code]
        elif how == "name":   # a list of towns may come before it, but two-letter parts are states
            got = _scan(", ".join(s for s in segs if not re.fullmatch(r"[A-Z]{2}", s)))
        else:
            got = [ISO3[place.strip()]] if place.strip() in ISO3 else _scan(place)
        found += [c for c in got if c not in found]
    if len(found) < 2 and text and _ISO_LIST_SEP.search(text):   # "DE / AT / CH"
        found += [c for c in _scan(text) if c not in found] if re.fullmatch(r"[A-Z]{2}(?:\s*[|/,;]\s*[A-Z]{2})+", text.strip()) else []
    return found


def _scan(text):
    """Every country a text names, by name, town, flag or two-letter code."""
    if not text:
        return []
    low = text.lower()
    found = []
    for a, b in _FLAG.findall(text):   # "🇺🇸 US", "🇯🇵 港区"
        code = chr(ord(a) - 0x1F1E6 + 65) + chr(ord(b) - 0x1F1E6 + 65)
        if code in _ALL_ISO and code not in found:
            found.append(code)
    for pat, code in _PAT:
        if code in found:
            continue
        if pat.search(low):
            # 'georgia' and 'ca' style ambiguity is avoided by not listing them as words
            found.append(code)

    # Pure ISO2 code list such as "MK | RO | HR | SK | BG" or "DE / AT / CH"
    parts = [p.strip() for p in _ISO_LIST_SEP.split(text.strip()) if p.strip()]
    if parts and all(len(p) == 2 and p.isupper() and (p in _ALL_ISO or p == "UK") for p in parts):
        for p in parts:
            code = "GB" if p == "UK" else p
            if code not in found:
                found.append(code)

    # Trailing or comma-separated 2-letter codes: "Playa Vista, CA or Remote", "Warsaw, PL", "München, Bayern, DE"
    for m in _COMMA_CODE.finditer(text):
        code = m.group(1)
        if code == "UK":
            if "GB" not in found:
                found.append("GB")
            continue
        if code in _ISO_ONLY:
            if code not in found:
                found.append(code)
            continue
        if code in US_STATES:
            # Skip ambiguous codes when the country with the same ISO2 (e.g. DE, CA, IN) or a European city is already present.
            if code in found:
                continue
            if code == "DE" and any(is_europe(c) for c in found):
                if "DE" not in found:
                    found.append("DE")
                continue
            if any(is_europe(c) for c in found) and "US" not in found and code in _ALL_ISO:
                if code not in found:
                    found.append(code)
                continue
            if "US" not in found:
                found.append("US")

    m_low = _TRAILING_LOW_ISO.search(text)
    if m_low:
        c = m_low.group(1).upper()
        c = "GB" if c == "UK" else c
        if c not in found:
            found.append(c)

    if any(_word_re(s).search(low) for s in US_STATE_NAMES) and "US" not in found:
        found.append("US")
    if "GB" in found and "IE" in found and "northern ireland" in low and "dublin" not in low and "republic" not in low:
        found.remove("IE")
    return found


def non_hu_subregions(text):
    """Return ordered list of non-Hungary European subregion labels (e.g. DACH, Nordics) found in text."""
    if not text:
        return []
    return [name for name, pat in NON_HU_SUBREGIONS if pat.search(text)]


def has_any(low, words):
    if not low:
        return False
    return any(_word_re(w).search(low) for w in words if w.strip())


def is_europe(code):
    return code in EUROPE


def label(code):
    return COUNTRY_NAMES.get(code, code)
