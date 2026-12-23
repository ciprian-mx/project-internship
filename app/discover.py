"""Finds the public job boards of startups that are not in config/companies.json yet.

Looks at Y Combinator companies that are hiring (15 or more people) and at a16z's investments,
and tries their names on Ashby, Greenhouse and Lever. A board is kept only when it clearly belongs
to the company: Greenhouse by the board's own name, the others by the company's name in the
texts of their postings. Results go to private/boards.json; add them to config/companies.json
if you want to share them with everyone who uses this project.
"""
import concurrent.futures as cf
import json
import re
import time
import urllib.error

from . import boards, net
from .search import GROWN_UP, load_companies
from .sources import YC_HIRING
from .util import fold, norm, now, today, write_json

FILLER = re.compile(r"\b(inc|llc|ltd|gmbh|sas|ag|bv|co|corp|corporation|company|careers|jobs|hiring|team|labs?|technologies|technology|ai|io|hq|app|en|us|uk|eu|the)\b")


squash = boards.squash


def bare(name):
    return squash(FILLER.sub(" ", fold(name)))


def guesses(name, yc_slug=""):
    out = [squash(name), re.sub(r"[^a-z0-9]+", "-", fold(name)).strip("-"), yc_slug, bare(name) if len(bare(name)) >= 5 else ""]
    return [x for x in dict.fromkeys(out) if len(x) >= 3][:3]


def names_itself(name, texts):
    blob = " ".join(texts)
    return (len(squash(name)) >= 6 and squash(name) in squash(blob)) or (" %s " % norm(name)) in (" %s " % norm(blob))


def _belongs(platform, slug, name):
    if platform == "greenhouse":
        board = json.loads(net.fetch("https://boards-api.greenhouse.io/v1/boards/%s" % slug, 20, tries=2))
        return bool(bare(name)) and bare(board.get("name")) == bare(name)
    if platform == "lever":
        jobs = json.loads(net.fetch("https://api.lever.co/v0/postings/%s?mode=json&limit=8" % slug, 25, tries=2))
        texts = [boards.lever_text(j)[:7000] for j in jobs]
    else:
        jobs = json.loads(net.fetch("https://api.ashbyhq.com/posting-api/job-board/%s" % slug, 25, tries=2)).get("jobs") or []
        texts = [(j.get("descriptionPlain") or "")[:5000] for j in jobs[:8]]
    return bool(texts) and names_itself(name, texts)


def run(store, emit=None, budget=600, workers=8):
    emit = emit or (lambda *a, **k: None)
    stop_at = time.time() + budget
    companies, own = load_companies(store), store.read("boards.json", {})
    rejected = set(companies.get("rejected") or [])
    checked = set(companies.get("checked") or []) | set(own.get("checked") or [])
    known = {squash(n) for b in companies["boards"].values() for n in b.values()}
    unclear = set(companies.get("unclear_names") or [])
    todo = {}
    for c in json.loads(net.fetch(YC_HIRING, 90)):
        if c.get("status") == "Active" and (c.get("team_size") or 0) >= 15:
            todo[norm(c.get("name"))] = (c["name"].strip(), c.get("slug") or "")
    for n in companies.get("a16z") or []:
        todo.setdefault(norm(n), (n, ""))
    todo = {k: v for k, v in todo.items() if k and k not in checked and k not in unclear and k not in GROWN_UP and squash(v[0]) not in known}

    def look(item):
        key, (name, slug) = item
        for guess in guesses(name, slug):
            for platform in ("ashby", "greenhouse", "lever"):
                if time.time() > stop_at:
                    return key, None, False
                if "%s:%s" % (platform, guess) in rejected:
                    continue
                try:
                    if _belongs(platform, guess, name):
                        return key, (platform, guess, name), True
                except urllib.error.HTTPError:
                    continue
                except Exception:
                    continue
        return key, None, True

    found, seen, done = {}, set(own.get("checked") or []), 0
    with cf.ThreadPoolExecutor(workers) as pool:
        for key, hit, finished in pool.map(look, list(todo.items())):
            done += 1
            if finished:
                seen.add(key)
            if hit:
                found.setdefault(hit[0], {})[hit[1]] = hit[2]
            if done % 10 == 0:
                emit("Looking for startup job boards", done, len(todo))
    with store.lock:  # read it again: a company may have been added in the meantime
        own = store.read("boards.json", {})
        for platform, b in found.items():
            own.setdefault("boards", {}).setdefault(platform, {}).update(b)
        write_json(store.path("boards.json"), dict(own, updated=today(), checked=sorted(seen)))
    store.set_state(last_discover=now())
    return {"looked": len(todo), "found": sum(len(b) for b in found.values()), "boards": found}
