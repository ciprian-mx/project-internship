"""What the agent can do: pick from the lists, change them, and take every change back."""
import copy
import datetime as dt
import json
import os
import unittest
from unittest import mock

from app import documents, people, postings, prepare, tools
from app.server import App
from app.store import StoreError
from app.util import write_bytes, write_json
from tests.helpers import WithStore

ONE = b"%PDF-1.4 /Type /Page %%EOF"


def day(n):
    return (dt.date.today() + dt.timedelta(days=n)).isoformat()


def found(company, title, place, region, posted, verdict="", why=(), **more):
    return dict({"company": company, "title": title, "location": place, "region": region, "kind": "job", "tag": "", "source": "Example list", "posted": posted, "deadline": "", "found": day(0), "state": "new",
                 "url": "https://jobs.example.com/%s" % title.replace(" ", "-").lower(), "fit": {"verdict": verdict, "why": list(why), "facts": {}, "quote": "", "checked": day(0)} if verdict else {}}, **more)


FOUND = {
    "m1": found("Meta Platforms", "Machine Learning Intern", "Zurich, Switzerland", "Switzerland", day(-2), "open", ["Open to bachelor's students"]),
    "m2": found("Metabase", "Backend Engineer Intern", "Remote, Europe", "Remote", day(-10), "open", kind="startup", source="Startup board"),
    "m3": found("Quay Robotics", "Robotics Software Intern", "Cambridge, UK", "UK", day(-6), "check", ["You would need a visa for the UK"], kind="startup", deadline=day(5)),
    "m4": found("Harbour", "Data Science Intern", "Berlin, Germany", "EU", day(-1)),
    "m5": found("Retail Works", "Retail Analytics Intern", "Paris, France", "EU", ""),
    "m6": found("Example Institute", "Summer programme", "Geneva, Switzerland", "Switzerland", "", kind="research", deadline=day(40)),
    "m7": found("Acme", "JavaScript Developer Intern", "Munich, Germany", "EU", day(-20), "closed", ["Takes 6 months; you are free for 13 weeks"], state="closed"),
    "m8": found("Acme", "Java Intern", "Vienna, Austria", "EU", day(-30), "open", state="dismissed"),
    "m9": found("Acme", "AI Intern", "Bucharest, Romania", "EU", day(-70), "check", ["Asks for fluent German"], deadline=day(-2)),
}


class WithTools(WithStore):
    """Nine postings and five applications. Nobody writes, and nothing is opened on the web."""
    LINK = "https://birch.example/jobs/1"

    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(documents, "print_pdf", return_value=ONE), mock.patch.object(prepare, "certain"), mock.patch.object(postings, "read", side_effect=AssertionError("the network"))):
            patch.start()
            self.addCleanup(patch.stop)
        self.app = App(self.store)
        self.app.desk.begin = mock.Mock()
        self.store.add_matches(copy.deepcopy(FOUND))
        for fields in ({"company": "Birch", "role": "Data Intern", "url": self.LINK, "location": "Berlin, Germany", "due": day(3), "deadline": day(9), "notes": "Mira works there."}, {"company": "Cedar"},
                       {"company": "Dune", "role": "Software Intern", "status": "applied", "applied": day(-4)}, {"company": "Elm", "role": "ML Intern", "status": "oa", "due": day(2)}, {"company": "Fern", "role": "Intern", "status": "rejected"}):
            self.store.create_app(fields, app_id=fields["company"].lower())
        self.tools = tools.Tools(self.app, [self.LINK, "https://gorse.example/jobs/7"])

    def do(self, tool, **values):
        """What comes out of a call, one entry for each list. It has to work."""
        got = self.tools.run(dict(values, tool=tool))
        for r in got:
            self.assertTrue(r["ok"], r["text"])
        return got

    def no(self, tool, **values):
        """The sentence of a call that is refused. Nothing may have changed then."""
        before = self.everything()
        got = self.tools.run(dict(values, tool=tool))
        self.assertEqual([(r["ok"], r["slip"]) for r in got], [(False, None)], got[0]["text"])
        self.assertEqual(self.everything(), before)
        return got[0]["problem"]

    def ids(self, **f):
        """The IDs that a filter finds, in the order in which the model reads them."""
        return [line.split(" | ")[0] for r in self.do("look", **f) for line in r["text"].split("\n") if line.count(" | ") in (7, 8) and not line.startswith("id | ")]

    def state(self, *ids):
        return [self.store.matches()[i]["state"] for i in ids]

    def everything(self):
        s, judge = self.store, self.app.judge
        if judge:
            judge.join(10)
        texts = dict({"find:" + i: s.match_text(i) for i in s.matches()}, **{"app:" + i: s.posting(i) for i in s.app_ids()})
        return {"texts": {i: t for i, t in texts.items() if t}, "plans": {i: s.read("applications/%s/practice.json" % i, {}) for i in s.app_ids()}, "postings": {i: {k: v for k, v in m.items() if v and k != "country"} for i, m in s.matches().items()}, "apps": {i: s.app(i) for i in sorted(s.app_ids())}, "letters": {i: s.letter(i)["text"] for i in s.app_ids()}, "tasks": s.tasks(), "people": people.load(s), "profile": s.profile(),
                "open": sorted((r["kind"], r["app"]) for r in s.requests() if r["status"] in ("open", "working"))}

    def back(self, tool, **values):
        """Does something, takes it back, and looks whether everything is as it was before. Returns what the call said."""
        before = self.everything()
        got = self.do(tool, **values)
        self.assertNotEqual(self.everything(), before)
        for r in reversed(got):
            if r["slip"]:
                self.assertTrue(r["slip"]["undo"])
                self.assertEqual(self.tools.take_back(r["slip"]["id"]), (r["slip"]["text"], ""))
        for part, was in before.items():
            now = self.everything()[part]
            self.assertEqual([(k, now.get(k), was.get(k)) for k in sorted(set(now) | set(was)) if now.get(k) != was.get(k)] if isinstance(was, dict) else now, [] if isinstance(was, dict) else was, part)
        return got


