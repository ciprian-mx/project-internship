"""What the app can do in one go: for the chat (app/agent.py), and for an assistant in this folder (python -m app do ...).

A tool takes a few named values. Most tools work on a list, the postings or the applications, and all of them pick from it
with the same filter. A value that a tool does not know is refused instead of ignored, because a filter that is ignored would
change too much. Whatever a tool changes can be taken back: what was there before goes into private/trash/undo.

Nothing here sends anything, deletes for good, or opens a link that the person did not give.
"""
import datetime as dt
import json
import os
import re
import secrets
import threading
import time

from . import documents, fields, mail, people, places, postings, prepare, score, search
from .prepare import why_unread
from .store import OWN_CV, OWN_FILE, PRACTICE, STATUS_NAMES, StoreError
from .util import fold, is_date, norm, now, read_text, today, write_json, write_text

AT_ONCE = 20  # applications that are prepared after one sentence, unless a number was given: each one takes a minute or two of the model
ROWS = 30  # what a list in the chat shows at most
KEEP = 200  # changes that can still be taken back
STATES = {"new": ("new",), "set aside": ("dismissed",), "dismissed": ("dismissed",), "removed": ("dismissed",), "closed": ("closed",), "offline": ("gone",), "gone": ("gone",), "saved": ("saved",),
          "any": ("new", "dismissed", "closed", "gone", "saved")}
STAGES = dict({k: (k,) for k in STATUS_NAMES}, **{v.lower(): (k,) for k, v in STATUS_NAMES.items()}, **{"test": ("oa",), "sent": ("applied",), "saved": ("wish",), "any": tuple(STATUS_NAMES)})
LEVEL_NAMES = {"best": 3, "most": 3, "good": 2, "yes": 2, "maybe": 1, "little": 1, "no": 0, "not": 0, "never": 0}
WISHED = {3: "wanted most", 2: "wanted", 1: "maybe", 0: "not wanted", None: "taken out"}
WRITE = {"letter": "letter", "cv": "cv", "answers": "answers", "interview": "interview", "practice": "interview", "assessment": "interview", "check": "check", "message": "message", "project": "project"}
PAGES = {"today": "today", "find": "find", "applications": "applications", "sending session": "session", "session": "session", "people": "people", "improve": "improve", "what works": "improve/works", "results": "improve/works",
         "skills": "improve/skills", "practice": "improve/practice", "tips": "improve/tips", "profile": "profile", "cvs": "profile/cvs", "answers": "profile/answers", "settings": "settings", "search settings": "settings/search",
         "sources": "settings/sources", "assistant": "assistant", "connect": "settings/assistant", "mail": "mail", "email": "mail"}
NOBODY = "No assistant is connected, so nobody can write this. Connect one under Settings, Assistant."

# ---------------------------------------------------------------- the tools and what they take
FILTER = {"list": "text", "ids": "texts", "company": "texts", "words": "texts", "not_words": "texts", "mentions": "texts", "reason": "texts", "place": "texts", "field": "texts", "kind": "texts", "source": "texts",
          "verdict": "texts", "details": "yes", "posted_days": "number", "older_days": "number", "posted_after": "date", "posted_before": "date", "found_days": "number", "min_fit": "number", "max_fit": "number",
          "deadline_days": "number", "due_days": "number", "deadline_passed": "yes", "applied_days": "number", "applied_after": "date", "state": "text", "stage": "texts", "ready": "yes", "letter": "yes", "sort": "text", "limit": "number", "all": "yes"}
FILTER_HELP = """list: "postings" (what the search found, page Find), "applications" (what the person saved or sent) or "both". Only look also knows "tasks", the to-do list
ids: ["..."] exactly these
company: "Acme" or ["Acme", "Quay"]
words: whole words in the title, company and place; a list means one of them is enough. not_words: ["sales"] leaves out what has one of them
mentions: "security clearance" stands in the full text of the posting
reason: "visa" stands in what the app says about the posting: visa, German, graduation, months, level ...
place: a country, a region such as "Europe", a city, or "remote"
field: ml, research, data, software, security, hardware, mechanical, civil, energy, life, product, design, marketing, sales, finance, consulting, operations, people, law, media, education, hospitality
kind: startup, research (programmes) or job
source: the list or site where the search found it
verdict: open (the person can apply), check (something to look at first), unread (nobody has read the posting yet), closed
details: false = nothing but a name: a posting that nobody has read, an application with only a company. true = all others
posted_days: 7 = posted in the last 7 days. older_days: 60 = posted more than 60 days ago. posted_after: "2026-12-01" = on that day or later, posted_before: "2026-12-01" = earlier than that. found_days: 1 = found by the search since yesterday
min_fit, max_fit: how well it fits the person, 0 to 100
deadline_days: 7 = closes in the next 7 days. due_days: 7 = has to be done in the next 7 days or is late already. deadline_passed: true
state: only for postings: new (what is meant if you say nothing), set aside, closed, offline, saved, any
applied_days: 30 = the person sent it in the last 30 days. applied_after: "2026-12-01" = on that day or later
stage: only for applications: to apply, applied, assessment, interview, offer, on hold, rejected, withdrawn, any
ready: true = ready to send. letter: false = without a letter
sort: fit (best first), worst, newest, oldest, deadline or company. limit: 10 = only the first 10
all: true = really everything in the list"""
SET = {"stage": "text", "due": "date", "deadline": "date", "next": "text", "applied": "date", "note": "text", "cv": "text", "role": "text", "company": "text", "location": "text", "url": "text", "opens": "date"}
TOOLS = {  # name: (works on a list, what else it takes, what it does)
    "look": (True, {"count_by": "text", "show": "yes"}, "Reads a list and changes nothing. show: true also puts it into the chat, with links: use that when the person wants to see something. count_by: company, place, field, verdict, stage, kind, source, week or month gives numbers instead (applications by the week they were sent)."),
    "read": (False, {"id": "text", "company": "text"}, "One posting or application in full: the text of the posting, what the app says about it, notes, letter, what is left to do."),
    "remove": (True, {}, "Takes postings out of the list (they are set aside) and moves applications to the trash. Of the applications only those that are not sent yet, unless you name a stage or IDs."),
    "bring_back": (True, {}, "Takes back postings that were set aside or are closed to the person, and applications from the trash."),
    "save": (True, {}, "Turns postings into applications."),
    "prepare": (True, {}, "The whole application, ready to send: saves the postings, then the assistant writes letter, CV and answers and makes the PDF files, one application after the other, the best fit first. "
                          "At most %d at once unless you give a limit. It leaves out by itself what cannot be prepared, and says so." % AT_ONCE),
    "write": (True, {"what": "text", "wish": "text", "person": "text"}, "Has one part written for one or a few applications: what is letter, cv, answers, interview (practice questions), check (can the person apply), message (to somebody on the page People, with person: their name) or project (against skill gaps). "
                                                                        "wish: what to keep in mind, in the person's words."),
    "change": (True, {"set": "set"}, "Changes applications: set is {\"stage\", \"due\", \"deadline\", \"applied\", \"next\" (what comes next), \"note\" (is added to the notes), \"cv\" (name of a version), \"role\", \"company\", \"location\", \"url\"}. "
                                     "stage \"applied\" is right when the person says that they sent it."),
    "add": (False, {"company": "text", "role": "text", "url": "text", "location": "text", "deadline": "date", "note": "text", "stage": "text"}, "A new application. With a link of the person the app reads the posting itself."),
    "paste": (False, {"what": "text", "id": "text", "company": "text", "role": "text", "location": "text", "deadline": "date", "kind": "text", "due": "date", "begins": "text"},
              "For a text that the person pasted into this chat: what is posting or email. The app takes the whole text from their message, so never repeat it. begins: its first words, when the person wrote something in front of it. "
              "A posting: with id the text belongs to that posting or application, and the app says whether the person can apply. Without id it becomes a new application, with company, role, location and deadline as they stand in the text. "
              "An email: the app finds the application and changes stage, dates and history. Only if it understands something wrongly, call it with id, due or kind: %s." % ", ".join(mail.KINDS)),
    "task": (False, {"title": "text", "due": "date", "company": "text", "id": "text", "done": "yes", "remove": "yes"}, "The to-do list: a new task with title, due and company, or a change to one that is there: id or words of its title, and done, due or remove."),
    "person": (False, {"name": "text", "company": "text", "role": "text", "how": "text", "link": "text", "email": "text", "note": "text"}, "Adds somebody to the page People. how: recruiter, manager, team, alumni, friend or other."),
    "search": (False, {"read": "yes", "wait": "yes", "stop": "yes"}, "Looks for new postings now, which takes some minutes. read: true opens the postings again that nobody has read. wait: true lets you go on with the new postings when it is finished."),
    "settings": (False, {"places": "wishes", "fields": "wishes", "words": "wishes", "positions": "wishes", "skip_companies": "texts", "skip_words": "texts", "allow": "texts", "season": "number", "paid_only": "yes", "every_day": "yes",
                         "prepare_saved": "yes", "prepare_daily": "number", "adapt_cv": "yes", "session_minutes": "number", "goal_per_week": "number"},
                 "What the search looks for: places, fields and own words with how much they are wanted, such as {\"Romania\": \"best\", \"UK\": \"maybe\", \"US\": \"no\"} (best, good, maybe, no). skip_companies, skip_words: never show these again; allow: take them off that list. "
                 "prepare_daily: so many new postings are picked and prepared each day. This changes later searches and scores; what is in the list stays until you remove it."),
    "open": (False, {"page": "text", "id": "text", "part": "text"}, "Opens a page for the person: today, find, applications, session, people, improve, skills, practice, profile, cvs, settings, sources, assistant, mail; or an application or a posting by id, with part letter, cv, form, posting or practice."),
    "undo": (False, {"id": "text"}, "Takes your last change back, or the one with this id, which starts with u-."),
}
SAME = {"delete": "remove", "dismiss": "remove", "set_aside": "remove", "trash": "remove", "restore": "bring_back", "list": "look", "find": "look", "count": "look", "update": "change", "new": "add", "create": "add", "ask": "write", "go": "open"}
ALIAS = {"id": "ids", "companies": "company", "country": "place", "location": "place", "places": "place", "title": "words", "role": "words", "status": "stage", "stages": "stage", "min_score": "min_fit", "max_score": "max_fit", "fields": "field", "order": "sort"}
SORTS = {"fit": "best fit first", "best": "best fit first", "worst": "worst fit first", "newest": "newest first", "oldest": "oldest first", "deadline": "first deadline first", "company": "by company"}
LABELS = {"look": "Looking at your lists", "read": "Reading", "remove": "Removing", "bring_back": "Bringing back", "save": "Saving", "prepare": "Saving what gets prepared", "write": "Handing it over", "change": "Changing", "add": "Adding",
          "paste": "Reading what you pasted", "task": "Changing the to-do list", "person": "Adding a person", "search": "Starting the search", "settings": "Changing the settings", "open": "Opening the page", "undo": "Taking it back"}


