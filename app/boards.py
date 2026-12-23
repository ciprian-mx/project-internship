"""Reads the public job boards of single companies, and finds out which service a careers page uses.

A board is (platform, slug, company name). The slug is the company's name on that platform; for Workday
it is "tenant.wd3/Site", for Personio and Teamtailor the host, for a page, a feed or a list its address.
Every reader returns a list of plain dicts made by post(), or raises when the board did not answer.
"""
import datetime as dt
import html
import json
import re
import threading
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit, urlunsplit

from . import fields
from .net import BROWSER, MB, fetch, fetch_page, why
from .util import Crew, fold, strip_html

NAMES = {"greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby", "smartrecruiters": "SmartRecruiters", "workday": "Workday", "workable": "Workable", "recruitee": "Recruitee",
         "personio": "Personio", "teamtailor": "Teamtailor", "breezy": "Breezy", "bamboohr": "BambooHR", "rippling": "Rippling", "page": "Careers page", "feed": "Feed", "list": "List"}
PLATFORMS = tuple(NAMES)


def post(company, title, locations, url, posted, source, **kw):
    spots = [x.strip() for x in locations if x and x.strip()]
    named = [x for x in (re.sub(r"(?i)^\W*\d+\+? (locations|places|cities|offices)\b[\s,:*]*", "", x) for x in spots) if x]  # "8 locations, Sweden" stands above the list of them
    p = dict(company=(company or "").strip(), title=re.sub(r"\s+", " ", title or "").strip(), locations=named or spots,
             url=(url or "").strip(), posted=posted or "", source=source, terms=[], category="", degrees=[], sponsorship="",
             intern=False, dept="", text="", hn=False)
    p.update(kw)
    return p


# ---------------------------------------------------------------- small helpers
def day(value):
    """YYYY-MM-DD from a timestamp in seconds, an ISO date or the date of a feed. "" when it is none of them."""
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
        try:
            return dt.datetime.fromtimestamp(int(value), dt.timezone.utc).strftime("%Y-%m-%d")
        except (ValueError, TypeError, OverflowError, OSError):
            return ""
    text = str(value or "").strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}", text):
        return text[:10]
    try:
        return parsedate_to_datetime(text).strftime("%Y-%m-%d")
    except (TypeError, ValueError, IndexError):
        return ""


def with_remote(locations):
    """A board's "remote" flag, tied to the posting's own country."""
    locations = [x for x in locations if x]
    if any("remote" in x.lower() for x in locations):
        return locations
    return locations + ["Remote, " + locations[0] if locations else "Remote"]


def _join(*parts):
    """"Geneva", "GENEVA", "", "Switzerland" -> "Geneva, Switzerland"."""
    out = {}
    for x in ",".join(str(p) for p in parts if p).split(","):
        if x.strip():
            out.setdefault(fold(x.strip()), x.strip())
    return ", ".join(out.values())


def _json(url, timeout=30, **kw):
    return json.loads(fetch(url, timeout, dict({"Accept": "application/json"}, **kw.pop("headers", {})), **kw))


def _xml(text):
    if "<!DOCTYPE" in text[:3000] or "<!ENTITY" in text[:3000]:
        raise ValueError("unexpected kind of feed")
    return ET.fromstring(text.strip().encode("utf-8"))


