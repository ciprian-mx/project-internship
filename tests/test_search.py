import datetime as dt
import json
import threading
import unittest
from pathlib import Path
from unittest import mock

from app import boards, paths, places, postings, search, sources
from app.store import StoreError
from app.util import today, write_json
from tests.helpers import PROFILE, WithStore


def posting(company, title, place, n, **kw):
    return sources.post(company, title, [place], "https://jobs.example/%s/%d" % (company.lower(), n), today(), "Ashby", intern=True, text=kw.pop("text", ""), **kw)


class Search(WithStore):
    def setUp(self):
        super().setUp()
        write_json(self.store.path(".cache", "yc.json"), {"made": today(), "names": {"harbour": "W24"}})
        long = " We build tools for sailors and we care about clear code." * 5
        self.posts = [
            posting("Harbour", "Machine Learning Intern", "Berlin, Germany", 1, text="You are pursuing a bachelor's degree." + long),
            posting("Quay", "Software Engineer Intern", "Paris, France", 2, text="You are enrolled in a PhD programme." + long),
            posting("Dock", "Sales Intern", "Berlin, Germany", 3, text=long),
            posting("Pier", "Software Engineer Intern", "Tokyo, Japan", 4, text=long),
            posting("Buoy", "Software Engineer Intern", "Madrid, Spain", 5),
        ]

    def run_search(self):
        with mock.patch.object(sources, "loaders", return_value=[("list", "List", lambda: self.posts)]), \
                mock.patch.object(sources, "read_boards", return_value=([], {}, [], [])), mock.patch.object(postings, "read", side_effect=postings.Unreadable("the site answered 403")):
            return search.run(self.store)

    def test_finds_judges_and_remembers(self):
        r = self.run_search()
        m = {x["company"]: x for x in self.store.matches().values()}
        self.assertEqual(sorted(m), ["Buoy", "Harbour", "Quay"])  # no sales, no region you did not ask for
        self.assertEqual((m["Harbour"]["state"], m["Harbour"]["fit"]["verdict"], m["Harbour"]["kind"]), ("new", "open", "startup"))
        self.assertEqual(m["Quay"]["state"], "closed")
        self.assertEqual(m["Buoy"]["fit"]["verdict"], "unread")
        self.assertEqual((r["new"], r["closed"]), (2, 1))
        self.assertEqual((m["Harbour"]["region"], m["Harbour"]["country"]), ("EU", "Germany"))
        self.assertEqual(self.run_search()["new"], 0)

    def test_every_place_gets_its_turn(self):
        ranked = [{"region": r, "n": n} for r, most in (("EU", 9), ("Japan", 3), ("US", 2)) for n in range(most)]
        order = search.in_turns(ranked, {"EU": 3, "Japan": 2, "US": 1})
        self.assertEqual("".join(p["region"][0] for p in order), "EEEJEEEJUEEEJU")
        self.assertEqual([p["n"] for p in order if p["region"] == "EU"], list(range(9)))  # the best first in each place
        self.assertEqual(search.in_turns(ranked, {}), ranked)  # anywhere: only the fit counts

        self.store.save_profile({"search": {"regions": {"EU": 3, "Japan": 2}}})
        closed = "You are enrolled in a PhD programme. " + "We build tools for sailors and we care about clear code. " * 8
        posts = [posting("Firm%d" % n, "Software Engineer Intern", "Lyon, France", n, text=closed) for n in range(40)] + [posting("Pier", "Software Engineer Intern", "Tokyo, Japan", 50, text=LONG)]
        profile, companies = self.store.profile(), search.load_companies(self.store)
        ranked = search.shortlist(posts, profile, search.Startups(companies, self.store.path(".cache", "yc.json")), self.store)
        found = search.pick(self.store, ranked, profile, lambda *a: None, search.Clock(), open_limit=8, workers=2)
        self.assertEqual([m["company"] for m in found.values() if m["state"] == "new"], ["Pier"])  # although 40 others stand before it
        self.assertLess(len(found), 12)

    def test_a_posting_comes_in_only_once(self):
        self.run_search()
        there = next(m for m in self.store.matches().values() if m["company"] == "Harbour")["url"]
        moved = {"text": LONG, "deadline": "", "url": there}
        self.posts = [posting("Harbour Labs", "Perception Intern, Software", "Hamburg, Germany", 7),  # another name and title, but its link leads to the same page
                      posting("Buoy", "Software Engineering Internship 2027", "Barcelona, Spain", 8, text=LONG),  # the same role in other words
                      posting("Mole", "Software Development Intern", "Lisbon, Portugal", 9, text=LONG)]
        with mock.patch.object(sources, "loaders", return_value=[("list", "List", lambda: self.posts)]), mock.patch.object(sources, "read_boards", return_value=([], {}, [], [])), \
                mock.patch.object(postings, "read", return_value=moved) as read:
            self.assertEqual(search.run(self.store)["new"], 1)
            self.assertEqual(sorted(m["company"] for m in self.store.matches().values()), ["Buoy", "Harbour", "Mole", "Quay"])
            opened = read.call_count
            search.run(self.store)
        self.assertEqual(read.call_count, opened)  # and the link is not opened again

    def test_the_first_search_shows_something_early(self):
        seen, real = [], self.store.add_matches
        boards_read = lambda *a, **k: (seen.append(len(self.store.matches())), ([], {}, [], []))[1]
        with mock.patch.object(sources, "loaders", return_value=[("list", "List", lambda: self.posts)]), mock.patch.object(sources, "read_boards", side_effect=boards_read), \
                mock.patch.object(postings, "read", side_effect=postings.Unreadable("the site answered 403")), mock.patch.object(self.store, "add_matches", side_effect=real) as add:
            first = search.run(self.store)
            self.assertEqual(seen, [3])  # they are there before the boards of the companies are read
            self.assertEqual((first["new"], first["closed"], add.call_count), (2, 1, 1))
            self.posts.append(posting("Wharf", "Software Engineer Intern", "Lyon, France", 6, text=LONG))
            search.run(self.store)
        self.assertEqual(seen, [3, 3])  # only the first time
        self.assertEqual(len(self.store.matches()), 4)

    def test_the_slowest_list_holds_up_nothing(self):
        for soon in (0, 0.4):  # with 0.4 the quick list is read long before the first postings are due, and only waiting is left
            with self.subTest(soon=soon):
                self.setUp()
                self.slow_list(soon)

    def slow_list(self, soon):
        shown = threading.Event()
        real = self.store.add_matches
        lists = [("quick", "Quick", lambda: self.posts), ("slow", "Slow", lambda: shown.wait(10) and [posting("Wharf", "Software Engineer Intern", "Lyon, France", 6, text=LONG)])]
        with mock.patch.object(sources, "loaders", return_value=lists), mock.patch.object(sources, "read_boards", return_value=([], {}, [], [])), mock.patch.object(search, "SOON", soon), \
                mock.patch.object(postings, "read", side_effect=postings.Unreadable("the site answered 403")), mock.patch.object(self.store, "add_matches", side_effect=lambda new: (real(new), shown.set())):
            search.run(self.store)
        self.assertEqual(sorted(m["company"] for m in self.store.matches().values()), ["Buoy", "Harbour", "Quay", "Wharf"])  # the slow one came after the first postings were there

    def test_the_long_list_of_startups_holds_up_nothing(self):
        self.store.path(".cache", "yc.json").unlink()
        ready, seen = threading.Event(), []

        def names(url, *a, **k):
            ready.wait(10)
            return json.dumps([{"name": "Harbour", "batch": "Winter 2024", "status": "Active", "team_size": 30}])

        def boards_read(*a, **k):
            seen.append({m["company"]: m["kind"] for m in self.store.matches().values()})
            ready.set()
            return [], {}, [], []
        with mock.patch.object(sources, "loaders", return_value=[("list", "List", lambda: self.posts)]), mock.patch.object(sources, "read_boards", side_effect=boards_read), \
                mock.patch.object(sources, "fetch", side_effect=names), mock.patch.object(postings, "read", side_effect=postings.Unreadable("the site answered 403")):
            r = search.run(self.store)
        m = {x["company"]: x for x in self.store.matches().values()}
        self.assertEqual((seen[0]["Harbour"], m["Harbour"]["kind"], m["Harbour"]["tag"], m["Buoy"]["kind"]), ("job", "startup", "YC W24", "job"))
        self.assertEqual((r["startups"], "Y Combinator list" in r["missed"]), (1, False))

    def test_the_settings_decide_what_is_found(self):
        self.store.save_profile({"search": {"roles": {"ml": None, "software": None, "research": None, "data": None, "sales": 3}, "regions": {"EU": None, "Japan": 1, "Germany": 3}}})
        self.run_search()
        self.assertEqual({x["company"] for x in self.store.matches().values()}, {"Dock"})
        self.store.save_profile({"search": {"roles": {"sales": None, "software": 1}}})
        self.run_search()
        self.assertEqual({x["company"] for x in self.store.matches().values()}, {"Dock", "Pier"})

    def test_a_new_list_of_places_moves_the_postings(self):
        self.run_search()
        p = self.store.save_profile({"search": {"regions": {"Germany": 1}}})
        search.refresh(self.store, p, True)
        self.assertEqual({x["company"]: x["region"] for x in self.store.matches().values()}, {"Harbour": "Germany", "Quay": "EU", "Buoy": "EU"})

    def test_what_you_applied_to_is_not_new(self):
        self.store.create_app({"company": "Harbour", "role": "Machine Learning Intern 2027", "status": "applied"})
        self.run_search()
        self.assertNotIn("Harbour", {x["company"] for x in self.store.matches().values()})

    def test_words_to_skip(self):
        p = dict(PROFILE, search={"season": 2027, "skip_words": ["embedded"], "skip_companies": ["Quay"]})
        self.assertFalse(search.suits(posting("A", "Embedded Software Intern", "Berlin", 1), p))
        self.assertFalse(search.suits(posting("Quay", "Software Intern", "Berlin", 1), p))
        self.assertTrue(search.suits(posting("A", "Software Intern", "Berlin", 1), p))


