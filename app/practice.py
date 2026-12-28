"""Practice for assessments and interviews: what kind of test it is, a plan up to its date, and questions with your own answers.

Nothing here needs a model. The questions come from the posting, from your CV and from templates/questions.json. An
assistant can add questions for this one team, and say what would make an answer better.

What belongs to one application is in private/applications/<id>/practice.json: the kind of test, the steps that are done and
the answers about this company. What every interview asks is in private/practice.json, so you prepare it only once.
"""
import datetime as dt
import json
import re

from . import assistant, documents, fields, paths, places, resume, score
from .store import PRACTICE, StoreError
from .util import digest, is_date, norm, read_text, slug, small, today

TESTS, TALKS = "oa", "interview"  # the two stages with something to prepare for
PER_DAY = 150  # minutes a day that a plan asks for at most
RATES = {1: "not yet", 2: "okay", 3: "good"}
TECH = ("software", "ml", "data", "security", "hardware", "mechanical", "civil", "energy")
# What a text says about the kind of test, tried in this order.
SIGNS = [(k, re.compile(rx, re.I)) for k, rx in (
    ("portfolio", r"portfolio"),
    ("centre", r"assessment (?:cent(?:re|er)|day)|super ?day|group (?:exercise|task|discussion|interview)"),
    ("takehome", r"take[- ]?home|home ?work|work sample|assignment"),
    ("ai", r"\b(?:ai|ki)[- ](?:led |powered |based |driven )?(?:voice |video |phone )?(?:interview\w*|recruiter)|interview\w* (?:with|by) (?:an? |our )?(?:ai|ki)(?= (?:agent|assistant|avatar|bot|interviewer|recruiter|system)\b|[.,;:!?)]|\s*$)|"
           r"voice[- ]to[- ]voice|virtual interviewer|\bchakra\b"),
    ("video", r"hire ?vue|video[- ](?:interview|question|assessment)|(?:recorded|one[- ]way|asynchronous|on[- ]demand) (?:video|interview)|\bwillo\b|spark ?hire|vidcruiter"),
    ("game", r"pymetrics|arctic shores|game[- ]based|gamified|\bgames?\b"),
    ("numerical", r"numerical|verbal reasoning|aptitude|logical|reasoning test|\bshl\b|\bcut-?e\b|\baon\b|cubiks|korn ferry|talent ?q|watson glaser|psychometric|cognitive"),
    ("coding", r"hacker ?rank|code ?signal|codility|coder ?pad|coderbyte|leetcode|\bcoding\b|programming (?:test|task|challenge)|technical (?:test|assessment|challenge)"),
    ("style", r"situational|personality|work(?:ing)? ?styles?|behaviou?ral (?:test|assessment)|work simulation|questionnaire"),
    ("case", r"\bcase (?:interview|stud(?:y|ies)|round)\b"),
    ("group", r"\bprof(?:essor|\.)|principal investigator|research group|phd student|\blab\b"),
    ("talk", r"recruiter|phone|telephone|screening|first (?:call|conversation|interview|round)|intro(?:ductory)? call|\bhr\b|get to know"),
    ("technical", r"technical|live coding|coding interview|system design|white ?board|pair programming|on-?site|hiring manager|with the team|\b(?:with|by|meet)\b[^.!?]{0,30}\bengineers?\b(?! intern)"))]

NOBODY = re.compile(r"\bno (?:live |human |real )?(?:interviewer|recruiter)s?\b", re.I)  # says nothing about who asks the questions

_template = {}


def template():
    if not _template:
        _template.update(json.loads(read_text(paths.TEMPLATES / "questions.json")))
    return _template


def kinds():
    return {k["id"]: k for k in template()["kinds"]}


# ---------------------------------------------------------------- what is kept
def load(store, app_id=""):
    """The practice of an application, or without one what is the same for every interview."""
    got = store.read(str(store.app_dir(app_id).relative_to(store.root) / PRACTICE) if app_id else PRACTICE, {})
    return dict({"answers": {}, "skip": []}, **(got if isinstance(got, dict) else {}))


