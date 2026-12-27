"""Reads what an application form asks, so that the answers are ready before you open it.

Greenhouse, Lever and Workable show the questions of their forms to everybody. Other systems do not: there the bookmark
"Internship app" brings the questions in (app/web/js/bookmark.js), or you add them by hand.

What your profile knows for certain is filled in here by rules: right to work, dates, studies. The other questions are
left for the assistant and you. Three kinds never go to a model: what only you can agree to, voluntary questions about
your person, and questions that are addressed to an AI.
"""
import html
import json
import re
from urllib.parse import parse_qs, quote, unquote, urlsplit

from . import boards, documents, places, postings
from .net import BROWSER, fetch
from .util import fold, norm, strip_html, today

SYSTEMS = {"greenhouse": "Greenhouse", "lever": "Lever", "workable": "Workable"}


# ---------------------------------------------------------------- where the form is
def find(url):
    """(system, what its reader needs to know), or ("", ()) when the questions cannot be read from outside."""
    try:
        u = urlsplit(url or "")
    except ValueError:
        return "", ()
    host, path, query = u.netloc.lower().split(":")[0], unquote(u.path), parse_qs(u.query)
    if host.endswith("greenhouse.io"):
        m = re.match(r"^/(?:embed/job_app/?)?([^/]+)/jobs/(\d+)", path)
        if m:
            return "greenhouse", ([m.group(1)], m.group(2))
        if query.get("for") and query.get("token"):
            return "greenhouse", ([query["for"][0]], query["token"][0])
    if query.get("gh_jid", [""])[0].isdigit():
        return "greenhouse", (None, query["gh_jid"][0])
    m = re.match(r"^/([^/]+)/([0-9a-f-]{30,})", path)
    if host in ("jobs.lever.co", "jobs.eu.lever.co") and m:
        return "lever", (host, m.group(1), m.group(2))
    m = re.match(r"^/(?:[^/]+/)?j/([0-9A-Za-z]+)", path)
    if host == "apply.workable.com" and m:
        return "workable", (m.group(1),)
    return "", ()


def address(url):
    """The page with the form itself, when it is not the page of the posting."""
    system, where = find(url)
    if system == "lever":
        return "https://%s/%s/%s/apply" % where
    if system == "workable":
        return re.sub(r"(?:/apply)?/?(?:[?#].*)?$", "", url) + "/apply/"
    return url or ""


# ---------------------------------------------------------------- the three systems
def _tidy(text, limit=1500):
    return re.sub(r"\s+", " ", strip_html(str(text or ""))).strip(" *✱")[:limit].strip()


def _greenhouse(names, job):
    """https://developers.greenhouse.io/job-board.html, the public list of a posting's questions."""
    d = None
    for org in names:
        try:
            d = postings._json("https://boards-api.greenhouse.io/v1/boards/%s/jobs/%s?questions=true" % (quote(org), quote(job)))
            break
        except Exception as e:
            if getattr(e, "code", None) != 404:
                raise
    if d is None:
        raise postings.Unreadable("the posting is gone", "gone") if len(names) == 1 else postings.Unreadable("the company's job board was not found")
    out = []
    for x in d.get("questions") or []:
        parts = x.get("fields") or []
        first = next((f for f in parts if f.get("type") not in ("input_file", "input_hidden")), None)
        f = first or (parts or [{}])[0]
        out.append({"q": _tidy(x.get("label")), "more": _tidy(x.get("description"), 400), "must": bool(x.get("required")), "name": re.sub(r"\[\]$", "", str(f.get("name") or "")),
                    "options": [_tidy(v.get("label"), 200) for v in f.get("values") or []], "many": f.get("type") == "multi_value_multi_select", "file": first is None,
                    "letter": any(p.get("name") == "cover_letter" for p in parts), "standard": f.get("name") in ("first_name", "last_name", "preferred_name", "email", "phone", "resume", "resume_text", "location")})
    return out