LONG = "Requirements:\n- You are pursuing a bachelor's degree\n- Python and SQL\n" + "We build tools for sailors and we care about clear code. " * 8


class Reading(WithStore):
    """Postings that are already in the list."""

    def setUp(self):
        super().setUp()
        self.store.save_profile({"skills": ["Python"]})
        self.add("a", fit={}), self.add("b", fit={}), self.add("c", state="closed", fit={"verdict": "closed", "why": ["Requires German"]})

    def add(self, key, state="new", **kw):
        self.store.add_matches({key: dict({"company": key.upper(), "title": "Software Intern", "location": "Berlin", "region": "EU", "url": "https://%s.example/1" % key, "state": state, "found": today(),
                                           "score": 70, "kind": "job"}, **kw)})

    def recheck(self, answers, **kw):
        def read(url, board=None, company=""):
            a = answers[url.split("//")[1][0]]
            if isinstance(a, Exception):
                raise a
            return {"text": a, "title": "Software Intern", "deadline": "", "url": url}
        with mock.patch.object(postings, "read", side_effect=read):
            return search.recheck(self.store, self.store.profile(), lambda *a: None, search.Clock(), **kw)

    def test_reads_keeps_the_text_and_names_the_reason(self):
        self.recheck({"a": LONG, "b": postings.Unreadable("x", "refused")})
        m = self.store.matches()
        self.assertEqual((m["a"]["fit"]["verdict"], m["b"]["fit"]["verdict"], m["b"]["fit"]["kind"]), ("open", "unread", "refused"))
        self.assertIn([["Python"], 2.0], m["a"]["fit"]["needs"])
        self.assertIn("sailors", self.store.match_text("a"))
        self.assertEqual(search.to_open(self.store), [])  # b waits for its next try
        self.assertEqual([w[1] for w in search.to_open(self.store, again=True)], ["b"])  # unless you ask for it

    def test_a_later_silence_keeps_the_earlier_reading(self):
        self.recheck({"a": LONG, "b": LONG})
        self.store.update_matches({"a": {"fit": dict(self.store.matches()["a"]["fit"], checked="2026-01-01")}})
        self.recheck({"a": postings.Unreadable("x", "busy")})
        self.assertEqual(self.store.matches()["a"]["fit"]["verdict"], "open")

    def test_a_site_that_keeps_refusing_is_left_alone(self):
        kinds, waits = [], []
        for _ in range(3):
            self.recheck({"a": postings.Unreadable("x", "busy"), "b": LONG}, again=True)
            f = self.store.matches()["a"]["fit"]
            kinds.append(f["kind"])
            waits.append((dt.datetime.fromisoformat(f["again"]) - dt.datetime.now()).total_seconds() / 3600)
        self.assertEqual(kinds, ["busy", "busy", "limited"])
        self.assertLess(waits[1], 1)
        self.assertGreater(waits[2], 11)
        self.assertIn("paste its text here", self.store.matches()["a"]["fit"]["why"][0])

    def test_offline_says_nothing_about_the_postings(self):
        for k in "defg":
            self.add(k, fit={})
        self.recheck({k: postings.Unreadable("x", "silent") for k in "abdefg"})
        self.assertEqual(self.store.matches()["a"]["fit"], {})
        self.assertEqual(len(search.to_open(self.store)), 6)

    def test_blocked_leaves_it_for_another_computer(self):
        self.recheck({"a": postings.Unreadable("x", "blocked"), "b": LONG})
        self.assertEqual(self.store.matches()["a"]["fit"], {})

    def test_text_you_paste(self):
        self.assertEqual(search.take_text(self.store, "a", LONG)["fit"]["verdict"], "open")
        self.assertEqual(search.take_text(self.store, "b", LONG + "This internship is unpaid.")["state"], "closed")
        self.assertRaises(StoreError, search.take_text, self.store, "a", "too short")
        app_id = self.store.save_match("a")["id"]
        self.assertIn("sailors", self.store.posting(app_id))  # it comes along when you save the posting

    def test_new_details_change_the_verdict_without_the_network(self):
        german = LONG + "You speak fluent German."
        search.take_text(self.store, "a", german)
        self.assertEqual(self.store.matches()["a"]["state"], "closed")
        p = self.store.save_profile({"languages": ["English", "German"]})
        search.refresh(self.store, p, True)
        self.assertEqual((self.store.matches()["a"]["state"], self.store.matches()["a"]["fit"]["verdict"]), ("new", "open"))

    def test_what_you_did_in_the_meantime_stays(self):
        def read(url, board=None, company=""):
            self.store.update_matches({"a": {"state": "dismissed"}})  # pressed while the app was still reading
            raise postings.Unreadable("x", "gone")
        with mock.patch.object(postings, "read", side_effect=read):
            search.recheck(self.store, self.store.profile(), lambda *a: None, search.Clock())
        m = self.store.matches()
        self.assertEqual((m["a"]["state"], m["b"]["state"]), ("dismissed", "gone"))

    def test_an_application_keeps_its_verdict(self):
        a = self.store.create_app({"company": "Hull", "role": "Software Intern", "url": "https://h.example/1", "fit": {"verdict": "open", "why": ["Asked them"], "facts": {}, "checked": today()}, "region": "EU"})
        self.recheck({"a": LONG, "b": LONG, "h": "We build ships. " * 40})
        fit = self.store.app(a["id"])["fit"]
        self.assertEqual((fit["verdict"], fit["why"], fit["needs"]), ("open", ["Asked them"], []))
        self.assertIn("ships", self.store.posting(a["id"]))

    def test_a_damaged_posting_of_an_application_is_read_again(self):
        a = self.store.create_app({"company": "Hull", "role": "Software Intern", "url": "https://h.example/1", "fit": {"verdict": "check", "why": ["No dates"]}, "region": "EU"})
        self.store.save_posting(a["id"], "\ufffd\x03" * 900)
        self.recheck({"a": LONG, "b": LONG, "h": LONG})
        self.assertIn("sailors", self.store.posting(a["id"]))
        self.assertNotIn("No dates", self.store.app(a["id"])["fit"]["why"])
        self.assertEqual(len(list(Path(self.store.root, "trash", "files").glob("*posting.txt"))), 1)