def _value(name, kind, v):
    """A value as the tool needs it. From a command, and from some models, everything comes as text."""
    if kind == "yes":
        word = str(v).strip().lower()
        if word in ("true", "yes", "1", "false", "no", "0"):
            return word in ("true", "yes", "1")
        raise StoreError("%s has to be true or false." % name)
    if kind == "number":
        m = re.match(r"^\s*(-?\d+)(?:\.\d+)?\s*(?:days?|%)?\s*$", str(v))
        if not m:
            raise StoreError("%s has to be a number." % name)
        return int(m.group(1))
    if kind == "date":
        v = str(v).strip()
        if v and not is_date(v):
            raise StoreError("%s has to be a date such as 2027-01-31." % name)
        return v
    if kind == "texts":
        out = [str(x).strip() for x in (v if isinstance(v, (list, tuple)) else str(v).split(";")) if str(x).strip()]
        if not out:
            raise StoreError("%s is empty." % name)
        return out[:1000]
    if kind == "wishes":
        if isinstance(v, (str, list, tuple)):
            v = {x: 3 for x in _value(name, "texts", v)}
        if not isinstance(v, dict):
            raise StoreError('%s has to look like {"Name": "best"}.' % name)
        return {str(k).strip(): None if x is None or str(x).lower() in ("remove", "none") else int(x) if isinstance(x, bool) else LEVEL_NAMES[str(x).strip().lower()] if str(x).strip().lower() in LEVEL_NAMES else fields.level(x) for k, x in v.items() if str(k).strip()}
    if kind == "set":
        if not isinstance(v, dict) or not v:
            raise StoreError('set has to look like {"stage": "applied"}.')
        wrong = [k for k in v if {"status": "stage", "notes": "note"}.get(k, k) not in SET]
        if wrong:
            raise StoreError("set does not know %s. It knows: %s." % (", ".join(map(str, wrong)), ", ".join(SET)))
        return {{"status": "stage", "notes": "note"}.get(k, k): _value(k, SET[{"status": "stage", "notes": "note"}.get(k, k)], "" if x is None else x) for k, x in v.items()}
    return "; ".join(str(x) for x in v) if isinstance(v, (list, tuple)) else str(v).strip()[:4000]


def values(tool, call):
    """The values of a call, checked. What is left empty counts as not given, what the tool does not know is refused."""
    listed, own, _ = TOOLS[tool]
    out = {}
    for k, v in call.items():
        if k == "tool" or v is None or v == "":
            continue
        key = k if k in own or (listed and k in FILTER) else ALIAS.get(k, "") if listed else ""
        kind = own.get(key) or (FILTER.get(key) if listed else None)
        if not kind:
            raise StoreError("%s does not know “%s”. It takes: %s." % (tool, k, ", ".join(list(own) + (list(FILTER) if listed else [])) or "nothing"))
        out[key] = _value(key, kind, v)
    return out


# ---------------------------------------------------------------- comparing words
def _plural(n, one, many=""):
    return "%d %s" % (n, one if n == 1 else many or one + "s")


def _any(items):
    items = list(dict.fromkeys(items))
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " or " + items[-1]


def _or(items):
    return _any(["“%s”" % x for x in items[:4]])


def same_company(company, wanted):
    """Meta is "Meta Platforms" and JetBrains is "Jet Brains", but Meta is not Metabase."""
    a, b = " %s " % norm(company), " %s " % norm(wanted)
    return b in a or a.replace(" ", "") == b.replace(" ", "") if b.strip() else fold(wanted).strip() == fold(company).strip()


def _word(word):
    return r"(?<![a-z0-9])%s(?:e?s)?(?![a-z0-9+#])" % re.escape(word)


def has_words(text, wanted):
    """Whether every word stands somewhere in a text. Whole words only: "ai" is not in "retail", and "java" is not in "javascript"."""
    words = [w for w in (x.strip(",;:\"'()“”").rstrip(".") for x in fold(wanted).split()) if w]
    return bool(words) and all(re.search(_word(w), text) for w in words)


def has_phrase(text, wanted):
    """Whether these words stand next to each other in a text."""
    words = [w for w in (x.strip(",;:\"'()“”").rstrip(".") for x in fold(wanted).split()) if w]
    return bool(words) and bool(re.search(r"\W+".join(_word(w) if i == len(words) - 1 else r"(?<![a-z0-9])%s" % re.escape(w) for i, w in enumerate(words)), text))


def in_place(x, place):
    """Whether something is in a country, in a group of countries, in a city, or remote. "Cambridge, UK" has to be both."""
    parts = [p.strip() for p in str(place).split(",") if p.strip()]
    if len(parts) > 1:
        return all(in_place(x, p) for p in parts)
    key, loc = places.canonical(place), x["location"] or ""
    if key == "Remote":
        return places.is_remote(loc) or x["region"] == "Remote"
    if key in places.COUNTRIES or key in places.GROUPS:
        found = {c for c in map(places.country_of, places.split(loc)) if c} or {places.where(x)}
        return any(c == key or c in places.GROUPS.get(key, ()) for c in found)
    return places.names_city(loc, key) or has_words(fold(loc), key)


def field_key(text):
    """The key of a field of work: "machine learning" and "ML" are ml. "" when it is none of them."""
    low = fold(text).strip()
    return next((k for k, name in fields.NAMES.items() if low in (k, fold(name), fold(fields.SHORT.get(k, k)))), "")


def without(x, before, after):
    """x without what changed between before and after. What was changed once more since then stays."""
    out = dict(x)
    for k in set(before) | set(after):
        b, a = before.get(k), after.get(k)
        if b == a:
            continue
        if isinstance(b, dict) and isinstance(a, dict) and isinstance(x.get(k), dict):
            out[k] = without(x[k], b, a)
        elif x.get(k) == a:
            if k in before:
                out[k] = b
            else:
                out.pop(k, None)
    return out


def _ago(days):
    return (dt.date.today() - dt.timedelta(days=max(0, min(days, 20000)))).isoformat()


def _ahead(days):
    return (dt.date.today() + dt.timedelta(days=max(0, min(days, 20000)))).isoformat()


