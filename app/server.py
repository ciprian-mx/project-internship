"""The app's web server. It listens on this computer only and keeps no data of its own.

Pages come from app/web, everything else from the Store. Reading is GET /api/..., every change is
POST /api/<action> with the token that only the app's own page knows, so other web pages that
are open in the same browser can neither read nor change anything.
"""
import datetime as dt
import http.server
import json
import re
import secrets
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from . import __version__, agent, assistant, boards, discover, documents, fields, folder, forms, mail, models, paths, people, places, postings, practice, prepare, results, resume, score, search, skills, sources
from .prepare import why_unread
from .store import OWN_FILE, OWN_TEXT, REQUEST_KINDS, STATUS_NAMES, STATUSES, UPLOAD, Conflict, Store, StoreError
from .util import now, read_bytes, read_text, today, utc_offset, write_text

PORT = 8787
MB = 1024 * 1024
MOST, MOST_BACKUP = 26 * MB, 400 * MB  # the largest upload
SOURCES = resume.TYPES + (".doc", ".rtf", ".pages")  # what a CV can be made from
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".woff2": "font/woff2",
         ".svg": "image/svg+xml", ".png": "image/png", ".json": "application/json", ".txt": "text/plain; charset=utf-8"}
SHOW = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".txt": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8",
        ".tex": "text/plain; charset=utf-8"}
PAGE_POLICY = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; connect-src 'self'; "
               "frame-src 'self'; media-src blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")


class SearchJob:
    """Runs one search at a time in the background and keeps its progress."""

    def __init__(self, store):
        self.store, self.lock, self.stop_event = store, threading.Lock(), threading.Event()
        self.status = {"running": False, "stage": "", "done": 0, "total": 0, "error": "", "finished": "", "reading": False}

    def start(self, check_only=False, boards_too=False, again=False):
        """check_only reads postings that are already in the list, again also those that are not due yet."""
        with self.lock:
            if self.status["running"]:
                return False
            self.stop_event.clear()
            self.status = {"running": True, "stage": "Starting", "done": 0, "total": 0, "error": "", "finished": "", "reading": check_only}
        threading.Thread(target=self._run, args=(check_only, boards_too, again), daemon=True).start()
        return True

    def _run(self, check_only, boards_too, again):
        error = ""
        try:
            if boards_too:
                discover.run(self.store, self._emit, budget=240)
            search.run(self.store, self._emit, budget=1500, check_only=check_only, stop=self.stop_event, again=again)
        except StoreError as e:
            error = str(e)
        except Exception as e:
            error = "The search stopped: %s: %s" % (type(e).__name__, e)
        self.status = dict(self.status, running=False, stage="", error=error, finished=now())

    def _emit(self, stage, done, total, note=""):
        self.status = dict(self.status, stage=stage, done=done, total=total)

    def stop(self):
        self.stop_event.set()
        self.status = dict(self.status, stage="Stopping")