class LittleSaid(WithStore):
    """Postings of which a list says little: job sites that repeat them, addresses instead of titles, programmes that name no kind of work."""

    def search(self, posts, **answers):
        def read(url, board=None, company=""):
            return dict({"title": "", "location": "", "text": LONG, "deadline": "", "url": url}, **answers.get(url.split("/")[3], {}))
        with mock.patch.object(sources, "loaders", return_value=[("list", "List", lambda: posts)]), mock.patch.object(sources, "read_boards", return_value=([], {}, [], [])), mock.patch.object(postings, "read", side_effect=read):
            search.run(self.store)
        return {m["company"]: m for m in self.store.matches().values()}

    def on_a_job_site(self, company, title):
        return sources.post(company, title, ["Iasi, Romania"], "https://site.example/%s/%s" % (company.split()[0].lower(), title.replace(" ", "-").lower()), today(), "Hipo", intern=True)

    def test_a_job_site_repeats_what_a_company_shows(self):
        found = self.search([self.on_a_job_site("Acme Romania", "Software Engineer Intern"), posting("Acme", "Software Engineer Intern", "Iasi, Romania", 1), self.on_a_job_site("Globex Romania", "Software Engineer Intern")])
        self.assertEqual({k: m["source"] for k, m in found.items()}, {"Acme": "Ashby", "Globex Romania": "Hipo"})  # there you would apply
        found = self.search([self.on_a_job_site("Acme SRL", "Software Engineer Intern"), self.on_a_job_site("Acme SRL", "Data Science Intern")])
        self.assertEqual(found["Acme SRL"]["title"], "Data Science Intern")
        self.assertEqual(len(found), 3)

    def test_the_page_says_more_than_its_address(self):
        rough = [posting(x, "Data Intern Graz", "Graz, Austria", 1, rough=True) for x in ("Acme", "Globex")]
        found = self.search(rough, acme={"title": "Data Science Intern (m/f/d)", "location": "Lyon, France", "posted": "2026-12-20"}, globex={"title": "Data Science Intern", "location": "Tokyo, Japan"})
        m = found["Acme"]
        self.assertEqual((m["title"], m["location"], m["country"], m["state"], m.get("rough")), ("Data Science Intern (m/f/d)", "Lyon, France", "France", "new", False))
        self.assertEqual((found["Globex"]["state"], found["Globex"]["fit"]["why"]), ("closed", ["It is in Japan, which is not on your list"]))
        rough = [posting(x, "Data Intern", "Austria", 2, rough=True) for x in ("Initech", "Hooli")]
        found = self.search(rough, initech={"text": "Location\nGraz\nSalary\nEUR 2,000 a month\n" + LONG}, hooli={"text": "Location: see below\n" + LONG})
        self.assertEqual([(found[x]["location"], found[x]["country"]) for x in ("Initech", "Hooli")], [("Graz", "Austria"), ("Austria", "Austria")])

    def test_a_programme_that_names_no_kind_of_work(self):
        found = self.search([posting(x, "Summer Internship 2027", "Berlin, Germany", 1) for x in ("Acme", "Globex")], acme={"text": LONG + "You join our software engineers and work as a backend developer."},
                            globex={"text": LONG.replace("Python and SQL", "Good at talking").replace("code", "words") + "You help our sales team and our press office."})
        self.assertEqual((found["Acme"]["state"], "Software" in found["Acme"]["dept"]), ("new", True))
        self.assertEqual((found["Globex"]["state"], found["Globex"]["fit"]["why"]), ("closed", ["Its text names none of the kinds of work on your list"]))

    def test_companies_that_hire_in_one_country(self):
        lists = {"boards": {"greenhouse": {"acme": "Acme"}}, "local": {"Romania": {"page": {"https://globex.example/jobs": ["Globex", "Iasi, Romania"]}, "sitemap": {"https://jobs.initech.example/sitemap.xml": "Initech"}}}}
        real = search.read_text
        with mock.patch.object(search, "read_text", side_effect=lambda path, default="": json.dumps(lists) if str(path).endswith("companies.json") else real(path, default)):
            wanted, other = (search.load_companies(None, {"search": {"regions": {x: 3}}}) for x in ("Romania", "Canada"))
            self.assertEqual(search.company_at(self.store, "https://jobs.initech.example/job/Graz-Data-Intern/55/"), "Initech")
        self.assertEqual((wanted["boards"]["page"], wanted["homes"]), ({"https://globex.example/jobs": "Globex"}, {("page", "https://globex.example/jobs"): "Iasi, Romania"}))
        self.assertEqual((other["boards"]["page"], other["boards"]["sitemap"], other["boards"]["greenhouse"], other["homes"]), ({}, {}, {"acme": "Acme"}, {}))