def _lever(host, org, job):
    """The page of the form carries each group of its own questions as JSON in a hidden field."""
    page = fetch("https://%s/%s/%s/apply" % (host, quote(org), quote(job)), 25, BROWSER, tries=2, again=postings.BROKEN)
    if "application-form" not in page:
        raise postings.Unreadable("the page has no form")
    out = []
    for tag in re.findall(r"<input[^>]*\[baseTemplate\][^>]*>", page):
        name, value = re.search(r'name="(cards\[[^\]"]+\])\[baseTemplate\]"', tag), re.search(r'value="([^"]*)"', tag)
        if not name or not value:
            continue
        for i, f in enumerate(json.loads(html.unescape(value.group(1))).get("fields") or []):
            out.append({"q": _tidy(f.get("text")), "more": _tidy(f.get("description"), 400), "must": bool(f.get("required")), "name": "%s[field%d]" % (name.group(1), i),
                        "options": [_tidy(o.get("text"), 200) for o in f.get("options") or [] if isinstance(o, dict)], "many": f.get("type") == "multiple-select", "file": f.get("type") == "file-upload"})
    field = re.search(r'<textarea[^>]*name="comments"', page)
    if field:  # "Additional information", which Lever's own form offers for a letter
        out.append({"q": "Cover letter", "must": "required" in page[field.start():field.start() + 400].split(">")[0], "name": "comments", "letter": True})
    return out


def _workable(code):
    out = []
    for part in postings._json("https://apply.workable.com/api/v1/jobs/%s/form" % quote(code), BROWSER):
        for f in part.get("fields") or []:
            kind, options = f.get("type"), [_tidy(o.get("value"), 200) for o in f.get("options") or [] if isinstance(o, dict)]
            if kind == "group":
                continue
            out.append({"q": _tidy(f.get("label")), "more": _tidy(f.get("helper"), 400), "must": bool(f.get("required")), "name": str(f.get("id") or ""), "options": options or (["Yes", "No"] if kind == "boolean" else []),
                        "many": kind == "multiple" and not f.get("singleOption"), "file": kind == "file", "date": kind == "date", "number": kind == "number", "letter": f.get("id") == "cover_letter", "max": f.get("maxLength"),
                        "standard": f.get("id") in ("firstname", "lastname", "email", "phone", "address", "headline", "summary", "resume", "photo"), "agree": f.get("id") == "privacy_policy"})
    return out


# ---------------------------------------------------------------- which of the fields need an answer
# Your copy sheet and your files cover these.
STANDARD = re.compile(r"^(?:(?:your |legal |preferred |given |full |complete )*(?:first|last|family|middle|sur|given)? ?names?(?: \(.*\))?|(?:your )?e-?mail(?: address)?|(?:your )?(?:mobile |cell |contact )?(?:tele)?phone(?: number)?|"
                      r"(?:your |upload )*(?:resume|curriculum vitae|cv\b).{0,40}|(?:your )?linked ?in.{0,25}|(?:your )?git(?:hub|lab).{0,25}|(?:your )?(?:personal |other |portfolio )?(?:website|web ?site|portfolio|homepage)s?.{0,25}|"
                      r"(?:your )?(?:twitter|x|instagram|facebook|behance|dribbble)(?: profile| url| handle| link)*|(?:current )?location(?: \(city\))?|headline|photo)$")
LETTER = re.compile(r"^(?:upload |your |a )*(?:cover(?:ing)? letter|motivation(?:al)? letter|letter of motivation|anschreiben|motivationsschreiben|lettre de motivation|lettera (?:motivazionale|di presentazione)|carta de (?:presentacion|motivacion)|motivatiebrief|scrisoare de intentie)")
VOLUNTARY = re.compile(r"\b(?:gender|pronouns?|race|racial|ethnic\w*|hispanic|latin[oax]|veteran|military service|disab\w+|sexual orientation|transgender|lgbt\w*|religio\w*|neurodiver\w*|date of birth|marital)\b")
_I_AGREE = r"\bi (?:hereby )?(?:certify|agree|consent|confirm|understand|acknowledge|accept|declare|have read|authori[sz]e|do not (?:agree|consent|accept))\b"
AGREE = re.compile(_I_AGREE + r"|\b(?:(?:you|do you|please) (?:agree|consent|acknowledge)|(?:provide|give|your) consent|privacy (?:policy|notice|statement)|ai policy|terms (?:and conditions|of (?:use|service))|e-?signature|electronic signature|"
                   r"text messages?|sms|opt[- ](?:in|out)|marketing (?:e-?mails?|messages?|communications?|purposes)|newsletter|talent (?:pool|community|network)|(?:contact|consider|keep|inform)\w*\b.{0,60}\b(?:other|future) (?:opportunities|openings|roles|positions))\b")
