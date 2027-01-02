import datetime as dt
import json
import re
import time
import unittest
import urllib.error
from unittest import mock

from app import boards


def answers(*pairs):
    """A fetch() that knows a few invented addresses."""
    def fetch(url, timeout=40, headers=None, data=None, tries=3, **kw):
        for part, text in pairs:
            if part in url:
                return (text(url, data) if callable(text) else text) if isinstance(text, str) or callable(text) else json.dumps(text)
        raise OSError("no answer for " + url)
    return fetch


def read(platform, slug, *pairs, **kw):
    with mock.patch.object(boards, "fetch", side_effect=answers(*pairs)), mock.patch.object(boards.WORKDAY_GAP, "wait"), mock.patch.object(boards.EIGHTFOLD_GAP, "wait"):
        return boards.read_board(platform, slug, "Acme", **kw)


class Readers(unittest.TestCase):
    def test_greenhouse_lever_ashby(self):
        p = read("greenhouse", "acme", ("greenhouse.io", {"jobs": [{"id": 12, "title": "Data  Intern", "absolute_url": "https://jobs.example/12", "location": {"name": "Berlin, Germany; Paris, France"},
                                                                       "first_published": "2026-12-01T10:00:00Z"}]}))[0]
        self.assertEqual((p["title"], p["locations"], p["posted"], p["board"]), ("Data Intern", ["Berlin, Germany", "Paris, France"], "2026-12-01", ("greenhouse", "acme", "12")))
        p = read("lever", "eu:acme", ("api.eu.lever.co", [{"text": "Design Intern", "hostedUrl": "https://jobs.example/a", "workplaceType": "remote", "createdAt": 1796000000000,
                                                           "categories": {"location": "Madrid", "commitment": "Internship", "team": "Brand"}, "descriptionPlain": "Draw."}]))[0]
        self.assertEqual((p["locations"], p["intern"], p["dept"], p["text"]), (["Madrid", "Remote, Madrid"], True, "Brand", "Draw."))
        out = read("ashby", "acme", ("ashbyhq.com", {"jobs": [{"title": "Hidden Intern", "isListed": False}, {"title": "ML Intern", "location": "Rome", "jobUrl": "https://jobs.example/b", "employmentType": "Intern"}]}))
        self.assertEqual([(p["title"], p["intern"]) for p in out], [("ML Intern", True)])

    def test_smartrecruiters_searches_for_your_kind_of_position(self):
        asked = []

        def page(url, data):
            asked.append(url)
            return json.dumps({"totalFound": 1, "content": [{"id": "77", "name": "Marketing Internship", "releasedDate": "2026-12-05T08:00:00Z", "typeOfEmployment": {"id": "intern"},
                                                             "location": {"fullLocation": "Geneva, GENEVA, , Switzerland"}}]})
        p = read("smartrecruiters", "Acme", ("smartrecruiters.com", page), wanted=("internship", "thesis"))
        self.assertEqual([(x["title"], x["locations"], x["url"]) for x in p], [("Marketing Internship", ["Geneva, Switzerland"], "https://jobs.smartrecruiters.com/Acme/77")])
        self.assertTrue(any("q=thesis" in u for u in asked) and any("q=praktikum" in u for u in asked))

    def test_workday_uses_the_filter_for_interns(self):
        facets = [{"facetParameter": "jobFamilyGroup", "values": [{"id": "f1", "descriptor": "International Sales"}]},
                  {"facetParameter": "more", "values": [{"facetParameter": "workerSubType", "values": [{"id": "w1", "descriptor": "Regular"}, {"id": "w2", "descriptor": "Intern (Fixed Term)"}]}]}]
        sent = []

        def page(url, data):
            sent.append(json.loads(data.decode()))
            jobs = [{"title": "Finance Student", "externalPath": "/job/Lyon-France/Finance-Student_R1", "locationsText": "3 Locations", "postedOn": "Posted Yesterday"}] if sent[-1]["appliedFacets"] else []
            return json.dumps({"total": len(jobs), "facets": facets, "jobPostings": jobs})
        p = read("workday", "acme.wd3/Careers", ("acme.wd3.myworkdayjobs.com/wday/cxs/acme/Careers/jobs", page))
        self.assertEqual(sent[-1]["appliedFacets"], {"workerSubType": ["w2"]})
        self.assertEqual([(x["title"], x["locations"], x["intern"], x["url"]) for x in p],
                         [("Finance Student", ["Lyon France"], True, "https://acme.wd3.myworkdayjobs.com/Careers/job/Lyon-France/Finance-Student_R1")])
        self.assertEqual(p[0]["posted"], (dt.date.today() - dt.timedelta(days=1)).isoformat())

    def test_smaller_platforms(self):
        p = read("workable", "acme", ("workable.com", {"name": "Acme", "jobs": [{"title": "HR Intern", "url": "https://jobs.example/w", "telecommuting": True, "published_on": "2026-11-30",
                                                                                 "locations": [{"city": "Porto", "country": "Portugal"}]}]}))[0]
        self.assertEqual(p["locations"], ["Porto, Portugal", "Remote, Porto, Portugal"])
        p = read("recruitee", "acme", ("recruitee.com", {"offers": [{"title": "Law Intern", "careers_url": "https://jobs.example/r", "locations": [{"city": "Gent", "country": "Belgium"}], "published_at": "2026-12-02 09:00:00 UTC",
                                                                     "description": "<p>Read contracts.</p>", "requirements": "<p>Dutch.</p>"}]}))[0]
        self.assertEqual((p["locations"], p["posted"], p["text"]), (["Gent, Belgium"], "2026-12-02", "Read contracts.\nDutch."))
        xml = ("<workzag-jobs><position><id>9</id><office>Graz</office><department>R&amp;D</department><name>Praktikum Chemie</name><employmentType>intern</employmentType><createdAt>2026-12-03T10:00:00+00:00</createdAt>"
               "<jobDescriptions><jobDescription><name>Aufgaben</name><value><![CDATA[<b>Messen</b>]]></value></jobDescription></jobDescriptions></position></workzag-jobs>")
        p = read("personio", "acme.jobs.personio.de", ("personio.de/xml", xml))[0]
        self.assertEqual((p["title"], p["locations"], p["dept"], p["intern"], p["url"], p["text"]), ("Praktikum Chemie", ["Graz"], "R&D", True, "https://acme.jobs.personio.de/job/9?language=en", "Aufgaben\nMessen"))
        rss = ('<rss xmlns:tt="https://teamtailor.com/locations"><channel><title>Acme</title><item><title>Event Intern</title><link>https://jobs.example/t</link><pubDate>Tue, 01 Dec 2026 08:00:00 +0000</pubDate>'
               "<description>&lt;p&gt;Plan fairs.&lt;/p&gt;</description><tt:locations><tt:location><tt:city>Oslo</tt:city><tt:country>Norway</tt:country></tt:location></tt:locations></item></channel></rss>")
        p = read("teamtailor", "acme.teamtailor.com", ("jobs.rss", rss))[0]
        self.assertEqual((p["locations"], p["posted"], p["text"]), (["Oslo, Norway"], "2026-12-01", "Plan fairs."))
        p = read("breezy", "acme", ("breezy.hr", [{"name": "Lab Intern", "url": "https://jobs.example/z", "location": {"city": "Leeds", "country": {"name": "United Kingdom"}}, "type": {"name": "Internship"}}]))[0]
        self.assertEqual((p["locations"], p["intern"]), (["Leeds, United Kingdom"], True))
        p = read("bamboohr", "acme", ("bamboohr.com", {"result": [{"id": 5, "jobOpeningName": "GIS Intern", "location": {"city": "Edmonton", "state": "Alberta"}, "atsLocation": {}}]}))[0]
        self.assertEqual((p["locations"], p["url"]), (["Edmonton, Alberta"], "https://acme.bamboohr.com/careers/5"))
        p = read("rippling", "acme", ("rippling.com", {"totalPages": 1, "items": [{"name": "Ops Intern", "url": "https://jobs.example/q", "locations": [{"name": "Denver, CO"}]}]}))[0]
        self.assertEqual(p["locations"], ["Denver, CO"])

    def test_an_unsafe_feed_is_refused(self):
        with self.assertRaises(ValueError):
            boards.from_feed("Acme", '<!DOCTYPE x [<!ENTITY a "b">]><rss><channel><item><title>&a;</title></item></channel></rss>')

    def test_many_boards_at_once(self):
        def one(platform, slug, name, wanted, over):
            if slug == "broken":
                raise OSError("no")
            return [boards.post(name, t, ["Paris"], "https://jobs.example/" + t, "", "Ashby") for t in ("Chemistry Intern", "Head of Sales")]
        with mock.patch.object(boards, "read_board", side_effect=one):
            posts, read_, left, failed = boards.read_boards({"ashby": {"a": "A", "broken": "B"}, "workday": {"w.wd1/x": "W"}}, wanted=lambda p: "Intern" in p["title"])
            self.assertEqual((len(posts), read_, left, [(j[1], why) for j, why in failed]), (2, {"ashby": 1, "workday": 1}, [], [("broken", "the connection broke")]))
            posts, _, left, _ = boards.read_boards({"ashby": {"a": "A"}}, over=lambda: True)
            self.assertEqual((posts, len(left)), ([], 1))

    def test_slow_boards_do_not_hold_up_the_rest(self):
        def one(platform, slug, name, *a):
            time.sleep(0.05 if platform == "workday" else 0)
            return []
        told = []
        with mock.patch.object(boards, "read_board", side_effect=one):
            slow = {"w%d.wd1/x" % i: "W%d" % i for i in range(40)}
            _, read_, left, _ = boards.read_boards({"ashby": {"a": "A"}, "workday": slow}, progress=lambda done, n: told.append(done), patience=0)
        self.assertEqual(read_["ashby"], 1)
        self.assertGreater(len(left), 20)
        self.assertEqual(told, sorted(told))


