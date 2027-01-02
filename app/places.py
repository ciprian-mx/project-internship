"""Countries, groups of countries and cities: where a posting is, whether you want to go there, and whether you may work there.

Your list of places (My search, Where) can hold countries ("Germany", "US"), groups ("EU", "Nordics"), cities or any other
words that stand in a location ("Berlin", "Bavaria"), "Remote", and "Other" for everything else. The most exact entry
decides: with EU at "most of all" and France at "never", a job in Lyon is left out.
"""
import functools
import re

from .util import fold

# name: (code, other names of the country, cities and regions). Patterns are matched on lower case text without accents.
COUNTRIES = {
    "Switzerland": ("CH", r"schweiz|suisse|svizzera|swiss", r"zurich|geneva|geneve|genf|lausanne|basel|allschwil|bern|lugano|zug|baar|rotkreuz|winterthur|st\.? gallen|lucerne|luzern|neuchatel|fribourg|tolochenaz|schlieren|ruschlikon"),
    "Romania": ("RO", r"rumania|roumanie", r"bucharest|bucuresti|cluj(?:-napoca)?|iasi|timisoara|brasov|craiova|sibiu|oradea|constanta|ploiesti|botosani|suceava|galati|t[ai]rgu[- ]mures|pitesti|arad|bacau|baia mare|satu mare|braila|buzau|bistrita|"
                      r"alba iulia|deva|hunedoara|drobeta|focsani|vaslui|piatra[- ]neamt|tulcea|slatina|targoviste|targu[- ]jiu|resita|zalau|miercurea ciuc|sfantu gheorghe|ramnicu[- ]valcea|slobozia|calarasi|giurgiu|otopeni|voluntari|mioveni"),
    "Germany": ("DE", r"deutschland|allemagne|alemania", r"berlin|munich|munchen|muenchen|hamburg|frankfurt|stuttgart|cologne|koln|dusseldorf|duesseldorf|leipzig|nuremberg|nurnberg|nuernberg|hannover|hanover|bremen|bonn|aachen|heidelberg|tubingen|"
                      r"karlsruhe|dresden|darmstadt|mannheim|walldorf|jena|potsdam|freiburg|ulm|augsburg|dortmund|essen|bochum|munster|bielefeld|ingolstadt|wolfsburg|regensburg|erlangen|kaiserslautern|saarbrucken|leverkusen|ludwigshafen|"
                      r"bavaria|bayern|hessen|sachsen|baden-wurttemberg|nordrhein-westfalen|kiel|rostock|magdeburg|mainz|wiesbaden|garching|gutersloh|friedrichshafen|renningen|reutlingen"),
    "France": ("FR", r"frankreich|francia", r"paris|lyon|grenoble|sophia antipolis|toulouse|marseille|lille|nantes|bordeaux|rennes|strasbourg|montpellier|carros|ile-de-france|la defense|levallois\w*|boulogne-billancourt|saclay|massy|velizy\w*|clermont-ferrand|aix-en-provence|dijon|angers|reims|metz|nancy"),
    "Netherlands": ("NL", r"the netherlands|nederland|holland|pays-bas|niederlande", r"amsterdam|eindhoven|veldhoven|delft|utrecht|rotterdam|the hague|den haag|leiden|groningen|nijmegen|enschede|tilburg|hilversum|maastricht|haarlem|almere|breda|arnhem|wageningen|hoofddorp|schiphol"),
    "Ireland": ("IE", r"republic of ireland|irland", r"dublin|cork|galway|limerick|waterford|kilkenny|dundalk|athlone"),
    "Spain": ("ES", r"espana|espagne|spanien", r"madrid|barcelona|valencia|malaga|sevilla|seville|bilbao|zaragoza|alicante|palma(?: de mallorca)?|murcia|granada|valladolid|san sebastian|vigo|a coruna"),
    "Italy": ("IT", r"italia|italie|italien", r"milan|milano|milanese|rome|roma|turin|torino|bologna|florence|firenze|pisa|trento|naples|napoli|padova|padua|genoa|genova|verona|venice|venezia|trieste|modena|parma|maranello|bari|catania|brescia|bergamo"),
    "Poland": ("PL", r"polska|pologne|polen", r"warsaw|warszawa|krakow|cracow|wroclaw|gdansk|gdynia|poznan|lodz|katowice|lublin|szczecin|bydgoszcz|rzeszow"),
    "Belgium": ("BE", r"belgique|belgie|belgien", r"brussels|bruxelles|brussel|leuven|ghent|gent|antwerp|antwerpen|liege|namur|mechelen|bruges|brugge|hasselt|zaventem|louvain-la-neuve"),
    "Austria": ("AT", r"osterreich|oesterreich|autriche", r"vienna|wien|graz|linz|salzburg|innsbruck|klagenfurt|elsbethen|villach|dornbirn|leoben"),
    "Denmark": ("DK", r"danmark|danemark", r"copenhagen|kobenhavn|aarhus|odense|billund|aalborg|esbjerg|lyngby|ballerup|bagsvaerd"),
    "Sweden": ("SE", r"sverige|suede|schweden", r"stockholm|gothenburg|goteborg|malmo|lund|uppsala|linkoping|sodertalje|vasteras|orebro|umea|lulea|solna|kista|helsingborg|jonkoping"),
    "Finland": ("FI", r"suomi|finlande|finnland", r"helsinki|espoo|tampere|turku|oulu|vantaa|jyvaskyla|lahti|kuopio"),
    "Norway": ("NO", r"norge|norvege|norwegen", r"oslo|bergen|trondheim|stavanger|tromso|kristiansand|kongsberg|lysaker|fornebu"),
    "Iceland": ("IS", r"island(?=\W*$)", r"reykjavik"),
    "Liechtenstein": ("LI", r"", r"vaduz|schaan"),
    "Portugal": ("PT", r"", r"lisbon|lisboa|porto|braga|coimbra|aveiro|faro|oeiras|setubal|leiria"),
    "Czechia": ("CZ", r"czech republic|czech|ceska republika|tschechien", r"prague|praha|brno|ostrava|plzen|pilsen|olomouc|mlada boleslav"),
    "Slovakia": ("SK", r"slovensko|slovak republic", r"bratislava|kosice|zilina"),
    "Slovenia": ("SI", r"slovenija", r"ljubljana|maribor"),
    "Croatia": ("HR", r"hrvatska|kroatien", r"zagreb|rijeka|osijek|zadar|dubrovnik"),
    "Estonia": ("EE", r"eesti", r"tallinn|tartu"),
    "Latvia": ("LV", r"latvija", r"riga"),
    "Lithuania": ("LT", r"lietuva", r"vilnius|kaunas|klaipeda"),
    "Luxembourg": ("LU", r"luxemburg", r"capellen|esch-sur-alzette|belval"),
    "Greece": ("GR", r"hellas|ellada|griechenland", r"athens|athina|thessaloniki|patras|heraklion"),
    "Hungary": ("HU", r"magyarorszag|ungarn", r"budapest|debrecen|szeged|gyor"),
    "Bulgaria": ("BG", r"bulgarie", r"sofia|plovdiv|varna|burgas"),
    "Cyprus": ("CY", r"", r"nicosia|limassol|larnaca"),
    "Malta": ("MT", r"", r"valletta|sliema|st\.? julian'?s|msida"),
    "UK": ("GB", r"united kingdom|uk|u\.k\.|great britain|britain|(?<!new )england|scotland|wales|northern ireland|gbr", r"london|edinburgh|manchester|bristol|oxford|belfast|glasgow|leeds|cambridge,? (?:uk|england|cambs|cambridgeshire|united kingdom)|reading,? (?:uk|england|berkshire)|"
                   r"birmingham,? (?:uk|england|west midlands)|sheffield|newcastle(?: upon tyne)?(?!,? (?:nsw|australia))|cardiff|nottingham|liverpool|southampton|coventry|milton keynes|aberdeen|swindon|guildford|slough|warwick|leicester|brighton|farnborough|stevenage"),
    "Serbia": ("RS", r"srbija", r"belgrade|beograd|novi sad|nis(?=,|$)"),
    "Ukraine": ("UA", r"ukraina", r"kyiv|kiev|lviv|kharkiv|odesa|odessa|dnipro"),
    "Moldova": ("MD", r"republic of moldova", r"chisinau|balti"),
    "Albania": ("AL", r"shqiperia", r"tirana"),
    "North Macedonia": ("MK", r"macedonia", r"skopje"),
    "Bosnia and Herzegovina": ("BA", r"bosnia", r"sarajevo|banja luka"),
    "Montenegro": ("ME", r"crna gora", r"podgorica"),
    "Kosovo": ("XK", r"", r"pristina|prishtina"),
    "Belarus": ("BY", r"", r"minsk"),
    "Russia": ("RU", r"russian federation", r"moscow|saint petersburg|st\.? petersburg|novosibirsk"),
    "Turkey": ("TR", r"turkiye|turquie", r"istanbul|ankara|izmir|antalya|bursa"),
    "Georgia (country)": ("GE", r"sakartvelo|republic of georgia", r"tbilisi|batumi"),
    "Armenia": ("AM", r"", r"yerevan"),
    "Azerbaijan": ("AZ", r"", r"baku"),
    "US": ("US", r"united states(?: of america)?|usa|u\.s\.a?\.?|us|america|etats-unis", r"new york(?: city)?|nyc|brooklyn|manhattan|san francisco|sf|bay area|silicon valley|seattle|bellevue|redmond|kirkland|boston|chicago|austin|mountain view|palo alto|menlo park|sunnyvale|santa clara|cupertino|"
                  r"los angeles|san diego|san jose|san mateo|south san francisco|oakland|berkeley|irvine|santa monica|el segundo|denver|boulder|atlanta|houston|dallas|philadelphia|pittsburgh|detroit|ann arbor|minneapolis|miami|orlando|tampa|phoenix|portland|salt lake city|"
                  r"raleigh|durham|charlotte|nashville|st\.? louis|baltimore|washington,? d\.?c\.?|arlington|cincinnati|columbus|cleveland|indianapolis|kansas city|las vegas|"
                  r"california|texas|washington|massachusetts|illinois|colorado|virginia|pennsylvania|new jersey|florida|michigan|ohio|oregon|arizona|utah|minnesota|maryland|north carolina|tennessee|missouri|wisconsin|connecticut|indiana|nevada|new mexico|new england"),
    "Canada": ("CA", r"", r"toronto|montreal|vancouver|waterloo|ottawa|calgary|edmonton|quebec|ontario|british columbia|alberta|halifax|winnipeg|mississauga|markham|kitchener|burnaby|victoria,? (?:bc|b\.c\.)|london,? on(?:tario)?|hamilton,? on(?:tario)?"),
    "Mexico": ("MX", r"(?<!new )mexico", r"mexico city|ciudad de mexico|cdmx|guadalajara|monterrey|tijuana|queretaro"),
    "Brazil": ("BR", r"brasil", r"sao paulo|rio de janeiro|belo horizonte|curitiba|porto alegre|florianopolis|campinas|recife|brasilia"),
    "Argentina": ("AR", r"", r"buenos aires|cordoba,? argentina|rosario|mendoza"),
    "Chile": ("CL", r"", r"santiago(?: de chile)?|valparaiso"),
    "Colombia": ("CO", r"", r"bogota|medellin|cali(?=,|$)|barranquilla"),
    "Peru": ("PE", r"", r"lima(?!,? (?:oh|ohio))"),
    "Uruguay": ("UY", r"", r"montevideo"),
    "Costa Rica": ("CR", r"", r"heredia|san jose,? costa rica"),
    "Ecuador": ("EC", r"", r"quito|guayaquil"),
    "Panama": ("PA", r"", r"panama city,? panama"),
    "Puerto Rico": ("PR", r"", r"san juan"),
    "India": ("IN", r"bharat", r"bangalore|bengaluru|hyderabad|pune|chennai|gurgaon|gurugram|noida|mumbai|new delhi|delhi|kolkata|ahmedabad|jaipur|kochi|coimbatore|trivandrum|thiruvananthapuram"),
    "China": ("CN", r"prc", r"beijing|shanghai|shenzhen|guangzhou|hangzhou|chengdu|nanjing|suzhou|wuhan|xi'?an"),
    "Hong Kong": ("HK", r"", r"kowloon"),
    "Taiwan": ("TW", r"", r"taipei|hsinchu|taichung|tainan"),
    "Japan": ("JP", r"nippon", r"tokyo|osaka|kyoto|yokohama|fukuoka|nagoya|sapporo"),
    "South Korea": ("KR", r"korea|republic of korea", r"seoul|busan|pangyo|daejeon|incheon|suwon"),
    "Singapore": ("SG", r"", r""),
    "Malaysia": ("MY", r"", r"kuala lumpur|penang|johor|cyberjaya|petaling jaya"),
    "Thailand": ("TH", r"", r"bangkok|chiang mai"),
    "Vietnam": ("VN", r"viet nam", r"ho chi minh(?: city)?|hanoi|da nang"),
    "Indonesia": ("ID", r"", r"jakarta|bandung|bali|surabaya"),
    "Philippines": ("PH", r"", r"manila|makati|taguig|cebu|quezon city"),
    "Pakistan": ("PK", r"", r"karachi|lahore|islamabad"),
    "Bangladesh": ("BD", r"", r"dhaka"),
    "Sri Lanka": ("LK", r"", r"colombo"),
    "Nepal": ("NP", r"", r"kathmandu"),
    "Kazakhstan": ("KZ", r"", r"almaty|astana"),
    "Uzbekistan": ("UZ", r"", r"tashkent"),
    "Israel": ("IL", r"", r"tel aviv(?:-yafo)?|haifa|jerusalem|herzliya|ramat gan|petah tikva|ra'?anana|yokneam|be'?er sheva"),
    "United Arab Emirates": ("AE", r"uae|u\.a\.e\.|emirates", r"dubai|abu dhabi|sharjah"),
    "Saudi Arabia": ("SA", r"ksa|saudi", r"riyadh|jeddah|dhahran|neom"),
    "Qatar": ("QA", r"", r"doha"),
    "Kuwait": ("KW", r"", r""),
    "Bahrain": ("BH", r"", r"manama"),
    "Oman": ("OM", r"", r"muscat"),
    "Jordan": ("JO", r"", r"amman"),
    "Lebanon": ("LB", r"", r"beirut"),
    "Egypt": ("EG", r"", r"cairo|alexandria,? egypt|giza"),
    "Morocco": ("MA", r"maroc", r"casablanca|rabat|marrakech|tangier"),
    "Tunisia": ("TN", r"tunisie", r"tunis|sfax|sousse"),
    "Algeria": ("DZ", r"algerie", r"algiers|oran"),
    "Nigeria": ("NG", r"", r"lagos|abuja|ibadan"),
    "Kenya": ("KE", r"", r"nairobi|mombasa"),
    "Ghana": ("GH", r"", r"accra|kumasi"),
    "Ethiopia": ("ET", r"", r"addis ababa"),
    "Rwanda": ("RW", r"", r"kigali"),
    "Uganda": ("UG", r"", r"kampala"),
    "Tanzania": ("TZ", r"", r"dar es salaam"),
    "Senegal": ("SN", r"", r"dakar"),
    "South Africa": ("ZA", r"", r"cape town|johannesburg|pretoria|durban|stellenbosch"),
    "Australia": ("AU", r"", r"sydney|melbourne|brisbane|perth|adelaide|canberra|hobart|gold coast|newcastle,? (?:nsw|australia)"),
    "New Zealand": ("NZ", r"aotearoa", r"auckland|wellington|christchurch|dunedin|hamilton,? new zealand"),
}

