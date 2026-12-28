import datetime as dt
import os
import subprocess
import sys
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from app.store import Conflict, StoreError
from app.util import read_text, today, write_json
from tests.helpers import WithStore


class Applications(WithStore):
    def test_life_of_an_application(self):
        s = self.store
        a = s.create_app({"company": "Acme", "role": "Intern", "url": "https://acme.example"})
        self.assertEqual((a["id"], a["status"]), ("acme-intern", "wish"))
        self.assertEqual(s.create_app({"company": "Acme", "role": "Intern"})["id"], "acme-intern-2")
        a = s.update_app("acme-intern", {"status": "applied"})
        self.assertEqual(a["applied"], today())
        self.assertIn("Applied", a["log"][0]["t"])
        name = s.delete_app("acme-intern")
        self.assertEqual(s.app_ids(), ["acme-intern-2"])
        self.assertEqual(s.restore_app(name)["company"], "Acme")

    def test_bad_input_is_refused(self):
        a = self.store.create_app({"company": "Acme"})
        for bad in ({"status": "maybe"}, {"due": "tomorrow"}, {"url": "javascript:alert(1)"}):
            with self.assertRaises(StoreError):
                self.store.update_app(a["id"], bad)
        for bad in ("../secret", "..", "a/b", ""):
            with self.assertRaises(StoreError):
                self.store.app(bad)

    def test_follow_ups_end_with_the_answer(self):
        a = self.store.create_app({"company": "Acme", "status": "applied"})
        t = self.store.save_task({"title": "Follow up", "app": a["id"], "kind": "follow-up", "due": today()})
        self.store.update_app(a["id"], {"status": "rejected"})
        self.assertTrue(self.store.tasks()[t["id"]]["done"])


class Letters(WithStore):
    def test_conflict_is_never_silent(self):
        a = self.store.create_app({"company": "Acme"})
        first = self.store.save_letter(a["id"], "Hello")
        self.store.save_letter(a["id"], "Hello from somewhere else")
        with self.assertRaises(Conflict):
            self.store.save_letter(a["id"], "Hello from the app", first["hash"])
        self.assertEqual(self.store.letter(a["id"])["text"], "Hello from somewhere else")


class Files(WithStore):
    def test_names_stay_in_the_folder(self):
        a = self.store.create_app({"company": "Acme"})
        self.assertEqual(self.store.add_file(a["id"], "..\\..\\evil:name.pdf", b"x"), "evil_name.pdf")
        for bad in ("letter.md", "application.json", "...", ""):
            with self.assertRaises(StoreError):
                self.store.add_file(a["id"], bad, b"x")

    def test_broken_json_is_reported_not_overwritten(self):
        self.store.path("tasks.json").write_text("{broken", encoding="utf-8")
        with self.assertRaises(StoreError):
            self.store.save_task({"title": "x"})
        self.assertEqual(self.store.path("tasks.json").read_text(encoding="utf-8"), "{broken")

    def test_a_file_that_is_being_replaced(self):
        self.store.create_app({"company": "Acme"})
        real, tries = Path.read_text, []

        def busy(path, *args, **kw):
            tries.append(path.name)
            if len(tries) < 3:
                raise PermissionError(13, "Permission denied")
            return real(path, *args, **kw)
        with mock.patch.object(Path, "read_text", busy):
            self.assertEqual(self.store.app("acme")["company"], "Acme")
        with mock.patch.object(Path, "read_text", side_effect=PermissionError(13, "Permission denied")), mock.patch("app.util.time.sleep"), self.assertRaises(PermissionError):
            self.store.app("acme")
        self.assertEqual((len(tries), read_text(self.store.path("nothing.md"), "none")), (3, "none"))

    def test_backup_and_stamp(self):
        before = self.store.stamp()
        self.store.create_app({"company": "Acme"})
        self.assertNotEqual(before, self.store.stamp())
        self.assertTrue(self.store.backup().exists())
        self.assertIsNone(self.store.backup())


