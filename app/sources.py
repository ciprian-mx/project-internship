"""Where the search looks. Nothing here needs a login.

CATALOG names every source: community lists on GitHub, the monthly "Who is hiring?" thread on Hacker
News, the public search of a few job sites, and the job boards of single companies (boards.py). A source
is used when it covers a place and a kind of work that you want; the settings page can switch each one on
or off. Every loader returns a list of plain dicts made by post().
"""
import datetime as dt
import json
import re
from urllib.parse import quote

from . import fields, places
from .boards import _date, day, from_table, lever_text, post, raw_address, read_board, read_boards, with_remote  # noqa: F401 (used by other modules)
from .net import AGENT, BROWSER, MB, fetch, fetch_page  # noqa: F401
from .util import Crew, strip_html

RAW = "https://raw.githubusercontent.com/"
YC_ALL = RAW + "yc-oss/api/main/companies/all.json"
YC_HIRING = RAW + "yc-oss/api/main/companies/hiring.json"
# Lists that hold nothing but internships, also when a title does not say so.
LISTS = ("SimplifyJobs", "CSCareers list", "SpeedyApply", "SpeedyApply AI", "Notify lists", "Canadian tech list", "Jobright")


# ---------------------------------------------------------------- community lists on GitHub
def from_listings(name, text):
    """The JSON behind the lists of SimplifyJobs and of those who copied their format."""
    out = []
    for x in json.loads(text):
        if not x.get("active", True) or not x.get("is_visible", True):
            continue
        out.append(post(x.get("company_name"), x.get("title"), x.get("locations") or [], x.get("url"), day(x.get("date_posted")), name,
                        terms=x.get("terms") or [], category=x.get("category") or "", degrees=x.get("degrees") or [],
                        sponsorship=x.get("sponsorship") or ""))
    return out


def _listing(name, address):
    return lambda c: from_listings(name, fetch(RAW + address.format(year=c.year)))


def _speedy(name, address):
    return lambda c: from_table(name, fetch(RAW + address.format(year=c.year)), c.today, ["Summer %d" % c.year])


# Notify publishes one list for each group of fields, outside the US and in the US.
NOTIFY = [("business-finance-internships-international", "world", {"finance", "consulting", "marketing", "sales", "operations", "people", "law", "product", "data"}),
          ("engineering-internships-international", "world", {"mechanical", "hardware", "civil", "energy", "life", "research"}),
          ("tech-internships-international", "world", {"software", "ml", "data", "security", "hardware", "product", "design", "research"}),
          ("business-finance-internships-us", "us", {"finance", "consulting", "product"}), ("marketing-internships-us", "us", {"marketing", "sales", "media", "design"}),
          ("operations-hr-internships-us", "us", {"operations", "people", "law"}), ("engineering-internships-us", "us", {"mechanical", "hardware", "energy"}),
          ("civil-engineering-research-internships-us", "us", {"civil", "life", "research"}), ("data-science-internships-us", "us", {"data", "ml", "research"}),
          ("tech-internships-us", "us", {"software", "security", "ml", "product"})]


def _notify(c):
    files, positions = [], fields.positions(c.prefs)
    areas = [a for a in ("world", "us") if (a == "us" and c.wants_place("US")) or (a == "world" and c.wants_place(*[k for k in places.COUNTRIES if k != "US"]))]
    if positions & {"internship", "coop", "placement"}:
        if "summer" in c.terms:
            files += [("summer-%d-%s" % (c.year, name), ["Summer %d" % c.year]) for name, area, about in NOTIFY if area in areas and about & c.fields]
        if c.terms - {"summer"}:
            files += [("off-season-%d-internships-%s" % (c.year, "us" if a == "us" else "international"), []) for a in areas]
    if "graduate" in positions:
        files += [("new-grad-%d-jobs-%s" % (c.year, "us" if a == "us" else "international"), []) for a in areas]
    return _all_of([lambda f=f, t=t: from_table("Notify lists", fetch(RAW + "notify-careers/%s/main/README.md" % f), c.today, t) for f, t in files])


JOBRIGHT = {"design": ("Design", "Art"), "education": ("Education",), "law": ("Legal",), "people": ("HR",), "marketing": ("Marketing",), "sales": ("Sales",), "finance": ("Account",),
            "consulting": ("Consultant", "Business-Analyst"), "product": ("Product-Management",), "operations": ("Management", "Support"), "data": ("Data-Analysis",), "mechanical": ("Engineer",)}