class Config(unittest.TestCase):
    """The lists that come with the app."""

    def read(self, name):
        return json.loads((paths.CONFIG / name).read_text(encoding="utf-8"))

    def test_companies(self):
        c = self.read("companies.json")
        everywhere = {(p, slug) for p, b in c["boards"].items() for slug in b}
        for country, more in c["local"].items():
            self.assertEqual(places.canonical(country), country)
            self.assertFalse(everywhere & {(p, slug) for p, b in more.items() for slug in b})
            for name in (x for b in more.values() for x in b.values() if isinstance(x, list)):
                self.assertEqual((len(name), places.country_of(name[1])), (2, country), name)
        for p, b in list(c["boards"].items()) + [x for more in c["local"].values() for x in more.items()]:
            self.assertIn(p, boards.READERS)
            for slug, name in b.items():
                self.assertTrue(slug.strip() and (name if isinstance(name, str) else name[0]).strip(), slug)
                self.assertEqual(slug.startswith("https://"), p in ("page", "sitemap", "feed", "list"), slug)
                self.assertEqual("/" in slug, p in boards.PAIRS + ("phenom", "page", "sitemap", "feed", "list"), slug)

    def test_sites(self):
        for x in self.read("sites.json")["sites"]:
            self.assertTrue(x["url"].startswith("https://") and x["about"].endswith("."), x["name"])
            for country in x.get("countries") or []:
                self.assertEqual(places.canonical(country), country)