class LargeCompanies(unittest.TestCase):
    """Boards with thousands of jobs. The app types its words into their search and turns the pages."""

    def test_oracle(self):
        asked = []

        def page(url, data):
            asked.append((re.search(r"keyword=(\w+)", url).group(1), int(re.search(r"offset=(\d+)", url).group(1))))
            jobs = [{"Id": 3000 + i, "Title": "Data Intern %d" % i if i < 100 else "Plant Manager", "PostedDate": "2026-12-01", "PrimaryLocation": "MILANO, Italy", "secondaryLocations": [{"Name": "Turin, Italy"}]} for i in range(350)]
            return json.dumps({"items": [{"TotalJobsCount": 350, "requisitionList": jobs[asked[-1][1]:asked[-1][1] + 100]}]})
        p = read("oracle", "acme.fa.example.com/CX_1", ("acme.fa.example.com/hcmRestApi/", page))
        self.assertEqual((p[0]["title"], p[0]["locations"], p[0]["posted"], p[0]["source"], p[0]["url"]),
                         ("Data Intern 0", ["Milano, Italy", "Turin, Italy"], "2026-12-01", "Oracle", "https://acme.fa.example.com/hcmUI/CandidateExperience/en/sites/CX_1/job/3000"))
        self.assertEqual(asked, [(word, start) for word in ("internship", "intern", "praktikum") for start in (0, 100)])  # the second page names no internship any more

    def test_eightfold(self):
        job = {"id": 41, "name": "Chip Design Intern", "standardizedLocations": ["Graz, Austria"], "postedTs": 1796000000, "department": "Design"}
        p = read("eightfold", "jobs.acme.example/acme.example", ("jobs.acme.example/api/pcsx/search?domain=acme.example&query=intern", {"data": {"count": 1, "positions": [job]}}))
        self.assertEqual([(x["title"], x["locations"], x["posted"], x["dept"], x["url"]) for x in p], [("Chip Design Intern", ["Graz, Austria"], "2026-11-30", "Design", "https://jobs.acme.example/careers/job/41?domain=acme.example")])

    def test_phenom(self):
        jobs = [{"jobId": "77", "title": "Supply Chain: Student", "multi_location": ["Porto, Portugal", "Lisbon, Portugal"], "postedDate": "2026-12-01T00:00:00.000+0000", "type": "Internship", "category": "Logistics"},
                {"jobId": "78", "title": "Finance Intern", "cityStateCountry": "Ghent, Belgium"}]
        page = "<script>var phApp = phApp || {}; phApp.ddo = %s; phApp.other = {};</script>" % json.dumps({"eagerLoadRefineSearch": {"totalHits": 2, "data": {"jobs": jobs}}})
        p = read("phenom", "careers.acme.example/global/en", ("careers.acme.example/global/en/search-results?keywords=intern", page))
        self.assertEqual([(x["title"], x["locations"], x["intern"], x["dept"]) for x in p], [("Supply Chain: Student", ["Porto, Portugal", "Lisbon, Portugal"], True, "Logistics"), ("Finance Intern", ["Ghent, Belgium"], False, "")])
        self.assertEqual((p[0]["url"], p[0]["posted"]), ("https://careers.acme.example/global/en/job/77/Supply-Chain-Student", "2026-12-01"))
        self.assertEqual(read("phenom", "careers.acme.example/global/en", ("search-results", "<p>We are working on this page.</p>")), [])

    def test_a_site_that_wants_a_break_keeps_what_was_read(self):
        def tired(after):
            def page(url, data):
                start = int(re.search(r"start=(\d+)", url).group(1))
                if start >= after:
                    raise urllib.error.HTTPError(url, 429, "Too many requests", {}, None)
                return json.dumps({"data": {"count": 90, "positions": [{"id": start + i, "name": "Data Intern"} for i in range(10)]}})
            return read("eightfold", "jobs.acme.example/acme.example", ("jobs.acme.example", page))
        self.assertEqual(len(tired(after=30)), 30)
        self.assertRaises(urllib.error.HTTPError, tired, after=0)  # nothing at all is a problem that the app should name


