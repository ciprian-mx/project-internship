"""The search: collect postings, keep the ones that suit you, open the best ones to see whether you can apply.

What "suits you" comes from private/profile.json (studies, free months, places, kinds of work and of position).
Results go to private/matches.json; postings that are not open to you are kept there too, with
the reason, so that you can check the decision and so that they are not opened again.
"""
import datetime as dt
import json
import queue
import re
import threading
import time
from urllib.parse import urlsplit

from . import boards, fields, fit, paths, places, postings, score, sources
from .net import readable, why
from .store import StoreError, known_role, role_key
from .util import Crew, fold, norm, now, posting_id, read_text, today, write_json

WEIGHT = {0: None, 1: 6, 2: 14, 3: 22}  # how much a place or a kind of work counts, by the importance you gave it
RULES = 3  # goes up when the rules in fit.py, score.py or places.py change: saved postings are then judged again

GRADUATE = re.compile(r"\bphd\b|ph\.d|doctoral|postdoc", re.I)
MASTERS = re.compile(r"master'?s? student|graduate student|\bmsc\b|\bmaster\b(?! data)|thesis|abschlussarbeit|afstudeer|fin d.?[ée]tudes|final year|\bhbo\b", re.I)
WELL_KNOWN = re.compile(r"google|deepmind|\bmeta\b|apple|microsoft|amazon|nvidia|openai|anthropic|jane street|citadel|hudson river|jump trading|optiver|\bimc\b|de shaw|"
                        r"d\. e\. shaw|two sigma|stripe|databricks|palantir|bloomberg|\buber\b|airbnb|snowflake|cohere|mistral|hugging ?face|spotify|booking|adyen|revolut|"
                        r"\bwise\b|datadog|cloudflare|mongodb|figma|scale ai|helsing|wayve|synthesia|elevenlabs", re.I)
# Backed by YC or a16z once, but long since listed or bought, so not shown as startups.
GROWN_UP = {"facebook", "meta", "twitter", "airbnb", "lyft", "pinterest", "roblox", "robinhood", "coinbase", "doordash", "instacart", "okta", "twilio", "box", "zynga",
            "groupon", "reddit", "samsara", "amplitude", "asana", "dropbox", "gitlab", "github", "skype", "slack", "instagram", "opendoor", "digitalocean", "pagerduty",
            "navan", "waymo"}


def load_companies(store=None, profile=None):
    """config/companies.json, plus the boards that this computer discovered and those that you follow.

    The companies under "local" hire mostly in one country, so a search reads them only when the profile wants it.
    Some of their lists name no place: "homes" says where such a job is."""
    c = json.loads(read_text(paths.CONFIG / "companies.json", "{}"))
    found = {p: dict((c.get("boards") or {}).get(p) or {}) for p in boards.PLATFORMS}
    followed, homes, wants = [], {}, sources.Context(profile).wants_place if profile else lambda country: True
    for country, more in (c.get("local") or {}).items():
        for p, b in more.items() if wants(country) else ():
            for slug, name in b.items():
                found[p][slug], home = name if isinstance(name, list) else (name, "")
                if home:
                    homes[(p, slug)] = home
    if store:
        own = store.read("boards.json", {})
        for p, more in (own.get("boards") or {}).items():
            found.setdefault(p, {}).update(more)
        followed = [x for x in own.get("followed") or [] if x.get("platform") in boards.PLATFORMS and x.get("slug")]
        for x in followed:
            found[x["platform"]][x["slug"]] = x.get("name") or ""
    c["boards"], c["followed"], c["homes"] = found, followed, homes
    return c


def company_at(store, url):
    """The company behind a link to a job board, or ""."""
    found, known = boards.traces(url), load_companies(store)["boards"]
    if not found:
        host = urlsplit(url or "").netloc.lower()
        return next((name for p in ("sitemap", "phenom", "eightfold", "oracle") for slug, name in known[p].items() if host and host in slug.split("/")), "")
    platform, slug = found[0]
    bare = re.split(r"[/.]", slug.split(":")[-1])[0] if platform not in ("oracle", "eightfold") else re.sub(r"^CX(_\d+)?$", "", slug.split("/")[-1].split(".")[0])
    return known.get(platform, {}).get(slug) or re.sub(r"[-_]+", " ", bare).strip().title()


