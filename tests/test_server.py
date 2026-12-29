import base64
import contextlib
import io
import json
import os
import shutil
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest import mock

from app import __version__, documents, folder, models, paths, postings, search, server
from app.demo import small_pdf
from app.server import App, make_server, running_at, take_over
from app.store import Store, StoreError
from tests.helpers import PROFILE, WithStore
from tests.test_forms import FORM

ONE = b"%PDF-1.4 /Type /Page %%EOF"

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
        patch = mock.patch.object(documents, "print_pdf", return_value=ONE)  # no browser needed
        self.printed = patch.start()
        self.addCleanup(patch.stop)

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

    def test_a_sending_session(self):
        self.store.add_matches({"m1": {"company": "Quay", "title": "ML Intern", "state": "saved", "app": "quay-ml-intern", "posted": "2026-12-01", "found": "2026-12-02"}})
        for name in ("Acme", "Quay"):
            self.store.create_app({"company": name, "role": "ML Intern", "cv": "General.pdf", "deadline": "2020-01-01" if name == "Acme" else ""})
        d = self.all()
        self.assertEqual(d["session"], {"ready": ["quay-ml-intern"], "nearly": [], "old": [["acme-ml-intern", "The deadline has passed"]]})
        self.assertEqual({a["id"]: a["posted"] for a in d["apps"]}, {"acme-ml-intern": "", "quay-ml-intern": "2026-12-01"})  # an application from an earlier version finds its posting
        self.do("session", {"sent": 3, "minutes": 14})
        self.assertEqual([(x["sent"], x["minutes"]) for x in self.do("session", {"sent": 1, "minutes": 5}) and self.all()["state"]["sessions"]], [(1, 5), (3, 14)])

    def test_a_newer_version_takes_over(self):
        server = make_server(self.app, 20000 + os.getpid() % 9000, 200)  # a port that no other test takes over in the meantime
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        self.app.stop = lambda: (server.shutdown(), server.server_close())
        self.assertEqual((running_at(port)["folder"], running_at(port)["version"]), (str(self.store.root), __version__))
        self.assertFalse(take_over(port, "wrong"))
        self.assertTrue(take_over(port, self.app.token))
        self.assertEqual(running_at(port), {})

    def test_changes_right_after_each_other(self):
        """The saved postings are judged with the last profile, however long the first round takes."""
        seen, go = [], threading.Event()
        with mock.patch.object(search, "refresh", side_effect=lambda store, profile, everything: (seen.append(profile["search"]["season"]), go.wait(5))):
            for season in (2028, 2029, 2030):
                self.do("profile", {"changes": {"search": {"season": season}}})
            go.set()
            self.assertTrue(self.wait(lambda: not self.app.judge))
        self.assertEqual((seen[-1], len(seen) < 4), (2030, True))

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
        self.assertEqual((done["status"], done["changed"], done["answer"]), ("done", ["letter", "pdf"], "Done."))
        self.assertIn("Nora-Lin Sample", self.store.letter(a)["text"])
        self.assertEqual(self.all()["apps"][0]["pdf"], "ready")

    def test_with_a_connected_model(self):
        a = self.application()
        self.store.save_letter(a, "My own letter.")
        failed, wanted, other = [self.do("request", {"app": a, "kind": k, "text": "Please"})["id"] for k in ("check", "interview", "other")]
        self.store.mark_request(failed, by="model", problem="The key does not work.")
        with mock.patch.object(models, "names", return_value=["test-1"]), mock.patch.object(models, "ask", return_value="ready"):
            got = self.do("assistant", {"provider": "openai", "model": "", "key": "sk-test-secret", "then": [wanted]})
            self.assertTrue(self.wait(lambda: not self.app.desk.view().get("request") and [x["status"] for x in self.store.requests()].count("done") == 2))
        # what had failed and what you were about to leave to it goes on, the rest waits for you
        self.assertEqual({x["id"]: (x["status"], x.get("by")) for x in self.store.requests()}, {failed: ("done", "model"), wanted: ("done", "model"), other: ("open", None)})
        self.do("request_close", {"id": other})
        self.assertEqual((got["assistant"]["name"], got["assistant"]["model"], got["models"]), ("OpenAI", "gpt-6.2-sol" if "gpt-6.2-sol" in got["models"] else "test-1", ["test-1"]))
        with mock.patch.object(models, "ask", return_value="## Letter\nDear Acme team,\n\nYou build ships, and I have built three of them in a bottle for the model club.\n\n[name]"):
            r = self.do("request", {"app": a, "kind": "letter"})
            self.app.desk.thread and self.app.desk.thread.join(20)
        data = self.all()
        self.assertEqual({x["id"]: x["status"] for x in data["requests"] if x["id"] not in (failed, wanted)}, {r["id"]: "done", other: "cancelled"})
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

    # ------------------------------------------------------------ what happens by itself
    MATCH = {"company": "Acme", "title": "ML Intern", "region": "EU", "location": "Berlin, Germany", "url": "https://job-boards.greenhouse.io/acme/jobs/12345", "state": "new", "found": "2026-12-22", "kind": "job", "fit": {}}
    READ = {"title": "ML Intern", "location": "Berlin", "text": "We build ships. You are pursuing a bachelor's degree.", "deadline": ""}

    def wait(self, true):
        for _ in range(200):
            if true():
                return True
            time.sleep(0.05)
        return False

    def test_a_saved_posting_is_prepared(self):
        self.store.add_matches({"m1": self.MATCH, "m2": dict(self.MATCH, company="Birch", url="https://birch.example/2"), "m3": dict(self.MATCH, company="Cedar", url="https://cedar.example/3")})
        with mock.patch.object(postings, "read", return_value=self.READ), mock.patch.object(postings, "_json", return_value=FORM):
            a = self.do("match_save", {"id": "m1"})["id"]  # nobody can write: the app does what needs no assistant
            self.assertTrue(self.wait(lambda: self.store.app(a).get("form")))
            self.assertEqual((self.store.requests(), [x["a"] for x in self.store.app(a)["answers"]]), ([], ["Yes", "", ""]))
            self.store.save_profile({"assistant": {"provider": "claude_code"}, "auto": {"saved": False}})
            self.do("match_save", {"id": "m2"})
            self.assertEqual(self.store.requests(), [])  # you did not want that
            self.store.save_profile({"auto": {"saved": True}})
            with mock.patch.object(models, "ask", return_value="## Letter\nDear Cedar team,\n\nYou build ships, and I have built three of them in a bottle for the model club.\n\n[name]\n## Note\nHere is your letter."):
                c = self.do("match_save", {"id": "m3"})["id"]
                self.assertTrue(self.wait(lambda: self.store.requests()[0]["status"] == "done"))
                self.do("match_save", {"id": "m3"})  # twice is once
        self.assertEqual([(r["app"], r["kind"], r["by"]) for r in self.store.requests()], [(c, "prepare", "model")])
        self.assertIn("Nora-Lin_Sample_Cover_Letter.pdf", [f["name"] for f in self.store.files(c)])

    def test_the_bookmark_brings_the_questions(self):
        a = self.application()
        found = [{"q": "Why us?", "must": True, "name": "q1"}, {"q": "Do you need a visa for Spain?", "options": ["Yes", "No"], "name": "q2"}, {"q": "I agree to the privacy policy", "agree": True}, {"q": "Cover letter", "file": True}, "nonsense"]
        got = self.do("form", {"id": a, "found": found, "system": "Ashby"})
        self.assertEqual(([(x["q"], x["a"]) for x in got["answers"]], got["form"]["letter"], got["form"]["yours"], got["form"]["system"]), ([("Why us?", ""), ("Do you need a visa for Spain?", "No")], "yes", ["I agree to the privacy policy"], "Ashby"))
        got = self.do("form", {"id": a, "found": [{"q": "Second page?"}], "system": "Ashby"})  # the next page of the same form
        self.assertEqual(([x["q"] for x in got["answers"]], got["form"]["letter"], got["form"]["yours"]), (["Second page?", "Why us?", "Do you need a visa for Spain?"], "yes", ["I agree to the privacy policy"]))
        got = self.do("form", {"id": a, "found": [{"q": "When can you start?", "date": True}, {"q": "Until when are you free?", "more": "DD/MM/YYYY"}, {"q": "In one line", "max": 80}]})
        self.assertEqual([(x["a"], x.get("max")) for x in got["answers"][:3]], [("2027-07-05", None), ("03/10/2027", None), ("", 80)])
        with self.assertRaisesRegex(AssertionError, "bookmark"):
            self.do("form", {"id": a})

    def test_a_posting_that_you_bring_yourself(self):
        text = "We look for a student who trains small models with us. You are enrolled in a bachelor's program and write Python. Please apply by 31 January 2099."
        a = self.do("app_new", {"fields": {"company": "Acme", "role": "ML Intern", "location": "Berlin, DE", "url": "https://acme.example/jobs/1"}, "text": text})
        self.assertEqual((a["deadline"], a["fit"]["verdict"]), ("2099-01-31", "open"))
        self.store.update_app(a["id"], {"deadline": "2099-01-20"})
        self.assertEqual(self.do("posting", {"id": a["id"], "text": text})["deadline"], "2099-01-20")  # yours stays

    def test_everything_that_is_not_begun(self):
        first, second = self.application(), self.store.create_app({"company": "Birch", "role": "Intern", "letter": {"title": "Cover letter"}, "deadline": "2099-01-01"})["id"]
        self.store.update_app(first, {"letter": {"title": "Cover letter"}})
        self.assertEqual(self.all()["unprepared"], [second, first])
        self.assertEqual(self.do("prepare_all", {"ids": [first]})["count"], 1)
        self.assertEqual(self.do("prepare_all")["count"], 1)
        self.assertEqual([r["app"] for r in self.store.requests()], [second, first])
        self.assertEqual((self.do("prepare_all")["count"], self.all()["unprepared"]), (0, []))
        self.do("sent", {"id": first, "date": "2026-12-22"})
        self.assertEqual({r["app"]: r["status"] for r in self.store.requests()}, {first: "cancelled", second: "open"})

    def test_everything_waits_for_your_sign_in(self):
        a = self.application()
        self.store.save_profile({"assistant": {"provider": "claude_code"}})
        with mock.patch.object(models, "ask", side_effect=models.Problem("You are not signed in to Claude.", sign_in=True)):
            self.do("request", {"app": a, "kind": "check"})
            self.app.desk.thread and self.app.desk.thread.join(20)
        desk = json.loads(self.ask("/api/stamp")[1])["desk"]
        self.assertEqual((desk["paused"], desk["sign_in"]), ("You are not signed in to Claude.", True))
        with mock.patch.object(models, "ask", return_value="## Check\nYes, you can apply."):
            self.do("desk_go")
            self.assertTrue(self.wait(lambda: self.store.requests()[0]["status"] == "done"))
        self.assertEqual(self.all()["desk"], {"paused": "", "sign_in": False, "again": False})

    def test_a_pasted_text_sets_a_waiting_request_going(self):
        a = self.store.create_app({"company": "Acme", "role": "Intern"})["id"]
        self.store.save_profile({"assistant": {"provider": "claude_code"}})
        with mock.patch.object(models, "ask", return_value="## Check\nYes, you can apply.") as asked:
            self.do("request", {"app": a, "kind": "check"})
            self.app.desk.thread and self.app.desk.thread.join(20)
            self.assertIn("paste the text", self.store.requests()[0]["problem"])
            self.assertEqual(asked.call_count, 0)
            self.do("posting", {"id": a, "text": "We build ships and look for an intern."})
            self.assertTrue(self.wait(lambda: self.store.requests()[0]["status"] == "done"))

    def test_your_own_changes_to_an_adapted_cv(self):
        a = self.application()
        self.assertEqual(self.do("cv_text", {"id": a, "text": "## Projects\r\n### Boat | 2026\r\n- Swims\r\n## Skills\r\nPython"})["pages"], 1)
        one = json.loads(self.ask("/api/app?id=" + a)[1])
        self.assertEqual((one["cv_text"], one["own_cv"], one["app"]["cv"], [f["name"] for f in one["files"]]), ("## Projects\n### Boat | 2026\n- Swims\n## Skills\nPython", True, "own", ["Nora-Lin_Sample_CV.pdf", "posting.txt"]))
        self.assertIn("<h2>Projects</h2>", self.ask("/print?id=%s&what=cv" % a)[1])

    def test_everything_for_the_form_in_one_piece(self):
        a = self.store.create_app({"company": "Acme", "role": "Intern", "url": "https://jobs.lever.co/acme/01234567-89ab-cdef-0123-456789abcdef", "letter": {"title": "Cover letter"},
                                   "answers": [{"q": "Why us?", "a": "Because of the boats.", "name": "q1"}, {"q": "A project?", "a": "I built [name it].", "name": "q2"}, {"q": "Your team?", "a": "The one at {company}.", "name": "q3"}, {"q": "Anything else?", "a": ""}]})["id"]
        self.store.add_cv("CV.pdf", small_pdf(["Nora"]))
        self.do("app", {"id": a, "changes": {"cv": "CV.pdf"}})
        self.assertEqual(self.all()["apps"][0]["pack"], ["Nora-Lin_Sample_CV.pdf"])
        self.store.save_letter(a, "Dear team,\n\nI built [name one thing you built].")
        got = json.loads(self.ask("/api/package?id=" + a)[1])
        self.assertEqual((got["internship"], got["app"], got["company"], got["you"]["full_name"], got["letter"]), (1, a, "Acme", "Nora-Lin Sample", ""))  # what has a gap stays here
        self.assertEqual([(x["name"], x["a"]) for x in got["answers"]], [("q1", "Because of the boats."), ("q3", "The one at Acme.")])
        self.assertEqual([(x["q"], x["a"]) for x in got["waiting"]], [("A project?", ""), ("Anything else?", "")])
        self.assertEqual([(f["kind"], f["name"]) for f in got["files"]], [("cv", "Nora-Lin_Sample_CV.pdf")])
        self.store.save_letter(a, "Dear team,\n\nI built a boat.")
        self.do("letter_pdf", {"id": a})
        got = json.loads(self.ask("/api/package?id=" + a)[1])
        self.assertEqual((got["letter"], [f["kind"] for f in got["files"]], base64.b64decode(got["files"][1]["data"])), ("Dear team,\n\nI built a boat.", ["cv", "letter"], ONE))
        one, card = json.loads(self.ask("/api/app?id=" + a)[1]), self.all()["apps"][0]
        self.assertEqual((one["readable"], one["no_ai"], card["form_url"][-6:], card["pack"]), (True, "", "/apply", ["Nora-Lin_Sample_Cover_Letter.pdf", "Nora-Lin_Sample_CV.pdf"]))
        self.assertEqual(self.ask("/api/package?id=nobody")[0], 400)

    def test_the_folder_to_upload_from(self):
        a, b = (self.store.create_app({"company": c, "role": "Intern"})["id"] for c in ("Acme", "Boats"))
        look = lambda i: json.loads(self.ask("/api/app?id=" + i)[1])["upload"]
        with mock.patch.object(folder, "show") as shown:
            with self.assertRaisesRegex(AssertionError, "There is no file to upload yet"):
                self.do("show", {"id": a})
            self.store.add_cv("CV.pdf", small_pdf(["Nora"]))
            for i in (a, b):
                self.do("app", {"id": i, "changes": {"cv": "CV.pdf"}})
            got = self.do("show", {"id": a, "open": False})
            self.assertEqual(([f["name"] for f in got["files"]], got["here"], shown.call_count), (["Nora-Lin_Sample_CV.pdf"], True, 0))
            self.assertEqual((look(a)["here"], look(b)["here"], Path(look(b)["path"])), (True, False, self.store.path("upload")))
            self.do("show", {"id": b})
            self.do("show", {"cv": "CV.pdf"})
            self.do("show", {})
            with self.assertRaisesRegex(AssertionError, "no longer exists"):
                self.do("show", {"cv": "gone.pdf"})
        self.assertEqual([Path(c[0][0]) for c in shown.call_args_list], [self.store.path("upload", "Nora-Lin_Sample_CV.pdf"), self.store.path("cvs", "CV.pdf"), self.store.root])
        self.assertEqual((look(a)["here"], look(b)["here"]), (False, True))
        self.store.save_letter(a, "Dear team,\n\nI built a boat.")
        self.do("app", {"id": a, "changes": {"letter": {"title": "Cover letter"}}})
        self.do("show", {"id": a, "open": False})
        self.do("letter_pdf", {"id": a})
        self.assertEqual([f["name"] for f in look(a)["files"]], ["Nora-Lin_Sample_CV.pdf", "Nora-Lin_Sample_Cover_Letter_Acme.pdf"])
        self.assertTrue(self.store.path("upload", "Nora-Lin_Sample_Cover_Letter_Acme.pdf").is_file())  # it holds this application, so the new letter comes by itself
        own = [g for g in json.loads(self.ask("/api/app?id=" + a)[1])["sheet"] if g.get("kind") == "own"]
        self.assertEqual([(r["label"], r["value"]) for r in own[0]["rows"]], [("Cover letter, as text", "Dear team,\n\nI built a boat.")])  # for a form with a field instead of a file

    def test_who_could_do_it_on_this_computer(self):
        with mock.patch.object(models, "program", lambda p: "/bin/x" if p == "antigravity" else ""), mock.patch.dict(models._hands, time=0):
            self.assertEqual(self.all()["hands"], ["antigravity"])
            self.app.demo = True
            self.assertEqual(self.all()["hands"], [])

    def test_a_letter_you_change_gets_its_pdf(self):
        a = self.application()
        self.store.update_app(a, {"letter": {"title": "Cover letter"}})
        self.app.printer.wait = 0
        self.do("letter", {"id": a, "text": "Dear team,\n\nI built a boat."})
        self.assertTrue(self.wait(lambda: self.all()["apps"][0]["pdf"] == "ready"))

    def test_signing_in_happens_outside_the_app(self):
        with mock.patch.object(models, "program", return_value=""):
            self.assertEqual(self.do("signed_in", {"provider": "claude_code"}), {"there": False, "signed_in": False})
            with self.assertRaisesRegex(AssertionError, "not installed"):
                self.do("sign_in", {"provider": "claude_code"})
        with mock.patch.object(models, "program", return_value="/bin/claude"), mock.patch.object(models, "open_terminal", return_value=True) as opened, mock.patch.object(models, "signed_in", return_value=True):
            self.do("sign_in", {"provider": "claude_code"})
            self.assertEqual(self.do("signed_in", {"provider": "claude_code"}), {"there": True, "signed_in": True})
        self.assertEqual(opened.call_args[0][0], ["/bin/claude", "auth", "login"])
        with self.assertRaisesRegex(AssertionError, "key"):
            self.do("sign_in", {"provider": "openai"})

    def test_an_assistant_that_works_beside_you(self):
        a = self.store.create_app({"company": "50% & \"Co\"", "role": "Intern"})["id"]
        r = self.do("request", {"app": a, "kind": "fill"})
        with mock.patch.object(models, "program", lambda p: "/bin/claude" if p == "claude_code" else ""), mock.patch.object(models, "open_terminal", return_value=True) as opened:
            self.assertEqual(self.do("hand", {"id": r["id"]})["name"], "Claude")
        cmd, folder = opened.call_args[0][:2]
        self.assertEqual((cmd[:2], str(folder)), (["/bin/claude", "--chrome"], str(paths.ROOT)))
        self.assertTrue("Stop before the last button" in cmd[2] and "50 percent & 'Co'" in cmd[2])
        self.assertFalse([c for c in '"%\n' if c in cmd[2]])
        with mock.patch.object(models, "program", return_value=""), self.assertRaisesRegex(AssertionError, "Copy the task"):
            self.do("hand", {"id": r["id"]})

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
        a = self.store.create_app({"company": "Acme"})["id"]
        for name, body in (("assistant", {"provider": "codex"}), ("look_up", {"url": "https://example.com"}), ("follow", {"url": "https://example.com"}), ("search", {}), ("sign_in", {"provider": "codex"}), ("hand", {"kind": "read"}), ("form", {"id": a})):
            with self.assertRaisesRegex(AssertionError, "demo", msg=name):
                self.do(name, body)


