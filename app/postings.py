"""Opens one posting and returns its text, so fit.py can see whether you are allowed to apply.

Known job platforms are read through their public JSON; any other page through its schema.org
JobPosting data, or as plain text when it has none.
"""
import html
import json
import os
import re
import threading
import time
import urllib.error
from urllib.parse import parse_qs, quote, unquote, urlsplit

from .boards import lever_text, place_of
from .net import BROWSER, MB, fetch, fetch_page, readable
from .util import norm, strip_html

MIN_TEXT = 300
BROKEN = (500, 502, 503, 504)  # asked again at once; "too many requests" (429) is handled by the pace below


class Unreadable(Exception):
    """The page could not be read. kind says why, and with it what can be done:

    gone      the posting no longer exists
    busy      the site wants fewer requests, it works again later
    silent    no answer, or a broken one: worth another try later
    refused   the site does not let programs read its pages
    blocked   this network does not let the app reach the site
    unclear   the page has a form that the app does not understand
    """

    def __init__(self, message, kind="unclear"):
        super().__init__(message)
        self.kind = kind


def _json(url, headers=None):
    return json.loads(fetch(url, 25, dict({"Accept": "application/json"}, **(headers or {})), tries=2, again=BROKEN))


def _greenhouse(org, job):
    d = _json("https://boards-api.greenhouse.io/v1/boards/%s/jobs/%s" % (quote(org), quote(job)))
    return dict(title=d.get("title") or "", location=(d.get("location") or {}).get("name") or "", text=strip_html(strip_html(d.get("content"))),
                deadline=(d.get("application_deadline") or "")[:10])


def _lever(org, job, eu=False):
    d = _json("https://api.%slever.co/v0/postings/%s/%s" % ("eu." if eu else "", quote(org), quote(job)))
    return dict(title=d.get("text") or "", location=(d.get("categories") or {}).get("location") or "", text=lever_text(d), deadline="")


_boards, _boards_lock = {}, threading.Lock()


def _ashby(org, job):
    with _boards_lock:
        if _boards.get(org, (0,))[0] < time.time() - 600:  # the app can stay open for days, the board changes
            _boards[org] = (time.time(), _json("https://api.ashbyhq.com/posting-api/job-board/%s" % quote(org)).get("jobs", []))
        jobs = _boards[org][1]
    j = next((x for x in jobs if job in (x.get("jobUrl") or "") or x.get("id") == job), None)
    if not j:
        raise Unreadable("no longer on the company's board", "gone")
    return dict(title=j.get("title") or "", location=j.get("location") or "", text=j.get("descriptionPlain") or strip_html(j.get("descriptionHtml")),
                deadline="")


def _workday(host, path):
    parts = [x for x in path.split("/") if x]
    if parts and re.match(r"^[a-z]{2}([-_][A-Za-z]{2,4})?$", parts[0]):
        parts = parts[1:]
    if "job" not in parts or parts.index("job") == 0:
        raise Unreadable("not a link to one job")
    i = parts.index("job")
    rest = [x for x in parts[i + 1:] if x not in ("apply", "applyManually", "autofillWithResume")]
    try:
        d = _json("https://%s/wday/cxs/%s/%s/job/%s" % (host, host.split(".")[0], parts[i - 1], "/".join(rest)), {"Accept-Language": "en,*;q=0.5"}).get("jobPostingInfo") or {}
    except urllib.error.HTTPError as e:
        # For a posting that was taken down, Workday answers "403, S22, permission denied". Its page then says that it does not exist.
        if e.code == 403 and "S22" in e.read(2000).decode("utf-8", "replace"):
            raise Unreadable("the posting is closed", "gone")
        raise
    if d.get("posted") is False or d.get("canApply") is False:
        raise Unreadable("the posting is closed", "gone")
    where, country = d.get("location") or "", (d.get("country") or {}).get("descriptor") or ""
    return dict(title=d.get("title") or "", location="%s, %s" % (where, country) if country and country not in where else where, text=strip_html(d.get("jobDescription")), deadline=(d.get("endDate") or "")[:10])


