"""Reads and writes everything under private/. The app, the command line and your assistant all go through here.

private/
  profile.json            who you are, when you are free, what to search for
  answers.json            answers to common questions, ready to copy
  tasks.json, matches.json, ideas.json, people.json, practice.json, seen.json, state.json
  chat.json               what you and the agent said to each other (app/agent.py)
  cvs/                    your CV versions (PDF, with their sources if you like)
  applications/<id>/      application.json, letter.md, posting.txt, practice.json and the files to upload
  claude/requests.json    what you asked your assistant to do from the app
  keys.json               the key of a model that you connected; never in backups and never shown again
  upload/                 copies of the files for the form that you fill in now (app/folder.py)
  trash/, backups/        nothing is deleted for good; trash/undo says how to take back what the agent did

Files are read from disk every time, so a change made by an assistant or in an editor shows up in the
app by itself. A file with broken JSON is reported and never overwritten.
"""
import datetime as dt
import io
import json
import os
import re
import shutil
import threading
import time
import zipfile
from pathlib import Path

from . import fields, paths, places
from .util import digest, is_date, norm, now, read_text, slug, today, write_bytes, write_json, write_text

STATUSES = ["wish", "applied", "oa", "interview", "offer", "hold", "rejected", "withdrawn"]
STATUS_NAMES = {"wish": "To apply", "applied": "Applied", "oa": "Assessment", "interview": "Interview", "offer": "Offer", "hold": "On hold",
                "rejected": "Rejected", "withdrawn": "Withdrawn"}
MATCH_STATES = ["new", "saved", "dismissed", "closed", "gone"]
TASK_KINDS = ["oa", "interview", "follow-up", "other"]
REQUEST_KINDS = {"prepare": "Prepare the application", "letter": "Write or improve the letter", "answers": "Answer the form's questions", "cv": "Adapt my CV", "check": "Check the posting",
                 "interview": "Prepare for the assessment or interview", "feedback": "Say what would make my answers better", "message": "Write a message to a person", "project": "Think of a project that closes my skill gaps", "fill": "Fill in the form with me", "read": "Read the postings that the app could not read", "other": "Something else"}
APP_FIELDS = {"company", "role", "location", "url", "region", "kind", "tag", "status", "due", "deadline", "applied", "next", "notes", "mail", "source",
              "letter", "cv", "fit", "answers", "form", "check", "checked", "pay", "dates", "opens", "posted", "waits", "inbox"}
DATES = {"due", "deadline", "applied", "opens", "posted", "waits"}  # waits: the day of a test or an interview that you wait to hear about
MAX_LOG = 60
OWN_CV = "own"  # the application has its own CV file instead of one from the library
OWN_FILE = "own_cv.pdf"  # that file; what you upload is a copy of it under a neutral name
OWN_TEXT = "own_cv.md"  # its text, when the app made the PDF
KEYS = "keys.json"
CHAT = "chat.json"
PRACTICE = "practice.json"  # answers and plans for assessments and interviews, for one application or for all
INSIDE = ("application.json", "letter.md", PRACTICE)  # files of an application that the app writes and does not list
UPLOAD = "upload"
APART = ("backups", "trash", ".cache", UPLOAD, KEYS)  # never in a backup, and a change there is no news for the page
LEVELS = ("bachelor", "master", "phd")
# Parts of the profile that are lists of your own choices: a value of None takes an entry away.
CHOICES = (("work",), ("search", "regions"), ("search", "roles"), ("search", "words"), ("search", "positions"), ("search", "sources"))


class StoreError(Exception):
    """A problem to show to the person, with a sentence that says what to do."""


class Conflict(StoreError):
    """The file changed on disk since the app read it."""


