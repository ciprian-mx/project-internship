"""Skill gaps: what the postings that fit you ask for and your list or your CV does not show, and a small project that covers several of them.

Everything here is counted from postings that the app has read. It sends nothing and needs no model.
"""
import datetime as dt
import json

from . import assistant, paths, score
from .store import StoreError
from .util import read_text, today

MOST = 150  # postings that are compared, the ones that fit you best
LOOK = 80  # the score from which a posting is a strong match
OPEN = ("wish", "applied", "oa", "interview", "offer", "hold")
ONE_OF = [set(score.LANGUAGES), {"AWS", "Azure", "Google Cloud", "Cloud platforms"}, {"React", "Vue", "Angular"}, {"Django", "Flask", "FastAPI", "Spring", "Node.js"}, {"PyTorch", "TensorFlow", "JAX"}]  # one of each is enough for a project


def _also(name):
    """A skill with everything that it also shows."""
    out, todo = set(), [name]
    while todo:
        x = todo.pop()
        if x not in out:
            out.add(x)
            todo += score.IMPLIES.get(x, [])
    return out


def _points(needs, have):
    return score.SKILL * score._skills(needs, have)[0] ** 1.25


def pool(store, profile, have):
    """The postings to learn from: those that suit you apart from the skills, and those that you saved or sent, which count double."""
    out, taken = [], set()

    def add(x, title, weight, **link):
        needs = [n for n in (x.get("fit") or {}).get("needs") or [] if n[1] >= 1]
        if needs:
            total = score.of(x, profile, have)["total"]
            out.append(dict({"needs": needs, "weight": weight, "rest": total - _points(needs, have), "company": x.get("company") or "", "title": title or ""}, **link))
    for i in store.app_ids():
        a = store.app(i)
        if a["status"] in OPEN and a.get("kind") != "research":
            add(a, a.get("role"), 2, app=i)
        taken.add(i)
    for i, m in store.matches().items():
        if m.get("state") == "new" and m.get("app") not in taken and (m.get("fit") or {}).get("verdict") in ("open", "check"):
            add(m, m.get("title"), 1, match=i)
    return sorted(out, key=lambda x: (-x["weight"], -x["rest"]))[:MOST]


def _missing(p, have):
    """The names that would close a gap in this posting: {name: weight}."""
    out = {}
    for names, weight in p["needs"]:
        if not any(n in have for n in names):
            for n in names:
                out[n] = max(out.get(n, 0), weight)
    return out


def gaps(postings, have, skip=(), most=10):
    """What to learn, the most useful first. Every step assumes that you have learned the ones before it, so AWS, Azure and Google Cloud do not all stand on top."""
    named, now, out = {}, set(have), []
    for p in postings:
        p["missing"] = _missing(p, have)
        for n in p["missing"]:
            named.setdefault(n, []).append(p)
    skip, some = set(skip), max(2, round(len(postings) * 0.03))
    names = [n for n in named if n not in skip and n in score.NAMES and len(named[n]) >= some]
    gain = lambda n: sum(p["weight"] * (_points(p["needs"], now | _also(n)) - _points(p["needs"], now)) for p in named[n])
    first = sorted(names, key=lambda n: -gain(n))[:most + 14]
    while first and len(out) < most:
        best = max(first, key=gain)
        if gain(best) <= 0:
            break
        first.remove(best)
        ps = sorted(named[best], key=lambda p: (-p["weight"], -p["rest"]))
        out.append({"name": best, "asked": len(ps), "must": sum(p["missing"][best] > 1 for p in ps), "gain": round(gain(best), 1),
                    "lift": sum(p["rest"] + _points(p["needs"], have) < LOOK <= p["rest"] + _points(p["needs"], have | _also(best)) for p in ps),
                    "near": sorted(score.NEAR.get(best, set()) & have, key=lambda x: score.NAMES.index(x))[:3],
                    "examples": [{k: p[k] for k in ("company", "title", "app", "match") if p.get(k)} for p in ps[:3]]})
        now |= _also(best)
    return out


def _in_cvs(store):
    """[skills that a CV of yours names] for every CV whose text the app can read."""
    texts = [assistant.cv_text(c["path"]) for c in store.cvs()]
    return [set().union(*[_also(n) for n in score.named(t)] or [set()]) for t in texts if len(t) > 200]


