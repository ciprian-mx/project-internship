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

from app import __main__ as cli, assistant, documents, models, postings, search
from app.demo import small_pdf
from app.store import StoreError
from app.util import Crew
from tests.helpers import WithStore
from tests.test_forms import FORM


class CommandLine(WithStore):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(documents, "print_pdf", return_value=b"%PDF-1.4 /Type /Page %%EOF")  # no browser needed
        patch.start()
        self.addCleanup(patch.stop)

    def run_app(self, *argv):
        out = io.StringIO()
        with mock.patch.object(cli, "Store", return_value=self.store), contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(list(argv)), 0)
        return out.getvalue()

    def test_what_the_agent_can_do(self):
        self.store.add_matches({"m1": {"company": "Acme", "title": "ML Intern", "location": "Berlin, Germany", "region": "EU", "state": "new", "found": "2027-01-01", "kind": "job", "fit": {}}})
        self.run_app("new", "company=Birch")
        self.run_app("new", "company=Cedar", "role=Intern")
        self.assertIn("remove {filter}: Takes postings out of the list", self.run_app("do"))
        got = self.run_app("do", "remove", "list=both", "details=false")
        self.assertIn("1 posting set aside. They are: Acme, ML Intern.", got)
        self.assertIn("1 application moved to the trash. They are: Birch.", got)
        change_id = got.rsplit("python -m app do undo id=", 1)[1].strip()
        self.assertIn("Taken back: 1 application moved to the trash.", self.run_app("do", "undo"))
        self.assertIn("Taken back: 1 posting set aside.", self.run_app("do", "undo"))
        self.run_app("do", "change", "company=Cedar", "set.stage=applied", "set.applied=2027-01-10")
        self.assertEqual((self.store.app("cedar-intern")["applied"], json.loads(self.run_app("do", "look", "list=applications", "stage=applied", "--json"))[0]["n"]), ("2027-01-10", 1))
        with contextlib.redirect_stdout(io.StringIO()) as out, mock.patch.object(cli, "Store", return_value=self.store):
            self.assertEqual((cli.main(["do", "fly"]), "There is no tool called fly" in out.getvalue()), (1, True))
        # the chat of the app shows all of this, and what was taken back
        self.assertEqual([[(s["text"], bool(s.get("undone"))) for s in m["did"]] for m in self.store.read("chat.json", [])], [[("1 posting set aside", True), ("1 application moved to the trash", True)], [("Cedar: stage Applied, applied 10 January 2027", False)]])
        self.assertTrue(change_id.startswith("u-"))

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
        self.store.save_posting("acme", "Acme builds ships.")
        with self.assertRaisesRegex(StoreError, "No model is connected"):
            self.run_app("work")
        self.store.save_profile({"assistant": {"provider": "codex"}})
        first, folder = self.store.add_request("check", "acme", "First"), self.store.add_request("fill", "acme", "In the browser")
        with mock.patch.object(models, "ask", return_value="## Check\nYes.\n## Note\nYou can apply."):
            self.assertIn("You can apply.", self.run_app("work"))
        self.assertEqual({r["id"]: r["status"] for r in self.store.requests()}, {first["id"]: "done", folder["id"]: "open"})
        self.store.add_request("letter", "acme")
        with mock.patch.object(models, "ask", return_value="## Letter\nDear Acme team,\n\nyou build ships, and I built 45 of them. I would like to learn how you test them, and I can start in July.\n## Note\nDone."):
            self.assertIn("  Done.\n  Left for you: name the role, choose a CV, check 45 in the letter", self.run_app("work"))
        self.assertNotIn("Note", self.store.letter("acme")["text"])  # the second answer had this part too, and nobody had asked for it

    def test_a_whole_application_from_the_command_line(self):
        self.store.path("cvs", "CV.pdf").parent.mkdir(exist_ok=True)
        self.store.path("cvs", "CV.pdf").write_bytes(b"%PDF-1.4")
        a = self.store.create_app({"company": "Acme", "role": "ML Intern", "location": "Berlin, Germany", "url": "https://job-boards.greenhouse.io/acme/jobs/12345", "letter": {"title": "Cover letter"}})["id"]
        with mock.patch.object(postings, "read", return_value={"title": "ML Intern", "location": "Berlin", "text": "Acme builds ships.", "deadline": ""}), mock.patch.object(postings, "_json", return_value=FORM):
            text = self.run_app("prepare", a)
        for part in ("Read the form ...", "CV: CV.pdf", "Left to do: answer one question of the form", "a letter is not possible", "Only the person can do this in the form: I agree with the Privacy Notice; Upload: Transcript of records",
                     "Q: Why do you want to work with us? [must be answered]\nA: no answer yet", "[options, several are possible: Git | Docker]", "A: Yes  (from the profile)"):
            self.assertIn(part, text)
        f = self.store.path("draft.md")
        f.write_text("Q: Why do you want to work with us?\nA: Because of the ships.\nQ: Which tools have you used?\nA: Git; Rust", encoding="utf-8")
        self.assertIn("Saved 2 answers", self.run_app("questions", a, str(f)))
        self.assertEqual([(x["a"], x["by"]) for x in self.store.app(a)["answers"]], [("Yes", "profile"), ("Because of the ships.", "model"), ("Git", "model")])
        self.assertIn("Ready to send: acme-ml-intern", self.run_app("status"))
        f.write_text("## Projects\n### Boat | 2026\n- Swims\n## Skills\nPython", encoding="utf-8")
        self.assertIn("Made Nora-Lin_Sample_CV.pdf: one page.", self.run_app("cv", a, str(f)))
        self.store.update_app(a, {"letter": {"title": "Cover letter"}})
        f.write_text("Dear Acme team,\n\nI built a boat.", encoding="utf-8")
        self.assertIn("Made Nora-Lin_Sample_Cover_Letter.pdf", self.run_app("letter", a, str(f)))
        f.write_text("Dear Acme team,\n\nI built [name one thing you built].", encoding="utf-8")
        self.assertNotIn("Made", self.run_app("letter", a, str(f)))

    def test_a_site_that_does_not_answer(self):
        self.store.create_app({"company": "Acme", "role": "Intern", "url": "https://acme.example/jobs/1"})
        with mock.patch.object(postings, "read", side_effect=postings.Unreadable("no", "silent")):
            text = self.run_app("prepare", "acme-intern")
        self.assertIn("The site did not answer. Try again later.", text)
        self.assertNotIn("True", text)

    def test_an_assistant_hears_what_no_source_says(self):
        self.store.create_app({"company": "Acme", "role": "Intern", "answers": [{"q": "Why us?", "a": "", "must": True}]})
        self.store.save_posting("acme-intern", "Acme builds 300 ships a year.")
        self.store.add_cv("CV.pdf", small_pdf(["Nora-Lin Sample", "Projects", "Keyword spotter with an error rate of 4%", "Built with Python in 2026", "Education", "Example University, Bachelor of Computer Science", "Skills", "Python, writing, sailing"]))
        self.store.path("cvs", "source").mkdir(exist_ok=True)
        self.store.path("cvs", "source", "all.md").write_text("Projects\nBoat with ESP32 and 55 parts, which swims by itself\nEducation\nExample University, Bachelor of Computer Science\n", encoding="utf-8")
        f = self.store.path("draft.md")
        f.write_text("Dear Acme team,\n\nyou build 300 ships, I built one from 55 parts with an ESP32 and reached 4% in 2026.", encoding="utf-8")
        self.assertNotIn("None of the sources", self.run_app("letter", "acme-intern", str(f)))
        f.write_text("Dear Acme team,\n\nyou build 300 ships, I built 60 with ROS2.", encoding="utf-8")
        self.assertIn("None of the sources has this: 60, ROS2. Correct it.", self.run_app("letter", "acme-intern", str(f)))
        f.write_text("Q: Why us?\nA: Because of 70 reasons.", encoding="utf-8")
        self.assertIn("None of the sources has this: 70.", self.run_app("questions", "acme-intern", str(f)))
        f.write_text("## Projects\n### Boat with ROS2 | 2026\n- 55 parts\n- 300 ships\n## Skills\nPython", encoding="utf-8")
        self.assertIn("None of the sources has this: 300, ROS2.", self.run_app("cv", "acme-intern", str(f)))  # what the posting says is no source for a CV
        self.assertIn("Left to do: check 2 points in the letter, check 70 in the answers, check 2 points in the CV", self.run_app("show", "acme-intern"))

    def test_when_the_limit_is_reached_the_others_wait(self):
        self.store.save_profile({"assistant": {"provider": "codex"}})
        for company in ("Acme", "Birch", "Cedar"):
            a = self.store.create_app({"company": company})["id"]
            self.store.save_posting(a, "We build ships.")
            self.store.add_request("check", a)
        with mock.patch.object(models, "ask", side_effect=models.Problem("You've hit your usage limit.")) as asked:
            text = self.run_app("work")
        self.assertEqual(asked.call_count, 1)
        self.assertIn("You've hit your usage limit.\nThe other 2 requests wait.", text)

    def test_routine(self):
        found = {"new": 1, "closed": 0, "gone": 0, "checked": 1, "scanned": 9, "seconds": 2, "missed": []}
        with mock.patch.object(search, "run", return_value=found) as run:
            text = self.run_app("routine", "--minutes", "2")
        self.assertEqual(run.call_args[0][2], 120)
        self.assertTrue("1 new" in text and "Due within 7 days" in text)
        self.assertTrue(list(self.store.path("backups").glob("*.zip")))

    def test_the_routine_picks_and_prepares(self):
        self.store.save_profile({"skills": ["Python"], "assistant": {"provider": "codex"}, "auto": {"daily": 1}})
        self.store.add_cv("CV.pdf", small_pdf(["Nora-Lin Sample", "Projects", "A boat that swims", "Example University, Bachelor of Computer Science", "Python, writing, sailing"]))
        fit = {"verdict": "open", "why": [], "facts": {}, "ask": ["python"], "checked": "2026-12-01"}
        self.store.path("matches.json").write_text(json.dumps({"m1": {"id": "m1", "company": "Acme", "title": "Machine Learning Intern", "location": "Berlin, Germany", "url": "https://acme.example/1", "found": "2026-12-01", "state": "new", "fit": fit}}), encoding="utf-8")
        found = {"new": 1, "closed": 0, "gone": 0, "checked": 1, "scanned": 9, "seconds": 2, "missed": []}
        answers = ["## Letter\nDear Acme team,\n\nyou build ships, and I built a boat that swims. I would like to learn how you test yours.\n\nNora-Lin Sample\n\n## CV\nCV.pdf\n\n## Note\nDone.", "## Note\nNothing to correct."]
        with mock.patch.object(search, "run", return_value=found), mock.patch.object(postings, "read", return_value={"title": "Machine Learning Intern", "location": "Berlin", "text": "We build ships.", "deadline": ""}), \
                mock.patch.object(models, "ask", side_effect=answers) as asked:
            text = self.run_app("routine")
        for part in ("Picked to prepare: Acme, Machine Learning Intern", "Prepare the application for Acme", "  Write the drafts ...", "  Make the PDF files ...", "  Left for you: read everything and send it", "Ready to send: acme-machine-learning-intern"):
            self.assertIn(part, text)
        self.assertEqual((asked.call_count, self.store.requests()[0]["status"]), (2, "done"))
        self.assertTrue((self.store.app_dir("acme-machine-learning-intern") / "Nora-Lin_Sample_Cover_Letter.pdf").is_file())

    def test_the_open_app_and_a_command_share_the_work(self):
        self.store.save_profile({"assistant": {"provider": "codex"}})
        for company in ("Acme", "Birch"):
            self.store.add_request("check", self.store.create_app({"company": company})["id"])
        birch, acme = [r["id"] for r in self.store.requests()]

        def ask(*a, **k):
            self.store.take_request(birch)  # while this command does the first one, the app takes the second one
            return "## Note\nYou can apply."
        for a in self.store.app_ids():
            self.store.save_posting(a, "We build ships.")
        with mock.patch.object(models, "ask", side_effect=ask) as asked:
            text = self.run_app("work")
        self.assertEqual(asked.call_count, 1)
        self.assertIn("The open app is doing this at the moment.", text)
        self.assertEqual({r["id"]: r["status"] for r in self.store.requests()}, {acme: "done", birch: "working"})

    def test_a_command_that_is_stopped(self):
        self.store.save_profile({"assistant": {"provider": "codex"}})
        r = self.store.add_request("other", text="Hello")["id"]
        with mock.patch.object(models, "ask", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_app("work")
        self.assertEqual(self.store.requests()[0]["status"], "open")
        self.store.take_request(r, True)
        desk = assistant.Desk(self.store)
        desk.recover()  # the app starts while a command is at work
        self.assertEqual(self.store.requests()[0]["status"], "working")
        self.store.mark_request(r, since=1)  # and here the computer went off in the middle of it
        desk.wake()
        self.assertEqual([self.store.requests()[0][k] for k in ("status", "problem")], ["open", "The command was stopped before the answer came."])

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
