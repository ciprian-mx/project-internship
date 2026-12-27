import datetime as dt
import io
import unittest
import zipfile
import zlib

from app import demo, pdf, resume

DAY = dt.date(2026, 12, 23)
ENGLISH = """Nora-Lin Sample
Utrecht, Netherlands | nora.sample@example.com | +31 6 00000000 | linkedin.com/in/nora-sample | github.com/norasample-example
EDUCATION
Example University, Utrecht, Netherlands\tSep 2024 – Jul 2028 (expected)
BSc in Mechanical Engineering, GPA: 8.1/10
• Relevant coursework: thermodynamics, materials
Example High School, Diploma\t2018 – 2024
EXPERIENCE
Mechanical Engineering Intern, Harbour Tools\tJun 2026 – Aug 2026
• Built CAD models in SolidWorks and tested them in MATLAB
SKILLS
Software: SolidWorks, MATLAB, Python
Methods: finite element analysis, technical drawing
LANGUAGES
Dutch (native), English (C1), German (A2)"""
GERMAN = """LENA BEISPIEL
Leipzig, Deutschland · lena.beispiel@example.org · 0151 0000 0000
Ausbildung
10/2025 – heute
Master of Science Betriebswirtschaftslehre
Universität Beispielstadt, Deutschland
10/2022 – 09/2025
Bachelor of Science Wirtschaftswissenschaften
Hochschule Musterstadt
08/2014 – 06/2022
Abitur, Gymnasium Musterstadt
Kenntnisse
SAP, MS Excel, DATEV
Sprachen
Deutsch – Muttersprache
Englisch – C1"""


def read(text, name="cv.txt"):
    return resume.read(name, text.encode("utf-8"), DAY)


def word(paragraphs):
    """A Word file with [(text, size in half points)]."""
    space = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = "".join('<w:p><w:r><w:rPr><w:sz w:val="%d"/></w:rPr><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % (size, text) for text, size in paragraphs)
    rels = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Type="http://x/hyperlink" Target="https://github.com/norasample-example"/></Relationships>'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document %s><w:body>%s</w:body></w:document>' % (space, body))
        z.writestr("word/_rels/document.xml.rels", rels)
    return out.getvalue()


