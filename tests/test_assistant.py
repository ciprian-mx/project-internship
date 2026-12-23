"""Questions for a model and what becomes of its answers. The model is an imitation."""
import unittest
from unittest import mock

from app import assistant, models
from app.demo import small_pdf
from app.store import StoreError
from tests.helpers import WithStore

CV = ["Nora-Lin Sample", "nora@example.com | +34 600 000 000 | Calle Mayor 1, Valencia", "Date of birth: 1 May 2005 | Nationality: Spanish", "https://github.com/robot", "", "EDUCATION",
      "Example University, Bachelor of Computer Science", "PROJECTS", "Keyword spotting on a phone: error rate from 9% to 4%", "Built a robot that sorts letters by address", "Phone: 600 000 000"]
ANSWER = """## Check
You can apply: bachelor's students are welcome.

## CV version
ML.pdf

## Letter
Dear Acme team,

You build ships that listen. My keyword spotter went from 9% to 4% errors on 250 recordings. [Say what you want to learn.]

[name]

## Answers
Q: Why us?
A: Because you build ships that listen.
Q: When can you start?
A: On 5 July.

## Note
I wrote the letter. Fill in the gap."""


class Assistant(WithStore):
    def setUp(self):
        super().setUp()
        self.store.save_profile({"person": {"github": "https://github.com/robot", "website": "https://nora.example"}, "skills": ["Python", "Robotics"]})
        self.store.add_cv("ML.pdf", small_pdf(CV))
        self.store.label_cv("ML.pdf", "Machine learning", "ML roles")
        self.id = self.store.create_app({"company": "Acme", "role": "ML Intern", "location": "Berlin, Germany"})["id"]
        self.store.save_posting(self.id, "We build ships that listen. Bachelor's students are welcome.", "https://acme.example")
        self.profile = self.store.profile()

    def request(self, kind="prepare", **more):
        return dict({"id": "r-1", "kind": kind, "app": self.id, "text": ""}, **more)

    # ------------------------------------------------------------ the question
    def test_a_question_has_everything_but_who_you_are(self):
        q = assistant.question(self.store, "prepare", self.id, "Keep it short. Nora")
        for part in ("We build ships that listen", "error rate from 9% to 4%", "Example University", "5 July 2027", "Keep it short", "ML.pdf", "Right to work in Germany", "sorts letters by address"):
            self.assertIn(part, q)
        for part in ("Nora", "Sample", "nora@", "600", "Calle Mayor", "1 May 2005", "Nationality: Spanish", "github.com/robot", "nora.example"):
            self.assertNotIn(part, q)

    def test_an_ordinary_word_is_not_a_name(self):
        r = lambda text: assistant.redact(text, self.profile)
        self.assertEqual(r("Built a robot. Code: github.com/robot, @robot, GitHub: robot"), "Built a robot. Code: [link], [link], [link]")
        self.assertEqual(r("Nora-Lin Sample; NORA-LIN SAMPLE; Sample, Nora-Lin; Ms Sample and Nora"), "[name]; [name]; [name]; Ms [name] and [name]")
        self.assertEqual(r("a sample of 40 letters, tel +34 600 000 000"), "a sample of 40 letters, tel [phone]")

    def test_answers_that_nobody_wrote_yet_are_left_out(self):
        self.assertNotIn("other forms", assistant.question(self.store, "answers", self.id))
        self.store.save_answers([{"q": "A project you are proud of?", "a": "The letter robot."}, {"q": "Why here?", "a": "[Write why you like this company]"}])
        q = assistant.question(self.store, "answers", self.id)
        self.assertIn("The letter robot.", q)
        self.assertNotIn("Write why you like this company", q)

    def test_what_is_missing_is_said(self):
        bare = self.store.create_app({"company": "Bare"})["id"]
        self.store.trash_file(self.store.path("cvs"), "ML.pdf")
        q = assistant.question(self.store, "letter", bare)
        self.assertIn("has not added a CV yet", q)
        self.assertIn("The text of the posting is not known", q)

    def test_a_posting_in_the_list(self):
        self.store.add_matches({"m1": {"company": "Birch", "title": "Data Intern", "location": "Oslo, Norway", "state": "new", "found": "2026-12-22"}})
        self.store.save_match_text("m1", "Birch counts trees.")
        self.assertIn("Birch counts trees.", assistant.question(self.store, "check", match_id="m1"))
        with self.assertRaises(StoreError):
            assistant.question(self.store, "check", match_id="gone")
        with self.assertRaises(StoreError):
            assistant.question(self.store, "fill", self.id)

    # ------------------------------------------------------------ the answer
    def test_reading_answers_of_all_kinds(self):
        p = lambda text, kind="letter": assistant.parse(kind, text)
        for text in ("## Letter\nDear team\n## Note\nDone.", "**Letter**\nDear team\n\n**Note:** Done.", "# Cover letter:\nDear team\n### Note\nDone.", "1. Letter\nDear team\n2. Note\nDone.", "```markdown\n## Letter\nDear team\n## Note\nDone.\n```",
                     "Here is your letter.\n\nLETTER\nDear team\nNOTE\nDone."):
            self.assertEqual(p(text), {"letter": "Dear team", "note": "Done."}, text)
        self.assertEqual(p("Dear team,\nhello")["letter"], "Dear team,\nhello")  # no headings at all
        self.assertEqual(p("Yes, apply.", "prepare"), {"check": "Yes, apply."})
        self.assertEqual(sorted(p(ANSWER, "prepare")), ["answers", "check", "letter", "note", "version"])

    def test_a_letter_starts_and_ends_where_it_should(self):
        c = lambda text: assistant.clean_letter(text, self.profile)
        self.assertTrue(c("Dear Acme team,\n\nI build ships.\n\nYOUR NAME").endswith("I build ships.\n\nNora-Lin Sample\n"))
        self.assertEqual(c("Subject: Intern\n\nDear team,\n\nI **build** things.\n\nBest,\n[Your Name]"), "Dear team,\n\nI build things.\n\nBest,\nNora-Lin Sample\n")
        self.assertEqual(c("Sehr geehrtes Team,\n\nich baue."), "Sehr geehrtes Team,\n\nich baue.\n\nNora-Lin Sample\n")

    def test_questions_and_answers(self):
        self.assertEqual(assistant.pairs("Q: One?\nA: First.\n\nSecond.\n**Q:** Two?\n**A:** Third.\n3. Question: Three?\nAnswer: Fourth.\nQ: Empty?\nA:"),
                         [{"q": "One?", "a": "First.\n\nSecond."}, {"q": "Two?", "a": "Third."}, {"q": "Three?", "a": "Fourth."}])

    def test_an_answer_lands_in_the_application(self):
        self.store.update_app(self.id, {"answers": [{"q": "Why us?", "a": "My own words."}, {"q": "When can you start?", "a": ""}]})
        got = assistant.apply(self.store, self.request(), ANSWER)
        a, letter = self.store.app(self.id), self.store.letter(self.id)["text"]
        self.assertEqual(got["done"], ["letter", "answers", "cv"])
        self.assertTrue(letter.startswith("Dear Acme team,") and letter.endswith("Nora-Lin Sample\n"))
        self.assertEqual(a["cv"], "ML.pdf")
        self.assertEqual([(x["q"], x["a"]) for x in a["answers"]], [("Why us?", "My own words."), ("When can you start?", "On 5 July."), ("Why us? (new draft)", "Because you build ships that listen.")])
        self.assertIn("one gap", got["note"])
        self.assertIn("250", got["note"])  # a number that is neither in the CV nor in the posting
        self.assertNotIn("9%", got["note"])
        self.assertIn("You can apply", got["result"])

    def test_your_letter_is_kept(self):
        self.store.save_letter(self.id, "Dear team, my own letter.")
        assistant.apply(self.store, self.request("letter"), ANSWER)
        self.assertEqual([x["text"] for x in self.store.old_letters(self.id)], ["Dear team, my own letter."])

    def test_an_answer_that_is_no_answer(self):
        with self.assertRaises(StoreError):
            assistant.apply(self.store, self.request("letter"), "")

    # ------------------------------------------------------------ the desk
    def test_the_desk_does_requests(self):
        self.store.save_profile({"assistant": {"provider": "codex"}})
        desk = assistant.Desk(self.store)
        r = self.store.add_request("letter", self.id, by="model")
        self.store.add_request("check", self.id)  # this one waits for you
        with mock.patch.object(models, "ask", return_value=ANSWER):
            desk.begin()
            desk.thread and desk.thread.join(20)
        done = {x["id"]: x for x in self.store.requests()}
        self.assertEqual((done[r["id"]]["status"], done[r["id"]]["changed"], done[r["id"]]["name"]), ("done", ["letter"], "ChatGPT"))
        self.assertEqual(sorted(x["status"] for x in done.values()), ["done", "open"])

    def test_the_desk_says_what_went_wrong(self):
        self.store.save_profile({"assistant": {"provider": "codex"}})
        desk, r = assistant.Desk(self.store), self.store.add_request("letter", self.id, by="model")
        with mock.patch.object(models, "ask", side_effect=models.Problem("Sign in first.")):
            desk.do(r)
        self.assertEqual([(x["status"], x["problem"]) for x in self.store.requests()], [("open", "Sign in first.")])
        self.assertIsNone(desk._next())  # not again and again by itself
        self.store.mark_request(r["id"], status="working")
        desk.recover()
        self.assertEqual(self.store.requests()[0]["status"], "open")

    def test_a_cancelled_request_changes_nothing(self):
        self.store.save_profile({"assistant": {"provider": "codex"}})
        desk, r = assistant.Desk(self.store), self.store.add_request("letter", self.id, by="model")

        def cancelled(*args, **kw):
            self.store.close_request(r["id"], status="cancelled")
            return ANSWER
        with mock.patch.object(models, "ask", cancelled):
            desk.do(r)
        self.assertEqual((self.store.requests()[0]["status"], self.store.letter(self.id)["text"]), ("cancelled", ""))


if __name__ == "__main__":
    unittest.main()
