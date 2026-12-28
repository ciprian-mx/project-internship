"""What the app does for an application by itself, with or without an assistant.

It reads the posting and the questions of the form, fills in what your profile knows, takes the CV version that fits
and makes the PDF files. It also knows what is left for you, and which new postings are worth preparing first.
Letters, answers and adapted CVs come from an assistant: app/assistant.py. Nothing is ever sent.
"""
import base64
import datetime as dt
import re
import threading
import time

from . import documents, fields, forms, places, postings, score
from .store import OWN_CV, OWN_TEXT, StoreError
from .util import is_date, norm, read_bytes, read_text, today

GOOD = 60  # the score that a posting needs before the app prepares it without being asked


class Later(StoreError):
    """It did not work this time, but it may in half an hour."""


def why_unread(e):
    return {"busy": "The job site wants fewer requests at the moment. Try again in ten minutes.", "silent": "The site did not answer. Try again later.", "blocked": "This site cannot be reached from your network.",
            "refused": "This site does not let programs read its postings. Open it and paste the text."}.get(e.kind, "The app could not make sense of this page. Open it and paste the text.")


def read_posting(store, app_id):
    """Reads the posting again: keeps its text (postings disappear) and checks whether you can apply."""
    a = store.app(app_id)
    if not a.get("url"):
        raise StoreError("The app has no text of this posting. Add its link, or paste the text.")
    try:
        d = postings.read(a["url"], None, a["company"])
    except postings.Unreadable as e:
        if e.kind == "gone":
            store.update_app(app_id, {"fit": {"verdict": "closed", "why": ["The posting is no longer online"], "facts": {}, "quote": "", "checked": today()}}, log="The posting is gone")
            raise StoreError("The posting is no longer online.")
        raise (Later if e.kind in ("busy", "silent") else StoreError)(why_unread(e))
    return take_posting(store, app_id, d["text"], d.get("title") or "", d.get("deadline") or "")


def take_posting(store, app_id, text, title="", deadline=""):
    """Keeps the text of a posting, checks whether you can apply, and notes the deadline when the application has none."""
    a = store.app(app_id)
    f = score.read(text, store.profile(), places.where(a), a.get("role") or title, a["company"])
    if deadline and "Deadline" not in f["facts"]:
        f["facts"]["Deadline"] = deadline
    store.save_posting(app_id, text, a.get("url") or "", title or a.get("role") or "")
    changes = {"fit": f}
    if not a.get("deadline") and f["facts"].get("Deadline"):
        changes["deadline"] = f["facts"]["Deadline"]
    return store.update_app(app_id, changes)


def choose_cv(store, a):
    """The CV version for a role: the only one there is, or the one whose name and purpose belong to the same kind of work. "" when that is not clear."""
    known = store.cvs()
    if len(known) < 2:
        return known[0]["name"] if known else ""
    kinds = lambda text: {name for _, name in fields.kinds(text, {})}
    want = kinds("%s %s" % (a.get("role") or "", a.get("tag") or ""))
    scores = sorted(((len(want & kinds(" ".join((c["label"], c["use"], re.sub(r"[_\-.]", " ", c["name"]))))), c["name"]) for c in known), reverse=True)
    return scores[0][1] if scores[0][0] and scores[0][0] > scores[1][0] else ""


def certain(store, app_id, step=None, form=True, cv=True):
    """Everything that needs no assistant. Returns what did not work: {"posting": why, "form": why}, each "" when it did, and later when the posting is worth another try."""
    step, out = step or (lambda name: None), {"posting": "", "form": ""}
    a = store.app(app_id)
    if not store.posting(app_id).strip():
        step("Read the posting")
        try:
            a = read_posting(store, app_id)
        except StoreError as e:
            out.update({"posting": str(e)}, **({"later": True} if isinstance(e, Later) else {}))
    if form and not a.get("form") and forms.find(a.get("url"))[0]:
        step("Read the form")
        try:
            a = forms.bring(store, app_id)
        except postings.Unreadable as e:
            out["form"] = "The questions of the form could not be read: %s." % str(e).rstrip(".")
        except (ValueError, KeyError, TypeError, AttributeError):
            out["form"] = "The questions of the form could not be read: the page looks different from what the app knows."
    if cv and a["status"] == "wish" and not a.get("cv"):
        name = choose_cv(store, a)
        if name:
            a = store.update_app(app_id, {"cv": name}, quiet=True)
    try:
        documents.refresh_cv(store, a, store.profile())
    except OSError:
        pass  # the copy is open in another program
    return out


