import unittest

from app.fit import judge
from tests.helpers import PROFILE

ME = PROFILE


def read(text, region="EU", title="Software Engineer Intern", today="2026-12-01"):
    return judge(text, ME, region, title, today)


class Fit(unittest.TestCase):
    def verdict(self, text, expected, *words, **kw):
        r = read(text, **kw)
        self.assertEqual(r["verdict"], expected, "%s -> %s" % (text, r))
        for w in words:
            self.assertIn(w, " ".join(r["why"]))
        return r

    def test_level(self):
        self.verdict("You are pursuing a bachelor's or master's degree in computer science.", "open", "Open to bachelor's students")
        self.verdict("Requirements: currently enrolled in a PhD programme in machine learning.", "closed", "PhD")
        self.verdict("You are a master's student in computer science.", "closed", "master's students only")
        self.verdict("We build ships. You like Python.", "check", "does not say")
        self.verdict("You are pursuing a bachelor's degree. A PhD is a plus.", "open")

    def test_length(self):
        self.verdict("Bachelor's students welcome. This is a 6-month internship.", "closed", "6 months")
        self.verdict("Bachelor's students welcome. The internship lasts 10 to 12 weeks.", "open")
        self.verdict("Bachelor's students welcome. Duration: 3 to 6 months.", "open")

    def test_dates(self):
        self.verdict("Bachelor's students welcome. The internship starts in January 2027.", "closed", "January")
        self.verdict("Bachelor's students welcome. The internship runs from June to August 2027.", "check", "June to August")
        self.verdict("Bachelor's students welcome. The internship runs from April 2027 to September 2027.", "check", "April to September")
        self.verdict("Bachelor's students welcome. 10 to 12 weeks between June and September 2027.", "open")

    def test_graduation(self):
        self.verdict("You graduate between December 2027 and July 2028.", "open", "graduation date fits")
        self.verdict("You will graduate by June 2027.", "closed", "graduation")

    def test_visa(self):
        level = "You are pursuing a bachelor's degree. "
        self.verdict(level + "We are unable to offer visa sponsorship.", "closed", "sponsorship", region="US")
        self.verdict(level, "check", "would need a visa for the US", region="US")
        self.verdict(level + "We sponsor visas for interns.", "open", "sponsor visas", region="US")
        self.verdict(level + "You must be a US citizen.", "closed", "citizens", region="US")
        self.verdict(level + "We are unable to offer visa sponsorship.", "open", region="EU")

    def test_language_and_money(self):
        self.verdict("Bachelor's students welcome. You speak fluent German.", "closed", "German")
        self.verdict("Bachelor's students welcome. German is a plus.", "open")
        self.verdict("Bachelor's students welcome. This internship is unpaid.", "closed", "Unpaid")
        self.assertIn("2,000", self.verdict("Bachelor's students welcome. We pay EUR 2,000 per month.", "open")["facts"]["Pay"])

    def test_universities_of_one_country(self):
        there = "You are pursuing a bachelor's degree. You are enrolled at a %s university."
        self.verdict(there % "German", "closed", "German universities")
        self.verdict(there % "Spanish", "open")
        self.verdict(there % "European", "open")

    def test_kinds_of_position(self):
        part = "Bachelor's students welcome. 20 hours per week next to your studies."
        self.verdict(part, "check", "Part-time")
        student = dict(ME, search=dict(ME["search"], positions={"working_student": True}))
        self.assertEqual(judge(part, student, "Germany", "Working Student", "2026-12-01")["verdict"], "open")

    def test_your_languages(self):
        speaks = lambda *known: judge("Bachelor's students welcome. You speak fluent German.", dict(ME, languages=list(known)), "Germany", "Intern", "2026-12-01")["verdict"]
        self.assertEqual([speaks("German (C1)"), speaks("Deutsch"), speaks("German (A2)"), speaks("Spanish")], ["open", "open", "closed", "closed"])

    def test_title_alone(self):
        self.verdict("", "closed", title="Research Intern (PhD)")
        self.verdict("", "closed", title="Data Intern - 6 months")


if __name__ == "__main__":
    unittest.main()
