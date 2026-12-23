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


if __name__ == "__main__":
    unittest.main()