def no_ai(store, a):
    """The sentence in which this company asks for applications without the help of an AI, or ""."""
    return (a.get("form") or {}).get("no_ai") or forms.no_ai(store.posting(a["id"]), *["%s %s" % (x["q"], x.get("more") or "") for x in a.get("answers") or []])


def for_ai(text):
    """A sentence in a posting that speaks to AI programs instead of people, or ""."""
    return next((re.sub(r"\s+", " ", s).strip()[:300] for s in re.split(r"(?<=[.!?])\s+|\n", str(text or "")) if forms.FOR_AI.search(s)), "")


# ---------------------------------------------------------------- PDF files
def print_letter(store, app_id):
    """Makes the PDF of a letter that is complete and has none, or an old one. Returns its name, or "" when there was nothing to do."""
    a = store.app(app_id)
    return documents.make_letter_pdf(store, app_id) if a["status"] == "wish" and documents.letter_pdf(store, a) in ("missing", "old") else ""


def to_print(store):
    """Applications whose letter is complete but not printed yet."""
    out, profile = [], store.profile()
    for app_id in store.app_ids():
        try:
            a = store.app(app_id)
            if a["status"] == "wish" and documents.letter_pdf(store, a, profile) in ("missing", "old"):
                out.append(app_id)
        except (StoreError, KeyError):
            continue
    return out


class Printer:
    """Makes the PDF of a letter by itself, a few seconds after the last change to it."""

    def __init__(self, store, wait=4):
        self.store, self.wait, self.lock, self.due, self.thread = store, wait, threading.Lock(), {}, None

    def soon(self, app_id, wait=None):
        with self.lock:
            self.due[app_id] = time.monotonic() + (self.wait if wait is None else wait)
            if not self.thread:
                self.thread = threading.Thread(target=self._run, daemon=True)
                self.thread.start()

    def _run(self):
        while True:
            with self.lock:
                if not self.due:
                    self.thread = None
                    return
                app_id = min(self.due, key=self.due.get)
                ready = self.due[app_id] <= time.monotonic()
                if ready:
                    del self.due[app_id]
            if not ready:
                time.sleep(0.2)
                continue
            try:
                print_letter(self.store, app_id)
            except Exception:
                pass  # the page shows that the file is missing. Its button tries again and says what is wrong


# ---------------------------------------------------------------- filling in the form
def package(store, app_id):
    """What the bookmark in your browser needs to fill in the form: your details, the answers, the letter and the files to attach. What still has a gap stays out."""
    a, p, folder = store.app(app_id), store.profile(), store.app_dir(app_id)
    try:
        documents.refresh_cv(store, a, p)
    except OSError:
        pass  # the copy is open in another program
    person, studies, free, letter = p.get("person") or {}, p.get("studies") or {}, p.get("available") or {}, store.letter(app_id)["text"].strip()
    you = dict({k: person.get(k) for k in ("first_name", "last_name", "email", "phone", "city", "country", "linkedin", "github", "website")}, full_name=documents.full_name(p),
               **{k: studies.get(k) for k in ("university", "degree", "graduation")}, **{k: free.get(k) for k in ("from", "to")})
    files = []
    for kind, name, ok in (("cv", documents.cv_name(p), a.get("cv")), ("letter", documents.letter_name(p, a), documents.letter_pdf(store, a, p) == "ready")):
        if ok and (folder / name).is_file():
            files.append({"kind": kind, "name": name, "data": base64.b64encode(read_bytes(folder / name)).decode("ascii")})
    asked = [{"q": x["q"], "name": x.get("name") or "", "a": documents.fill(x.get("a"), p, a).strip()} for x in a.get("answers") or [] if x.get("q")]
    ready = lambda x: x["a"] and not documents.gaps(x["a"])
    return {"internship": 1, "app": app_id, "company": a["company"], "you": {k: v for k, v in you.items() if v}, "answers": [x for x in asked if ready(x)], "waiting": [dict(x, a="") for x in asked if not ready(x)],
            "letter": letter if a.get("letter") and not documents.gaps(letter) else "", "files": files}