def _smartrecruiters(company, job):
    d = _json("https://api.smartrecruiters.com/v1/companies/%s/postings/%s" % (quote(company), quote(job)))
    if d.get("active") is False:
        raise Unreadable("the posting is closed", "gone")
    sections = (d.get("jobAd") or {}).get("sections") or {}
    text = "\n".join("%s\n%s" % (s.get("title") or "", strip_html(s.get("text"))) for s in sections.values() if isinstance(s, dict))
    return dict(title=d.get("name") or "", location=(d.get("location") or {}).get("fullLocation") or "", text=text, deadline="")


def _eightfold(host, job):
    """Microsoft, Qualcomm and others."""
    owner = host.split(".")[0] if host.endswith("eightfold.ai") else host.split(".")[-2]
    d = _json("https://%s/api/pcsx/position_details?position_id=%s&domain=%s.com&hl=en" % (host, job, owner), BROWSER).get("data") or {}
    return dict(title=d.get("name") or "", location=d.get("location") or "", text=strip_html(d.get("jobDescription")), deadline="")


def _workable(account, code):
    d = _json("https://apply.workable.com/api/v2/accounts/%s/jobs/%s" % (quote(account), quote(code)), BROWSER)
    loc = d.get("location") or {}
    text = "\n".join("%s\n%s" % (k.capitalize(), strip_html(d.get(k))) for k in ("description", "requirements", "benefits") if d.get(k))
    return dict(title=d.get("title") or "", location=", ".join(x for x in (loc.get("city"), loc.get("country")) if x), text=text, deadline="")


def _oracle(host, site, job):
    q = "expand=all&onlyData=true&finder=ById;Id=%%22%s%%22,siteNumber=%s" % (job, site)
    items = _json("https://%s/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?%s" % (host, q), BROWSER).get("items") or []
    if not items:
        raise Unreadable("the posting is gone", "gone")
    d = items[0]
    text = "\n".join(strip_html(d.get(k)) for k in ("ExternalDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr") if d.get(k))
    return dict(title=d.get("Title") or "", location=d.get("PrimaryLocation") or "", text=text, deadline=(d.get("ExternalPostedEndDate") or "")[:10])


def _apple(url):
    page = fetch(url, 25, BROWSER, tries=2, again=BROKEN)
    m = re.search(r'(?s)__staticRouterHydrationData\s*=\s*JSON\.parse\((".*?")\);', page)
    d = json.loads(json.loads(m.group(1)))["loaderData"]["jobDetails"]["jobsData"] if m else {}
    heads = (("jobSummary", ""), ("description", "Description"), ("minimumQualifications", "Minimum qualifications"), ("preferredQualifications", "Preferred qualifications"))
    text = "\n".join("%s\n%s" % (title, strip_html(d.get(k))) for k, title in heads if isinstance(d.get(k), str))
    return dict(title=d.get("postingTitle") or "", location="", text=text, deadline="")


def _amazon(job):
    """The page itself sends programs elsewhere, the public search knows every job by its number."""
    from .sources import amazon_job
    d = _json("https://www.amazon.jobs/en/search.json?base_query=%s&result_limit=5" % quote(job))
    j = next((x for x in d.get("jobs") or [] if str(x.get("id_icims")) == job), None)
    if not j:
        raise Unreadable("the posting is gone", "gone")
    p = amazon_job(j)
    return dict(title=p["title"], location="; ".join(p["locations"][:3]), text=p["text"], deadline="", url=p["url"])


def _bamboohr(org, job):
    d = (_json("https://%s.bamboohr.com/careers/%s/detail" % (org, job)).get("result") or {}).get("jobOpening") or {}
    where = d.get("location") or {}
    return dict(title=d.get("jobOpeningName") or "", location=", ".join(x for x in (where.get("city"), where.get("state"), where.get("addressCountry")) if x), text=strip_html(d.get("description")), deadline="")