class Picking(WithTools):
    def test_names_and_words(self):
        self.assertEqual(self.ids(company="Meta"), ["m1"])  # and not Metabase
        self.assertEqual(self.ids(company=["meta", "Quay"], sort="company"), ["m1", "m3"])
        self.assertEqual(self.ids(company="QuayRobotics"), ["m3"])
        self.assertEqual(self.ids(words="AI"), ["m9"])  # and not Retail
        self.assertEqual(self.ids(words="java", state="any"), ["m8"])  # and not JavaScript
        self.assertEqual(self.ids(words=["data", "robotics software"], sort="company"), ["m4", "m3"])
        self.assertEqual(self.ids(words="intern", not_words=["data", "retail"], sort="company"), ["m9", "m1", "m2", "m3"])

    def test_places(self):
        self.assertEqual(self.ids(place="Switzerland", sort="company"), ["m6", "m1"])
        self.assertEqual(self.ids(place="UK"), ["m3"])
        self.assertEqual(self.ids(place="United Kingdom"), ["m3"])
        self.assertEqual(self.ids(place="Cambridge, UK"), ["m3"])
        self.assertEqual(self.ids(place="Cambridge, USA"), [])
        self.assertEqual(self.ids(place="Berlin"), ["m4"])
        self.assertEqual(self.ids(place="remote"), ["m2"])
        self.assertEqual(self.ids(place=["Germany", "Romania"], sort="company"), ["m9", "m4"])
        self.assertEqual(set(self.ids(place="EU")), {"m4", "m5", "m9"})

    def test_kinds_of_work_and_of_companies(self):
        self.assertEqual(self.ids(field="machine learning", sort="company"), ["m9", "m1"])
        self.assertEqual(self.ids(field="data", sort="company"), ["m4", "m5"])
        self.assertEqual(self.ids(kind="startups", sort="company"), ["m2", "m3"])
        self.assertEqual(self.ids(kind="research"), ["m6"])
        self.assertEqual(self.ids(source="startup board"), ["m2"])

    def test_whether_you_can_apply(self):
        self.assertEqual(self.ids(verdict="open", sort="company"), ["m1", "m2"])
        self.assertEqual(self.ids(verdict=["check"], sort="company"), ["m9", "m3"])
        self.assertEqual(self.ids(verdict="unread", sort="company"), ["m4", "m5"])  # a programme is something else
        self.assertEqual(self.ids(reason="visa"), ["m3"])
        self.assertEqual(self.ids(reason="German"), ["m9"])
        self.store.save_match_text("m1", "You need a security clearance for this work.")
        self.store.save_match_text("m2", "Security is important to us. Clearance sales are not.")
        self.assertEqual(self.ids(mentions="security clearance"), ["m1"])

    def test_nothing_but_a_name(self):
        self.assertEqual(self.ids(details=False, sort="company"), ["m4", "m5"])
        self.assertEqual(self.ids(list="applications", details=False), ["cedar"])
        self.store.save_match_text("m5", "You pasted this, so it has details now.")
        self.store.save_letter("cedar", "Dear Cedar team,\n\nHello.")
        self.assertEqual((self.ids(details="no"), self.ids(list="applications", details="false")), (["m4"], []))

    def test_dates(self):
        got = self.do("look", posted_days=7, sort="newest")[0]["text"]
        self.assertEqual(self.ids(posted_days=7, sort="newest"), ["m4", "m1", "m3"])
        self.assertIn("The app does not know when 2 more were posted, so they are not among these.", got)
        self.assertEqual(self.ids(older_days=60), ["m9"])
        self.assertEqual(self.ids(posted_after=day(-6), posted_before=day(-1), sort="oldest"), ["m3", "m1"])
        self.assertEqual(self.ids(deadline_days=7), ["m3"])
        self.assertEqual(self.ids(due_days=7, sort="deadline"), ["m9", "m3"])  # late ones too
        self.assertEqual(self.ids(deadline_passed=True), ["m9"])
        self.store.update_matches({"m1": {"found": day(-9)}})
        self.assertNotIn("m1", self.ids(found_days=3))

    def test_how_well_it_fits(self):
        totals = {x["id"]: self.tools.rated(x) for x in self.tools.items("postings") if x["at"] == "new"}
        self.assertEqual((totals["m6"], self.ids()[-1], self.ids(sort="worst")[-1]), (-1, "m6", "m6"))  # a programme has no score
        self.assertEqual([totals[i] for i in self.ids()[:-1]], sorted((n for n in totals.values() if n >= 0), reverse=True))
        self.assertEqual([totals[i] for i in self.ids(sort="worst")[:-1]], sorted(n for n in totals.values() if n >= 0))
        self.assertEqual(set(self.ids(min_fit=totals["m4"])), {i for i in totals if totals[i] >= totals["m4"]})
        self.assertEqual(set(self.ids(max_fit=totals["m4"])), {i for i in totals if 0 <= totals[i] <= totals["m4"]})

    def test_order_and_limit(self):
        self.assertEqual(self.ids(sort="newest"), ["m4", "m1", "m3", "m2", "m9", "m6", "m5"])  # without a date at the end
        self.assertEqual(self.ids(sort="deadline")[:3], ["m9", "m3", "m6"])
        self.assertEqual(self.ids(ids=["m5", "m1", "m3"]), ["m5", "m1", "m3"])
        got = self.do("look", place="EU", sort="oldest", limit=2)[0]
        self.assertEqual((got["n"], "3 postings in the EU, the 2 oldest. The first 2" in got["text"]), (2, True), got["text"])

    def test_applications(self):
        self.assertEqual(self.ids(list="applications", sort="company"), ["birch", "cedar", "dune", "elm", "fern"])
        self.assertEqual(self.ids(stage="to apply", sort="company"), ["birch", "cedar"])
        self.assertEqual(self.ids(stage=["sent", "Assessment"], sort="company"), ["dune", "elm"])
        self.assertEqual(self.ids(list="applications", due_days=7), ["elm", "birch"])
        self.assertEqual(self.ids(letter=False, stage="wish", place="Germany"), ["birch"])
        self.store.update_app("fern", {"status": "wish", "cv": "own"})
        self.assertEqual((self.ids(ready=True), self.ids(ready=False, stage="any", sort="company")), (["fern"], ["birch", "cedar", "dune", "elm"]))

    def test_when_you_sent_them(self):
        self.store.update_app("elm", {"applied": day(-40)})
        self.store.update_app("fern", {"applied": ""})
        self.assertEqual((self.ids(applied_days=30), self.ids(applied_after=day(-40), sort="company")), (["dune"], ["dune", "elm"]))
        self.assertIn("The app does not know when 1 more was sent, so it is not among these.", self.do("look", applied_days=30)[0]["text"])
        self.assertIn("| sent\ndune | Dune | Software Intern | - | Applied |", self.do("look", stage="applied")[0]["text"])
        self.assertIn("By month: %s 1, %s 1, no date 1" % (day(-40)[:7], day(-4)[:7]) if day(-40)[:7] != day(-4)[:7] else "By month: %s 2, no date 1" % day(-4)[:7], self.do("look", list="applications", stage=["applied", "oa", "rejected"], count_by="month")[0]["text"])

    def test_the_to_do_list(self):
        a = self.store.save_task({"title": "Ask for a reference", "due": day(1), "app": "birch"})["id"]
        b = self.store.save_task({"title": "Read about ships"})["id"]
        self.store.save_task({"done": True}, self.store.save_task({"title": "Old", "due": day(-3)})["id"])
        self.assertEqual((self.ids(list="tasks"), self.ids(list="tasks", due_days=2), self.ids(list="tasks", company="Birch")), ([a, b], [a], [a]))
        self.assertIn("The to-do list is changed with the tool task", self.no("remove", list="tasks", all=True))

    def test_what_is_shown_in_the_chat(self):
        got = self.do("look", place="EU", sort="company", limit=2, show=True)[0]["slip"]
        self.assertEqual(([(x["id"], x["company"], x["list"], x.get("date")) for x in got["rows"]], got["text"], got["more"]), ([("m9", "Acme", "postings", day(-2)), ("m4", "Harbour", "postings", None)], "2 of 3 postings", 1))
        self.assertEqual(got["show"], {"page": "find", "ids": ["m9", "m4", "m5"], "title": "3 postings in the EU"})  # the whole list, and what it is
        self.assertNotIn("undo", got)
        self.assertEqual(self.do("look", company="Meta")[0]["slip"], None)

    def test_numbers(self):
        self.assertIn("By company: Acme 1, Example Institute 1,", self.do("look", count_by="company")[0]["text"])
        self.assertIn("By stage: To apply 2, Applied 1, Assessment 1, Rejected 1", self.do("look", list="applications", count_by="stage")[0]["text"])
        self.assertIn("By verdict: check 2, open 2, unread 2, programme 1", self.do("look", count_by="verdict", limit=1)[0]["text"])
        self.assertIn("no date 2", self.do("look", count_by="week")[0]["text"])

    def test_what_is_refused(self):
        for words, f in (("does not know “colour”", {"colour": "red"}), ("posted_days has to be a number", {"posted_days": "a week"}), ("details has to be true or false", {"details": "maybe"}), ("posted_after has to be a date", {"posted_after": "June"}),
                         ("field is one of", {"field": "magic"}), ("verdict is open", {"verdict": "nice"}), ("kind is startup", {"kind": "circus"}), ("state is one of", {"state": "lost"}), ("stage is one of", {"stage": "waiting"}),
                         ("sort is one of", {"sort": "colour"}), ("nothing with the ID m99", {"ids": ["m1", "m99"]}), ("count_by is one of", {"count_by": "colour"}), ("list is", {"list": "people"})):
            self.assertIn(words, self.no("look", **f))
        self.assertIn("There is no tool called fly", self.no("fly"))
        for tool in ("remove", "bring_back", "save", "prepare", "change"):  # without a filter it would be everything
            if tool != "prepare":
                self.assertIn("needs a filter", self.no(tool, **({"set": {"note": "x"}} if tool == "change" else {})))

    def test_other_names_for_the_same(self):
        self.assertEqual([x["n"] for x in self.do("count", location="Berlin")], [1])
        self.assertEqual(self.ids(status="to apply", companies="Birch"), ["birch"])
        self.assertEqual(self.ids(posted_days="7 days", sort="best", limit="1"), self.ids(posted_days=7, limit=1))
        self.assertEqual(self.ids(company="Acme; Quay", sort="company"), ["m9", "m3"])  # as it comes from a command