class Store:
    def __init__(self, root=None):
        self.root = Path(root or paths.PRIVATE)
        self.lock = threading.RLock()

    # ------------------------------------------------------------ files
    def path(self, *parts):
        return self.root.joinpath(*parts)

    def read(self, name, default):
        """The content of a JSON file, or the default when it does not exist."""
        p = self.path(name)
        text = read_text(p, None)
        if text is None or not text.strip():
            return default
        try:
            data = json.loads(text)
        except ValueError as e:
            raise StoreError("%s is not valid JSON (%s). Fix it or restore it from private/backups." % (p, e))
        if not isinstance(data, type(default)):
            raise StoreError("%s does not hold the expected kind of data." % p)
        return data

    def exists(self):
        return self.path("profile.json").exists()

    def create(self, profile):
        """First start: makes the private folder from the templates and the details given."""
        with self.lock:
            base = json.loads(read_text(paths.TEMPLATES / "profile.json", "{}"))
            write_json(self.path("profile.json"), merge(base, clean_profile(profile)))
            for name in ("answers.json", "ideas.json"):
                src = paths.TEMPLATES / name
                if src.exists() and not self.path(name).exists():
                    write_text(self.path(name), read_text(src))
            for d in ("cvs", "applications", "claude"):
                self.path(d).mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------ profile, answers, ideas
    def profile(self):
        base = json.loads(read_text(paths.TEMPLATES / "profile.json", "{}"))
        return merge(base, self.read("profile.json", {}))

    def save_profile(self, changes):
        with self.lock:
            p = merge(self.profile(), clean_profile(changes))
            for keys in CHOICES:
                box = p
                for k in keys[:-1]:
                    box = box.get(k) or {}
                if isinstance(box.get(keys[-1]), dict):
                    box[keys[-1]] = {k: v for k, v in box[keys[-1]].items() if v is not None}
            write_json(self.path("profile.json"), p)
            return p

    def put_profile(self, parts):
        """Whole parts of the profile, as they are given. To undo a change, because save_profile() only ever adds."""
        with self.lock:
            write_json(self.path("profile.json"), dict(self.profile(), **parts))
            return self.profile()

    def answers(self):
        return self.read("answers.json", [])

    def save_answers(self, items):
        out = []
        for i, x in enumerate(items):
            q, a = str(x.get("q") or "").strip()[:300], str(x.get("a") or "").strip()[:6000]
            if q or a:
                out.append({"id": str(x.get("id") or "a-%s-%d" % (digest(q + a)[:6], i)), "q": q, "a": a})
        with self.lock:
            self.read("answers.json", [])
            write_json(self.path("answers.json"), out)
        return out

    def ideas(self):
        return self.read("ideas.json", [])

    def update_idea(self, idea_id, done):
        with self.lock:
            items = self.ideas()
            for x in items:
                if x.get("id") == idea_id:
                    x["done"] = bool(done)
                    write_json(self.path("ideas.json"), items)
                    return x
        raise StoreError("That idea no longer exists.")

    # ------------------------------------------------------------ applications
    def app_dir(self, app_id):
        if not re.match(r"^[a-z0-9][a-z0-9-]{0,80}$", app_id or ""):
            raise StoreError("Unknown application.")
        return self.path("applications", app_id)

    def app_ids(self):
        d = self.path("applications")
        if not d.exists():
            return []
        return sorted(x.name for x in d.iterdir() if (x / "application.json").exists())

    def app(self, app_id):
        d = self.app_dir(app_id)
        if not (d / "application.json").exists():
            raise StoreError("That application no longer exists.")
        a = self.read(os.path.join("applications", app_id, "application.json"), {})
        a["id"] = app_id
        return a

    def create_app(self, fields, log="Added", app_id=None):
        company = str(fields.get("company") or "").strip()
        if not company:
            raise StoreError("Give the company's name.")
        with self.lock:
            base = app_id or slug(company, fields.get("role") or "")
            new_id, n = base, 2
            while (self.app_dir(new_id)).exists():
                new_id, n = "%s-%d" % (base[:70], n), n + 1
            a = {"company": company, "role": "", "location": "", "url": "", "status": "wish", "due": "", "deadline": "", "applied": "", "next": "",
                 "notes": "", "mail": "", "source": "", "letter": None, "cv": "", "created": today(), "updated": today(), "log": []}
            a.update(clean_app(fields))
            if a["status"] != "wish" and not a["applied"] and a["status"] not in ("withdrawn", "hold"):
                a["applied"] = today()
            a["log"] = [{"d": today(), "t": log}]
            write_json(self.app_dir(new_id) / "application.json", a)
            return dict(a, id=new_id)

    def update_app(self, app_id, changes, log=None, quiet=False, day=""):
        """quiet is for what the app notices by itself: it does not count as your last change. day is when it happened, if that was not today."""
        with self.lock:
            a = self.app(app_id)
            a.pop("id")
            new, day = clean_app(changes), day if is_date(day) and day < today() else ""
            entries = [log] if log else []
            if "status" in new and new["status"] != a.get("status"):
                entries.append("%s (was %s)" % (STATUS_NAMES[new["status"]], STATUS_NAMES.get(a.get("status"), "not set").lower()))
                if a.get("status") == "wish" and new["status"] not in ("wish", "withdrawn", "hold") and not a.get("applied") and not new.get("applied"):
                    new["applied"] = day or today()
                if new["status"] == "wish":
                    new.setdefault("applied", "")
                new.setdefault("waits", "")
            elif new.get("due"):
                new.setdefault("waits", "")  # there is a next date, so you do not wait any more
            a.update(new)
            if not quiet:
                a["updated"] = today()
            for t in entries:
                a["log"] = [{"d": day or today(), "t": str(t)[:300]}] + list(a.get("log") or [])
            if day and entries:
                a["log"].sort(key=lambda x: str(x.get("d") or ""), reverse=True)  # the newest first, also when you add something older
            a["log"] = list(a.get("log") or [])[:MAX_LOG]
            write_json(self.app_dir(app_id) / "application.json", a)
            if new.get("status") in ("oa", "interview", "offer", "rejected", "withdrawn"):  # they answered, or you no longer wait
                self.close_follow_ups(app_id)
            return dict(a, id=app_id)

    def save_practice(self, app_id, data):
        """What you do to prepare for an assessment or an interview; without an application what is the same for all."""
        with self.lock:
            if app_id:
                self.app(app_id)  # it has to exist
            write_json(self.app_dir(app_id) / PRACTICE if app_id else self.path(PRACTICE), data)

    def snapshot(self, app_id):
        """An application with its plan and its tasks as they are now, to undo what comes next."""
        with self.lock:
            a = self.app(app_id)
            a.pop("id")
            return {"app": a, "practice": self.read("applications/%s/%s" % (app_id, PRACTICE), {}), "tasks": {k: t for k, t in self.tasks().items() if t.get("app") == app_id}}

    def put_back(self, app_id, was):
        with self.lock:
            self.app(app_id)
            write_json(self.app_dir(app_id) / "application.json", was["app"])
            if was["practice"] or (self.app_dir(app_id) / PRACTICE).is_file():
                write_json(self.app_dir(app_id) / PRACTICE, was["practice"])
            write_json(self.path("tasks.json"), dict({k: t for k, t in self.tasks().items() if t.get("app") != app_id}, **was["tasks"]))

    def close_follow_ups(self, app_id):
        items = self.tasks()
        open_ones = [t for t in items.values() if t.get("app") == app_id and t.get("kind") == "follow-up" and not t.get("done")]
        for t in open_ones:
            t["done"] = True
        if open_ones:
            write_json(self.path("tasks.json"), items)

    def delete_app(self, app_id):
        with self.lock:
            src = self.app_dir(app_id)
            if not src.exists():
                raise StoreError("That application no longer exists.")
            name = "%s--%s" % (app_id, time.strftime("%Y%m%d-%H%M%S"))
            dst = self.path("trash", name)
            dst.parent.mkdir(parents=True, exist_ok=True)
            _move(src, dst)
            return name

    def restore_app(self, name):
        with self.lock:
            src = self.path("trash", Path(name).name)
            app_id = Path(name).name.split("--")[0]
            if not src.exists():
                raise StoreError("It is no longer in the trash.")
            if self.app_dir(app_id).exists():
                raise StoreError("An application with this name exists again.")
            _move(src, self.app_dir(app_id))
            return self.app(app_id)

    # ------------------------------------------------------------ letters and files
    def letter(self, app_id):
        text = read_text(self.app_dir(app_id) / "letter.md", "")
        return {"text": text, "hash": digest(text)}

    def save_letter(self, app_id, text, base=None):
        """base is the hash of the text the editor started from; a different text on disk is a conflict."""
        with self.lock:
            self.app(app_id)
            text = str(text).replace("\r\n", "\n")[:30000]
            current = self.letter(app_id)
            if base is not None and current["hash"] != base and current["text"] != text:
                raise Conflict("This letter was changed outside the app.")
            write_text(self.app_dir(app_id) / "letter.md", text)
            return {"text": text, "hash": digest(text)}

    def keep_letter(self, app_id):
        """Puts a copy of the letter aside before something else takes its place."""
        text = self.letter(app_id)["text"]
        if not text.strip():
            return None
        target = self.path("trash", "letters", "%s--%s.md" % (app_id, time.strftime("%Y%m%d-%H%M%S")))
        write_text(target, text)
        return target

    def old_letters(self, app_id):
        """The versions that were kept, the newest first."""
        self.app_dir(app_id)
        out = []
        for f in sorted(self.path("trash", "letters").glob("%s--*.md" % app_id), reverse=True):
            m = re.match(r"^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)", f.stem[len(app_id) + 2:])
            if m:
                out.append({"name": f.name, "time": "%s-%s-%sT%s:%s" % m.groups(), "text": read_text(f)})
        return out[:20]

    def posting(self, app_id):
        return read_text(self.app_dir(app_id) / "posting.txt", "")

    def save_posting(self, app_id, text, url="", title=""):
        """Keeps the text of the posting: companies take postings down before the interviews."""
        head = "\n".join(x for x in (title, url, "Read on %s" % today()) if x)
        write_text(self.app_dir(app_id) / "posting.txt", "%s\n\n%s\n" % (head, str(text).strip()[:60000]))

    def files(self, app_id):
        d, out = self.app_dir(app_id), []
        for f in sorted(d.iterdir()) if d.exists() else []:
            if f.is_file() and f.name not in INSIDE and not f.name.endswith((".tmp", ".part")) and not f.name.startswith("."):
                st = f.stat()
                out.append({"name": f.name, "size": st.st_size, "time": int(st.st_mtime), "path": str(f)})
        return out

    def add_file(self, app_id, name, data):
        self.app(app_id)
        return self._save_file(self.app_dir(app_id), name, data)

    def add_cv(self, name, data):
        if not str(name).lower().endswith(".pdf"):
            raise StoreError("CV versions must be PDF files.")
        return self._save_file(self.path("cvs"), name, data)

    def add_source(self, name, data):
        """The Word or LaTeX file that a CV is made from. Assistants read it; companies get the PDF."""
        return self._save_file(self.path("cvs", "source"), name, data)

    def cv_sources(self):
        d = self.path("cvs", "source")
        return [f.name for f in sorted(d.iterdir()) if f.is_file() and not f.name.startswith(".")] if d.is_dir() else []

    def _save_file(self, folder, name, data):
        name = safe_name(name)
        if name in INSIDE:
            raise StoreError("Choose another file name.")
        if len(data) > 25 * 1024 * 1024:
            raise StoreError("The file is larger than 25 MB.")
        with self.lock:
            write_bytes(Path(folder) / name, data)
        return name

    def trash_file(self, folder, name):
        with self.lock:
            src = Path(folder) / Path(name).name
            if not src.is_file() or src.name in INSIDE:
                raise StoreError("That file no longer exists.")
            dst = self.path("trash", "files", "%s--%s" % (time.strftime("%Y%m%d-%H%M%S"), src.name))
            dst.parent.mkdir(parents=True, exist_ok=True)
            _move(src, dst)

    def keep_file(self, app_id, name):
        """Puts a copy of a file aside before something else takes its place."""
        src = self.app_dir(app_id) / name
        if src.is_file():
            write_bytes(self.path("trash", "files", "%s--%s--%s" % (time.strftime("%Y%m%d-%H%M%S"), app_id, name)), src.read_bytes())

    def cvs(self):
        d, out = self.path("cvs"), []
        notes = self.read(os.path.join("cvs", "cvs.json"), {})
        for f in sorted(d.glob("*.pdf")) if d.exists() else []:
            st, n = f.stat(), notes.get(f.name) or {}
            out.append({"name": f.name, "label": n.get("label") or f.stem.replace("_", " "), "use": n.get("use") or "", "size": st.st_size, "time": int(st.st_mtime),
                        "path": str(f)})
        return out

    def label_cv(self, name, label, use):
        with self.lock:
            notes = self.read(os.path.join("cvs", "cvs.json"), {})
            notes[Path(name).name] = {"label": str(label)[:60], "use": str(use)[:200]}
            write_json(self.path("cvs", "cvs.json"), notes)

    # ------------------------------------------------------------ tasks
    def tasks(self):
        return self.read("tasks.json", {})

    def save_task(self, fields, task_id=None):
        with self.lock:
            items = self.tasks()
            if task_id and task_id not in items:
                raise StoreError("That task no longer exists.")
            t = items.get(task_id) or {"app": "", "title": "", "due": "", "done": False, "kind": "other", "created": today()}
            for k in ("app", "title", "due", "done", "kind"):
                if k in fields:
                    t[k] = fields[k]
            t["title"] = str(t["title"]).strip()[:300]
            t["done"] = bool(t["done"])
            if not t["title"]:
                raise StoreError("Write what the task is.")
            if t["due"] and not is_date(t["due"]):
                raise StoreError("Write the date as YYYY-MM-DD.")
            if t["kind"] not in TASK_KINDS:
                t["kind"] = "other"
            if t["app"] and t["app"] not in self.app_ids():
                t["app"] = ""
            if not task_id:
                task_id, n = slug("t", t["title"], limit=48), 2
                while task_id in items:
                    task_id, n = "%s-%d" % (task_id.rsplit("-", 1)[0] if n > 2 else task_id, n), n + 1
            items[task_id] = t
            write_json(self.path("tasks.json"), items)
            return dict(t, id=task_id)

    def delete_task(self, task_id):
        with self.lock:
            items = self.tasks()
            gone = items.pop(task_id, None)
            if gone:
                write_json(self.path("tasks.json"), items)
            return gone

    # ------------------------------------------------------------ matches
    def matches(self):
        return self.read("matches.json", {})

    def seen(self):
        return self.read("seen.json", {})

    def remember(self, postings):
        """{id: posting}: postings that need no place in the list but must not come back as new either."""
        if postings:
            with self.lock:
                write_json(self.path("seen.json"), dict(self.seen(), **{k: "|".join(role_key(m.get("company"), m.get("title"), m.get("region") or "")) for k, m in postings.items()}))

    def add_matches(self, new):
        """Adds postings by id. One that is already there keeps the state you gave it."""
        with self.lock:
            items = self.matches()
            for mid, m in new.items():
                if mid in items:
                    items[mid].update({k: v for k, v in m.items() if k not in ("state", "found", "app")})
                else:
                    items[mid] = m
            write_json(self.path("matches.json"), items)

    def update_matches(self, changes, while_in=None):
        """{id: {field: value}} in one write; ids that are gone are skipped.

        while_in: the state changes only for postings that are still in one of these states. The app reads
        in the background, and what you saved or set aside in the meantime must stay that way."""
        with self.lock:
            items = self.matches()
            for mid, c in changes.items():
                if mid in items:
                    if c.get("state") not in (None,) + tuple(MATCH_STATES):
                        raise StoreError("Unknown state.")
                    if while_in and items[mid].get("state") not in while_in:
                        c = {k: v for k, v in c.items() if k != "state"}
                    items[mid].update(c)
            write_json(self.path("matches.json"), items)
            return {k: items[k] for k in changes if k in items}

    def save_match(self, match_id):
        """Turns a posting into an application to prepare."""
        with self.lock:
            m = self.matches().get(match_id)
            if not m:
                raise StoreError("That posting is no longer in the list.")
            if m.get("app") and (self.app_dir(m["app"]) / "application.json").exists():
                return self.app(m["app"])
            text = self.match_text(match_id)
            a = self.create_app({"company": m.get("company"), "role": m.get("title"), "location": m.get("location"), "url": m.get("url"), "region": m.get("region"),
                                 "kind": m.get("kind"), "tag": m.get("tag"), "deadline": m.get("deadline") or (m.get("fit") or {}).get("facts", {}).get("Deadline") or "",
                                 "opens": m.get("opens") or "", "posted": m.get("posted") if is_date(m.get("posted")) else "", "source": m.get("source"), "fit": m.get("fit"), "letter": {"title": "Cover letter"}}, log="Saved from new matches")
            self.update_matches({match_id: {"state": "saved", "app": a["id"]}})
            if text:
                self.save_posting(a["id"], text, m.get("url") or "", m.get("title") or "")
            return a

    def match_text(self, match_id):
        """The text of a posting in the list. It is kept so that the verdict and the score can be worked out again without the network."""
        return read_text(self._match_file(match_id), "")

    def save_match_text(self, match_id, text):
        write_text(self._match_file(match_id), str(text).strip()[:60000] + "\n")

    def _match_file(self, match_id):
        if not re.match(r"^[0-9a-zA-Z-]{1,60}$", match_id or ""):
            raise StoreError("That posting is no longer in the list.")
        return self.path(".cache", "postings", match_id + ".txt")

    def tidy_matches(self):
        """Removes old postings but remembers them, so that they do not come back as new."""
        limits = {"dismissed": 14, "gone": 14, "new": 45, "closed": 60, "saved": 120}
        cut = {k: (dt.date.today() - dt.timedelta(days=v)).isoformat() for k, v in limits.items()}
        with self.lock:
            items, seen = self.matches(), self.seen()
            old = [k for k, m in items.items() if (m.get("found") or "9") < cut.get(m.get("state"), "0")
                   and not (m.get("kind") == "research" and m.get("state") == "new" and (not m.get("deadline") or m["deadline"] >= today()))]
            for k in old:
                m = items.pop(k)
                seen[k] = "|".join(role_key(m.get("company"), m.get("title"), m.get("region") or ""))
                try:
                    self._match_file(k).unlink()
                except (OSError, StoreError):
                    pass
            if old:
                write_json(self.path("seen.json"), seen)
                write_json(self.path("matches.json"), items)
            return len(old)

    # ------------------------------------------------------------ requests to your assistant
    def requests(self):
        return self.read(os.path.join("claude", "requests.json"), [])

    def add_request(self, kind, app_id="", text="", by="", match="", person=""):
        """by is "model" when the connected model does it at once; otherwise it waits for you or for an assistant in this folder."""
        if kind not in REQUEST_KINDS:
            raise StoreError("Unknown kind of request.")
        text = str(text).strip()[:4000]
        with self.lock:
            items = self.requests()
            if app_id:
                self.app(app_id)
            if match and match not in self.matches():
                raise StoreError("That posting is no longer in the list.")
            if kind == "message" and person not in self.read("people.json", {}):
                raise StoreError("Choose the person first, on the page People.")
            r = next((r for r in items if r["status"] == "open" and r["app"] == app_id and r["kind"] == kind and (r.get("match") or "") == match and (r.get("person") or "") == person and kind != "other"), None)
            if r:
                r["text"] = text or r["text"]
                r.pop("problem", None)
            else:
                r = {"id": "r-%s" % digest(now() + kind + app_id + match + person + text), "app": app_id, "kind": kind, "text": text, "created": now(), "status": "open", "answer": "", "done": ""}
                items.insert(0, r)
            r.update({"by": by} if by else {}, **{k: v for k, v in (("match", match), ("person", person)) if v})
            write_json(self.path("claude", "requests.json"), items[:200])
            return r

    def take_request(self, request_id, command=False):
        """Marks an open request as being done. None when somebody else took it a moment ago: the open app and a command can work side by side."""
        with self.lock:
            if any(r["id"] == request_id and r["status"] == "open" for r in self.requests()):
                return self.mark_request(request_id, status="working", problem="", again=0, since=int(time.time()), command=command)

    def mark_request(self, request_id, **values):
        with self.lock:
            items = self.requests()
            for r in items:
                if r["id"] == request_id:
                    r.update(values)
                    write_json(self.path("claude", "requests.json"), items)
                    return r
        raise StoreError("That request no longer exists.")

    def forget_problems(self, keep=False):
        """The model was changed, so what the earlier one could not do says nothing any more. With keep the new one does these requests, otherwise they wait for somebody."""
        with self.lock:
            items = self.requests()
            old = [r for r in items if r["status"] == "open" and r.get("problem")]
            for r in old:
                r["problem"] = ""
                if not keep:
                    r.pop("by", None)
            if old:
                write_json(self.path("claude", "requests.json"), items)

    def close_request(self, request_id, answer="", status="done", result="", changed=(), name=""):
        """answer is one or two sentences. result is a longer text to read, changed the parts of the application that have a new draft."""
        more = {k: v for k, v in (("result", str(result)[:30000]), ("changed", list(changed)), ("name", name)) if v}
        return self.mark_request(request_id, status=status, answer=str(answer)[:2000], done=now(), problem="", **more)

    # ------------------------------------------------------------ state, backups, snapshot
    def state(self):
        return self.read("state.json", {})

    def set_state(self, **values):
        with self.lock:
            s = self.state()
            s.update(values)
            write_json(self.path("state.json"), s)
            return s

    def backup(self, keep=14):
        """One zip a day with all text data (PDFs are left out, they can be made again)."""
        target = self.path("backups", today() + ".zip")
        if target.exists() or not self.exists():
            return None
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(".part")
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
            for f in self._text_files():
                z.write(f, f.relative_to(self.root).as_posix())
        try:
            os.replace(part, target)
        except OSError:
            return None
        for old in sorted(target.parent.glob("????-??-??.zip"))[:-keep]:
            try:
                old.unlink()
            except OSError:
                pass
        return target

    def _own_files(self):
        for f in sorted(self.root.rglob("*")):
            if f.is_file() and f.relative_to(self.root).parts[0] not in APART and not f.name.endswith((".tmp", ".part")):
                yield f

    def _text_files(self):
        return (f for f in self._own_files() if f.suffix in (".json", ".md", ".tex"))

    def export(self):
        """Everything in one zip, also the PDFs, to move to another computer. The key of a connected model stays here."""
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
            for f in self._own_files():
                z.write(str(f), f.relative_to(self.root).as_posix())
        return out.getvalue()

    def restore(self, data):
        """Unpacks an export or one of the daily backups, on a computer where the app has no data yet."""
        if self.exists():
            raise StoreError("This folder holds your data already. To replace it, close the app, rename the folder private, and start the app again.")
        wrong = "This is not a backup of this app. Choose the zip file that you downloaded in the settings."
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
            items = {i.filename.replace("\\", "/"): i for i in z.infolist() if not i.is_dir()}
            if "profile.json" not in items:
                raise StoreError(wrong)
            if len(items) > 30000 or sum(i.file_size for i in items.values()) > 2 * 1024 ** 3:
                raise StoreError("This file is too large.")
            json.loads(z.read(items["profile.json"]).decode("utf-8"))
            with self.lock:
                for name in sorted(items, key=lambda n: n == "profile.json"):  # the profile last: without it the folder still counts as empty
                    parts = name.split("/")
                    if parts[0] not in APART and all(p not in ("", ".", "..") and not re.search(r'[<>:"|?*\x00-\x1f]', p) for p in parts):
                        write_bytes(self.path(*parts), z.read(items[name]))
        except (zipfile.BadZipFile, ValueError, KeyError, RuntimeError, NotImplementedError, EOFError):
            raise StoreError(wrong)
        return self.profile()

    def stamp(self):
        """Changes whenever any file of the store changes."""
        parts = []
        for base, dirs, names in os.walk(self.root):
            dirs[:] = [d for d in dirs if base != str(self.root) or d not in APART]
            for n in names:
                if n.endswith((".tmp", ".part")) or n in (KEYS, CHAT):  # the page asks for the conversation by itself
                    continue
                try:
                    st = os.stat(os.path.join(base, n))
                    parts.append("%s:%d:%d" % (os.path.join(base, n), st.st_mtime_ns, st.st_size))
                except OSError:
                    continue
        return digest("\n".join(sorted(parts)))