def _jobright(c):
    """New internships of the last seven days in the US, one list for each field."""
    names = [n for f, all_names in JOBRIGHT.items() if f in c.fields for n in all_names]

    def load(name):
        for year in (c.year, c.year - 1):
            try:
                return from_table("Jobright", fetch(RAW + "jobright-ai/%d-%s-Internship/master/README.md" % (year, name)), c.today)
            except OSError as e:
                if getattr(e, "code", 0) != 404 or year < c.year:
                    raise
        return []
    return _all_of([lambda n=n: load(n) for n in names])


def _all_of(loaders):
    """One list made of several files; it fails only when none of them can be read."""
    out, problem = [], None
    for _, posts, error in Crew(lambda load: load(), loaders, 4):
        out, problem = out + (posts or []), error or problem
    if problem and not out:
        raise problem
    return out


# ---------------------------------------------------------------- Hacker News
ROLE_WORD = re.compile(r"engineer|developer|scientist|research|software|machine learning|\bml\b|\bai\b|data|backend|frontend|full[- ]?stack|design|product|marketing", re.I)
HN_PLACE = re.compile(r"remote|on-?site|hybrid|\bsf\b|bay area|emea", re.I)


def _hn_place(piece):
    """The place in one part of a headline there. "Onsite (hybrid: remote on some days)" is not a remote job."""
    piece = re.sub(r"(?i)^\s*interns?\s*[,:;-]?\s*", "", re.sub(r"\[([^\]]*)\]\([^)]*\)?", r"\1", piece))
    if re.match(r"(?i)\W*(on-?site|hybrid|in[- ](person|office))\b(?!\s*(/|or\b))", piece):
        piece = re.sub(r"\([^)]*\)?", " ", piece)
    if len(piece) > 60:
        piece = re.split(r"(?<=\))|(?<=[a-z])[.!] ", piece)[0]
    return re.sub(r"\s+", " ", piece).strip()[:80]


def from_hacker_news(season):
    """Posts in the latest "Ask HN: Who is hiring?" thread that mention internships."""
    d = json.loads(fetch("https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&hitsPerPage=10", 20))
    story = next((h for h in d.get("hits", []) if (h.get("title") or "").lower().startswith("ask hn: who is hiring")), None)
    if not story:
        return []
    out = []
    for c in json.loads(fetch("https://hn.algolia.com/api/v1/items/%s" % story["objectID"], 60)).get("children") or []:
        text = strip_html(c.get("text") or "")
        if not re.search(r"\bintern(s|ship|ships)?\b", text, re.I):
            continue
        parts = [x.strip() for x in text.split("\n")[0][:300].split("|") if x.strip()]
        if not parts:
            continue
        roles = [x for x in parts[1:] if re.search(r"intern", x, re.I) and ROLE_WORD.search(x)]
        where = [_hn_place(x) for x in parts[1:] if HN_PLACE.search(x) or (len(x) < 60 and places.country_of(x))][:3]
        if not where and re.search(r"\bremote\b", text, re.I):
            where = ["Remote"]
        out.append(post(parts[0][:80], roles[0][:120] if roles else "Internship (see post)", where,
                        "https://news.ycombinator.com/item?id=%s" % c["id"], (c.get("created_at") or "")[:10], "Hacker News",
                        terms=["Summer %s" % season], hn=True, intern=True, text=text))
    return out


# ---------------------------------------------------------------- job sites with a public search
INTERNS = {"internship", "coop", "placement"}


def _is_position(title, extra=""):
    return bool(fields.position_of(title)) or bool(re.search(r"\bintern(ship)?\b|praktik|werkstudent|working student|trainee", extra or "", re.I))


def from_amazon(c):
    """Every internship at Amazon, with its text."""
    word = "intern" if fields.positions(c.prefs) & INTERNS else "student"
    ask = lambda offset: json.loads(fetch("https://www.amazon.jobs/en/search.json?base_query=%s&result_limit=100&offset=%d&sort=recent" % (word, offset), 40))
    keep = lambda d: [amazon_job(j) for j in d.get("jobs") or [] if _is_position(j.get("title"))]
    first = ask(0)
    return keep(first) + _all_of([lambda n=n: keep(ask(n)) for n in range(100, min(int(first.get("hits") or 0), 1000), 100)])