def greenhouse_names(url, company=""):
    """How the Greenhouse board of a company is probably called when its own site shows the job: like the site or the company."""
    host = urlsplit(url).netloc.lower().split(":")[0].split(".")
    name = host[-3] if len(host) > 2 and host[-2] in ("co", "com") else host[-2]
    called = norm(company)
    return [x for x in dict.fromkeys((name, name.replace("-", ""), name.replace("careers", "").replace("jobs", ""), re.sub(r"(hq|inc|labs?|app)$", "", name), re.sub(r"^(weare|join|with|get)", "", name),
                                      called.replace(" ", ""), called.split(" ")[0])) if x]


def _greenhouse_embedded(url, job, company=""):
    for org in greenhouse_names(url, company):
        try:
            return _greenhouse(org, job)
        except Exception as e:
            if getattr(e, "code", None) != 404:
                raise
    return _page(url)


def _hacker_news(item):
    d = _json("https://hn.algolia.com/api/v1/items/%s" % quote(item))
    return dict(title="", location="", text=strip_html(d.get("text")), deadline="")


def _job_posting(node):
    """Finds the schema.org JobPosting inside a JSON-LD block, however deeply it is nested."""
    if isinstance(node, list):
        return next((x for x in map(_job_posting, node) if x), None)
    if isinstance(node, dict):
        kind = node.get("@type")
        if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
            return node
        return _job_posting(node.get("@graph"))
    return None


def _with_lines(text, shown):
    """Some sites take the tags out of their data, and every line break with them. The page that people see still has them."""
    if "\n" in text or len(text) < 600:
        return text
    at = [i for i, c in enumerate(shown) if c.isalnum()]
    flat, want = "".join(shown[i] for i in at), "".join(c for c in text if c.isalnum())
    start = flat.find(want[:60])
    same = len(os.path.commonprefix([flat[start:], want])) if start >= 0 else 0  # after the text there may be rests of a style sheet
    if same <= 0.8 * len(want):
        return text
    end = at[start + same - 1] + 1
    return shown[at[start]:end] + re.match(r"[^\w\s]{0,3}", shown[end:]).group()  # with the full stop


