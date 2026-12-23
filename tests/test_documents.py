import unittest

from app import documents
from app.util import write_bytes
from tests.helpers import WithStore


class Documents(WithStore):
    def test_gaps(self):
        text = "I like [name one product]. See [1] and [this link](https://example.com). [Yourfavouriteproduct]"
        self.assertEqual(documents.gaps(text), ["[name one product]", "[Yourfavouriteproduct]"])

    def test_copy_sheet(self):
        a = self.store.create_app({"company": "Acme", "role": "Intern", "location": "Berlin, Germany"})
        sheet = documents.copy_sheet(self.store.profile(), a, [{"q": "When?", "a": "From {from} at {company}"}], documents.load_messages())
        rows = {r["label"]: r for g in sheet for r in g["rows"]}
        self.assertEqual(rows["Phone"]["alt"], ["600000000", "+34600000000"])
        self.assertEqual(rows["Expected graduation"]["value"], "July 2028")
        self.assertEqual(rows["When?"]["value"], "From 5 July 2027 at Acme")
        self.assertIn("EU citizen", rows["Can you work in Germany?"]["value"])
        self.assertEqual(rows["Do you need sponsorship?"]["value"], "No")
        self.assertIn("Full name", rows)

    def test_no_statement_about_a_right_to_work_that_is_not_known(self):
        self.store.save_profile({"person": {"citizenship": []}})
        a = self.store.create_app({"company": "Acme", "location": "Berlin, Germany"})
        labels = {r["label"] for g in documents.copy_sheet(self.store.profile(), a, [], []) for r in g["rows"]}
        self.assertFalse([x for x in labels if "work in" in x or "sponsorship" in x])

    def test_website_goes_with_the_other_links(self):
        self.store.save_profile({"person": {"website": "https://www.example.com/me/"}})
        p = self.store.profile()
        rows = {r["label"]: r for g in documents.copy_sheet(p, self.store.create_app({"company": "Acme"}), [], documents.load_messages()) for r in g["rows"]}
        self.assertEqual((rows["Website"]["value"], rows["Website"]["alt"]), ("https://www.example.com/me/", ["example.com/me"]))
        self.assertEqual(documents.contact_lines(p["person"]), ["+34 600 000 000  |  nora@example.com  |  example.com/me"])
        long = dict(p["person"], linkedin="https://www.linkedin.com/in/nora-lin-sample-0123456789", github="https://github.com/nora-lin-sample")
        self.assertEqual(documents.contact_lines(long), ["+34 600 000 000  |  nora@example.com  |  example.com/me", "linkedin.com/in/nora-lin-sample-0123456789  |  github.com/nora-lin-sample"])
        self.assertEqual(documents.contact_lines({}), [])

    def test_cv_copy_has_a_neutral_name(self):
        write_bytes(self.store.path("cvs", "final_v3.pdf"), b"%PDF-1")
        a = self.store.create_app({"company": "Acme", "cv": "final_v3.pdf"})
        documents.refresh_cv(self.store, a, self.store.profile())
        self.assertEqual([f["name"] for f in self.store.files(a["id"])], ["Nora-Lin_Sample_CV.pdf"])
        self.store.update_app(a["id"], {"status": "applied"})
        write_bytes(self.store.path("cvs", "final_v3.pdf"), b"%PDF-1 newer version")
        documents.refresh_cv(self.store, self.store.app(a["id"]), self.store.profile())
        self.assertEqual((self.store.app_dir(a["id"]) / "Nora-Lin_Sample_CV.pdf").read_bytes(), b"%PDF-1")  # what you sent stays as it was

    def test_trying_another_version_keeps_your_own(self):
        write_bytes(self.store.path("cvs", "Technical.pdf"), b"%PDF-library")
        a = self.store.create_app({"company": "Acme", "cv": "own"})
        folder, p = self.store.app_dir(a["id"]), self.store.profile()
        write_bytes(folder / "Nora-Lin_Sample_CV.pdf", b"%PDF-tailored")  # as it was put there before own_cv.pdf existed
        copy = lambda choice: (documents.refresh_cv(self.store, dict(a, cv=choice), p), (folder / "Nora-Lin_Sample_CV.pdf").read_bytes())[1]
        self.assertEqual([copy("own"), copy("Technical.pdf"), copy("own")], [b"%PDF-tailored", b"%PDF-library", b"%PDF-tailored"])
        write_bytes(folder / "own_cv.pdf", b"%PDF-better")
        self.assertEqual(copy("own"), b"%PDF-better")

    def test_letter_page(self):
        a = self.store.create_app({"company": "Acme", "letter": {"title": "Cover letter"}})
        page = documents.letter_html(self.store.profile(), a, "Dear <team>,\n\nHello")
        self.assertIn("Dear &lt;team&gt;,", page)
        self.assertEqual(documents.letter_name(self.store.profile(), a), "Nora-Lin_Sample_Cover_Letter.pdf")


if __name__ == "__main__":
    unittest.main()