EU = ("Germany", "France", "Netherlands", "Ireland", "Spain", "Italy", "Poland", "Belgium", "Austria", "Denmark", "Sweden", "Finland", "Portugal", "Czechia", "Slovakia", "Slovenia", "Croatia", "Estonia", "Latvia", "Lithuania",
      "Luxembourg", "Greece", "Hungary", "Bulgaria", "Cyprus", "Malta", "Romania")
EEA = EU + ("Norway", "Iceland", "Liechtenstein")  # the same right to work, so "EU" means all of them here
GROUPS = {
    "DACH": ("Germany", "Austria", "Switzerland", "Liechtenstein"),
    "Benelux": ("Belgium", "Netherlands", "Luxembourg"),
    "Baltics": ("Estonia", "Latvia", "Lithuania"),
    "Nordics": ("Denmark", "Sweden", "Norway", "Finland", "Iceland"),
    "EU": EEA,
    "Europe": EEA + ("Switzerland", "UK", "Serbia", "Ukraine", "Moldova", "Albania", "North Macedonia", "Bosnia and Herzegovina", "Montenegro", "Kosovo", "Belarus", "Russia", "Turkey", "Georgia (country)", "Armenia", "Azerbaijan"),
    "North America": ("US", "Canada", "Mexico"),
    "Latin America": ("Mexico", "Brazil", "Argentina", "Chile", "Colombia", "Peru", "Uruguay", "Costa Rica", "Ecuador", "Panama", "Puerto Rico"),
    "Asia": ("India", "China", "Hong Kong", "Taiwan", "Japan", "South Korea", "Singapore", "Malaysia", "Thailand", "Vietnam", "Indonesia", "Philippines", "Pakistan", "Bangladesh", "Sri Lanka", "Nepal", "Kazakhstan", "Uzbekistan"),
    "Middle East": ("United Arab Emirates", "Saudi Arabia", "Qatar", "Kuwait", "Bahrain", "Oman", "Israel", "Jordan", "Lebanon", "Turkey", "Egypt"),
    "Africa": ("Egypt", "Morocco", "Tunisia", "Algeria", "Nigeria", "Kenya", "Ghana", "Ethiopia", "Rwanda", "Uganda", "Tanzania", "Senegal", "South Africa"),
    "Oceania": ("Australia", "New Zealand"),
}
GROUP_NAMES = (("EU", r"european union|eu(?!-)|eea|e\.u\."), ("DACH", r"dach"), ("Benelux", r"benelux"), ("Nordics", r"nordics?|scandinavia"), ("Baltics", r"baltics?"), ("Europe", r"europe|emea|europa"),
               ("North America", r"north america|amer"), ("Latin America", r"latin america|latam|south america"), ("Middle East", r"middle east|mena"), ("Asia", r"asia|apac|southeast asia"), ("Africa", r"africa"), ("Oceania", r"oceania|anz"))
