import datetime as dt
import unittest

from app import fields

TECH = {"roles": {"ml": 3, "software": 2, "research": 2, "data": 1}}


class Fields(unittest.TestCase):
    def names(self, title, prefs, **kw):
        return [] if fields.ruled_out(title, prefs) else [n for _, n in fields.kinds(title, prefs, **kw)]

    def test_software_is_not_everything_with_engineer(self):
        self.assertEqual(self.names("Machine Learning Engineer Intern", TECH)[0], "Machine learning and AI")
        for title in ("Mechanical Engineer Intern", "Sales Engineer Intern", "Hardware Intern", "Senior Software Engineer", "Product Manager Intern", "Marketing Intern", "Civil Engineer Intern"):
            self.assertEqual(self.names(title, TECH), [], title)

    def test_a_title_that_only_says_ai(self):
        for title in ("AI Intern", "Intern, AI", "Internship - AI", "Applied AI Intern", "Generative AI Internship", "GenAI Intern", "AI Trainee (m/f/d)", "Stage AI"):
            self.assertEqual(self.names(title, {"roles": {"ml": 3}}), ["Machine learning and AI"], title)
        for title in ("Retail Intern", "Marketing Intern, AI", "AI Sales Intern", "Email Intern"):
            self.assertEqual(self.names(title, {"roles": {"ml": 3}}), [], title)

    def test_other_fields_find_what_others_skip(self):
        for key, title in {"marketing": "Social Media Marketing Intern", "mechanical": "Mechanical Engineer Intern", "finance": "Investment Banking Summer Analyst", "law": "Legal Intern", "design": "UX Design Intern",
                           "life": "Clinical Research Intern", "civil": "Civil Engineer Intern", "people": "HR Intern", "sales": "Business Development Intern", "hospitality": "Hotel Operations Intern",
                           "operations": "Supply Chain Intern", "product": "Product Manager Intern", "energy": "Renewable Energy Intern", "media": "Video Editor Intern", "education": "Teaching Assistant Intern"}.items():
            self.assertEqual(self.names(title, {"roles": {key: 3}}), [fields.NAMES[key]], title)
            self.assertEqual(self.names("Backend Software Engineer Intern", {"roles": {key: 3}}), [], key)

    def test_nothing_chosen_means_everything(self):
        for title in ("Marketing Intern", "Software Intern", "Legal Intern"):
            self.assertTrue(self.names(title, {}), title)

    def test_your_own_words(self):
        prefs = {"roles": {"software": 1}, "words": {"quantum": 3, "sales engineer": 2}}
        self.assertEqual(self.names("Quantum Hardware Intern", prefs), ["Quantum"])
        self.assertEqual(self.names("Sales Engineer Intern", prefs), ["Sales engineer", "Software"])
        self.assertEqual(self.names("Senior Quantum Engineer", prefs), [])

    def test_the_department_helps_when_the_title_says_nothing(self):
        self.assertEqual(self.names("Summer Intern", {"roles": {"marketing": 2}}, department="Marketing"), ["Marketing and communication"])


class Positions(unittest.TestCase):
    def test_internships_in_many_languages(self):
        for title in ("Software Intern", "Praktikum Softwareentwicklung", "Stage - Data", "Stagiaire marketing", "Tirocinio curriculare", "Becario de ingeniería", "Prácticas en marketing", "Staż IT", "Estágio em Finanças",
                      "Stagiu de vară", "Summer Analyst"):
            self.assertTrue(fields.position_fits(title, {}), title)
        for title in ("Software Engineer", "Stage Manager", "Internal Auditor", "Working Student Data"):
            self.assertFalse(fields.position_fits(title, {}), title)

    def test_other_kinds_only_when_you_want_them(self):
        for key, title in {"working_student": "Werkstudent Data Science (m/w/d)", "coop": "Software Co-op", "thesis": "Master Thesis: Graph Learning", "placement": "Industrial Placement, Finance", "graduate": "Graduate Programme 2027",
                           "apprenticeship": "Alternance Marketing"}.items():
            self.assertFalse(fields.position_fits(title, {}), title)
            self.assertTrue(fields.position_fits(title, {"positions": {key: True}}), title)


class Terms(unittest.TestCase):
    def test_which_summer(self):
        self.assertEqual([fields.next_season(dt.date(2026, m, 1)) for m in (3, 8, 9, 12)], [2026, 2026, 2027, 2027])

    def test_time_of_the_year(self):
        summer = {"season": 2027}
        fits = lambda title, listed=(), prefs=summer: fields.term_fits(title, list(listed), prefs)
        self.assertEqual([fits("Intern, Summer 2027"), fits("Intern, Summer 2026"), fits("Fall Intern"), fits("Intern 2028"), fits("Intern"), fits("Spring Boot Intern")], [True, False, False, False, True, True])
        self.assertEqual([fits("Intern", ["Summer 2027"]), fits("Intern", ["Fall 2027"]), fits("Intern", ["Fall 2027"], {"season": 2027, "terms": ["autumn"]})], [True, False, True])
        self.assertTrue(fits("Intern, Summer 2029", prefs={"season": 0}))

    def test_from_your_free_months(self):
        self.assertEqual(fields.terms_between("2027-07-01", "2027-09-30"), ["summer"])
        self.assertEqual(fields.terms_between("2027-02-01", "2027-08-31"), ["spring", "summer"])
        self.assertEqual(fields.terms_between("", ""), ["summer"])


if __name__ == "__main__":
    unittest.main()