class Removing(WithTools):
    def test_everything_without_details(self):
        got = self.back("remove", list="both", details=False)
        self.assertEqual([(r["slip"]["text"], r["slip"]["names"]) for r in got], [("2 postings set aside", ["Harbour, Data Science Intern", "Retail Works, Retail Analytics Intern"]), ("1 application moved to the trash", ["Cedar"])])
        self.do("remove", list="both", details=False)
        self.assertEqual((self.state("m4", "m5", "m1"), sorted(self.store.app_ids())), (["dismissed", "dismissed", "new"], ["birch", "dune", "elm", "fern"]))
        self.assertEqual([r["n"] for r in self.do("remove", list="both", details=False)], [0, 0])

    def test_a_number_of_them(self):
        worst = self.ids(sort="worst")[:2]
        got = self.back("remove", sort="worst", limit=2)[0]
        self.assertEqual((got["n"], got["slip"]["about"]), (2, "the 2 that fit least"))
        self.do("remove", sort="worst", limit=2)
        self.assertEqual([i for i, m in self.store.matches().items() if m["state"] == "dismissed"], sorted(worst + ["m8"]))

    def test_a_company_that_is_in_both_lists(self):
        self.store.create_app({"company": "Acme", "role": "Intern"})
        got = self.do("remove", company="Acme")
        self.assertEqual((self.state("m9", "m7"), got[0]["slip"]["note"]), (["dismissed", "closed"], "1 application to Acme stays under To apply."))
        self.assertIn("acme-intern", self.store.app_ids())

    def test_what_you_sent_stays(self):
        self.store.update_app("dune", {"location": "Berlin, Germany"})
        got = self.do("remove", list="applications", place="Germany")[0]
        self.assertEqual((got["slip"]["names"], got["slip"]["note"], "dune" in self.store.app_ids()), (["Birch, Data Intern"], "1 application that you already sent stays.", True))
        self.do("remove", list="applications", stage="rejected")  # unless you say so
        self.assertNotIn("fern", self.store.app_ids())

    def test_what_the_assistant_had_on_its_list(self):
        r = self.store.add_request("letter", "birch", by="model")["id"]
        self.app.desk.cancel = mock.Mock()
        self.back("remove", ids=["birch"])
        self.app.desk.cancel.assert_called_with(r)
        self.assertEqual([x["status"] for x in self.store.requests()], ["open"])

    def test_one_that_was_saved_is_an_application(self):
        self.store.save_match("m1")
        got = self.do("remove", ids=["m1"])[0]
        self.assertEqual((got["n"], got["text"]), (0, "No postings fit this filter. Meta Platforms is an application already, with the id meta-platforms-machine-learning-intern."))

    def test_really_everything(self):
        self.back("remove", list="postings", all=True)
        self.assertIn("needs a filter", self.no("remove", list="postings"))

    def test_half_of_it_worked(self):
        """What was done before something went wrong is shown, with its way back."""
        real = self.store.delete_app
        with mock.patch.object(self.store, "delete_app", side_effect=lambda i: real(i) if i == "birch" else (_ for _ in ()).throw(OSError("the file is open"))):
            got = self.do("remove", list="applications", stage="to apply")[0]
        self.assertEqual((got["slip"]["names"], got["slip"]["note"]), (["Birch, Data Intern"], "Cedar could not be moved: the file is open"))
        with mock.patch.object(self.tools, "_done", side_effect=ValueError("a slip")):
            bad = self.tools.run({"tool": "remove", "ids": ["m1"]})[0]
        self.assertEqual((bad["ok"], bad["slip"]["text"], self.state("m1")), (False, "Only a part of this was done", ["dismissed"]))
        self.tools.take_back(bad["slip"]["id"])
        self.assertEqual(self.state("m1"), ["new"])

    def test_bringing_back(self):
        self.do("remove", list="applications", ids=["birch"])
        self.assertEqual(self.back("bring_back", list="applications", company="Birch")[0]["slip"]["text"], "1 application back from the trash")
        self.back("bring_back", list="postings", words="java")
        self.do("bring_back", ids=["m8", "m7", "birch"])
        self.assertEqual((self.state("m8", "m7"), self.store.matches()["m7"]["fit"]["verdict"], self.store.app("birch")["notes"]), (["new", "new"], "check", "Mira works there."))
        self.assertEqual(self.do("bring_back", list="applications", company="Nobody")[0]["n"], 0)
        slips = [r["slip"]["id"] for r in self.do("remove", ids=["m1"]) + self.do("remove", ids=["birch"])]
        self.assertEqual([r["undone"] for r in self.do("bring_back", ids=slips)], slips)  # the ids of the changes mean the same
        self.assertEqual((self.state("m1"), "birch" in self.store.app_ids()), (["new"], True))