def amazon_job(j):
    text = "\n".join("%s\n%s" % (head, strip_html(j.get(k))) for k, head in (("description", ""), ("basic_qualifications", "Basic qualifications"), ("preferred_qualifications", "Preferred qualifications")) if j.get(k))
    where = []
    for x in j.get("locations") or []:
        try:
            x = json.loads(x) if isinstance(x, str) else x
            where.append(x.get("normalizedLocation") or ", ".join(v for v in (x.get("city"), x.get("normalizedCountryName") or x.get("normalizedCountryCode")) if v))
        except (ValueError, AttributeError):
            continue
    m = re.match(r"^(\w+ \d{1,2}, \d{4})$", j.get("posted_date") or "")
    posted = dt.datetime.strptime(m.group(1), "%B %d, %Y").strftime("%Y-%m-%d") if m else ""
    return post("Amazon", j.get("title"), [iso3(x) for x in dict.fromkeys(where or [j.get("normalized_location") or j.get("location") or ""])], "https://www.amazon.jobs/en/jobs/%s" % j.get("id_icims"), posted, "Amazon",
                dept=j.get("job_category") or "", text=text)


ISO3 = {"GBR": "UK", "DEU": "Germany", "USA": "US", "ESP": "Spain", "FRA": "France", "ITA": "Italy", "POL": "Poland", "NLD": "Netherlands", "LUX": "Luxembourg", "IRL": "Ireland", "CZE": "Czechia", "ROU": "Romania",
        "SWE": "Sweden", "AUT": "Austria", "BEL": "Belgium", "SVK": "Slovakia", "CAN": "Canada", "IND": "India", "JPN": "Japan", "CHN": "China", "MYS": "Malaysia", "THA": "Thailand", "VNM": "Vietnam", "IDN": "Indonesia", "HKG": "Hong Kong", "NZL": "New Zealand", "ARG": "Argentina", "CHL": "Chile",
        "MAR": "Morocco", "KEN": "Kenya", "NGA": "Nigeria", "UKR": "Ukraine", "SRB": "Serbia", "HRV": "Croatia", "SVN": "Slovenia", "EST": "Estonia", "LVA": "Latvia", "LTU": "Lithuania", "AUS": "Australia", "BRA": "Brazil", "MEX": "Mexico", "SGP": "Singapore",
        "ISR": "Israel", "TUR": "Turkey", "ARE": "United Arab Emirates", "SAU": "Saudi Arabia", "EGY": "Egypt", "ZAF": "South Africa", "CRI": "Costa Rica", "COL": "Colombia", "KOR": "South Korea", "TWN": "Taiwan",
        "PHL": "Philippines", "JOR": "Jordan", "PRT": "Portugal", "CHE": "Switzerland", "DNK": "Denmark", "FIN": "Finland", "NOR": "Norway", "GRC": "Greece", "HUN": "Hungary", "BGR": "Bulgaria"}


def iso3(place):
    m = re.search(r"\b([A-Z]{3})$", place or "")
    return place[:m.start()] + ISO3[m.group(1)] if m and m.group(1) in ISO3 else place


def from_himalayas(c, pages=3):
    """Remote internships that are open to people in the countries you chose."""
    wanted = [k for k in c.countries() if k in places.COUNTRIES][:8] or [""]
    if c.wants_place("Remote") and c.home and c.home not in wanted:
        wanted.insert(0, c.home)

    def load(country):
        out = []
        for page in range(1, pages + 1):
            d = json.loads(fetch("https://himalayas.app/jobs/api/search?employment_type=Intern&limit=20&page=%d%s" % (page, "&country=" + quote(places.label(country)) if country else ""), 30))
            rows = d.get("jobs") or []
            for j in rows:
                where = [x if isinstance(x, str) else (x or {}).get("name") or "" for x in j.get("locationRestrictions") or []]
                near = [country] if country and (country in map(places.canonical, where) or len(where) > 3) else where[:3]
                out.append(post(j.get("companyName"), j.get("title"), ["Remote, %s" % x for x in near] or ["Remote"], (j.get("applicationLink") or "").split("?utm_")[0], day(j.get("pubDate")), "Himalayas",
                                intern=True, dept=", ".join(j.get("parentCategories") or []), text=strip_html(j.get("description"))))
            if len(rows) < 20:
                break
        return out
    return _all_of([lambda k=k: load(k) for k in wanted])