def _save(store, app_id, data):
    store.save_practice(app_id, data)


# ---------------------------------------------------------------- which kind of test it is
def field_of(a, profile):
    """The field of work of a position by its key, such as "ml", for the questions about it."""
    prefs = profile.get("search") or {}
    if not a:
        roles = prefs.get("roles") or {}
        return max((k for k in roles if k in fields.NAMES), key=lambda k: roles[k], default="")
    name = fields.kind_of(a.get("role"), prefs)
    return next((k for k, n in fields.NAMES.items() if n == name), "") or ("research" if a.get("kind") == "research" else "")


def named(texts, stage):
    """The kind of test that these texts name, the first one first, or "" when they do not say."""
    known = kinds()
    for text in texts:
        found = [k for k, rx in SIGNS if text and rx.search(NOBODY.sub(" ", text))]
        for k in sorted(found, key=lambda k: known[k]["stage"] != stage):
            if known[k]["stage"] == stage or k in ("ai", "video", "centre", "case", "portfolio", "takehome"):  # these come up in both stages
                return k
    return ""


def guess(a, field="", tasks=()):
    """The kind of test, from what stands in the next step, your tasks, the history and the notes. Without a word about it, what is usual in the field."""
    stage = a.get("status") if a.get("status") in (TESTS, TALKS) else TESTS
    said = named([a.get("next")] + [t.get("title") for t in tasks] + [x.get("t") for x in (a.get("log") or [])[:5]] + [a.get("notes")], stage)
    if said:
        return said
    if stage == TESTS:
        return "coding" if field in ("software", "ml", "data", "security", "hardware", "research") else "numerical"
    return "group" if a.get("kind") == "research" else {"consulting": "case", "design": "portfolio", "research": "group"}.get(field) or ("technical" if field in TECH else "talk")