# ---------------------------------------------------------------- helpers
STOP = {"intern", "interns", "internship", "summer", "start", "the", "and", "of", "for", "a", "an", "in", "to", "with", "program", "programme"}


SAME = {"engineering": "engineer", "engineers": "engineer", "development": "developer", "developers": "developer", "analytics": "analyst", "analysts": "analyst"}


def role_words(title):
    return " ".join(sorted({SAME.get(w, w) for w in norm(title).split() if not w.isdigit() and w not in STOP}))


def role_key(company, title, region=""):
    """Word order, years, filler words and "engineering" for "engineer" do not make a different role; the region does."""
    return norm(company), role_words(title), region


def known_role(line):
    """The same from a line that was kept for a posting you have seen, also when an earlier version wrote it."""
    company, title, region = (line.split("|") + ["", ""])[:3]
    return company, role_words(title), region


def safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name or "").replace("\\", "/").split("/")[-1]).strip(" .")
    if not name or name.startswith("."):
        raise StoreError("The file needs a name.")
    stem, ext = os.path.splitext(name)
    return stem[:100] + ext[:10]


def _move(src, dst):
    for attempt in range(5):
        try:
            os.replace(src, dst)
            return
        except OSError:
            time.sleep(0.1 * 2 ** attempt)
    shutil.move(str(src), str(dst))