class SiteMaps(unittest.TestCase):
    def test_what_an_address_says(self):
        for path, job in {
                "jobs.acme.example/job/New-York-Sales-Intern-NY-10001/137983/": ("Sales Intern", "New York, United States", "137983"), "careers.acme.example/job/new-york/sales-intern/104/480154": ("Sales Intern", "New York, United States", "480154"),
                "jobs.acme.example/job/Graz-Data-Intern-8010/55/": ("Data Intern", "Graz, Austria", "55"), "jobs.acme.example/job/M%C3%BCnchen-Werkstudent-Controlling-BY-80331/77/": ("Werkstudent Controlling", "München, Germany", "77"),
                "jobs.acme.example/job/Ia%C8%99i-Internship-Hardware-Testing-700001/78/": ("Internship Hardware Testing", "Iași, Romania", "78"), "jobs.acme.example/job/Cluj-Napoca-AI-Research-Intern/79/": ("AI Research Intern", "Cluj Napoca, Romania", "79"),
                "jobs.acme.example/job/Porto-Intern-Supply-Chain-2027/81/": ("Intern Supply Chain 2027", "Porto, Portugal", "81"), "www.acme.example/en/jobs/hr-intern-lisbon.html": ("HR Intern Lisbon", "Lisbon, Portugal", ""),
                "www.acme.example/careers/open-roles/software-internship-2027-romania": ("Software Internship 2027 Romania", "Romania", ""), "www.acme.example/news/careers/our-new-interns-2027": None, "www.acme.example/about": None}.items():
            self.assertEqual(boards.from_address("https://" + path), job, path)

    def test_every_job_comes_once(self):
        page = lambda *links: "<?xml version='1.0'?><urlset>%s</urlset>" % "".join("<url><loc>%s</loc></url>" % x for x in links)
        index = "<?xml version='1.0'?><sitemapindex><sitemap><loc>https://jobs.acme.example/sitemap-jobs.xml</loc></sitemap><sitemap><loc>https://jobs.acme.example/sitemap-news.xml</loc></sitemap></sitemapindex>"
        p = read("sitemap", "https://jobs.acme.example/sitemap.xml", ("sitemap.xml", index), ("sitemap-news.xml", page("https://jobs.acme.example/job/Graz-Old-Intern/1/")),
                 ("sitemap-jobs.xml", page("https://jobs.acme.example/de/job/Graz-Praktikum-Einkauf-8010/55/", "https://jobs.acme.example/en/job/Graz-Purchasing-Intern-8010/55/", "https://jobs.acme.example/", "<![CDATA[https://jobs.acme.example/job/Lyon-Data-Intern/56/]]>")))
        self.assertEqual([(x["title"], x["locations"], x["rough"]) for x in p], [("Purchasing Intern", ["Graz, Austria"], True), ("Data Intern", ["Lyon, France"], True)])  # in English where there is a choice