class Details(unittest.TestCase):
    def test_person(self):
        p = read(ENGLISH)["person"]
        self.assertEqual((p["first_name"], p["last_name"], p["email"], p["phone"]), ("Nora-Lin", "Sample", "nora.sample@example.com", "+31 6 00000000"))
        self.assertEqual((p["city"], p["country"], p["linkedin"], p["github"]), ("Utrecht", "Netherlands", "https://www.linkedin.com/in/nora-sample", "https://github.com/norasample-example"))

    def test_studies(self):
        s = read(ENGLISH)["studies"]
        self.assertEqual((s["university"], s["country"], s["degree"], s["level"]), ("Example University", "Netherlands", "BSc in Mechanical Engineering", "bachelor"))
        self.assertEqual((s["start"], s["graduation"], s["year"], s["years"], s["grade"]), ("2024-09", "2028-07", 3, 4, "8.1/10"))

    def test_suggests_a_few_fields(self):
        for degree, first in (("BSc Economics and Business Economics", "finance"), ("BSc Computer Science", "software"), ("MSc Mechanical Engineering", "mechanical"), ("Bachelor of Laws", "law")):
            roles = resume.suggested_roles(degree)
            self.assertEqual((roles.get(first), 1 <= len(roles) <= 4), (3, True), (degree, roles))
        self.assertEqual(resume.suggested_roles("BSc Astrology"), {})
        for title, field in (("Student assistant, University library", []), ("Student assistant in the logistics department", ["operations"]), ("Research assistant, Institute of Physics", ["research"])):
            self.assertEqual(list(resume.suggested_roles("BSc Astrology", [title])), field)

    def test_everything_on_one_line(self):
        s = read("Nora-Lin Sample\nnora.sample@example.com\n\nEducation\nExample University Utrecht, BSc Economics and Business Economics, Sep 2024 - Jun 2027\n\nSkills\nExcel, SQL\n")["studies"]
        self.assertEqual((s["university"], s["degree"], s["start"], s["graduation"]), ("Example University Utrecht", "BSc Economics and Business Economics", "2024-09", "2027-06"))

    def test_the_latest_studies_count_and_school_does_not(self):
        s = read(GERMAN)["studies"]
        self.assertEqual((s["level"], s["start"], s["university"], s["year"]), ("master", "2025-10", "Universität Beispielstadt", 2))
        self.assertNotIn("graduation", s)

    def test_languages_and_skills(self):
        d = read(ENGLISH)
        self.assertEqual(d["languages"], ["Dutch (native)", "English (C1)", "German (A2)"])
        self.assertEqual(read(GERMAN)["languages"], ["German (native)", "English (C1)"])
        for skill in ("SolidWorks", "MATLAB", "Python", "finite element analysis"):
            self.assertIn(skill, d["skills"])
        self.assertEqual(d["skills"].count("MATLAB"), 1)

    def test_what_to_look_for(self):
        self.assertEqual(read(ENGLISH)["search"]["roles"]["mechanical"], 3)
        self.assertEqual(read(ENGLISH)["search"]["home"], "Netherlands")
        self.assertIn("finance", read(GERMAN)["search"]["roles"])

    def test_names(self):
        name = lambda *lines, email="", hints=(): resume.name_of([(x, 0) for x in lines], email, hints)
        self.assertEqual(name("Curriculum Vitae", "Joost van Voorbeeld"), ("Joost", "van Voorbeeld"))
        self.assertEqual(name("EXEMPLU Ana-Maria", email="ana.maria.exemplu@example.com"), ("Ana-Maria", "Exemplu"))
        self.assertEqual(name("Exemplu Ana", hints=["ana-exemplu-0a1b2"]), ("Ana", "Exemplu"))
        self.assertEqual(name("Software Engineer", "Berlin, Germany"), ("", ""))
        self.assertEqual(resume.name_of([("Data Science Club", 11), ("Ines Vale", 24), ("Work Experience", 13)]), ("Ines", "Vale"))

    def test_periods(self):
        first = lambda text: resume.spans(text)[0][:2]
        self.assertEqual(first("Sept. 2024 – present"), ((2024, 9), (9999, 0)))
        self.assertEqual(first("2021-2024"), ((2021, 0), (2024, 0)))
        self.assertEqual(first("10/2022 bis 09/2025"), ((2022, 10), (2025, 9)))
        self.assertEqual(first("iulie 2025 – august 2025"), ((2025, 7), (2025, 8)))
        self.assertEqual(resume.spans("+49 151 0000 0000"), [])

    def test_year_of_study(self):
        year = lambda start, end, day=DAY: resume.year_of_study(start, end, day)
        self.assertEqual(year("2024-09", "2028-07"), (3, 4))
        self.assertEqual(year("2025-02", "2029-01"), (2, 4))
        self.assertEqual(year("2025-10", ""), (2, None))
        self.assertEqual(year("2020-09", "2024-07"), (4, 4))
        self.assertEqual(year("", "2024-07"), (None, None))

    def test_nothing_is_made_up(self):
        d = read("Some notes about a harbour, written down for nobody in particular. They hold no address and no studies at all.")
        self.assertEqual((d["person"], d["studies"], d["languages"], d["search"]), ({}, {}, [], {"roles": {}}))