def merge(base, extra):
    """extra over base; nested dicts are merged, everything else is replaced."""
    out = dict(base)
    for k, v in (extra or {}).items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def clean_app(fields):
    out = {}
    for k, v in (fields or {}).items():
        if k not in APP_FIELDS:
            continue
        if k == "status":
            if v not in STATUSES:
                raise StoreError("Unknown stage: %s" % v)
        elif k in DATES:
            v = str(v or "").strip()
            if v and not is_date(v):
                raise StoreError("Write the date as YYYY-MM-DD.")
        elif k in ("url", "mail"):
            v = str(v or "").strip()[:2000]
            if v and not re.match(r"^https?://", v):
                raise StoreError("A link must start with https://")
        elif k in ("letter", "fit", "form"):
            if v is not None and not isinstance(v, dict):
                raise StoreError("Unexpected value for %s." % k)
        elif k == "answers":
            if v is not None and not isinstance(v, list):
                raise StoreError("Save answers from a file: python -m app questions ID FILE")
            v = [_question(x) for x in v or [] if isinstance(x, dict)]
        elif k == "check":  # what a draft says and none of your sources does, until you have looked at it
            v = {p: [str(w)[:80] for w in words][:20] for p, words in v.items() if p in ("letter", "answers", "cv") and isinstance(words, list)} if isinstance(v, dict) else {}
        elif k == "checked":
            v = bool(v)
        else:
            v = str(v if v is not None else "").strip()[:8000 if k == "notes" else 600]
        out[k] = v
    return out


