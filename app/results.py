"""What works for you: compares the applications that got further with those that did not.

It counts only what your own files say. With few applications almost every difference is chance, so each comparison
says how sure it is, and nothing is called clear before Fisher's exact test says so.
"""
import datetime as dt
import re
from math import comb
from statistics import median

from . import fields, people, places, score, search
from .store import OWN_CV, STATUS_NAMES
from .util import is_date, read_text, today

PATIENCE = 21  # days: what is younger and still waiting says nothing yet
STAGES = ("applied", "oa", "interview", "offer")
# What the history of an application says about how far it came. Only whole statements at the start of a line count: "candidates may get an assessment" is no invitation.
_TEST = r"(?:an? |the |your )?(?:(?:online|coding|technical|video|first|second|final) )*(?:assessment|test|coding challenge|task|case study)"
_TALK = r"(?:an? |the |your )?(?:(?:online|phone|technical|video|first|second|final|onsite) )*(?:interview|call with|screening call)"
SAYS = [("offer", re.compile(r"^offer \(was|\(was offer\)|^(?:you )?(?:got|received) (?:an|the) offer", re.I)),
        ("interview", re.compile(r"^interview \(was|\(was interview\)|^(?:invited|invitation) (?:to|for) %s|^%s (?:invitation|invite|scheduled|booked|done|completed)|^(?:rejected|declined|no) after %s" % (_TALK, _TALK, _TALK), re.I)),
        ("oa", re.compile(r"^assessment \(was|\(was assessment\)|^(?:invited|invitation) (?:to|for) %s|^%s (?:invitation|invite|received|started|done|completed|passed)|^passed (?:the )?(?:%s|screening)|"
                          r"^(?:rejected|declined) after (?:reviewing )?%s|talent pool after %s" % (_TEST, _TEST, _TEST, _TEST, _TEST), re.I))]
ANSWER = re.compile(r"^(?:%s) \(was|^rejected\b" % "|".join(STATUS_NAMES[s] for s in ("oa", "interview", "offer", "rejected")), re.I)


def between(first, then):
    return (dt.date.fromisoformat(then) - dt.date.fromisoformat(first)).days


def reached(a):
    """How far an application came at its best, also when it was turned down afterwards."""
    lines = [str(x.get("t") or "") for x in a.get("log") or []]
    best = a.get("status") if a.get("status") in STAGES else "applied"
    for stage, rx in SAYS:
        if STAGES.index(stage) > STAGES.index(best) and any(rx.search(t) for t in lines):
            best = stage
    return best


def was_sent(a):
    """Everything that left your desk. What you withdrew or put on hold counts only when it has a date of sending."""
    return a["status"] != "wish" and (a["status"] not in ("withdrawn", "hold") or bool(a.get("applied")))


def chance(a, b, c, d):
    """Fisher's exact test: how often a difference like a of a+b against c of c+d comes about by chance alone, from 0 to 1."""
    k, m, n = a + c, a + b, a + b + c + d
    ways = [comb(k, x) * comb(n - k, m - x) for x in range(max(0, m - (n - k)), min(k, m) + 1)]
    here = comb(k, a) * comb(n - k, b)
    return sum(w for w in ways if w <= here) / comb(n, m)


# ---------------------------------------------------------------- what is compared
def _soon(a):
    n = between(a["posted"], a["applied"]) if is_date(a.get("posted")) and is_date(a.get("applied")) else -1
    return "" if n < 0 else "In the first three days" if n <= 3 else "In the first two weeks" if n <= 14 else "Later than two weeks"


def _size(a):
    return "Startups" if a.get("kind") == "startup" else "Well-known companies" if search.WELL_KNOWN.search(a["company"]) else "Other companies"


def _source(a):
    text = str(a.get("source") or "").strip()
    return "" if not text else text.split(" (")[0].split(",")[0][:40]