def _words_of(j, page=""):
    """The whole text of a JobPosting. Some sites keep the description short and put the rest into other fields, often the same text several times."""
    parts = []
    for k in ("description", "responsibilities", "qualifications", "educationRequirements", "experienceRequirements", "skills", "jobBenefits"):
        t = strip_html(strip_html(j[k])) if isinstance(j.get(k), str) else ""
        if t and (k == "description" or (len(t) > 150 and not any(t[40:140] in x for x in parts))):
            parts.append(t)
    if any("\n" not in x for x in parts):
        shown = strip_html(re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", page))
        parts = [_with_lines(x, shown) for x in parts]
    return "\n".join(parts[1:] if len(parts) > 1 and len(parts[0]) < 400 and len(parts[1]) > 1000 else parts)  # only an introduction


def _inside(page, start, tag):
    """What stands between an opening tag, which ends at start, and its closing tag."""
    depth = 1
    for m in re.finditer(r"(?i)<(/?)%s\b[^>]*>" % tag, page[start:start + MB]):
        depth += -1 if m.group(1) else 1
        if not depth:
            return page[start:start + m.start()]
    return page[start:start + 60000]


def _microdata(page):
    """The JobPosting of a page that has it in its tags, as all careers sites made with SuccessFactors do. None without a description."""
    parts = lambda name: [strip_html(_inside(page, m.end(), m.group(1))) for m in re.finditer(r"""(?i)<(\w+)\b[^>]*\bitemprop=["']%s["'][^>]*>""" % name, page) if m.group(1).lower() != "meta"]
    meta = lambda name: [html.unescape(x) for x in re.findall(r"""(?i)<meta\b[^>]*\bitemprop=["']%s["'][^>]*\bcontent=["']([^"']*)""" % name, page)]
    text = "\n".join(dict.fromkeys(x for x in parts("description") if x))
    if len(text) < MIN_TEXT:
        return None
    where = [re.sub(r",\s*[\d -]{4,10}$", "", x) for x in meta("streetAddress") or meta("addressLocality")]  # without the postcode
    posted = re.match(r"^\w{3} (\w{3}) (\d\d) [\d:]+ \w+ (\d{4})$", (meta("datePosted") or [""])[0])
    return dict(title=(parts("title") or [""])[0], location="; ".join(where[:6]), text=text, deadline="", generated=True,
                posted="%s-%02d-%s" % (posted.group(3), MONTHS.index(posted.group(1)) + 1, posted.group(2)) if posted and posted.group(1) in MONTHS else (meta("datePosted") or [""])[0][:10])


MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
DATE = re.compile(r"^\d{4}-\d\d-\d\d$")
PROSE = re.compile(r"desc|content|qualif|respons|require|overview|summary|body|role|company|text|html", re.I)


def _embedded(page):
    """The text of a posting that its page builds in the browser: from the data that the page carries with it."""
    found, title = {}, ""

    def walk(node, key):
        nonlocal title
        if isinstance(node, dict):
            for k, v in node.items():
                if re.search(r"i18n|translat|locale", k, re.I):  # the words of the page, not of the posting
                    continue
                if not title and k in ("jobTitle", "jobPostingTitle", "jobReqTitle") and isinstance(v, str):
                    title = v
                walk(v, k)
        elif isinstance(node, list):
            for v in node[:50]:
                walk(v, key)
        elif isinstance(node, str) and len(node) >= 200 and node.count(" ") > len(node) / 15 and PROSE.search(key or ""):
            found.setdefault(strip_html(strip_html(node)), None)

    for block in re.findall(r"""(?is)<script[^>]*(?:id=["']__NEXT_DATA__["']|type=["']application/json["'])[^>]*>(.*?)</script>""", page):
        try:
            walk(json.loads(block.strip(), strict=False), "")
        except (ValueError, RecursionError):
            continue
    return title, "\n".join(found)[:40000]


def _page(url):
    page, final = fetch_page(url, 25, BROWSER, tries=2, limit=8 * MB, again=BROKEN)
    if urlsplit(final).netloc.lower() != urlsplit(url).netloc.lower():  # a short link: read the job site it leads to
        known = _route(final)
        if known:
            return dict(known(), url=final)
    for block in re.findall(r"(?is)<script[^>]*application/ld\+json[^>]*>(.*?)</script>", page):
        try:
            j = _job_posting(json.loads(block.strip(), strict=False))
        except ValueError:
            continue
        words = _words_of(j, page) if j else ""
        if j and (j.get("description") or len(words) >= MIN_TEXT):
            until, posted = (str(j.get(k) or "")[:10] for k in ("validThrough", "datePosted"))
            by = j.get("hiringOrganization")
            return dict(title=html.unescape(str(j.get("title") or "")), location="; ".join(place_of(j.get("jobLocation"))[:3]), text=words, posted=posted if DATE.match(posted) else "",
                        deadline=until if DATE.match(until) else "", generated=True, url=final, company=strip_html(str((by.get("name") if isinstance(by, dict) else by) or "")).strip()[:120])
    tagged = _microdata(page)
    if tagged:
        return dict(tagged, url=final)
    m = re.search(r"(?is)<main[^>]*>(.*?)</main>", page) or re.search(r"(?is)<body[^>]*>(.*)</body>", page)
    title, text = "", strip_html(m.group(1) if m else page)
    if len(text) < MIN_TEXT:
        title, inside = _embedded(page)
        text = inside if len(inside) >= MIN_TEXT else text
    return dict(title=title, location="", text=text, deadline="", url=final)


def _ukg(host, company, job):
    d = _json("https://%s/ta/rest/ui/recruitment/companies/%%7C%s/job-requisitions/%s?lang=en-US" % (host, company, job), BROWSER)
    where = d.get("location") or {}
    return dict(title=d.get("job_title") or "", location=", ".join(x for x in (where.get("city"), where.get("state"), where.get("country")) if x),
                text="\n".join(strip_html(d.get(k)) for k in ("job_description", "job_requirement", "job_preview") if d.get(k)), deadline="")


def _route(url, company=""):
    """The reader for a known job site, or None."""
    u = urlsplit(url)
    host, path = u.netloc.lower().split(":")[0], unquote(u.path)
    query = parse_qs(u.query)
    m = re.match(r"^/(?:embed/job_app/?)?([^/]+)/jobs/(\d+)", path)
    if host.endswith("greenhouse.io") and m:
        return lambda: _greenhouse(m.group(1), m.group(2))
    if host.endswith("greenhouse.io") and query.get("for") and query.get("token"):
        return lambda: _greenhouse(query["for"][0], query["token"][0])
    m = re.match(r"^/([^/]+)/([0-9a-f-]{30,})", path)
    if host in ("jobs.lever.co", "jobs.eu.lever.co") and m:
        return lambda: _lever(m.group(1), m.group(2), ".eu." in host)
    if host == "jobs.ashbyhq.com" and m:
        return lambda: _ashby(m.group(1), m.group(2))
    if host.endswith("myworkdayjobs.com") or host.endswith("myworkdaysite.com"):
        return lambda: _workday(u.netloc, u.path)
    m = re.match(r"^/([^/]+)/(\d+)", path)
    if host == "jobs.smartrecruiters.com" and m:
        return lambda: _smartrecruiters(m.group(1), m.group(2))
    m = re.match(r"^(?:/[a-z-]+)?/careers/job/(\d{6,})", path)
    if m and "pinterest" not in host:
        return lambda: _eightfold(host, m.group(1))
    m = re.match(r"^/([^/]+)/j/([0-9A-Za-z]+)", path)
    if host == "apply.workable.com" and m:
        return lambda: _workable(m.group(1), m.group(2))
    m = re.search(r"/sites/([^/]+)/(?:requisitions/preview|job)/(\d+)", path)
    if m and (host.endswith("oraclecloud.com") or "/hcmUI/CandidateExperience/" in path):  # some companies show it at their own address
        return lambda: _oracle(host, m.group(1), m.group(2))
    if host == "jobs.apple.com" and "/details/" in path:
        return lambda: _apple(url)
    m = re.search(r"/jobs?/(\d+)", path)
    if host in ("amazon.jobs", "www.amazon.jobs", "atoz.amazon", "hiring.amazon.com") and m:
        return lambda: _amazon(m.group(1))
    m = re.match(r"^/careers/(\d+)", path)
    if host.endswith(".bamboohr.com") and m:
        return lambda: _bamboohr(host.split(".")[0], m.group(1))
    m = re.match(r"^/ta/(\w+)\.careers", path)
    if host.endswith("saashr.com") and m and query.get("ShowJob"):
        return lambda: _ukg(host, m.group(1), query["ShowJob"][0])
    if host.endswith("icims.com") and "in_iframe" not in query:
        return lambda: _page(url.split("?")[0] + "?in_iframe=1")
    if query.get("gh_jid", [""])[0].isdigit():
        return lambda: _greenhouse_embedded(url, query["gh_jid"][0], company)
    if host == "news.ycombinator.com" and query.get("id"):
        return lambda: _hacker_news(query["id"][0])
    return None


# ---------------------------------------------------------------- the pace
# These services count the requests to all their customers together, so all their addresses share one pace.
SHARED = {"myworkdayjobs.com": "workday", "myworkdaysite.com": "workday", "greenhouse.io": "greenhouse", "ashbyhq.com": "ashby", "lever.co": "lever",
          "smartrecruiters.com": "smartrecruiters", "icims.com": "icims", "oraclecloud.com": "oracle", "eightfold.ai": "eightfold"}
GAP = {"workday": 2.0, "icims": 1.0}  # seconds between two requests; everyone else gets the usual one
USUAL_GAP = 0.35
PATIENCE = 75  # a site that wants a longer pause is left for the next round


def site(url, board=None):
    """The service behind a link."""
    if board and board[0]:
        return board[0]
    host = urlsplit(url or "").netloc.lower().split(":")[0]
    if "gh_jid=" in (url or ""):
        return "greenhouse"
    return next((name for end, name in SHARED.items() if host == end or host.endswith("." + end)), host)


class Pace:
    """Keeps the requests to one site apart, and waits longer when the site says that it has had enough."""

    def __init__(self, clock=time.time, sleep=time.sleep):
        self.clock, self.sleep, self.lock = clock, sleep, threading.Lock()
        self.next, self.gap, self.refusals, self.off = {}, {}, {}, {}
        self.until = 0  # a search with a time limit does not wait for a site beyond this moment

    def wait(self, where):
        """Sleeps until it is this request's turn. Raises "busy" when that would take too long."""
        with self.lock:
            now = self.clock()
            if self.off.get(where, 0) > now:
                raise Unreadable("this network does not reach the site", "blocked")
            at = max(now, self.next.get(where, 0))
            if at - now > PATIENCE or (at > now and self.until and at > self.until):
                raise Unreadable("the site wants fewer requests", "busy")
            self.next[where] = at + self.gap.get(where, GAP.get(where, USUAL_GAP))
        if at > now:
            self.sleep(at - now)

    def refused(self, where, after=0):
        """The site answered "too many requests": 20 seconds of rest, then 45, then ten minutes."""
        with self.lock:
            n = self.refusals[where] = self.refusals.get(where, 0) + 1
            self.gap[where] = min(10.0, 1.5 * max(1.0, self.gap.get(where, GAP.get(where, USUAL_GAP))))
            self.next[where] = self.clock() + max(after, (20, 45, 600)[min(n, 3) - 1])

    def blocked(self, where):
        """This network does not let the app through, as in the workspace of some assistants: do not queue up for it."""
        with self.lock:
            self.off[where] = self.clock() + 600

    def answered(self, where):
        with self.lock:
            self.refusals[where] = 0
            if where in self.gap:
                self.gap[where] = max(GAP.get(where, USUAL_GAP), self.gap[where] * 0.97)


PACE = Pace()


def _seconds(value):
    """Retry-After as seconds; a date there is rare and is ignored."""
    return min(int(value), 3600) if str(value or "").strip().isdigit() else 0


def _why(e):
    """Turns what went wrong into an Unreadable."""
    code = getattr(e, "code", None)
    if code in (404, 410):
        return Unreadable("the posting is gone", "gone")
    if code in (400, 401, 403, 405, 406, 451):
        return Unreadable("the site answered %s" % code, "refused")
    if code:
        return Unreadable("the site answered %s" % code, "silent")
    if isinstance(e, OSError):  # no network, a firewall, a timeout
        return Unreadable("the site could not be reached", "blocked" if "Tunnel connection failed" in str(e) else "silent")
    return Unreadable("the page has an unexpected form")


def politely(where, get):
    """The result of get(), when it is this site's turn. What goes wrong becomes an Unreadable."""
    for _ in range(3):
        PACE.wait(where)
        try:
            d = get()
            PACE.answered(where)
            return d
        except Unreadable:
            PACE.answered(where)
            raise
        except Exception as e:
            if getattr(e, "code", None) != 429:
                problem = _why(e)
                if problem.kind == "blocked":
                    PACE.blocked(where)
                raise problem
            PACE.refused(where, _seconds(e.headers.get("Retry-After") if e.headers else 0))
    raise Unreadable("the site wants fewer requests", "busy")


def read(url, board=None, company=""):
    """{title, location, text, deadline, url} for a posting's link. Raises Unreadable."""
    if not re.match(r"^https?://", url or ""):
        raise Unreadable("no link")
    if board and board[0] == "greenhouse" and board[2]:
        get = lambda: _greenhouse(board[1], board[2])
    else:
        get = lambda: (_route(url, company) or (lambda: _page(url)))()
    d = politely(site(url, board), get)
    if not readable(d["text"]):
        raise Unreadable("the page is not text")
    if len(d["text"]) < MIN_TEXT:
        if re.search(r"no longer (available|accepting|open)|position (has been|is) (filled|closed)|job (is )?(closed|expired)|page you are looking for", d["text"], re.I):
            raise Unreadable("the posting is closed", "gone")
        raise Unreadable("the page shows its text only in a browser")
    d.setdefault("url", url)
    return d