# ---------------------------------------------------------------- the plan
def plan(kind, field="", done=None, due="", day=""):
    """(steps, steps for when there is time left). Every step that is open gets a day between now and the test; what was not done yesterday moves on by itself."""
    done, now = done or {}, dt.date.fromisoformat(day or today())
    left = (dt.date.fromisoformat(due) - now).days if is_date(due) else None
    steps = [dict(s, done=done.get(s["id"], "")) for s in kind["steps"] if not s.get("fields") or field in s["fields"]]
    body, last = [s for s in steps if not s.get("when")], [s for s in steps if s.get("when")]
    todo = sorted((s for s in body if s["done"] in ("", now.isoformat())), key=lambda s: not s["done"])  # what you did today counts for today, so the rest stays where it is
    if left is not None:  # with little time only what matters most
        room, chosen = max(45, PER_DAY * left), []
        for s in sorted(todo, key=lambda s: (not s["done"], s["weight"])):
            if s["done"] or s["min"] <= room:
                chosen.append(s["id"])
                room -= s["min"]
        extra = [s for s in todo if s["id"] not in chosen]
        todo = [s for s in todo if s["id"] in chosen]
    else:
        extra = [s for s in todo if s["weight"] > 2 and not s["done"]]
        todo = [s for s in todo if s["weight"] <= 2 or s["done"]]
    span = len(todo) if left is None else max(1, left - 1 if left > 2 else left)  # the last day before stays free for the last step
    for i, s in enumerate(todo):
        s["day"] = (now + dt.timedelta(days=i * span // len(todo))).isoformat()
    for s in last:
        s["day"] = "" if left is None or s["done"] else due if s["when"] == "day" else (dt.date.fromisoformat(due) - dt.timedelta(days=1 if left else 0)).isoformat()
    keep = [s for s in steps if s not in extra]
    return keep, extra


# ---------------------------------------------------------------- the questions
MARK = re.compile(r"^\s*[\u2022\u25cf\u25aa\u25e6\u2023\u2219\u00b7\u25b8\u25ba*\u2013\u2014-]\s*(?=\S)")


def _entries(rows):
    """[(title, [points])] in a section of a CV: a title is a line with dates, or the line above the first point."""
    out, last, before = [], -9, ""
    for i, x in enumerate(rows):
        after = rows[i + 1] if i + 1 < len(rows) else ""
        begins = re.match(r"\s*[A-Z0-9\u00c0-\u017f\"\u201c]", x)
        if MARK.match(x):
            if out:
                out[-1][1].append(MARK.sub("", x).strip())
        elif resume.spans(x) or (begins and MARK.match(after) and len(before) < 70 and len(x) < 110):
            title = resume._clean(re.split(r"\s+\|\s+|\t", x)[0])
            if title and out and last == i - 1 and not out[-1][1]:  # the company in one line and the role in the next
                out[-1][0] = "%s, %s" % (title, out[-1][0])
            elif title:
                out.append([title, []])
            last = i
        elif out and out[-1][1]:
            out[-1][1][-1] += " " + x.strip()  # a point that goes on in the next line
        before = x
    return [(t[:90], [p[:200] for p in points[:3]]) for t, points in out]


def _cvs(store, a):
    """The texts of your CVs, the one of this application first."""
    known = sorted(store.cvs(), key=lambda c: c["name"] != (a or {}).get("cv"))
    return [t for t in [x[2] for x in assistant.cvs_for(store, a, "interview")] if t] if a and a.get("cv") else [t for t in (assistant.cv_text(c["path"]) for c in known) if t]


def entries(texts, most=5):
    """The projects and jobs in your CVs."""
    out = {}
    for text in texts:
        parts = resume.sections([(x, 0) for x in text.split("\n") if x.strip()])
        for title, points in _entries(parts.get("projects") or []) + _entries(parts.get("experience") or []):
            out.setdefault(norm(title), (title, points))
    return list(out.values())[:most]


def _when(a, profile):
    free = profile.get("available") or {}
    out = "You are free from %s to %s. " % (documents._day(free["from"]), documents._day(free["to"])) if free.get("from") and free.get("to") else ""
    right = places.rights(profile, places.region_of(a, profile)).get("right") if a else ""
    return (out + ("If they ask whether you may work there: “%s”. " % right.rstrip(".") if right else "") + "Say what you can change and what you cannot.").strip()


def questions(store, a=None, profile=None, field=""):
    """Everything to practise, each with its group and a tip, and with your answer if there is one."""
    profile, t = profile or store.profile(), template()
    app_id, texts = (a or {}).get("id") or "", _cvs(store, a)
    shared, mine = load(store), load(store, app_id) if app_id else {"answers": {}, "skip": []}
    out = [dict(id=i, group="you", q=q, tip=tip) for i, q, tip in t["you"]]
    out += [dict(id="cv-" + digest(norm(title))[:8], group="cv", q=t["cv"][0].format(title=title), tip=t["cv"][1], lines=points) for title, points in entries(texts)]
    if a:
        out += [dict(id="company-" + i, group="company", q=q.format(company=a["company"]), tip=tip.format(when=_when(a, profile))) for i, q, tip in t["company"]]
        have, rows = score.mine(profile), [x.strip() for text in texts for x in text.split("\n") if x.strip()]
        needs, n = sorted(((names, w) for names, w in (a.get("fit") or {}).get("needs") or score.needs(store.posting(app_id), a["company"]) if w >= 1), key=lambda x: -x[1]), {"have": 0, "lack": 0}
        for names, _ in needs:
            known = [x for x in names if x in have]
            what = "have" if known else "lack"
            name = (known or names)[0]
            if n[what] >= (4 if known else 3) or any(x["id"] == "skill-" + slug(name) for x in out):
                continue
            n[what] += 1
            close = [x for x in sorted(have) if any(x in g and name in g for g in score.RELATED)]
            lines = list(dict.fromkeys(MARK.sub("", x) for x in rows if name in score.named(x)))[:2] if known else ["You know %s, which is close." % ", ".join(close[:3])] if close else []
            out.append(dict(id="skill-" + slug(name), group="skills", q=t[what][0].format(skill=name), tip=t[what][1], lines=[x[:200] for x in lines]))
    out += [dict(id="%s-%s" % (field, i), group="field", q=q, tip=tip) for i, q, tip in t["field"].get(field) or []]
    out += [dict(id=x["id"], group="own", q=x["q"], tip=x.get("tip") or "", by=x.get("by") or "") for x in mine.get("own") or [] + (shared.get("own") or [] if not a else [])]
    kept = []
    for x in out:
        data = shared if is_shared(x["id"]) or not a else mine
        if x["id"] not in (data.get("skip") or []):
            kept.append(dict(x, **{k: v for k, v in (data["answers"].get(x["id"]) or {}).items() if k in ("a", "rate", "n", "d", "say")}))
    return kept


def is_shared(question_id):
    """Whether a question is the same in every interview, so that its answer is kept for all of them."""
    return not question_id.startswith(("company-", "skill-", "own-"))


GROUPS = ("company", "you", "own", "skills", "cv", "field")


def order(items):
    """The questions in the order for practice: what you have not done today first, of these the ones that went badly, then the new ones, a few of every group in turn."""
    now, place, turn = today(), {}, {}
    for x in items:
        turn[x["id"]] = place[x["group"]] = place.get(x["group"], -1) + 1
    return [x["id"] for x in sorted(items, key=lambda x: (x.get("d") == now, {1: 0, 0: 1}.get(x.get("rate") or 0, x.get("rate")), turn[x["id"]], GROUPS.index(x["group"])))]


# ---------------------------------------------------------------- for the page and the command line
def _tasks(store, app_id):
    return [t for t in store.tasks().values() if t.get("app") == app_id and not t.get("done")]


def about(store, a, profile, tasks=None):
    """The kind of test of an application, its plan, and the link from the invitation."""
    mine, field = load(store, a["id"]), field_of(a, profile)
    kind = kinds().get(mine.get("kind")) or kinds()[guess(a, field, _tasks(store, a["id"]) if tasks is None else tasks)]
    steps, extra = plan(kind, field, mine.get("done"), a.get("due") or "")
    return {"kind": kind["id"], "name": kind["name"], "about": kind["about"], "chosen": bool(mine.get("kind")), "field": field, "steps": steps, "more": extra, "begun": bool(mine.get("done")), "link": mine.get("link") or ""}


def brief(store, a, profile, tasks=None):
    """What the lists show of a plan: how far it is and what is for today. None when there is nothing to prepare for."""
    if a.get("status") not in (TESTS, TALKS) or a.get("waits"):
        return None
    x, now = about(store, a, profile, tasks), today()
    todays = [{k: s[k] for k in ("id", "do", "min")} for s in x["steps"] if s.get("day") == now and not s["done"] and s.get("when") != "day"]
    return {"kind": x["kind"], "name": x["name"], "done": sum(bool(s["done"]) for s in x["steps"]), "all": len(x["steps"]), "today": todays if is_date(a.get("due")) or x["begun"] else []}


def view(store, app_id="", a=None):
    """Everything for the practice page of an application, or without one for what every interview asks."""
    profile = store.profile()
    a = a or (store.app(app_id) if app_id else None)
    out = about(store, a, profile) if a else {"field": field_of(None, profile)}
    items = questions(store, a, profile, out["field"])
    return dict(out, questions=items, order=order(items), ask=(load(store, a["id"]).get("ask") or [] if a else []) + template()["ask"],
                groups={"you": "About you", "company": "%s and this role" % a["company"] if a else "", "cv": "Your CV", "skills": "What the posting asks for", "field": fields.NAMES.get(out["field"], ""), "own": "Added"},
                kinds=[[k["id"], k["name"], k["stage"], k["about"]] for k in template()["kinds"]])


# ---------------------------------------------------------------- what you change
def begin(store, app_id, kind="", due=None, new=False, day="", link=None, length=""):
    """An invitation came, or you correct what it is and when. A new round begins its plan afresh.
    day is when the invitation came, link leads to the test or to the calendar, length is how long it takes."""
    with store.lock:
        a, mine = store.app(app_id), load(store, app_id)
        if kind and kind not in kinds():
            raise StoreError("This kind is not known: %s. Known are %s." % (kind, ", ".join(kinds())))
        if new or (kind and kind != mine.get("kind")):
            mine["done"] = {}
        if kind:
            mine["kind"] = kind
        if new or link is not None:
            mine["link"] = str(link or "") if re.match(r"https?://", str(link or "")) else ""
        _save(store, app_id, mine)
        changes = {"due": due} if due is not None else {}
        if new:
            known = kinds()[kind or about(store, a, store.profile())["kind"]]
            changes.update(status=known["stage"], waits="", next="%s, %s" % (known["name"], length) if length else "")
            return store.update_app(app_id, changes, log="Invited: %s%s" % (small(known["name"]), ", " + documents._day(due) if due else ""), day=day)
        return store.update_app(app_id, changes) if changes else a


def over(store, app_id, day="", weeks=2):
    """The test or the interview is done, now they have to answer. Reminds you to ask."""
    a, day = store.app(app_id), day if is_date(day) else today()
    x = about(store, a, store.profile())
    before = {k: a.get(k) or "" for k in ("due", "next", "waits")}
    after = store.update_app(app_id, {"waits": day, "due": "", "next": ""}, log="Done: %s" % small(x["name"]), day=day)
    store.close_follow_ups(app_id)  # one reminder is enough
    ask = max(today(), (dt.date.fromisoformat(day) + dt.timedelta(weeks=weeks)).isoformat())
    task = store.save_task({"title": "Ask %s whether there is news" % a["company"], "app": app_id, "due": ask, "kind": "follow-up"}) if weeks else None
    return {"app": after, "task": task, "before": before}


def step(store, app_id, step_id, done=True):
    with store.lock:
        mine = load(store, app_id)
        ticked = {k: v for k, v in (mine.get("done") or {}).items() if k != step_id}
        if done:
            ticked[step_id] = today()
        a = store.app(app_id)
        known = kinds()[about(store, a, store.profile())["kind"]]
        if step_id not in [s["id"] for s in known["steps"]]:
            raise StoreError("This plan has no step “%s”. It has %s." % (step_id, ", ".join(s["id"] for s in known["steps"])))
        _save(store, app_id, dict(mine, kind=known["id"], done=ticked))


def answer(store, app_id, question_id, text=None, rate=None, skip=None, say=None):
    """Keeps what you wrote, how it went, what an assistant says about it, or that a question is not for you."""
    where = "" if is_shared(question_id) or not app_id else app_id
    with store.lock:
        data = load(store, where)
        now = dict(data["answers"].get(question_id) or {})
        if text is not None:
            now["a"] = str(text).strip()[:6000]
        if say is not None:
            now["say"] = str(say).strip()[:2000]
        if rate is not None:
            if rate not in RATES:
                raise StoreError("How it went is 1 (not yet), 2 (okay) or 3 (good).")
            now.update(rate=rate, n=int(now.get("n") or 0) + 1, d=today())
        if skip is not None:
            data["skip"] = [x for x in data["skip"] if x != question_id] + ([question_id] if skip else [])
        data["answers"] = dict(data["answers"], **{question_id: now})
        if not now:
            del data["answers"][question_id]
        _save(store, where, data)
        return now


def add(store, app_id, pairs, by=""):
    """Adds questions of your own or of an assistant: how many were new. "Ask them: ..." is one that you ask."""
    with store.lock:
        data = load(store, app_id)
        known, n = {norm(x["q"]) for x in questions(store, store.app(app_id) if app_id else None)} | {norm(x) for x in data.get("ask") or []}, 0
        for x in pairs:
            q = re.sub(r"\s+", " ", x["q"]).strip()[:400]
            theirs = re.sub(r"^ask them:?\s*", "", q, flags=re.I)
            if len(theirs) < 6 or norm(theirs) in known:
                continue
            known.add(norm(theirs))
            n += 1
            if theirs != q:
                data["ask"] = (data.get("ask") or []) + [theirs]
            else:
                data["own"] = (data.get("own") or []) + [{"id": "own-" + digest(norm(q))[:8], "q": q, "tip": str(x.get("a") or "").strip()[:900], "by": by}]
        if n:
            _save(store, app_id, data)
        return n


def new_ones(n):
    return "One new question." if n == 1 else "%s new questions." % (n or "No")


def forget(store, app_id, question_id):
    """Takes a question out that was added. Your answer to it stays in the file until you add another one."""
    with store.lock:
        data = load(store, app_id)
        data["own"] = [x for x in data.get("own") or [] if x["id"] != question_id]
        _save(store, app_id, data)


# ---------------------------------------------------------------- for an assistant
def typed(items):
    """The questions that you answered in writing."""
    return [x for x in items if (x.get("a") or "").strip()]


def for_model(store, a, kind):
    """What a model has to know to add questions, or to say something about your answers."""
    v = view(store, a=a) if a else view(store)
    if kind == "feedback":
        mine = typed(v["questions"])
        return "The answers of the student:\n\n" + "\n\n".join("Q%d: %s\nA%d: %s" % (i, x["q"], i, x["a"]) for i, x in enumerate(mine, 1)) if mine else ""
    due = " on %s" % documents._day(a["due"]) if a.get("due") else ""
    return "What the student prepares for: %s%s. %s\n\nQuestions that are there already, so do not repeat them:\n%s" % (v["name"], due, v["about"], "\n".join("- " + x["q"] for x in v["questions"]))


def take_feedback(store, a, text):
    """Puts what an assistant says beside your answers: how many it found."""
    mine, n = typed((view(store, a=a) if a else view(store))["questions"]), 0
    for number, q, says in assistant._numbered(text):
        x = next((x for x in mine if norm(x["q"]) == norm(q)), None) or (mine[number - 1] if 0 < number <= len(mine) else None)
        if x:
            answer(store, (a or {}).get("id") or "", x["id"], say=says)
            n += 1
    return n


def texts(store):
    """Everything that you or an assistant wrote for practice, for the check before a commit."""
    all_ = [load(store)] + [load(store, i) for i in store.app_ids()]
    return [t for d in all_ for t in [y for x in d["answers"].values() for y in (x.get("a"), x.get("say"))] + [x.get("tip") for x in d.get("own") or []] if t]


def as_text(v, a=None):
    out, day = [], lambda s: "done" if s["done"] else s.get("day") or "no date"
    if a:
        out = ["%s: %s%s" % (a["company"], v["name"], ", " + a["due"] if a.get("due") else ", no date yet"), v["about"], "", "Plan"]
        out += ["  [%s] %-10s  %s (%s)" % ("x" if s["done"] else " ", day(s), s["do"], s["id"]) for s in v["steps"]] + ["  If there is time: %s (%s)" % (s["do"], s["id"]) for s in v["more"]] + [""]
    for g, name in v["groups"].items():
        rows = [x for x in v["questions"] if x["group"] == g]
        out += [name] + ["  - %s%s" % (x["q"], "  [%s]" % RATES[x["rate"]] if x.get("rate") else "") for x in rows] if rows else []
    return "\n".join(out + ["To ask them"] + ["  - " + x for x in v["ask"]])