class Matches(WithStore):
    def test_saving_and_tidying(self):
        old = (dt.date.today() - dt.timedelta(days=60)).isoformat()
        base = {"company": "Acme", "title": "ML Intern", "location": "Berlin", "region": "EU", "url": "https://acme.example/1", "kind": "job", "state": "new", "found": today(), "score": 80}
        self.store.add_matches({"a": dict(base, posted=old), "b": dict(base, title="Old one", found=old, state="dismissed")})
        a = self.store.save_match("a")
        self.assertEqual(a["posted"], old)  # to know later how soon you applied
        self.assertEqual(self.store.matches()["a"]["app"], a["id"])
        self.assertEqual(self.store.save_match("a")["id"], a["id"])
        self.store.add_matches({"a": dict(base, score=90)})
        self.assertEqual(self.store.matches()["a"]["state"], "saved")  # a new search never undoes your choice
        self.assertEqual(self.store.tidy_matches(), 1)
        self.assertIn("b", self.store.seen())


@unittest.skipUnless(hasattr(time, "tzset"), "Windows always uses its own clock")
class Clock(unittest.TestCase):
    def test_a_computer_on_utc_uses_your_clock(self):
        def offset(zone, saved):
            code = "from app.util import use_clock_of, utc_offset; use_clock_of(%r); print(utc_offset())" % (saved,)
            return int(subprocess.run([sys.executable, "-c", code], env=dict(os.environ, TZ=zone), stdout=subprocess.PIPE, check=True).stdout)
        self.assertEqual([offset("UTC0", x) for x in (120, -300, 330, "120", None, "x", 0)], [120, -300, 330, 120, 0, 0, 0])
        self.assertEqual(offset("<abc>-3", 120), 180)  # a computer with a zone of its own keeps it


class Profile(WithStore):
    def test_your_choices_can_be_taken_away(self):
        self.store.save_profile({"search": {"regions": {"US": None, "Austria": 2}, "roles": {"ml": None, "cooking": 3}, "words": {"wind energy": 3}, "sources": {"amazon": False}}, "work": {"Austria": {"ok": True}}})
        p = self.store.save_profile({"search": {"sources": {"amazon": None}}, "work": {"Austria": None}})
        self.assertEqual(p["search"]["regions"], {"Switzerland": 3, "EU": 3, "UK": 2, "Remote": 2, "Austria": 2})
        self.assertEqual((p["search"]["roles"], p["search"]["words"], p["search"]["sources"], p["work"]), ({"software": 2, "research": 2, "data": 1}, {"wind energy": 3}, {}, {}))

    def test_what_is_typed_is_checked(self):
        self.assertEqual([self.store.save_profile({"session_minutes": n})["session_minutes"] for n in ("25", 999, "")], [25, 180, 15])
        p = self.store.save_profile({"person": {"github": "github.com/nora", "country": "Deutschland"}, "skills": "Python, SQL; python-docx\nPython", "search": {"regions": {"usa": 2, "Lisbon": 9}, "new_per_day": "900"}})
        self.assertEqual((p["person"]["github"], p["person"]["country"], p["skills"]), ("https://github.com/nora", "Germany", ["Python", "SQL", "python-docx"]))
        self.assertEqual((p["search"]["regions"]["US"], p["search"]["regions"]["Lisbon"], p["search"]["new_per_day"]), (2, 3, 200))
        for bad in ({"studies": {"graduation": "summer"}}, {"available": {"from": "1.7.2027"}}, {"studies": {"level": "boss"}}):
            self.assertRaises(StoreError, self.store.save_profile, bad)

    def test_a_key_stays_out_of_backups(self):
        write_json(self.store.path("keys.json"), {"openai": "secret"})
        before = self.store.stamp()
        write_json(self.store.path("keys.json"), {"openai": "another"})
        self.assertEqual(self.store.stamp(), before)
        with zipfile.ZipFile(self.store.backup()) as z:
            self.assertIn("profile.json", z.namelist())
            self.assertNotIn("keys.json", z.namelist())


if __name__ == "__main__":
    unittest.main()