class App:
    def __init__(self, store=None, demo=False, command=False):
        """command: a program that ends in a moment, so nothing may begin in the background."""
        self.store, self.demo, self.command = store or Store(), demo, command
        self.job, self.desk, self.printer = SearchJob(self.store), assistant.Desk(self.store), prepare.Printer(self.store)
        self.agent = agent.Agent(self)
        self.judging, self.judge, self.stale = threading.Lock(), None, False
        self.sites = json.loads(read_text(paths.CONFIG / "sites.json", "{}")).get("sites") or []
        self.cache = ("", None)
        self.stop = None  # ends the server, set by serve()
        self.saved = []  # the last emails that were noted, to undo them
        token_file = self.store.path(".cache", "token")
        self.token = read_text(token_file).strip()
        if len(self.token) < 32:
            self.token = secrets.token_urlsafe(32)
            write_text(token_file, self.token)

    # ------------------------------------------------------------ reading
    def everything(self):
        """All that the page needs, read from the files again whenever one of them changed."""
        s = self.store
        base = {"version": __version__, "demo": self.demo, "today": today(), "options": dict(places.options(), **fields.options()), "statuses": [[k, STATUS_NAMES[k]] for k in STATUSES],
                "request_kinds": REQUEST_KINDS, "how": people.HOW, "person_states": people.STATES, "messages": [[m["id"], m["label"], m.get("limit") or 0] for m in people.messages().values()], "in_folder": list(assistant.IN_FOLDER), "providers": models.offers(), "sites": self.sites, "search": self.job.status, "folder": str(s.root),
                "command": "py -3 -m app" if sys.platform.startswith("win") else "python3 -m app", "program": str(paths.ROOT), "hands": [] if self.demo else models.hands()}
        if not s.exists():
            return dict(base, setup=True, profile=json.loads(read_text(paths.TEMPLATES / "profile.json", "{}")))
        stamp = s.stamp() + today()
        if self.cache[0] != stamp:
            problems, apps = [], []

            def safe(read, default):
                try:
                    return read()
                except StoreError as e:
                    problems.append(str(e))
                    return default

            profile = safe(s.profile, {})
            have = score.mine(profile)
            known = safe(s.matches, {})
            from_match = {m["app"]: m for m in known.values() if m.get("app")}
            for app_id in s.app_ids():
                a = safe(lambda: s.app(app_id), None)
                if a:
                    a["posted"] = a.get("posted") or (from_match.get(app_id) or {}).get("posted") or ""
                    apps.append(self.card(a, profile, have))
            matches = {k: m if m.get("kind") == "research" else dict(m, rated=score.of(m, profile, have)) for k, m in known.items()}
            data = {"profile": profile, "answers": safe(s.answers, []), "ideas": safe(s.ideas, []), "tasks": safe(s.tasks, {}), "people": safe(lambda: people.load(s), {}), "look": safe(lambda: mail.to_look(s, profile, apps), []), "matches": matches, "helper": safe(lambda: prepare.helper(s, self.demo), ""), "unprepared": safe(lambda: prepare.unprepared(s), []),
                    "requests": safe(s.requests, []), "state": safe(s.state, {}), "cvs": safe(s.cvs, []), "cv_sources": s.cv_sources(), "apps": apps, "session": prepare.session(apps, {k for k, m in from_match.items() if m.get("state") == "gone"}), "problems": problems, "stamp": stamp,
                    "rights": {k: places.rights(profile, k) for k in (profile.get("search") or {}).get("regions") or {} if k not in ("Remote", "Other")},
                    "towns": {k: places.country_of(k) for k in (profile.get("search") or {}).get("regions") or {} if k not in places.COUNTRIES and k not in places.GROUPS}, "sources": safe(lambda: self.sources(profile), {})}
            self.cache = (stamp, data)
        return dict(base, setup=False, assistant=models.describe(s, self.cache[1]["profile"]), desk=self.desk.view(), agent=self.agent.view(), **self.cache[1])

    def sources(self, profile):
        """Every place the search looks at: whether it is on, what it brought last time and what went wrong."""
        last, known = self.store.state().get("sources") or {}, search.load_companies(self.store, profile)
        broken = {(x[0], x[1]): x[2] for x in (last.get(sources.BOARDS) or {}).get("failed") or [] if len(x) == 3}
        return {"list": [dict(x, last=last.get(x["id"])) for x in sources.catalog(profile)], "companies": sum(len(b) for b in known["boards"].values()),
                "followed": [dict(x, system=boards.NAMES[x["platform"]], url=boards.address(x["platform"], x["slug"]), problem=broken.get((x["platform"], x["slug"]), "")) for x in known["followed"]]}

    def card(self, a, profile, have=None):
        text = read_text(self.store.app_dir(a["id"]) / "letter.md")
        files = [f["name"] for f in self.store.files(a["id"])]
        rated = score.of(dict(a, region=places.region_of(a, profile)), profile, have) if a.get("role") and a.get("kind") != "research" else None
        pdf, pack = documents.letter_pdf(self.store, a, profile), []
        if pdf == "ready":
            pack.append(documents.letter_name(profile, a))
        if a.get("cv") and documents.cv_name(profile) in files:
            pack.append(documents.cv_name(profile))
        return dict(a, work=fields.kind_of(a.get("role"), profile.get("search") or {}), words=documents.words(text), gaps=len(documents.gaps(text)), files=files, rated=rated, pdf=pdf, left=prepare.left(self.store, a, profile), doubts=prepare.doubts(self.store, a), form_url=forms.address(a.get("url")), pack=pack, practice=practice.brief(self.store, a, profile))

    def one(self, app_id):
        """Everything for one application's page."""
        s = self.store
        self._copy_cv(app_id)
        a, profile, d = s.app(app_id), s.profile(), s.app_dir(app_id)
        return {"app": self.card(a, profile), "letter": s.letter(app_id), "readable": bool(forms.find(a.get("url"))[0]), "no_ai": prepare.no_ai(s, a), "cv_text": read_text(d / OWN_TEXT),
                "files": [f for f in s.files(app_id) if f["name"] not in (OWN_FILE, OWN_TEXT)], "own_cv": (d / OWN_FILE).is_file(), "upload": folder.look(s, a, profile), "posting": s.posting(app_id),
                "sheet": documents.copy_sheet(profile, a, s.answers(), documents.load_messages(), s.letter(app_id)["text"]), "cv_name": documents.cv_name(profile),
                "letter_name": documents.letter_name(profile, a), "region": places.region_of(a, profile), "old_letters": s.old_letters(app_id), "practice": practice.view(s, a=a) if a["status"] != "wish" else None}

    def _copy_cv(self, app_id):
        """Puts the chosen CV next to the letter, under its neutral name."""
        try:
            documents.refresh_cv(self.store, self.store.app(app_id), self.store.profile())
        except OSError:
            pass  # the copy is open in another program, so the next visit makes it

    def _saved(self, a):
        """A posting became an application. An assistant prepares it when you want that; what needs none is done in any case."""
        if self.demo or a["status"] != "wish":
            return
        who = prepare.helper(self.store) if (self.store.profile().get("auto") or {}).get("saved") and a.get("role") else ""
        if who:
            self.store.add_request("prepare", a["id"], by="model" if who == "model" else "")
        if who == "model":
            return self.desk.begin()

        def work():
            try:
                prepare.certain(self.store, a["id"])
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ actions, called as POST /api/<name>
    def do_setup(self, b):
        self.store.create(b.get("profile") or {})
        return {}

    def do_profile(self, b):
        before = self.store.profile()
        return self._judge(before, self.store.save_profile(b.get("changes") or {}))

    def put_profile(self, parts):
        """Undoes a change of the profile."""
        before = self.store.profile()
        return self._judge(before, self.store.put_profile(parts))

    def _judge(self, before, after):
        rules = lambda p: [p.get(k) for k in ("studies", "available", "languages", "work", "skills")] + [(p.get("person") or {}).get(k) for k in ("country", "citizenship")] + \
                          [(p.get("search") or {}).get(k) for k in ("season", "paid_only", "positions", "regions")]
        if rules(before) != rules(after):  # whether you can apply depends on these, so look at the saved postings again
            with self.judging:
                self.stale = True
                if not self.judge:
                    self.judge = threading.Thread(target=self._look_again, daemon=True)
                    self.judge.start()
        return after

    def _look_again(self):
        """Judges the saved postings with the profile as it is now. One after the other, so that an older profile never has the last word."""
        while True:
            with self.judging:
                if not self.stale:
                    self.judge = None
                    return
                self.stale = False
            try:
                search.refresh(self.store, self.store.profile(), True)
            except (OSError, StoreError):
                pass  # a file is broken or in use: the page says so, and the next search judges them again

    def do_answers(self, b):
        return {"answers": self.store.save_answers(b.get("answers") or [])}

    def do_idea(self, b):
        return self.store.update_idea(b.get("id"), b.get("done"))

    def do_app_new(self, b):
        a = self.store.create_app(b.get("fields") or {})
        if b.get("text"):
            a = self.do_posting({"id": a["id"], "text": b["text"]})
        if a.get("url") or b.get("text"):
            self._saved(a)
        return a

    def do_look_up(self, b):
        """What a link tells about a posting, to fill in a new application."""
        url = str(b.get("url") or "").strip()
        if self.demo:
            raise StoreError("The demo opens no links.")
        if not re.match(r"^https?://", url):
            raise StoreError("Paste the whole link, starting with https://")
        try:
            d = postings.read(url)
        except postings.Unreadable as e:
            raise StoreError("The posting is no longer online." if e.kind == "gone" else why_unread(e))
        url = d.get("url") or url
        return {"url": url, "company": d.get("company") or search.company_at(self.store, url), "role": d.get("title") or "", "location": d.get("location") or "", "deadline": d.get("deadline") or "", "text": d["text"]}

    def do_app(self, b):
        chosen = "cv" in (b.get("changes") or {})
        if chosen:
            self._copy_cv(b.get("id"))  # keeps your own version before another one is chosen
        a = self.store.update_app(b.get("id"), b.get("changes") or {}, b.get("log"))
        if chosen:
            self._copy_cv(a["id"])
        return a

    def do_app_delete(self, b):
        return {"trash": self.store.delete_app(b.get("id"))}

    def do_app_restore(self, b):
        return self.store.restore_app(b.get("trash") or "")

    def do_sent(self, b):
        """The application went out: note the date and set a reminder."""
        s, day = self.store, b.get("date") or today()
        self._copy_cv(b.get("id"))
        a = s.update_app(b.get("id"), {"status": "applied", "applied": day, "due": "", "next": ""})
        self._no_more_to_prepare(a["id"])
        task = None
        if b.get("remind"):
            due = (dt.date.fromisoformat(day) + dt.timedelta(days=14)).isoformat()
            task = s.save_task({"title": "Follow up with %s if there is no answer" % a["company"], "app": a["id"], "due": due, "kind": "follow-up"})
        return {"app": a, "task": task}

    def _no_more_to_prepare(self, app_id):
        for r in self.store.requests():
            if r["app"] == app_id and r["status"] in ("open", "working") and r["kind"] in ("prepare", "letter", "answers", "cv", "fill"):
                self.do_request_close({"id": r["id"], "answer": "You sent the application in the meantime."})

    def do_mail_read(self, b):
        """What a pasted email says and which application it is about. Changes nothing."""
        return mail.look(self.store, str(b.get("text") or "").encode("utf-8"), "", b.get("app") or "", str(b.get("html") or ""))

    def do_mail(self, b):
        """You checked what an email says: now it goes into the application."""
        out = mail.save(self.store, b)
        self._no_more_to_prepare(out["id"])
        out["undo"] = secrets.token_hex(8)
        self.saved = [out] + self.saved[:19]
        return {k: v for k, v in out.items() if k != "back"}

    def do_mail_undo(self, b):
        out = next((x for x in self.saved if x["undo"] == b.get("undo")), None)
        if not out:
            raise StoreError("This can no longer be undone. Change it in the application.")
        mail.undo(self.store, out)
        self.saved.remove(out)
        return {"id": out["id"]}

    def do_inbox(self, b):
        """You looked into an inbox that nobody reads for you."""
        return mail.looked(self.store, b.get("address") or "", b.get("day"))

    def do_session(self, b):
        """A sending session is over: how many went out in how many minutes, for the next time."""
        done = {"d": today(), "sent": max(0, int(b.get("sent") or 0)), "minutes": max(1, int(b.get("minutes") or 1))}
        self.store.set_state(sessions=([done] + list(self.store.state().get("sessions") or []))[:60])
        return done

    def do_letter(self, b):
        got = self.store.save_letter(b.get("id"), b.get("text") or "", b.get("base"))
        self.printer.soon(b["id"])
        return got

    def do_letter_start(self, b):
        """A new letter from the template or from another application's letter."""
        s, a = self.store, self.store.app(b.get("id"))
        source = b.get("from") or ""
        text = s.letter(source)["text"] if source else read_text(paths.TEMPLATES / "letter.md")
        if s.letter(a["id"])["text"].strip():
            raise StoreError("This application already has a letter.")
        if not a.get("letter"):
            s.update_app(a["id"], {"letter": {"title": "Cover letter"}})
        return s.save_letter(a["id"], documents.fill(text, s.profile(), a).strip() + "\n")

    def do_letter_restore(self, b):
        """Takes an earlier version back. The present one is kept in its place."""
        s = self.store
        old = next((x for x in s.old_letters(b.get("id")) if x["name"] == b.get("name")), None)
        if not old:
            raise StoreError("That version no longer exists.")
        s.keep_letter(b["id"])
        self.printer.soon(b["id"], 0)
        return s.save_letter(b["id"], old["text"])

    def do_letter_pdf(self, b):
        return {"name": documents.make_letter_pdf(self.store, b.get("id"), bool(b.get("gaps")))}

    def do_posting(self, b):
        if b.get("text"):
            a = prepare.take_posting(self.store, b.get("id"), b["text"])
            stuck = next((r for r in self.store.requests() if r["app"] == a["id"] and r["status"] == "open" and r.get("problem") and r.get("by") == "model"), None)
            if stuck and self.connected():  # it only waited for this text
                self.do_request_run({"id": stuck["id"]})
            return a
        return prepare.read_posting(self.store, b.get("id"))

    def do_form(self, b):
        """Reads the questions of the form, or takes those that the bookmark found in the open form."""
        s, a = self.store, self.store.app(b.get("id"))
        if b.get("found") is not None:
            clean = [dict({k: bool(x.get(k)) for k in ("must", "many", "date", "number", "file", "agree")}, q=str(x.get("q") or "")[:500], name=str(x.get("name") or "")[:200], more=str(x.get("more") or "")[:400], max=x.get("max"),
                          options=[str(o)[:200] for o in x.get("options") or [] if str(o).strip()][:400]) for x in b["found"][:200] if isinstance(x, dict)]
            got = forms.sort(clean)
            if (a.get("form") or {}).get("read"):  # what is known already stays, for example when the form has several pages
                before = a["form"]
                got = dict(got, letter=before.get("letter") if got["letter"] == "no" else got["letter"], yours=list(dict.fromkeys((before.get("yours") or []) + got["yours"])))
            return forms.keep(s, a["id"], dict(got, system=str(b.get("system") or "")[:60]))
        if self.demo:
            raise StoreError("The demo opens no links.")
        try:
            return forms.bring(s, a["id"])
        except postings.Unreadable as e:
            raise StoreError({"refused": "The questions of this form cannot be read from outside. Open the form and use the bookmark, or add them here.", "gone": "The posting is no longer online."}.get(e.kind) or why_unread(e))

    def do_cv_text(self, b):
        """Your own changes to the CV of one application. The PDF is made again."""
        return {"pages": documents.make_cv_pdf(self.store, b.get("id"), str(b.get("text") or "").replace("\r\n", "\n")[:30000])}

    def do_file_delete(self, b):
        self.store.trash_file(self.store.app_dir(b.get("id")), b.get("name") or "")
        return {}

    def do_cv_label(self, b):
        self.store.label_cv(b.get("name") or "", b.get("label") or "", b.get("use") or "")
        return {}

    def do_cv_delete(self, b):
        self.store.trash_file(self.store.path("cvs"), b.get("name") or "")
        return {}

    def do_task(self, b):
        return self.store.save_task(b.get("fields") or {}, b.get("id"))

    def do_task_delete(self, b):
        return {"task": self.store.delete_task(b.get("id"))}

    def do_person(self, b):
        """Somebody at a company: added, or changed."""
        return people.save(self.store, b.get("fields") or {}, b.get("id") or "")

    def do_person_sent(self, b):
        """You sent the message yourself."""
        after, before = people.sent(self.store, b.get("id"), b.get("date") or "", b.get("remind", True))
        return {"person": after, "before": before}

    def do_person_back(self, b):
        return people.back(self.store, b.get("id"), b.get("before") or {})

    def do_person_delete(self, b):
        return {"person": people.remove(self.store, b.get("id"))}

    def do_practice(self, b):
        """One step of a plan, one question, or a question of your own. Without an application it is about every interview."""
        s, app_id = self.store, b.get("id") or ""
        if b.get("step"):
            return practice.step(s, app_id, b["step"], b.get("done", True))
        if b.get("add"):
            return {"new": practice.add(s, app_id, [{"q": b["add"], "a": b.get("tip") or ""}], "you")}
        if b.get("forget"):
            return practice.forget(s, app_id, b["forget"])
        return practice.answer(s, app_id, str(b.get("question") or ""), b.get("text"), b.get("rate"), b.get("skip"))

    def do_round(self, b):
        """An invitation came: what it is and when. Or you correct one of the two."""
        return practice.begin(self.store, b.get("id"), b.get("kind") or "", b.get("due"), bool(b.get("new")), link=b.get("link"))

    def do_over(self, b):
        """The test or the interview is done, and now it is their turn. With "before" it is taken back."""
        if b.get("before") is not None:
            if b.get("task"):
                self.store.delete_task(b["task"])
            return self.store.update_app(b.get("id"), {k: b["before"].get(k) or "" for k in ("due", "next", "waits")}, log="Not done yet")
        return practice.over(self.store, b.get("id"), b.get("date") or "")

    def do_project(self, b):
        """Puts the steps of a small project on the list."""
        return {"tasks": skills.begin(self.store, b.get("id"))}

    def do_match(self, b):
        """Sets a posting aside or takes it back."""
        if b.get("state") not in ("new", "dismissed"):
            raise StoreError("Unknown state.")
        known, changes = self.store.matches(), {}
        for i in b.get("ids") or []:
            m = known.get(i) or {}
            changes[i] = {"state": b["state"]}
            if b["state"] == "new" and m.get("state") == "closed":  # you know better than the rules
                f = m.get("fit") or {}
                changes[i]["fit"] = dict(f, verdict="check", mine=True, why=(["You decided that you can apply"] + list(f.get("why") or []))[:4])
        return {"changed": self.store.update_matches(changes)}

    def do_match_text(self, b):
        """You opened a posting that the app cannot read, and pasted its text."""
        return search.take_text(self.store, b.get("id"), b.get("text") or "")

    def do_match_save(self, b):
        known = bool((self.store.matches().get(b.get("id")) or {}).get("app"))
        a = self.store.save_match(b.get("id"))
        if not known:
            self._saved(a)
        return a

    # ------------------------------------------------------------ the chat
    def do_chat(self, b):
        """You wrote something to the agent, or pressed one of its ready-made orders."""
        return self.agent.say(b.get("text"), b.get("at"), b.get("ready") or "")

    def do_chat_stop(self, b):
        return self.agent.halt()

    def do_chat_again(self, b):
        return self.agent.again()

    def do_chat_undo(self, b):
        return self.agent.undo(b.get("id") or "")

    def do_chat_clear(self, b):
        return self.agent.clear()

    # ------------------------------------------------------------ the assistant
    def connected(self):
        return not self.demo and bool(models.chosen(self.store.profile())["provider"])

    def do_request(self, b):
        """With a connected model the answer comes by itself. Without one, the request waits for a pasted answer or for an assistant in the folder."""
        by = "model" if self.connected() and b.get("kind") not in assistant.IN_FOLDER else ""
        r = self.store.add_request(b.get("kind"), b.get("app") or "", b.get("text") or "", by, b.get("match") or "", b.get("person") or "")
        if by:
            self.desk.begin()
        return r

    def do_prepare_all(self, b):
        """Leaves every application to the assistant whose letter nobody has begun yet, the most urgent first."""
        by, ids = "model" if self.connected() else "", [i for i in prepare.unprepared(self.store) if not b.get("ids") or i in b["ids"]]
        for app_id in ids:  # the oldest request is done first
            self.store.add_request("prepare", app_id, by=by)
        if by and ids:
            self.desk.begin()
        return {"count": len(ids)}

    def do_desk_go(self, b):
        """Goes on after everything had to wait, for example because a limit was reached."""
        why = self.desk.view()["paused"]
        for r in self.store.requests():
            if why and r["status"] == "open" and r.get("by") == "model" and r.get("problem") == why:
                self.store.mark_request(r["id"], problem="")
        self.desk.begin()
        return {}

    def do_hand(self, b):
        """Opens the assistant's own program in the folder of the app, for what needs a browser and you beside it."""
        if self.demo:
            raise StoreError("The demo starts nothing.")
        r = self._request(b["id"]) if b.get("id") else b
        choice = models.chosen(self.store.profile())["provider"]
        ready = [x for x in models.HANDS if models.program(x)]
        who = choice if choice in ready else (ready or [""])[0]
        models.start_in_folder(who, assistant.for_folder(self.store, r.get("kind"), r.get("app") or "", r.get("text") or ""), paths.ROOT, r.get("kind") in assistant.IN_FOLDER)
        return {"name": models.PROVIDERS[who]["name"]}

    def _request(self, request_id):
        r = next((r for r in self.store.requests() if r["id"] == request_id), None)
        if not r:
            raise StoreError("That request no longer exists.")
        return r

    def do_request_run(self, b):
        """Try again, or let the model do what was waiting."""
        r = self._request(b.get("id"))
        if not self.connected():
            raise StoreError("No model is connected. Connect one in the settings.")
        if r["kind"] in assistant.IN_FOLDER:
            raise StoreError("Only an assistant in the folder of the app can do this, with a browser.")
        if r["status"] == "open":
            r = self.store.mark_request(r["id"], by="model", problem="")
            self.desk.begin()
        return r

    def do_request_answer(self, b):
        """An answer that was pasted from a chat."""
        r = self._request(b.get("id"))
        self.desk.cancel(r["id"])
        got = assistant.apply(self.store, r, b.get("text") or "")
        self.store.mark_request(r["id"], pasted=True)
        return self.store.close_request(r["id"], got["note"], result=got["result"], changed=got["done"])

    def do_request_close(self, b):
        self.desk.cancel(b.get("id"))
        return self.store.close_request(b.get("id"), b.get("answer") or "", "cancelled")

    def do_prompt(self, b):
        """The text to copy: a question that is complete in itself, or a task for an assistant that works in the folder."""
        r = self._request(b["id"]) if b.get("id") else b
        kind, app_id, text = r.get("kind"), r.get("app") or "", r.get("text") or ""
        if b.get("folder") or kind in assistant.IN_FOLDER:
            return {"text": assistant.for_folder(self.store, kind, app_id, text, r.get("person") or "")}
        return {"text": assistant.question(self.store, kind, app_id, text, r.get("match") or "", person=r.get("person") or "")}

    def do_assistant(self, b):
        """Connects a model. It is only saved when it answers."""
        if self.demo:
            raise StoreError("The demo connects to nothing. Start the app without --demo.")
        got = models.connect(self.store, b, b.get("key") or "")
        profile = self.store.save_profile({"assistant": got["choice"]})
        self.store.forget_problems(keep=True)
        for r in self.store.requests():  # what you were about to leave to it
            if r["id"] in (b.get("then") or []) and r["status"] == "open" and r["kind"] not in assistant.IN_FOLDER:
                self.store.mark_request(r["id"], by="model")
        self.desk.begin()
        return {"assistant": models.describe(self.store, profile), "models": got["models"]}

    def do_sign_in(self, b):
        """Opens the program's own sign-in in a terminal window. It goes on in your browser, and the app sees nothing of it."""
        if self.demo:
            raise StoreError("The demo connects to nothing. Start the app without --demo.")
        models.sign_in(b.get("provider"))
        return {}

    def do_signed_in(self, b):
        """Whether the program on this computer is there and signed in."""
        p = b.get("provider")
        if models.PROVIDERS.get(p, {}).get("how") != "program":
            raise StoreError("This service works with a key, not with a sign-in.")
        return {"there": bool(models.program(p)), "signed_in": models.signed_in(p)}

    def do_assistant_look(self, b):
        """Which programs and local models are ready on this computer."""
        return {"found": models.look_around(fresh=True)}

    def do_assistant_models(self, b):
        return {"models": models.names(self.store, models.chosen(self.store.profile()))}

    def do_assistant_test(self, b):
        began, text = time.time(), models.ask(self.store, models.chosen(self.store.profile()), models.TEST, seconds=150)
        return {"text": text[:200], "seconds": max(1, round(time.time() - began))}

    def do_assistant_off(self, b):
        """Disconnects the model and forgets its key."""
        now_ = models.chosen(self.store.profile())["provider"]
        if now_:
            models.save_key(self.store, now_, "")
        self.store.save_profile({"assistant": {"provider": "", "model": "", "base": ""}})
        self.store.forget_problems()
        return {}

    # ------------------------------------------------------------ first start, sources, backup
    def do_resume_text(self, b):
        """Reads a pasted CV."""
        return read_cv("cv.txt", str(b.get("text") or "").encode("utf-8"))

    def upload(self, query, body):
        """A file from the page. A CV that is only read is not kept."""
        s, to, name = self.store, query.get("to"), query.get("name") or ""
        if to == "resume":
            return read_cv(name, body)
        if to == "mail":  # only read, the page shows what it says
            return mail.look(s, body, name, query.get("app") or "")
        if to == "backup":
            s.restore(body)
            return {}
        if to == "cv":
            if name.lower().endswith(".pdf"):
                return {"name": s.add_cv(name, body)}
            if not name.lower().endswith(SOURCES):
                raise StoreError("Choose a PDF, or the Word or LaTeX file that your CV is made from.")
            return {"name": s.add_source(name, body), "source": True}
        return {"name": s.add_file(query.get("id"), name, body)}

    def do_follow(self, b):
        """Adds a company's careers page to every search."""
        if self.demo:
            raise StoreError("The demo does not search. Start the app without --demo.")
        return search.follow(self.store, str(b.get("url") or "").strip(), str(b.get("name") or ""))

    def do_unfollow(self, b):
        return {"followed": search.unfollow(self.store, b.get("platform"), b.get("slug"))}

    def do_search(self, b):
        if self.demo:
            raise StoreError("The demo does not search. Start the app without --demo.")
        started = self.job.start(check_only=bool(b.get("check_only")), boards_too=bool(b.get("boards")), again=bool(b.get("check_only")))
        return {"started": started}

    def do_search_stop(self, b):
        self.job.stop()
        return {}

    def do_quit(self, b):
        """A newer version of the app was started and takes over."""
        self.job.stop_event.set()
        self.agent.stop.set()
        if self.stop:
            threading.Timer(0.2, self.stop).start()
        return {"stopping": bool(self.stop)}

    def do_show(self, b):
        """Opens a folder in the file manager: the one to upload from with the files of an application, a CV version, or all of your data. With open: false the files are only put there."""
        s = self.store
        if b.get("id"):
            names = folder.lay_out(s, b["id"])
            if b.get("open") is not False:
                if not names:
                    raise StoreError("There is no file to upload yet. Choose a CV first.")
                folder.show(s.path(UPLOAD, names[0]))
            return folder.look(s, s.app(b["id"]), s.profile())
        target = s.path("cvs", Path(b["cv"]).name) if b.get("cv") else s.root
        if not target.exists():
            raise StoreError("That file no longer exists.")
        folder.show(target)
        return {}