def _question(x):
    """A question of a form with its answer, and what the form said about it: where it goes, its options, whether it must be answered."""
    out = {"q": str(x.get("q") or "")[:500], "a": str(x.get("a") if x.get("a") is not None else "")[:8000]}
    for k, limit in (("name", 200), ("more", 400), ("by", 20)):
        if x.get(k):
            out[k] = str(x[k])[:limit]
    for k in ("must", "many", "date", "number", "self"):
        if x.get(k):
            out[k] = True
    if isinstance(x.get("options"), list) and x["options"]:
        out["options"] = [str(o)[:200] for o in x["options"]][:400]
    if isinstance(x.get("max"), int) and x["max"] > 0:
        out["max"] = x["max"]
    return out


def _text(value, limit=200):
    return re.sub(r"\s+", " ", str(value if value is not None else "")).strip()[:limit]


def _list(value, limit=60, most=120):
    items = value if isinstance(value, list) else re.split(r"[,;\n]", str(value or ""))
    return list(dict.fromkeys(x for x in (_text(v, limit) for v in items) if x))[:most]


def _number(value, low, high, name):
    if value in (None, ""):
        return None
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        raise StoreError("Write a number for %s." % name)


def clean_profile(p):
    """Checks what comes from the page or the command line. None stays None: save_profile() takes that entry away."""
    p = json.loads(json.dumps(p or {}))
    person, studies, search = p.get("person") or {}, p.get("studies") or {}, p.get("search") or {}
    for k in list(person):
        if k == "citizenship":
            person[k] = [places.canonical(x) for x in _list(person[k])]
        else:
            person[k] = _text(person[k])
            if k in ("linkedin", "github", "website") and person[k] and not re.match(r"^https?://", person[k]):
                person[k] = "https://" + person[k]
    if person.get("country"):
        person["country"] = places.canonical(person["country"])
    for k in ("from", "to"):
        v = (p.get("available") or {}).get(k)
        if v and not is_date(v):
            raise StoreError("Write the date as YYYY-MM-DD.")
    for k in ("skills", "skip_skills"):
        if k in p:
            p[k] = _list(p[k])
    if "languages" in p:
        p["languages"] = _list(p["languages"], most=20)
    if "inboxes" in p:
        known, p["inboxes"] = p["inboxes"], []
        for x in known or []:
            address = _text((x or {}).get("address") if isinstance(x, dict) else x, 200).lower()
            if not re.match(r"^[^\s@<>\"']+@[^\s@<>\"']+\.[a-z]{2,}$", address):
                raise StoreError("Write the address of the inbox, such as name@example.com.")
            if address not in [i["address"] for i in p["inboxes"]]:
                how = x.get("how") if isinstance(x, dict) else ""
                p["inboxes"].append({"address": address, "how": how if how in ("hand", "forward", "assistant") else "hand"})
    if "extra" in p:
        p["extra"] = [{"label": _text(x.get("label"), 80), "value": str(x.get("value") or "").strip()[:2000]} for x in p["extra"] or [] if isinstance(x, dict) and _text(x.get("label"))][:60]
    g = studies.get("graduation")
    if g and not re.match(r"^20\d\d-(0[1-9]|1[0-2])$", g):
        raise StoreError("Write the graduation month as YYYY-MM.")
    if studies.get("country"):
        studies["country"] = places.canonical(studies["country"])
    if "level" in studies and studies["level"] not in LEVELS:
        raise StoreError("Choose bachelor, master or phd as the level of your studies.")
    for k in ("year", "years"):
        if k in studies:
            studies[k] = _number(studies[k], 1, 12, "the year of study")
    if "goal_per_week" in p:
        p["goal_per_week"] = _number(p["goal_per_week"], 0, 99, "the weekly goal") or 0
    if "session_minutes" in p:
        p["session_minutes"] = _number(p["session_minutes"], 1, 180, "the length of a session") or 15
    for k, low, high in (("new_per_day", 1, 200), ("startups_per_day", 0, 200), ("min_score", 0, 99)):
        if k in search:
            search[k] = _number(search[k], low, high, "this setting")
            if search[k] is None:
                del search[k]
    if "season" in search:
        search["season"] = _number(search["season"], 0, 2100, "the year")
    keep = lambda v: None if v is None else fields.level(v)
    if isinstance(search.get("regions"), dict):
        search["regions"] = {places.canonical(k): keep(v) for k, v in search["regions"].items() if places.canonical(k)}
    if isinstance(search.get("roles"), dict):
        search["roles"] = {k: keep(v) for k, v in search["roles"].items() if k in fields.NAMES}
    if isinstance(search.get("words"), dict):
        search["words"] = {_text(k, 60): keep(v) for k, v in search["words"].items() if _text(k, 60)}
    if isinstance(search.get("positions"), dict):
        search["positions"] = {k: None if v is None else bool(v) for k, v in search["positions"].items() if k in fields.POSITION_NAMES}
    if "terms" in search:
        search["terms"] = [k for k, _ in fields.TERMS if k in {fields.term(t) for t in search["terms"] or []}]
    for k in ("skip_words", "skip_companies"):
        if k in search:
            search[k] = _list(search[k], 80, 300)
    if isinstance(p.get("auto"), dict):
        auto = p["auto"]
        p["auto"] = dict({k: bool(auto[k]) for k in ("saved", "cv") if auto.get(k) is not None}, **({} if auto.get("daily") in (None, "") else {"daily": _number(auto["daily"], 0, 20, "the postings per day")}))
    if isinstance(p.get("assistant"), dict):
        from .models import clean_choice
        p["assistant"] = clean_choice(p["assistant"])
    if isinstance(p.get("work"), dict):
        p["work"] = {places.canonical(k): None if v is None else {"ok": None if v.get("ok") is None else bool(v["ok"]), "right": _text(v.get("right"), 300), "sponsorship": _text(v.get("sponsorship"), 60)}
                     for k, v in p["work"].items() if places.canonical(k)}
    return p
