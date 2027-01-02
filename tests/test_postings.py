import io
import json
import unittest
import urllib.error
from unittest import mock

from app import postings

WORKDAY = "https://acme.wd5.myworkdayjobs.com/en-US/careers/job/Berlin/Intern_R1"
GOOD = json.dumps({"jobPostingInfo": {"title": "Intern", "jobDescription": "<p>" + "We build ships. " * 40 + "</p>", "endDate": "2027-01-31"}})


def answer(code, body="", **headers):
    return urllib.error.HTTPError(WORKDAY, code, "", {k.replace("_", "-"): v for k, v in headers.items()}, io.BytesIO(body.encode()))


class Watch:
    """A clock that only moves when somebody sleeps."""

    def __init__(self):
        self.now, self.slept = 1000.0, []

    def sleep(self, seconds):
        self.now += seconds
        self.slept.append(round(seconds, 2))


class Reading(unittest.TestCase):
    def setUp(self):
        self.watch = Watch()
        patch = mock.patch.object(postings, "PACE", postings.Pace(lambda: self.watch.now, self.watch.sleep))
        patch.start()
        self.addCleanup(patch.stop)

    def read(self, *answers, url=WORKDAY, **kw):
        with mock.patch.object(postings, "fetch", side_effect=list(answers)) as f:
            try:
                return postings.read(url, **kw), f.call_count
            except postings.Unreadable as e:
                return e.kind, f.call_count

    def test_companies_on_one_service_share_the_pace(self):
        self.assertEqual(postings.site(WORKDAY), postings.site("https://other.wd3.myworkdayjobs.com/x/job/y/z_1"))
        self.assertEqual(postings.site("https://careers.acme.example/7?gh_jid=7"), "greenhouse")
        self.assertEqual(postings.site("https://careers.acme.example/7"), "careers.acme.example")
        self.read(GOOD)
        self.read(GOOD, url=WORKDAY.replace("acme", "other"))
        self.assertEqual(self.watch.slept, [postings.GAP["workday"]])

    def test_does_not_pose_as_a_browser(self):
        with mock.patch.object(postings, "fetch", return_value=GOOD) as f:
            postings.read(WORKDAY)
        self.assertNotIn("User-Agent", f.call_args[0][2])  # so the app's own name is sent

    def test_waits_when_asked_to(self):
        d, calls = self.read(answer(429, Retry_After="30"), GOOD)
        self.assertEqual((d["title"], d["deadline"], calls), ("Intern", "2027-01-31", 2))
        self.assertEqual(self.watch.slept, [30])
        self.assertGreater(postings.PACE.gap["workday"], postings.GAP["workday"])  # and goes slower from now on

    def test_gives_a_busy_site_a_rest(self):
        self.assertEqual(self.read(*[answer(429)] * 3), ("busy", 3))
        self.assertEqual(self.read(GOOD), ("busy", 0))  # does not even ask
        self.watch.now += 700
        self.assertEqual(self.read(GOOD)[1], 1)

    def test_what_an_answer_means(self):
        self.assertEqual(self.read(answer(403, '{"errorCode":"S22","message":"permission denied"}'))[0], "gone")  # how Workday says that a posting is offline
        self.assertEqual(self.read(answer(403, "no robots"))[0], "refused")
        self.assertEqual(self.read(answer(404))[0], "gone")
        self.assertEqual(self.read(answer(502))[0], "silent")
        self.assertEqual(self.read(urllib.error.URLError("timed out"))[0], "silent")
        self.assertEqual(self.read("not json")[0], "unclear")
        self.assertEqual(self.read(url="ftp://acme.example/job")[0], "unclear")

    def test_a_network_that_blocks_the_site(self):
        self.assertEqual(self.read(urllib.error.URLError(OSError("Tunnel connection failed: 403 Forbidden"))), ("blocked", 1))
        self.assertEqual(self.read(GOOD), ("blocked", 0))

    def test_embedded_board_under_the_name_of_the_company(self):
        asked = []

        def fetch(url, *a, **kw):
            asked.append(url)
            if "/boards/acme/" not in url:
                raise answer(404)
            return json.dumps({"title": "Intern", "content": "We build ships. " * 40})

        with mock.patch.object(postings, "fetch", side_effect=fetch):
            self.assertEqual(postings.read("https://careers.acmehq.example/detail/7/?gh_jid=7", company="Acme")["title"], "Intern")
        self.assertIn("/boards/acmehq/", asked[0])

    def test_oracle_at_the_address_of_a_company(self):
        asked = []

        def fetch(url, *a, **kw):
            asked.append(url)
            return json.dumps({"items": [{"Title": "Data Intern", "PrimaryLocation": "Porto, Portugal", "ExternalDescriptionStr": "<p>" + "We build ships. " * 40 + "</p>"}]})
        with mock.patch.object(postings, "fetch", side_effect=fetch):
            d = postings.read("https://careers.acme.example/hcmUI/CandidateExperience/en/sites/CX_1/job/300")
        self.assertEqual(d["title"], "Data Intern")
        self.assertTrue(asked[0].startswith("https://careers.acme.example/hcmRestApi/"))


