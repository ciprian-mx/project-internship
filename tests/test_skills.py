import json
import time
from unittest import mock

from app import assistant, score, skills
from app.store import StoreError
from tests.helpers import WithStore

FIT = {"verdict": "open", "why": [], "facts": {}, "checked": "2026-12-01"}


def posting(i, needs, **more):
    return dict({"title": "Software Intern", "company": "Firm %d" % i, "location": "Berlin, Germany", "region": "EU", "state": "new", "url": "https://example.com/%d" % i, "fit": dict(FIT, needs=needs)}, **more)


class Gaps(WithStore):
    def setUp(self):
        super().setUp()
        self.store.save_profile({"skills": ["Python", "SQL", "Harpsichord"]})

    def fill(self, *needs, **more):
        self.store.add_matches({"m%d" % i: posting(i, n, **more) for i, n in enumerate(needs)})

    def learn(self, **profile):
        if profile:
            self.store.save_profile(profile)
        return [x["name"] for x in skills.report(self.store)["learn"]]

    def test_what_is_asked_for_most_comes_first(self):
        self.fill(*[[[["Python"], 2], [["Docker"], 2]]] * 6 + [[[["Python"], 2], [["React"], 1]]] * 3 + [[[["Kafka"], 0.4], [["Python"], 2]]] * 3)
        r = skills.report(self.store)
        self.assertEqual([(x["name"], x["asked"], x["must"]) for x in r["learn"]], [("Docker", 6, 6), ("React", 3, 0)])  # Kafka is only in the text about the company
        self.assertEqual((r["postings"], r["learn"][0]["examples"][0]["company"][:4]), (12, "Firm"))
        self.assertEqual(self.learn(skip_skills=["Docker"]), ["React"])
        self.assertEqual(self.learn(skip_skills=[], skills=["Python", "Kubernetes"]), ["React"])  # Kubernetes shows Docker

    def test_one_cloud_is_enough(self):
        self.fill(*[[[["AWS", "Azure", "Google Cloud"], 2], [["Python"], 2]]] * 5 + [[[["Azure"], 2]]] * 2 + [[[["Linux"], 1]]] * 4)
        got = self.learn()
        self.assertEqual(got[0], "Azure")  # it closes both kinds of gap
        self.assertNotIn("AWS", got)
        self.assertIn("Linux", got)

    def test_what_you_saved_counts_double_and_what_is_closed_does_not_count(self):
        self.fill(*[[[["Docker"], 2]]] * 3)
        for i in range(2):
            self.store.create_app({"company": "Mine %d" % i, "role": "Software Intern", "location": "Berlin", "region": "EU", "fit": dict(FIT, needs=[[["Kafka"], 2]])})
        self.store.add_matches({"closed%d" % i: posting(i, [[["Rust"], 2]], state="closed") for i in range(9)})
        self.store.add_matches({"no%d" % i: posting(i, [[["Rust"], 2]], fit=dict(FIT, verdict="closed", needs=[[["Rust"], 2]])) for i in range(9)})
        self.assertEqual(self.learn(), ["Kafka", "Docker"])
        self.assertEqual(skills.report(self.store)["saved"], 2)

    def test_your_list_against_your_cvs(self):
        self.fill(*[[[["Python"], 2], [["SQL"], 2], [["Docker"], 2], [["React"], 1]]] * 5)
        self.store.path("cvs").mkdir(parents=True, exist_ok=True)
        self.store.path("cvs", "One.pdf").write_bytes(b"x")
        with mock.patch.object(assistant, "cv_text", return_value="Projects: a small service in Python with Docker. " * 9):
            r = skills.report(self.store)
        self.assertEqual(([x["name"] for x in r["add"]], [x["name"] for x in r["show"]], [x["name"] for x in r["learn"]]), (["Docker"], ["SQL"], ["React"]))
        r = skills.report(self.store)  # a CV that cannot be read says nothing
        self.assertEqual((r["add"], r["show"], r["cvs"]), ([], [], 0))

    def test_the_projects(self):
        ids = [p["id"] for p in skills.projects()]
        self.assertEqual(len(ids), len(set(ids)))
        for p in skills.projects():
            self.assertEqual([n for n in p["skills"] + p["base"] if n not in score.NAMES], [], p["id"])
            self.assertEqual(len(p["steps"]), 4, p["id"])
            self.assertIn("[", p["line"], p["id"])  # nothing has been built yet
        best = skills.ideas({"Docker": 9, "CI/CD": 5, "AWS": 4, "Azure": 3}, {"Python"})[0]
        self.assertEqual((best["id"], best["covers"]), ("stays-up", ["Docker", "CI/CD", "AWS"]))
        self.assertNotIn("stays-up", [p["id"] for p in skills.ideas({"Docker": 9}, {"Excel"})])
        self.assertEqual(skills.ideas({}, {"Python"}), [])

    def test_a_project_on_your_list(self):
        made = skills.begin(self.store, "stays-up")
        tasks = [self.store.tasks()[i] for i in made]
        self.assertEqual(len(tasks), 4)
        self.assertEqual(sorted(t["due"] for t in tasks), [t["due"] for t in tasks])
        self.assertRaises(StoreError, skills.begin, self.store, "nothing")

    def test_what_a_model_learns_and_answers(self):
        self.fill(*[[[["Python"], 2], [["TypeScript"], 2]]] * 5)
        text = assistant.question(self.store, "project")
        self.assertIn("- TypeScript: asked for by 5 of 5 postings, the student knows Python", text)
        self.assertIn("## Project", text)
        r = self.store.add_request("project")
        got = assistant.apply(self.store, r, "## Project\nTide clock\nShows the tide to surfers.\n1. Build it.\n\n## Note\nStart small.")
        self.assertEqual((got["result"][:10], got["note"]), ("Tide clock", "Start small."))

    def test_nothing_to_compare_and_a_lot(self):
        r = skills.report(self.store)
        self.assertEqual((r["postings"], r["learn"], r["projects"]), (0, [], []))
        self.assertIn("Search first", skills.as_text(r))
        names = [n for n in score.NAMES if n not in ("Python", "SQL")]
        self.fill(*[[[[names[(i * 7 + j * 11) % len(names)]], 2 - j % 2] for j in range(14)] for i in range(400)])
        start = time.time()
        r = skills.report(self.store)
        self.assertLess(time.time() - start, 6)
        self.assertEqual((r["postings"], len(r["learn"])), (150, 10))
        self.assertIn("A project that covers", skills.as_text(r))
        json.dumps(r)