# ---------------------------------------------------------------- what is left for you
def open_questions(a):
    """The questions of a form that have to be answered and are not yet, or whose answer has a gap."""
    return [x for x in a.get("answers") or [] if documents.gaps(x.get("a")) or (x.get("must") and not str(x.get("a") or "").strip())]


def says(text, word):
    """Whether a text has this number or name, and not only as a part of a longer one."""
    return bool(re.search(r"(?<!\w)(?<!\d[.,])%s(?![.,]?\d)(?!\w)" % re.escape(word), str(text or "")))


def doubts(store, a):
    """What a draft still says although the app found it in none of the sources: {"letter": [...], "answers": [...], "cv": [...]}, only the parts that have something."""
    found = (a.get("check") or {}) if a.get("status") == "wish" else {}
    text = lambda part: "\n".join(x.get("a") or "" for x in a.get("answers") or []) if part == "answers" else store.letter(a["id"])["text"] if part == "letter" else read_text(store.app_dir(a["id"]) / OWN_TEXT) if a.get("cv") == OWN_CV else ""
    out = {part: [w for w in words if says(text(part), w)] for part, words in found.items() if words}
    return {part: words for part, words in out.items() if words}


def left(store, a, profile=None):
    """What an application still needs from you before it can go out, each in a few words. [] means that it is ready to send."""
    if a.get("status") != "wish":
        return []
    out, state = [], documents.letter_pdf(store, a, profile)
    if not a.get("role"):
        out.append("name the role")
    if state == "gaps":
        n = len(documents.gaps(store.letter(a["id"])["text"]))
        out.append("fill in %s in the letter" % ("one gap" if n == 1 else "%d gaps" % n))
    elif a.get("letter") and not store.letter(a["id"])["text"].strip():
        out.append("write the letter")
    if not a.get("cv"):
        out.append("choose a CV")
    n, long = len(open_questions(a)), sum(forms.too_long(x) for x in a.get("answers") or [])
    if n:
        out.append("answer %s of the form" % ("one question" if n == 1 else "%d questions" % n))
    if long:
        out.append("shorten %s" % ("one answer" if long == 1 else "%d answers" % long))
    for part, words in doubts(store, a).items():
        out.append("check %s in the %s" % (words[0] if len(words) == 1 else "%d points" % len(words), {"cv": "CV"}.get(part, part)))
    return out


# ---------------------------------------------------------------- what to prepare next
def unprepared(store):
    """Applications that nobody has begun to write, the most urgent first: their letter is still empty."""
    busy = {r["app"] for r in store.requests() if r["status"] in ("open", "working") and r["kind"] == "prepare"}
    out = []
    for app_id in store.app_ids():
        a = store.app(app_id)
        if a["status"] == "wish" and a.get("role") and app_id not in busy and (a.get("fit") or {}).get("verdict") != "closed" and a.get("letter") and not store.letter(app_id)["text"].strip():
            out.append(a)
    return [a["id"] for a in sorted(out, key=lambda a: (min(x for x in (a.get("due") or "9", a.get("deadline") or "9")), a.get("created") or ""))]


