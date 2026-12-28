import os
import unittest
from unittest import mock

from app import documents
from app.store import StoreError
from app.util import write_bytes
from tests.helpers import WithStore

ONE, TWO = b"%PDF-1.4 /Type /Page %%EOF", b"%PDF-1.4 /Type /Page /Type /Page %%EOF"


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

    def test_the_letter_can_be_copied_too_once_it_is_complete(self):
        a = self.store.create_app({"company": "Acme", "letter": {"title": "Message to the hiring team"}, "answers": [{"q": "Why us?", "a": "The boats."}, {"q": "Anything else?", "a": ""}]})
        own = lambda app, letter="": [(g["title"], [(r["label"], r["value"]) for r in g["rows"]]) for g in documents.copy_sheet(self.store.profile(), app, [], documents.load_messages(), letter) if g.get("kind") == "own"]
        answers, text = [("Why us?", "The boats.")], ("Message to the hiring team, as text", "Dear team,\n\nHello.")
        self.assertEqual(own(a, "Dear team,\n\nHello.\n"), [("Answers for Acme", answers + [text])])
        self.assertEqual(own(a, "Dear team, [say why you like boats]"), [("Answers for Acme", answers)])  # nothing with a gap in it
        self.assertEqual(own(dict(a, answers=[]), "Dear team,\n\nHello."), [("For Acme", [text])])
        self.assertEqual((own(dict(a, letter=None), "Dear team, hello."), own(dict(a, answers=[]))), ([("Answers for Acme", answers)], []))  # this form takes no letter, or there is none yet
        kinds = [g.get("kind") for g in documents.copy_sheet(self.store.profile(), a, [{"q": "When?", "a": "Soon"}], documents.load_messages())]
        self.assertEqual([k for k in kinds if k], ["own", "common", "message"])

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
        self.assertEqual(documents.contact_lines(p["person"]), [[("+34 600 000 000", ""), ("nora@example.com", "mailto:nora@example.com"), ("example.com/me", "https://www.example.com/me/")]])
        long = dict(p["person"], linkedin="https://www.linkedin.com/in/nora-lin-sample-0123456789", github="https://github.com/nora-lin-sample")
        self.assertEqual([[text for text, _ in row] for row in documents.contact_lines(long)],
                         [["+34 600 000 000", "nora@example.com", "example.com/me"], ["linkedin.com/in/nora-lin-sample-0123456789", "github.com/nora-lin-sample"]])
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
        self.assertIn('<a href="mailto:nora@example.com">nora@example.com</a>', page)
        self.assertEqual(documents.letter_name(self.store.profile(), a), "Nora-Lin_Sample_Cover_Letter.pdf")

    def test_the_date_speaks_the_language_of_the_letter(self):
        for text, code, day in (("Dear Acme team,", "en", "3 March 2027"), ("Sehr geehrte Damen und Herren,", "de", "3. März 2027"), ("Madame, Monsieur,", "fr", "3 mars 2027"), ("Estimado equipo de Acme:", "es", "3 de marzo de 2027"), ("", "en", "3 March 2027")):
            self.assertEqual((documents.language(text), documents.day_in(code, "2027-03-03")), (code, day))

    def test_what_the_pdf_of_a_letter_needs(self):
        a = self.store.create_app({"company": "Acme", "letter": {"title": "Cover letter"}})
        state = lambda: documents.letter_pdf(self.store, self.store.app(a["id"]))
        self.assertEqual(state(), "")
        self.store.save_letter(a["id"], "Dear team,\n\nI built [name one thing you built].")
        self.assertEqual(state(), "gaps")
        self.store.save_letter(a["id"], "Dear team,\n\nI built a boat.")
        self.assertEqual(state(), "missing")
        with mock.patch.object(documents, "print_pdf", return_value=ONE):
            name = documents.make_letter_pdf(self.store, a["id"])
        self.assertEqual(state(), "ready")
        letter = self.store.app_dir(a["id"]) / "letter.md"
        later = (self.store.app_dir(a["id"]) / name).stat().st_mtime + 5
        os.utime(letter, (later, later))
        self.assertEqual(state(), "old")
        self.store.update_app(a["id"], {"letter": {"title": "Message to the hiring team"}})
        self.assertEqual(state(), "")  # you copy a message, nobody uploads it

    def test_a_cv_from_text(self):
        text = "## Projects\n### Keyword spotting | Example University | https://example.com/spotter | 2026\n- Error rate from 9% to 4%,\n  on a phone\n- **Python** and <C>\n\n## Skills\nLanguages: Python, C\n---\nSwims."
        self.assertEqual(documents.cv_lines(text), [("section", "Projects"), ("entry", "Keyword spotting | Example University | https://example.com/spotter | 2026"), ("point", "Error rate from 9% to 4%, on a phone"),
                                                    ("point", "**Python** and <C>"), ("section", "Skills"), ("line", "Languages: Python, C"), ("line", "Swims.")])
        page = documents.cv_html(self.store.profile(), text)
        for part in ("<h1>Nora-Lin Sample</h1>", "<h2>Projects</h2>", "<time>2026</time>", '<a href="https://example.com/spotter">example.com/spotter</a>', "<b>Python</b> and &lt;C&gt;", "<b>Languages:</b> Python, C", '<p class="line">Swims.</p>'):
            self.assertIn(part, page)
        self.assertEqual((page.count("<ul>"), page.count("</ul>"), page.count("<li>")), (1, 1, 2))

    def test_a_cv_for_one_application(self):
        a, text = self.store.create_app({"company": "Acme"}), "## Projects\n### Boat | 2026\n- Swims\n## Skills\nPython"
        folder, sizes = self.store.app_dir(a["id"]), []
        real = documents.cv_html

        def page(profile, text, size=10):
            sizes.append(size)
            return real(profile, text, size)
        with mock.patch.object(documents, "print_pdf", side_effect=[TWO, ONE, ONE]), mock.patch.object(documents, "cv_html", page):
            self.assertEqual(documents.make_cv_pdf(self.store, a["id"], text), 1)
            self.assertEqual(sizes, [10, 9.6])  # smaller until it fits on one page
            documents.make_cv_pdf(self.store, a["id"], text + "\nC++")
        self.assertEqual((self.store.app(a["id"])["cv"], (folder / "Nora-Lin_Sample_CV.pdf").read_bytes(), (folder / "own_cv.md").read_text(encoding="utf-8")), ("own", ONE, text + "\nC++"))
        self.assertEqual(sorted(p.suffix for p in self.store.path("trash", "files").rglob("*own_cv*")), [".md", ".pdf"])  # the earlier one
        with self.assertRaisesRegex(StoreError, "no CV in this text"):
            documents.make_cv_pdf(self.store, a["id"], "Sorry, I cannot do this.")


if __name__ == "__main__":
    unittest.main()