def from_arbeitnow(c, pages=3):
    """Germany: internships, working student jobs and theses of the last days."""
    def load(page):
        out = []
        for j in json.loads(fetch("https://www.arbeitnow.com/api/job-board-api?page=%d" % page, 60)).get("data") or []:
            kinds = " ".join(j.get("job_types") or [])
            if _is_position(j.get("title"), kinds):
                where = [x if places.country_of(x) else x + ", Germany" for x in re.split(r";\s*", j.get("location") or "") if x] or ["Germany"]
                out.append(post(j.get("company_name"), j.get("title"), with_remote(where) if j.get("remote") else where, j.get("url"), day(j.get("created_at")), "Arbeitnow",
                                intern=not fields.position_of(j.get("title") or "") and bool(re.search(r"\bintern", kinds, re.I)), dept=", ".join(j.get("tags") or []), text=strip_html(strip_html(j.get("description")))))
        return out
    return _all_of([lambda p=p: load(p) for p in range(1, pages + 1)])


def from_jobtech(c):
    """Sweden: the public employment service."""
    found = {}
    for word in ("internship", "praktikant", "examensarbete" if "thesis" in fields.positions(c.prefs) else "intern"):
        for j in json.loads(fetch("https://jobsearch.api.jobtechdev.se/search?q=%s&limit=60" % quote(word), 30)).get("hits") or []:
            if _is_position(j.get("headline")) or re.search(r"praktikant|examensarbete", j.get("headline") or "", re.I):
                found[j.get("id")] = j
    out = []
    for j in found.values():
        where = j.get("workplace_address") or {}
        out.append(post((j.get("employer") or {}).get("name"), j.get("headline"), ["%s, Sweden" % where["municipality"] if where.get("municipality") else "Sweden"], j.get("webpage_url"), day(j.get("publication_date")),
                        "Platsbanken", intern=True, text=(j.get("description") or {}).get("text") or "", until=day(j.get("application_deadline"))))
    return out


# ---------------------------------------------------------------- the catalog
TECH = {"ml", "research", "data", "software", "security", "hardware", "product", "design"}
EUROPE = tuple(places.GROUPS["Europe"])


class Context:
    """What the loaders need to know about the search."""

    def __init__(self, profile, today=None):
        self.prefs, self.today = profile.get("search") or {}, today or dt.date.today()
        self.home = (profile.get("person") or {}).get("country") or ""
        self.year = fields.season(self.prefs) or fields.next_season(self.today)
        self.terms, self.fields = fields.terms(self.prefs), set(fields.wanted(self.prefs))
        self.wish = {k for k, v in (self.prefs.get("regions") or {}).items() if fields.level(v)}

    def countries(self):
        """The countries on your list, also those inside a group such as the EU; none when every place counts."""
        out = []
        for k in self.wish:
            out += [k] if k in places.COUNTRIES else sorted(places.GROUPS.get(k, ())) or [x for x in [places.country_of(k)] if x]
        return list(dict.fromkeys(out))

    def wants_place(self, *keys):
        return not self.wish or bool(set(keys) & (self.wish | set(self.countries()))) or "Other" in self.wish

    def wants_field(self, about):
        return bool(self.fields & set(about)) or any(fields.level(v) for v in (self.prefs.get("words") or {}).values())