def projects():
    return json.loads(read_text(paths.TEMPLATES / "projects.json", "[]"))


def ideas(missing, have, most=6):
    """Small projects that cover several gaps, the best first. missing: {name: how much it brings}."""
    out = []
    for p in projects():
        if p["base"] and not set(p["base"]) & have:
            continue  # it starts from something that you cannot do yet
        covers = []
        for n in sorted((n for n in p["skills"] if n in missing), key=lambda n: -missing[n]):
            if not any(n in g and g & set(covers) for g in ONE_OF):
                covers.append(n)
        if covers:
            out.append(((len(covers) > 1, sum(missing[n] for n in covers[:5]) / (p["days"] + 6)), dict(p, covers=covers[:5])))  # one that covers several goes first
    return [p for _, p in sorted(out, key=lambda x: x[0], reverse=True)[:most]]


def report(store):
    profile = store.profile()
    have, skip = score.mine(profile), profile.get("skip_skills") or []
    postings = pool(store, profile, have)
    learn = gaps(postings, have, skip)
    asked = {}
    for p in postings:
        for n in {n for names, _ in p["needs"] for n in names}:
            asked[n] = asked.get(n, 0) + 1
    shown, listed = _in_cvs(store), set(score.named(" , ".join(str(x) for x in profile.get("skills") or []) + " ,"))
    everywhere = set().union(*shown) if shown else set()
    order = lambda names: [{"name": n, "asked": asked[n]} for n in sorted(names, key=lambda n: -asked[n])][:8]
    some = max(2, round(len(postings) * 0.03))
    in_cv = [n for n in everywhere - have if asked.get(n, 0) >= some and n not in skip]
    learn = [x for x in learn if x["name"] not in in_cv]
    return {"postings": len(postings), "saved": sum(p["weight"] == 2 for p in postings), "learn": learn, "cvs": len(shown), "skipped": [x for x in skip if x],
            "add": order(in_cv), "show": order(n for n in listed - everywhere if asked.get(n, 0) >= some) if shown else [],
            "projects": ideas({x["name"]: x["gain"] for x in learn}, have), "have": len(have)}


def begin(store, project_id):
    """Puts the steps of a project on your list, spread over its days."""
    p = next((p for p in projects() if p["id"] == project_id), None)
    if not p:
        raise StoreError("That project is no longer in the list.")
    n, first, out = len(p["steps"]), dt.date.fromisoformat(today()), []
    for i, step in enumerate(p["steps"], 1):
        due = first + dt.timedelta(days=round(p["days"] * 1.4 * i / n))
        out.append(store.save_task({"title": "%s, step %d: %s" % (p["title"], i, step), "due": due.isoformat()})["id"])
    return out


def as_text(r):
    if not r["postings"]:
        return "Nothing to compare yet. Search first, and let the app read the postings."
    out = ["From %d postings that suit you apart from the skills:" % r["postings"]]
    out += ["  %-24s asked for by %d, a requirement in %d%s" % (x["name"], x["asked"], x["must"], "; close to %s" % ", ".join(x["near"]) if x["near"] else "") for x in r["learn"]] or ["  Nothing important is missing."]
    out += ["In your CV, but not on your list: " + ", ".join(x["name"] for x in r["add"])] if r["add"] else []
    out += ["On your list, but in no CV: " + ", ".join(x["name"] for x in r["show"])] if r["show"] else []
    for p in r["projects"][:1]:
        out += ["", "A project that covers %s: %s (about %d days)" % (", ".join(p["covers"]), p["title"], p["days"])] + ["  %d. %s" % (i, x) for i, x in enumerate(p["steps"], 1)]
    return "\n".join(out)


def for_model(r):
    """The same for a model that thinks of a project."""
    rows = ["- %s: asked for by %d of %d postings%s" % (x["name"], x["asked"], r["postings"], ", the student knows %s" % ", ".join(x["near"]) if x["near"] else "") for x in r["learn"]]
    return "What the postings that suit the student ask for, and the student does not show yet, the most useful first:\n" + "\n".join(rows) if rows else ""