def without_tracking(url):
    u = urlsplit((url or "").strip())
    if "utm_" not in u.query:
        return (url or "").strip()
    return urlunsplit((u.scheme, u.netloc, u.path, urlencode([(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if not k.startswith("utm_")]), u.fragment))


class Gap:
    """Keeps the requests to one service apart, whatever thread makes them."""

    def __init__(self, seconds):
        self.seconds, self.next, self.lock = seconds, 0.0, threading.Lock()

    def wait(self):
        with self.lock:
            at = max(time.time(), self.next)
            self.next = at + self.seconds
        if at > time.time():
            time.sleep(at - time.time())


WORKDAY_GAP = Gap(1.0)  # Workday counts the requests to all its customers together
# What to type into the search box of a board that has thousands of jobs, by the kind of position you want.
WORDS = {"internship": ("internship", "intern", "praktikum", "stage"), "working_student": ("working student", "werkstudent"), "thesis": ("thesis",), "coop": ("co-op",),
         "placement": ("placement",), "apprenticeship": ("apprentice",), "graduate": ("graduate",)}
# How a company names these positions in the filters of its own board.
LABELS = {"internship": r"intern(?!al|at)|praktik|\bstage\b|stagiaire|trainee|student|early talent|university", "working_student": r"working student|werkstudent|student", "thesis": r"thesis|student",
          "coop": r"co-?op\b|intern(?!al|at)|student", "placement": r"placement|intern(?!al|at)|student", "apprenticeship": r"apprent|alternan|ausbildung", "graduate": r"graduate|early career|trainee"}


def words(wanted, limit=6):
    return list(dict.fromkeys(w for k in wanted or ("internship",) for w in WORDS.get(k, ())))[:limit]


# ---------------------------------------------------------------- the platforms
def _greenhouse(slug, name, wanted, over):
    out = []
    for j in _json("https://boards-api.greenhouse.io/v1/boards/%s/jobs" % quote(slug)).get("jobs", []):
        loc = (j.get("location") or {}).get("name") or ""
        out.append(post(name, j.get("title"), re.split(r";|\s[•|/]\s", loc), j.get("absolute_url"), day(j.get("first_published") or j.get("updated_at")), "Greenhouse",
                        board=("greenhouse", slug, str(j.get("id") or ""))))
    return out


def lever_text(j):
    parts = [j.get("descriptionPlain") or strip_html(j.get("description"))]
    for x in j.get("lists") or []:
        parts.append("%s\n%s" % (x.get("text") or "", strip_html(x.get("content"))))
    parts.append(j.get("additionalPlain") or strip_html(j.get("additional")))
    return "\n".join(x for x in parts if x)


def _lever(slug, name, wanted, over):
    eu, org = slug.startswith("eu:"), slug.split(":")[-1]
    out = []
    for j in _json("https://api.%slever.co/v0/postings/%s?mode=json" % ("eu." if eu else "", quote(org)), 40):
        c = j.get("categories") or {}
        locs = [c.get("location") or ""] + list(c.get("allLocations") or [])
        if (j.get("workplaceType") or "").lower() == "remote":
            locs = with_remote(locs)
        out.append(post(name, j.get("text"), list(dict.fromkeys(locs)), j.get("hostedUrl"), day((j.get("createdAt") or 0) / 1000), "Lever",
                        intern=bool(re.search(r"\bintern", c.get("commitment") or "", re.I)), dept=" / ".join(x for x in (c.get("department"), c.get("team")) if x), text=lever_text(j)))
    return out


def _ashby(slug, name, wanted, over):
    out = []
    for j in _json("https://api.ashbyhq.com/posting-api/job-board/%s" % quote(slug), 40).get("jobs", []):
        if j.get("isListed") is False:
            continue
        locs = [j.get("location") or ""] + [(x or {}).get("location") or "" for x in j.get("secondaryLocations") or []]
        if j.get("isRemote") or (j.get("workplaceType") or "").lower() == "remote":
            locs = with_remote(locs)
        out.append(post(name, j.get("title"), list(dict.fromkeys(locs)), j.get("jobUrl"), day(j.get("publishedAt")), "Ashby", intern=(j.get("employmentType") or "").lower() == "intern",
                        dept=" / ".join(x for x in (j.get("department"), j.get("team")) if x), text=j.get("descriptionPlain") or ""))
    return out


def _smartrecruiters(slug, name, wanted, over):
    found = {}
    for word in words(wanted):
        offset, total = 0, 1
        while offset < min(total, 300) and not (found and over()):
            d = _json("https://api.smartrecruiters.com/v1/companies/%s/postings?limit=100&offset=%d&q=%s" % (quote(slug), offset, quote(word)))
            total, offset = int(d.get("totalFound") or 0), offset + 100
            rows = d.get("content") or []
            for j in rows:
                found[j.get("id")] = j
            if not rows or not any(fields.position_of(j.get("name") or "") for j in rows):
                break  # the matches have become vague
    out = []
    for i, j in found.items():
        loc = j.get("location") or {}
        locs = [_join(loc.get("fullLocation")) or _join(loc.get("city"), loc.get("region"), (loc.get("country") or "").upper())]
        out.append(post(name or (j.get("company") or {}).get("name"), j.get("name"), with_remote(locs) if loc.get("remote") else locs, "https://jobs.smartrecruiters.com/%s/%s" % (slug, i),
                        day(j.get("releasedDate")), "SmartRecruiters", intern=(j.get("typeOfEmployment") or {}).get("id") == "intern", dept=(j.get("department") or {}).get("label") or ""))
    return out


def _workday_filters(facets, wanted):
    """The filter of this board that stands for internships: ({parameter: [ids]}, names) or ({}, [])."""
    rx, best = re.compile("|".join(LABELS[k] for k in wanted if k in LABELS) or LABELS["internship"], re.I), ({}, [])

    def walk(items):
        nonlocal best
        for f in items or []:
            values = f.get("values") or []
            if any(v.get("facetParameter") for v in values):
                walk(values)
            hits = [v for v in values if v.get("id") and rx.search(v.get("descriptor") or "")]
            if hits and (not best[0] or f.get("facetParameter") == "workerSubType"):
                best = ({f["facetParameter"]: [v["id"] for v in hits]}, [v.get("descriptor") for v in hits])
    walk(facets)
    return best


def _workday_place(j):
    text = j.get("locationsText") or ""
    if text and not re.match(r"^\d+ ", text):  # "7 Locations" says nothing; the link names the first one
        return text
    m = re.match(r"^/job/([^/]+)/", j.get("externalPath") or "")
    return m.group(1).replace("-", " ") if m else ""


def _workday(slug, name, wanted, over):
    host, site = slug.split("/", 1)
    base = "https://%s.myworkdayjobs.com" % host
    url = "%s/wday/cxs/%s/%s/jobs" % (base, host.split(".")[0], quote(site))

    def ask(chosen, text, offset):
        WORKDAY_GAP.wait()
        body = json.dumps({"appliedFacets": chosen, "limit": 20, "offset": offset, "searchText": text}).encode("utf-8")
        return _json(url, 25, data=body, headers={"Content-Type": "application/json"}, tries=2)

    chosen, _ = _workday_filters(ask({}, "", 0).get("facets"), wanted)
    found = {}
    for text in [""] if chosen else words(wanted, 3):
        offset, total = 0, 1
        while offset < min(total, 160 if chosen else 60) and not over():
            d = ask(chosen, text, offset)
            total, offset = max(total, int(d.get("total") or 0)), offset + 20
            rows = d.get("jobPostings") or []
            for j in rows:
                if j.get("externalPath"):
                    found[j["externalPath"]] = j
            if len(rows) < 20:
                break
    ages = {"today": 0, "yesterday": 1}
    out = []
    for path, j in found.items():
        said = (j.get("postedOn") or "").lower()
        m = re.search(r"(\d+)\+? days? ago", said)
        age = int(m.group(1)) if m else next((n for w, n in ages.items() if w in said), None)
        out.append(post(name, j.get("title"), [_workday_place(j)], "%s/%s%s" % (base, site, path), "" if age is None else (dt.date.today() - dt.timedelta(days=age)).isoformat(), "Workday",
                        intern=bool(chosen)))
    return out


def _workable(slug, name, wanted, over):
    d, out = _json("https://apply.workable.com/api/v1/widget/accounts/%s?details=true" % quote(slug), 40), []
    for j in d.get("jobs") or []:
        locs = [_join(x.get("city"), x.get("region"), x.get("country")) for x in j.get("locations") or [] if not x.get("hidden")] or [_join(j.get("city"), j.get("country"))]
        out.append(post(name or d.get("name"), j.get("title"), with_remote(locs) if j.get("telecommuting") else locs, j.get("url"), day(j.get("published_on") or j.get("created_at")), "Workable",
                        intern=bool(re.search(r"\bintern", j.get("employment_type") or "", re.I)), dept=j.get("department") or j.get("function") or "", text=strip_html(j.get("description"))))
    return out


def _recruitee(slug, name, wanted, over):
    out = []
    for j in _json("https://%s.recruitee.com/api/offers/" % slug, 40).get("offers") or []:
        locs = [_join(x.get("city") or x.get("name"), x.get("country")) for x in j.get("locations") or []] or [j.get("location") or ""]
        out.append(post(name or j.get("company_name"), j.get("title"), with_remote(locs) if j.get("remote") else locs, j.get("careers_url"), day(j.get("published_at")), "Recruitee",
                        intern="intern" in (j.get("employment_type_code") or ""), dept=j.get("department") or "", text="\n".join(strip_html(j.get(k)) for k in ("description", "requirements") if j.get(k))))
    return out


def _personio(host, name, wanted, over):
    out = []
    for p in _xml(fetch("https://%s/xml?language=en" % host, 40)).iter("position"):
        text = "\n".join("%s\n%s" % (d.findtext("name") or "", strip_html(d.findtext("value"))) for d in p.iter("jobDescription"))
        locs = [p.findtext("office")] + [x.text for x in p.findall("additionalOffices/office")]
        out.append(post(name or p.findtext("subcompany"), html.unescape(p.findtext("name") or ""), locs, "https://%s/job/%s?language=en" % (host, p.findtext("id")), day(p.findtext("createdAt")), "Personio",
                        intern=(p.findtext("employmentType") or "") == "intern", dept=html.unescape(p.findtext("department") or ""), text=text))
    return out


def _teamtailor(host, name, wanted, over):
    out, tt = [], "{https://teamtailor.com/locations}"
    channel = _xml(fetch("https://%s/jobs.rss" % host, 40)).find("channel")
    for x in channel.iter("item"):
        locs = [_join(p.findtext(tt + "city") or p.findtext(tt + "name"), p.findtext(tt + "country")) for p in x.iter(tt + "location")]
        out.append(post(name or channel.findtext("title"), x.findtext("title"), with_remote(locs) if x.findtext("remoteStatus") == "fully" else locs, x.findtext("link"), day(x.findtext("pubDate")), "Teamtailor",
                        dept=x.findtext(tt + "department") or "", text=strip_html(x.findtext("description"))))
    return out


def _breezy(slug, name, wanted, over):
    out = []
    for j in _json("https://%s.breezy.hr/json" % slug):
        places = j.get("locations") or [j.get("location") or {}]
        locs = [_join(x.get("city"), (x.get("state") or {}).get("name"), (x.get("country") or {}).get("name")) for x in places]
        out.append(post(name or (j.get("company") or {}).get("name"), j.get("name"), with_remote(locs) if any(x.get("is_remote") for x in places) else locs, j.get("url"), day(j.get("published_date")), "Breezy",
                        intern="intern" in ((j.get("type") or {}).get("name") or "").lower(), dept=j.get("department") or ""))
    return out


def _bamboohr(slug, name, wanted, over):
    out = []
    for j in _json("https://%s.bamboohr.com/careers/list" % slug).get("result") or []:
        a, b = j.get("atsLocation") or {}, j.get("location") or {}
        locs = [_join(a.get("city") or b.get("city"), a.get("state") or a.get("province") or b.get("state"), a.get("country"))]
        out.append(post(name, j.get("jobOpeningName"), with_remote(locs) if j.get("isRemote") else locs, "https://%s.bamboohr.com/careers/%s" % (slug, j.get("id")), "", "BambooHR",
                        intern="intern" in (j.get("employmentStatusLabel") or "").lower(), dept=re.sub(r"^Department:\s*", "", j.get("departmentLabel") or "")))
    return out


def _rippling(slug, name, wanted, over):
    out, page, pages = [], 0, 1
    while page < min(pages, 20) and not (out and over()):
        d = _json("https://ats.rippling.com/api/v2/board/%s/jobs?page=%d&pageSize=50" % (quote(slug), page))
        pages, page = int(d.get("totalPages") or 1), page + 1
        for j in d.get("items") or []:
            out.append(post(name, j.get("name"), [x.get("name") for x in j.get("locations") or []], j.get("url"), "", "Rippling", dept=(j.get("department") or {}).get("name") or ""))
    return out


# ---------------------------------------------------------------- a page, a feed or a list by its address
def _items(node):
    """Every schema.org JobPosting inside a JSON-LD block."""
    if isinstance(node, list):
        return [x for n in node for x in _items(n)]
    if not isinstance(node, dict):
        return []
    kind = node.get("@type")
    if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
        return [node]
    return [x for k in ("@graph", "itemListElement", "item", "mainEntity") for x in _items(node.get(k))]


def place_of(node):
    """The location inside a schema.org JobPosting."""
    out = []
    for x in node if isinstance(node, list) else [node]:
        a = x.get("address") if isinstance(x, dict) else None
        if isinstance(a, dict):
            c = a.get("addressCountry")
            out.append(_join(a.get("addressLocality"), a.get("addressRegion") if not a.get("addressLocality") else "", c.get("name") if isinstance(c, dict) else c))
        elif isinstance(a, str):
            out.append(a)
    return [x for x in out if x]


ANCHOR = re.compile(r"(?is)<a\b[^>]*?\bhref\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)[^>]*>(.*?)</a>")


def from_page(name, url, page=None, final=None):
    """The internships on any careers page: from its structured data, otherwise from the links that name one."""
    if page is None:
        page, final = fetch_page(url, 30, BROWSER, tries=2, limit=8 * MB)
    found, base = {}, final or url
    for block in re.findall(r"(?is)<script[^>]*application/ld\+json[^>]*>(.*?)</script>", page):
        try:
            items = _items(json.loads(block.strip(), strict=False))
        except ValueError:
            continue
        for j in items:
            link = urljoin(base, str(j.get("url") or base))
            org = j.get("hiringOrganization")
            found[(link, str(j.get("title")))] = post(name or (org.get("name") if isinstance(org, dict) else ""), str(j.get("title") or ""), place_of(j.get("jobLocation")), link, day(j.get("datePosted")), "Careers page",
                                                      intern="INTERN" in str(j.get("employmentType") or "").upper(), text=strip_html(strip_html(str(j.get("description") or ""))))
    if not found:
        for href, inner in ANCHOR.findall(page):
            href, lines = html.unescape(href.strip("\"' ")), [x.strip(" -\t") for x in strip_html(re.sub(r"(?i)</?(span|td|dd|dt|time|small|strong)\b[^>]*>", "\n", inner)).split("\n") if x.strip(" -\t")]
            title = next((x for x in lines if 6 <= len(x) <= 160 and fields.position_of(x)), "")
            link = without_tracking(urljoin(base, href))
            if title and re.match(r"^https?://", link) and link.split("#")[0] != base.split("#")[0] and len(title.split()) > 1:
                found.setdefault((link, ""), post(name, title, [x for x in lines if x != title and len(x) < 60][:1], link, "", "Careers page"))
    return list(found.values())


def from_feed(name, text):
    """An RSS or Atom feed of job postings."""
    local = lambda x: x.tag.rsplit("}", 1)[-1].lower() if isinstance(x.tag, str) else ""
    out = []
    for x in _xml(text).iter():
        if local(x) not in ("item", "entry"):
            continue
        d = {}
        for c in x.iter():
            d.setdefault(local(c), (c.text or "").strip() or c.get("href") or "")
        link = next((c.get("href") for c in x if local(c) == "link" and c.get("href") and c.get("rel") in (None, "alternate")), "") or d.get("link") or d.get("guid") or ""
        title, company = html.unescape(d.get("title") or ""), d.get("company") or d.get("companyname") or name
        out.append(post(company, title, [d.get("location") or _join(d.get("city"), d.get("country")) or d.get("region") or ""], without_tracking(link), day(d.get("pubdate") or d.get("published") or d.get("updated")), "Feed",
                        text=strip_html(html.unescape(d.get("description") or d.get("encoded") or d.get("content") or d.get("summary") or ""))))
    return out


COLUMNS = (("company", r"company|employer|organi[sz]ation|firm|name"), ("title", r"role|title|position|program|job|internship"), ("location", r"location|place|city|office|where"),
           ("link", r"apply|link|listing|posting|application|url"), ("date", r"date|posted|age|added|updated"))
AGE = re.compile(r"^(\d+)\s*(mo|min|m|d|w|h|y)(?:nths?|utes?|ays?|eeks?|ours?|rs?|ears?|s)?\b", re.I)


def _date(text, today):
    """A date as lists write it: "3d", "2w", "Dec 21", "Dec 21, 2026", "2026-12-21"."""
    text = text.strip()
    m = AGE.match(text)
    if m:
        days = {"h": 0, "m": 0, "min": 0, "d": 1, "w": 7, "mo": 30, "y": 365}[m.group(2).lower()] * int(m.group(1))
        return (today - dt.timedelta(days=days)).isoformat()
    m = re.match(r"^([A-Z][a-z]{2})[a-z]*\.? (\d{1,2})(?:,? (\d{4}))?$", text) or re.match(r"^(?:\w{3}, )?(\d{1,2}) ([A-Z][a-z]{2})[a-z]*\.?(?:,? (\d{4}))?$", text)
    if not m:
        return day(text)
    month, number = (m.group(1), m.group(2)) if m.group(1).isalpha() else (m.group(2), m.group(1))
    months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    if month.lower() not in months:
        return ""
    try:
        d = dt.date(int(m.group(3) or today.year), months.index(month.lower()) + 1, int(number))
    except ValueError:
        return ""
    return (d.replace(year=d.year - 1) if not m.group(3) and d > today + dt.timedelta(days=2) and (d.month, d.day) != (2, 29) else d).isoformat()


def _plain(cell):
    cell = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", cell)
    cell = re.sub(r"\[([^\]]*)\]\(<?[^)]*>?\)", r"\1", cell)
    cell = re.sub(r"(?i)<br\s*/?>|</?(details|summary)>", " ; ", cell)
    text = re.sub(r"\\([\\`*_{}\[\]()#+.!|-])", r"\1", html.unescape(re.sub(r"<[^>]+>", " ", cell)))
    return re.sub(r"\s+", " ", re.sub(r"\*\*|__|`|~~", "", text)).strip(" *;")


def from_table(name, text, today=None, terms=()):
    """Internships from a list in Markdown, as people keep them on GitHub: any table with a company, a role and a link."""
    today, out, columns, heading, company, before = today or dt.date.today(), [], None, "", "", []
    for line in text.splitlines():
        line = line.strip()
        m = re.match(r"^#{1,6}\s+(.*)$", line)
        if m:
            heading, columns = _plain(m.group(1)), None
            continue
        if not line.startswith("|"):
            before = []
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip("|"))]
        if all(re.match(r"^:?-{2,}:?$", c) for c in cells if c) and any(cells):  # the line under the head of a table
            columns = {}
            for i, c in enumerate(before):
                key = next((k for k, rx in COLUMNS if k not in columns and re.search(rx, _plain(c), re.I)), None)
                if key:
                    columns[key] = i
            if "title" not in columns or "company" not in columns:
                columns = {}
            continue
        before = cells
        c = columns if columns is not None else {"company": 0, "title": 1, "location": 2, "link": 3, "date": len(cells) - 1}
        if not c or len(cells) < 3 or c["title"] >= len(cells) or (columns is None and len(cells) < 4):
            continue
        cell = lambda key: cells[c[key]] if key in c and c[key] < len(cells) else ""
        who = _plain(cell("company"))
        company = company if who in ("↳", "", "\"") else who
        spots = [cell("link"), cell("title")] + [x for i, x in enumerate(cells) if i != c["company"]]
        link = next((m.group(0) for x in spots for m in [re.search(r"https://[^\s\"'<>)]+(?:\([^\s\"'<>)]*\)[^\s\"'<>)]*)*", re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", re.sub(r"(?i)<img[^>]*>", " ", x)))] if m), "")
        title = _plain(cell("title"))
        if title and link and company:
            out.append(post(company, title, re.split(r"\s;\s|;|\s{2,}|\s/\s", _plain(cell("location"))), without_tracking(html.unescape(link)), _date(_plain(cell("date")), today), name, terms=list(terms), category=heading,
                            closed="🔒" in line))
    return [p for p in out if not p.pop("closed")]


def raw_address(url):
    """The Markdown file behind a page on GitHub, or the address itself."""
    m = re.match(r"^https?://github\.com/([^/]+)/([^/#?]+)(?:/blob/([^/]+)/([^?#]+))?/?(?:[?#].*)?$", url or "")
    if not m:
        return url
    return "https://raw.githubusercontent.com/%s/%s/%s/%s" % (m.group(1), m.group(2), m.group(3) or "HEAD", m.group(4) or "README.md")


READERS = {"greenhouse": _greenhouse, "lever": _lever, "ashby": _ashby, "smartrecruiters": _smartrecruiters, "workday": _workday, "workable": _workable, "recruitee": _recruitee, "personio": _personio,
           "teamtailor": _teamtailor, "breezy": _breezy, "bamboohr": _bamboohr, "rippling": _rippling, "page": lambda url, name, *_: from_page(name, url),
           "feed": lambda url, name, *_: from_feed(name, fetch(url, 40)), "list": lambda url, name, *_: from_table(name, fetch(raw_address(url), 40))}


def read_board(platform, slug, name, wanted=("internship",), over=lambda: False):
    """All postings of a board; of the very large ones only those that its own search finds for the positions you want.

    When over() becomes true, a board with many pages returns what it has read so far."""
    if platform not in READERS:
        raise ValueError("unknown platform")
    return READERS[platform](slug, name, tuple(wanted), over)


def read_boards(boards, progress=None, over=lambda: False, workers=12, wanted=None, positions=("internship",), order=lambda platform, slug: 0, patience=150):
    """Reads many boards at once. boards: {platform: {slug: company name}}.

    Returns the postings, {platform: boards that answered}, the boards left unread because over() became
    true (time ran out or you pressed Stop) and those that failed: [((platform, slug, name), what happened)].
    wanted(post) drops postings early. order(platform, slug) says which boards come first when time is short.
    Workday is slow: after this many seconds it no longer holds up the rest, and what is left comes first next time."""
    jobs = sorted(((p, s, n) for p in PLATFORMS for s, n in (boards.get(p) or {}).items()), key=lambda j: order(j[0], j[1]))
    out, read, failed, answered = [], {}, [], set()

    def one(job):
        res = read_board(job[0], job[1], job[2], positions, over)
        return [p for p in res if wanted(p)] if wanted else res

    # Workday wants its requests one after the other, so it has threads of its own and holds up nobody else.
    began, fast = time.time(), Crew(one, [j for j in jobs if j[0] != "workday"], workers, over)
    crews = [fast, Crew(one, [j for j in jobs if j[0] == "workday"], 3, lambda: over() or (time.time() > began + patience and fast.finished()))]
    for crew in crews:
        for job, res, problem in crew:
            answered.add(job)
            if problem:
                failed.append((job, why(problem)))
            else:
                read[job[0]] = read.get(job[0], 0) + 1
                out += res
            if progress and (len(answered) % 5 == 0 or len(jobs) - len(answered) < 12):
                progress(len(answered) + crews[1].done.qsize() * (crew is crews[0]), len(jobs))
    return out, read, [j for j in jobs if j not in answered], failed


# ---------------------------------------------------------------- which service is behind a link
SLUG = r"([A-Za-z0-9][A-Za-z0-9._%-]*)"
TRACES = [
    ("greenhouse", r"greenhouse\.io/embed/job_(?:board|app)(?:/js)?\?(?:[^\"'\s]*?&(?:amp;)?)?for=" + SLUG),
    ("greenhouse", r"boards-api(?:\.eu)?\.greenhouse\.io/v1/boards/" + SLUG),
    ("greenhouse", r"(?:job-)?boards(?:\.eu)?\.greenhouse\.io/(?!embed\b|v1\b)" + SLUG),
    ("lever", r"(?:jobs|api)\.lever\.co/(?:v0/postings/)?" + SLUG), ("lever_eu", r"(?:jobs|api)\.eu\.lever\.co/(?:v0/postings/)?" + SLUG),
    ("ashby", r"(?:jobs\.ashbyhq\.com|api\.ashbyhq\.com/posting-api/job-board)/" + SLUG),
    ("smartrecruiters", r"(?:careers|jobs)\.smartrecruiters\.com/" + SLUG), ("smartrecruiters", r"api\.smartrecruiters\.com/v1/companies/" + SLUG),
    ("workday", r"([a-z0-9_-]+\.wd\d+)\.myworkdayjobs\.com/(?:wday/cxs/[^/\"'\s]+/)?(?:[a-z]{2}(?:-[A-Za-z]{2,4})?/)?([A-Za-z0-9_-]+)"),
    ("workable", r"apply\.workable\.com/(?!api\b|j/)" + SLUG), ("workable", r"(?<![a-z.])(?!www\b|apply\b|help\b|resources\b)([a-z0-9-]+)\.workable\.com"),
    ("recruitee", r"(?<![a-z.])(?!www\b|api\b|docs\b)([a-z0-9-]+)\.recruitee\.com"),
    ("personio", r"([a-z0-9-]+\.jobs\.personio\.(?:de|com))"), ("teamtailor", r"(?<![a-z.])(?!www\b|api\b|docs\b|app\b|support\b|assets[\w-]*\b|images\b|cdn\b)([a-z0-9-]+(?:\.[a-z]{2})?\.teamtailor\.com)"),
    ("breezy", r"(?<![a-z.])(?!www\b|app\b|assets\w*\b|gallery\b)([a-z0-9-]+)\.breezy\.hr"), ("bamboohr", r"(?<![a-z.])(?!www\b|api\b|resources\w*\b|help\b)([a-z0-9-]+)\.bamboohr\.com/(?:careers|jobs|js)"),
    ("rippling", r"ats\.rippling\.com/(?:[a-z]{2}-[A-Z]{2}/)?(?!api\b)" + SLUG),
]
TRACES = [(p, re.compile(rx, re.I)) for p, rx in TRACES]
NOT_A_SLUG = {"embed", "js", "jobs", "job", "careers", "api", "v0", "v1", "static", "assets", "www", "postings", "company", "companies", "search", "login", "wday", "oneclick-ui", "en", "de", "fr"}


def traces(text):
    """[(platform, slug)] of the job boards that a link or a page names, the most frequent first."""
    count = {}
    for platform, rx in TRACES:
        for m in rx.finditer(text or ""):
            if platform == "workday":
                key = ("workday", "%s/%s" % (m.group(1).lower(), m.group(2)))
                bad = m.group(2).lower() in NOT_A_SLUG
            else:
                slug = m.group(1).rstrip(".")
                key, bad = (("lever", "eu:" + slug) if platform == "lever_eu" else (platform, slug if platform in ("smartrecruiters", "workable", "ashby", "greenhouse", "lever", "rippling") else slug.lower())), slug.lower() in NOT_A_SLUG
            if not bad:
                count[key] = count.get(key, 0) + 1
    return sorted(count, key=lambda k: -count[k])


def address(platform, slug):
    """A board's page for people."""
    host = slug.split("/")[0]
    return {"greenhouse": "https://boards.greenhouse.io/" + slug, "lever": "https://jobs.%slever.co/%s" % ("eu." if slug.startswith("eu:") else "", slug.split(":")[-1]), "ashby": "https://jobs.ashbyhq.com/" + slug,
            "smartrecruiters": "https://careers.smartrecruiters.com/" + slug, "workday": "https://%s.myworkdayjobs.com/%s" % (host, slug.split("/", 1)[-1]), "workable": "https://apply.workable.com/%s/" % slug,
            "recruitee": "https://%s.recruitee.com/" % slug, "personio": "https://%s/" % slug, "teamtailor": "https://%s/jobs" % slug, "breezy": "https://%s.breezy.hr/" % slug,
            "bamboohr": "https://%s.bamboohr.com/careers" % slug, "rippling": "https://ats.rippling.com/%s/jobs" % slug}.get(platform, slug)


class NotFound(Exception):
    """Nothing on this page that the app could read."""


CAREERS = re.compile(r"career|karriere|jobs?\b|join[- ]?us|working[- ]at|work[- ]with[- ]us|vacanc|stellen|recrut|empleo|lavora|open[- ]positions|internship|students?\b", re.I)


def _title(page):
    m = re.search(r"""(?is)<meta[^>]+property=["']og:site_name["'][^>]+content=["']([^"']+)["']""", page) or re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    text = re.sub(r"\s+", " ", html.unescape(m.group(1))).strip() if m else ""
    parts = [x.strip() for x in re.split(r"\s[|\-–—:•·]\s|\s*\|\s*", text) if x.strip()]
    best = next((x for x in parts if not CAREERS.search(x)), "")
    return re.sub(r"(?i)\b(careers?|jobs?|karriere|current openings|open positions)\b( at)?", "", best).strip(" -|:")[:60]


def find(url, name="", wanted=("internship",)):
    """What the app can read behind a link that you paste: {platform, slug, name, url, postings}. Raises NotFound."""
    url = (url or "").strip()
    url = url if re.match(r"^https?://", url) else "https://" + url
    options, pages, title = traces(url), [], ""
    if re.match(r"^https?://github\.com/", url) or re.search(r"\.md$", urlsplit(url).path):
        options = [("list", raw_address(url))]
    elif not options:
        page, final = fetch_page(url, 25, BROWSER, tries=2, limit=8 * MB)
        title = _title(page)
        if re.match(r"^\s*(<\?xml|<rss|<feed)", page):
            options = [("feed", final)]
        else:
            pages.append((page, final))
            options = traces(final) or traces(page)
            if not options:  # a home page: look one step further
                links = [urljoin(final, html.unescape(h.strip("\"' "))) for h, inner in ANCHOR.findall(page) if CAREERS.search(h) or CAREERS.search(strip_html(inner)[:60])]
                for link in list(dict.fromkeys(x.split("#")[0] for x in links if re.match(r"^https?://", x)))[:4]:
                    if traces(link):
                        options = traces(link)
                        break
                    try:
                        inner_page, inner_final = fetch_page(link, 20, BROWSER, tries=1, limit=8 * MB)
                    except Exception:
                        continue
                    pages.append((inner_page, inner_final))
                    options = traces(inner_final) or traces(inner_page)
                    if options:
                        break
    for platform, slug in options[:3]:
        try:
            posts = read_board(platform, slug, name or "", wanted)
        except Exception:
            continue
        guess = name or title or next((p["company"] for p in posts if p["company"]), "") or re.sub(r"[-_.]+", " ", slug.split(":")[-1].split("/")[0].split(".")[0]).strip().title()
        if platform == "list":
            m = re.match(r"^https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/", slug)
            guess = name or (m.group(2).replace("-", " ") if m else "List")
            if not posts:
                continue
        return {"platform": platform, "slug": slug, "name": guess[:60], "url": url if platform in ("page", "feed", "list") else address(platform, slug), "postings": posts}
    for page, final in reversed(pages):
        feed = re.search(r"""(?is)<link[^>]+type=["']application/(?:rss|atom)\+xml["'][^>]*href=["']([^"']+)["']""", page)
        posts = from_page(name or title, final, page, final)
        if posts:
            return {"platform": "page", "slug": final, "name": (name or title or urlsplit(final).hostname or "")[:60], "url": final, "postings": posts}
        if feed and re.search(r"job|career|vacan|stelle", feed.group(1), re.I):
            try:
                posts = from_feed(name or title, fetch(urljoin(final, html.unescape(feed.group(1))), 25, tries=1))
            except Exception:
                posts = []
            if posts:
                return {"platform": "feed", "slug": urljoin(final, html.unescape(feed.group(1))), "name": (name or title)[:60], "url": final, "postings": posts}
    raise NotFound("The app found no job board behind this link. Try the page that lists the open positions.")


def squash(s):
    return re.sub(r"[^a-z0-9]", "", fold(s))
