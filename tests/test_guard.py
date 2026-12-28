import json
import unittest
from pathlib import Path
from unittest import mock

from app import guard, models, paths
from tests.helpers import PROFILE, WithStore

LETTER = "Dear team,\n\nIn my second year I rebuilt the timing board of our rowing club, and since then nobody has had to stop a watch by hand.\n\nNora-Lin Sample"
MINE = guard.personal({"person": dict(PROFILE["person"], phone="+34 612 345 " + "678", linkedin="https://www.linkedin.com/in/nora-sample-123", website="https://www.nora-builds.example/"),
                       "extra": [{"label": "Student number", "value": "S-20 24 117"}, {"label": "English level", "value": "C1"}]}, [LETTER], ["k9" * 12])


class Guard(unittest.TestCase):
    def why(self, name, text=""):
        return "; ".join(guard.look(name, text.encode("utf-8"), MINE))

    def test_places_and_types(self):
        self.assertIn("private/", self.why("private/profile.json"))
        for name in ("cv.pdf", "docs/letter.docx", "app/list.csv", "keys.pem", ".env", "me.vcf"):
            self.assertTrue(self.why(name), name)
        self.assertIn("pictures", self.why("photo.png"))
        self.assertEqual(self.why("docs/images/today.png"), "")

    def test_your_own_details(self):
        self.assertIn("your email address", self.why("docs/a.md", "write to NORA@example.com"))
        self.assertIn("your phone number", self.why("docs/a.md", "call 612-345-678"))
        self.assertIn("your last name", self.why("app/a.py", "# made by Sample"))
        self.assertIn("LinkedIn", self.why("README.md", "linkedin.com/in/nora-sample-123"))
        self.assertEqual(self.why("LICENSE", "Copyright 2026 Nora-Lin Sample"), "")
        self.assertIn("your website", self.why("README.md", "see http://nora-builds.example/about"))
        self.assertIn("a detail from your profile", self.why("docs/a.md", "number S-20 24 117"))
        self.assertIn("the key of your model", self.why("app/a.py", "KEY = '" + "k9" * 12 + "'"))

    def test_a_name_counts_as_a_word_of_its_own(self):
        for text in ("SAMPLE, Nora-Lin", "(Sample)", "Nora_Sample_CV"):
            self.assertIn("your last name", self.why("docs/a.md", text), text)
        for text in ("a sample of ten", "Samples", "SampleRate"):
            self.assertEqual(self.why("docs/a.md", text), "", text)
        self.assertEqual(self.why("config/companies.json", '"sample": "Sample"'), "")

    def test_a_full_name_in_a_link_or_without_accents(self):
        for text in ("github.com/nora-lin-sample", "nora_lin_sample_cv", "noralinsample", "sample, nora-lin", "SAMPLE Nora Lin"):
            self.assertIn("your full name", self.why("docs/a.md", text), text)
        self.assertEqual(self.why("docs/a.md", "a sample that Nora took"), "")
        mine = guard.personal({"person": {"first_name": "Zoë", "last_name": "Müller-Ström"}})
        for text in ("Muller-Strom", "MÜLLER-STRÖM", "zoe.muller.strom"):
            self.assertTrue(guard.look("docs/a.md", text.encode("utf-8"), mine), text)

    def test_passages_from_your_letters(self):
        self.assertIn("a passage from your letters", self.why("templates/letter.md", "Dear {company} team,\n\n" + LETTER.split("\n\n")[1].replace(" of our ", "\nof our ")))
        self.assertEqual(self.why("templates/letter.md", "Dear team, in my second year I rebuilt a boat."), "")

    def test_secrets_and_other_people(self):
        self.assertIn("access key", self.why("app/a.py", "key = 'ghp_" + "a1" * 18 + "'"))
        self.assertIn("private key", self.why("app/a.py", "-----BEGIN RSA PRIVATE " + "KEY-----"))
        self.assertIn("email address", self.why("docs/a.md", "ask jane" + "@acme.co"))
        self.assertIn("phone number", self.why("docs/a.md", "+44 20 " + "7946 0123"))
        self.assertEqual(self.why("docs/a.md", "someone@example.com, someone@student.example.com or +40 700 000 000, U+0000-00FF"), "")
        self.assertIn("email address", self.why("docs/a.md", "ask jane" + "@notexample.com"))


class YourData(WithStore):
    def test_everything_is_compared(self):
        self.store.save_answers([{"q": "Why us?", "a": LETTER.split("\n\n")[1]}])
        models.save_key(self.store, "other", "k9" * 12)
        mine = guard._all_of(self.store)
        self.assertEqual((len(mine[guard.PASSAGE]), mine["the key of your model"], mine[guard.NAME]), (1, ["k9" * 12], ["Sample"]))
        with mock.patch.object(guard.Path, "home", return_value=Path("/Users/nora")):
            mine = guard._all_of(self.store)
        for text in ("/Users/nora/cv.pdf", "C:\\\\Users\\\\Nora\\\\cv.pdf", "file:///C:/Users/nora"):
            self.assertIn("the path of your own folder", "; ".join(guard.look("docs/a.md", text.encode(), mine)), text)
        with mock.patch.object(guard, "_accepted", return_value=True):
            self.assertNotIn(guard.NAME, guard._all_of(self.store))


class PublicFiles(unittest.TestCase):
    def test_config_and_templates_are_valid(self):
        for f in list(paths.CONFIG.glob("*.json")) + list(paths.TEMPLATES.glob("*.json")):
            json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual(json.loads((paths.TEMPLATES / "profile.json").read_text(encoding="utf-8"))["person"]["email"], "")


if __name__ == "__main__":
    unittest.main()