class Lists(unittest.TestCase):
    def test_json_list(self):
        rows = [{"company_name": "Acme", "title": "Intern", "locations": ["Berlin"], "url": "https://a.example", "active": True, "is_visible": True, "date_posted": 1790000000, "terms": ["Summer 2027"]},
                {"company_name": "Gone", "title": "Intern", "url": "https://b.example", "active": False}]
        self.assertEqual([p["company"] for p in sources.from_listings("SimplifyJobs", json.dumps(rows))], ["Acme"])

    def test_the_sources_follow_what_you_look_for(self):
        def on(**search):
            return {x["id"] for x in sources.catalog(dict(PROFILE, search=dict({"season": 2027}, **search))) if x["on"]}
        tech, law = on(regions={"US": 3, "Canada": 1}, roles={"software": 3}), on(regions={"Germany": 3}, roles={"law": 3})
        self.assertTrue({"simplify", "canada", "notify", "boards"} <= tech and not {"arbeitnow", "jobtech", "new_grad"} & tech)
        self.assertTrue({"arbeitnow", "notify", "boards"} <= law and not {"simplify", "canada", "hacker_news", "jobright"} & law)
        self.assertIn("new_grad", on(roles={"software": 3}, positions={"graduate": True}))
        chosen = on(regions={"Germany": 3}, roles={"law": 3}, sources={"simplify": True, "arbeitnow": False, "boards": False})
        self.assertTrue("simplify" in chosen and not {"arbeitnow", "boards"} & chosen)
        self.assertNotIn("arbeitnow", [k for k, _, _ in sources.loaders(dict(PROFILE, search={"regions": {"Germany": 3}, "sources": {"arbeitnow": False}}))])

    def test_reads_only_the_lists_that_can_hold_your_field(self):
        asked = []
        with mock.patch.object(sources, "fetch", side_effect=lambda url, *a, **k: asked.append(url) or "| Company | Role | Location | Apply |\n|---|---|---|---|\n| Acme | Audit Intern | Vienna | [x](https://jobs.example/1) |"):
            c = sources.Context({"search": {"season": 2027, "regions": {"Austria": 3}, "roles": {"finance": 3}}})
            posts = sources._notify(c)
        self.assertEqual([u.split("/")[4] for u in asked], ["summer-2027-business-finance-internships-international"])
        self.assertEqual((posts[0]["title"], posts[0]["terms"]), ("Audit Intern", ["Summer 2027"]))

    def test_one_broken_file_does_not_lose_the_others(self):
        def broken():
            raise OSError("no")
        self.assertEqual(sources._all_of([broken, lambda: [1, 2]]), [1, 2])
        self.assertRaises(OSError, sources._all_of, [broken])

    def test_amazon(self):
        p = sources.amazon_job({"id_icims": "10", "title": "Robotics Intern", "locations": ['{"normalizedLocation": "Berlin, Berlin, DEU"}'], "posted_date": "December  3, 2026".replace("  ", " "), "description": "Build<br/>robots",
                                "basic_qualifications": "Python"})
        self.assertEqual((p["locations"], p["url"], p["posted"]), (["Berlin, Berlin, Germany"], "https://www.amazon.jobs/en/jobs/10", "2026-12-03"))
        self.assertIn("Basic qualifications\nPython", p["text"])


