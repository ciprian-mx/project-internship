"""People, not only forms: whom you know or could ask at a company, what you wrote to them, and when to write again.

You or your assistant type them in, and they stay in private/people.json. The app reads no profiles on other sites:
it gives you links to searches that you open yourself. It writes drafts and never sends one.
"""
import datetime as dt
import re

from . import documents
from .store import StoreError
from .util import fold, is_date, now, slug, today, write_json

FILE = "people.json"
HOW = {"recruiter": "Recruiter", "manager": "Leads a team there", "team": "Works there", "alumni": "Went to your university", "friend": "You know each other", "other": "Something else"}
STATES = {"new": "To write", "written": "Written", "answered": "Answered", "done": "Done"}
FIELDS = ("name", "role", "company", "app", "link", "email", "how", "state", "written", "next", "kind", "message", "notes", "source")
PATIENCE = 7  # days without an answer after which one more short message is fine
NAME = "[person]"  # what a model reads instead of the name
TITLES = re.compile(r"^(?:prof(?:essor)?|dr|doctor|mr|mrs|ms|mx)\b\.?\s+", re.I)


def load(store):
    return {k: p for k, p in store.read(FILE, {}).items() if isinstance(p, dict) and p.get("name")}


def one(store, person_id):
    p = load(store).get(person_id)
    if not p:
        raise StoreError("That person is no longer in the list.")
    return dict(p, id=person_id)


def called(name):
    """What a message says to them: the first name, or the last one after a title."""
    name = str(name or "").strip()
    m = TITLES.match(name)
    if m:
        title = "Professor" if name.lower().startswith("prof") else m.group(0).strip()
        return "%s %s" % (title, name[m.end():].split()[-1]) if name[m.end():].split() else name
    return name.split()[0] if name else ""


def _clean(store, fields):
    out = {}
    for k in FIELDS:
        if k in fields:
            out[k] = str(fields[k] if fields[k] is not None else "").strip()[:6000 if k in ("message", "notes") else 300]
    if out.get("link") and not re.match(r"^https?://", out["link"]):
        out["link"] = "https://" + out["link"]
    if out.get("email") and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", out["email"]):
        raise StoreError("This does not look like an email address: %s" % out["email"])
    for k, known in (("how", HOW), ("state", STATES)):
        if k in out and out[k] not in known:
            raise StoreError("Write one of these as %s: %s." % (k, ", ".join(known)))
    for k in ("written", "next"):
        if out.get(k) and not is_date(out[k]):
            raise StoreError("Write the date as YYYY-MM-DD.")
    if out.get("app") and out["app"] not in store.app_ids():
        raise StoreError("There is no application %s." % out["app"])
    return out


def _write(store, items):
    write_json(store.path(FILE), items)


def _note(p, what, **more):
    p["log"] = ([dict({"d": today(), "t": what}, **more)] + list(p.get("log") or []))[:40]


def save(store, fields, person_id=""):
    """Adds somebody, or changes what you know about them."""
    with store.lock:
        items, new = load(store), _clean(store, fields)
        if person_id and person_id not in items:
            raise StoreError("That person is no longer in the list.")
        p = items.get(person_id) or {"name": "", "role": "", "company": "", "app": "", "link": "", "email": "", "how": "other", "state": "new", "written": "", "next": "", "kind": "", "message": "", "notes": "", "created": today(), "log": []}
        was = p["state"]
        if new.get("kind", p["kind"]) != p["kind"] and p["message"] and not new.get("message", "-"):
            _note(p, "Earlier draft", text=p["message"])
        p.update(new)
        if not p["name"]:
            raise StoreError("Write the name of the person.")
        if p["app"] and not p["company"]:
            p["company"] = store.app(p["app"])["company"]
        if person_id and p["state"] != was:
            _note(p, STATES[p["state"]])
            if p["state"] in ("answered", "done"):
                p["next"] = new.get("next") or ""
        if not person_id:
            person_id, n = slug(p["name"], limit=48), 2
            while person_id in items:
                person_id, n = "%s-%d" % (slug(p["name"], limit=48), n), n + 1
        items[person_id] = p
        _write(store, items)
        return dict(p, id=person_id)


def sent(store, person_id, day="", remind=True):
    """You sent the message yourself. It is kept, and the app reminds you after a week. Returns (after, before)."""
    with store.lock:
        items = load(store)
        if person_id not in items:
            raise StoreError("That person is no longer in the list.")
        p, day = items[person_id], day if is_date(day) else today()
        before = dict(p, log=list(p.get("log") or []))
        _note(p, "You wrote", text=p.get("message") or "")
        p["log"][0]["d"] = day
        p.update(state="written", written=day, message="", kind="", next=(dt.date.fromisoformat(day) + dt.timedelta(days=PATIENCE)).isoformat() if remind else "")
        _write(store, items)
    if p.get("app") in store.app_ids():
        store.update_app(p["app"], {}, log="You wrote to %s" % p["name"])
    return dict(p, id=person_id), before


def back(store, person_id, before):
    """Undo: the person as they were before."""
    with store.lock:
        items = load(store)
        log = [x for x in before.get("log") or [] if isinstance(x, dict)]
        items[person_id] = dict(items.get(person_id) or {"created": today()}, **dict(_clean(store, before), log=log))
        if not items[person_id].get("name"):
            raise StoreError("Write the name of the person.")
        _write(store, items)
        return dict(items[person_id], id=person_id)