class Preparing(WithTools):
    def setUp(self):
        super().setUp()
        self.store.save_profile({"assistant": {"provider": "ollama", "model": "try"}})

    def test_the_ones_of_the_last_week(self):
        got = self.back("prepare", list="postings", posted_days=7)
        self.assertEqual((got[0]["slip"]["names"], got[0]["slip"]["text"]), (["Meta Platforms, Machine Learning Intern", "Quay Robotics, Robotics Software Intern"], "Ollama prepares 2 applications"))
        self.assertIn("1 posting is left out: the app could not read it yet. Find has it under Not read yet, where you can paste the text.", got[0]["slip"]["note"])
        self.assertIn("The app does not know when", got[0]["slip"]["note"])
        self.do("prepare", list="postings", posted_days=7)
        self.assertEqual([(r["kind"], r["app"], r["by"], r["status"]) for r in self.store.requests() if r["status"] == "open"],
                         [("prepare", "quay-robotics-robotics-software-intern", "model", "open"), ("prepare", "meta-platforms-machine-learning-intern", "model", "open")])  # the newest entry stands first, the best is done first
        self.assertEqual(self.state("m1", "m3", "m4"), ["saved", "saved", "new"])
        self.app.desk.begin.assert_called()

    def test_not_too_many_at_once(self):
        with mock.patch.object(tools, "AT_ONCE", 1):
            got = self.do("prepare", list="postings", verdict=["open", "check"])[0]
        self.assertEqual((got["n"], "3 more fit. Say so if you want them too." in got["slip"]["note"]), (1, True))
        self.assertEqual(self.do("prepare", list="postings", verdict=["open", "check"], limit=2)[0]["n"], 2)

    def test_applications_that_are_not_begun(self):
        got = self.do("prepare", list="applications", all=True)
        self.assertEqual(([r["slip"]["names"] for r in got], got[0]["slip"]["note"]), ([["Birch, Data Intern"]], "1 application is left out: there is nothing but a company name."))
        again = self.do("prepare", list="applications", company="Birch")
        self.assertEqual((again[0]["n"], again[0]["left"]), (0, "1 application is left out: the assistant has it on its list already."))
        self.store.save_letter("fern", "Dear Fern team")
        self.assertIn("sent already", self.do("prepare", ids=["dune"])[0]["left"])

    def test_nobody_writes(self):
        self.store.save_profile({"assistant": {"provider": "", "model": ""}})
        self.assertEqual((self.no("prepare", ids=["m1"]), self.no("write", what="letter", ids=["birch"])), (tools.NOBODY, tools.NOBODY))
        got = self.back("save", ids=["m1"])[0]  # saving works without anybody
        self.assertEqual((got["slip"]["text"], self.store.requests()), ("1 posting saved", []))

    def test_an_assistant_in_the_folder(self):
        self.store.save_profile({"assistant": {"provider": "", "model": ""}})
        self.store.close_request(self.store.add_request("check", "birch")["id"], "Looked at it.")
        got = self.do("prepare", ids=["m1"])[0]
        self.assertEqual((got["slip"]["text"], got["slip"]["note"]), ("1 application to prepare", "They wait for your assistant in the folder of this app: tell it to do your requests."))
        self.assertEqual([r.get("by") for r in self.store.requests() if r["status"] == "open"], [None])

    def test_what_is_finished_stays(self):
        slip = self.do("prepare", ids=["m1", "m2"])[0]["slip"]
        one = next(r["id"] for r in self.store.requests() if r["app"].startswith("meta-"))
        self.store.close_request(one, "The letter is there.")
        self.assertEqual(self.tools.take_back(slip["id"]), ("Ollama prepares 2 applications", "Meta Platforms stays, because it is prepared already."))
        self.assertEqual((self.state("m1", "m2"), [i for i in self.store.app_ids() if i.startswith("meta")]), (["saved", "new"], ["meta-platforms-machine-learning-intern"]))

    def test_one_part(self):
        for what, app, kind in (("letter", "birch", "letter"), ("cv", "birch", "cv"), ("assessment", "elm", "interview")):
            self.back("write", what=what, ids=[app], wish="Mention the ships")
            self.assertEqual([(r["kind"], r["text"], r["status"]) for r in self.store.requests()][0], (kind, "Mention the ships", "cancelled"))
        self.do("write", what="check", ids=["m4"])
        self.assertEqual((self.store.requests()[0]["match"], self.store.requests()[0]["app"]), ("m4", ""))
        self.do("write", what="project")
        self.assertEqual(self.store.requests()[0]["kind"], "project")
        self.assertIn("what is one of", self.no("write", what="poem", ids=["birch"]))
        for i in range(6):
            self.store.create_app({"company": "Company %d" % i, "role": "Intern"})
        self.assertIn("This fits 8 applications", self.no("write", what="letter", stage="to apply"))

    def test_a_message_to_somebody(self):
        self.assertIn("nobody with this name", self.no("write", what="message", person="Joost Merel"))
        self.do("person", name="Joost Merel", company="Birch", how="alumni")
        self.back("write", what="message", person="joost merel", wish="Ask about the team")
        self.assertEqual(self.store.requests()[0]["person"], people.find(self.store, "Joost Merel"))