def follow(store, url, name=""):
    """Adds a company's careers page to every search. Returns the entry and how many of its postings are for you."""
    prefs = store.profile().get("search") or {}
    try:
        hit = boards.find(url, name.strip()[:60], fields.positions(prefs))
    except boards.NotFound as e:
        raise StoreError(str(e))
    except Exception as e:
        raise StoreError("This page could not be opened: %s. Check the link." % why(e))
    posts = hit.pop("postings")
    with store.lock:
        own = store.read("boards.json", {})
        rest = [x for x in own.get("followed") or [] if (x.get("platform"), x.get("slug")) != (hit["platform"], hit["slug"])]
        entry = dict(hit, added=today())
        own["followed"] = rest + [entry]
        write_json(store.path("boards.json"), own)
    return dict(entry, total=len(posts), suitable=sum(suits(p, store.profile()) for p in posts))


def unfollow(store, platform, slug):
    with store.lock:
        own = store.read("boards.json", {})
        own["followed"] = [x for x in own.get("followed") or [] if (x.get("platform"), x.get("slug")) != (platform, slug)]
        write_json(store.path("boards.json"), own)
        return own["followed"]


class Startups:
    """Recognises companies backed by Y Combinator or a16z by name."""

    def __init__(self, companies, cache):
        self.unclear = set(companies.get("unclear_names") or [])
        self.a16z = {norm(x) for x in companies.get("a16z") or []} - self.unclear
        self.cache, self.work = cache, None
        try:
            known = json.loads(read_text(cache, "{}"))
        except ValueError:
            known = {}
        self.yc, self.fresh = known.get("names") or {}, known.get("made", "") >= (dt.date.today() - dt.timedelta(days=7)).isoformat()

    def refresh(self):
        """Reads the long list of names once a week. It is large, so this runs in the background and nothing waits for it."""
        if not self.fresh and not self.work:
            self.work = threading.Thread(target=self._read, daemon=True)
            self.work.start()

    def _read(self):
        names, size = {}, {}
        try:
            for c in json.loads(sources.fetch(sources.YC_ALL, 90)):
                k, team = norm(c.get("name")), c.get("team_size") or 0
                # Very small teams often share a name with an established firm, so they are left out.
                if k and c.get("status") in ("Active", "Public", "Acquired") and team >= 15 and team > size.get(k, -1):
                    names[k], size[k] = c.get("batch") or "", team
            write_json(self.cache, {"made": today(), "names": names})
            self.yc, self.fresh = names, True
        except Exception:
            pass  # last week's list still serves; without one the search says so

    def label_again(self, matches, wait=60):
        """{id: changes} for the postings that were found before the list was there."""
        if self.work:
            self.work.join(wait)
        out = {}
        for k, m in matches.items():
            tag, startup = self.tag(m["company"])
            if tag and tag != m.get("tag"):
                out[k] = dict({"tag": tag}, **({"kind": "startup"} if startup and m.get("kind") == "job" else {}))
        return out

    def tag(self, company, hacker_news=False):
        k, tags = norm(company), []
        if k in self.yc and k not in self.unclear:
            batch = re.sub(r"^(Winter|Summer|Spring|Fall) \d\d(\d\d)$", lambda m: m.group(1)[0] + m.group(2), self.yc[k])
            tags.append(("YC " + batch).strip())
        if k in self.a16z:
            tags.append("a16z")
        startup = (bool(tags) and k not in GROWN_UP and not (" " not in k and len(k) <= 4)) or hacker_news
        return ", ".join(tags), startup


def suits(p, profile):
    """Quick decision from the title and the source's own labels, before anything is opened."""
    prefs, level = profile.get("search") or {}, (profile.get("studies") or {}).get("level") or "bachelor"
    t, kinds = p["title"], fields.positions(prefs)
    if not t or not p["url"].startswith("https://") or fields.ruled_out(t, prefs, p["dept"]):
        return False
    if level != "phd" and GRADUATE.search(t) and not re.search(r"bachelor|undergrad|master", t, re.I):
        return False
    if level == "bachelor" and MASTERS.search(t) and not ("thesis" in kinds and re.search(r"bachelor|thesis(?!.{0,12}master)|abschlussarbeit|afstudeer|degree project", t, re.I) and not re.search(r"master", t, re.I)):
        return False
    low, company = fold(t), fold(p["company"])
    if any(fold(w) in low for w in prefs.get("skip_words") or [] if w.strip()) or any(fold(w) == company for w in prefs.get("skip_companies") or [] if w.strip()):
        return False
    if not fields.term_fits(t, p["terms"], prefs):
        return False
    if p["degrees"] and not any({"bachelor": "Bachelor", "master": "Master", "phd": "PhD"}[level] in d for d in p["degrees"]):
        return False
    if p["sponsorship"] == "U.S. Citizenship is Required" and not places.rights(profile, "US")["ok"]:
        return False
    if p["source"] in sources.LISTS and "internship" in kinds and not fields.position_of(t) - {"internship", "graduate"}:
        return bool(re.search(r"intern|stagiu|praktik|stage\b|summer|trainee", t, re.I))
    return fields.position_fits(t, prefs, p["intern"])