class Lists(unittest.TestCase):
    TODAY = dt.date(2026, 12, 23)

    def test_a_table_in_markdown(self):
        text = "\n".join([
            "## 📊 Marketing", "", "| Company | Role | Location | Apply | Date Posted |", "| --- | :---: | --- | --- | --- |",
            "| **[Acme](https://acme.example)** | Brand Intern | Lyon, France | [Apply](https://jobs.example/1?utm_source=list&id=4) | Dec 21 |",
            '| ↳ | Content Intern | Milan, Italy<br>Rome, Italy | <a href="https://jobs.example/2"><img src="https://img.example/a.png" alt="Apply"></a> | Nov 30 |',
            "| Bolt | Closed Intern | Oslo | 🔒 | Dec 20 |", "", "| Name | Stars |", "| --- | --- |", "| https://x.example | 5 |"])
        a, b = boards.from_table("List", text, self.TODAY, ["Summer 2027"])
        self.assertEqual((a["company"], a["title"], a["url"], a["posted"], a["category"], a["terms"]), ("Acme", "Brand Intern", "https://jobs.example/1?id=4", "2026-12-21", "📊 Marketing", ["Summer 2027"]))
        self.assertEqual((b["company"], b["locations"], b["url"], b["posted"]), ("Acme", ["Milan, Italy", "Rome, Italy"], "https://jobs.example/2", "2026-11-30"))

    def test_a_count_of_places_is_not_a_place(self):
        where = lambda *spots: boards.post("Acme", "Intern", spots, "https://jobs.example/1", "", "List")["locations"]
        self.assertEqual(where("8 locations, Sweden", "Glanshammar", "Lund"), ["Sweden", "Glanshammar", "Lund"])
        self.assertEqual(where("**3 locations**", "Oslo"), ["Oslo"])
        self.assertEqual(where("3 Locations"), ["3 Locations"])

    def test_a_row_without_a_head(self):
        row = '| <a href="https://acme.example"><strong>Acme</strong></a> | ML Intern | Berlin, Germany | <a href="https://jobs.example/1"><img alt="Apply"></a> | 3d |'
        p = boards.from_table("SpeedyApply", row, dt.date(2026, 12, 22))[0]
        self.assertEqual((p["company"], p["title"], p["url"], p["posted"]), ("Acme", "ML Intern", "https://jobs.example/1", "2026-12-19"))

    def test_dates(self):
        for text, day in (("5h", "2026-12-23"), ("2w", "2026-12-09"), ("1mo", "2026-11-23"), ("Dec 18, 2026", "2026-12-18"), ("Jan 5", "2026-01-05"), ("21 December 2026", "2026-12-21"), ("2026-12-01", "2026-12-01"), ("soon", ""), ("Feb 31", "")):
            self.assertEqual(boards._date(text, self.TODAY), day, text)

    def test_a_careers_page(self):
        data = {"@context": "https://schema.org", "@graph": [{"@type": "JobPosting", "title": "Winery Intern", "url": "/jobs/1", "datePosted": "2026-12-01", "employmentType": "INTERN", "hiringOrganization": {"name": "Acme"},
                                                             "jobLocation": {"address": {"addressLocality": "Beaune", "addressCountry": "FR"}}, "description": "&lt;p&gt;Taste.&lt;/p&gt;"}]}
        p = boards.from_page("", "https://acme.example/careers", '<script type="application/ld+json">%s</script>' % json.dumps(data), "https://acme.example/careers")[0]
        self.assertEqual((p["company"], p["url"], p["locations"], p["intern"], p["text"]), ("Acme", "https://acme.example/jobs/1", ["Beaune, FR"], True, "Taste."))
        page = '<a href="/about">Internships at Acme are fun</a><a href="/jobs/7"><h3>Summer Internship Logistics</h3><span>Rotterdam</span></a><a href="/jobs/8">Senior Buyer</a><a href="#top">Internship list</a>'
        p = boards.from_page("Acme", "https://acme.example/careers", page, "https://acme.example/careers")
        self.assertIn(("Summer Internship Logistics", ["Rotterdam"], "https://acme.example/jobs/7"), [(x["title"], x["locations"], x["url"]) for x in p])
        self.assertFalse(any("Buyer" in x["title"] or x["url"].endswith("#top") for x in p))


    def test_a_list_that_names_the_kind_below_the_title(self):
        page = """<a href="/jobs/1"><h3>Platform Engineering</h3><p>Oslo, Norway · Internship · Posted 10 November</p></a> <a href="/open">View open internships</a> <a href="/jobs/2"><span>Data Intern</span><span>Botosani,</span></a>
                  <a href="/jobs/3">Design Intern – BUCHAREST, Romania</a>"""
        p = boards.from_page("Acme", "https://acme.example/careers", page, "https://acme.example/careers")
        self.assertEqual([(x["title"], x["locations"]) for x in p[:2]], [("Platform Engineering (Internship)", ["Oslo, Norway"]), ("Data Intern", ["Botosani"])])
        self.assertEqual(len(p), 3)  # the link to the list itself is none

    def test_a_list_without_places(self):
        posts = [boards.post("Acme", "Data Intern", [""], "https://acme.example/1", "", "Careers page"), boards.post("Acme", "Sales Intern", ["BERLIN, Germany,"], "https://acme.example/2", "", "Careers page")]
        with mock.patch.object(boards, "read_board", return_value=posts):
            out = boards.read_boards({"page": {"https://acme.example": "Acme"}}, homes={("page", "https://acme.example"): "Iasi, Romania"})[0]
        self.assertEqual([p["locations"] for p in out], [["Iasi, Romania"], ["Berlin, Germany"]])


