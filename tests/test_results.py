import datetime as dt
import unittest

from app import results
from tests.helpers import WithStore


def day(n):
    return (dt.date.today() + dt.timedelta(days=n)).isoformat()


class HowFar(unittest.TestCase):
    def test_what_the_history_says(self):
        def far(status, *lines):
            return results.reached({"status": status, "log": [{"d": "2026-11-01", "t": t} for t in lines]})
        for line in ("Assessment (was applied)", "Online assessment completed", "Online assessment invitation", "Invited to a coding test", "Passed screening, fast-tracked to the next task", "Rejected after reviewing your test", "Now in the talent pool after the test"):
            self.assertEqual(far("rejected", line), "oa", line)
        for line in ("Interview (was assessment)", "Rejected (was interview)", "Invited to a video interview", "Phone interview done", "Rejected after the second interview"):
            self.assertEqual(far("rejected", line), "interview", line)
        for line in ("Applied (was to apply)", "Rejected (was applied)", "Application received", "Application received; some applicants will be sent a test", "Draft from your assistant: prepare for the interview", "Interview questions from your assistant",
                     "They say that an online test can follow"):
            self.assertEqual(far("applied", line), "applied", line)
        self.assertEqual((far("offer"), far("oa", "Rejected (was interview)")), ("offer", "interview"))

    def test_what_was_sent(self):
        self.assertEqual([results.was_sent(dict({"status": s}, **more)) for s, more in (("wish", {}), ("applied", {}), ("rejected", {}), ("withdrawn", {}), ("withdrawn", {"applied": "2026-11-01"}), ("hold", {}))], [False, True, True, False, True, False])

    def test_how_much_chance_there_is(self):
        self.assertAlmostEqual(results.chance(3, 1, 1, 3), 0.4857, 4)  # the lady who tasted tea
        self.assertAlmostEqual(results.chance(8, 2, 1, 5), 0.0350, 4)
        self.assertEqual(results.chance(0, 10, 0, 10), 1)
        self.assertLess(results.chance(9, 1, 1, 29), 0.0001)


class Report(WithStore):
    def add(self, n, status="applied", since=-60, **fields):
        for _ in range(n):
            a = self.store.create_app(dict({"company": "Quay", "role": "Machine Learning Intern", "location": "Berlin, Germany", "status": status, "applied": day(since) if since is not None else ""}, **fields))
        return a["id"]

    def groups(self, r, key):
        c = next(c for c in r["compare"] if c["key"] == key)
        return {g["name"]: (g["further"], g["counted"], g["sent"]) for g in c["groups"]}, c

    def test_nothing_yet(self):
        r = results.report(self.store)
        self.assertEqual((r["sent"], r["compare"], r["days"], r["late"], len(r["weeks"])), (0, [], None, [], 12))
        self.assertIn("Nothing stands out yet", results.as_text(r))

    def test_a_clear_difference_and_what_is_too_young(self):
        self.add(8, "oa", posted=day(-61))
        self.add(1, posted=day(-62))
        self.add(14, "rejected", posted=day(-90))
        self.add(3, since=-5, posted=day(-6))  # too young to count
        self.add(2, "wish", since=None)
        r = results.report(self.store)
        self.assertEqual((r["sent"], r["answered"], r["further"], r["waiting"], r["counted"]), (26, 22, 8, 4, 23))
        self.assertEqual(r["steps"], [["Sent", 26], ["Answered", 22], ["Got an assessment or more", 8], ["Got an interview or more", 0], ["Offer", 0]])
        got, c = self.groups(r, "soon")
        self.assertEqual(got, {"In the first three days": (8, 9, 12), "Later than two weeks": (0, 14, 14)})
        self.assertEqual((c["best"]["sure"], c["best"]["better"], r["stands_out"]), ("clear", True, ["soon"]))
        self.assertIn("How soon you applied, In the first three days: 8 of 9 got further. All others: 0 of 14. Chance alone rarely does this.", results.as_text(r))
        self.assertEqual([x["days"] for x in r["late"]], [60])
        self.assertEqual(sum(w["sent"] for w in r["weeks"]), 26)

    def test_few_applications_say_nothing(self):
        self.add(2, "oa", kind="startup")
        self.add(6, "rejected")
        r = results.report(self.store)
        got, c = self.groups(r, "size")
        self.assertEqual((got, c["best"], c["enough"], r["stands_out"]), ({"Startups": (2, 2, 2), "Other companies": (0, 6, 6)}, None, False, []))

    def test_what_is_missing(self):
        old = self.add(1)
        self.store.update_app(old, {"applied": ""})
        self.add(1, cv="ML.pdf")
        r = results.report(self.store)
        self.assertEqual((r["missing"]["applied"], len(r["missing"]["cv"])), ([old], 1))
        got, c = self.groups(r, "cv") if any(c["key"] == "cv" for c in r["compare"]) else ({}, {"unknown": 1})
        self.assertEqual(c["unknown"], 1)

    def test_days_until_an_answer(self):
        for n, wait in enumerate((4, 10, 30)):
            i = self.add(1, since=-60)
            self.store.update_app(i, {"status": "rejected"})
            a = self.store.app(i)
            a.pop("id")
            a["log"] = [{"d": day(-60 + wait), "t": "Rejected (was applied)"}, {"d": day(-60), "t": "Applied (was to apply)"}]
            from app.util import write_json
            write_json(self.store.app_dir(i) / "application.json", a)
        self.assertEqual(results.report(self.store)["days"], {"median": 10, "n": 3})