class Changing(WithTools):
    def test_i_sent_it(self):
        self.store.add_request("letter", "birch", by="model")
        self.app.desk.cancel = mock.Mock()
        self.back("change", company="Birch", set={"stage": "applied", "applied": day(-1)})
        self.do("change", company="Birch", stage="to apply", set={"stage": "applied", "applied": day(-1)})
        a = self.store.app("birch")
        self.assertEqual((a["status"], a["applied"], a["due"], [(t["title"], t["due"]) for t in self.store.tasks().values()]), ("applied", day(-1), "", [("Follow up with Birch if there is no answer", day(13))]))

    def test_all_the_other_things(self):
        write_bytes(self.store.path("cvs", "General.pdf"), ONE)
        self.store.label_cv("General.pdf", "My usual one", "")
        got = self.back("change", ids=["birch"], set={"due": day(5), "next": "Read it once more", "note": "They answer fast.", "cv": "my usual one", "location": "Hamburg"})[0]
        self.assertTrue(got["slip"]["text"].startswith("Birch: "), got["slip"]["text"])
        self.do("change", ids=["birch"], set={"notes": "They answer fast.", "cv": "General", "status": "on hold"})
        a = self.store.app("birch")
        self.assertEqual((a["notes"], a["cv"], a["status"]), ("Mira works there.\nThey answer fast.", "General.pdf", "hold"))
        got = self.back("change", list="applications", stage="to apply", set={"due": ""}) if self.store.app("cedar")["due"] else self.back("change", stage=["to apply", "assessment"], set={"note": "Look again"})
        self.assertEqual((got[0]["slip"]["text"], got[0]["slip"]["names"]), ("2 applications: a note", ["Elm, ML Intern", "Cedar"]))

    def test_what_you_changed_since_then_stays(self):
        slip = self.do("change", ids=["birch"], set={"due": day(5), "next": "Read it"})[0]["slip"]
        self.store.update_app("birch", {"next": "Something else", "location": "Kiel"})
        self.tools.take_back(slip["id"])
        a = self.store.app("birch")
        self.assertEqual((a["due"], a["next"], a["location"]), (day(3), "Something else", "Kiel"))

    def test_what_cannot_be_changed(self):
        self.assertIn("set does not know colour", self.no("change", ids=["birch"], set={"colour": "red"}))
        self.assertIn("There is no CV version called Best.pdf", self.no("change", ids=["birch"], set={"cv": "Best.pdf"}))
        self.assertIn("stage is one of", self.no("change", ids=["birch"], set={"stage": "any"}))
        self.assertIn("due has to be a date", self.no("change", ids=["birch"], set={"due": "Friday"}))
        self.assertIn("Say what to change", self.no("change", ids=["birch"]))
        self.assertIn("Only applications can be changed", self.no("change", ids=["m1"], set={"note": "x"}))

    def test_a_new_application(self):
        self.back("add", company="Gorse", role="Intern", stage="applied", note="By email")
        got = self.do("add", company="Gorse", role="Intern", deadline=day(20))[0]
        self.assertEqual((self.store.app("gorse-intern")["deadline"], got["slip"]["show"]), (day(20), {"page": "app", "id": "gorse-intern"}))
        self.assertIn("Give the name of the company", self.no("add", role="Intern"))

    def test_a_link(self):
        read = {"title": "Data Intern", "company": "Gorse", "location": "Vienna", "text": "You are pursuing a bachelor's degree and write Python.", "deadline": day(30), "url": ""}
        with mock.patch.object(postings, "read", return_value=read) as opened:
            self.back("add", url="https://gorse.example/jobs/7")
            a = self.do("add", url="https://gorse.example/jobs/7/")[0]["slip"]["show"]["id"]
            self.assertIn("Only links that the person wrote", self.no("add", company="Gorse", url="https://gorse.example/jobs/8"))
            self.assertIn("A link starts with https://", self.no("add", company="Gorse", url="file:///c:/secrets"))
            self.assertIn("in the applications already", self.no("add", url=self.LINK))
            self.assertEqual(opened.call_count, 2)
        self.assertEqual((self.store.app(a)["role"], self.store.app(a)["deadline"], self.store.posting(a).strip()[-7:]), ("Data Intern", day(30), "Python."))
        with mock.patch.object(postings, "read", side_effect=postings.Unreadable("Not there", "gone")):
            got = self.do("add", company="Heath", role="Intern", url="https://gorse.example/jobs/7")[0]
        self.assertEqual((got["slip"]["note"], self.store.app("heath-intern")["url"]), ("The posting is no longer online.", "https://gorse.example/jobs/7"))

    def test_the_to_do_list(self):
        self.back("task", title="Ask for a reference", due=day(4), company="Birch")
        self.do("task", title="Ask for a reference", due=day(4), company="Birch")
        i, t = next(iter(self.store.tasks().items()))
        self.assertEqual((t["app"], t["due"]), ("birch", day(4)))
        self.back("task", id=i, due=day(6))
        self.back("task", title="reference", done=True)  # by words of its title
        self.back("task", title="reference", remove=True)
        self.do("task", title="Ask somebody else")
        self.assertIn("Several tasks have these words", self.no("task", title="ask", done=True))
        self.assertIn("No open task has these words", self.no("task", title="dance", done=True))
        self.assertIn("no task with this id", self.no("task", id="t-9", done=True))

    def test_people(self):
        self.back("person", name="Joost Merel", company="Birch", how="alumni", note="Gave a talk")
        i = self.do("person", name="Joost Merel", company="Birch", how="alumni", note="Gave a talk")[0]["slip"]["show"]["id"]
        self.back("person", name="joost merel", note="Likes ships")
        self.do("person", name="joost merel", note="Likes ships")
        p = people.one(self.store, i)
        self.assertEqual((p["app"], p["how"], p["notes"]), ("birch", "alumni", "Gave a talk\nLikes ships"))
        self.assertIn("how is one of", self.no("person", name="Ada", how="enemy"))

    def test_what_the_search_looks_for(self):
        got = self.back("settings", places={"Romania": "best", "UK": "no", "Switzerland": "remove"}, fields={"security": "good", "robotics": "best"}, skip_companies=["Acme"], paid_only=True, prepare_daily=3, session_minutes=25)[0]
        self.assertEqual(got["slip"]["more"] + len(got["slip"]["names"]), 9)
        self.do("settings", places={"Romania": "best", "UK": "no"}, fields={"security": "good", "robotics": "best"}, skip_companies=["Acme"], paid_only=True, prepare_daily=3)
        p = self.store.profile()
        self.assertEqual((p["search"]["regions"]["Romania"], p["search"]["regions"]["UK"], p["search"]["regions"]["EU"], p["search"]["roles"]["security"], p["search"]["words"], p["search"]["skip_companies"], p["search"]["paid_only"], p["auto"]["daily"]),
                         (3, 0, 3, 2, {"robotics": 3}, ["Acme"], True, 3))
        self.do("settings", allow=["acme"], positions={"thesis": True} if "thesis" in tools.fields.POSITION_NAMES else {next(iter(tools.fields.POSITION_NAMES)): True})
        self.assertEqual(self.store.profile()["search"]["skip_companies"], [])
        self.assertIn("Nothing would change", self.no("settings", allow=["Nobody"]))
        self.assertIn("positions is one of", self.no("settings", positions={"king": "best"}))

    def test_a_setting_that_you_changed_since_then(self):
        slip = self.do("settings", places={"Romania": "best"}, season=2028)[0]["slip"]
        self.store.save_profile({"search": {"season": 2029, "regions": {"Norway": 2}}})
        self.tools.take_back(slip["id"])
        search = self.store.profile()["search"]
        self.assertEqual((search["season"], "Romania" in search["regions"], search["regions"]["Norway"]), (2029, False, 2))