class Links(unittest.TestCase):
    def test_services_that_large_companies_use(self):
        for url, board in {"https://acme.fa.example.com/hcmUI/CandidateExperience/en/sites/CX_1/job/300": ("oracle", "acme.fa.example.com/CX_1"), "https://jobs.acme.example/careers?domain=acme.example": ("eightfold", "jobs.acme.example/acme.example"),
                           "https://jobs.acme.example/careers/job/4411?domain=acme.example&hl=en": ("eightfold", "jobs.acme.example/acme.example")}.items():
            self.assertEqual(boards.traces(url), [board], url)
        self.assertEqual(boards.behind("<script>phApp.ddo = {}</script>", "https://careers.acme.example/global/en/search-results"), [("phenom", "careers.acme.example/global/en")])
        jobs = "".join('<a href="/job/Graz-Data-Intern-8010/%d/">Data Intern</a>' % i for i in (55, 56))
        self.assertEqual(boards.behind(jobs, "https://jobs.acme.example/go/Students/1/"), [("sitemap", "https://jobs.acme.example/sitemap.xml")])
        self.assertEqual(boards.behind('<a href="/about">About</a>', "https://acme.example/"), [])

    def test_a_long_run_of_letters_takes_no_time(self):
        began = time.time()
        self.assertEqual(boards.traces("<script>%s</script>" % ("abcdefghij" * 40000)), [])
        self.assertLess(time.time() - began, 10)  # it was minutes before

    def test_which_service_is_behind_a_link(self):
        for link, found in (("https://boards.greenhouse.io/acme/jobs/123", ("greenhouse", "acme")), ("https://acme.example/x.js?https://boards.greenhouse.io/embed/job_board/js?for=acme2", ("greenhouse", "acme2")),
                            ("https://jobs.eu.lever.co/acme/1-2", ("lever", "eu:acme")), ("https://jobs.ashbyhq.com/Acme%20Labs", ("ashby", "Acme%20Labs")), ("https://careers.smartrecruiters.com/AcmeGroup/x", ("smartrecruiters", "AcmeGroup")),
                            ("https://acme.wd3.myworkdayjobs.com/en-US/Acme_Careers/job/Paris/X_R1", ("workday", "acme.wd3/Acme_Careers")), ("https://apply.workable.com/acme/j/ABC/", ("workable", "acme")),
                            ("https://acme.recruitee.com/o/intern", ("recruitee", "acme")), ("https://acme.jobs.personio.de/job/3", ("personio", "acme.jobs.personio.de")), ("https://acme.teamtailor.com/jobs", ("teamtailor", "acme.teamtailor.com")),
                            ("https://acme.breezy.hr/p/1", ("breezy", "acme")), ("https://acme.bamboohr.com/careers/4", ("bamboohr", "acme")), ("https://ats.rippling.com/en-GB/acme/jobs/1", ("rippling", "acme"))):
            self.assertEqual(boards.traces(link)[:1], [found], link)
        self.assertEqual(boards.traces("https://acme.example/careers https://api.greenhouse.io/v1/boards https://www.workable.com/"), [])

    def test_finds_the_board_from_the_home_page(self):
        pages = {"https://acme.example": '<title>Acme | Pumps for ships</title><a href="/en/careers">Careers</a>', "https://acme.example/en/careers": '<iframe src="https://acme.recruitee.com/embed"></iframe>'}
        with mock.patch.object(boards, "fetch_page", side_effect=lambda url, *a, **k: (pages[url], url)), \
                mock.patch.object(boards, "fetch", side_effect=answers(("recruitee.com", {"offers": [{"title": "Naval Intern", "careers_url": "https://jobs.example/n"}]}))):
            hit = boards.find("acme.example")
        self.assertEqual((hit["platform"], hit["slug"], hit["name"], len(hit["postings"])), ("recruitee", "acme", "Acme", 1))

    def test_says_so_when_there_is_nothing(self):
        with mock.patch.object(boards, "fetch_page", side_effect=lambda url, *a, **k: ("<p>Hello</p>", url)):
            with self.assertRaises(boards.NotFound):
                boards.find("https://acme.example")

    def test_a_list_on_github(self):
        self.assertEqual(boards.raw_address("https://github.com/someone/internships"), "https://raw.githubusercontent.com/someone/internships/HEAD/README.md")
        self.assertEqual(boards.raw_address("https://github.com/someone/internships/blob/dev/EU.md"), "https://raw.githubusercontent.com/someone/internships/dev/EU.md")


if __name__ == "__main__":
    unittest.main()