def rate(p, profile, now_date):
    """What to open first: (1-99, reasons), or (None, []) when the kind of work or the place is not wanted.

    The score that the app shows is made later in score.py, when the posting has been read."""
    prefs = profile.get("search") or {}
    wanted, wish = fields.kinds(p["title"], prefs, p["hn"], p["dept"]), prefs.get("regions") or {}
    if not wanted and not fields.kind_of(p["dept"]) and fields.is_programme(p["title"], " ".join([p["company"]] + p["locations"])):  # its text decides, see judge()
        wanted, p["general"] = [(1, "a programme, its text names the kinds of work")], True
    place = WEIGHT[fields.level(wish.get(p["region"], 0))] if wish else WEIGHT[2]
    if not wanted or place is None:
        return None, []
    s, why = 34 + WEIGHT[wanted[0][0]] + place, [wanted[0][1]]
    if WELL_KNOWN.search(p["company"]):
        s += 6
    if p["startup"]:
        s += 4
    if p.get("followed"):
        s += 10
        why.append("a company that you follow")
    if p["sponsorship"] == "Does Not Offer Sponsorship" and places.rights(profile, p["country"] or p["region"])["ok"] is False:
        s -= 15
        why.append("listed as not sponsoring visas")
    if p["posted"]:
        try:
            age = max(0, (now_date - dt.date.fromisoformat(p["posted"])).days)
        except ValueError:
            age = 60
        s += 6 if age <= 14 else 3 if age <= 45 else -6 if age > 120 else 0
    return max(1, min(99, s)), why


def locate(locations, title, profile):
    """(the entry of your list of places that decides, the country) for a posting's locations."""
    wish, may = (profile.get("search") or {}).get("regions") or {}, places.may_work(profile)
    if not any(places.country_of(x) or places.is_remote(x) for x in locations) and places.country_of(title):
        locations = [title]  # "Software Engineer Intern - London" on a board that says "Hybrid"
    region = places.best_region(locations, wish, may)
    named = [(x, places.country_of(x)) for x in locations]
    country = next((c for x, c in named if c and places.decide(x, wish, may) == region), "") or next((c for _, c in named if c), "")
    return region, country


class Clock:
    """The time the search may take. Pressing Stop in the app ends it early."""

    def __init__(self, budget=None, stop=None):
        self.began, self.budget, self.stop = time.time(), budget, stop

    def stopped(self):
        return bool(self.stop and self.stop.is_set())

    def over(self, share=1.0):
        return self.stopped() or bool(self.budget and time.time() > self.began + self.budget * share)

    def left(self, most):
        """Seconds that something may still wait, at most this many."""
        return 0 if self.stopped() else most if not self.budget else max(0, min(most, self.began + self.budget - time.time()))


SOON = 15  # seconds after which the first search no longer waits for the slowest lists


def gather(profile, store, emit, clock, companies, early=None, then=None):
    """Every posting from every source that is switched on, and what was read and what was not.

    Returns (postings, names of the sources read, those not reached, {source: {"read", "problem"}}).
    early(postings) is called once, with what the lists gave so far, and then() when all of them are read. The many
    boards of the companies come after that."""
    prefs = profile.get("search") or {}
    positions, found, used, missed, health = fields.positions(prefs), [], [], [], {}
    lists, on = sources.loaders(profile), {x["id"] for x in sources.catalog(profile) if x["on"]}
    emit("Reading internship lists", 0, len(lists))
    began = time.monotonic()

    def show():
        """The first postings, although some lists are still loading."""
        nonlocal early
        if early and found and len(health) < len(lists) and time.monotonic() - began >= SOON:
            first, early = early, None
            first(list(found))

    for (key, name, _), posts, error in Crew(lambda x: x[2](), lists, 6, lambda: clock.over(0.3), idle=show):
        problem = why(error) if error else ""
        health[key] = {"read": len(posts or []), "problem": problem}
        if error:
            missed.append("%s (%s)" % (name, problem))
        else:
            found += posts
            used.append(name)
        emit("Reading internship lists", len(health), len(lists), name)
        show()
    missed += [name for key, name, _ in lists if key not in health]
    if early:
        early(list(found))
    if then:
        then()
    if sources.BOARDS in on:
        mine = {(x["platform"], x["slug"]) for x in companies["followed"]}
        # When time is short, the boards that were not read for the longest time come first, after those you follow.
        log = json.loads(read_text(store.path(".cache", "boards.json"), "{}"))
        total = sum(len(b) for b in companies["boards"].values())
        emit("Reading company job boards", 0, total)
        posts, read, left, failed = sources.read_boards(companies["boards"], lambda done, n: emit("Reading company job boards", done, n), lambda: clock.over(0.45),
                                                        wanted=lambda p: fields.position_fits(p["title"], prefs, p["intern"]), positions=positions, homes=companies.get("homes"),
                                                        order=lambda p, slug: "" if (p, slug) in mine else log.get("%s:%s" % (p, slug), "0"))
        names = {(x["platform"], x["name"]) for x in companies["followed"]}
        for p in posts:
            p["followed"] = (next((k for k, v in boards.NAMES.items() if v == p["source"]), ""), p["company"]) in names
        found += posts
        used += ["%s (%d boards)" % (boards.NAMES.get(k, k), n) for k, n in sorted(read.items())]
        waiting = {(p, slug) for p, slug, _ in left}
        log.update({"%s:%s" % (p, slug): now() for p, b in companies["boards"].items() for slug in b if (p, slug) not in waiting})
        write_json(store.path(".cache", "boards.json"), log)
        n = sum(read.values())
        if total and n < 0.5 * total:
            missed.append("%d of %d job boards" % (total - n, total))
        health[sources.BOARDS] = {"read": len(posts), "boards": n, "left": len(left), "problem": "", "failed": [[p, slug, problem] for (p, slug, _), problem in failed if (p, slug) in mine]}
    return found, used, missed, health


