import io
import os
import unittest
import zipfile
from unittest import mock

from app import documents, folder
from app.store import StoreError
from app.util import read_bytes, write_bytes
from tests.helpers import WithStore

CV, LETTER = "Nora-Lin_Sample_CV.pdf", "Nora-Lin_Sample_Cover_Letter.pdf"


class Folder(WithStore):
    def setUp(self):
        super().setUp()
        write_bytes(self.store.path("cvs", "Technical.pdf"), b"%PDF-cv")
        self.a, self.b = self.make("Acme"), self.make("Zürich Lab")

    def make(self, company, text="Dear team,\n\nhello."):
        a = self.store.create_app({"company": company, "role": "Intern", "cv": "Technical.pdf", "letter": {"title": "Cover letter"}})
        self.write(a["id"], text)
        return a["id"]

    def write(self, app_id, text):
        """A letter and its PDF, made a moment later."""
        self.store.save_letter(app_id, text)
        self.print(app_id, text)

    def print(self, app_id, text):
        pdf = self.store.app_dir(app_id) / LETTER
        write_bytes(pdf, b"%PDF " + text.encode("utf-8"))
        later = (self.store.app_dir(app_id) / "letter.md").stat().st_mtime + 5
        os.utime(str(pdf), (later, later))

    def there(self):
        return sorted(f.name for f in self.store.path("upload").iterdir())

    def look(self, app_id):
        return folder.look(self.store, self.store.app(app_id), self.store.profile())

    def test_only_the_files_of_the_form_in_front_of_you(self):
        self.assertEqual(folder.lay_out(self.store, self.a), [CV, "Nora-Lin_Sample_Cover_Letter_Acme.pdf"])
        self.assertEqual(self.there(), [CV, "Nora-Lin_Sample_Cover_Letter_Acme.pdf"])
        self.assertEqual((self.look(self.a)["here"], self.look(self.b)["here"]), (True, False))
        folder.lay_out(self.store, self.b)
        self.assertEqual(self.there(), [CV, "Nora-Lin_Sample_Cover_Letter_Zurich_Lab.pdf"])
        self.assertEqual((self.look(self.a)["here"], self.look(self.b)["here"]), (False, True))
        self.assertFalse(self.store.path("trash", "files").exists())  # they were copies, so nothing is lost

    def test_what_you_put_there_stays_and_what_you_added_to_an_application_goes_with_it(self):
        write_bytes(self.store.path("upload", "Passport.pdf"), b"mine")
        write_bytes(self.store.app_dir(self.a) / "Transcript.pdf", b"grades")
        write_bytes(self.store.app_dir(self.a) / "own_cv.tex", b"source")
        self.store.save_posting(self.a, "We look for an intern.")
        self.assertEqual(folder.lay_out(self.store, self.a), [CV, "Nora-Lin_Sample_Cover_Letter_Acme.pdf", "Transcript.pdf"])
        folder.lay_out(self.store, self.b)
        self.assertEqual(self.there(), [CV, "Nora-Lin_Sample_Cover_Letter_Zurich_Lab.pdf", "Passport.pdf"])
        self.assertEqual(self.store.path("upload", "Passport.pdf").read_bytes(), b"mine")

    def test_a_letter_that_changed_waits_for_its_new_pdf(self):
        folder.lay_out(self.store, self.a)
        os.utime(str(self.store.app_dir(self.a) / LETTER), (1, 1))  # the PDF is older than the text now
        self.assertEqual([f["name"] for f in self.look(self.a)["files"]], [CV])
        self.assertEqual(self.there(), [CV])
        self.print(self.a, "a new version")
        self.assertTrue(self.look(self.a)["here"])
        self.assertEqual(self.store.path("upload", "Nora-Lin_Sample_Cover_Letter_Acme.pdf").read_bytes(), b"%PDF a new version")

    def test_your_own_letter_as_a_file(self):
        a = self.store.create_app({"company": "Acme", "role": "Designer"})
        write_bytes(self.store.app_dir(a["id"]) / LETTER, b"%PDF written elsewhere")
        self.assertEqual(folder.lay_out(self.store, a["id"]), ["Nora-Lin_Sample_Cover_Letter_Acme.pdf"])

    def test_a_copy_keeps_its_time_so_that_a_form_still_takes_it(self):
        folder.lay_out(self.store, self.a)
        copy, first = self.store.path("upload", CV), self.store.path("upload", CV).stat().st_mtime_ns
        self.assertEqual(first, (self.store.app_dir(self.a) / CV).stat().st_mtime_ns)
        folder.lay_out(self.store, self.b)
        self.store.path("upload", CV).unlink()
        folder.lay_out(self.store, self.a)
        self.assertEqual(copy.stat().st_mtime_ns, first)

    def test_a_copy_that_you_changed_goes_to_the_trash_first(self):
        folder.lay_out(self.store, self.a)
        write_bytes(self.store.path("upload", "Nora-Lin_Sample_Cover_Letter_Acme.pdf"), b"%PDF with my notes")
        folder.lay_out(self.store, self.b)
        kept = list(self.store.path("trash", "files").iterdir())
        self.assertEqual([read_bytes(f) for f in kept], [b"%PDF with my notes"])

    def test_a_letter_from_before_goes_even_when_the_app_forgot_it(self):
        folder.lay_out(self.store, self.a)
        self.store.path(".cache", "upload.json").unlink()
        folder.lay_out(self.store, self.b)
        self.assertEqual(self.there(), [CV, "Nora-Lin_Sample_Cover_Letter_Zurich_Lab.pdf"])

    def test_a_file_that_is_open_elsewhere_is_said_and_not_passed_over(self):
        folder.lay_out(self.store, self.a)
        locked, real = "Nora-Lin_Sample_Cover_Letter_Acme.pdf", os.unlink
        with mock.patch("pathlib.Path.unlink", autospec=True, side_effect=lambda p, *a, **k: (_ for _ in ()).throw(PermissionError()) if p.name == locked else real(str(p))), mock.patch("app.util.time.sleep"):
            with self.assertRaisesRegex(StoreError, "Cover_Letter_Acme.pdf is open in another program"):
                folder.lay_out(self.store, self.b)
        self.assertFalse(self.look(self.b)["here"])
        folder.lay_out(self.store, self.b)
        self.assertEqual(self.there(), [CV, "Nora-Lin_Sample_Cover_Letter_Zurich_Lab.pdf"])

    def test_it_is_in_no_backup_and_no_news_for_the_page(self):
        for app_id in (self.a, self.b):
            folder.lay_out(self.store, app_id)
        before = self.store.stamp()
        folder.lay_out(self.store, self.a)
        self.assertEqual(self.store.stamp(), before)
        self.assertFalse([n for n in zipfile.ZipFile(io.BytesIO(self.store.export())).namelist() if n.startswith("upload")])

    def test_names(self):
        p = self.store.profile()
        for company, name in (("Acme & Sons, Inc.", "Acme_Sons_Inc"), ("ACME", "ACME"), ("Łódź Robotics", "Lodz_Robotics"), ("", "")):
            self.assertEqual(folder.called({"company": company}, p, LETTER), "Nora-Lin_Sample_Cover_Letter%s.pdf" % ("_" + name if name else ""))
        self.assertEqual(folder.called({"company": "Acme"}, p, CV), CV)
        self.assertEqual(documents.cv_name(p), CV)


if __name__ == "__main__":
    unittest.main()