def best(store, n, profile=None):
    """New postings to prepare first: clearly open to you, with a good score, and one for each company that has nothing waiting yet."""
    profile = profile or store.profile()
    have, taken, out = score.mine(profile), set(), []
    for app_id in store.app_ids():
        a = store.app(app_id)
        if a["status"] == "wish":
            taken.add(norm(a["company"]))
    rated = [(score.of(m, profile, have)["total"], k, m) for k, m in store.matches().items() if m.get("state") == "new" and m.get("kind") != "research" and (m.get("fit") or {}).get("verdict") == "open"]
    for total, k, m in sorted(rated, key=lambda x: (-x[0], x[1])):
        if len(out) >= n or total < GOOD:
            break
        if norm(m.get("company")) not in taken:
            taken.add(norm(m.get("company")))
            out.append(k)
    return out


def helper(store, demo=False):
    """Who can do the writing: "model" for one that is connected, "folder" when an assistant that works in this folder has answered here before, or ""."""
    from . import models
    if not demo and models.chosen(store.profile())["provider"]:
        return "model"
    return "folder" if any(r["status"] == "done" and r.get("by") != "model" and not r.get("pasted") for r in store.requests()) else ""


# ---------------------------------------------------------------- a sending session
OLD = 90  # days after which a posting may well be filled, so it is worth a look before you send anything


def session(apps, offline=()):
    """What a sending session goes through: {"ready": [id], "nearly": [id], "old": [[id, why]]}. apps are the cards of the page, offline the applications whose posting was taken down.

    The best fit comes first, then what closes first, then the newest posting. Only what closes today or tomorrow comes before that."""
    day, ready, nearly, old = today(), [], [], []
    soon = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    number = lambda iso: dt.date.fromisoformat(iso).toordinal() if is_date(iso) else 0
    for a in apps:
        fit, until, age = a.get("fit") or {}, a.get("deadline") or "", number(day) - number(a.get("posted")) if is_date(a.get("posted")) else 0
        if a["status"] != "wish":
            continue
        why = "The deadline has passed" if until and until < day else "" if a.get("checked") else "The posting is no longer online" if a["id"] in offline else \
            "Closed to you: %s" % (fit.get("why") or ["the posting rules it out"])[0] if fit.get("verdict") == "closed" else "Posted %d months ago, so look whether it is still open" % round(age / 30) if age > OLD else ""
        if why:
            old.append([a["id"], why])
        if why and not why.startswith("Posted") or (a.get("opens") or "") > day:
            continue
        rank = (-((a.get("rated") or {}).get("total") or 0), min(x or "9" for x in (until, a.get("due"))), -number(a.get("posted")), a["company"].lower())
        if not a["left"]:
            ready.append(((not until or until > soon,) + rank, a["id"]))
        elif not any(x.startswith(("write the letter", "name the role")) for x in a["left"]):
            nearly.append(((len(a["left"]),) + rank, a["id"]))
    return {"ready": [i for _, i in sorted(ready)], "nearly": [i for _, i in sorted(nearly)], "old": old}


def order(store):
    """The same straight from the files, for a command."""
    profile, known, apps = store.profile(), {m["app"]: m for m in store.matches().values() if m.get("app")}, []
    have = score.mine(profile)
    for a in map(store.app, store.app_ids()):
        if a["status"] == "wish":
            rated = score.of(dict(a, region=places.region_of(a, profile)), profile, have) if a.get("role") and a.get("kind") != "research" else None
            apps.append(dict(a, posted=a.get("posted") or (known.get(a["id"]) or {}).get("posted") or "", left=left(store, a, profile), rated=rated))
    return session(apps, {k for k, m in known.items() if m.get("state") == "gone"})


def daily_pick(store):
    """Once a day: saves the best new postings and leaves them to the assistant. Returns the applications."""
    profile, state = store.profile(), store.state()
    n, who = (profile.get("auto") or {}).get("daily") or 0, helper(store)
    if not n or not who or state.get("picked") == today():
        return []
    store.set_state(picked=today())
    out = []
    for match_id in best(store, n, profile):
        a = store.save_match(match_id)
        store.add_request("prepare", a["id"], by="model" if who == "model" else "")
        out.append(a)
    return out