def groups(store, profile, wrote=()):
    """[(key, name, what an application belongs to)]. An empty answer means that the files do not say it."""
    cvs = {c["name"]: c.get("label") or c["name"] for c in store.cvs()}
    fit = lambda a: (a.get("rated") or {}).get("total")
    out = [("cv", "CV version", lambda a: "Adapted to the posting" if a.get("cv") == OWN_CV else cvs.get(a.get("cv")) or a.get("cv") or ""),
           ("kind", "Kind of work", lambda a: fields.kind_of(a.get("role"), profile.get("search") or {})),
           ("region", "Place", lambda a: places.label(places.region_of(a, profile) or "") if a.get("location") or a.get("region") else ""),
           ("soon", "How soon you applied", _soon),
           ("size", "Size of the company", _size),
           ("fit", "Fit", lambda a: "" if fit(a) is None else "80 and more" if fit(a) >= 80 else "60 to 79" if fit(a) >= 60 else "Below 60"),
           ("letter", "Letter", lambda a: "With a letter" if a["words"] else "Without a letter" if a.get("cv") or (a.get("form") or {}).get("letter") == "no" else ""),
           ("source", "Where you found it", _source)]
    if wrote:
        out.append(("person", "Contact", lambda a: "You wrote to somebody there" if a["id"] in wrote else "Only the form"))
    return out


ORDER = {"soon": ["In the first three days", "In the first two weeks", "Later than two weeks"], "fit": ["80 and more", "60 to 79", "Below 60"]}


def compare(key, name, belongs, sent):
    """One comparison: every group with its numbers, and the group that stands out most, if one does."""
    rows, unknown = {}, 0
    for a in sent:
        group = belongs(a)
        if not group:
            unknown += 1
            continue
        g = rows.setdefault(group, {"name": group, "sent": 0, "counted": 0, "answered": 0, "further": 0, "waiting": 0})
        g["sent"] += 1
        g["answered"] += a["answered"]
        g["further"] += a["further"]
        g["waiting"] += a["young"]
        g["counted"] += a["counts"]
    order = ORDER.get(key)
    out = sorted(rows.values(), key=(lambda g: order.index(g["name"])) if order else (lambda g: (-g["sent"], g["name"])))
    all_n, all_far, best = sum(g["counted"] for g in out), sum(g["further"] for g in out), None
    for g in out:
        n, far = g["counted"], g["further"]
        if n >= 5 and all_n - n >= 5:
            p = chance(far, n - far, all_far - far, all_n - n - all_far + far)
            if p < 0.1 and (not best or p < best["p"]):
                best = {"group": g["name"], "p": round(p, 4), "better": far * (all_n - n) > (all_far - far) * n, "sure": "clear" if p < 0.01 else "hint", "far": far, "n": n, "other_far": all_far - far, "other_n": all_n - n}
    enough = sum(g["counted"] >= 5 for g in out) >= 1 and any(g["counted"] >= 5 and all_n - g["counted"] >= 5 for g in out)
    return {"key": key, "name": name, "groups": out, "unknown": unknown, "best": best, "enough": enough}


# ---------------------------------------------------------------- the whole report
def cards(store):
    """The applications with what the comparisons need: score, letter, date of the posting and how far they came."""
    profile, known = store.profile(), {m["app"]: m for m in store.matches().values() if m.get("app")}
    have, out = score.mine(profile), []
    for a in map(store.app, store.app_ids()):
        if not was_sent(a):
            continue
        far = reached(a)
        a["rated"] = score.of(dict(a, region=places.region_of(a, profile)), profile, have) if a.get("role") and a.get("kind") != "research" else None
        a["words"] = len(read_text(store.app_dir(a["id"]) / "letter.md").split())
        a["posted"] = a.get("posted") or (known.get(a["id"]) or {}).get("posted") or ""
        a["far"], a["further"], a["answered"] = far, far != "applied", far != "applied" or a["status"] == "rejected"
        a["young"] = not a["answered"] and is_date(a.get("applied")) and between(a["applied"], today()) < PATIENCE
        a["counts"] = a["answered"] or (a["status"] == "applied" and not a["young"])
        out.append(a)
    return out


