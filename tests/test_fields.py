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

    def test_romanian_titles(self):
        for title, kind in {"Stagiu de practic\u0103 \u00een contabilitate": "Finance", "Practicant resurse umane": "People", "Programator Java - stagiu": "Software", "Inginer mecanic - internship": "Mechanical"}.items():
            self.assertEqual((fields.position_of(title), kind in fields.kind_of(title)), ({"internship"}, True), title)
        self.assertEqual([fields.position_of(x) for x in ("Stagii de practic\u0103 pentru studen\u021bi", "Summer Practice 2027")], [{"internship"}] * 2)
        self.assertEqual([fields.ruled_out(x, {}) for x in ("Stagiu neremunerat", "Stagiu pl\u0103tit")], [True, False])

    def test_ai_data_and_it(self):
        prefs = {"roles": {"ml": 3, "data": 2, "software": 1}}
        for title, kind in {"Paid Internship in AI Application Team": "Machine learning and AI", "Praktikum im Bereich Bildverarbeitung und KI": "Machine learning and AI", "Stage IA appliqu\u00e9e": "Machine learning and AI",
                            "Foundation Models Intern": "Machine learning and AI", "Stage Data - 2027": "Data and analytics", "Data Solutions Intern": "Data and analytics", "IT Summer Internship 2027": "Software"}.items():
            self.assertEqual(fields.kind_of(title, prefs), kind, title)
        for title in ("AI Video Creator Intern", "Farm Intern - Ames, IA", "Data Center Technician Intern", "Data Entry Intern", "Make it work: Intern", "Stagiaire, j'ai 20 ans"):
            self.assertEqual(fields.kinds(title, prefs), [], title)
        self.assertTrue(fields.ruled_out("Chemical Engineering Intern", prefs))
        self.assertTrue(fields.ruled_out("AI Marketing Intern", prefs))

    def test_a_title_that_names_no_kind_of_work(self):
        for title in ("Summer Internship 2027", "Technical Internship at Acme (TM)", "Internship / Stagiu de practic\u0103", "Future Makers (Internship Programme 2027)", "Intern (m/f/d)", "Practica Acme (2027)", "Summer Internship 2027 - Graz"):
            self.assertTrue(fields.is_programme(title, "Acme Graz, Austria"), title)
        for title in ("Buyer Intern", "Internship - Fire Fighter", "Internship 2027 - Customs", "Harbour Pilot - Internship", "Stage 2027 - Ing\u00e9nieur Production"):
            self.assertFalse(fields.is_programme(title, "Acme Graz, Austria"), title)

    def test_what_a_programme_is_about(self):
        prefs = {"roles": {"software": 3, "data": 2, "law": 1, "sales": 0}, "words": {"Kotlin": 2}}
        names = lambda text: [name for _, name in fields.kinds_in(text, prefs)]
        self.assertEqual(names("Our programme: meet engineers, learn about our platform and systems.\nWe keep your data.\nYour data is safe."), [])  # such words stand in every text
        self.assertEqual(names("You join our software team as a backend developer. Kotlin helps. Our sales team sells to customers."), ["Software", "Kotlin"])
        self.assertEqual(names("We are a software company."), [])  # one word says nothing about the work
        about = "Acme is a leading group with 900 employees and a portfolio of software.\nAcme este lider, iar compania are 900 de angaja\u021bi \u0219i un portofoliu de software."
        self.assertEqual(names(about + "\nYou help our purchasing team."), [])  # nor does what the company says about itself
        self.assertEqual(names(about + "\nYou write software in Kotlin.\nYou test software."), ["Software", "Kotlin"])
        self.assertEqual(names("The programme has three tracks:\n- Software: firmware for chips\n- Analog design\nFor the software track you know C."), ["Software"])
        self.assertEqual(names(""), [])


if __name__ == "__main__":
    unittest.main()