def remove(store, person_id):
    """Takes somebody out of the list. A copy stays in private/trash."""
    with store.lock:
        items = load(store)
        gone = items.pop(person_id, None)
        if not gone:
            raise StoreError("That person is no longer in the list.")
        write_json(store.path("trash", "person-%s--%s.json" % (person_id, now().replace(":", "").replace("T", "-"))), gone)
        _write(store, items)
        return gone


def written_to(store):
    """The applications where you wrote to somebody."""
    return {p["app"] for p in load(store).values() if p.get("app") and (p.get("written") or p.get("state") in ("written", "answered"))}


# ---------------------------------------------------------------- messages
def messages():
    """The kinds of message that are for a person: {id: {label, text, subject, to, limit}}."""
    return {m["id"]: m for m in documents.load_messages() if m.get("to")}


def fitting(p, a=None):
    """The kind of message that comes next with this person. a is the application: once it is sent, a referral comes too late for it at most companies."""
    if p.get("state") == "written":
        return "nudge"
    if p.get("state") == "answered":
        return "thanks"
    if p.get("how") == "recruiter":
        return "recruiter"
    if p.get("how") == "friend":
        return "talk" if a and a.get("status") != "wish" else "referral"
    return "connect" if "linkedin.com" in p.get("link", "") and not p.get("email") else "talk"


def draft(store, person_id, kind=""):
    """{kind, label, subject, text, limit}: a message with everything filled in that your files know. The rest are gaps."""
    p, known = one(store, person_id), messages()
    a = store.app(p["app"]) if p.get("app") in store.app_ids() else {}
    kind = kind if kind in known else fitting(p, a)
    m = known[kind]
    fill = lambda text: documents.fill(text, store.profile(), dict(a, company=p.get("company") or a.get("company"), role=a.get("role") or "[the role]"), p)
    return {"kind": kind, "label": m["label"], "subject": fill(m.get("subject")), "text": fill(m["text"]), "limit": m.get("limit") or 0}


def hide(text, p):
    """A text for a model without the name of the person."""
    words = [w for w in re.split(r"[\s.]+", TITLES.sub("", p["name"])) if len(w) > 2]
    for x in [p["name"]] + sorted(words, key=len, reverse=True):
        text = re.sub(r"(?<!\w)%s(?!\w)" % re.escape(x), NAME, str(text or ""))
    return re.sub(r"[^@\s]+@[^@\s]+\.\w+", "[email]", re.sub(r"(\[person\]\s*){2,}", NAME + " ", text))


def facts(store, p, kind):
    """What a model may know about the person: no name, no address."""
    m, wrote = messages().get(kind) or messages()[fitting(p)], [x["text"] for x in p.get("log") or [] if x.get("text")]
    rows = [("Who it is", HOW[p.get("how") or "other"]), ("Their job", p.get("role")), ("Company", p.get("company")), ("What the student knows about them", p.get("notes"))]
    out = ["The person that the student writes to, called [person] here:\n" + "\n".join("- %s: %s" % (k, hide(v, p)) for k, v in rows if v),
           "The kind of message: %s.%s" % (m["label"], " It must stay under %d characters, the greeting included, and has no closing line." % (m["limit"] - 10) if m.get("limit") else "")]
    if wrote:
        out.append("=== What the student wrote to them before, the latest first ===\n%s\n=== End ===" % "\n---\n".join(hide(x, p) for x in wrote[:3]))
    if p.get("message"):
        out.append("=== The draft so far. Keep what the student says in it. ===\n%s\n=== End of the draft ===" % hide(p["message"], p))
    return out


def take(store, person_id, text, kind=""):
    """Keeps a draft that an assistant wrote. An earlier draft stays in the history."""
    with store.lock:
        items = load(store)
        if person_id not in items:
            raise StoreError("That person is no longer in the list.")
        p, text = items[person_id], str(text).strip()
        text = re.sub(r"(?m)^```\w*\s*$", "", text).replace(NAME, called(p["name"])).strip()
        if len(text) < 20:
            raise StoreError("There is no message in this answer.")
        if p.get("message") and p["message"].strip() != text:
            _note(p, "Earlier draft", text=p["message"])
        p["message"], p["kind"] = text[:6000], kind or p.get("kind") or fitting(p)
        _write(store, items)
        return dict(p, id=person_id)


def find(store, who):
    """A person by ID, or by name when there is only one with it."""
    items = load(store)
    if who in items:
        return who
    hits = [k for k, p in items.items() if fold(p["name"]) == fold(who)]
    return hits[0] if len(hits) == 1 else ""


def as_text(p):
    """One person for the command line."""
    out = ["%s%s  [%s]" % (p["name"], ", %s" % p["role"] if p.get("role") else "", p["id"]), "%s, %s. %s%s" % (p.get("company") or "no company", HOW[p.get("how") or "other"].lower(), STATES[p.get("state") or "new"], ", next on %s" % p["next"] if p.get("next") else "")]
    out += ["%s: %s" % (k, p[v]) for k, v in (("Profile", "link"), ("Email", "email"), ("Application", "app"), ("Notes", "notes")) if p.get(v)]
    if p.get("message"):
        out.append("--- Draft ---\n%s" % p["message"])
    return "\n".join(out + ["%s  %s%s" % (x["d"], x["t"], ": " + re.sub(r"\s+", " ", x["text"])[:200] if x.get("text") else "") for x in p.get("log") or []])