class Chat(Running):
    """The agent over the web, as the page uses it. What it can do is tested in test_tools.py and test_agent.py."""

    def setUp(self):
        super().setUp()
        self.store.add_matches({"m1": Server.MATCH, "m2": dict(Server.MATCH, company="Birch", fit={"verdict": "open", "why": [], "facts": {}, "quote": ""})})

    def done(self):
        self.assertTrue(self.wait(lambda: not self.app.agent.thread))
        return json.loads(self.ask("/api/chat")[1])

    wait = Server.wait

    def test_an_order_and_its_way_back(self):
        self.assertEqual(self.ask("/api/chat", {"ready": "bare"})[0], 403)  # another page cannot give orders
        self.assertEqual(json.loads(self.ask("/api/chat")[1])["messages"], [])
        self.assertEqual(self.do("chat", {"ready": "bare", "at": "#/find"})["messages"][0]["text"], "Remove everything without details")
        chat = self.done()
        slip = chat["messages"][-1]["did"][0]
        self.assertEqual((slip["names"], self.store.matches()["m1"]["state"], chat["busy"]), (["Acme, ML Intern"], "dismissed", False))
        self.assertEqual(self.do("chat_undo", {"id": slip["id"]}), {"undone": "1 posting set aside", "stays": ""})
        self.assertEqual((self.store.matches()["m1"]["state"], self.done()["messages"][-1]["did"][0]["undone"]), ("new", True))
        with self.assertRaisesRegex(AssertionError, "400: This was taken back already"):
            self.do("chat_undo", {"id": slip["id"]})
        self.assertEqual(self.do("chat_clear")["messages"], [])

    def test_what_the_page_looks_at(self):
        before = json.loads(self.ask("/api/stamp")[1])
        self.assertEqual((before["agent"]["busy"], self.all()["agent"]), (False, before["agent"]))
        self.do("chat", {"ready": "best"})
        self.done()
        after = json.loads(self.ask("/api/stamp")[1])
        self.assertEqual((after["stamp"], after["agent"]["rev"] == before["agent"]["rev"]), (before["stamp"], False))  # only the chat is loaded again

    def test_with_a_connected_model(self):
        with self.assertRaisesRegex(AssertionError, "400: Nobody can read this yet"):
            self.do("chat", {"text": "remove Birch"})
        self.store.save_profile({"assistant": {"provider": "claude_code"}})
        with mock.patch.object(models, "ask", side_effect=[models.Problem("Sign in first.", sign_in=True), '{"say": "Birch is gone.", "do": [{"tool": "remove", "company": "Birch"}], "done": true}']):
            self.do("chat", {"text": "remove Birch"})
            self.assertEqual(self.done()["messages"][-1]["problem"], "Sign in first.")
            self.do("chat_again")
            self.assertEqual(self.done()["messages"][-1]["text"], "Birch is gone.")
        self.assertEqual(self.do("chat_stop")["busy"], False)
        self.assertEqual(self.store.matches()["m2"]["state"], "dismissed")