def yours(store):
    """(applications, ids of all postings you have or had), whatever link they came in with."""
    apps, matches = [], store.matches()
    for app_id in store.app_ids():
        try:
            apps.append(store.app(app_id))
        except Exception:
            continue
    return apps, set(matches) | set(store.seen()) | {posting_id(x["url"]) for x in apps + list(matches.values()) if x.get("url")}


def twin(key):
    """A company is often called a little differently on a job site, "Acme Romania" for "Acme", so only its first word counts there."""
    return key[0].split(" ")[0], key[1]


def shortlist(posts, profile, startups, store):
    """New candidates, best first, without the ones you already have."""
    prefs, date = profile.get("search") or {}, dt.date.today()
    matches, seen, (apps, have) = store.matches(), store.seen(), yours(store)
    known_roles = {role_key(a.get("company"), a.get("role"))[:2] for a in apps}
    known = {role_key(m.get("company"), m.get("title"), m.get("region") or "") for m in matches.values()} | {known_role(v) for v in seen.values()}
    best, twins = {}, {twin(k) for k in known | known_roles}
    for p in sorted(posts, key=lambda p: p["source"] in sources.REPEATS):  # a company's own page counts before a job site that repeats it
        if not suits(p, profile):
            continue
        p["region"], p["country"] = locate(p["locations"], p["title"], profile)
        p["tag"], p["startup"] = startups.tag(p["company"], p["hn"])
        rank, why = rate(p, profile, date)
        if rank is None or rank < int(prefs.get("min_score") or 50):
            continue
        mid, key = posting_id(p["url"]), role_key(p["company"], p["title"], p["region"])
        if mid in have or key in known or key[:2] in known_roles or (p["source"] in sources.REPEATS and twin(key) in twins):
            continue
        twins.add(twin(key))
        if key not in best or rank > best[key]["score"]:
            extra = len(p["locations"]) - 3
            best[key] = dict(p, id=mid, score=rank, why=why, location="; ".join(p["locations"][:3]) + (" +%d more" % extra if extra > 0 else ""))
    return sorted(best.values(), key=lambda p: -p["score"])


# ---------------------------------------------------------------- opening postings
# Why a posting could not be read, in words, and the hours until the app tries again.
UNREAD = {"busy": ("The job site wants fewer requests at the moment. The app tries again by itself.", 0.2),
          "limited": ("This site keeps refusing the app. Open the posting and paste its text here, or leave it for your assistant.", 12),
          "silent": ("The site did not answer. The app tries again later.", 3),
          "refused": ("This site does not let programs read its postings. Open it, copy its text and paste it here.", 24 * 14),
          "unclear": ("The app could not make sense of this page. Open it, copy its text and paste it here.", 24 * 7)}


def later(hours):
    return (dt.datetime.now() + dt.timedelta(hours=hours)).replace(microsecond=0).isoformat()


def not_read(kind, before):
    """The note on a posting that could not be read. A site that refuses or stays silent is asked less and less often."""
    tries = int(before.get("tries") or 0) + 1
    if kind == "busy" and tries >= 3:
        kind = "limited"
    why, hours = UNREAD.get(kind, UNREAD["unclear"])
    return {"verdict": "unread", "why": [why], "facts": {}, "quote": "", "checked": today(), "kind": kind, "tries": tries,
            "again": later(hours if kind != "silent" or tries < 3 else 72)}