CODES = {code: name for name, (code, _, _) in COUNTRIES.items()}
CODES["UK"] = "UK"
US_STATES = set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split())
CA_PROVINCES = set("ON QC BC AB MB NS NB SK NL PE".split())
SHOW = {"US": "United States", "UK": "United Kingdom", "EU": "European Union and EEA", "Other": "Anywhere else", "Remote": "Remote", "DACH": "Germany, Austria and Switzerland", "Georgia (country)": "Georgia"}
IN_TEXT = {"US": "the US", "UK": "the UK", "EU": "the EU", "Netherlands": "the Netherlands", "Other": "this country", "Remote": "your own country", "United Arab Emirates": "the United Arab Emirates", "Philippines": "the Philippines",
           "Nordics": "the Nordics", "Baltics": "the Baltics", "Middle East": "the Middle East", "Georgia (country)": "Georgia", "Czechia": "Czechia"}

_word = lambda pattern: re.compile(r"(?<![a-z0-9])(?:%s)(?![a-z0-9])" % pattern)
_NAMED = [(name, _word("|".join(x for x in (re.escape(fold(name)) if name not in ("Georgia (country)", "US", "UK", "Mexico") else "", other) if x))) for name, (_, other, _) in COUNTRIES.items()]
_CITIES = [(name, _word(cities)) for name, (_, _, cities) in COUNTRIES.items() if cities]
_GROUPS = [(name, _word(rx)) for name, rx in GROUP_NAMES]
REMOTE = re.compile(r"remote|anywhere|home[- ]?office|work from home|teletravail|worldwide|distributed team|smart working")
BARE = re.compile(r"^\W*(?:(?:fully|100%|remote|hybrid|on-?site|in[- ]office|flexible|anywhere|worldwide|multiple|various|global|locations?|or|and|optional|friendly|first|possible|only)\b\W*)+$")