class Emails(Running):
    EMAIL = "From: Fathom Grid <jobs@fathomgrid.example>\nTo: nora@uni.example\nSubject: Coding test\n\nHi Nora-Lin,\nplease complete our coding assessment within 7 days. It takes 90 minutes."

    def setUp(self):
        super().setUp()
        self.store.save_profile({"inboxes": [{"address": "nora@uni.example"}]})
        self.id = self.store.create_app({"company": "Fathom Grid", "role": "Backend Intern", "status": "applied"})["id"]

    def test_pasted_saved_and_undone(self):
        before = self.store.snapshot(self.id)
        page = '<p>Hi, <a href="https://www.hackerrank.example/test/1">Start the test</a></p>'
        x = self.do("mail_read", {"text": self.EMAIL, "html": page})
        self.assertEqual(("test", self.id, "nora@uni.example", "https://www.hackerrank.example/test/1", "90 minutes"), (x["kind"], x["app"], x["inbox"], x["link"], x["length"]))
        self.assertEqual(before, self.store.snapshot(self.id))
        r = self.do("mail", {k: v for k, v in x.items() if k != "text"})
        a = next(a for a in self.all()["apps"] if a["id"] == self.id)
        self.assertEqual(("oa", "nora@uni.example", x["due"]), (a["status"], a["inbox"], a["due"]))
        self.assertNotIn("back", r)
        self.do("mail_undo", {"undo": r["undo"]})
        now = self.store.snapshot(self.id)
        self.assertEqual((before["app"], before["tasks"]), (now["app"], now["tasks"]))
        with self.assertRaises(AssertionError):  # only once
            self.do("mail_undo", {"undo": r["undo"]})

    def test_a_file_and_a_new_company(self):
        data = ("From: Quarry Robotics <jobs@quarry.example>\r\nSubject: Thank you for applying to Quarry Robotics\r\nMIME-Version: 1.0\r\nContent-Type: text/plain\r\n\r\nWe have received your application for the Data Intern position.").encode()
        status, text = self.ask("/api/upload?to=mail&name=x.eml", data, **{"X-Token": self.app.token})
        x = json.loads(text)
        self.assertEqual((200, "", "Quarry Robotics", "Data Intern"), (status, x["app"], x["company"], x["role"]))
        r = self.do("mail", x)
        self.assertTrue(r["new"])
        self.do("mail_undo", {"undo": r["undo"]})
        self.assertNotIn(r["id"], self.store.app_ids())

    def test_sent_in_the_meantime(self):
        wish = self.store.create_app({"company": "Tern Compute", "role": "Research Intern"})["id"]
        asked = self.store.add_request("letter", wish)["id"]
        self.do("mail", {"kind": "received", "app": wish, "date": "2026-12-01"})
        self.assertEqual(("applied", "2026-12-01"), (self.store.app(wish)["status"], self.store.app(wish)["applied"]))
        self.assertEqual("cancelled", next(r["status"] for r in self.store.requests() if r["id"] == asked))

    def test_the_inboxes(self):
        self.assertEqual(["nora@uni.example"], self.all()["look"])
        self.do("inbox", {"address": "nora@uni.example"})
        self.assertEqual([], self.all()["look"])
        self.do("inbox", {"address": "nora@uni.example", "day": ""})
        self.assertEqual(["nora@uni.example"], self.all()["look"])
        x = json.loads(self.ask("/api/mail")[1])
        self.assertEqual(("nora@example.com", "nora@uni.example"), (x["main"], x["inboxes"][0]["address"]))


if __name__ == "__main__":
    unittest.main()