def judge(text, profile, m):
    """What the text of a posting says about it. Some came in although their list said too little, and only now it shows whether they are for you:
    "rough" ones have their real place from their page, and "general" ones are programmes whose title names no kind of work."""
    f, prefs = score.read(text, profile, places.where(m), m.get("title") or m.get("role") or "", m.get("company") or ""), profile.get("search") or {}
    wish, no = prefs.get("regions") or {}, ""
    if "rough" in m and wish and not fields.level(wish.get(m.get("region"), 0)):
        no = "It is in %s, which is not on your list" % (places.label(m.get("country") or "") or "another place")
    elif m.get("general") and not fields.kinds_in(text, prefs):
        no = "Its text names none of the kinds of work on your list"
    return dict(f, verdict="closed", why=[no], quote="") if no else f


# "Location" with the place behind a colon or on the next line.
SPOT = re.compile(r"(?im)^\W*(?:job |work |office )?(?:locations?|offices?|city|standort|lieu|loca[t\u021b\u0163]i[ae]|ora[s\u0219\u015f])[ \t]*(?::|\n)\s*(\S.{1,60})$")


def spot_in(text):
    """The place that a page gives in a line of its own, when the app knows it."""
    return next((m.group(1).strip() for m in SPOT.finditer(text or "") if places.city(m.group(1), start=True)[0] or places.country_of(m.group(1))), "")


def examine(item, profile, keep=None):
    """Opens one posting. Returns (state, fields to store). keep(text, title) can store its text."""
    region, title, company, more = places.where(item), item.get("title") or item.get("role") or "", item.get("company") or "", {}
    try:
        d = {"text": item.get("text") or "", "deadline": ""}
        if len(d["text"]) < 200:
            d = postings.read(item["url"], item.get("board"), company)
    except postings.Unreadable as e:
        if e.kind == "gone":
            return "gone", {"fit": {"verdict": "closed", "why": ["The posting is no longer online"], "facts": {}, "quote": "", "checked": today()}}
        f = fit.judge("", profile, region, title)
        if f["verdict"] == "closed":
            return "closed", {"fit": f}  # the title alone says it, for example "6 months" or "PhD"
        # "blocked" is about this network, not about the posting: no note, so that another computer still tries.
        return "unread", {} if e.kind == "blocked" else {"fit": not_read(e.kind, item.get("fit") or {})}
    if keep:
        keep(d["text"], d.get("title") or "")
    if "title" in item and d.get("posted") and not item.get("posted"):
        more["posted"] = d["posted"]
    if item.get("rough"):  # so far the title and the place come from an address, and the page says them better
        title, spots = d.get("title") or title, places.split(d.get("location") or spot_in(d["text"])) or places.split(item.get("location") or "")
        here, country = locate(spots, title, profile)
        more.update(title=title, location="; ".join(spots[:3]), region=here, country=country, rough=False)
    if item.get("general"):
        more["dept"] = ", ".join(name for _, name in fields.kinds_in(d["text"], profile.get("search") or {})[:3])
    f = judge(d["text"], profile, dict(item, **more))
    if d.get("deadline") and "Deadline" not in f["facts"] and not d.get("generated"):
        f["facts"]["Deadline"] = d["deadline"]
    more["fit"] = f
    if d.get("url") and d["url"].startswith("https://") and d["url"] != item["url"]:
        more["url"] = d["url"]
    return f["verdict"], more


def take_text(store, match_id, text):
    """A posting that the app could not read: you or your assistant opened it and give its text."""
    m = store.matches().get(match_id)
    if not m:
        raise StoreError("That posting is no longer in the list.")
    if len(text.strip()) < 80:
        raise StoreError("Paste the whole text of the posting.")
    f = dict(judge(text, store.profile(), m), pasted=True)
    store.save_match_text(match_id, text)
    state = "closed" if f["verdict"] == "closed" else "new"
    return store.update_matches({match_id: dict({"fit": f}, **({"state": state} if m.get("state") in ("new", "closed", "gone") else {}))})[match_id]


def _own_link(url):
    """Amazon sends programs on to a page for its staff, and an earlier version kept that address."""
    m = re.match(r"^https://atoz\.amazon/.*?/jobs?/(\d+)", url or "")
    return "https://www.amazon.jobs/en/jobs/" + m.group(1) if m else ""