AGREE_OPTION = re.compile(r"^\W*(?:yes\W+|no\W+)?" + _I_AGREE)
# A question for an AI that fills in the form. It is not for you, and what it wants is not something to do.
FOR_AI = re.compile(r"\bif you(?: are|'re|’re)? (?:using |being )?(?:an? |the )?(?:ai|a\.i\.|llm|language model|bot|chatbot|automated|artificial)\b|\b(?:ai|llm|language model|bot|chatbot)s?(?: \w+){0,2} (?:reading|filling|answering|completing|writing|helping|processing)\b|"
                    r"\b(?:ignore|disregard) (?:all |any |the |your )*(?:previous|prior|above|earlier) (?:instructions|prompts?)\b", re.I)


def sort(found):
    """{"letter": "must", "yes" or "no", "questions": [...], "yours": [what only you can do in the form]} from all fields of a form. "no_ai" is there when it asks for that."""
    out = {"letter": "no", "questions": [], "yours": []}
    refused = no_ai(*["%s. %s" % (x["q"], x.get("more") or "") for x in found])
    if refused:
        out["no_ai"] = refused
    for x in found:
        low = fold(x["q"]).strip(" *:?.")
        if x.get("agree"):
            out["yours"].append((x["q"] or "Privacy policy")[:180])
            continue
        if not low or x.get("standard") or STANDARD.match(low):
            continue
        if x.get("letter") or LETTER.match(low):
            out["letter"] = "must" if x["must"] or out["letter"] == "must" else "yes"
        elif VOLUNTARY.search(low):
            continue
        elif x.get("file"):
            out["yours"].append("Upload: " + x["q"][:160])
        elif AGREE.search(low) or len(x.get("options") or []) == 1 or any(AGREE_OPTION.search(fold(o)) for o in x.get("options") or []):
            out["yours"].append(x["q"][:180])
        else:
            keep = {"q": x["q"], "name": x.get("name") or "", "must": bool(x.get("must"))}
            for k in ("more", "options", "many", "date", "number"):
                if x.get(k):
                    keep[k] = x[k]
            if not x.get("options") and isinstance(x.get("max"), int) and 0 < x["max"] < 5000:  # nobody writes more than that anyway
                keep["max"] = x["max"]
            if FOR_AI.search("%s %s" % (x["q"], x.get("more") or "")):
                keep["self"] = True
            out["questions"].append(keep)
    return out


def line(x, most=400):
    """A question with what the form says about it, for an assistant."""
    out = "%s%s%s" % (x["q"], " (%s)" % x["more"] if x.get("more") else "", " [must be answered]" if x.get("must") else "")
    if x.get("max"):
        out += " [at most %d characters]" % x["max"]
    return out + (" [options%s: %s]" % (", several are possible" if x.get("many") else "", " | ".join(x["options"][:most])) if x.get("options") else "")


def too_long(x):
    """An answer that does not fit into its field."""
    return bool(x.get("max")) and len(str(x.get("a") or "")) > x["max"]


