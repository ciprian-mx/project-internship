import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from app import __main__ as cli, models, search
from app.store import StoreError
from app.util import Crew
from tests.helpers import WithStore


class CommandLine(WithStore):
    def run_app(self, *argv):
        out = io.StringIO()
        with mock.patch.object(cli, "Store", return_value=self.store), contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(list(argv)), 0)
        return out.getvalue()

    def test_the_words_that_other_programs_rely_on(self):
        self.run_app("new", "company=Acme", "role=Intern", "status=applied", "applied=2027-01-10")
        self.run_app("update", "acme-intern", "status=oa", "due=2099-01-01", "next=Online test", "--log", "Invitation came")
        self.run_app("state", "mail=2027-01-11")
        self.assertEqual(json.loads(self.run_app("list", "--json"))[0]["next"], "Online test")
        self.assertIn("Last look at the mail: 2027-01-11", self.run_app("status"))
        self.assertIn("Invitation came", [x["t"] for x in self.store.app("acme-intern")["log"]])

    def test_a_demo_leaves_nothing_behind(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, age in (("internship-demo-old", 90000), ("internship-demo-open", 60), ("something-else", 90000)):
                (Path(folder) / name).mkdir()
                os.utime(str(Path(folder) / name), (time.time() - age,) * 2)
            made = subprocess.run([sys.executable, "-c", "from app import demo; print(demo.make().is_dir())"], env=dict(os.environ, TEMP=folder, TMP=folder, TMPDIR=folder),
                                  cwd=str(Path(cli.__file__).parent.parent), stdout=subprocess.PIPE, universal_newlines=True)
            self.assertEqual((made.returncode, made.stdout.strip()), (0, "True"))
            self.assertEqual(sorted(x.name for x in Path(folder).iterdir()), ["internship-demo-open", "something-else"])  # its own folder and the old one are gone

    def test_a_request_from_start_to_end(self):
        self.store.create_app({"company": "Acme"})
        r = self.store.add_request("check", "acme", "Can I start in July?")
        self.assertIn("Can I start in July?", self.run_app("requests"))
        self.assertEqual(json.loads(self.run_app("requests", "--json"))[0]["details"]["application"]["company"], "Acme")
        self.run_app("answer", r["id"], "Yes.")
        self.assertEqual(self.store.requests()[0]["answer"], "Yes.")
        self.assertIn("No open requests", self.run_app("requests"))

    def test_an_earlier_letter_is_kept(self):
        self.store.create_app({"company": "Acme"})
        self.store.save_letter("acme", "The first one.")
        f = self.store.path("new.md")
        f.write_text("The second one.", encoding="utf-8")
        self.assertIn("is kept in", self.run_app("letter", "acme", str(f)))
        self.assertEqual([x["text"] for x in self.store.old_letters("acme")], ["The first one."])
        self.assertNotIn("is kept in", self.run_app("letter", "acme", str(f)))

    def test_answers_to_the_questions_of_a_form(self):
        self.store.create_app({"company": "Acme"})
        self.store.update_app("acme", {"answers": [{"q": "Why us?", "a": "My own words."}, {"q": "Notice period", "a": ""}]})
        f = self.store.path("answers.md")
        f.write_text("Q: Why us?\nA: Other words.\n\nQ: Notice period?\nA: None.\n\n**Q:** Your start date\n**A:** 1 July", encoding="utf-8")
        self.assertIn("Saved 3 answers", self.run_app("questions", "acme", str(f)))
        self.assertEqual([(x["q"], x["a"]) for x in self.store.app("acme")["answers"]],
                         [("Why us?", "My own words."), ("Notice period", "None."), ("Why us? (new draft)", "Other words."), ("Your start date", "1 July")])
        self.assertIn("Q: Your start date\nA: 1 July", self.run_app("show", "acme"))
        f.write_text("no questions", encoding="utf-8")
        for argv in (("questions", "acme", str(f)), ("update", "acme", "answers=none")):  # the second one used to erase them all
            with self.assertRaises(StoreError):
                self.run_app(*argv)
        self.assertEqual(len(self.store.app("acme")["answers"]), 4)

    def test_the_connected_model_works_through_the_requests(self):
        self.store.create_app({"company": "Acme"})
        with self.assertRaisesRegex(StoreError, "No model is connected"):
            self.run_app("work")
        self.store.save_profile({"assistant": {"provider": "codex"}})
        first, folder = self.store.add_request("check", "acme", "First"), self.store.add_request("fill", "acme", "In the browser")
        with mock.patch.object(models, "ask", return_value="## Check\nYes.\n## Note\nYou can apply."):
            self.assertIn("You can apply.", self.run_app("work"))
        self.assertEqual({r["id"]: r["status"] for r in self.store.requests()}, {first["id"]: "done", folder["id"]: "open"})

    def test_routine(self):
        found = {"new": 1, "closed": 0, "gone": 0, "checked": 1, "scanned": 9, "seconds": 2, "missed": []}
        with mock.patch.object(search, "run", return_value=found) as run:
            text = self.run_app("routine", "--minutes", "2")
        self.assertEqual(run.call_args[0][2], 120)
        self.assertTrue("1 new" in text and "Due within 7 days" in text)
        self.assertTrue(list(self.store.path("backups").glob("*.zip")))

    def test_companies_to_follow(self):
        entry = {"platform": "lever", "slug": "acme", "name": "Acme", "added": "2027-01-01"}
        self.store.path("boards.json").write_text(json.dumps({"followed": [entry]}), encoding="utf-8")
        self.assertIn("https://jobs.lever.co/acme", self.run_app("sources"))
        self.run_app("unfollow", "acme")
        self.assertEqual(search.load_companies(self.store)["followed"], [])
        with self.assertRaises(StoreError):
            self.run_app("unfollow", "acme")


class CrewTest(unittest.TestCase):
    def test_results_and_errors(self):
        def work(x):
            if x == 3:
                raise ValueError("three")
            return x * 2
        got = sorted((x, r, str(e or "")) for x, r, e in Crew(work, range(6), 3))
        self.assertEqual(got, [(0, 0, ""), (1, 2, ""), (2, 4, ""), (3, None, "three"), (4, 8, ""), (5, 10, "")])

    def test_one_that_never_answers_is_left_behind(self):
        began = time.time()
        done = [x for x, _, _ in Crew(lambda x: time.sleep(30 if x == 0 else 0.01), range(5), 5, lambda: time.time() - began > 0.3, grace=0.2)]
        self.assertEqual(sorted(done), [1, 2, 3, 4])
        self.assertLess(time.time() - began, 3)

    def test_nothing_to_do(self):
        self.assertEqual(list(Crew(str, [], 4)), [])


if __name__ == "__main__":
    unittest.main()