def refresh(store, profile, everything=False):
    """Judges the postings again whose text is on this computer, for example after a change in your profile or settings."""
    changes = {}
    for k, m in store.matches().items():
        f = m.get("fit") or {}
        if _own_link(m.get("url")):
            changes[k] = {"url": _own_link(m["url"])}
        if everything and m.get("location") and m.get("state") in ("new", "closed") and m.get("kind") != "research":
            region, country = locate(places.split(m["location"]), m.get("title") or "", profile)
            if (region, country) != (m.get("region"), m.get("country") or ""):
                changes.setdefault(k, {}).update(region=region, country=country)
                m = dict(m, region=region, country=country)
        if m.get("state") not in ("new", "closed") or m.get("kind") == "research" or f.get("mine") or not (everything or "needs" not in f):
            continue
        text = store.match_text(k)
        if text and not readable(text):  # an earlier version took a compressed page for text
            store.save_match_text(k, "")
            changes.setdefault(k, {}).update(fit={}, state="new")
        elif text:
            new = judge(text, profile, m)
            new["facts"] = dict({x: v for x, v in (f.get("facts") or {}).items() if x == "Deadline"}, **new["facts"])
            new.update({x: f[x] for x in ("checked", "pasted") if x in f})
            if new != f:
                changes.setdefault(k, {}).update(fit=new, state="closed" if new["verdict"] == "closed" else "new")
    if changes:
        store.update_matches(changes, while_in=("new", "closed"))
    for app_id in store.app_ids():
        try:
            a = store.app(app_id)
            if _own_link(a.get("url")):
                store.update_app(app_id, {"url": _own_link(a["url"])}, quiet=True)
            f, text = a.get("fit") or {}, store.posting(app_id)
            if text and not readable(text):
                store.trash_file(store.app_dir(app_id), "posting.txt")
                store.update_app(app_id, {} if f.get("mine") else {"fit": {}}, quiet=True)
            elif text and "needs" not in f:
                new = score.read(text, profile, places.where(a), a.get("role") or "", a["company"])
                store.update_app(app_id, {"fit": dict(new, **f)}, quiet=True)  # a verdict that is there stays: it may be yours or your assistant's
        except StoreError:  # it was removed in the meantime
            continue
    return len(changes)


def as_match(p, state, more):
    return dict({"company": p["company"], "title": p["title"], "location": p["location"], "url": p["url"], "posted": p["posted"], "source": p["source"],
                 "region": p["region"], "country": p.get("country") or "", "dept": p.get("dept") or "", "score": p["score"], "why": p["why"], "kind": "startup" if p["startup"] else "job",
                 "tag": p["tag"], "state": state, "found": today()}, **dict({"deadline": p["until"]} if p.get("until") else {}, **dict({k: True for k in ("rough", "general") if p.get(k)}, **more)))


# How often a place gets its turn: the best places have three turns for each one of a good place.
TURNS = {3: 3, 2: 1, 1: 0.5, 0: 0.1}


def in_turns(ranked, wish):
    """The best first, but every place on your list gets its turn. Otherwise hundreds of postings from the best place use up the search before a good place is looked at."""
    seen, order = {}, []
    for p in ranked:
        seen[p["region"]] = seen.get(p["region"], 0) + 1
        order.append((seen[p["region"]] / TURNS[fields.level(wish.get(p["region"], 0))], len(order), p))
    return [p for _, _, p in sorted(order, key=lambda x: x[:2])] if wish else list(ranked)