# ---------------------------------------------------------------- the tools
class Tools:
    def __init__(self, app, links=None, wait=None, written=None):
        """links: those that the person wrote, the only ones that may be opened. None allows every link, for somebody at the command line.
        wait: called again and again while a search runs, and says whether to go on waiting.
        written: gives what the person wrote in the chat, the newest first, for a text that they pasted."""
        self.app, self.store, self.links, self.command, self.wait, self.written = app, app.store, links, app.command, wait, written
        self._fresh()

    def _fresh(self):
        self.profile, self.was = self.store.profile(), {}
        self.have = score.mine(self.profile)
        self._fresh_lists()

    def _fresh_lists(self):
        self._known, self._apps = None, None

    def run(self, call):
        """Does one call, such as {"tool": "remove", "list": "postings", "company": "Acme"}. Returns what came out, one entry for each list:
        {ok, n: how many it was about, text: for the model, slip: for the person or None}."""
        name = re.sub(r"[\s-]+", "_", str(call.get("tool") or "").strip().lower())
        name = SAME.get(name, name)
        try:
            if name not in TOOLS:
                raise StoreError("There is no tool called %s. There are: %s." % (name or "nothing", ", ".join(TOOLS)))
            self._fresh()
            got = getattr(self, "_" + name)(values(name, call))
            return got if isinstance(got, list) else [got]
        except Exception as e:
            why = str(e) if isinstance(e, StoreError) else "Something went wrong in the app: %s: %s" % (type(e).__name__, e)
            half = self._slip(name, "Only a part of this was done") if any(self.was.values()) else None
            return [{"ok": False, "n": 0, "text": "%s did not work: %s" % (name or "This", why), "slip": half, "problem": why}]

    # ------------------------------------------------------------ picking
    def known(self):
        if self._known is None:
            self._known = self.store.matches()
        return self._known

    def apps(self):
        if self._apps is None:
            self._apps = {}
            for i in self.store.app_ids():
                try:
                    self._apps[i] = self.store.app(i)
                except StoreError:
                    continue
        return self._apps

    def items(self, kind):
        """Postings and applications, with the same names for the same things."""
        out, known = [], self.known()
        day = lambda v: v if is_date(v) else ""
        if kind == "tasks":
            of = lambda t: self.apps().get(t.get("app") or "", {})
            return [{"id": i, "list": kind, "company": of(t).get("company") or "", "title": t["title"], "location": "", "region": "", "kind": "job", "tag": "", "source": "", "fit": {}, "posted": "", "sent": "", "found": "", "until": day(t.get("due")),
                     "at": "done" if t["done"] else "open", "raw": t, "rated": None} for i, t in self.store.tasks().items()]
        if kind == "postings":
            for k, m in known.items():
                fit = m.get("fit") or {}
                out.append({"id": k, "list": kind, "company": m.get("company") or "", "title": m.get("title") or "", "location": m.get("location") or "", "region": m.get("region") or "", "country": m.get("country") or "", "kind": m.get("kind") or "job",
                            "tag": m.get("tag") or "", "source": m.get("source") or "", "fit": fit, "posted": day(m.get("posted")), "sent": "", "found": day(m.get("found")), "until": day(m.get("deadline")) or day((fit.get("facts") or {}).get("Deadline")), "at": m.get("state"), "raw": m})
            return out
        posted = {m["app"]: m.get("posted") for m in known.values() if m.get("app")}
        for i, a in self.apps().items():
            until = [x for x in ((a.get("due"), a.get("deadline")) if a["status"] == "wish" else (a.get("due"),)) if x]
            out.append({"id": i, "list": kind, "company": a.get("company") or "", "title": a.get("role") or "", "location": a.get("location") or "", "region": a.get("region") or "", "kind": a.get("kind") or "job", "tag": a.get("tag") or "",
                        "source": a.get("source") or "", "fit": a.get("fit") or {}, "posted": day(a.get("posted")) or day(posted.get(i)), "sent": day(a.get("applied")), "found": day(a.get("created")), "until": min(until) if until else "", "at": a["status"], "raw": a})
        return out

    def verdict(self, x):
        return "programme" if x["kind"] == "research" and not x["fit"] else x["fit"].get("verdict") or "unread"

    def details(self, x):
        """Whether there is more than a name: somebody has read the posting, or an application has a role, a link, a text or anything of yours."""
        if x["list"] == "postings":
            return x["kind"] == "research" or self.verdict(x) != "unread" or bool(self.store.match_text(x["id"]).strip())
        a = x["raw"]
        return bool(a.get("role") or a.get("url") or a.get("notes") or a.get("next") or self.store.posting(x["id"]).strip() or self.store.letter(x["id"])["text"].strip() or self.store.files(x["id"]))

    def rated(self, x):
        """How well something fits, 0 to 100, or -1 when that says nothing."""
        if "rated" not in x:
            raw = x["raw"] if x["list"] == "postings" else dict(x["raw"], region=places.region_of(x["raw"], self.profile))
            x["rated"] = score.of(raw, self.profile, self.have) if x["title"] and x["kind"] != "research" else None
        return x["rated"]["total"] if x["rated"] else -1

    def text(self, x):
        """Everything that is known about a posting, for a search in its text."""
        f = x["fit"]
        return fold(" ".join([x["title"], x["tag"], " ".join(f.get("why") or []), " ".join(map(str, (f.get("facts") or {}).values())), f.get("quote") or "",
                              self.store.match_text(x["id"]) if x["list"] == "postings" else self.store.posting(x["id"])]))

    def ids(self, kind, wanted):
        """The IDs that belong to a list. A posting that was saved also stands for its application."""
        known, apps = self.known(), self.apps()
        strange = [i for i in wanted if i not in known and i not in apps]
        if strange:
            raise StoreError("There is nothing with the ID %s. Look at the list first." % ", ".join(strange[:5]))
        if kind == "postings":
            return [i for i in wanted if i in known]
        return [i if i in apps else known[i]["app"] for i in wanted if i in apps or (known.get(i) or {}).get("app") in apps]

    def lists(self, f, usual="postings", tasks=False):
        """Which of the two lists a call is about."""
        kind = {"posting": "postings", "matches": "postings", "find": "postings", "application": "applications", "apps": "applications", "all": "both", "task": "tasks", "to-do": "tasks", "todo": "tasks"}.get(f.get("list", "").lower(), f.get("list", "").lower())
        if kind and kind not in ("postings", "applications", "both") + (("tasks",) if tasks else ()):
            raise StoreError('list is "postings", "applications" or "both".%s' % (" The to-do list is changed with the tool task." if kind == "tasks" else ""))
        if not kind and f.get("ids"):
            known = self.known()
            kind = "both" if len({i in known for i in f["ids"]}) > 1 else "postings" if f["ids"][0] in known else "applications"
        kind = kind or ("applications" if any(k in f for k in ("stage", "ready", "letter", "applied_days", "applied_after")) else usual)
        return ["postings", "applications"] if kind == "both" else [kind]

    def pick(self, kind, f, usual=()):
        """What a filter means: {items, whole: what fits before the limit, all: how many these are, about: the filter in words, fits: the same
        without the limit, sort, note: what the filter could not judge}.
        usual: the states or stages when the filter names none."""
        tests, dated, sent, about, items = [], [], [], [], self.items(kind)

        def need(test, words, into=None):
            (tests if into is None else into).append(test)
            if words:
                about.append(words)
        any_of = lambda test, wanted: (lambda x: any(test(x, w) for w in wanted))
        if f.get("ids"):
            order = {i: n for n, i in enumerate(self.ids(kind, f["ids"]))}
            need(lambda x: x["id"] in order, "")
        at = ()
        if kind == "postings" and f.get("state"):
            at = STATES.get(re.sub(r"[_-]", " ", f["state"].lower()))
            if not at:
                raise StoreError("state is one of: new, set aside, closed, offline, saved, any.")
        if kind == "applications" and f.get("stage"):
            at = []
            for s in f["stage"]:
                if re.sub(r"[_-]", " ", s.lower()) not in STAGES:
                    raise StoreError("stage is one of: %s, any." % ", ".join(v.lower() for v in STATUS_NAMES.values()))
                at += STAGES[re.sub(r"[_-]", " ", s.lower())]
            if len(set(at)) < len(STATUS_NAMES):
                about.append("at the stage %s" % _any(STATUS_NAMES[k] for k in at))
        at = at or (() if f.get("ids") else usual)
        if at:
            need(lambda x: x["at"] in at, "")
        if f.get("company"):
            need(any_of(lambda x, w: same_company(x["company"], w), f["company"]), "from %s" % _any(f["company"][:5]))
        title = lambda x: fold(" ".join((x["title"], x["company"], x["location"], x["tag"])))
        if f.get("words"):
            need(any_of(lambda x, w: has_words(title(x), w), f["words"]), "with %s" % _or(f["words"]))
        if f.get("not_words"):
            need(lambda x: not any(has_words(title(x), w) for w in f["not_words"]), "without %s" % _or(f["not_words"]))
        if f.get("place"):
            need(any_of(in_place, f["place"]), _any("remote" if places.canonical(p) == "Remote" else "in %s" % places.in_text(places.canonical(p)) for p in f["place"][:5]))
        if f.get("field"):
            keys = [field_key(w) for w in f["field"]]
            if not all(keys):
                raise StoreError("field is one of: %s. For anything else use words." % ", ".join(fields.NAMES))
            need(any_of(lambda x, k: bool(fields.kinds(x["title"], {"roles": {k: 3}})) or (k == "research" and x["kind"] == "research"), keys), "in %s" % _any(fields.SHORT.get(k, k) for k in keys))
        if f.get("kind"):
            known = {"startup": "startup", "startups": "startup", "research": "research", "programme": "research", "programmes": "research", "job": "job", "jobs": "job", "company": "job"}
            kinds = [known.get(w.lower(), "") for w in f["kind"]]
            if not all(kinds):
                raise StoreError("kind is startup, research or job.")
            need(lambda x: x["kind"] in kinds, _any({"startup": "from startups", "research": "that are research programmes", "job": "from other companies than startups"}[k] for k in kinds))
        if f.get("source"):
            need(any_of(lambda x, w: fold(w) in fold(x["source"]), f["source"]), "from the source %s" % _or(f["source"]))
        if f.get("verdict"):
            wanted = [{"yes": "open", "no": "closed", "not read": "unread", "unknown": "unread"}.get(w.lower(), w.lower()) for w in f["verdict"]]
            if set(wanted) - {"open", "check", "closed", "unread"}:
                raise StoreError("verdict is open, check, closed or unread.")
            need(lambda x: self.verdict(x) in wanted, _any({"open": "that you can apply to", "check": "with something to check first", "closed": "that are closed to you", "unread": "that nobody has read yet"}[w] for w in wanted))
        if "posted_days" in f:
            need(lambda x: x["posted"] >= _ago(f["posted_days"]), "posted in the last %s" % _plural(f["posted_days"], "day"), dated)
        if "older_days" in f:
            need(lambda x: x["posted"] and x["posted"] < _ago(f["older_days"]), "posted more than %s ago" % _plural(f["older_days"], "day"), dated)
        if f.get("posted_after"):
            need(lambda x: x["posted"] >= f["posted_after"], "posted since %s" % documents._day(f["posted_after"]), dated)
        if f.get("posted_before"):
            need(lambda x: x["posted"] and x["posted"] < f["posted_before"], "posted before %s" % documents._day(f["posted_before"]), dated)
        if "applied_days" in f:
            need(lambda x: x["sent"] >= _ago(f["applied_days"]), "sent in the last %s" % _plural(f["applied_days"], "day"), sent)
        if f.get("applied_after"):
            need(lambda x: x["sent"] >= f["applied_after"], "sent since %s" % documents._day(f["applied_after"]), sent)
        if "found_days" in f:
            need(lambda x: x["found"] >= _ago(f["found_days"]), "found in the last %s" % _plural(f["found_days"], "day"))
        if "deadline_days" in f:
            need(lambda x: today() <= x["until"] <= _ahead(f["deadline_days"]), "%s in the next %s" % ("closing" if kind == "postings" else "due", _plural(f["deadline_days"], "day")))
        if "due_days" in f:
            need(lambda x: "" < x["until"] <= _ahead(f["due_days"]), "due in the next %s or late" % _plural(f["due_days"], "day"))
        if "deadline_passed" in f:
            need(lambda x: bool(x["until"] and x["until"] < today()) == f["deadline_passed"], "whose deadline has passed" if f["deadline_passed"] else "whose deadline has not passed")
        if "ready" in f and kind == "applications":
            need(lambda x: (x["at"] == "wish" and not prepare.left(self.store, x["raw"], self.profile)) == f["ready"], "ready to send" if f["ready"] else "not ready yet")
        if "letter" in f and kind == "applications":
            need(lambda x: bool(self.store.letter(x["id"])["text"].strip()) == f["letter"], "with a letter" if f["letter"] else "without a letter")
        if "details" in f:
            need(lambda x: self.details(x) == f["details"], "with details" if f["details"] else "that nobody has read yet" if kind == "postings" else "with nothing but a company name")
        if f.get("reason"):
            need(any_of(lambda x, w: has_phrase(fold(" ".join(list(x["fit"].get("why") or []) + ["%s %s" % kv for kv in (x["fit"].get("facts") or {}).items()])), w), f["reason"]), "because of %s" % _or(f["reason"]))
        if "min_fit" in f:
            need(lambda x: self.rated(x) >= f["min_fit"], "that fit %d or more" % f["min_fit"])
        if "max_fit" in f:
            need(lambda x: 0 <= self.rated(x) <= f["max_fit"], "that fit %d or less" % f["max_fit"])
        if f.get("mentions"):  # last, because it opens the text of every posting that is left
            need(any_of(lambda x, w: has_phrase(self.text(x), w), f["mentions"]), "that mention %s" % _or(f["mentions"]))
        unknown = [("posted", sum(not x["posted"] and all(t(x) for t in sent + tests) for x in items) if dated else 0),
                   ("sent", sum(not x["sent"] and x["at"] != "wish" and all(t(x) for t in dated + tests) for x in items) if sent else 0)]
        items = [x for x in items if all(t(x) for t in dated + sent) and all(t(x) for t in tests)]
        sort = f.get("sort", "").lower() or ("" if f.get("ids") else "fit" if kind == "postings" else "deadline")
        if sort and sort not in SORTS:
            raise StoreError("sort is one of: fit, worst, newest, oldest, deadline, company.")
        name = lambda x: (fold(x["company"]), x["id"])
        if not sort:
            items.sort(key=lambda x: order[x["id"]])
        elif sort in ("fit", "best", "worst"):
            items.sort(key=lambda x: (-self.rated(x) if sort != "worst" else self.rated(x) if self.rated(x) >= 0 else 999,) + name(x))
        elif sort in ("newest", "oldest"):
            days = lambda x: dt.date.fromisoformat(x["posted"]).toordinal() if x["posted"] else None
            items.sort(key=lambda x: (days(x) is None, (days(x) or 0) * (-1 if sort == "newest" else 1)) + name(x))
        else:
            items.sort(key=lambda x: (x["until"] or "9" if sort == "deadline" else "",) + name(x))
        n, whole, limit, fits = len(items), items, f.get("limit"), ", ".join(about)
        if limit is not None:
            items = items[:max(0, limit)]
            if n > len(items) and sort:
                about.append("the %d %s" % (len(items), {"worst": "that fit least", "newest": "newest", "oldest": "oldest", "deadline": "that close first", "company": "first by name"}.get(sort, "that fit best")))
        note = " ".join("The app does not know when %d more %s %s, so %s not among these." % (n, "was" if n == 1 else "were", what, "it is" if n == 1 else "they are") for what, n in unknown if n)
        return {"items": items, "whole": whole, "all": n, "about": ", ".join(about), "fits": fits, "sort": SORTS.get(sort, ""), "note": note}

    def _filtered(self, f, name):
        """Without any filter a sentence that was understood wrongly could change everything."""
        if not f.get("all") and not any(k in f for k in FILTER if k not in ("list", "sort", "all")):
            raise StoreError("Say which ones: %s needs a filter. If really everything is meant, add all: true." % name)

    # ------------------------------------------------------------ what came out
    def _slip(self, tool, text, items=(), **more):
        """The note about a change that the person sees, with its way back."""
        names = [", ".join(x for x in (i["company"], i["title"]) if x) if isinstance(i, dict) else str(i) for i in items]
        s = {"id": "u-%s" % secrets.token_hex(6), "tool": tool, "text": text, "names": names[:5], "more": max(0, len(names) - 5)}
        s.update({k: v for k, v in more.items() if v})
        if any(self.was.values()):
            file = self.store.path("trash", "undo", s["id"] + ".json")
            latest = max([p.stat().st_mtime_ns for p in file.parent.glob("u-*.json")] or [0])
            write_json(file, dict(self.was, time=now(), text=text))
            if file.stat().st_mtime_ns <= latest:  # two changes in the same moment: the order decides which one "undo" means
                os.utime(str(file), ns=(latest + 1000000,) * 2)
            s["undo"], self.was = True, {}
            for old in sorted(self.store.path("trash", "undo").glob("u-*.json"), key=lambda p: p.stat().st_mtime)[:-KEEP]:
                try:
                    old.unlink()
                except OSError:
                    pass
        return s

    def _done(self, tool, n, text, items=(), tell="", **more):
        """A result with its slip. tell: what only the model needs to know."""
        slip = self._slip(tool, text, items, **more)
        names = "; ".join(slip["names"]) + (" and %d more" % slip["more"] if slip["more"] else "")
        return {"ok": True, "n": n, "slip": slip, "text": " ".join(x for x in (text + ("" if text.endswith((".", "?", "!")) else "."), "They are: %s." % names if names else "", more.get("note") or "", tell) if x)}

    def _nothing(self, kind, got, more=""):
        return {"ok": True, "n": 0, "slip": None, "text": " ".join(x for x in ("No %s fit this filter%s." % (kind, " (%s)" % got["about"] if got["about"] else ""), more, got.get("note")) if x)}

    @staticmethod
    def _where(kind, ids):
        """The way to what a note is about: the page of one, or a list of exactly these."""
        return {"page": "find" if kind == "postings" else "app", "id": ids[0]} if len(ids) == 1 else {"page": "find" if kind == "postings" else "applications", "ids": list(ids)}

    def _keep(self, part, key, value):
        self.was.setdefault(part, {})[key] = value

    def _close_requests(self, app_id, why):
        """What the assistant still wanted to do for an application that is going away."""
        for r in self.store.requests():
            if r["app"] == app_id and r["status"] in ("open", "working"):
                self.app.desk.cancel(r["id"])
                self.store.close_request(r["id"], why, "cancelled")
                self.was.setdefault("closed", []).append(r["id"])

    def _go(self):
        """The assistant begins with what is waiting. For a command the open app does that within a minute."""
        if not self.command:
            self.app.desk.begin()

    def _who(self):
        """Who writes: "model", "folder" for an assistant that works in this folder, or "" for nobody."""
        return prepare.helper(self.store, self.app.demo) or ("folder" if self.command else "")

    # ------------------------------------------------------------ looking
    def line(self, x):
        rated = self.rated(x)
        return " | ".join((x["id"], x["company"] or "-", x["title"] or "no role yet", x["location"] or "-", self.verdict(x) if x["list"] == "postings" else STATUS_NAMES.get(x["at"], x["at"]), str(rated) if rated >= 0 else "-", x["posted"] or "-", x["until"] or "-") + ((x["sent"] or "-",) if x["list"] == "applications" else ()))

    def _look(self, f):
        out = []
        for kind in self.lists(f, tasks=True):
            got = self.pick(kind, dict(f, limit=None) if f.get("count_by") else f, {"postings": ("new",), "tasks": ("open",)}.get(kind) or (("wish", "oa", "interview", "offer") if "due_days" in f else ()))
            items = got["items"]
            if not items:
                out.append(self._nothing(kind, got))
                continue
            head = "%s%s" % (_plural(got["all"], kind[:-1]), " %s" % got["about"] if got["about"] else "")
            if f.get("count_by"):
                out.append({"ok": True, "n": len(items), "slip": None, "text": "%s. %s" % (head, self._counts(items, f["count_by"]))})
                continue
            most = ROWS if f.get("show") else 60
            shown = items[:min(most, f.get("limit") or (12 if f.get("show") else 25))]
            table = "id | company | title | place | %s | fit | posted | %s\n" % ("verdict" if kind == "postings" else "stage", {"postings": "closes", "applications": "due | sent"}.get(kind, "due")) + "\n".join(self.line(x) for x in shown)
            if len(shown) <= 8 and kind != "tasks":
                table += "".join("\n%s: %s" % (x["company"], self.about(x)) for x in shown if self.about(x))
            slip = None
            if f.get("show"):
                more = got["all"] - len(shown)
                slip = self._slip("look", "%d of %d %s" % (len(shown), got["all"], kind) if more else _plural(got["all"], kind[:-1]), about=got["about"], rows=[self.row(x) for x in shown], more=more,
                                  show={"page": "today"} if more and kind == "tasks" else dict(self._where(kind, [x["id"] for x in got["whole"]]), title="%s %s" % (_plural(got["all"], kind[:-1]), got["fits"])) if more else None)
                slip.pop("names")
            out.append({"ok": True, "n": len(items), "slip": slip, "text": "%s%s, %s:\n%s%s" % (head, ". The first %d" % len(shown) if got["all"] > len(shown) else "", got["sort"] or "in your order", table, "\n" + got["note"] if got["note"] else "")})
        return out

    def row(self, x):
        """A line of a list in the chat, with the way to its page."""
        rated = self.rated(x)
        if x["list"] == "tasks":
            return {k: v for k, v in (("id", x["id"]), ("list", "tasks"), ("company", x["company"]), ("title", x["title"]), ("date", x["until"]), ("app", x["raw"].get("app"))) if v}
        return dict({"id": x["id"], "list": x["list"], "company": x["company"], "title": x["title"], "place": x["location"]}, **({"fit": rated, "sure": bool(x["rated"]["sure"])} if rated >= 0 else {}), **({"date": x["until"]} if x["until"] else {}))

    def about(self, x):
        """In a few words what speaks for and against it."""
        f = x["fit"]
        return "; ".join(list(f.get("why") or [])[:3] + ["%s: %s" % kv for kv in list((f.get("facts") or {}).items())[:6]] + (["not with your skills: %s" % ", ".join(x["rated"]["lacks"][:5])] if x.get("rated") and x["rated"]["lacks"] else []))

    def _counts(self, items, by):
        date = lambda x: x["sent" if x["list"] == "applications" else "posted"]
        week = lambda x: "%s to %s" % ((lambda d: ((d - dt.timedelta(days=d.weekday())).isoformat(), (d + dt.timedelta(days=6 - d.weekday())).isoformat()))(dt.date.fromisoformat(date(x)))) if date(x) else "no date"
        of = {"company": lambda x: x["company"], "place": lambda x: places.label(places.where(x)) or "no place", "field": lambda x: fields.kind_of(x["title"], self.profile.get("search") or {}) or "something else", "verdict": self.verdict,
              "stage": lambda x: STATUS_NAMES.get(x["at"], x["at"]), "state": lambda x: x["at"], "kind": lambda x: x["kind"], "source": lambda x: x["source"] or "no source", "week": week, "month": lambda x: date(x)[:7] or "no date"}.get(by.lower().replace("country", "place"))
        if not of:
            raise StoreError("count_by is one of: company, place, field, verdict, stage, kind, source, week, month.")
        n = {}
        for x in items:
            n[of(x)] = n.get(of(x), 0) + 1
        order = sorted(n.items(), key=(lambda kv: kv[0]) if by in ("week", "month") else (lambda kv: (-kv[1], kv[0])))
        return "By %s: %s%s" % (by, ", ".join("%s %d" % kv for kv in order[:40]), " and %d others" % (len(order) - 40) if len(order) > 40 else "")

    def _read(self, f):
        if not f.get("id"):
            hits = [x for kind in ("applications", "postings") for x in self.pick(kind, {"company": [f.get("company") or "-"]}, ("new",) if kind == "postings" else ())["items"]]
            if len(hits) != 1:
                raise StoreError("Give the id. %s" % ("These are possible: %s." % "; ".join("%s (%s, %s)" % (x["id"], x["company"], x["title"] or "no role yet") for x in hits[:10]) if hits else "There is nothing from this company."))
            f = {"id": hits[0]["id"]}
        x = next((x for kind in ("applications", "postings") for x in self.items(kind) if x["id"] == f["id"]), None)
        if not x:
            raise StoreError("There is nothing with the ID %s. Look at the list first." % f["id"])
        raw, rows = x["raw"], []
        rows += ["%s, %s, %s" % (x["company"], x["title"] or "no role yet", x["location"] or "no place"), "Fit: %s. Verdict: %s" % (self.rated(x) if self.rated(x) >= 0 else "not known", self.verdict(x)), self.about(x)]
        if x["list"] == "applications":
            rows += ["Stage: %s. Due: %s. Deadline: %s. Applied: %s. Next: %s" % (STATUS_NAMES[x["at"]], raw.get("due") or "-", raw.get("deadline") or "-", raw.get("applied") or "-", raw.get("next") or "-"),
                     "Left to do: %s" % (", ".join(prepare.left(self.store, raw, self.profile)) or "nothing, it is ready to send") if x["at"] == "wish" else "", "CV: %s" % (raw.get("cv") or "not chosen"),
                     "Notes: %s" % raw["notes"] if raw.get("notes") else "", "History: %s" % "; ".join("%s %s" % (e.get("d"), e.get("t")) for e in (raw.get("log") or [])[:8])]
            letter = self.store.letter(x["id"])["text"].strip()
            rows += ["Letter:\n%s" % letter if letter else "No letter yet.", "".join("\nQuestion: %s\nAnswer: %s" % (q["q"][:200], (q.get("a") or "none yet")[:400]) for q in (raw.get("answers") or [])[:12])]
        text = (self.store.match_text(x["id"]) if x["list"] == "postings" else self.store.posting(x["id"])).strip()
        rows.append("The posting, as the company wrote it:\n%s" % text if text else "The text of the posting is not here. %s" % ("; ".join(x["fit"].get("why") or []) or "Nobody has read it yet."))
        return {"ok": True, "n": 1, "slip": None, "text": "\n".join(r for r in rows if r)}

    # ------------------------------------------------------------ taking away and bringing back
    def _remove(self, f):
        self._filtered(f, "remove")
        out = []
        for kind in self.lists(f):
            if kind == "postings":
                got = self.pick(kind, f, ("new",))
                items = [x for x in got["items"] if x["at"] not in ("saved", "dismissed")]
                stay = [] if "list" in f or not f.get("company") else self.pick("applications", {"company": f["company"]}, ("wish",))["items"]
                note = "%s to %s %s under To apply." % (_plural(len(stay), "application"), _any(f["company"][:3]), "stays" if len(stay) == 1 else "stay") if stay else ""
                if not items and f.get("ids"):
                    note = " ".join("%s is an application already, with the id %s." % (x["company"], x["raw"]["app"]) for x in got["items"] if x["raw"].get("app") in self.apps())
                if not items:
                    out.append(self._nothing(kind, got, note))
                    continue
                for x in items:
                    self._keep("postings", x["id"], x["raw"])
                self.was["fields"] = ["state"]
                self.store.update_matches({x["id"]: {"state": "dismissed"} for x in items})
                out.append(self._done("remove", len(items), "%s set aside" % _plural(len(items), "posting"), items, about=got["about"], note=" ".join(x for x in (note, got["note"]) if x), show=self._where(kind, [x["id"] for x in items]), tell="They stay on Find under Set aside for two weeks."))
                continue
            got = self.pick(kind, f, ("wish",))
            items = got["items"]
            sent = 0 if f.get("stage") or f.get("ids") or f.get("limit") is not None else sum(x["at"] != "wish" for x in self.pick(kind, f, ())["items"])
            note = "%s that you already sent %s." % (_plural(sent, "application"), "stays" if sent == 1 else "stay") if sent else ""
            if not items:
                out.append(self._nothing(kind, got, note))
                continue
            gone, wrong = [], []
            for x in items:
                try:
                    self._close_requests(x["id"], "The application was removed.")
                    self.was.setdefault("trash", []).append(self.store.delete_app(x["id"]))
                    gone.append(x)
                except (StoreError, OSError) as e:
                    wrong.append("%s could not be moved: %s" % (x["company"], e))
            if not gone:
                raise StoreError(" ".join(wrong))
            out.append(self._done("remove", len(gone), "%s moved to the trash" % _plural(len(gone), "application"), gone, about=got["about"], note=" ".join(x for x in [note, got["note"]] + wrong[:2] if x)))
        return out

    def _trashed(self):
        """Applications in the trash, the latest version of each: {ID: (name in the trash, application)}."""
        out, have = {}, self.apps()
        for d in sorted(self.store.path("trash").glob("*--????????-??????")):
            i = d.name.split("--")[0]
            try:
                a = json.loads(read_text(d / "application.json", "null"))
            except ValueError:
                continue
            if isinstance(a, dict) and a.get("company") and i not in have:
                out[i] = (d.name, dict(a, id=i))
        return out

    def _bring_back(self, f):
        self._filtered(f, "bring_back")
        if f.get("ids") and all(i.startswith("u-") for i in f["ids"]):  # what is meant is a change, not a posting
            return [self._undo({"id": i}) for i in f["ids"]]
        out, trash = [], self._trashed()
        kinds = self.lists(f, "both") if not f.get("ids") or f.get("list") else [k for k in ("postings", "applications") if any((i in trash) == (k == "applications") for i in f["ids"])]
        for kind in kinds:
            if kind == "postings":
                got = self.pick(kind, dict(f, ids=[i for i in f["ids"] if i not in trash]) if f.get("ids") else f, ("dismissed", "closed") if f.get("company") or f.get("words") else ("dismissed",))
                items = [x for x in got["items"] if x["at"] in ("dismissed", "closed")]
                if not items:
                    out.append(self._nothing(kind, got))
                    continue
                for x in items:
                    self._keep("postings", x["id"], x["raw"])
                self.was["fields"] = ["state", "fit"]
                self.app.do_match({"ids": [x["id"] for x in items], "state": "new"})
                out.append(self._done("bring_back", len(items), "%s back on Find" % _plural(len(items), "posting"), items, about=got["about"], show=self._where(kind, [x["id"] for x in items])))
                continue
            self._apps = {i: a for i, (_, a) in trash.items()}  # the same filter, on what lies in the trash
            self.details = lambda x: bool(x["raw"].get("role") or x["raw"].get("url") or x["raw"].get("notes"))
            try:
                got = self.pick(kind, dict(f, ids=[i for i in f["ids"] if i in trash]) if f.get("ids") else f, ())
            finally:
                self._apps = None
                del self.details
            back = []
            for x in got["items"]:
                self.store.restore_app(trash[x["id"]][0])
                self.was.setdefault("back", []).append(x["id"])
                back.append(x)
            out.append(self._done("bring_back", len(back), "%s back from the trash" % _plural(len(back), "application"), back, about=got["about"], show=self._where(kind, [x["id"] for x in back])) if back else self._nothing(kind, got))
        return out

    # ------------------------------------------------------------ preparing
    def _save(self, f):
        self._filtered(f, "save")
        got = self.pick("postings", f, ("new",))
        items = [x for x in got["items"] if x["at"] != "saved"]
        if not items:
            return self._nothing("postings", got)
        write = (self.profile.get("auto") or {}).get("saved", True) and self._who() != "" and not (self.app.demo or self.command)
        return self._taken(items, got, write, "save")

    def _taken(self, items, got, write, tool, note=""):
        """Postings become applications. With write the assistant prepares them, the best first."""
        who, taken = self._who(), []
        self.was["fields"] = ["state", "app", "fit"]
        for x in items:
            self._keep("postings", x["id"], x["raw"])
            before = (x["raw"].get("app") or "") in self.apps()
            a = self.store.save_match(x["id"])
            if not before:
                self.was.setdefault("new", []).append(a["id"])
            taken.append(a["id"])
            if write:
                self.was.setdefault("requests", []).append(self.store.add_request("prepare", a["id"], by="model" if who == "model" else "")["id"])
        if write:
            self._go()
        elif not (self.command or self.app.demo):
            threading.Thread(target=self._certain, args=(taken,), daemon=True).start()
        return self._handed(tool, items, got, write, note, show=self._where("applications", taken))

    def _handed(self, tool, items, got, write, note, show, what=""):
        """What is said when the assistant has something to write."""
        n, name = _plural(len(items), what or "application"), self._name()
        text = "%s saved" % _plural(len(items), "posting") if not write else "%s prepares %s" % (name, n) if name else "%s to prepare" % n
        waits = "" if name or not write else "Nobody writes in the demo." if self.app.demo else "They wait for your assistant in the folder of this app: tell it to do your requests."
        tell = ("They are done one after the other, a minute or two each, while the app is open. The person finds them under Applications." if name else "") if write else "Nobody prepares them yet."
        return self._done(tool, len(items), text, items, about=got["about"], note=" ".join(x for x in (note, got["note"], waits) if x), show=show, tell=tell)

    def _name(self):
        """What the connected model is called, or ""."""
        from . import models
        return models.name_of(models.chosen(self.profile)) if self.app.connected() else ""

    def _certain(self, ids):
        for i in ids:
            try:
                prepare.certain(self.store, i)
            except Exception:
                continue  # the page of the application says what is missing

    def _prepare(self, f):
        if not self._who():
            raise StoreError(NOBODY)
        out, room = [], f["limit"] if f.get("limit") is not None else AT_ONCE
        for kind in self.lists(f, "both"):
            got = self.pick(kind, dict(f, limit=None), ("new",) if kind == "postings" else ("wish",))
            busy = {r["app"] for r in self.store.requests() if r["status"] in ("open", "working") and r["kind"] == "prepare"}
            good, left = [], {}
            for x in got["items"]:
                why = self._unfit(x, f, busy)
                if why:
                    left[why] = left.get(why, 0) + 1
                else:
                    good.append(x)
            if kind == "applications" and not f.get("sort") and not f.get("ids"):
                first = {i: n for n, i in enumerate(prepare.unprepared(self.store))}  # the most urgent first
                good.sort(key=lambda x: first.get(x["id"], 999))
            more, good = len(good) - max(0, room), good[:max(0, room)]
            room -= len(good)
            parts = ["%s left out: %s." % (_plural(n, "posting" if kind == "postings" else "application") + (" is" if n == 1 else " are"), why.format(it="it" if n == 1 else "them")) for why, n in sorted(left.items(), key=lambda kv: -kv[1])]
            if more > 0:
                parts.append("%d more fit. Say so if you want them too." % more)
            if not good:
                out.append(self._nothing(kind, got, " ".join(parts)) if not got["items"] or not parts else {"ok": True, "n": 0, "slip": None, "text": "Nothing was prepared. %s" % " ".join(parts), "left": " ".join(parts)})
                continue
            if kind == "postings":
                out.append(self._taken(good, got, True, "prepare", " ".join(parts)))
                continue
            who = self._who()
            for x in good:
                self.was.setdefault("requests", []).append(self.store.add_request("prepare", x["id"], by="model" if who == "model" else "")["id"])
            self._go()
            out.append(self._handed("prepare", good, got, True, " ".join(parts), self._where(kind, [x["id"] for x in good])))
        said = [x for x in out if x["n"]]
        return said or out

    def _unfit(self, x, f, busy=()):
        """Why something cannot be prepared now, or "". What was named by its ID is tried in any case."""
        a, named = x["raw"], bool(f.get("ids"))
        if x["at"] == "saved":
            return "saved already"
        if x["list"] == "applications":
            if x["at"] != "wish":
                return "sent already"
            if x["id"] in busy:
                return "the assistant has {it} on its list already"
            if named:
                return ""
            if not self.details(x) or not a.get("role"):
                return "there is nothing but a company name"
            if self.store.letter(x["id"])["text"].strip() or not prepare.left(self.store, a, self.profile):
                return "begun or ready already"
        if self.verdict(x) == "closed" and not named and not f.get("verdict"):
            return "closed to you"
        if self.verdict(x) == "unread" and not named and not self.details(x):
            return "the app could not read {it} yet. Find has {it} under Not read yet, where you can paste the text"
        return ""

    def _write(self, f):
        what = WRITE.get(f.get("what", "").lower())
        if not what:
            raise StoreError("what is one of: letter, cv, answers, interview, check, message, project.")
        who = self._who()
        if not who:
            raise StoreError(NOBODY)
        by, ids, items, got = "model" if who == "model" else "", [], [], {"about": ""}
        if what == "message":
            to = people.find(self.store, f.get("person") or "")
            if not to:
                raise StoreError("There is nobody with this name on the page People. Add them first with the tool person.")
            ids, items = [self.store.add_request(what, "", f.get("wish") or "", by, person=to)["id"]], [people.one(self.store, to)["name"]]
            show = {"page": "people", "id": to}
        elif what == "project":
            ids, show = [self.store.add_request(what, "", f.get("wish") or "", by)["id"]], {"page": "improve/skills"}
        else:
            self._filtered(f, "write")
            kind = self.lists(f, "applications")[-1] if what != "check" else self.lists(f, "both")[0]
            got = self.pick(kind, f, ("new",) if kind == "postings" else ("wish",) if what in ("letter", "cv", "answers") else ())
            items = got["items"]
            if not items:
                return self._nothing(kind, got)
            if len(items) > 5 and "limit" not in f:
                raise StoreError("This fits %d applications. Say which ones, or give a limit. For whole applications use prepare." % len(items))
            for x in items:
                ids.append(self.store.add_request(what, x["id"] if kind == "applications" else "", f.get("wish") or "", by, x["id"] if kind == "postings" else "")["id"])
            show = {"page": "find" if kind == "postings" else "app", "id": items[0]["id"], "tab": {"letter": "letter", "cv": "cv", "answers": "form", "interview": "practice", "check": "posting"}[what]}
        self.was["requests"] = ids
        self._go()
        name = self._name()
        doing = {"letter": "writes the letter", "cv": "adapts the CV", "answers": "answers the questions of the form", "interview": "thinks of questions to practise", "check": "checks the posting", "message": "writes the message", "project": "thinks of a project"}[what]
        text = "%s %s" % (name, doing) if name else "This waits for your assistant in the folder of this app" if not self.app.demo else "This waits. Nobody writes in the demo"
        return self._done("write", max(1, len(items)), text, items, about=got["about"], show=show, tell="It takes a minute or two and then stands in the app. You do not see the result." if name else "")

    # ------------------------------------------------------------ changing
    def _change(self, f):
        new = dict(f.get("set") or {})
        if not new:
            raise StoreError('Say what to change: set is something like {"stage": "applied"} or {"due": "2027-01-31"}.')
        self._filtered(f, "change")
        if self.lists(f, "applications") != ["applications"]:
            raise StoreError("Only applications can be changed. Postings can be saved, removed or brought back.")
        got = self.pick("applications", f, ())
        items = got["items"]
        if not items:
            return self._nothing("applications", got)
        if new.get("stage"):
            stage = STAGES.get(re.sub(r"[_-]", " ", new["stage"].lower()), ())
            if len(stage) != 1:
                raise StoreError("stage is one of: %s." % ", ".join(v.lower() for v in STATUS_NAMES.values()))
            new["stage"] = stage[0]
        if new.get("cv"):
            cvs = self.store.cvs()
            hit = [c["name"] for c in cvs if fold(new["cv"]) in (fold(c["name"]), fold(c["name"][:-4]), fold(c["label"]))]
            if new["cv"].lower() == OWN_CV or not hit:
                hit = [OWN_CV] if new["cv"].lower() == OWN_CV and all((self.store.app_dir(x["id"]) / OWN_FILE).is_file() for x in items) else []
            if not hit:
                raise StoreError("There is no CV version called %s. There are: %s." % (new["cv"], ", ".join(c["name"] for c in cvs) or "none"))
            new["cv"] = hit[0]
        before = {x["id"]: self.store.snapshot(x["id"]) for x in items}
        for x in items:
            self._change_one(x["raw"], new)
        for i, b in before.items():
            self._compared(i, b)
        words = {"stage": lambda v: "stage %s" % STATUS_NAMES[v], "note": lambda v: "a note", "cv": lambda v: "CV %s" % v}
        said = ", ".join(words.get(k, lambda v: "%s %s" % ({"next": "next step", "url": "link"}.get(k, k), (documents._day(v) if is_date(v) else v) or "empty"))(v) for k, v in new.items())
        one = items[0]
        return self._done("change", len(items), "%s: %s" % (one["company"] if len(items) == 1 else "%d applications" % len(items), said), items if len(items) > 1 else (), about=got["about"] if len(items) > 1 else "",
                          show=self._where("applications", [x["id"] for x in items]))

    def _compared(self, app_id, before):
        """Keeps what is different now in an application, in its plan and in its tasks."""
        after = self.store.snapshot(app_id)
        self._keep("apps", app_id, {"before": before["app"], "after": after["app"]})
        if before["practice"] != after["practice"]:
            self._keep("practice", app_id, {"before": before["practice"], "after": after["practice"]})
        for t in set(before["tasks"]) | set(after["tasks"]):
            if before["tasks"].get(t) != after["tasks"].get(t):
                self._keep("tasks", t, before["tasks"].get(t))

    def _change_one(self, a, new):
        changes = {k: new[k] for k in ("due", "deadline", "next", "applied", "cv", "role", "company", "location", "url", "opens") if k in new}
        if new.get("note"):
            changes["notes"] = "\n".join(x for x in ((a.get("notes") or "").strip(), new["note"]) if x)
        stage = new.get("stage")
        if stage == "applied" and a["status"] == "wish":
            open_ones = {r["id"] for r in self.store.requests() if r["app"] == a["id"] and r["status"] in ("open", "working")}
            self.app.do_sent({"id": a["id"], "date": new.get("applied") or today(), "remind": True})
            self.was.setdefault("closed", []).extend(r["id"] for r in self.store.requests() if r["id"] in open_ones and r["status"] == "cancelled")
        elif stage and stage != a["status"]:
            changes["status"] = stage
        if changes:
            self.app.do_app({"id": a["id"], "changes": changes})

    def _add(self, f, text=""):
        fields_, url, note = {k: f[k] for k in ("company", "role", "location", "deadline", "url") if f.get(k)}, f.get("url") or "", ""
        if f.get("stage"):
            stage = STAGES.get(re.sub(r"[_-]", " ", f["stage"].lower()), ())
            if len(stage) != 1:
                raise StoreError("stage is one of: %s." % ", ".join(v.lower() for v in STATUS_NAMES.values()))
            fields_["status"] = stage[0]
        if url:
            self._theirs(url)
            same = next((x for x in self.items("applications") if x["raw"].get("url") == url), None)
            if same:
                raise StoreError("This link is in the applications already: %s, %s (%s)." % (same["company"], same["title"], same["id"]))
            try:
                if self.app.demo:
                    raise StoreError("The demo opens no links.")
                d = postings.read(url)
                fields_ = dict({"company": d.get("company") or search.company_at(self.store, url), "role": d.get("title") or "", "location": d.get("location") or "", "deadline": d.get("deadline") if is_date(d.get("deadline")) else ""}, **fields_)
                fields_["url"], text = d.get("url") or url, d["text"]
            except (postings.Unreadable, StoreError) as e:
                note = str(e) if isinstance(e, StoreError) else "The posting is no longer online." if e.kind == "gone" else why_unread(e)
                fields_.setdefault("company", search.company_at(self.store, url))
        if not fields_.get("company"):
            raise StoreError("%s Give the name of the company." % note if note else "Give the name of the company.")
        if f.get("note"):
            fields_["notes"] = f["note"]
        fields_.setdefault("letter", {"title": "Cover letter"})
        had = {r["id"] for r in self.store.requests()}
        a = self.store.create_app(fields_)
        self.was["new"], self.was["at"] = [a["id"]], {a["id"]: a["status"]}
        if text:
            a = prepare.take_posting(self.store, a["id"], text, fields_.get("role") or "")
        if (text or a.get("url")) and not self.command:
            self.app._saved(a)
        self.was["requests"] = [r["id"] for r in self.store.requests() if r["id"] not in had and r["app"] == a["id"]]
        said = self._said(a.get("fit"))
        return self._done("add", 1, "%s is in your applications" % ", ".join(x for x in (a["company"], a.get("role")) if x), note=" ".join(x for x in (note, said, "%s prepares it." % self._name() if self.was["requests"] and self._name() else "") if x),
                          show={"page": "app", "id": a["id"]}, tell="Its id is %s." % a["id"])

    @staticmethod
    def _said(fit):
        """What came out when the app read a posting, for the person."""
        why = "; ".join((fit or {}).get("why") or [])
        return {"open": "You can apply.", "check": "To check first: %s." % why, "closed": "Closed to you: %s." % why}.get((fit or {}).get("verdict"), "")

    # ------------------------------------------------------------ what the person pasted
    def _pasted(self, begins=""):
        """The text itself, from where the person wrote it: a model that repeats a long text changes it."""
        if not self.written:
            raise StoreError("At the command line this is: python -m app read ID FILE for a posting, and python -m app mail FILE --save for an email.")
        texts, words = self.written(), str(begins or "").split()[:12]
        if words:
            for t in texts:
                m = re.search(r"\s+".join(map(re.escape, words)), t, re.I)
                if m:
                    return t[m.start():]
        text = next((t for t in texts if len(t) >= 80), "")
        if not text:
            raise StoreError("There is no pasted text in this chat. Ask the person to paste it here.")
        return text

    def _paste(self, f):
        what = f.get("what", "posting").lower()
        if what not in ("posting", "email", "mail", "e-mail"):
            raise StoreError("what is posting or email.")
        text = self._pasted(f.get("begins"))
        if f.get("id") and f["id"] not in self.known() and f["id"] not in self.apps():
            raise StoreError("There is nothing with the ID %s. Look at the list first." % f["id"])
        i = f.get("id") or ""
        i = i if i in self.apps() or not i else self.known()[i].get("app") if self.known()[i].get("app") in self.apps() else i
        if what != "posting":
            return self._email(text, dict(f, id=i if i in self.apps() else ""))
        if len(text.strip()) < 80:
            raise StoreError("This is too short for a posting. Ask the person for its whole text.")
        if not i:
            if not f.get("company"):
                raise StoreError("Give the id of the posting that this text belongs to, or company and role for a new application.")
            return self._add({k: f[k] for k in ("company", "role", "location", "deadline") if f.get(k)}, text)
        if i in self.apps():
            before, old = self.store.snapshot(i), self.store.posting(i)
            a = self.app.do_posting({"id": i, "text": text})
            self._compared(i, before)
            self._keep("texts", "app:" + i, {"before": old, "after": self.store.posting(i)})
            return self._done("paste", 1, "The posting of %s is read" % a["company"], note=self._said(a.get("fit")), show={"page": "app", "id": i, "tab": "posting"})
        old = self.known()[i]
        self._keep("texts", "find:" + i, {"before": self.store.match_text(i), "after": ""})
        m = search.take_text(self.store, i, text)
        self.was["texts"]["find:" + i]["after"] = self.store.match_text(i)
        self._keep("postings", i, old)
        self.was["fields"] = ["fit", "state"]
        self._fresh_lists()
        x = next(x for x in self.items("postings") if x["id"] == i)
        return self._done("paste", 1, "The posting of %s is read" % m["company"], note=" ".join(x for x in (self._said(m["fit"]), "It fits %d of 100." % self.rated(x) if self.rated(x) >= 0 and m["state"] != "closed" else "It is under Closed now." if m["state"] == "closed" else "") if x), show={"page": "find", "id": i})

    def _email(self, text, f):
        """An email that the person pasted, understood in the same way as under "Paste an email"."""
        if f.get("kind") and f["kind"] not in mail.KINDS:
            raise StoreError("kind is one of: %s." % "; ".join("%s (%s)" % kv for kv in mail.KINDS.items()))
        x = mail.look(self.store, text.encode("utf-8"), "", f.get("id") or "")
        x.update({"app": f["id"]} if f.get("id") else {}, **{k: f[k] for k in ("kind", "due") if f.get(k)})
        if not x["app"]:
            x.update({k: f[k] for k in ("company", "role") if f.get(k)})
            if not f.get("company"):
                raise StoreError("The app cannot tell which application this email is about. %sGive the id, or company and role for an application that is not there yet."
                                 % ("Possible: %s. " % "; ".join("%s, %s (%s)" % (self.apps()[i]["company"], self.apps()[i].get("role") or "no role yet", i) for i in x["maybe"] if i in self.apps()) if x["maybe"] else ""))
        before = self.store.snapshot(x["app"]) if x["app"] else None
        waiting = {r["id"] for r in self.store.requests() if r["status"] in ("open", "working")}
        out = mail.save(self.store, x)
        self.app._no_more_to_prepare(out["id"])
        self.was.setdefault("closed", []).extend(r["id"] for r in self.store.requests() if r["id"] in waiting and r["status"] == "cancelled")
        if before:
            self._compared(out["id"], before)
        else:
            self.was["new"], self.was["at"] = [out["id"]], {out["id"]: self.store.app(out["id"])["status"]}
            for t in self.store.snapshot(out["id"])["tasks"]:
                self._keep("tasks", t, None)
        until = f.get("due") or x["due"]
        check = "Check the date: it is counted from %s, because the email does not show when it was sent." % documents._day(x["date"]) if until and until == x.get("counted") and not f.get("due") else ""
        return self._done("paste", 1, out["said"].rstrip("."), note=" ".join(y for y in ("Until %s." % documents._day(until) if until else "", check, "It says: “%s”" % x["quote"] if x["quote"] else "") if y), show={"page": "app", "id": out["id"]},
                          tell="The app took it as %s for the application with the id %s." % (x["kind"], out["id"]))

    def _theirs(self, url):
        """A link in a posting could carry something out of this computer. So only links are opened that the person wrote."""
        if not re.match(r"^https?://", url):
            raise StoreError("A link starts with https://")
        if self.links is not None and url.rstrip("/.,") not in {x.rstrip("/.,") for x in self.links}:
            raise StoreError("Only links that the person wrote in this chat can be opened. Ask them for the link.")

    def _task(self, f):
        s, items = self.store, self.store.tasks()
        if not f.get("id") and f.get("title") and (f.get("done") or f.get("remove")):
            hits = [i for i, t in items.items() if not t["done"] and has_words(fold(t["title"]), f["title"])]
            if len(hits) != 1:
                raise StoreError("%s Open tasks: %s." % ("Several tasks have these words. Give the id." if hits else "No open task has these words.", "; ".join("%s (%s)" % (t["title"], i) for i, t in items.items() if not t["done"]) or "none"))
            f = {k: v for k, v in dict(f, id=hits[0]).items() if k != "title"}
        if f.get("id"):
            if f["id"] not in items:
                raise StoreError("There is no task with this id. Open tasks: %s." % ("; ".join("%s (%s)" % (k, t["title"]) for k, t in items.items() if not t["done"]) or "none"))
            self._keep("tasks", f["id"], items[f["id"]])
            title = items[f["id"]]["title"]
            if f.get("remove"):
                s.delete_task(f["id"])
                return self._done("task", 1, "Taken off the list: %s" % title)
            new = {k: f[k] for k in ("title", "due", "done") if k in f}
            if not new:
                raise StoreError("Say what to change: done, due, title or remove.")
            t = s.save_task(new, f["id"])
            return self._done("task", 1, "%s: %s" % ("Done" if f.get("done") else "Changed", t["title"]), note="Due %s." % documents._day(t["due"]) if t["due"] and not t["done"] else "", show={"page": "today"})
        app_id = ""
        if f.get("company"):
            hits = [x for x in self.pick("applications", {"company": [f["company"]]})["items"] if x["at"] not in ("rejected", "withdrawn")]
            app_id = hits[0]["id"] if len(hits) == 1 else ""
        t = s.save_task({"title": f.get("title") or "", "due": f.get("due") or "", "app": app_id})
        self._keep("tasks", t["id"], None)
        return self._done("task", 1, "On your list: %s" % t["title"], note="Due %s." % documents._day(t["due"]) if t["due"] else "", show={"page": "today"}, tell="Its id is %s." % t["id"])

    def _person(self, f):
        if not f.get("name"):
            raise StoreError("Give the name of the person.")
        there = people.find(self.store, f["name"])
        new = {k: f[k] for k in ("name", "company", "role", "how", "link", "email") if f.get(k)}
        if new.get("how") and new["how"] not in people.HOW:
            raise StoreError("how is one of: %s." % ", ".join(people.HOW))
        old = people.load(self.store).get(there) if there else None
        if f.get("note"):
            new["notes"] = "\n".join(x for x in ((old or {}).get("notes"), f["note"]) if x)
        if new.get("company"):
            hits = [x for x in self.pick("applications", {"company": [new["company"]]})["items"] if x["at"] not in ("rejected", "withdrawn")]
            new.update({"app": hits[0]["id"]} if len(hits) == 1 else {})
        p = people.save(self.store, new, there)
        self._keep("people", p["id"], old)
        return self._done("person", 1, "%s is %s" % (p["name"], "changed" if there else "on your page People"), show={"page": "people", "id": p["id"]}, tell="A message can be written with write, what: message, person: their name.")

    # ------------------------------------------------------------ the search and its settings
    def _search(self, f):
        job = self.app.job
        if self.command:
            raise StoreError("At the command line this is: python -m app search%s" % (" --check-only" if f.get("read") else ""))
        if f.get("stop"):
            job.stop()
            return self._done("search", 1, "The search stops")
        if job.status["running"] and not f.get("wait"):
            return {"ok": True, "n": 1, "slip": None, "text": "A search is running already: %s, %d of %d." % (job.status["stage"], job.status["done"], job.status["total"])}
        before = set(self.known())
        if not job.status["running"]:
            self.app.do_search({"check_only": bool(f.get("read"))})
        if not f.get("wait") or not self.wait:
            return self._done("search", 1, "The app reads the postings again" if f.get("read") else "The search has started", show={"page": "find"}, tell="It runs for some minutes. The person sees the progress on Find, and new postings appear there.")
        while job.status["running"]:
            if not self.wait(job.status):
                return {"ok": True, "n": 1, "slip": None, "text": "The search is still running. The person wrote something in the meantime."}
            time.sleep(0.5)
        self._fresh()
        if job.status["error"]:
            raise StoreError(job.status["error"])
        new = [x for x in self.pick("postings", {}, ("new",))["items"] if x["id"] not in before]
        return self._done("search", len(new) or 1, "The search is finished: %s" % (_plural(len(new), "new posting") if new else "nothing new"), new, show=self._where("postings", [x["id"] for x in new]) if new else {"page": "find"}, tell="found_days: 0 finds them." if new else "")

    def _settings(self, f):
        if not f:
            raise StoreError("Say what to change.")
        now_, part, auto, more, said, note = self.profile.get("search") or {}, {}, {}, {}, [], ""
        words = dict(f.get("words") or {})
        if f.get("places"):
            part["regions"] = {places.canonical(k): v for k, v in f["places"].items()}
            said += ["%s: %s" % (places.label(k), WISHED[v]) for k, v in part["regions"].items()]
        if f.get("fields"):
            known = {k: field_key(k) for k in f["fields"]}
            part["roles"] = {known[k]: v for k, v in f["fields"].items() if known[k]}
            words.update({k: v for k, v in f["fields"].items() if not known[k]})  # "robotics" is no field here, but a word that the search looks for
            said += ["%s: %s" % (fields.NAMES[k], WISHED[v]) for k, v in part["roles"].items()]
        if words:
            part["words"] = words
            said += ["%s: %s" % (k, WISHED[v]) for k, v in words.items()]
        if f.get("positions"):
            names = {fold(n): k for k, n in fields.POSITION_NAMES.items()}
            wanted = {k: k if k in fields.POSITION_NAMES else names.get(fold(k), "") for k in f["positions"]}
            if not all(wanted.values()):
                raise StoreError("positions is one of: %s." % ", ".join(fields.POSITION_NAMES))
            part["positions"] = {wanted[k]: bool(v) for k, v in f["positions"].items()}
            said += ["%s: %s" % (fields.POSITION_NAMES[k], "wanted" if v else "not wanted") for k, v in part["positions"].items()]
        for k, name in (("skip_companies", "companies"), ("skip_words", "words")):
            off = {fold(x) for x in f.get("allow") or []}
            new = [x for x in list(now_.get(k) or []) + list(f.get(k) or []) if fold(x) not in off]
            if new != list(now_.get(k) or []):
                part[k] = list(dict.fromkeys(new))
                said += ["never again: %s" % x for x in f.get(k) or []] + ["allowed again: %s" % x for x in now_.get(k) or [] if fold(x) in off]
        for k, key, words_ in (("season", "season", "summer %s"), ("paid_only", "paid_only", "only paid positions: %s"), ("every_day", "every_day", "search every day: %s")):
            if k in f:
                part[key] = f[k]
                said.append(words_ % ({True: "yes", False: "no"}[f[k]] if isinstance(f[k], bool) else f[k]))
        for k, key, words_ in (("prepare_saved", "saved", "prepare what is saved: %s"), ("prepare_daily", "daily", "prepared each day: %s"), ("adapt_cv", "cv", "adapt the CV each time: %s")):
            if k in f:
                auto[key] = f[k]
                said.append(words_ % ({True: "yes", False: "no"}[f[k]] if isinstance(f[k], bool) else f[k]))
        for k, words_ in (("session_minutes", "length of a sending session: %s minutes"), ("goal_per_week", "applications per week: %s")):
            if k in f:
                more[k] = f[k]
                said.append(words_ % f[k])
        changes = dict(more, **{k: v for k, v in (("search", part), ("auto", auto)) if v})
        if not changes:
            raise StoreError("Nothing would change.")
        after = self.app.do_profile({"changes": changes})
        self.was["profile"] = {"before": {k: self.profile.get(k) for k in changes}, "after": {k: after.get(k) for k in changes}}
        if "daily" in auto and auto["daily"] and not self._who():
            note = NOBODY
        return self._done("settings", 1, "Settings changed", said, note=note, show={"page": "settings/search" if part else "settings/assistant" if auto else "settings"}, tell="The next search uses this. What is in the list already stays.")

    def _open(self, f):
        if self.command:
            raise StoreError("Only the chat in the app can open a page.")
        if f.get("id"):
            i, part = f["id"], f.get("part", "").lower()
            if i in self.apps():
                return {"ok": True, "n": 1, "slip": None, "go": "#/app/%s%s" % (i, "/" + part if part in ("letter", "cv", "form", "posting", "practice", "notes") else ""), "text": "The page of %s opens." % self.apps()[i]["company"]}
            if i in self.known():
                return {"ok": True, "n": 1, "slip": None, "go": "#/find/%s" % i, "text": "The posting of %s opens." % self.known()[i]["company"]}
            raise StoreError("There is nothing with the ID %s." % i)
        page = PAGES.get(re.sub(r"[_-]", " ", f.get("page", "").lower()))
        if not page:
            raise StoreError("There is no such page. There are: %s." % ", ".join(sorted(PAGES)))
        return {"ok": True, "n": 1, "slip": None, "go": "#/" + page, "text": "The page opens."}

    # ------------------------------------------------------------ taking it back
    def _undo(self, f):
        """Only what this app wrote down itself is taken back, so an ID says nothing about any other file."""
        i = f.get("id") or self.last_change()
        if not i:
            raise StoreError("There is nothing to take back.")
        what, stays = self.take_back(i)
        return {"ok": True, "n": 1, "slip": None, "undone": i, "stays": stays, "text": " ".join(x for x in ("Taken back: %s." % what, stays) if x)}

    def last_change(self):
        """The ID of the last change that was not taken back yet."""
        for p in sorted(self.store.path("trash", "undo").glob("u-*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                if not json.loads(read_text(p, "{}")).get("taken_back"):
                    return p.stem
            except ValueError:
                continue
        return ""

    def take_back(self, change_id):
        """Puts everything back as it was before a change. Returns (what that was, what stays because you went on with it)."""
        s, file = self.store, self.store.path("trash", "undo", "%s.json" % change_id)
        if not re.match(r"^u-[0-9a-f]{6,40}$", change_id or "") or not file.is_file():
            raise StoreError("This can no longer be taken back.")
        was = json.loads(read_text(file))
        if was.get("taken_back"):
            raise StoreError("This was taken back already.")
        stays, requests = [], {r["id"]: r for r in s.requests()}
        finished = {requests[i]["app"] for i in was.get("requests") or [] if i in requests and requests[i]["status"] == "done"}
        for i in was.get("requests") or []:
            if i in requests and requests[i]["status"] in ("open", "working"):
                self.app.desk.cancel(i)
                s.close_request(i, "You took this back.", "cancelled")
        kept = set()
        for i in list(was.get("new") or []) + list(was.get("back") or []):
            if i not in s.app_ids():
                continue
            a = s.app(i)
            if i in finished or a["status"] != (was.get("at") or {}).get(i, "wish") and i in (was.get("new") or []):
                kept.add(i)
                stays.append("%s stays, because it is %s already" % (a["company"], "prepared" if a["status"] == "wish" else "sent"))
            else:
                s.delete_app(i)
        items, changes, lost = s.matches(), {}, {}
        for i, old in (was.get("postings") or {}).items():
            if i not in items:
                lost[i] = old
            elif items[i].get("app") not in kept or not kept:
                changes[i] = {k: old.get(k) if old.get(k) is not None else {} if k == "fit" else "" for k in was.get("fields") or ["state"]}
        if changes:
            s.update_matches(changes)
        if lost:
            s.add_matches(lost)
        for name in was.get("trash") or []:
            try:
                s.restore_app(name)
            except StoreError as e:
                stays.append("%s: %s" % (name.split("--")[0], str(e).rstrip(".")))
        for i, x in (was.get("apps") or {}).items():
            if i in s.app_ids():
                self._put_back(i, x["before"], x["after"])
        for i, x in (was.get("practice") or {}).items():
            file_ = "applications/%s/%s" % (i, PRACTICE)
            if i in s.app_ids() and s.read(file_, {}) == x["after"]:
                write_json(s.path(file_), x["before"])
        for i, x in (was.get("texts") or {}).items():
            where, i = i.split(":", 1)
            file_ = s.app_dir(i) / "posting.txt" if where == "app" else s._match_file(i)
            if file_.is_file() and read_text(file_, "") == x["after"]:
                write_text(file_, x["before"]) if x["before"] else file_.unlink()
        for r in was.get("closed") or []:
            if (requests.get(r) or {}).get("status") == "cancelled":
                s.mark_request(r, status="open", answer="", done="")
        with s.lock:
            for part, name in (("tasks", "tasks.json"), ("people", people.FILE)):
                if was.get(part):
                    now_ = s.read(name, {})
                    for i, old in was[part].items():
                        now_.pop(i, None) if old is None else now_.update({i: old})
                    write_json(s.path(name), now_)
        if was.get("profile"):
            before, after = was["profile"]["before"], was["profile"]["after"]
            self.app.put_profile({k: v for k, v in without(s.profile(), before, after).items() if k in before})
        if was.get("closed"):
            self._go()
        write_json(file, dict(was, taken_back=now()))
        return was.get("text") or "the last change", "%s." % ". ".join(stays[:4]) if stays else ""

    def _put_back(self, app_id, before, after):
        """Only what the change itself touched, and only where nobody changed it again."""
        with self.store.lock:
            a = self.store.app(app_id)
            a.pop("id")
            write_json(self.store.app_dir(app_id) / "application.json", without(a, before, after))
        self.app._copy_cv(app_id)


def help_text():
    """What the tools do, for a model and for the command line."""
    rows = []
    for name, (listed, own, what) in TOOLS.items():
        rows.append("%s {%s}: %s" % (name, ", ".join((["filter"] if listed else []) + list(own)), what))
    return "\n".join(rows)