class Pages(unittest.TestCase):
    """Postings on pages that no service stands behind."""
    WORDS = ["You study computer science.", "You know Python and SQL well.", "We pay 900 EUR a month."] + ["Our team %d builds tools for sailors in every harbour." % i for i in range(14)]

    def read(self, page, url="https://jobs.acme.example/job/1"):
        with mock.patch.object(postings, "fetch_page", return_value=(page, url)):
            return postings._page(url)

    def data(self, page="", **j):
        return self.read('<script type="application/ld+json">%s</script>%s' % (json.dumps(dict({"@type": "JobPosting", "title": "Data Intern"}, **j)), page))

    def test_data_without_line_breaks_gets_them_back_from_the_page(self):
        d = self.data("<style>p { color: red }</style><h1>Data Intern</h1>" + "".join("<p>%s</p>" % x for x in self.WORDS), description=" ".join(self.WORDS) + " .rest{margin:0}", datePosted="2026-12-29T10:00:00", validThrough="soon")
        self.assertEqual([x for x in d["text"].split("\n") if x.strip()], self.WORDS)
        self.assertEqual((d["posted"], d["deadline"]), ("2026-12-29", ""))
        self.assertEqual(self.data("<p>Something else</p>", description=" ".join(self.WORDS))["text"], " ".join(self.WORDS))  # a page that says something else changes nothing

    def test_a_text_that_is_spread_over_several_fields(self):
        whole = "\n".join(self.WORDS)
        d = self.data(description="A short introduction.", responsibilities=whole + "\n" + whole.replace("tools", "sails"), qualifications=whole, skills="Python")
        self.assertEqual((d["text"].count("You know Python"), "short introduction" in d["text"]), (2, False))  # the same text again adds nothing
        self.assertIn("introduction", self.data(description="A short introduction.", qualifications="\n".join(self.WORDS[:8]))["text"])
        self.assertEqual(self.data("<body>Home Jobs Contact%s</body>" % (" menu" * 300), description="", educationRequirements=whole)["text"], whole)  # all of it stands in another field

    def test_a_posting_in_the_tags_of_a_page(self):
        page = ('<div itemscope itemtype="http://schema.org/JobPosting"><meta itemprop="datePosted" content="Tue Dec 29 02:00:00 UTC 2026"><meta itemprop="streetAddress" content="Ia\u0219i, RO, 700001"><h1><span itemprop="title">Hardware &amp; Testing Intern</span></h1>'
                '<span itemprop="description"><div><div>%s</div><div>Apply until spring.</div></div></span><p>Our other jobs</p></div>' % "".join("<p>%s</p>" % x for x in self.WORDS))
        d = self.read(page)
        self.assertEqual((d["title"], d["location"], d["posted"]), ("Hardware & Testing Intern", "Ia\u0219i, RO", "2026-12-29"))
        self.assertTrue("Apply until spring" in d["text"] and "other jobs" not in d["text"])
        self.assertIsNone(postings._microdata('<span itemprop="description">Soon</span>'))


if __name__ == "__main__":
    unittest.main()