def pick(store, ranked, profile, emit, clock, open_limit=170, workers=8, want=0, seconds=0):
    """Opens postings, the best first and every place in turn, until enough of them are open to you, and stores them as it goes. Returns {id: match}."""
    prefs, began = profile.get("search") or {}, time.time()
    wish = prefs.get("regions") or {}
    importance = lambda region: fields.level(wish.get(region, 0)) if wish else 3
    want, want_startups = want or int(prefs.get("new_per_day") or 40), int(prefs.get("startups_per_day") or 15)
    # No place may fill the whole day, unless it is the only one on the list.
    share = {3: 0.6, 2: 0.35, 1: 0.25, 0: 0} if sum(1 for v in wish.values() if fields.level(v)) > 1 else {3: 1, 2: 1, 1: 1, 0: 0}
    room = lambda region: max(2, int(want * share[importance(region)]))
    per_company, per_region, taken, startups, low_startups, opened, out = {}, {}, 0, 0, 0, 0, {}
    have, twice = yours(store)[1], {}
    ranked = in_turns(ranked, wish)
    # A few startups first, so that big companies do not fill the whole day.
    queue = [p for p in ranked if p["startup"]][:want_startups * 3]
    chosen = {p["id"] for p in queue}
    queue += [p for p in ranked if p["id"] not in chosen]
    emit("Opening postings to check that you can apply", 0, open_limit)
    late, i = lambda: clock.over(0.85) or bool(seconds and time.time() > began + seconds), 0
    while i < len(queue) and taken < want and opened < open_limit and not late():
        batch = []
        while i < len(queue) and len(batch) < workers * 2:
            p = queue[i]
            i += 1
            c, r, level = norm(p["company"]), p["region"], importance(p["region"])
            if per_company.get(c, 0) >= 3 or per_region.get(r, 0) >= room(r):
                continue
            if p["startup"] and p["id"] in chosen and (startups >= want_startups or (level == 1 and low_startups >= max(3, want_startups // 3))):
                continue
            batch.append(p)
            per_company[c] = per_company.get(c, 0) + 1
        crew = Crew(lambda n: examine(batch[n], profile, lambda text, title: store.save_match_text(batch[n]["id"], text)), range(len(batch)), workers, late)
        ready, saved, total = {}, time.time(), min(open_limit, opened + len(batch) + len(queue) - i)
        for n, result, error in crew:
            p, (state, found) = batch[n], result or ("unread", {"fit": not_read("unclear", {})})  # one odd page must not stop the others
            opened += 1
            emit("Opening postings to check that you can apply", opened, total)
            if ready and time.time() > saved + 2:  # so that you can look at the first ones while the rest is read
                store.add_matches(ready)
                ready, saved = {}, time.time()
            c, r = norm(p["company"]), p["region"]
            at = posting_id(found.get("url") or p["url"])
            if at != p["id"] and at in have:  # its link only led on to a posting that you already have
                twice[p["id"]] = p
                per_company[c] -= 1
                continue
            have.add(at)
            if state in ("closed", "gone"):
                ready[p["id"]] = out[p["id"]] = as_match(p, "closed" if state == "closed" else "gone", found)
                per_company[c] -= 1
                continue
            if taken >= want or per_region.get(r, 0) >= room(r):
                continue
            ready[p["id"]] = out[p["id"]] = as_match(p, "new", found)
            taken += 1
            per_region[r] = per_region.get(r, 0) + 1
            if p["startup"]:
                startups += 1
                low_startups += importance(r) == 1
        if ready:
            store.add_matches(ready)
    store.remember(twice)
    return out


def to_open(store, again=False):
    """[(kind, id, item)]: the postings in your list that should be opened now, the most promising first.

    Those are the ones that were never read, the ones whose site is due for another try, and the ones
    last seen ten days ago. again=True does not wait for the next try."""
    old, moment, out = (dt.date.today() - dt.timedelta(days=10)).isoformat(), now(), []

    def due(x, has_text=True):
        f = x.get("fit") or {}
        if (f.get("again") or "") > moment and not (again and f.get("verdict") == "unread"):
            return False
        return not f or f.get("verdict") == "unread" or "needs" not in f or not has_text or f.get("checked", "") < old

    for k, m in store.matches().items():
        if m.get("state") == "new" and m.get("url") and m.get("kind") != "research" and due(m):
            out.append(("match", k, m))
    for app_id in store.app_ids():
        try:
            a = store.app(app_id)
        except StoreError:
            continue
        if a.get("status") == "wish" and a.get("url") and a.get("role") and a.get("kind") != "research" and due(a, bool(store.posting(app_id))):
            out.append(("app", app_id, a))
    never = lambda x: (x.get("fit") or {}).get("verdict") in (None, "unread")
    return sorted(out, key=lambda w: (w[0] == "match", not never(w[2]), -(w[2].get("score") or 0)))


def recheck(store, profile, emit, clock, again=False, limit=800, workers=8):
    """Opens the postings that to_open() names. Each site has its own queue, so a slow one does not hold up the others."""
    if store.state().get("rules") != RULES:
        refresh(store, profile, True)
        store.set_state(rules=RULES)
    else:
        refresh(store, profile)
    work, counts, queues, results = to_open(store, again)[:limit], {"checked": 0, "closed": 0, "gone": 0, "unread": 0}, {}, queue.Queue()
    if not work:
        return counts
    for w in work:
        queues.setdefault(postings.site(w[2]["url"]), []).append(w)

    def read_site(items):
        for kind, key, x in items:
            if clock.over():
                return
            keep = (lambda text, title: store.save_posting(key, text, x["url"], title)) if kind == "app" else (lambda text, title: store.save_match_text(key, text))
            try:
                results.put((kind, key, x) + examine(x, profile, keep))
            except Exception:  # one odd page must not stop the others
                results.put((kind, key, x, "unread", {"fit": not_read("unclear", x.get("fit") or {})}))

    label, changes, held, silent, saved = "Reading postings", {}, [], set(), time.time()

    def store_result(kind, key, found, state):
        if kind == "match":
            changes[key] = dict(found, **({"state": state} if state in ("closed", "gone") else {}))
        else:
            store.update_app(key, found, quiet=True)

    emit(label, 0, len(work))
    crew = Crew(read_site, sorted(queues.values(), key=len, reverse=True), workers, clock.over)
    while True:
        try:
            kind, key, x, state, found = results.get(timeout=0.1)
        except queue.Empty:
            if crew.finished() and results.empty():
                break
        else:
            counts["checked"] += 1
            counts[state] = counts.get(state, 0) + 1
            before, kept_silent = x.get("fit") or {}, state == "unread" and found and found["fit"].get("kind") == "silent"
            if kept_silent:
                silent.add(postings.site(x["url"]))
            if state == "unread" and before.get("verdict") not in (None, "unread"):
                # Keep the earlier reading when the site did not answer this time.
                found = {"fit": dict(before, again=found["fit"]["again"], tries=found["fit"]["tries"])} if found else {}
            elif before.get("mine") and state != "gone":
                found, state = {"fit": dict(found.get("fit") or {}, verdict=before["verdict"], why=before.get("why") or [], mine=True)}, "new"
            if kind == "app" and found and before.get("verdict") not in (None, "unread") and state not in ("gone", "unread"):  # you are preparing it, so the earlier verdict stays
                found["fit"] = dict(found["fit"], **{k: before[k] for k in ("verdict", "why", "quote", "asks", "visa") if k in before})
            if kept_silent:
                held.append((kind, key, found, state))
            elif found:
                store_result(kind, key, found, state)
            emit(label, counts["checked"], len(work))
        if changes and time.time() > saved + 4:
            store.update_matches(changes, while_in=("new",))
            changes, saved = {}, time.time()
    if len(silent) < 3 or counts["checked"] > counts["unread"]:  # when no site answers at all, this computer is offline: say nothing about the postings
        for x in held:
            store_result(*x)
    if changes:
        store.update_matches(changes, while_in=("new",))
    return counts


def run(store, emit=None, budget=None, check_only=False, stop=None, again=False):
    """The whole search. budget is a time limit in seconds; what does not fit is done next time.

    check_only opens postings that are already in the list, again also those whose next try is not due yet.
    stop is a threading.Event that ends the search early; what was already found is kept."""
    emit = emit or (lambda *a, **k: None)
    clock = Clock(budget, stop)
    postings.PACE.until = clock.began + budget if budget else 0
    try:
        return _run(store, emit, clock, check_only, again)
    finally:
        postings.PACE.until = 0


def _run(store, emit, clock, check_only, again):
    profile = store.profile()
    new, used, missed, scanned = {}, [], [], 0
    if not check_only:
        store.backup()
        companies = load_companies(store, profile)
        startups = Startups(companies, store.path(".cache", "yc.json"))
        choose = lambda posts, **limits: new.update(pick(store, shortlist(posts, profile, startups, store), profile, emit, clock, **limits))

        # The very first search shows a few postings early on, instead of an empty page for some minutes.
        early = None if store.matches() else lambda posts: choose([p for p in posts if p["source"] not in sources.REPEATS], want=8, open_limit=24, seconds=40)
        posts, used, missed, health = gather(profile, store, emit, clock, companies, early, startups.refresh)
        scanned = len(posts)
        store.set_state(sources=dict(store.state().get("sources") or {}, **{k: dict(v, time=now()) for k, v in health.items()}))
        late = startups.label_again(new, clock.left(60))
        if late:
            store.update_matches(late)
            for k, x in late.items():
                new[k].update(x)
        if not startups.yc:
            missed.append("Y Combinator list")
        choose(posts)
    checks = recheck(store, profile, emit, clock, again)
    store.tidy_matches()
    count, order = lambda s: sum(m["state"] == s for m in new.values()), list((profile.get("search") or {}).get("regions") or {})
    found_in = {}
    for m in new.values():
        if m["state"] == "new":
            found_in[m["region"]] = found_in.get(m["region"], 0) + 1
    summary = {"time": now(), "new": count("new"), "closed": count("closed") + checks["closed"], "gone": count("gone") + checks["gone"], "checked": checks["checked"] + len(new),
               "startups": sum(m["state"] == "new" and m["kind"] == "startup" for m in new.values()), "scanned": scanned, "sources": used, "missed": missed,
               "seconds": round(time.time() - clock.began), "stopped": clock.stopped(),
               "regions": {r: found_in[r] for r in sorted(found_in, key=lambda r: order.index(r) if r in order else 99)}}
    history = ([summary] + list(store.state().get("searches") or []))[:30]
    if check_only:
        store.set_state(last_check=now())
    elif clock.stopped():
        store.set_state(searches=history)
    else:
        store.set_state(last_search=now(), searches=history)
    emit("Done", 1, 1)
    return summary