def read_cv(name, data):
    try:
        return resume.read(name, data)
    except resume.Unreadable as e:
        raise StoreError(str(e))


# ---------------------------------------------------------------- HTTP
class Handler(http.server.BaseHTTPRequestHandler):
    server_version, sys_version, protocol_version = "InternshipCRM", "", "HTTP/1.1"
    app = None

    def log_message(self, *args):
        pass

    def _allowed(self, write):
        port = self.server.server_address[1]
        hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}
        origin = self.headers.get("Origin")
        if self.headers.get("Host") not in hosts or (origin and origin not in {"http://" + x for x in hosts}):
            return False
        if self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site") and (write or not self.path.split("?")[0] in ("/", "")):
            return False
        return not write or secrets.compare_digest(self.headers.get("X-Token") or "", self.app.token)

    def _send(self, body, kind="application/json", status=200, extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        headers = {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                   "Cross-Origin-Resource-Policy": "same-origin", "X-Frame-Options": "SAMEORIGIN"}
        headers.update(extra or {})
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _fail(self, status, message):
        self._send({"error": message}, status=status)

    def do_GET(self):
        try:
            self._get()
        except (BrokenPipeError, ConnectionError):
            pass
        except StoreError as e:
            self._fail(400, str(e))
        except Exception as e:
            self._fail(500, "%s: %s" % (type(e).__name__, e))

    do_HEAD = do_GET

    def _get(self):
        u = urlsplit(self.path)
        path, query = unquote(u.path), {k: v[0] for k, v in parse_qs(u.query).items()}
        if path == "/api/ping":
            return self._send({"app": "internship-crm", "folder": str(self.app.store.root), "version": __version__})
        if not self._allowed(write=False):
            return self._fail(403, "This page can only be opened from the app itself.")
        if path == "/":
            page = read_text(paths.WEB / "index.html").replace("{{token}}", self.app.token)
            return self._send(page, TYPES[".html"], extra={"Content-Security-Policy": PAGE_POLICY})
        if path == "/api/all":
            return self._send(self.app.everything())
        if path == "/api/stamp":
            s = self.app.store
            return self._send({"stamp": s.stamp() + today() if s.exists() else "setup", "search": self.app.job.status, "desk": self.app.desk.view(), "agent": self.app.agent.view()})
        if path == "/api/app":
            return self._send(self.app.one(query.get("id")))
        if path == "/api/mail":
            return self._send(mail.inboxes(self.app.store))
        if path == "/api/skills":
            return self._send(skills.report(self.app.store))
        if path == "/api/practice":
            return self._send(practice.view(self.app.store))
        if path == "/api/chat":
            return self._send(self.app.agent.talk())
        if path == "/api/draft":
            return self._send(people.draft(self.app.store, query.get("person"), query.get("kind") or ""))
        if path == "/api/results":
            return self._send(results.report(self.app.store))
        if path == "/api/package":
            return self._send(prepare.package(self.app.store, query.get("id")))
        if path == "/api/text":
            return self._send({"text": self.app.store.match_text(query.get("id"))})
        if path in ("/api/calendar", "/api/export"):
            calendar = path.endswith("calendar")
            name = "internship-dates.ics" if calendar else "internship-backup-%s.zip" % today()
            return self._send(documents.calendar(self.app.store) if calendar else self.app.store.export(), "text/calendar; charset=utf-8" if calendar else "application/zip",
                              extra={"Content-Disposition": 'attachment; filename="%s"' % name})
        if path == "/print":
            s, a = self.app.store, self.app.store.app(query.get("id"))
            page = (documents.cv_html(s.profile(), read_text(s.app_dir(a["id"]) / OWN_TEXT)) if query.get("what") == "cv" else documents.letter_html(s.profile(), a, s.letter(a["id"])["text"])).replace("</body>", '<script src="/js/print.js"></script></body>')
            return self._send(page, TYPES[".html"], extra={"Content-Security-Policy": PAGE_POLICY})
        if path.startswith("/file/"):
            return self._file(path[6:].split("/"))
        file = (paths.WEB / path.lstrip("/")).resolve()
        if paths.WEB.resolve() in file.parents and file.is_file() and file.suffix in TYPES:
            keep = {"Cache-Control": "max-age=86400"} if file.suffix == ".woff2" else {}
            return self._send(file.read_bytes(), TYPES[file.suffix], extra=keep)
        self._fail(404, "Not found")

    def _file(self, parts):
        s = self.app.store
        if len(parts) == 2 and parts[0] == "cv":
            f = s.path("cvs", Path(parts[1]).name)
        elif len(parts) == 3 and parts[0] == "app":
            f = s.app_dir(parts[1]) / Path(parts[2]).name
        else:
            return self._fail(404, "Not found")
        if not f.is_file():
            return self._fail(404, "That file no longer exists.")
        kind = SHOW.get(f.suffix.lower())
        where = "inline" if kind else "attachment"
        self._send(read_bytes(f), kind or "application/octet-stream", extra={"Content-Disposition": "%s; filename*=UTF-8''%s" % (where, quote(f.name))})

    def do_POST(self):
        try:
            u, size, allowed = urlsplit(self.path), int(self.headers.get("Content-Length") or 0), self._allowed(write=True)
            name, query = u.path[5:] if u.path.startswith("/api/") else "", {k: v[0] for k, v in parse_qs(u.query).items()}
            if size > (MOST_BACKUP if allowed and query.get("to") == "backup" else MOST):
                self.close_connection = True
                return self._fail(413, "The file is larger than 25 MB.")
            body = self.rfile.read(size)
            if not allowed:
                return self._fail(403, "This page is out of date. Reload it.")
            if name == "upload":
                return self._send(self.app.upload(query, body))
            action = getattr(self.app, "do_" + name, None) if re.match(r"^[a-z_]+$", name) else None
            if not action:
                return self._fail(404, "Unknown action.")
            self._send(action(json.loads(body.decode("utf-8") or "{}")))
        except (BrokenPipeError, ConnectionError):
            pass
        except Conflict as e:
            self._fail(409, str(e))
        except StoreError as e:
            self._fail(400, str(e))
        except Exception as e:
            self._fail(500, "%s: %s" % (type(e).__name__, e))


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128  # a browser asks for many files at once, and with the usual 5 some of them are refused
    allow_reuse_address = not sys.platform.startswith("win")  # on Windows it would let two programs share the port

    def handle_error(self, request, client_address):
        """A browser that closes a page in the middle of an answer is nothing to worry about."""
        error = sys.exc_info()[1]
        if not isinstance(error, (ConnectionError, TimeoutError)):
            print("A request failed: %s: %s" % (type(error).__name__, error), flush=True)


def _ask(port, path, data=None, headers=None):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), data=data, headers=headers or {}), timeout=2) as r:
        return json.loads(r.read().decode("utf-8"))