class Following(WithStore):
    HIT = {"platform": "recruitee", "slug": "acme", "name": "Acme", "url": "https://acme.recruitee.com/"}

    def test_follow_and_unfollow(self):
        posts = [posting("Acme", "Software Intern", "Berlin, Germany", 1), posting("Acme", "Head of Sales", "Berlin, Germany", 2)]
        with mock.patch.object(boards, "find", side_effect=lambda *a: dict(self.HIT, postings=posts)):
            r = search.follow(self.store, "https://acme.example")
            search.follow(self.store, "https://acme.example")  # twice is still one entry
        self.assertEqual((r["total"], r["suitable"]), (2, 1))
        c = search.load_companies(self.store)
        self.assertEqual((c["boards"]["recruitee"]["acme"], len(c["followed"])), ("Acme", 1))
        self.assertEqual(search.unfollow(self.store, "recruitee", "acme"), [])
        self.assertNotIn("acme", search.load_companies(self.store)["boards"]["recruitee"])

    def test_a_link_without_a_board(self):
        with mock.patch.object(boards, "find", side_effect=boards.NotFound("nothing")):
            self.assertRaises(StoreError, search.follow, self.store, "https://acme.example")


class Repair(WithStore):
    def test_a_compressed_page_is_read_again(self):
        self.store.add_matches({"a": {"company": "Amazon", "title": "Intern", "location": "Berlin", "region": "EU", "url": "https://atoz.amazon/en-us/jobs/job/10#origurl=x", "state": "closed", "found": today(),
                                      "fit": {"verdict": "closed", "why": ["The posting is in Czech"], "needs": []}}})
        self.store.save_match_text("a", "\ufffd\x02k\ufffd\x7f" * 300)
        search.refresh(self.store, self.store.profile(), True)
        m = self.store.matches()["a"]
        self.assertEqual((m["url"], m["state"], m["fit"]), ("https://www.amazon.jobs/en/jobs/10", "new", {}))
        self.assertEqual([w[1] for w in search.to_open(self.store)], ["a"])


if __name__ == "__main__":
    unittest.main()