def country_of(loc):
    """The country (or group of countries) that a location names, or "" when it names none."""
    loc = loc or ""
    low = fold(loc)
    if not low.strip():
        return ""
    named = [name for name, rx in _NAMED if rx.search(low)]
    town = re.match(r"^[^,]+,\s*([A-Z]{2})$", loc.strip())
    if named and not (town and town.group(1) in US_STATES and COUNTRIES[named[0]][0] != town.group(1)):  # "Holland, MI" and "Lebanon, PA" are towns
        return named[0]
    last = re.match(r"^[^,]+,[^,]+,\s*([A-Z]{2})$", loc.strip())
    if last and last.group(1) in CODES and last.group(1) not in US_STATES:  # "Arad, AR, RO": the country stands last, and AR is not Arkansas
        return CODES[last.group(1)]
    parts = [x for x in re.split(r"[\s,;/()|\-]+", loc) if x]
    code = next((x for x in parts[1:] if x in US_STATES or x in CA_PROVINCES), "") if len(parts) > 1 else ""
    cities = [name for name, rx in _CITIES if rx.search(low)]
    if code:
        same = next((c for c in cities if COUNTRIES[c][0] == code), "")  # "Munich, DE" is not in Delaware, "Tel Aviv, IL" not in Illinois
        if same:
            return same
        if re.search(r"milano,? mi\b|modena,? mo\b|catania,? ct\b", low):  # Italian provinces
            return "Italy"
        if code == "DE" and not re.search(r"wilmington|newark|dover|lewes", low):
            return "Germany"
        if code in CA_PROVINCES and code not in US_STATES and (re.search(r",\s*%s\b" % code, loc) or "Canada" in cities):
            return "Canada"
        if code in US_STATES and re.search(r"[,\-(/|]\s*%s\b" % code, loc):
            return "US"
    if cities:
        return cities[0]
    group = next((name for name, rx in _GROUPS if rx.search(low)), "")
    if group:
        return group
    if parts and (len(parts) > 1 or len(loc.strip()) == 2):
        for x in (parts[-1], parts[0]):  # "Remote - DE", "IE-Shannon"
            if x in CODES:
                return CODES[x]
    return "US" if loc.strip() in US_STATES else ""  # "NY", "LA"


