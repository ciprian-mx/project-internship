import datetime as dt
import json
from unittest import mock

from app import assistant, documents, guard, people
from app.store import StoreError
from tests.helpers import WithStore


def day(n):
    return (dt.date.today() + dt.timedelta(days=n)).isoformat()


class People(WithStore):
    def setUp(self):
        super().setUp()
        self.app = self.store.create_app({"company": "Quay", "role": "ML Intern", "location": "Berlin, Germany", "status": "applied", "applied": "2026-12-01"})["id"]
        self.id = people.save(self.store, {"name": "Tilde Oxley", "role": "Engineering Manager", "app": self.app, "how": "manager", "link": "www.linkedin.com/in/example", "notes": "Tilde spoke about ships in May."})["id"]

    def test_what_is_kept(self):
        p = people.one(self.store, self.id)
        self.assertEqual((p["id"], p["company"], p["state"], p["link"]), ("tilde-oxley", "Quay", "new", "https://www.linkedin.com/in/example"))
        self.assertEqual(people.save(self.store, {"name": "Tilde Oxley"})["id"], "tilde-oxley-2")
        for bad in ({"name": ""}, {"name": "A", "email": "nobody"}, {"name": "A", "how": "boss"}, {"name": "A", "next": "tomorrow"}, {"name": "A", "app": "nowhere"}):
            self.assertRaises(StoreError, people.save, self.store, bad)
        people.remove(self.store, self.id)
        self.assertNotIn(self.id, people.load(self.store))
        self.assertEqual(len(list(self.store.path("trash").glob("person-tilde-oxley--*.json"))), 1)

    def test_how_somebody_is_called(self):
        self.assertEqual([people.called(x) for x in ("Tilde Oxley", "Prof. Ana Marin", "Dr. Joe Smith", "", "Cher")], ["Tilde", "Professor Marin", "Dr. Smith", "", "Cher"])

    def test_a_draft_from_what_is_known(self):
        d = people.draft(self.store, self.id)
        self.assertEqual((d["kind"], d["limit"]), ("connect", 200))
        self.assertTrue(d["text"].startswith("Hi Tilde, I study at Example University and I am applying to Quay."))
        self.assertLess(len(documents.GAP.sub("", d["text"])), 150)  # there is room for the sentence that only you can write
        d = people.draft(self.store, self.id, "recruiter")
        self.assertIn("I applied for ML Intern on 1 December 2026", d["text"])
        self.assertEqual(d["subject"], "ML Intern: my application")
        for kind in people.messages():
            self.assertNotIn("{", people.draft(self.store, self.id, kind)["text"], kind)
        people.save(self.store, {"how": "recruiter"}, self.id)
        self.assertEqual(people.draft(self.store, self.id)["kind"], "recruiter")

    def test_from_the_message_to_the_answer(self):
        people.save(self.store, {"message": "Hi Tilde, how do you test a ship?"}, self.id)
        after, before = people.sent(self.store, self.id)
        self.assertEqual((after["state"], after["message"], after["next"], after["log"][0]["text"]), ("written", "", day(7), "Hi Tilde, how do you test a ship?"))
        self.assertEqual(people.written_to(self.store), {self.app})
        self.assertIn("You wrote to Tilde Oxley", [x["t"] for x in self.store.app(self.app)["log"]])
        self.assertIn(("person-tilde-oxley", day(7), "Write to Tilde Oxley, Quay", "https://www.linkedin.com/in/example"), documents.dates(self.store))
        self.assertEqual(people.draft(self.store, self.id)["kind"], "nudge")
        p = people.back(self.store, self.id, before)
        self.assertEqual((p["state"], p["message"], p["log"], p["created"]), ("new", "Hi Tilde, how do you test a ship?", [], dt.date.today().isoformat()))
        people.sent(self.store, self.id)
        p = people.save(self.store, {"state": "answered"}, self.id)
        self.assertEqual((p["next"], p["log"][0]["t"], people.draft(self.store, self.id)["kind"]), ("", "Answered", "thanks"))

    def test_a_model_never_learns_the_name(self):
        self.store.update_app(self.app, {"notes": "Tilde Oxley leads the team, tilde@quay.example."})
        people.save(self.store, {"message": "Hi Tilde, my first try."}, self.id)
        text = assistant.question(self.store, "message", self.app, "Ask Tilde about the ships", person=self.id)
        for word in ("Tilde", "Oxley", "quay.example", "Nora", "Sample"):
            self.assertNotIn(word, text)
        for part in ("Engineering Manager", "[person] spoke about ships in May.", "under 190 characters", "Hi [person], my first try.", "## Message"):
            self.assertIn(part, text)

    def test_the_answer_of_a_model(self):
        r = self.store.add_request("message", self.app, "", "", "", self.id)
        self.assertEqual(self.store.add_request("message", self.app, "Shorter", person=self.id)["id"], r["id"])
        got = assistant.apply(self.store, r, "## Message\nHi [person],\n\nI study in Valencia and built 77 ships with PyTorch.\n\nThank you,\n[name]\n\n## Note\nAsk about the ships.")
        p = people.one(self.store, self.id)
        self.assertTrue(p["message"].startswith("Hi Tilde,") and p["message"].endswith("Nora-Lin Sample"))
        self.assertEqual(got["done"], ["message"])
        self.assertIn("None of your sources has this, so check it: 77, PyTorch.", got["note"])
        self.assertRaises(StoreError, self.store.add_request, "message", "", "", "", "", "nobody")

    def test_nobody_you_know_gets_published(self):
        people.save(self.store, {"email": "tilde@quay.example", "message": "I would like to ask you how you test a ship before it leaves the harbour, because my own tests always came too late."}, self.id)
        with mock.patch.object(guard, "Store", return_value=self.store):
            mine = guard._all_of(self.store)
        self.assertEqual(sorted(mine["somebody you know"]), ["tilde oxley", "tilde@quay.example"])
        self.assertTrue(any("how you test a ship" in x for x in mine[guard.PASSAGE]))

    def test_a_file_that_somebody_wrote_by_hand(self):
        path = self.store.path("people.json")
        path.write_text(json.dumps({"x": {"name": "Bo"}, "y": "broken", "z": {}}), encoding="utf-8")
        self.assertEqual(list(people.load(self.store)), ["x"])
        self.assertEqual(people.draft(self.store, "x")["kind"], "talk")
        self.assertIn("Bo", people.as_text(people.one(self.store, "x")))