def report(store):
    """Everything that the page “What works for you” shows."""
    profile, sent, now = store.profile(), cards(store), dt.date.fromisoformat(today())
    made = [compare(key, name, belongs, sent) for key, name, belongs in groups(store, profile, people.written_to(store))]
    made = [c for c in made if len(c["groups"]) > 1]
    monday, weeks = now - dt.timedelta(days=now.weekday()), []
    for n in range(11, -1, -1):
        start = monday - dt.timedelta(days=7 * n)
        weeks.append({"week": start.isoformat(), "sent": sum(is_date(a.get("applied")) and start <= dt.date.fromisoformat(a["applied"]) < start + dt.timedelta(days=7) for a in sent)})
    took = []
    for a in sent:
        first = min((x["d"] for x in a.get("log") or [] if is_date(x.get("d")) and (ANSWER.search(str(x.get("t"))) or any(rx.search(str(x.get("t"))) for _, rx in SAYS))), default="")
        if a["answered"] and first and is_date(a.get("applied")) and between(a["applied"], first) >= 0:
            took.append(between(a["applied"], first))
    count = lambda stage: sum(STAGES.index(a["far"]) >= STAGES.index(stage) for a in sent)
    waiting = [a for a in sent if a["status"] == "applied" and not a["further"]]
    late = sorted(({"id": a["id"], "days": between(a["applied"], today())} for a in waiting if is_date(a.get("applied")) and not a["young"]), key=lambda x: x["days"])
    return {"sent": len(sent), "answered": sum(a["answered"] for a in sent), "further": sum(a["further"] for a in sent), "waiting": len(waiting), "counted": sum(a["counts"] for a in sent),
            "steps": [["Sent", len(sent)], ["Answered", sum(a["answered"] for a in sent)], ["Got an assessment or more", count("oa")], ["Got an interview or more", count("interview")], ["Offer", count("offer")]],
            "compare": made, "stands_out": [c["key"] for c in sorted((c for c in made if c["best"]), key=lambda c: c["best"]["p"])], "weeks": weeks, "goal": profile.get("goal_per_week") or 0,
            "days": {"median": round(median(took)), "n": len(took)} if len(took) >= 3 else None, "late": late,
            "missing": {"applied": [a["id"] for a in sent if not a.get("applied")], "cv": [a["id"] for a in sent if not a.get("cv")]}}


def sentence(c):
    """“CV version, Software: 4 of 9 got further. All others: 1 of 16.”"""
    b = c["best"]
    return "%s, %s: %d of %d got further. All others: %d of %d. %s" % (c["name"], b["group"], b["far"], b["n"], b["other_far"], b["other_n"], "Chance alone rarely does this." if b["sure"] == "clear" else "This is a hint, it can still be chance.")


def as_text(r):
    """The same for the command line and for an assistant."""
    out = ["%d sent, %d answered, %d got further, %d still waiting." % (r["sent"], r["answered"], r["further"], r["waiting"])]
    if r["days"]:
        out.append("Half of the answers came within %d days." % r["days"]["median"])
    found = [c for key in r["stands_out"] for c in r["compare"] if c["key"] == key]
    out += [sentence(c) for c in found] or ["Nothing stands out yet. A comparison needs at least 5 applications on each side that were answered or have waited for three weeks."]
    for c in r["compare"]:
        out.append("\n%s" % c["name"] + ("" if not c["unknown"] else " (not known for %d)" % c["unknown"]))
        out += ["  %-32s %d of %d got further%s" % (g["name"][:32], g["further"], g["counted"], ", %d too new to count" % g["waiting"] if g["waiting"] else "") for g in c["groups"]]
    if r["missing"]["applied"]:
        out.append("\nNo date of sending: %s" % ", ".join(r["missing"]["applied"]))
    return "\n".join(out)