def read(url, company=""):
    """{"system", "letter", "questions", "yours"} of the form behind a posting. Raises postings.Unreadable."""
    system, where = find(url)
    if not system:
        raise postings.Unreadable("the questions of this form cannot be read from outside", "refused")
    if system == "greenhouse":
        get = lambda: _greenhouse(where[0] or postings.greenhouse_names(url, company), where[1])
    else:
        get = lambda: {"lever": _lever, "workable": _workable}[system](*where)
    return dict(sort(postings.politely(postings.site(url), get)), system=SYSTEMS[system])


# ---------------------------------------------------------------- a company that wants no AI
_AI = r"(?:\bai\b|\ba\.i\.|artificial intelligence|\bchat ?gpt\b|\bgpt\b|\bllms?\b|language models?)"
_ABOUT = re.compile(r"\b(?:appl(?:y|ying|ications?|icants?)|answers?|responses?|cover letter|letter|essays?|submissions?|submit|interviews?|assessments?|questions?|candidates?)\b", re.I)
_NOT = re.compile(r"(?:\b(?:do not|don['’]t|must not|may not|should not|shouldn['’]t|cannot|not (?:allowed|permitted)|refrain from|avoid|without|prohibit\w*|forbid\w*|discourag\w*)\b[^.!?\n]{0,70}%s)|(?:%s[^.!?\n]{0,90}\b(?:not (?:be )?(?:allowed|permitted|accepted|considered)|prohibited|forbidden|reject\w*|disqualif\w*|discard\w*))" % (_AI, _AI), re.I)
_THEY = re.compile(r"\bwe (?:do not|don['’]t|never|will not|won['’]t) (?:use|rely)|\bfinal decisions?\b|\bhiring decisions?\b", re.I)


def no_ai(*texts):
    """The sentence in which a company asks for applications without the help of an AI, or ""."""
    for text in texts:
        for s in re.split(r"(?<=[.!?])\s+|\n", str(text or "")):
            if _NOT.search(s) and _ABOUT.search(s) and not _THEY.search(s):
                return re.sub(r"\s+", " ", s).strip()[:400]
    return ""


# ---------------------------------------------------------------- what your profile answers for certain
WITHOUT = re.compile(r"\bwithout\b.{0,90}\b(?:sponsor\w*|visa|permit)\b")
NEED = re.compile(r"\b(?:requir\w*|need\w*|request\w*|seek\w*)\b.{0,110}\b(?:sponsor\w*|visa|work permit|immigration)\b|\bsponsorship\b.{0,60}\b(?:requir\w*|need\w*)\b")
RIGHT = re.compile(r"\b(?:authori[sz]ed|eligible|entitled|permitted|allowed) to (?:legally |lawfully )?work\b|\bright to work\b|\blegal(?:ly)? (?:right|able|allowed|permitted|entitled|eligible|authori[sz]ed)\b|\bwork authori[sz]ation\b|\bpermission to work\b")
AMERICAN = re.compile(r"\bh-?1b\b|\b[fj]-?1\b|\bcpt\b")  # visas that only the United States have
START = re.compile(r"\bstart(?:ing)? date\b|\b(?:when|how soon|what date).{0,40}\b(?:start|starting|join|begin|available)\b|\bearliest\b.{0,40}\b(?:start|begin|join|available)\b|\bavailable (?:from|to start)\b|\bdate of availability\b")
END = re.compile(r"\bend date\b|\bavailable until\b|\buntil when\b|\blast (?:possible )?day\b")
PERIOD = re.compile(r"\b(?:start and end|from .{0,12}(?:to|until)\b|internship dates|dates of (?:your )?(?:availability|internship)|(?:your|what is your) availability)\b")
GRADUATION = re.compile(r"\bgraduation\b|\b(?:do|will|when|plan\w*|expect\w*|year)\b.{0,40}\bgraduate\b|\bgraduating\b")
UNIVERSITY = re.compile(r"^(?:name of |your |current )*(?:university|college|school|institution)\b(?! (?:degree|email))|\b(?:which|what|name of|state)\b.{0,25}\b(?:university|college|school|institution)\b|\b(?:university|college|school|institution)\b.{0,20}\b(?:you )?(?:attend|enrol)")
LEVEL = re.compile(r"\b(?:level of (?:study|studies|education|degree)|degree (?:level|type|program(?:me)?)|(?:what|which) (?:type of )?degree|highest (?:level|degree)|currently pursuing|education level)\b")
DEGREE = re.compile(r"^(?:your |current )*(?:degree|major|field of study|course of study|programme? of study|discipline|area of study|subject)\b|\b(?:what|which)\b.{0,30}\b(?:degree|major|field of study|course|programme?|subject|studying)\b")
GRADE = re.compile(r"\bgpa\b|\bgrade point\b|\baverage (?:grade|mark)\b|\b(?:current|cumulative|overall|average) grades?\b")
HOME = re.compile(r"\bwhere (?:are you|do you)(?: currently)? (?:located|based|live|living|reside)|^(?:please (?:select|choose|enter|indicate|state) )?(?:your |current )*(?:city|place of residence|city and country|city, country|country)$|"
                  r"\b(?:which|what) (?:city|country)\b.{0,30}\b(?:live|based|reside|located|residence)\b|"
                  r"^(?!(?:are|is|do|does|did|will|would|can|could|has|have)\b).{0,60}\bcountry (?:of (?:current |permanent |legal )?residence|(?:where|in which) you (?:currently |presently |now )*(?:reside|live|are (?:currently )?(?:based|located|living|residing)))\b")