def city(text, start=False):
    """(its name as the text has it, in lower case, and its country) for the first city of a text that the app knows; with start only one at the very beginning."""
    low = fold(text)
    found = [(m.start(), -len(m.group(0)), m.group(0), name) for name, rx in _CITIES for m in [rx.match(low) if start else rx.search(low)] if m]
    return min(found)[2:] if found else ("", "")


def named_in(sentence):
    """The countries that a sentence names, or the EU. The "us" in "tell us" is not the United States."""
    low = fold(re.sub(r"\bus\b", " ", sentence or ""))
    return [name for name, rx in _NAMED if rx.search(low)] or (["EU"] if re.search(r"\bE\.?U\b|\bEEA\b|European (?:Union|Economic Area)", sentence or "") else [])


def is_remote(loc):
    return bool(REMOTE.search(fold(loc)))


def groups_of(country):
    """The groups a country belongs to, the smallest first."""
    return sorted((g for g, members in GROUPS.items() if country in members), key=lambda g: len(GROUPS[g]))


def canonical(name):
    """The name used here for what somebody typed: "Deutschland" is Germany, "usa" is US. A city stays as it was typed."""
    text = re.sub(r"\s+", " ", str(name or "")).strip()[:60]
    low = fold(text)
    if not low:
        return ""
    for key, shown in list(SHOW.items()) + [(k, k) for k in list(COUNTRIES) + list(GROUPS)]:
        if low in (fold(key), fold(shown)):
            return key
    if low in ("elsewhere", "anywhere", "everywhere", "world", "worldwide", "other countries"):
        return "Other"
    if low in ("remote work", "home office", "work from home"):
        return "Remote"
    for key, rx in _NAMED + _GROUPS:
        m = rx.match(low)
        if m and m.end() == len(low):
            return key
    if len(text) == 2 and text.upper() in CODES:
        return CODES[text.upper()]
    return text


