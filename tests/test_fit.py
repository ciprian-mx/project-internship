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
        self.verdict("Bachelor's students welcome. Gain experience in our internship programme (duration of 6 months).", "closed", "6 months")
        self.verdict("Bachelor's students welcome to this internship, whatever the length of your experience, 6 months or none.", "open")
        for after in ("You work at our client's office for 4 to 6 months per year, after completing the internship.", "After finishing this internship you start with a contract of 12 months."):
            self.assertNotIn("Length", self.verdict("Bachelor's students welcome. " + after, "open")["facts"])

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

    def test_romanian_postings(self):
        ro = lambda text, *a, **kw: self.verdict(text, *a, **dict({"region": "Romania"}, **kw))
        ro("Cerin\u021be: student \u00een anul II sau III la o facultate de informatic\u0103.", "open", "Open to bachelor's students")
        ro("E\u0219ti masterand la informatic\u0103.", "closed", "master's students only")
        ro("E\u0219ti student la informatic\u0103. Stagiul este neremunerat.", "closed", "Unpaid")
        ro("E\u0219ti student la informatic\u0103. Stagiul dureaz\u0103 \u0219ase luni, norm\u0103 \u00eentreag\u0103.", "closed", "6 months")
        ro("E\u0219ti student la informatic\u0103. Cuno\u0219ti limba german\u0103 la nivel avansat.", "closed", "German")
        facts = ro("E\u0219ti student la informatic\u0103. Oferim 4.500 lei brut pe lun\u0103 \u0219i tichete de mas\u0103 de 40 lei.", "open", "Open to students")["facts"]
        self.assertTrue("4.500" in facts["Pay"] and "40 lei" not in facts["Pay"].replace("4.500", ""))

    def test_vouchers_are_not_the_pay(self):
        pay = lambda text: read("Bachelor's students welcome. " + text)["facts"].get("Pay", "")
        for text in ("Meal vouchers worth 40 EUR a day.", "You get 40 EUR meal vouchers.", "Tichete de mas\u0103: 40 lei pe zi.", "On top of the salary you get meal vouchers of 40 EUR."):
            self.assertEqual(pay(text), "", text)
        for text in ("We pay 1,200 EUR a month and meal vouchers.", "Meal vouchers and a salary of 1,200 EUR a month.", "We offer 1,200 EUR a month with lunch vouchers of 40 EUR."):
            self.assertIn("1,200", pay(text), text)

    def test_any_student(self):
        self.verdict("You are enrolled at a university and you like ships.", "open", "no level is named")
        self.verdict("We build ships with many students.", "check", "does not say")

    def test_who_may_not_apply(self):
        for text, verdict, why in (("Students graduating in 2030 or later are not eligible.", "open", "graduation date fits"), ("Students graduating in 2028 or later are not eligible.", "closed", "up to December 2027"),
                                   ("We cannot consider applicants graduating before 2029.", "closed", "January 2029 or later"), ("Candidates graduating in 2026 or earlier are ineligible.", "open", "graduation date fits"),
                                   ("You can work part-time alongside your final year.", "check", "Part-time work")):
            self.verdict("Bachelor's students welcome. " + text, verdict, why)

    def test_the_last_year_or_a_masters(self):
        self.verdict("You are in your final year of a bachelor's degree or in a master's programme.", "closed", today="2026-12-01")
        self.verdict("Bachelor's students welcome. You can write your thesis with us if you like.", "open")

    def test_title_alone(self):
        self.verdict("", "closed", title="Research Intern (PhD)")
        self.verdict("", "closed", title="Data Intern - 6 months")


if __name__ == "__main__":
    unittest.main()
