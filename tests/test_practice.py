import contextlib
import datetime as dt
import io
from pathlib import Path
from unittest import mock

from app import __main__, assistant, fields, guard, practice
from app.store import StoreError
from app.util import today
from tests.helpers import WithStore

CV = """Nora-Lin Sample
Projects
Tide clock, own project | github.com/example/tide | Jan 2026 - Mar 2026
- Predicts the tide of one harbour in Python with a small model and shows it on a board next to the
boat house
- Cut the error from 40 to 12 minutes
Experience
Harbour Museum, Valencia    Jun 2025 - Sep 2025
Student assistant
\u2022 Built the ticket table in SQL
Education
Bachelor of Computer Science, Example University, 2025 - 2028
"""
day = lambda n: (dt.date.today() + dt.timedelta(days=n)).isoformat()


class Practice(WithStore):
    def setUp(self):
        super().setUp()
        self.store.save_profile({"skills": ["Python", "SQL"]})
        self.id = self.store.create_app({"company": "Acme", "role": "Machine Learning Intern", "location": "Berlin, Germany", "status": "oa",
                                         "fit": {"verdict": "open", "why": [], "facts": {}, "checked": today(), "needs": [[["SQL"], 1], [["PyTorch", "TensorFlow"], 2], [["Python"], 2], [["Kafka"], 0.4]]}})["id"]

    def app(self, **changes):
        return self.store.update_app(self.id, changes) if changes else self.store.app(self.id)

    def view(self):
        return practice.view(self.store, self.id)

    def cv(self, text=CV):
        self.store.path("cvs").mkdir(parents=True, exist_ok=True)
        self.store.path("cvs", "One.pdf").write_bytes(b"x")
        return mock.patch.object(assistant, "cv_text", return_value=text)

    def test_which_kind_it_is(self):
        for stage, text, kind in [("oa", "HackerRank test, 90 minutes", "coding"), ("oa", "SHL numerical and verbal reasoning", "numerical"), ("oa", "Hirevue until Friday", "video"), ("oa", "Pymetrics games", "game"),
                                  ("oa", "Take-home task, 5 days", "takehome"), ("oa", "Situational judgement test", "style"), ("oa", "", "coding"), ("interview", "Call with the recruiter", "talk"),
                                  ("interview", "Technical interview with live coding", "technical"), ("interview", "Case interview, round 1", "case"), ("interview", "Assessment centre in Berlin", "centre"), ("interview", "", "technical"),
                                  ("interview", "Coding interview with two engineers", "technical"), ("interview", "Voice interview with an AI, 20 minutes", "ai"), ("oa", "AI-led video interview", "ai"),
                                  ("interview", "Interview with our AI team", "technical"), ("interview", "Interview for Software Engineer Intern, by phone", "talk"), ("oa", "Online assessment: coding and work style", "coding")]:
            self.app(status=stage, next=text)
            self.assertEqual(self.view()["kind"], kind, text)
        self.assertEqual(practice.guess({"status": "oa"}, "marketing"), "numerical")
        self.assertEqual(practice.guess({"status": "interview"}, "consulting"), "case")
        self.assertEqual(practice.guess({"status": "interview", "kind": "research"}, ""), "group")
        practice.begin(self.store, self.id, "case")
        self.assertEqual((self.view()["kind"], self.view()["chosen"], self.app()["status"]), ("case", True, "oa"))
        self.assertRaises(StoreError, practice.begin, self.store, self.id, "dance")

    def test_the_plan_fits_into_the_time(self):
        kind = practice.kinds()["coding"]
        for n in (0, 1, 2, 3, 5, 9, 30):
            steps, extra = practice.plan(kind, "software", {}, day(n))
            days = [s["day"] for s in steps if not s.get("when")]
            self.assertEqual(days, sorted(days), n)
            self.assertTrue(all(day(0) <= d <= max(day(0), day(n - 1)) for d in days), n)
            self.assertEqual({s["id"]: s["day"] for s in steps if s.get("when")}, {"eve": day(max(0, n - 1)), "day": day(n)}, n)
            self.assertLessEqual(sum(s["min"] for s in steps if not s.get("when")), max(45, 150 * n), n)
            self.assertEqual(len(steps) + len(extra), 10, n)  # the step about SQL is for data
        self.assertEqual([s["id"] for s in practice.plan(kind, "software", {}, day(1))[0]], ["invite", "sample", "arrays", "eve", "day"])
        steps, extra = practice.plan(kind, "data", {}, "")
        self.assertEqual(([s["day"] for s in steps[:3]], steps[-1]["day"], [s["id"] for s in extra]), ([day(0), day(1), day(2)], "", ["dp"]))

    def test_one_small_step_does_not_move_the_others(self):
        kind = practice.kinds()["coding"]
        plan = lambda done, n=2: practice.plan(kind, "software", {k: day(0) for k in done}, day(n))[0]
        for_today = lambda steps: [s["id"] for s in steps if not s["done"] and s["day"] == day(0)]
        before = plan([])
        self.assertEqual(["invite", "sample", "arrays"], for_today(before))
        self.assertEqual(["sample", "arrays"], for_today(plan(["invite"])))
        self.assertEqual([], for_today(plan(["invite", "sample", "arrays"])))  # enough for today
        for n in (1, 2, 5, 12):
            for done in (["invite"], ["invite", "arrays"], [before[4]["id"]]):  # also when you begin with a later one
                self.assertLessEqual({s["id"] for s in plan(done, n)} - set(done), {s["id"] for s in plan([], n)}, (n, done))
                self.assertEqual(sorted(s["day"] for s in plan(done, n) if not s["done"] and not s.get("when")), [s["day"] for s in plan(done, n) if not s["done"] and not s.get("when")], (n, done))

    def test_what_is_done_stays_and_the_rest_moves_on(self):
        self.app(due=day(12))
        first = practice.brief(self.store, self.app(), self.store.profile())
        self.assertEqual([s["id"] for s in first["today"]], ["invite"])
        practice.step(self.store, self.id, "invite")
        now = practice.brief(self.store, self.app(), self.store.profile())
        self.assertEqual((now["done"], now["today"]), (1, []))  # enough for today
        with mock.patch.object(practice, "today", return_value=day(1)):
            self.assertEqual([s["id"] for s in practice.brief(self.store, self.app(), self.store.profile())["today"]], ["sample"])
        practice.step(self.store, self.id, "invite", False)
        self.assertEqual(practice.brief(self.store, self.app(), self.store.profile())["done"], 0)
        self.assertRaises(StoreError, practice.step, self.store, self.id, "fly")
        self.app(due="")
        self.assertEqual(practice.brief(self.store, self.app(), self.store.profile())["today"], [])  # without a date it does not press you

    def test_the_questions_come_from_the_posting_and_the_cv(self):
        with self.cv():
            items = {x["q"]: x for x in self.view()["questions"]}
        self.assertIn("boat house", items["Tell me about Tide clock, own project."]["lines"][0])
        self.assertIn("Tell me about Student assistant, Harbour Museum, Valencia.", items)
        self.assertEqual(items["Where did you use Python?"]["lines"], ["Predicts the tide of one harbour in Python with a small model and shows it on a board next to the"])
        self.assertIn("Where did you use SQL?", items)
        self.assertIn("The posting asks for PyTorch. What do you know about it?", items)
        self.assertFalse([q for q in items if "Kafka" in q or "Education" in q])
        self.assertIn("5 July 2027", items["When can you start, and for how long?"]["tip"])
        self.assertIn("EU citizen", items["When can you start, and for how long?"]["tip"])
        self.assertIn("What is overfitting, and what do you do about it?", items)
        general = practice.view(self.store)
        self.assertEqual({x["group"] for x in general["questions"]}, {"you", "field"})
        self.assertNotIn("kind", general)

    def test_every_field_has_questions(self):
        t = practice.template()
        self.assertEqual(sorted(t["field"]), sorted(fields.NAMES))
        ids = [i for i, _, _ in t["you"]] + ["%s-%s" % (f, i) for f, rows in t["field"].items() for i, _, _ in rows]
        self.assertEqual(len(ids), len(set(ids)))
        for k in t["kinds"]:
            self.assertEqual([s["id"] for s in k["steps"] if s.get("when") == "day"], ["day"], k["id"])
            self.assertTrue(all(s["weight"] in (1, 2, 3) and s.get("go", "") in ("",) + practice.GROUPS + ("ask",) for s in k["steps"]), k["id"])

    def test_your_answers(self):
        practice.answer(self.store, self.id, "wrong", "I broke the backup.", rate=1)
        practice.answer(self.store, self.id, "company-why", "The harbour data.", rate=3)
        self.assertEqual(self.store.read("practice.json", {})["answers"]["wrong"]["a"], "I broke the backup.")
        got = {x["id"]: x for x in self.view()["questions"]}
        self.assertEqual((got["wrong"]["rate"], got["wrong"]["n"], got["company-why"]["a"]), (1, 1, "The harbour data."))
        other = self.store.create_app({"company": "Beta", "role": "Software Intern", "status": "interview"})["id"]
        theirs = {x["id"]: x for x in practice.view(self.store, other)["questions"]}
        self.assertEqual((theirs["wrong"].get("a"), theirs["company-why"].get("a")), ("I broke the backup.", None))  # only what every interview asks is shared
        self.assertNotIn(self.view()["order"][0], ("wrong", "company-why"))  # you did those today
        with mock.patch.object(practice, "today", return_value=day(1)):
            self.assertEqual(self.view()["order"][0], "wrong")  # tomorrow the weak one comes first
            self.assertEqual(self.view()["order"][-1], "company-why")
        practice.answer(self.store, self.id, "busy", skip=True)
        self.assertNotIn("busy", [x["id"] for x in self.view()["questions"]])
        self.assertRaises(StoreError, practice.answer, self.store, self.id, "wrong", None, 9)
        self.assertNotIn("practice.json", [f["name"] for f in self.store.files(self.id)])
        self.assertIn("I broke the backup.", practice.texts(self.store))

    def test_an_invitation_and_the_time_after_it(self):
        self.app(status="applied")
        a = practice.begin(self.store, self.id, "technical", day(6), new=True)
        self.assertEqual((a["status"], a["due"]), ("interview", day(6)))
        practice.step(self.store, self.id, "posting")
        got = practice.over(self.store, self.id)
        self.assertEqual((got["app"]["waits"], got["app"]["due"], got["task"]["kind"], got["task"]["due"]), (today(), "", "follow-up", day(14)))
        self.assertIsNone(practice.brief(self.store, self.app(), self.store.profile()))
        a = practice.begin(self.store, self.id, "talk", day(9), new=True)
        self.assertEqual((a["waits"], [s["id"] for s in self.view()["steps"] if s["done"]]), ("", []))
        self.app(waits=today())
        self.assertEqual(self.app(due=day(3))["waits"], "")
        self.app(waits=today())
        self.assertEqual(self.app(status="rejected")["waits"], "")

    def test_an_assistant_adds_questions(self):
        text = assistant.question(self.store, "interview", self.id)
        self.assertIn("What the student prepares for: Coding test", text)
        self.assertIn("- Tell me about yourself.", text)
        r = self.store.add_request("interview", self.id)
        answer = "## Interview\nQ: How would you find a slow query?\nA: Tide clock, the table with the tides.\n\nQ1: Tell me about yourself.\nA1: x\n\nQ: Ask them: Which data do you trust least?\nA: It shows what is hard.\n\n## Note\nLearn one of them today."
        got = assistant.apply(self.store, r, answer)
        self.assertEqual((got["done"], got["result"], got["note"]), (["interview"], "", "Learn one of them today."))
        v = self.view()
        own = [x for x in v["questions"] if x["group"] == "own"]
        self.assertEqual([(x["q"], x["by"]) for x in own], [("How would you find a slow query?", "model")])
        self.assertEqual(v["ask"][0], "Which data do you trust least?")
        self.assertEqual(practice.add(self.store, self.id, assistant.pairs(answer)), 0)
        practice.answer(self.store, self.id, own[0]["id"], "With the plan of the query.")
        practice.forget(self.store, self.id, own[0]["id"])
        self.assertFalse([x for x in self.view()["questions"] if x["group"] == "own"])
        got = assistant.apply(self.store, r, "## Interview\nRead about their product.")
        self.assertEqual(got["result"], "Read about their product.")  # in another form it is still worth reading

    def test_an_assistant_looks_at_your_answers(self):
        self.assertRaises(StoreError, assistant.question, self.store, "feedback", self.id)
        practice.answer(self.store, self.id, "about", "I am Nora-Lin Sample and I study computer science.")
        practice.answer(self.store, self.id, "company-why", "Because of the tides.")
        text = assistant.question(self.store, "feedback", self.id)
        self.assertIn("Q1: Tell me about yourself.\nA1: I am [name] and I study computer science.", text)
        r = self.store.add_request("feedback", self.id)
        got = assistant.apply(self.store, r, "## Feedback\nQ1: Tell me about yourself.\nA1: Clear. Name the project first.\n\nQ2: something else\nA2: Say which tides.\n\n## Note\nGood start.")
        self.assertEqual(got["done"], ["feedback"])
        items = {x["id"]: x for x in self.view()["questions"]}
        self.assertEqual((items["about"]["say"], items["company-why"]["say"]), ("Clear. Name the project first.", "Say which tides."))
        self.assertRaises(StoreError, assistant.apply, self.store, r, "## Feedback\nAll good.")
        r = self.store.add_request("feedback")
        self.assertIn("Tell me about yourself.", assistant.question(self.store, "feedback"))
        assistant.apply(self.store, r, "## Feedback\nQ1: Tell me about yourself.\nA1: Shorter.")
        self.assertEqual({x["id"]: x for x in practice.view(self.store)["questions"]}["about"]["say"], "Shorter.")

    def test_on_the_command_line(self):
        def run(*args):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), mock.patch.object(__main__, "Store", return_value=self.store):
                __main__.main(["practice", *args])
            return out.getvalue()
        self.assertIn("Acme: Coding test, 0 of", run())
        self.assertIn("Read the invitation to the end", run(self.id))
        self.assertIn("Case interview, %s" % day(4), run(self.id, "kind=case", "due=" + day(4)))
        self.assertEqual([x["what"] for x in __main__.overview(self.store)["due_within_7_days"]], ["practise", "oa"])
        self.assertIn("[x] done        See how a case goes", run(self.id, "done=watch"))
        practice.answer(self.store, self.id, "about", text="I study physics and build robots.")
        said = Path(self.root) / "said.txt"
        said.write_text("Q1: Tell me about yourself.\nA1: Begin with the robots.", encoding="utf-8")
        self.assertIn("Feedback on 1 of your answers.", run(self.id, str(said), "--feedback"))
        self.assertEqual("Begin with the robots.", {x["id"]: x for x in practice.view(self.store, a=self.store.app(self.id))["questions"]}["about"]["say"])
        with mock.patch.object(__main__, "Store", return_value=self.store), contextlib.redirect_stdout(io.StringIO()) as out:
            self.store.add_request("feedback", self.id)
            __main__.main(["requests"])
        self.assertIn("I study physics and build robots.", out.getvalue())  # what the request is about stands there too
        f = Path(self.root) / "more.txt"
        f.write_text("Q: Why bikes?\nA: Your own trips.\n", encoding="utf-8")
        self.assertIn("One new question.", run(self.id, str(f)))

    def test_what_you_wrote_is_not_published(self):
        said = "I deleted the backup of the harbour museum by mistake, told everybody within an hour and wrote a script against it."
        practice.answer(self.store, self.id, "wrong", said)
        self.assertTrue(guard.look("docs/x.md", said.encode(), guard._all_of(self.store)))