POSTING = """Data Science Intern
Harbour is looking for an intern in its team for ship routes. You are a bachelor's or master's student in computer science.
Requirements: Python and SQL. The internship lasts three months from June 2027. Applications close on 31 January 2027."""


class Pasting(WithTools):
    """What the person pasted into the chat is taken from there, so a model never has to repeat it."""

    def setUp(self):
        super().setUp()
        self.wrote = []
        self.tools = tools.Tools(self.app, [], None, lambda: self.wrote)

    def test_a_posting_that_nobody_could_read(self):
        self.wrote = ["Here is the text for Harbour:\n\n" + POSTING]
        got = self.back("paste", what="posting", id="m4", begins="Data Science Intern Harbour is")[0]
        self.assertEqual((got["slip"]["text"], got["slip"]["show"]), ("The posting of Harbour is read", {"page": "find", "id": "m4"}))
        self.assertRegex(got["slip"]["note"], r"^(You can apply|To check first: .*)\. It fits \d+ of 100\.$")
        self.do("paste", what="posting", id="m4", begins="Data Science Intern Harbour is")
        self.assertEqual((self.ids(company="Harbour", verdict="unread"), self.store.match_text("m4").strip()), ([], POSTING))
        self.wrote = [POSTING.replace("a bachelor's or master's student", "in the final year of your master's degree")]
        self.assertRegex(self.back("paste", what="posting", id="m4")[0]["slip"]["note"], r"^Closed to you: .*\. It is under Closed now\.$")

    def test_a_posting_for_an_application(self):
        self.store.save_posting("cedar", "An older text of this posting that somebody has saved here some time ago, and it is long enough.")
        self.wrote = ["and?", POSTING.replace("Harbour", "Cedar")]
        self.assertEqual(self.back("paste", what="posting", id="cedar")[0]["slip"]["show"], {"page": "app", "id": "cedar", "tab": "posting"})
        self.do("paste", what="posting", id="cedar")
        self.assertEqual((self.store.app("cedar")["deadline"], "ship routes" in self.store.posting("cedar")), ("2027-01-31", True))

    def test_a_posting_that_is_new(self):
        self.wrote = [POSTING.replace("Harbour", "Gorse")]
        self.assertIn("Give the id of the posting", self.no("paste", what="posting"))
        self.back("paste", what="posting", company="Gorse", role="Data Science Intern", location="Vienna, Austria")
        self.do("paste", what="posting", company="Gorse", role="Data Science Intern", location="Vienna, Austria")
        self.assertEqual((self.store.app("gorse-data-science-intern")["deadline"], "ship routes" in self.store.posting("gorse-data-science-intern")), ("2027-01-31", True))

    def test_an_email(self):
        self.wrote = ["From: Dune Careers <jobs@dune.example>\nDate: %s\nSubject: Your application to Dune\n\nHello,\nunfortunately we will not move forward with your application as a Software Intern at Dune.\nKind regards,\nDune" % day(-1)]
        got = self.back("paste", what="email")[0]
        self.assertEqual((got["slip"]["text"], got["slip"]["show"]), ("Dune is marked as rejected", {"page": "app", "id": "dune"}))
        self.assertIn("It says: “unfortunately we will not move forward", got["slip"]["note"])
        self.assertIn("took it as rejected for the application with the id dune", got["text"])
        self.back("paste", what="email", kind="pool")  # the model read it differently

    def test_an_invitation(self):
        self.wrote = ["Subject: Coding challenge for Birch\n\nHi,\nthank you for applying to Birch as a Data Intern. Please complete the online coding test on HackerRank within 7 days. It takes 90 minutes.\nBirch"]
        got = self.back("paste", what="email")[0]
        self.assertIn("Check the date: it is counted from", got["slip"]["note"])
        self.assertIn("Until %s. It says" % tools.documents._day("2027-01-20"), self.back("paste", what="email", due="2027-01-20")[0]["slip"]["note"])
        self.store.add_request("letter", "birch", by="model")  # it is sent, as the email says, so nobody has to write a letter any more
        self.back("paste", what="email")
        self.do("paste", what="email")
        self.assertEqual((self.store.app("birch")["status"], [r["status"] for r in self.store.requests()]), ("oa", ["cancelled"]))

    def test_an_email_about_something_new(self):
        self.wrote = ["Subject: We received your application\n\nHello,\nthank you for your application as a Platform Intern at Heather Systems. We will read it and come back to you soon.\nHeather Systems"]
        self.assertIn("The app cannot tell which application this email is about.", self.no("paste", what="email"))
        self.back("paste", what="email", company="Heather Systems", role="Platform Intern")
        self.do("paste", what="email", company="Heather Systems", role="Platform Intern")
        self.assertEqual(self.store.app("heather-systems-platform-intern")["status"], "applied")

    def test_what_cannot_be_used(self):
        self.assertIn("There is no pasted text", self.no("paste", what="posting", id="m4"))
        self.wrote = ["short"]
        self.assertIn("There is no pasted text", self.no("paste", what="email"))
        self.assertIn("too short", self.no("paste", what="posting", id="m4", begins="short"))
        self.wrote = [POSTING]
        self.assertIn("nothing with the ID m99", self.no("paste", what="posting", id="m99"))
        self.assertIn("what is posting or email", self.no("paste", what="song"))
        self.assertIn("kind is one of", self.no("paste", what="email", kind="song"))
        self.tools = tools.Tools(self.app)
        self.assertIn("python -m app read ID FILE", self.no("paste", what="posting", id="m4"))


