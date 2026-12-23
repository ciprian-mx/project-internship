import contextlib
import io
import json
import shutil
import socket
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest import mock

from app import __version__, models, postings, server
from app.demo import small_pdf
from app.server import App, make_server, running_at, take_over
from app.store import Store, StoreError
from tests.helpers import PROFILE, WithStore


class Running(WithStore):
    """The app on a port of its own, for the tests below."""

    def setUp(self):
        super().setUp()
        self.app = App(self.store)
        self.server = make_server(self.app, 18787, 200)
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]

    def ask(self, path, body=None, **headers):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(self.base + path, headers=headers, data=body if body is None or isinstance(body, bytes) else json.dumps(body).encode())
        try:
            with opener.open(req, timeout=10) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")

    def do(self, name, body=None):
        """What the page does: an action with the token. Returns the answer, or raises with the message."""
        status, text = self.ask("/api/" + name, {} if body is None else body, **{"X-Token": self.app.token})
        if status != 200:
            raise AssertionError("%s: %s" % (status, json.loads(text)["error"]))
        return json.loads(text)

    def all(self):
        return json.loads(self.ask("/api/all")[1])


class Server(Running):
    def test_page_and_data(self):
        status, page = self.ask("/")
        self.assertEqual(status, 200)
        self.assertIn(self.app.token, page)
        self.assertIn('"setup": false', self.ask("/api/all")[1])

    def test_only_the_app_itself_may_change_things(self):
        body = {"fields": {"company": "Acme"}}
        self.assertEqual(self.ask("/api/app_new", body)[0], 403)
        self.assertEqual(self.ask("/api/app_new", body, **{"X-Token": "wrong"})[0], 403)
        self.assertEqual(self.ask("/api/app_new", body, **{"X-Token": self.app.token, "Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.ask("/api/all", Host="evil.example")[0], 403)
        self.assertEqual(self.ask("/api/all", **{"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(self.store.app_ids(), [])
        self.assertEqual(self.ask("/api/app_new", body, **{"X-Token": self.app.token})[0], 200)
        self.assertEqual(self.store.app_ids(), ["acme"])

    def test_files_outside_are_out_of_reach(self):
        for path in ("/../profile.json", "/%2e%2e/%2e%2e/README.md", "/file/app/..%2f..%2fx/profile.json", "/file/cv/..%2fprofile.json", "/js/../../../README.md"):
            self.assertIn(self.ask(path)[0], (400, 404), path)

    def test_sent_and_undo(self):
        head = {"X-Token": self.app.token}
        self.store.create_app({"company": "Acme", "due": "2027-01-01"})
        answer = json.loads(self.ask("/api/sent", {"id": "acme", "date": "2026-12-22", "remind": True}, **head)[1])
        self.assertEqual((answer["app"]["applied"], answer["task"]["due"]), ("2026-12-22", "2027-01-05"))

    def test_a_newer_version_takes_over(self):
        port = self.server.server_address[1]
        self.app.stop = lambda: (self.server.shutdown(), self.server.server_close())
        self.assertEqual((running_at(port)["folder"], running_at(port)["version"]), (str(self.store.root), __version__))
        self.assertFalse(take_over(port, "wrong"))
        self.assertTrue(take_over(port, self.app.token))
        self.assertEqual(running_at(port), {})

    def test_you_know_better(self):
        head = {"X-Token": self.app.token}
        self.store.add_matches({"m1": {"company": "Acme", "title": "Software Intern", "region": "EU", "location": "Berlin", "url": "https://acme.example", "state": "closed", "found": "2026-12-22", "kind": "job",
                                       "fit": {"verdict": "closed", "why": ["Requires German"], "facts": {}}}})
        self.ask("/api/match", {"ids": ["m1"], "state": "new"}, **head)
        m = json.loads(self.ask("/api/all")[1])["matches"]["m1"]
        self.assertEqual((m["state"], m["fit"]["verdict"], m["fit"]["mine"]), ("new", "check", True))
        self.assertGreater(m["rated"]["total"], 30)

    def test_text_for_a_posting_the_app_cannot_read(self):
        head = {"X-Token": self.app.token}
        self.store.add_matches({"m1": {"company": "Acme", "title": "Software Intern", "region": "EU", "location": "Berlin", "url": "https://acme.example", "state": "new", "found": "2026-12-22", "kind": "job", "fit": {}}})
        text = "Requirements: you are pursuing a bachelor's degree and you write Python. " * 3
        self.assertEqual(self.ask("/api/match_text", {"id": "m1", "text": text}, **head)[0], 200)
        self.assertIn("bachelor's", json.loads(self.ask("/api/text?id=m1")[1])["text"])
        self.assertTrue(json.loads(self.ask("/api/all")[1])["matches"]["m1"]["rated"]["sure"])
        self.assertEqual(self.ask("/api/text?id=..%2f..%2fprofile")[0], 400)

    # ------------------------------------------------------------ the assistant
    def application(self):
        self.store.create_app({"company": "Acme", "role": "Intern"})
        self.store.save_posting("acme-intern", "We build ships.", "https://acme.example")
        return "acme-intern"

    def test_by_hand_with_any_chat(self):
        a = self.application()
        r = self.do("request", {"app": a, "kind": "letter", "text": "Short, please"})
        self.assertEqual((r["status"], r.get("by")), ("open", None))
        text = self.do("prompt", {"id": r["id"]})["text"]
        self.assertTrue("We build ships." in text and "Short, please" in text and "Nora" not in text)
        self.assertIn("AGENTS.md", self.do("prompt", {"id": r["id"], "folder": True})["text"])
        done = self.do("request_answer", {"id": r["id"], "text": "## Letter\nDear Acme team,\n\nYou build ships, and I have built three of them in a bottle for the model club.\n\n[name]\n## Note\nDone."})
        self.assertEqual((done["status"], done["changed"], done["answer"]), ("done", ["letter"], "Done."))
        self.assertIn("Nora-Lin Sample", self.store.letter(a)["text"])

    def test_with_a_connected_model(self):
        a = self.application()
        self.store.save_letter(a, "My own letter.")
        failed = self.do("request", {"app": a, "kind": "check"})["id"]
        self.store.mark_request(failed, by="model", problem="The key does not work.")
        with mock.patch.object(models, "names", return_value=["test-1"]), mock.patch.object(models, "ask", return_value="ready"):
            got = self.do("assistant", {"provider": "openai", "model": "", "key": "sk-test-secret"})
        self.assertEqual([(x["problem"], "by" in x) for x in self.store.requests()], [("", False)])
        self.do("request_close", {"id": failed})
        self.assertEqual((got["assistant"]["name"], got["assistant"]["model"], got["models"]), ("OpenAI", "gpt-6.2-sol" if "gpt-6.2-sol" in got["models"] else "test-1", ["test-1"]))
        with mock.patch.object(models, "ask", return_value="## Letter\nDear Acme team,\n\nYou build ships, and I have built three of them in a bottle for the model club.\n\n[name]"):
            r = self.do("request", {"app": a, "kind": "letter"})
            self.app.desk.thread and self.app.desk.thread.join(20)
        data = self.all()
        self.assertEqual({x["id"]: x["status"] for x in data["requests"]}, {r["id"]: "done", failed: "cancelled"})
        self.assertNotIn("sk-test-secret", json.dumps(data))
        old = json.loads(self.ask("/api/app?id=" + a)[1])["old_letters"]
        self.assertEqual([x["text"] for x in old], ["My own letter."])
        self.do("letter_restore", {"id": a, "name": old[0]["name"]})
        self.assertEqual(self.store.letter(a)["text"], "My own letter.")
        self.do("assistant_off")
        self.assertEqual((self.all()["assistant"]["provider"], models.key_of(self.store, "openai")), ("", ""))

    def test_try_again_after_a_problem(self):
        a = self.application()
        self.store.save_profile({"assistant": {"provider": "codex"}})
        with mock.patch.object(models, "ask", side_effect=models.Problem("Sign in first.")):
            r = self.do("request", {"app": a, "kind": "check"})
            self.app.desk.thread and self.app.desk.thread.join(20)
        self.assertEqual(self.all()["requests"][0]["problem"], "Sign in first.")
        with mock.patch.object(models, "ask", return_value="## Check\nYes, you can apply."):
            self.do("request_run", {"id": r["id"]})
            self.app.desk.thread and self.app.desk.thread.join(20)
        self.assertEqual(self.all()["requests"][0]["result"], "Yes, you can apply.")

    # ------------------------------------------------------------ links, dates, backups
    def test_a_link_fills_in_an_application(self):
        text = "Requirements: you are pursuing a bachelor's degree and you write Python. " * 3
        with mock.patch.object(postings, "read", return_value={"title": "Ship Intern", "location": "Kiel", "text": text, "deadline": "2027-02-01", "url": "https://jobs.lever.co/acme-boats/1"}):
            got = self.do("look_up", {"url": "https://jobs.lever.co/acme-boats/1"})
        self.assertEqual((got["company"], got["role"], got["location"]), ("Acme Boats", "Ship Intern", "Kiel"))
        a = self.do("app_new", {"fields": {k: got[k] for k in ("url", "company", "role", "location", "deadline")}, "text": got["text"]})
        self.assertEqual(a["fit"]["verdict"], "open")
        self.assertIn("bachelor's", self.store.posting(a["id"]))
        with mock.patch.object(postings, "read", side_effect=postings.Unreadable("no", "refused")):
            with self.assertRaisesRegex(AssertionError, "paste the text"):
                self.do("look_up", {"url": "https://example.com/1"})

    def test_calendar(self):
        self.store.create_app({"company": "Müller, Söhne; Co", "role": "Praktikum im Bereich Schiffbau und Meerestechnik in Warnemünde", "deadline": "2099-01-31", "next": "Send it\nsoon"})
        self.store.create_app({"company": "Old", "deadline": "2001-01-31"})
        status, text = self.ask("/api/calendar")
        self.assertEqual((status, text.count("BEGIN:VEVENT")), (200, 1))
        self.assertIn("DTSTART;VALUE=DATE:20990131\r\nDTEND;VALUE=DATE:20990201", text)
        self.assertTrue(all(len(x.encode()) <= 75 for x in text.split("\r\n")))
        self.assertIn("SUMMARY:Deadline: Müller\\, Söhne\\; Co\\, Praktikum", text.replace("\r\n ", ""))

    def test_moving_to_another_computer(self):
        self.application()
        self.store.add_cv("CV.pdf", small_pdf(["Nora"]))
        models.save_key(self.store, "openai", "sk-test")
        self.store.backup()
        data = self.store.export()
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        self.assertIn("cvs/CV.pdf", names)
        self.assertFalse([n for n in names if n.startswith(("backups", "trash", ".cache", "keys"))])
        with self.assertRaises(StoreError):
            self.store.restore(data)  # there is data already
        fresh = Store(tempfile.mkdtemp(prefix="internship-test-"))
        self.addCleanup(shutil.rmtree, str(fresh.root), True)
        fresh.restore(data)
        self.assertEqual((fresh.profile()["person"], fresh.app_ids(), len(fresh.cvs())), (self.store.profile()["person"], ["acme-intern"], 1))

    def test_a_strange_backup(self):
        fresh = Store(tempfile.mkdtemp(prefix="internship-test-"))
        self.addCleanup(shutil.rmtree, str(fresh.root), True)
        box = io.BytesIO()
        with zipfile.ZipFile(box, "w") as z:
            for name, text in (("profile.json", "{}"), ("../outside.txt", "x"), ("applications/../../outside.txt", "x"), ("C:/outside.txt", "x"), ("keys.json", "{}"), ("cvs/ok.pdf", "x")):
                z.writestr(name, text)
        fresh.restore(box.getvalue())
        self.assertEqual(sorted(p.relative_to(fresh.root).as_posix() for p in Path(fresh.root).rglob("*") if p.is_file()), ["cvs/ok.pdf", "profile.json"])
        self.assertFalse((Path(fresh.root).parent / "outside.txt").exists())
        for bad in (b"", b"PK nonsense", box.getvalue()[:60]):
            with self.assertRaises(StoreError):
                Store(str(fresh.root) + "-x").restore(bad)


class Errors(unittest.TestCase):
    def test_a_browser_that_leaves_is_not_an_error(self):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            for e in (ConnectionResetError(10054, "closed"), BrokenPipeError(), ValueError("odd")):
                try:
                    raise e
                except Exception:
                    server.Server.handle_error(None, None, None)
        self.assertEqual(said.getvalue(), "A request failed: ValueError: odd\n")

    def test_many_connections_at_once(self):
        s, lines = server.Server(("127.0.0.1", 0), server.http.server.BaseHTTPRequestHandler), []
        try:
            for _ in range(40):  # nobody has answered the first one yet
                lines.append(socket.create_connection(s.server_address, timeout=2))
        finally:
            for x in lines + [s.socket]:
                x.close()
        self.assertEqual(len(lines), 40)


class FirstStart(Running):
    """Before there is a profile."""

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.root)
        self.assertFalse(self.store.exists())

    def test_from_a_cv_to_a_profile(self):
        self.assertTrue(self.all()["setup"])
        cv = small_pdf(["Nora-Lin Sample", "nora@example.com | +34 600 000 000 | Valencia, Spain", "", "Education", "Example University, Bachelor of Computer Science, 09/2024 - 07/2028", "", "Skills", "Python, SQL, Git"])
        got = self.do("upload?to=resume&name=cv.pdf", cv)
        self.assertEqual((got["person"]["first_name"], got["person"]["email"], got["studies"]["graduation"]), ("Nora-Lin", "nora@example.com", "2028-07"))
        self.assertIn("Python", got["skills"])
        self.assertFalse(self.store.exists())  # reading keeps nothing
        self.assertEqual(self.do("resume_text", {"text": "Nora-Lin Sample\nnora@example.com\nSkills\nPython, SQL"})["person"]["last_name"], "Sample")
        with self.assertRaisesRegex(AssertionError, "PDF"):
            self.do("upload?to=resume&name=cv.png", b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 3)
        self.do("setup", {"profile": PROFILE})
        self.assertEqual(self.do("upload?to=cv&name=cv.pdf", cv)["name"], "cv.pdf")
        self.assertTrue(self.do("upload?to=cv&name=cv.docx", b"word")["source"])
        data = self.all()
        self.assertEqual((data["setup"], len(data["cvs"]), data["cv_sources"]), (False, 1, ["cv.docx"]))
        self.assertTrue(data["rights"]["EU"]["ok"])
        self.assertIn("boards", [x["id"] for x in data["sources"]["list"]])

    def test_from_a_backup(self):
        other = Store(tempfile.mkdtemp(prefix="internship-test-"))
        self.addCleanup(shutil.rmtree, str(other.root), True)
        other.create(PROFILE)
        self.do("upload?to=backup&name=backup.zip", other.export())
        self.assertFalse(self.all()["setup"])


class Demo(Running):
    def test_the_demo_connects_to_nothing(self):
        self.app.demo = True
        for name, body in (("assistant", {"provider": "codex"}), ("look_up", {"url": "https://example.com"}), ("follow", {"url": "https://example.com"}), ("search", {})):
            with self.assertRaisesRegex(AssertionError, "demo", msg=name):
                self.do(name, body)


if __name__ == "__main__":
    unittest.main()
