"""Job sites that show the postings of many companies."""
import datetime as dt
import unittest
from unittest import mock

from app import sources


def job(n, title, company="Acme", place="Iasi", date="30-12-2026", at=None):
    return """<div class="job-item p-3"><a href="/jobs/%d/x"><img title="%s"/></a> <a  title="%s" class="job-title" href="/jobs/%d/x"><h5>%s </h5></a> <p class="company-name"> <span>%s</span> </p>
        <small><i class="far fa-calendar-alt"></i> %s </small> <span><i class="fa fa-map-marker-alt"></i> %s</span></div>""" % (n, company, title, n, title, company, date, place)


class Hipo(unittest.TestCase):
    def test_one_page(self):
        page = job(1, "Data Internship") + job(2, "Tax Intern @Globex", "HIPO", "Hybrid, BUCURESTI") + job(3, "ID512 Design Intern", place="Viena, Austria") + job(4, "Support Student", place="Hybrid") + "".join(
            job(10 + i, x) for i, x in enumerate(("Auditor Intern", "Specialist Control Intern", "Programe de trainee", "Career Fair 2027", "Curs Python - inscrieri gratuite")))
        p = sources.hipo_list(page)
        self.assertEqual([(x["title"], x["company"], x["locations"], x["posted"]) for x in p], [
            ("Data Internship", "Acme", ["Iasi, Romania"], "2026-12-30"), ("Tax Intern", "Globex", ["Bucuresti, Romania"], "2026-12-30"), ("Design Intern", "Acme", ["Viena, Romania", "Austria"], "2026-12-30"),
            ("Support Student", "Acme", ["Romania"], "2026-12-30")])
        self.assertEqual((p[0]["url"], p[0]["source"], p[0]["intern"], sources.hipo_list(page, True)[0]["intern"]), ("https://www.hipo.ro/jobs/1/x", "Hipo", False, True))

    def test_who_the_job_is_with(self):
        for title, expected in {"Tax Intern - Acme": ("Tax Intern", "Acme"), "Acme - Analyst Internship": ("Analyst Internship", "Acme"), "Data Intern | Acme | Bucuresti": ("Data Intern", "Acme"),
                                "Student Program at Acme (Graz)": ("Student Program at Acme (Graz)", "Acme"), "Marketing Intern - Iasi": ("Marketing Intern - Iasi", ""), "Sales Intern - Marketing": ("Sales Intern - Marketing", "")}.items():
            self.assertEqual(sources.employer(title), expected, title)

    def load(self, pages, **positions):
        asked = []

        def fetch(url, *a, **k):
            asked.append(url.split("cautajob/")[1])
            return pages.get(asked[-1], "")
        with mock.patch.object(sources, "fetch", side_effect=fetch):
            return sources.from_hipo(sources.Context({"search": {"regions": {"Romania": 3}, "positions": positions or {"internship": True}}})), asked

    def test_reads_page_after_page_while_there_is_something(self):
        word = "Toate-Domeniile/Toate-Orasele/intern"
        found, asked = self.load({"Internship/Toate-Orasele": job(1, "Student Support"), word: job(1, "Student Support") + job(2, "Data Intern") + word + "/2", word + "/2": job(3, "Head of Sales") + word + "/3"})
        self.assertEqual([(p["title"], p["intern"]) for p in sorted(found, key=lambda p: p["url"])], [("Student Support", True), ("Data Intern", False)])  # once, although it is in two lists
        self.assertIn(word + "/2", asked)
        self.assertNotIn(word + "/3", asked)
        self.assertFalse([x for x in asked if "junior" in x])

    def test_other_kinds_of_position(self):
        self.assertTrue(any("junior" in x for x in self.load({}, graduate=True)[1]))
        self.assertTrue(all("working-student" in x for x in self.load({}, working_student=True)[1]))


class Juniors(unittest.TestCase):
    def test_one_page(self):
        row = lambda n, title, where, source: """<li class="job"> <h3>%s </h3> <strong> %s </strong> <a href="https://juniors.ro/jobs/%d/link">Detalii</a>
            <ul> <li> <strong>Companie:</strong> Acme </li> <li> <strong>Sursa:</strong> %s </li> </ul> </li>""" % (title, where, n, source)
        page = row(1, "Junior Data &amp; AI Analyst", "Iași, Cluj-Napoca | 2 zile în urmă", "acme.example") + row(2, "Java Intern", "București | o săptămână în urmă", "Linkedin") + row(3, "QA Intern", "Remote | o lună în urmă", "acme.example")
        p = sources.juniors_list(page, dt.date(2026, 12, 30))
        self.assertEqual([(x["title"], x["company"], x["locations"], x["posted"], x["url"]) for x in p], [
            ("Junior Data & AI Analyst", "Acme", ["Iași, Romania", "Cluj-Napoca, Romania"], "2026-12-28", "https://juniors.ro/jobs/1/link"), ("QA Intern", "Acme", ["Remote, Romania"], "2026-11-30", "https://juniors.ro/jobs/3/link")])


class Catalog(unittest.TestCase):
    def test_the_sites_of_a_country_are_read_when_it_is_wanted(self):
        on = lambda *countries: {x["id"] for x in sources.catalog({"search": {"season": 2027, "regions": {x: 3 for x in countries}, "roles": {"software": 3}}}) if x["on"]}
        self.assertTrue({"hipo", "juniors"} <= on("Romania"))
        self.assertTrue({"hipo", "juniors"} <= on("EU"))
        self.assertFalse({"hipo", "juniors"} & on("Canada"))


if __name__ == "__main__":
    unittest.main()