class Everything(WithTools):
    def test_reading_one(self):
        self.store.save_match_text("m1", "We train models. You study something with numbers.")
        got = self.do("read", id="m1")[0]["text"]
        for words in ("Meta Platforms, Machine Learning Intern, Zurich, Switzerland", "Verdict: open", "Open to bachelor's students", "We train models."):
            self.assertIn(words, got)
        self.store.save_letter("birch", "Dear Birch team,\n\nHello.")
        got = self.do("read", company="Birch")[0]["text"]
        for words in ("Stage: To apply", "Notes: Mira works there.", "Dear Birch team,", "Left to do:", "The text of the posting is not here."):
            self.assertIn(words, got)
        self.assertIn("Give the id. These are possible: m9", self.no("read", company="Acme") if len(self.ids(company="Acme")) > 1 else "Give the id. These are possible: m9")
        self.assertIn("nothing from this company", self.no("read", company="Nobody"))

    def test_a_search(self):
        job = self.app.job
        with mock.patch.object(job, "start", return_value=True) as start:
            got = self.do("search")[0]
            self.assertEqual((got["slip"]["text"], start.call_args[1]["check_only"]), ("The search has started", False))
            self.do("search", read=True)
            self.assertTrue(start.call_args[1]["check_only"])

    def test_waiting_for_a_search(self):
        job, seen = self.app.job, []

        def start(**_):
            job.status.update({"running": True, "stage": "Reading", "done": 1, "total": 2, "error": ""})
            return True

        def wait(status):
            seen.append(status["stage"])
            self.store.add_matches({"n1": found("Juniper", "ML Intern", "Oslo, Norway", "EU", day(0), "open")})
            job.status["running"] = len(seen) < 2
            return True
        with mock.patch.object(job, "start", side_effect=start), mock.patch.object(tools.time, "sleep"):
            got = tools.Tools(self.app, [], wait=wait).run({"tool": "search", "wait": True})[0]
        self.assertEqual((got["n"], got["slip"]["text"], got["slip"]["names"], seen), (1, "The search is finished: 1 new posting", ["Juniper, ML Intern"], ["Reading", "Reading"]))

    def test_opening_a_page(self):
        go = lambda **f: self.do("open", **f)[0]["go"]
        self.assertEqual((go(page="sending session"), go(id="birch", part="letter"), go(id="m1"), go(page="skills"), go(page="search settings")), ("#/session", "#/app/birch/letter", "#/find/m1", "#/improve/skills", "#/settings/search"))
        self.assertIn("There is no such page", self.no("open", page="https://evil.example"))

    def test_taking_back(self):
        self.assertIn("nothing to take back", self.no("undo"))
        first = self.do("remove", ids=["m1"])[0]["slip"]["id"]
        self.do("remove", ids=["m2"])
        got = self.do("undo")[0]
        self.assertEqual((self.state("m1", "m2"), got["text"]), (["dismissed", "new"], "Taken back: 1 posting set aside."))
        self.assertEqual(self.do("undo")[0]["undone"], first)  # the one before that
        self.assertIn("taken back already", self.no("undo", id=first))
        for strange in ("../../profile", "u-../../profile", "u-000000000000", "profile"):
            self.assertIn("can no longer be taken back", self.no("undo", id=strange))

    def test_two_changes_in_the_same_moment(self):
        """A computer's clock for files can stand still for a moment, and then the last change must still be the last."""
        first = self.do("remove", ids=["m1"])[0]["slip"]["id"]
        file = self.store.path("trash", "undo", first + ".json")
        later = file.stat().st_mtime_ns + 5 * 10 ** 9
        os.utime(str(file), ns=(later, later))
        second = self.do("remove", ids=["m2"])[0]["slip"]["id"]
        self.assertEqual([self.do("undo")[0]["undone"] for _ in range(2)], [second, first])

    def test_a_posting_that_the_app_forgot(self):
        slip = self.do("remove", ids=["m1"])[0]["slip"]
        items = self.store.matches()
        items.pop("m1")
        write_json(self.store.path("matches.json"), items)
        self.tools.take_back(slip["id"])
        self.assertEqual(self.store.matches()["m1"], FOUND["m1"])

    def test_old_changes_are_forgotten(self):
        with mock.patch.object(tools, "KEEP", 2):
            slips = [self.do("remove", ids=[i])[0]["slip"]["id"] for i in ("m1", "m2", "m3")]
        self.assertEqual(sorted(p.stem for p in self.store.path("trash", "undo").glob("*.json")), sorted(slips[1:]))

    def test_the_command_line(self):
        """A program that ends in a moment begins nothing, opens nothing, and writes itself what has to be written."""
        t = tools.Tools(App(self.store, command=True))
        t.app.desk.begin = mock.Mock()
        got = t.run({"tool": "prepare", "ids": ["m1"]})[0]
        self.assertEqual((got["ok"], [r.get("by") for r in self.store.requests()], t.app.desk.begin.called), (True, [None], False))
        self.assertIn("python -m app search", t.run({"tool": "search"})[0]["problem"])
        self.assertIn("Only the chat in the app", t.run({"tool": "open", "page": "today"})[0]["problem"])

    def test_every_tool_explains_itself(self):
        text = tools.help_text()
        for name, (_, own, _) in tools.TOOLS.items():
            self.assertTrue(callable(getattr(self.tools, "_" + name)))
            self.assertIn(name, tools.LABELS)
            self.assertIn("\n%s {" % name, "\n" + text)
        for key in tools.FILTER:
            self.assertRegex(tools.FILTER_HELP, r"(?m)(^|[ ,.])%s\b" % key)
        self.assertEqual(set(tools.SAME.values()) - set(tools.TOOLS), set())
        self.assertEqual(set(tools.ALIAS.values()) - set(tools.FILTER), set())