def running_at(port):
    """{folder, version} of an app that already runs on this port, or {}."""
    try:
        d = _ask(port, "/api/ping")
        return d if d.get("app") == "internship-crm" else {}
    except Exception:
        return {}


def take_over(port, token):
    """Ends an older version of the app that still runs. False when it does not know how to stop."""
    try:
        _ask(port, "/api/quit", b"{}", {"X-Token": token, "Content-Type": "application/json"})
    except Exception:
        return False
    for _ in range(30):
        time.sleep(0.2)
        if not running_at(port):
            return True
    return False


def make_server(app, port=PORT, tries=12):
    handler = type("AppHandler", (Handler,), {"app": app})
    for p in range(port, port + tries):
        try:
            return Server(("127.0.0.1", p), handler)
        except OSError:
            continue
    raise SystemExit("No free port between %d and %d." % (port, port + tries))


def daily(app):
    """While the app is open it searches once a day by itself, and reads postings whenever some are waiting for it."""
    time.sleep(4)
    rest = 0
    if app.store.exists():
        app.desk.begin()  # what was waiting when the app was closed
        for app_id in prepare.to_print(app.store):
            app.printer.soon(app_id, 0)
    while True:
        try:
            s = app.store
            app.desk.wake()
            if s.exists():
                s.backup()
                if not app.job.status["running"] and (s.state().get("last_search") or "")[:10] == today() and prepare.daily_pick(s):
                    app.desk.begin()
                state, prefs = s.state(), s.profile().get("search") or {}
                if prefs.get("every_day", True) and not app.job.status["running"]:
                    if state.get("auto_day") != today() and (state.get("last_search") or "")[:10] < today():
                        s.set_state(auto_day=today())
                        month_ago = (dt.date.today() - dt.timedelta(days=30)).isoformat()
                        app.job.start(boards_too=(state.get("last_discover") or "")[:10] < month_ago)
                    elif time.time() > rest and search.to_open(s):
                        rest = time.time() + 600  # what a site refuses now is tried again in ten minutes, not every minute
                        app.job.start(check_only=True)
        except Exception as e:
            print("Daily search: %s" % e)
        time.sleep(60)