GITHUB = "https://github.com/"
# id, name, what it holds, page for people, loader, when it is used by itself
CATALOG = [
    ("simplify", "SimplifyJobs", "Tech, data, hardware and quant internships, mostly in the US", GITHUB + "SimplifyJobs/Summer{year}-Internships",
     _listing("SimplifyJobs", "SimplifyJobs/Summer{year}-Internships/dev/.github/scripts/listings.json"), lambda c: c.wants_field(TECH | {"finance"})),
    ("cscareers", "CSCareers list", "Tech internships, mostly in the US and Canada", GITHUB + "vanshb03/Summer{year}-Internships",
     _listing("CSCareers list", "vanshb03/Summer{year}-Internships/dev/.github/scripts/listings.json"), lambda c: c.wants_field(TECH)),
    ("speedyapply", "SpeedyApply", "Software internships outside the US", GITHUB + "speedyapply/{year}-SWE-College-Jobs",
     _speedy("SpeedyApply", "speedyapply/{year}-SWE-College-Jobs/main/INTERN_INTL.md"), lambda c: "summer" in c.terms and c.wants_field({"software", "data", "ml", "security"})),
    ("speedyapply_ai", "SpeedyApply AI", "AI and data internships outside the US", GITHUB + "speedyapply/{year}-AI-College-Jobs",
     _speedy("SpeedyApply AI", "speedyapply/{year}-AI-College-Jobs/main/INTERN_INTL.md"), lambda c: "summer" in c.terms and c.wants_field({"data", "ml", "research"})),
    ("notify", "Notify lists", "Business, finance, marketing, HR, engineering and tech, worldwide", GITHUB + "notify-careers", _notify,
     lambda c: c.wants_field({f for _, _, about in NOTIFY for f in about})),
    ("canada", "Canadian tech list", "Tech internships in Canada", GITHUB + "negarprh/Canadian-Tech-Internships-{year}",
     lambda c: from_table("Canadian tech list", fetch(RAW + "negarprh/Canadian-Tech-Internships-%d/main/README.md" % c.year), c.today), lambda c: c.wants_place("Canada") and c.wants_field(TECH)),
    ("jobright", "Jobright", "New internships in the US in many fields, such as design, law and education", GITHUB + "jobright-ai", _jobright,
     lambda c: c.wants_place("US") and bool(c.fields & set(JOBRIGHT)) and bool(c.wish)),
    ("new_grad", "SimplifyJobs graduates", "First jobs after graduation, mostly in the US", GITHUB + "SimplifyJobs/New-Grad-Positions",
     _listing("SimplifyJobs graduates", "SimplifyJobs/New-Grad-Positions/dev/.github/scripts/listings.json"), lambda c: "graduate" in fields.positions(c.prefs) and c.wants_field(TECH)),
    ("hacker_news", "Hacker News", "Startups in the monthly thread \"Who is hiring?\"", "https://news.ycombinator.com/submitted?id=whoishiring", lambda c: from_hacker_news(c.year), lambda c: c.wants_field(TECH)),
    ("amazon", "Amazon", "All internships at Amazon, in every field", "https://www.amazon.jobs/en/teams/internships-for-students", from_amazon, lambda c: True),
    ("himalayas", "Himalayas", "Remote internships for the countries on your list", "https://himalayas.app/jobs/internship", from_himalayas, lambda c: bool(fields.positions(c.prefs) & (INTERNS | {"working_student"}))),
    ("arbeitnow", "Arbeitnow", "Germany: internships, working student jobs and theses", "https://www.arbeitnow.com", from_arbeitnow, lambda c: c.wants_place("Germany")),
    ("jobtech", "Platsbanken", "Sweden: the public employment service", "https://arbetsformedlingen.se/platsbanken", from_jobtech, lambda c: c.wants_place("Sweden")),
]
BOARDS = "boards"  # the switch for the job boards of single companies


def catalog(profile, today=None):
    """[{id, name, about, url, on, chosen}]: every source, whether it is used, and whether you decided that."""
    c, out = Context(profile, today), []
    chosen = c.prefs.get("sources") or {}
    for key, name, about, url, _, fits in CATALOG:
        out.append({"id": key, "name": name, "about": about, "url": url.format(year=c.year), "on": bool(chosen[key]) if chosen.get(key) is not None else bool(fits(c)), "chosen": chosen.get(key) is not None})
    out.append({"id": BOARDS, "name": "Company job boards", "about": "The careers pages of single companies, and those that you follow", "url": "", "on": chosen.get(BOARDS) is not False, "chosen": chosen.get(BOARDS) is not None})
    return out


def loaders(profile, today=None):
    """[(id, name, loader)] of the sources to read now; one that is broken does not stop the others."""
    c = Context(profile, today)
    on = {x["id"] for x in catalog(profile, today) if x["on"]}
    return [(key, name, (lambda load=load: load(c))) for key, name, _, _, load, _ in CATALOG if key in on]