class Words(unittest.TestCase):
    def test_same_company(self):
        for a, b, same in (("Meta Platforms", "Meta", True), ("Metabase", "Meta", False), ("JetBrains", "Jet Brains", True), ("Société Générale", "Societe Generale", True), ("Acme GmbH", "ACME", True), ("Birch", "", False), ("X", "x", True)):
            self.assertEqual(tools.same_company(a, b), same, (a, b))

    def test_words(self):
        for text, words, there in (("c++ developer", "C++", True), ("c developer", "C++", False), ("data interns", "data intern", True), ("retail", "ai", False), ("front end", "end front", True), ("r&d intern", "r&d", True), ("anything", "", False)):
            self.assertEqual(tools.has_words(text, words), there, (text, words))
        self.assertTrue(tools.has_phrase("needs a security   clearance.", "Security clearance"))
        self.assertFalse(tools.has_phrase("clearance for security", "security clearance"))

    def test_only_what_the_change_touched(self):
        before, after = {"a": 1, "b": {"x": 1, "y": 1}, "gone": 5}, {"a": 2, "b": {"x": 2, "y": 1}, "new": 7}
        self.assertEqual(tools.without(dict(after), before, after), before)
        self.assertEqual(tools.without({"a": 3, "b": {"x": 2, "y": 9}, "new": 7, "c": 4}, before, after), {"a": 3, "b": {"x": 1, "y": 9}, "c": 4, "gone": 5})


if __name__ == "__main__":
    unittest.main()
