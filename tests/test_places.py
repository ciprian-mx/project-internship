import unittest

from app import places
from app.places import best_region, country_of
from app.util import posting_id, slug


class Places(unittest.TestCase):
    def test_countries(self):
        for place, country in {"Zürich, Switzerland": "Switzerland", "Bucharest": "Romania", "Dublin, Ireland": "Ireland", "Dublin, OH": "US", "London, ON": "Canada", "London": "UK",
                               "Paris, France": "France", "Paris, TX": "US", "Remote": "", "Remote, US": "US", "Remote - Canada": "Canada", "Cambridge, MA": "US", "Cambridge, UK": "UK",
                               "Tokyo, Japan": "Japan", "": "", "Munich, DE": "Germany", "Bangalore, IN": "India", "Tel Aviv, IL": "Israel", "Chicago, IL": "US", "Holland, MI": "US",
                               "Santa Fe, New Mexico": "US", "Atlanta, Georgia": "US", "Tbilisi, Georgia": "Georgia (country)", "Casablanca, MA": "Morocco", "EMEA": "Europe",
                               "Jersey City, New Jersey, United States": "US", "IE-Shannon": "Ireland", "Remote - DE": "Germany", "Iași": "Romania", "Botoșani": "Romania", "Bacău, BC, RO": "Romania", "Arad, AR, RO": "Romania",
                               "Little Rock, AR": "US"}.items():
            self.assertEqual(country_of(place), country, place)

    def test_a_city_with_two_names(self):
        for mine, loc in (("Bucharest", "Bucure\u0219ti, Romania"), ("Bucure\u0219ti", "Bucharest, RO"), ("Munich", "M\u00fcnchen"), ("Cluj-Napoca", "Cluj, Romania"), ("Copenhagen", "K\u00f8benhavn, Denmark"), ("Graz", "Graz, Austria")):
            self.assertEqual(places.decide(loc, {mine: 3, "Romania": 1, "EU": 1}), mine, loc)
        self.assertEqual(places.decide("Munich, Germany", {"Vienna": 3, "EU": 1}), "EU")
        self.assertFalse(places.names_city("Romania", "Roma"))

    def test_the_city_in_a_title(self):
        self.assertEqual(places.city("Internship in Târgu Mureș 2027"), ("targu mures", "Romania"))
        self.assertEqual(places.city("New York Sales Intern", start=True), ("new york", "US"))
        self.assertEqual([places.city("Sales Intern New York", start=True), places.city("Sales Intern")], [("", "")] * 2)

    def test_the_most_exact_entry_decides(self):
        self.assertEqual(best_region(["Lyon"], {"EU": 3, "France": 0}), "France")
        self.assertEqual(best_region(["Berlin"], {"Berlin": 3, "Germany": 1}), "Berlin")
        self.assertEqual(best_region(["Munich"], {"Berlin": 3, "Germany": 1}), "Germany")
        self.assertEqual(best_region(["Oslo"], {"EU": 1, "Nordics": 3}), "Nordics")
        self.assertEqual(best_region(["Tokyo"], {"EU": 3}), "Other")
        self.assertEqual(best_region(["Tokyo"], {}), "Japan")  # nothing chosen: every place counts

    def test_remote_work_inside_a_country_needs_the_right_to_work_there(self):
        spanish = places.may_work({"person": {"citizenship": ["Spain"]}})
        self.assertEqual(best_region(["Remote, Germany"], {"Remote": 3}, spanish), "Remote")
        self.assertEqual(best_region(["Remote, US"], {"Remote": 3}, spanish), "Other")

    def test_what_you_type(self):
        for typed, name in {"deutschland": "Germany", "usa": "US", "European Union": "EU", "CH": "Switzerland", "elsewhere": "Other", " cluj ": "cluj", "Bavaria": "Bavaria"}.items():
            self.assertEqual(places.canonical(typed), name)

    def test_right_to_work(self):
        ok = lambda place, **p: places.rights(p, place)["ok"]
        eu = {"person": {"citizenship": ["Spain"]}}
        self.assertEqual([ok(x, **eu) for x in ("Spain", "Germany", "Norway", "Switzerland", "UK", "US", "Remote")], [True, True, True, True, False, False, None])
        self.assertEqual([ok(x, person={"citizenship": ["Ireland"]}) for x in ("UK", "US")], [True, False])
        self.assertEqual([ok(x, person={"citizenship": ["India"]}) for x in ("India", "Germany")], [True, False])
        self.assertIsNone(ok("Germany"))  # the app does not guess when it does not know your citizenship
        self.assertTrue(ok("Germany", person={"citizenship": ["India"]}, work={"EU": {"ok": True, "right": "Yes, I have a residence permit"}}))
        self.assertFalse(ok("France", work={"EU": {"ok": True}, "France": {"ok": False}}))

    def test_bare_remote_belongs_to_the_named_place(self):
        wish = {"Remote": 2, "Canada": 0, "EU": 3}
        self.assertEqual(best_region(["Remote or hybrid", "Lisbon"], {"Remote": 3, "EU": 1}), "EU")
        self.assertEqual(best_region(["Toronto, Canada", "Remote"], wish), "Canada")
        self.assertEqual(best_region(["Remote"], wish), "Remote")
        self.assertEqual(best_region(["Toronto, Canada", "Berlin, Germany"], wish), "EU")


class Ids(unittest.TestCase):
    def test_same_posting_same_id(self):
        same = ["https://boards.greenhouse.io/acme/jobs/1234567", "https://job-boards.greenhouse.io/acme/jobs/1234567?utm_source=list", "https://acme.example/careers?gh_jid=1234567&ref=x"]
        self.assertEqual(len({posting_id(u) for u in same}), 1)

    def test_other_posting_other_id(self):
        self.assertNotEqual(posting_id("https://acme.example/jobs?id=1"), posting_id("https://acme.example/jobs?id=2"))
        self.assertNotEqual(posting_id("https://go.example/aBc"), posting_id("https://go.example/abc"))
        self.assertEqual(posting_id("https://jobs.apple.com/en-us/details/200111222"), posting_id("https://jobs.apple.com/de-de/details/200111222-1251/some-intern?team=X"))

    def test_folder_names(self):
        self.assertEqual(slug("Zürich & Söhne", "Intern (m/w/d)"), "zurich-sohne-intern-m-w-d")
        self.assertEqual(slug("CON"), "con-x")  # Windows does not allow a folder called con


if __name__ == "__main__":
    unittest.main()