def label(key):
    return SHOW.get(key, key)


def in_text(key):
    return IN_TEXT.get(key, key or "this country")


# Postings call these cities by one name or the other, in lower case without accents.
TWO_NAMES = [x.split("|") for x in (
    "bucharest|bucuresti|bukarest", "cluj|cluj-napoca|cluj napoca", "munich|munchen|muenchen", "cologne|koln|koeln", "nuremberg|nurnberg|nuernberg", "dusseldorf|duesseldorf", "hanover|hannover", "vienna|wien",
    "zurich|zuerich", "geneva|geneve|genf", "lucerne|luzern", "bern|berne", "basel|basle", "prague|praha", "warsaw|warszawa", "krakow|cracow", "milan|milano", "rome|roma", "turin|torino", "florence|firenze",
    "venice|venezia", "naples|napoli", "lisbon|lisboa", "seville|sevilla", "copenhagen|kobenhavn", "gothenburg|goteborg|goeteborg", "brussels|bruxelles|brussel", "antwerp|antwerpen", "ghent|gent", "leuven|louvain",
    "the hague|den haag", "athens|athina", "belgrade|beograd", "new york|new york city|nyc", "san francisco|sf bay area|bay area", "bangalore|bengaluru")]


@functools.lru_cache(512)
def _named(key):
    low = fold(key).strip()
    names = next((x for x in TWO_NAMES if low in x), [low])
    return re.compile(r"(?<![a-z0-9])(?:%s)(?![a-z0-9])" % "|".join(re.escape(x) for x in sorted(names, key=len, reverse=True)))