def serve(store=None, port=PORT, browser=True, demo=False):
    store = store or Store()
    other = running_at(port)
    if other.get("folder") == str(store.root):
        if other.get("version") == __version__:
            address = "http://127.0.0.1:%d/" % port
            print("The app is already open at %s" % address, flush=True)
            if browser:
                webbrowser.open(address)
            return
        print("An older version of the app is still running. Stopping it.", flush=True)
        if not take_over(port, read_text(store.path(".cache", "token")).strip()):
            raise SystemExit("Close the other window of the app, the one that has been open since before the update. Then start the app again.")
    app = App(store, demo)
    server = make_server(app, port)
    app.stop = server.shutdown
    address = "http://127.0.0.1:%d/" % server.server_address[1]
    print("Internship CRM is open at %s" % address, flush=True)
    print("Your data is in %s" % store.root, flush=True)
    print("Keep this window open while you use the app. Close it, or press Ctrl+C, to stop.", flush=True)
    if demo:
        for app_id in prepare.to_print(store):
            app.printer.soon(app_id, 0)
    else:
        app.desk.recover()
        app.agent.recover()
        store.set_state(utc_offset=utc_offset())
        threading.Thread(target=daily, args=(app,), daemon=True).start()
    if browser:
        threading.Timer(0.5, webbrowser.open, (address,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