class Files(unittest.TestCase):
    def test_word(self):
        d = resume.read("cv.docx", word([(x.replace("\t", " "), 44 if i == 0 else 22) for i, x in enumerate(ENGLISH.split("\n"))]), DAY)
        self.assertEqual((d["person"]["first_name"], d["person"]["github"], d["studies"]["graduation"]), ("Nora-Lin", "https://github.com/norasample-example", "2028-07"))

    def test_latex(self):
        d = read(r"""\documentclass{article}\begin{document}\textbf{\Huge Nora-Lin Sample}\\ \href{mailto:nora.sample@example.com}{Email}
\section*{Education}\textbf{Example University} \hfill Utrecht, Netherlands\\ BSc in Physics \hfill Sep 2024 -- Jul 2027
\section*{Skills} \begin{itemize}\item Python, C\#, 100\% curiosity\end{itemize}\end{document}""", "cv.tex")
        self.assertEqual((d["person"]["email"], d["person"]["last_name"], d["studies"]["graduation"]), ("nora.sample@example.com", "Sample", "2027-07"))
        self.assertIn("C#", d["skills"])

    def test_what_cannot_be_read_says_what_to_do(self):
        for name, data, words in (("cv.doc", b"\xd0\xcf\x11\xe0" + b"x" * 90, "PDF"), ("photo.jpg", bytes(range(256)) * 20, "PDF, Word or plain text"), ("cv.txt", b"hello", "almost no text"),
                                  ("scan.pdf", demo.small_pdf(["x"]), "picture"), ("cv.docx", b"PK\x03\x04broken", "Save it as PDF")):
            with self.assertRaises(resume.Unreadable) as e:
                resume.read(name, data)
            self.assertIn(words, str(e.exception))

    def test_a_word_file_with_declarations_is_refused(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("word/document.xml", '<?xml version="1.0"?><!DOCTYPE a [<!ENTITY b "bbbb">]><a>&b;</a>')
        with self.assertRaises(resume.Unreadable):
            resume.read("cv.docx", out.getvalue())


def file(*objects):
    """A PDF from its objects, without a table of positions: the reader finds them by themselves."""
    return b"%PDF-1.5\n" + b"".join(b"%d 0 obj\n%s\nendobj\n" % (i, x) for i, x in enumerate(objects, 1)) + b"trailer << /Root 1 0 R >>\n%%EOF\n"


def stream(data, more=b""):
    packed = zlib.compress(data)
    return b"<< /Length %d /Filter /FlateDecode %s >>\nstream\n%s\nendstream" % (len(packed), more, packed)


PAGES = (b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")


class Pdf(unittest.TestCase):
    def lines(self, content, font=b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>", *more):
        page = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"
        return pdf.read(file(*PAGES, page, stream(content), font, *more))["lines"]

    def test_lines_and_sizes(self):
        got = self.lines(b"BT /F1 24 Tf 60 780 Td (Ines Vale) Tj /F1 11 Tf 0 -30 Td (Valencia, Spain) Tj ET")
        self.assertEqual(got, [("Ines Vale", 24), ("Valencia, Spain", 11)])

    def test_words_that_are_set_apart(self):
        got = self.lines(b"BT /F1 10 Tf 60 700 Td [(Exam) 20 (ple) -300 (University)] TJ ET BT /F1 10 Tf 450 700 Td (2024) Tj ET")
        self.assertEqual(got[0][0], "Example University\t2024")

    def test_a_date_at_the_margin_that_was_written_first(self):
        got = self.lines(b"BT /F1 10 Tf 480 700 Td (2024) Tj ET BT /F1 10 Tf 60 760 Td (Ines Vale) Tj 0 -60 Td (Example University) Tj 0 -14 Td (Physics) Tj ET")
        self.assertEqual([t for t, _ in got], ["Ines Vale", "Example University\t2024", "Physics"])

    def test_letters_with_a_table(self):
        """Browsers and Word number the letters of a font, and a table says which letter is which."""
        table = stream(b"begincmap 1 begincodespacerange <0000> <FFFF> endcodespacerange 2 beginbfchar <0001> <0049> <0002> <00E9> endbfchar 1 beginbfrange <0003> <0005> <0061> endbfrange endcmap")
        font = b"<< /Type /Font /Subtype /Type0 /Encoding /Identity-H /ToUnicode 6 0 R /DescendantFonts [<< /Type /Font /Subtype /CIDFontType2 /DW 600 >>] >>"
        self.assertEqual(self.lines(b"BT /F1 12 Tf 60 700 Td <00010003000400050002> Tj ET", font, table)[0][0], "Iabc\u00e9")

    def test_links(self):
        page = b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> /Annots [<< /Subtype /Link /A << /S /URI /URI (https://github.com/example) >> >>] >>"
        got = pdf.read(file(*PAGES, page, stream(b"BT /F1 11 Tf 60 700 Td (GitHub) Tj ET"), b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"))
        self.assertEqual(got["links"], ["https://github.com/example"])

    def test_a_locked_file(self):
        with self.assertRaises(pdf.Unreadable) as e:
            pdf.read(demo.small_pdf(["Ines Vale"]).replace(b"/Root 1 0 R", b"/Root 1 0 R /Encrypt 9 0 R"))
        self.assertIn("password", str(e.exception))

    def test_broken_files_do_not_hang(self):
        good = demo.small_pdf(["Ines Vale, Example University"] * 20)
        for data in (b"%PDF-1.4", good[:300], good.replace(b"endobj", b"endxxx"), good.replace(b"/Kids [3 0 R]", b"/Kids [2 0 R]")):
            try:
                pdf.read(data)
            except pdf.Unreadable:
                pass


if __name__ == "__main__":
    unittest.main()