def names_city(loc, key):
    """Whether a location names a city or another word of your list, also by its other name: "Bucharest" is "București" too."""
    return bool(_named(key).search(fold(loc)))


def _own_words(wish):
    """Entries of your list that are neither a country nor a group: cities, regions, anything else."""
    return [k for k in wish if k not in COUNTRIES and k not in GROUPS and k not in ("Remote", "Other")]


def decide(loc, wish, may_work=None):
    """The entry of your list that decides about one location. With an empty list this is the country itself."""
    low, country, remote = fold(loc), country_of(loc), is_remote(loc)
    options = []
    exact = [k for k in _own_words(wish) if names_city(loc, k)]
    if exact:
        options.append(max(exact, key=lambda k: wish[k]))
    elif country in wish:
        options.append(country)
    elif country in GROUPS:  # "Europe" can mean every place of your list that lies in Europe
        inside = [k for k in wish if wish[k] and (k in GROUPS[country] or (k in GROUPS and set(GROUPS[k]) <= set(GROUPS[country])))]
        options.append(max(inside, key=lambda k: (wish[k], k in GROUPS)) if inside and not remote else country)
    elif country:
        options.append(next((g for g in groups_of(country) if g in wish), "Other" if wish else country))
    if remote and (not country or country in GROUPS or may_work is None or may_work(country) is not False):
        # Remote work inside one country is only open to people who may work there.
        if not country or country in GROUPS or may_work is not None:
            options.append("Remote")
    if not options:
        options.append("Other")
    return max(options, key=lambda k: wish.get(k, 0))