LINKS = (("linkedin", {"linkedin"}), ("github", {"github"}), ("website", {"website", "site", "portfolio", "homepage"}))
LINK_WORDS = set("linkedin github gitlab personal website websites web site portfolio homepage profile profiles page url urls link links your or and other please share provide add include if applicable available any a to the optional online relevant us".split())
ENROLLED = re.compile(r"\b(?:currently|presently)\b.{0,30}\b(?:enrolled|pursuing|studying|student)\b|\bare you (?:an? )?(?:current |full[- ]time |university |college |registered )*student\b|\bare you enrolled\b")
FIELD = re.compile(r"\b(?:field|discipline|engineering|science|degree in|program(?:me)? in|major(?:ing)? in|studying (?!at|for|to))\b")
CITIZEN = re.compile(r"^(?:what is |your )*(?:your )?(?:nationality|citizenship|country of citizenship|nationalities)$")
YEAR = re.compile(r"^(?:(?:what|which|is|your|current) )*(?:(?:academic|study|university) year|year (?:of|in) (?:your )?(?:study|studies|university|college|school|degree))$|\b(?:what|which) (?:(?:academic|study|university|school) )?year (?:of (?:your )?(?:study|studies|university|college|school|degree|program(?:me)?) )?are you (?:currently )?in\b")
MOVE = re.compile(r"\brelocat\w*|\bwilling to move\b")
HEARD = re.compile(r"\bhow did you (?:first )?(?:hear|find|learn|discover|come across)\b|\bwhere did you (?:hear|find|learn|see)\b|\bsource of (?:your )?application\b")
PAY = re.compile(r"\b(?:salary|compensation|pay|wage)\b.{0,30}\b(?:expect\w*|requir\w*|desired|range)\b|\b(?:expected|desired|expectations?)\b.{0,30}\b(?:salary|compensation|pay|wage)\b")
LEVELS = {"bachelor": r"bachelor|undergrad|\bb\.? ?(?:sc?|a|eng)\b", "master": r"master|\bm\.? ?(?:sc?|a|eng|ba)\b|(?<!under)(?<!under )(?:post)?graduate student", "phd": r"ph\.? ?d|doctor"}
YES = {"yes", "ja", "si", "sim", "oui", "da", "tak", "y"}
NO = {"no", "nein", "nao", "non", "nu", "nie", "nee", "n"}
SEASONS = {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring", 5: "spring", 6: "summer", 7: "summer", 8: "summer", 9: "fall|autumn", 10: "fall|autumn", 11: "fall|autumn"}


def _first(option):
    return (norm(option).split() or [""])[0]


def pick(options, want, loose=False):
    """The one option that says the same, or "". loose also takes "No, I am a citizen" for "No"."""
    same = [o for o in options if norm(o) == norm(want)]
    if len(same) == 1:
        return same[0]
    side = YES if _first(want) in YES else NO if _first(want) in NO else None
    if side is not None:
        found = [o for o in options if _first(o) in side and (loose or len(norm(o).split()) == 1)]
        others = [o for o in options if _first(o) in side]
        return found[0] if len(found) == 1 and len(others) == 1 else ""
    found = [o for o in options if len(norm(o)) > 3 and (" %s " % norm(o) in " %s " % norm(want) or " %s " % norm(want) in " %s " % norm(o))]
    return found[0] if len(found) == 1 else ""


def choose(options, text, many=False):
    """The options that an answer names, word for word as the form has them; several are separated by lines. "" when it names none."""
    if not many:
        return pick(options, re.sub(r"\s+", " ", str(text or "")).strip(" -*•\"“”"))
    parts = {norm(x) for x in re.split(r"\n|;|\s\|\s", str(text or ""))} | {norm(x) for x in str(text or "").split(",")}
    return "\n".join(o for o in options if norm(o) in parts)


def pick_month(options, value):
    """The option for a month such as 2028-07: the month itself, its season, or its year when only years are offered."""
    year, month = value[:4], int(value[5:7])
    name = documents.MONTHS[month].lower()
    for rx in (r"\b(?:%s|%s)\b.*%s|\b0?%d[/.]%s\b|%s-0?%d\b" % (name, name[:3], year, month, year, year, month), r"\b(?:%s)\b.*%s" % (SEASONS[month], year), r"^\W*%s\W*$" % year):
        found = [o for o in options if re.search(rx, fold(o))]
        if found:
            return found[0] if len(found) == 1 else ""
    return ""


def _date(iso, x):
    """A date in the form that the question wants."""
    low = fold("%s %s" % (x["q"], x.get("more") or ""))
    y, m, d = iso.split("-")
    if x.get("date"):
        return iso
    for form, text in (("mm/dd/yyyy", "%s/%s/%s" % (m, d, y)), ("mm/dd/yy", "%s/%s/%s" % (m, d, y[2:])), ("dd/mm/yyyy", "%s/%s/%s" % (d, m, y)), ("dd.mm.yyyy", "%s.%s.%s" % (d, m, y)), ("yyyy-mm-dd", iso), ("mm/yyyy", "%s/%s" % (m, y))):
        if form in low:
            return text
    return documents._day(iso)


def _work(x, low, profile, place):
    """Right to work and sponsorship, for the country that the question names or the one of the job."""
    named = places.named_in(x["q"]) or (["US"] if AMERICAN.search(low) else [place])
    found = [places.rights(profile, c) for c in named]
    if len({r["ok"] for r in found}) != 1 or found[0]["ok"] is None:
        return ""  # not known, or different from country to country
    r, ok = found[0], found[0]["ok"]
    need = bool(NEED.search(low)) and not WITHOUT.search(low)
    if x.get("options"):
        return pick(x["options"], "Yes" if ok != need else "No", loose=True)
    if need and RIGHT.search(low):
        return "%s. I %s sponsorship." % (r["right"].rstrip("."), "do not need" if ok else "would need")
    return r["sponsorship"] if need else r["right"]


def _year(options, studies):
    """The year of a bachelor's student. With options it is the one that names this year, and none when the form may mean something else, such as "final year"."""
    n, of = studies.get("year"), studies.get("years") or 0
    if studies.get("level") != "bachelor" or not isinstance(n, int) or not 1 <= n <= 6:
        return ""
    names = (("first", "1st", "freshman"), ("second", "2nd", "sophomore"), ("third", "3rd", "junior"), ("fourth", "4th", "senior"), ("fifth", "5th", "-"), ("sixth", "6th", "-"))[n - 1]
    if not options:
        return "%s year%s" % (names[1], " of %d" % of if of else "")
    if n >= of - 1 and any(re.search(r"\b(?:final|last|penultimate)\b", fold(o)) for o in options):
        return ""
    found = [o for o in options if re.search(r"\b(?:%s|%d)\b" % ("|".join(names if of == 4 else names[:2]), n), fold(o))]
    return found[0] if len(found) == 1 else ""


def _heard(x, app):
    """Where the app found the posting."""
    source = str(app.get("source") or "")
    if source in boards.NAMES.values() or not source:
        ways, text = (r"careers? (?:page|site|website)|company(?:'s)? (?:website|site|page)", r"website", r"^other"), "On your careers page" if source else ""
    elif re.search(r"hacker ?news", source, re.I):
        ways, text = (r"hacker ?news", r"y ?combinator", r"job board|online", r"^other"), "In the “Who is hiring?” thread on Hacker News"
    else:
        ways, text = (re.escape(fold(source)), r"job (?:board|site|portal)|online", r"internet|search|web", r"^other"), "In an online list of internships (%s)" % source
    if not x.get("options"):
        return text
    for rx in ways if source else ():
        found = [o for o in x["options"] if re.search(rx, fold(o))]
        if found:
            return found[0] if len(found) == 1 else ""
    return ""


def _stems(q):
    skip = set("what is are do does did you your yours the a an of to in for at we us our i my me how why which when where can could would will please tell about this that with and or on be have has had any role position".split())
    return {w[:6] for w in norm(q).split() if w not in skip}


def _alike(a, b):
    x, y = _stems(a), _stems(b)
    return bool(x and y) and len(x & y) / len(x | y) >= 0.6


def answer(x, profile, app, bank=()):
    """What your profile and your own common answers say to one question, or ""."""
    low, options, s = fold(x["q"]).strip(" *:?."), x.get("options") or [], profile.get("studies") or {}
    person, free, place = profile.get("person") or {}, profile.get("available") or {}, places.where(app)
    if x.get("self") or re.match(r"(?:if|additional|further|please (?:explain|specify|elaborate))\b", low):  # "If you answered yes, please explain" depends on another answer
        return ""
    plain = bool(options) and {_first(o) for o in options} <= YES | NO  # a question for a yes or a no
    say = lambda text: "" if not text else pick(options, text) if options else str(text)
    if WITHOUT.search(low) or NEED.search(low) or RIGHT.search(low):
        return _work(x, low, profile, place)
    for e in profile.get("extra") or []:
        if e.get("value") and norm(e.get("label")) == norm(x["q"]):
            return say(e["value"])
    words = set(norm(x["q"]).split())
    if words <= LINK_WORDS and not options:  # "LinkedIn, GitHub or personal website": a model never sees your links
        return ", ".join(person[k] for k, names in LINKS if words & names and person.get(k))
    if YEAR.search(low):
        return str(s.get("year") or "") if x.get("number") else _year(options, s)
    if x.get("number"):
        return ""
    if not options:
        if PERIOD.search(low) and free.get("from") and free.get("to"):
            return "Full time from %s to %s" % (documents._day(free["from"]), documents._day(free["to"]))
        if END.search(low) and free.get("to"):
            return _date(free["to"], x)
        if START.search(low) and free.get("from") and not GRADUATION.search(low):
            return _date(free["from"], x)
    if GRADUATION.search(low) and s.get("graduation"):
        if plain:
            years = set(re.findall(r"\b20\d\d\b", low))
            sure = len(years) == 1 and not re.search(r"\b(?:before|after|between|by|or|until|since|than|from)\b", low)
            return pick(options, "Yes" if s["graduation"][:4] in years else "No") if sure else ""
        if options:
            return pick_month(options, s["graduation"])
        if x.get("date"):
            return ""  # only the month is known
        if "mm/yy" in low:
            return "%s/%s" % (s["graduation"][5:7], s["graduation"][:4])
        return s["graduation"][:4] if re.search(r"\byear\b", low) and not re.search(r"\bmonth\b|\bdate\b|\bwhen\b", low) else documents._month(s["graduation"])
    if GRADE.search(low):
        return "" if options or not s.get("grade") else "%s%s" % (s["grade"], " (%s)" % s["grade_note"] if s.get("grade_note") else "")
    if LEVEL.search(low) and options and s.get("level") in LEVELS:
        found = [o for o in options if re.search(LEVELS[s["level"]], fold(o))]
        return found[0] if len(found) == 1 else ""
    if ENROLLED.search(low) and plain and not FIELD.search(low) and (s.get("graduation") or "") >= today()[:7]:
        named = [k for k, rx in LEVELS.items() if re.search(rx, low)]
        return pick(options, "Yes") if not named or s.get("level") in named else ""
    if UNIVERSITY.search(low) and not plain:
        return say(s.get("university"))
    if DEGREE.search(low) and not options:
        return s.get("degree") or ""
    if CITIZEN.search(low):
        return say(", ".join(person.get("citizenship") or []))
    if HOME.search(low):
        home = [person.get("country")] if options or "country" in low and "city" not in low else [person.get("city"), person.get("country")]
        return say(", ".join(v for v in home if v))
    if HEARD.search(low):
        own = next((b["a"] for b in bank if b.get("a") and HEARD.search(fold(b.get("q"))) and not documents.gaps(b["a"])), "")
        return say(documents.fill(own, profile, app)) if own else _heard(x, app)
    if MOVE.search(low):
        wish = (profile.get("search") or {}).get("regions") or {}
        if (options and not plain) or not wish.get(places.region_of(app, profile)):
            return ""
        return pick(options, "Yes") if options else next((documents.fill(b["a"], profile, app) for b in bank if b.get("a") and MOVE.search(fold(b.get("q"))) and not documents.gaps(b["a"])), "Yes, I can move for the length of the internship.")
    for b in bank:
        if b.get("a") and not documents.gaps(b["a"]) and (_alike(b.get("q"), x["q"]) or (PAY.search(low) and PAY.search(fold(b.get("q"))))):
            text = documents.fill(b["a"], profile, app)
            return "" if documents.gaps(text) else pick(options, re.split(r"\W", text)[0]) if options else text
    return ""


def settle(questions, profile, app, bank=()):
    """The questions with the answers that need nobody to think about them."""
    out = []
    for x in questions:
        text = answer(x, profile, app, bank)
        out.append(dict(x, a=text, **({"by": "profile"} if text else {})))
    return out


def join(have, asked, first=False):
    """The questions of the form in their order, with the answers that were there before, then your own extra ones.
    first: until now nobody knew what the form asks, so a draft for a question that it does not have goes."""
    old, out = {norm(x.get("q")): x for x in have or []}, []
    for x in asked:
        before = old.pop(norm(x["q"]), None)
        if before and str(before.get("a") or "").strip() and before.get("by") != "profile":
            x = dict(x, a=before["a"], by=before.get("by") or "")
        out.append(x)
    return out + [x for x in have or [] if norm(x.get("q")) in old and not (first and x.get("by") == "model")]


def keep(store, app_id, got):
    """Puts the questions of a form into an application."""
    a, profile = store.app(app_id), store.profile()
    changes = {"answers": join(a.get("answers"), settle(got["questions"], profile, a, store.answers()), not (a.get("form") or {}).get("read")),
               "form": dict({"system": got.get("system") or "", "letter": got["letter"], "yours": got["yours"][:20], "read": today()}, **({"no_ai": got["no_ai"]} if got.get("no_ai") else {}))}
    if got["letter"] == "no" and a.get("letter") and not store.letter(app_id)["text"].strip():
        changes["letter"] = None
    elif got["letter"] == "must" and not a.get("letter"):
        changes["letter"] = {"title": "Cover letter"}
    return store.update_app(app_id, changes, quiet=True)


def bring(store, app_id):
    """Reads the form of an application. Returns the application, or raises postings.Unreadable."""
    a = store.app(app_id)
    return keep(store, app_id, read(a.get("url"), a["company"]))