def best_region(locations, wish, may_work=None):
    """The entry of your list that you want most among a posting's locations. wish: {place: 0..3}."""
    places = [x for x in locations or [] if x]
    # A bare "Remote" next to "Toronto, Canada" means remote work inside Canada.
    named = [x for x in places if not BARE.match(fold(x))]
    found = [decide(x, wish or {}, may_work) for x in named or places] or ["Other"]
    order = list(wish or {})
    return max(found, key=lambda k: ((wish or {}).get(k, 0), -order.index(k) if k in order else -99))


def split(location):
    """The locations inside one line of text, as the list of matches keeps them."""
    return [x.strip() for x in re.sub(r"\s*\+\d+ more$", "", location or "").split(";") if x.strip()]


def where(x):
    """The country of a match or an application, or its place in your list when no country is named."""
    if x.get("country"):
        return x["country"]
    region = x.get("region") or ""
    home = region if region in COUNTRIES or region in GROUPS else country_of(region) or region
    found = [c for c in map(country_of, split(x.get("location"))) if c]
    return ([c for c in found if c == home or home in groups_of(c)] or found or [home])[0]


def region_of(x, profile):
    """The entry of your list of places that an application or a match belongs to, also after you changed the list."""
    wish = (profile.get("search") or {}).get("regions") or {}
    if x.get("region") and (not wish or x["region"] in wish):
        return x["region"]
    return best_region(split(x.get("location")), wish, may_work(profile))


# ---------------------------------------------------------------- the right to work
FREE = (set(EEA) | {"Switzerland"}, {"UK", "Ireland"}, {"Australia", "New Zealand"})  # citizens may work in all countries of the same set
VISA = {"US": "Not yet, I would need a J-1 intern visa", "Canada": "Not yet, I would need a work permit"}


def citizenships(profile):
    c = (profile.get("person") or {}).get("citizenship") or []
    return [canonical(x) for x in (c if isinstance(c, list) else re.split(r"[,;/]", str(c))) if str(x).strip()]


def rights(profile, place):
    """{"ok": True, False or None when it is not known, "right": answer for a form, "sponsorship": "Yes" or "No"}.

    What you wrote yourself (My details, Right to work) comes first, the more exact place before the wider one."""
    own = profile.get("work") or {}
    country = place if place in COUNTRIES or place in GROUPS else country_of(place)
    for key in [place, country] + groups_of(country):
        entry = own.get(key)
        if isinstance(entry, dict) and entry.get("ok") is not None:
            ok = bool(entry["ok"])
            return {"ok": ok, "right": entry.get("right") or ("Yes" if ok else "Not yet, I would need a visa"), "sponsorship": entry.get("sponsorship") or ("No" if ok else "Yes"), "mine": True}
    mine = citizenships(profile)
    if not mine or not country or place in ("Remote", "Other"):
        return {"ok": None, "right": "", "sponsorship": ""}
    if country in mine:
        return {"ok": True, "right": "Yes, I am a citizen", "sponsorship": "No"}
    members = set(GROUPS.get(country, (country,)))
    for free in FREE:
        if members <= free and free & set(mine):
            eu = set(mine) & set(EEA)
            text = "Yes, as an EU citizen (the employer registers the permit)" if country == "Switzerland" and eu else "Yes, I am an EU citizen" if eu and members <= set(EEA) | {"Switzerland"} else "Yes, as a citizen of %s" % in_text(sorted(free & set(mine))[0])
            return {"ok": True, "right": text, "sponsorship": "No"}
    if country in GROUPS:
        return {"ok": None, "right": "", "sponsorship": ""}
    return {"ok": False, "right": VISA.get(country, "Not yet, I would need a visa"), "sponsorship": "Yes"}


def may_work(profile):
    """A function that says whether you may work in a country, for best_region()."""
    return lambda country: rights(profile, country)["ok"]


def options():
    """What the settings page offers when you type a place, and how a place reads in a sentence."""
    return {"countries": [[k, label(k)] for k in sorted(COUNTRIES, key=label)], "groups": [[k, label(k)] for k in GROUPS], "in_text": [[k, v] for k, v in IN_TEXT.items() if v.startswith("the ")]}
