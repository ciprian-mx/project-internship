"""Emails from companies: every company, person and sentence here is invented."""
import datetime as dt
import io
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from app import __main__, mail, practice
from app.store import StoreError
from tests.helpers import WithStore

DAY = "2027-01-12"  # a Tuesday, on which all of these emails arrive
# (what it is, until when, subject, text)
EMAILS = [
    ("received", "", "Thank you for applying to Fathom Grid",
     "Hi Nora-Lin,\n\nThank you for your interest in Fathom Grid. We have received your application for the Backend Intern position and our team will review it carefully.\n\n"
     "If your profile matches what we are looking for, we will invite you to an interview.\n\nBest regards,\nThe Fathom Grid Team"),
    ("received", "", "Your application at Lumen Atlas",
     "Dear Nora-Lin,\nwe're writing to confirm that your application for Data Science Intern (REQ-20417) has been successfully submitted. Due to the high number of applications, only shortlisted candidates will be contacted. "
     "Unfortunately we cannot give feedback to everybody.\nLumen Atlas Recruiting"),
    ("received", "", "Application received", "We just got your resume! Your application will be taken into careful consideration.\nWhat happens next? Successful applicants will be asked to complete an online assessment."),
    ("received", "", "We've got your application", "Thanks for applying to Tern Compute.\nOur recruiters may reach out to schedule a call. If you are not selected for this position, keep an eye on our careers page."),
    ("received", "", "Ihre Bewerbung bei Fathom Grid", "Guten Tag Nora-Lin Sample,\n\nvielen Dank für Ihre Bewerbung als Praktikantin. Wir haben Ihre Unterlagen erhalten und melden uns in den nächsten zwei Wochen.\n\nMit freundlichen Grüßen"),
    ("received", "", "Votre candidature", "Bonjour,\n\nNous avons bien reçu votre candidature pour le stage Ingénieur logiciel et nous vous remercions de votre intérêt.\nSans réponse de notre part sous quatre semaines, veuillez considérer que votre candidature n'a pas été retenue."),
    ("received", "", "Confirmare aplicație", "Bună Nora-Lin,\n\nÎți mulțumim pentru interesul acordat. Aplicația ta pentru poziția de Software Intern a fost înregistrată.\nDacă profilul tău se potrivește, te vom contacta."),
    ("received", "", "Hemos recibido tu candidatura", "Hola Nora-Lin,\nHemos recibido tu candidatura para las prácticas en Lumen Atlas. Gracias por tu interés."),

    ("received", "", "Thanks for applying to Lumen Atlas", "Dear Nora-Lin,\nthank you for applying for the Data Science Intern position. In the meantime, take a look at our interview guide and read how we begin the interview process."),

    ("rejected", "", "Update on your application", "Hi Nora-Lin,\n\nThank you for taking the time to apply to Fathom Grid. Unfortunately, we won't be moving forward with your application this time.\nWe hope you will apply again.\n\nThe Fathom Grid Team"),
    ("rejected", "", "Thanks for applying to Tern Compute - we hope to stay in touch",
     "Dear Nora-Lin,\n\nThank you for your interest in the Research Intern role. We received a large number of strong applications. After careful review we have decided to proceed with other candidates whose experience is a closer match.\n\nWe will keep your resume on file."),
    ("rejected", "", "Your application to Lumen Atlas", "Dear Nora-Lin,\nWe regret to inform you that you have not been selected for the position. Thank you for completing the online assessment."),
    ("rejected", "", "Regarding the Backend Intern position", "Hello,\nthis position has now been filled, so we are no longer considering applications for it. We would love to see you apply for other roles."),
    ("rejected", "", "Your interview with Lumen Atlas", "Hi Nora-Lin,\n\nThank you for speaking with Tom and Aisha last week. We enjoyed our conversation. We are sorry that we cannot offer you a place in this summer's team."),
    ("rejected", "", "Application status", "Dear applicant,\nAfter a thorough evaluation, your application was unsuccessful on this occasion.\nPlease do not reply to this email."),
    ("rejected", "", "Ihre Bewerbung", "Liebe Frau Sample,\n\nvielen Dank für Ihre Bewerbung und Ihr Interesse. Leider müssen wir Ihnen mitteilen, dass wir Sie bei der Besetzung nicht berücksichtigen können.\n\nWir wünschen Ihnen alles Gute."),
    ("rejected", "", "Votre candidature chez Fathom Grid", "Bonjour,\n\nNous vous remercions de l'intérêt que vous portez à notre entreprise. Malheureusement, nous ne pouvons pas donner une suite favorable à votre candidature."),
    ("rejected", "", "Aplicația ta la Lumen Atlas", "Bună Nora-Lin,\n\nÎți mulțumim pentru timpul acordat. Din păcate, am decis să continuăm procesul cu alți candidați."),
    ("rejected", "", "Tu candidatura", "Hola,\n\nGracias por participar en el proceso. Lamentablemente, no has sido seleccionada para esta posición."),

    ("test", "2027-01-19", "Next step: online assessment", "Hi Nora-Lin,\n\nGreat news! We are excited to move you forward in the application process. Please complete the online coding assessment within 7 days of receiving this email. It takes about 90 minutes.\n\n"
     "Start the assessment: https://www.hackerrank.example/test/abc123\n\nIf you need an adjustment, let us know."),
    ("test", "2027-01-20", "Lumen Atlas Assessments - ACTION REQUIRED", "Dear Nora-Lin,\nYou have been invited to take the Lumen Atlas numerical reasoning test. The deadline is 20 January 2027, 23:59 CET.\nThe test link expires after that date."),
    ("test", "2027-01-15", "Reminder to complete your Tern Compute Assessment", "Hello Nora-Lin,\nthis is a friendly reminder that you have not completed your assessment yet. It must be submitted by Friday, January 15.\nTake the test here: https://app.codesignal.example/invite/1"),
    ("test", "2027-01-26", "Invitation to take on a few tasks", "Hi Nora-Lin,\nWe invited you to take on a task assignment, but we haven't received your submission yet. You have until 26/01/2027 to send it."),
    ("test", "2027-01-19", "Your HackerRank invitation from Fathom Grid", "Hi,\nFathom Grid has invited you to take a HackerRank test.\nTest duration: 75 minutes\nThe link is valid for 5 business days."),
    ("test", "2027-01-22", "Einladung zum Online-Test", "Hallo Nora-Lin,\n\nwir möchten Sie gerne näher kennenlernen und laden Sie zu unserem Online-Test ein. Bitte bearbeiten Sie den Test bis zum 22. Januar 2027."),
    ("test", "2027-01-17", "Test tehnic - Lumen Atlas", "Bună Nora-Lin,\n\nTe invităm să rezolvi un test tehnic. Ai la dispoziție 5 zile, până pe 17 ianuarie."),

    ("done", "", "Thank you for completing your assessment", "Hi Nora-Lin,\nThank you for completing your Fathom Grid Assessment. Our team will review your results and get back to you within two weeks."),
    ("done", "", "Assessment completed: Backend Intern", "You've completed the Backend Intern coding test for Tern Compute. No further action is needed."),
    ("done", "", "Thanks from Fathom Grid", "Hi Nora-Lin,\nThank you for completing your interview with our AI interviewer. We will get back to you soon."),
    ("done", "", "Tern Compute", "Hello Nora-Lin,\nyou have completed your short video interview for the Research Intern position. The team will watch it in the next days."),
    ("done", "", "Your test was submitted", "Hello,\nyour online assessment has been successfully submitted on January 11, 2027."),

    ("interview", "", "Interview invitation - Fathom Grid", "Hi Nora-Lin,\n\nWe were impressed by your profile and would like to invite you to a 45-minute video interview with our engineering team. Please choose a time slot that suits you: https://calendly.example/fathom/45min\n\nBest,\nIris"),
    ("interview", "2027-01-21", "Interview confirmation: Data Science Intern", "Dear Nora-Lin,\nThis confirms your interview with Lumen Atlas on Thursday, January 21, 2027 at 14:00 (CET). It will take 60 minutes.\nJoin: https://meet.google.example/xyz"),
    ("interview", "", "Quick chat?", "Hi Nora-Lin,\nI'm a recruiter at Tern Compute. I came across your application and would love to speak with you about the Research Intern role. When are you free this week?"),
    ("interview", "2027-01-25", "Einladung zum Vorstellungsgespräch", "Sehr geehrte Frau Sample,\n\ngerne laden wir Sie zu einem persönlichen Gespräch am 25.01.2027 um 10:00 Uhr ein."),
    ("interview", "", "Entretien", "Bonjour,\n\nVotre profil a retenu notre attention et nous souhaitons vous convier à un entretien en visioconférence."),
    ("interview", "", "Your next round at Fathom Grid", "Hi Nora-Lin,\n\nYour next round is a conversation by voice with our AI interviewer. No recruiter joins, so you can complete the interview whenever it suits you.\nIt takes 25 minutes.\n\n"
     "Start interview: https://www.hackerrank.example/interviewer/1"),
    ("interview", "2027-01-17", "Tern Compute: four questions for you", "Hello Nora-Lin,\nplease record your short video interview within 5 days. You can try every answer twice."),
    ("interview", "", "Interviu Lumen Atlas", "Bună Nora-Lin,\n\nNe-a plăcut profilul tău și am vrea să programăm un interviu online săptămâna viitoare."),

    ("offer", "2027-01-29", "Your internship offer", "Dear Nora-Lin,\n\nCongratulations! We are delighted to offer you the position of Backend Intern at Fathom Grid. Please find your offer letter attached and let us know your decision by 29 January 2027."),
    ("offer", "", "Good news from Tern Compute", "Hi Nora-Lin,\nthe team loved meeting you, and we would like to offer you an internship with us this summer!"),

    ("pool", "", "An update on your application", "Hello Nora-Lin,\nThank you for completing the process so far. We are happy to tell you that you have been placed in our talent pool, where several teams can see your profile. Matching happens on a rolling basis and may take several months. "
     "If a team selects you, we will contact you to schedule interviews."),
    ("todo", "", "[Action Required] Verify your email address", "Hi,\nPlease verify your email address to finish your application at Lumen Atlas.\nVerify: https://careers.lumenatlas.example/verify?token=1"),
    ("todo", "2027-01-18", "Your application is incomplete", "Dear Nora-Lin,\nyour application is still missing a transcript of records. Please upload it by 18 January."),
    ("news", "", "Your login code", "Your code is 482913. This code is valid for 10 minutes. If you did not request it, ignore this email."),
    ("news", "", "Status update (no action required)", "Hello,\nyour application was transferred to a new job requisition number. No action is needed from you."),
    ("news", "", "Still in review", "Hi Nora-Lin,\nThe team is currently reviewing all applications and we appreciate your patience."),
    ("news", "", "Join our open day", "Meet our teams on campus! Free pizza and a tour of the lab."),
]


class What(unittest.TestCase):
    def test_what_an_email_is_about(self):
        wrong = []
        for kind, _, subject, text in EMAILS:
            got, quote = mail.what(subject, text)
            if got != kind:
                wrong.append("%s instead of %s: %s | %s" % (got, kind, subject, quote))
        self.assertEqual([], wrong)

    def test_until_when(self):
        wrong = []
        for kind, until, subject, text in EMAILS:
            got = mail.due(kind, subject, text, DAY)
            if got != until:
                wrong.append("%s instead of %s: %s" % (got or "nothing", until or "nothing", subject))
        self.assertEqual([], wrong)


def eml(subject, sender, text="", html="", to="nora@example.com", date="Tue, 12 Jan 2027 09:30:00 +0100", more=""):
    """An email as a mail program saves it."""
    head = "Received: from mail.example (mail.example [192.0.2.1])\r\nFrom: %s\r\nTo: %s\r\nSubject: %s\r\nDate: %s\r\nMIME-Version: 1.0\r\n%s" % (sender, to, subject, date, more)
    if not html:
        return (head + "Content-Type: text/plain; charset=utf-8\r\n\r\n" + text).encode("utf-8")
    return (head + 'Content-Type: multipart/alternative; boundary="b"\r\n\r\n--b\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n%s\r\n--b\r\nContent-Type: text/html; charset=utf-8\r\n\r\n%s\r\n--b--\r\n' % (text, html)).encode("utf-8")


class Reading(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(mail, "today", lambda: DAY)
        patch.start()
        self.addCleanup(patch.stop)

    def read(self, data, name="", own=("nora@example.com",)):
        return mail.read(data if isinstance(data, bytes) else data.encode("utf-8"), name, own)

    def test_a_file(self):
        m = self.read(eml("=?utf-8?Q?Your_application_=E2=80=93_Backend_Intern?=", '"Fathom Grid Careers" <careers@fathomgrid.example>', "Hi Nora-Lin,\nwe have received your application."), "mail.eml")
        self.assertEqual(("Fathom Grid Careers", "careers@fathomgrid.example", "2027-01-12"), (m["name"], m["address"], m["date"]))
        self.assertEqual("Your application \u2013 Backend Intern", m["subject"])
        self.assertEqual(["nora@example.com"], m["to"])
        self.assertIn("received your application", m["text"])

    def test_a_file_with_only_a_page_keeps_its_links(self):
        page = '<html><head><style>p {color: red}</style></head><body><p>Hi Nora-Lin,</p><p>Please take our <b>coding test</b>.</p><p><a href="https://www.hackerrank.example/test/1">Start the test</a></p><p><a href="https://fathomgrid.example/unsubscribe">Unsubscribe</a></p></body></html>'
        m = self.read(eml("Coding test", "Fathom Grid <jobs@fathomgrid.example>", "", page), "x.eml")
        self.assertNotIn("color", m["text"])
        self.assertNotIn("https://", m["text"])
        self.assertEqual("https://www.hackerrank.example/test/1", mail._link(m["raw"], "test"))

    def test_an_unknown_charset_does_not_stop_it(self):
        data = b"From: a@b.example\r\nSubject: Hello\r\nDate: Mon, 11 Jan 2027 10:00:00 +0000\r\nMIME-Version: 1.0\r\nContent-Type: text/plain; charset=x-unknown\r\n\r\nWe have received your application, thank you."
        self.assertIn("received your application", self.read(data, "x.eml")["text"])

    def test_pasted_with_its_first_lines(self):
        for text, date in (("From: Lumen Atlas Recruiting <no-reply@lumenatlas.example>\nSent: Monday, January 11, 2027 3:15 PM\nTo: Nora-Lin Sample <nora@example.com>\nSubject: RE: Your application\n\nDear Nora-Lin,\nthank you for applying.", "2027-01-11"),
                           ("Von: Lumen Atlas Recruiting <no-reply@lumenatlas.example>\nGesendet: Montag, 11. Januar 2027 15:15\nAn: Nora-Lin Sample <nora@example.com>\nBetreff: Your application\n\nDear Nora-Lin,\nthank you for applying.", "2027-01-11"),
                           ("De la: Lumen Atlas Recruiting <no-reply@lumenatlas.example>\nTrimis: luni, 11 ianuarie 2027 15:15\nCătre: Nora-Lin Sample <nora@example.com>\nSubiect: Your application\n\nDear Nora-Lin,\nthank you for applying.", "2027-01-11"),
                           ("From:\nLumen Atlas Recruiting <no-reply@lumenatlas.example>\nSubject:\nYour application\n\nDear Nora-Lin,\nthank you for applying.", DAY)):
            m = self.read(text)
            self.assertEqual(("Lumen Atlas Recruiting", "no-reply@lumenatlas.example", "Your application", date), (m["name"], m["address"], m["subject"], m["date"]), text[:20])
            self.assertTrue(m["text"].startswith("Dear Nora-Lin"), m["text"])

    def test_copied_from_the_page_of_a_mailbox(self):
        m = self.read("Your application to Lumen Atlas\nInbox\nLumen Atlas Recruiting<no-reply@lumenatlas.example>\nMon 1/11/2027 3:15 PM\nTo: nora@example.com\n\nDear Nora-Lin,\nthank you for applying.")
        self.assertEqual(("Lumen Atlas Recruiting", "no-reply@lumenatlas.example", "Your application to Lumen Atlas", "2027-01-11"), (m["name"], m["address"], m["subject"], m["date"]))

    def test_forwarded_and_answered(self):
        inner = "---------- Forwarded message ---------\nFrom: Tern Compute <jobs@terncompute.example>\nDate: Fri, Jan 8, 2027 at 9:12 AM\nSubject: Coding test\nTo: <nora@uni.example>\n\nHi Nora-Lin,\nplease take our coding test by 20 January.\n\nOn Mon, Jan 4, 2027 at 8:00 AM Nora-Lin Sample wrote:\n> Dear team, unfortunately I am not available."
        m = self.read(eml("Fwd: Coding test", "Nora-Lin Sample <nora@example.com>", inner), "x.eml", own=("nora@example.com", "nora@uni.example"))
        self.assertEqual(("Tern Compute", "jobs@terncompute.example", "Coding test", "2027-01-08"), (m["name"], m["address"], m["subject"], m["date"]))
        self.assertIn("nora@uni.example", m["to"])
        self.assertNotIn("not available", m["text"])  # what you wrote is not what they say

    def test_only_the_text(self):
        m = self.read("Hi Nora-Lin,\n\nwe would like to invite you to an interview.")
        self.assertEqual(("", "", DAY), (m["subject"], m["address"], m["date"]))
        self.assertEqual("interview", mail.what(m["subject"], m["text"])[0])

    def test_what_it_cannot_read(self):
        for data, name in ((b"\xd0\xcf\x11\xe0" + b"0" * 50, "x.msg"), (b"%PDF-1.7", "x.pdf"), (b"PK\x03\x04", "x.docx"), (b"  \n ", ""), (b"a" * (mail.MOST + 1), "x.eml")):
            with self.assertRaises(StoreError):
                self.read(data, name)

    def test_the_link_that_matters(self):
        raw = "Hi,\nlearn more about us: https://fathomgrid.example/about\nStart the assessment here: https://eu.safelinks.protection.outlook.com/?url=https%3A%2F%2Fapp.codesignal.example%2Finvite%2F7&data=1\nPrivacy policy: https://fathomgrid.example/privacy"
        link = mail._link(raw, "test")
        self.assertEqual("app.codesignal.example", mail.host(link))
        self.assertEqual("", mail._link(raw, "rejected"))
        self.assertEqual("", mail._link("See https://fathomgrid.example/about", "test"))

    def test_spans_and_weekdays(self):
        for text, want in (("You have 5 days to complete the test.", "2027-01-17"), ("Please finish within three business days.", "2027-01-15"), ("Finish the test within 48 hours.", "2027-01-14"),
                           ("Please submit it by Friday.", "2027-01-15"), ("The test must be done in two weeks.", "2027-01-26"), ("The deadline is 01/20/2027.", "2027-01-20"), ("Deadline: 05/02/2027", "2027-02-05"),
                           ("You have two hours for the test.", ""), ("The code is valid for 3 days.", "")):
            self.assertEqual(want, mail.due("test", "", text, DAY), text)
        self.assertEqual("90 minutes", mail._length("The test takes 90 minutes."))
        self.assertEqual("2 hours", mail._length("You will have two hours."))
        self.assertEqual("", mail._length("Join the call 10 minutes before."))


class Finding(WithStore):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(mail, "today", lambda: DAY)
        patch.start()
        self.addCleanup(patch.stop)
        add = lambda company, role, **more: self.store.create_app(dict({"company": company, "role": role, "status": "applied", "applied": "2027-01-04"}, **more))["id"]
        self.backend, self.data = add("Fathom Grid", "Backend Intern"), add("Fathom Grid", "Data Science Intern", url="https://jobs.example/fathom/REQ-20417")
        self.lumen, self.bolt = add("Lumen Atlas (Berlin) GmbH", "Machine Learning Intern"), add("Bolt", "Mobile Intern")
        self.wish = add("Tern Compute", "Research Intern", status="wish", applied="")

    def look(self, subject, text, sender="noreply@hiring.example", **more):
        return mail.look(self.store, eml(subject, sender, text), "x.eml", **more)

    def test_by_company_role_and_number(self):
        self.assertEqual(self.lumen, self.look("Your application at Lumen Atlas", "Dear Nora-Lin, thank you for applying.")["app"])
        self.assertEqual(self.lumen, self.look("Your application", "We received your application.", "Recruiting <no-reply@lumenatlas.example>")["app"])
        self.assertEqual(self.lumen, self.look("Your application", "We received your application.", "lumenatlas@myworkday.example")["app"])
        self.assertEqual(self.backend, self.look("Fathom Grid: Backend Intern", "We received your application.")["app"])
        self.assertEqual(self.data, self.look("Fathom Grid", "We received your application for REQ-20417.")["app"])
        self.assertEqual(self.wish, self.look("Thank you for applying to Tern Compute", "We received your application.")["app"])

    def test_words_that_only_look_like_a_company(self):
        got = self.look("Your application", "Our team will not just bolt things together. We received your application.")
        self.assertEqual("", got["app"])
        self.assertEqual(self.bolt, self.look("Your application at Bolt", "We received your application.")["app"])

    def test_something_new(self):
        got = self.look("Thank you for applying to Quarry Robotics", "Hi Nora-Lin, thank you for applying for the Embedded Software Intern position at Quarry Robotics. We received your application.", "Quarry Robotics Hiring Team <no-reply@quarry.example>")
        self.assertEqual(("", "Quarry Robotics", "Embedded Software Intern"), (got["app"], got["company"], got["role"]))
        made = mail.save(self.store, dict(got, text=""))
        a = self.store.app(made["id"])
        self.assertTrue(made["new"])
        self.assertEqual(("applied", "2027-01-12", "Quarry Robotics"), (a["status"], a["applied"], a["company"]))

    def test_company_and_role_from_many_ways_of_writing(self):
        we = "We received your application."
        for subject, text, sender, company, role in (
                ("Your application for Summer Internship 2027 - Data Engineering at Quarry Robotics", we, "Quarry Robotics <no-reply@quarry.example>", "Quarry Robotics", "Summer Internship 2027 - Data Engineering"),
                ("Thank you!", "Thank you for applying for the Summer Internship 2027 - Data Engineering position.", "Quarry Robotics Careers <no-reply@quarry.example>", "Quarry Robotics", "Summer Internship 2027 - Data Engineering"),
                ("Your application: Software Engineer Intern (Backend)", we, "Cobalt Harbor <jobs@cobaltharbor.example>", "Cobalt Harbor", "Software Engineer Intern (Backend)"),
                ("Your application", we, "Jana Novak <jana.novak@cobaltharbor.example>", "Cobaltharbor", ""),
                ("Internship at Cobalt Harbor", we, "Jana Novak <jana.novak@mail.example>", "Cobalt Harbor", "Internship"),
                ("Thanks for applying to Cobalt Harbor \u2013 Software Engineering Intern", we, "no-reply@cobaltharbor.example", "Cobalt Harbor", "Software Engineering Intern"),
                ("Cobalt Harbor - Data Science Intern", we, "Jana Novak <jana.novak@mail.example>", "Cobalt Harbor", "Data Science Intern"),
                ("Application received: Data Science Intern at Cobalt Harbor", we, "no-reply@mail.example", "Cobalt Harbor", "Data Science Intern"),
                ("Ihre Bewerbung als Praktikant Softwareentwicklung (m/w/d) bei Kranich Systeme", "Wir haben Ihre Bewerbung erhalten.", "Kranich Systeme <karriere@kranich.example>", "Kranich Systeme", "Praktikant Softwareentwicklung (m/w/d)")):
            got = self.look(subject, text, sender)
            self.assertEqual((company, role), (got["company"], got["role"]), subject)

    def test_a_strange_text_does_not_keep_it_busy(self):
        """With some texts a careless pattern tries for hours. This runs in a program of its own, because a pattern cannot be stopped from inside."""
        code = ("import sys\nfrom app import mail\nfrom app.store import Store\nstore = Store(sys.argv[1])\n"
                "for t in ('a - ' * 300, 'b & c, d ' * 160, 'word ' * 2000, 'Abc Def of ' * 200, 'Intern (' * 300, 'we invite you to ' + 'very ' * 9000, 'https://example.com/a?b=c&d=e ' * 900, 'x' * 90000):\n"
                "    mail.look(store, ('From: A B <a@b.example>\\nSubject: Application for %s\\n\\nFor %s' % (t[:900], t)).encode())\nprint('done')")
        done = subprocess.run([sys.executable, "-c", code, self.root], cwd=str(Path(mail.__file__).parent.parent), stdout=subprocess.PIPE, universal_newlines=True, timeout=60)
        self.assertEqual("done", done.stdout.strip())

    def test_which_interview_it_is(self):
        for subject, text, kind in [
                ("Software Engineer Intern at Fathom Grid", "Your next round is a conversation with our AI interviewer. You can complete the interview whenever it suits you.\nStart interview: https://www.hackerrank.example/interviewer/1", "ai"),
                ("Your next round", "Your next round is a conversation by voice with our AI interviewer. No recruiter joins, so you can complete the interview whenever it suits you.", "ai"),
                ("Your next round", "There is no live interviewer, so you can complete the interview at any time. It is a one-way video interview with four questions.", "video"),
                ("Interview for Software Engineer Intern", "We would like to invite you to an interview. A recruiter will call you by phone.", "talk"),
                ("Interview for AI Engineer Intern", "We would like to invite you to an interview with two engineers from our AI team.", "technical")]:
            got = mail.look(self.store, eml(subject, "Fathom Grid <jobs@fathomgrid.example>", text))
            self.assertEqual(("interview", kind), (got["kind"], got["test"]), subject)

    def test_a_reminder_that_does_not_say_which_test(self):
        practice.begin(self.store, self.lumen, "game", "2027-01-20", new=True, day="2027-01-10")
        got = mail.look(self.store, eml("Reminder from Lumen Atlas", "Lumen Atlas <jobs@lumenatlas.example>", "Please complete your assessment by 20 January 2027."))
        self.assertEqual((self.lumen, "test", "game"), (got["app"], got["kind"], got["test"]))

    def test_a_limit_without_a_day_to_count_from(self):
        """"Within 7 days" counts from the day on which they sent it. Without that day the app says what it counted from."""
        self.store.save_profile({"person": {"email": "nora@example.com"}})
        text, team, own = "Please complete the coding assessment within 7 days.", "Fathom Grid <jobs@fathomgrid.example>", "Nora-Lin <nora@example.com>"
        sent = "\n\nFrom: %s\nSent: Monday, 11 January 2027 08:12\nTo: nora@uni.example\nSubject: Assessment\n\n%s" % (team, text)
        for name, data, sure in [("only the text", text.encode("utf-8"), False), ("from them", eml("Assessment", team, text), True), ("forwarded by hand", eml("Fwd: Assessment", own, text), False),
                                 ("forwarded with its first lines", eml("Fwd: Assessment", own, sent), True), ("a day in the text", b"Please complete the coding assessment by 20 January 2027.", True)]:
            got = mail.look(self.store, data)
            self.assertEqual("" if sure else got["due"], got["counted"], name)
            self.assertTrue(got["due"], name)
            self.assertEqual(not sure, "does not show when it was sent" in mail.as_text(self.store, got), name)
        self.assertEqual("2027-01-18", mail.look(self.store, eml("Fwd: Assessment", own, sent))["due"])

    def test_on_the_page_of_an_application(self):
        self.assertEqual(self.bolt, self.look("Your application", "We received your application.", prefer=self.bolt)["app"])
        self.assertEqual(self.lumen, self.look("Lumen Atlas: your application", "We received your application.", prefer=self.bolt)["app"])  # what the email says counts more

    def test_nothing_changes_before_you_say_so(self):
        before = {i: self.store.app(i) for i in self.store.app_ids()}
        self.look("Fathom Grid: Backend Intern", "Unfortunately we will not be moving forward with your application.")
        self.assertEqual(before, {i: self.store.app(i) for i in self.store.app_ids()})


class Saving(WithStore):
    def setUp(self):
        super().setUp()
        self.day = dt.date.today()
        self.id = self.store.create_app({"company": "Fathom Grid", "role": "Backend Intern", "status": "applied"})["id"]
        self.store.update_app(self.id, {"applied": ""})
        self.store.save_task({"title": "Follow up with Fathom Grid if there is no answer", "app": self.id, "due": self.at(4), "kind": "follow-up"})

    def at(self, days):
        return (self.day + dt.timedelta(days=days)).isoformat()

    def save(self, kind, **more):
        return mail.save(self.store, dict({"kind": kind, "app": self.id, "date": self.at(-1), "quote": "What they wrote."}, **more))

    def waiting(self):
        return [t["title"] for t in self.store.tasks().values() if not t.get("done")]

    def test_received(self):
        self.save("received", date=self.at(-9))
        a = self.store.app(self.id)
        self.assertEqual(("applied", self.at(-9)), (a["status"], a["applied"]))
        self.assertIn({"d": self.at(-9), "t": "They confirmed the application"}, a["log"])
        self.assertEqual(sorted((x["d"] for x in a["log"]), reverse=True), [x["d"] for x in a["log"]])
        self.assertEqual(1, len(self.waiting()))  # a confirmation is no answer yet

    def test_a_test_makes_a_plan(self):
        got = self.save("test", due=self.at(6), test="coding", link="https://www.hackerrank.example/test/1", length="90 minutes")
        a, x = self.store.app(self.id), practice.about(self.store, self.store.app(self.id), self.store.profile())
        self.assertEqual(("oa", self.at(6), "Coding test, 90 minutes"), (a["status"], a["due"], a["next"]))
        self.assertEqual(("coding", "https://www.hackerrank.example/test/1"), (x["kind"], x["link"]))
        self.assertIn("plan", got["said"])
        self.assertEqual([], self.waiting())  # they answered, so there is nothing to follow up

    def test_a_reminder_keeps_what_you_have_done(self):
        self.save("test", due=self.at(6), test="coding", link="https://www.hackerrank.example/test/1", length="90 minutes", date=self.at(-3))
        practice.step(self.store, self.id, "invite")
        for until in ("", self.at(5)):
            got = self.save("test", due=until, test="coding")
            a, x = self.store.app(self.id), practice.load(self.store, self.id)
            self.assertEqual((until or self.at(6), "Coding test, 90 minutes", "oa"), (a["due"], a["next"], a["status"]))
            self.assertEqual((["invite"], "https://www.hackerrank.example/test/1"), (list(x["done"]), x["link"]))
            self.assertIn("stays", got["said"])
        practice.over(self.store, self.id, self.at(-1))
        self.save("test", due=self.at(9), test="coding", date=self.at(0))  # the next round begins afresh
        self.assertEqual(({}, self.at(9)), (practice.load(self.store, self.id)["done"], self.store.app(self.id)["due"]))

    def test_two_invitations_at_once(self):
        self.save("test", due=self.at(8), test="coding", date=self.at(-3))
        before = self.store.app(self.id)
        got = self.save("interview", test="ai")
        self.assertEqual(("interview", "ai"), (self.store.app(self.id)["status"], practice.load(self.store, self.id)["kind"]))
        self.assertEqual([("Fathom Grid: coding test, if it is not done yet", self.at(8), "oa")], [(t["title"], t["due"], t["kind"]) for t in self.store.tasks().values() if not t["done"]])
        self.assertIn("interview with an AI is ready. The coding test is on your to-do list", got["said"])
        mail.undo(self.store, got)
        self.assertEqual((before["due"], "oa", []), (self.store.app(self.id)["due"], self.store.app(self.id)["status"], self.waiting()))
        self.save("interview", test="ai")
        self.save("done", quote="Thank you for completing the coding test.", date=self.at(0))  # the first one, not the interview
        self.assertEqual(("interview", "", []), (self.store.app(self.id)["status"], self.store.app(self.id)["waits"], self.waiting()))
        self.save("done", quote="Thank you for completing your interview.", date=self.at(0))
        self.assertEqual((self.at(0), ["Ask Fathom Grid whether there is news"]), (self.store.app(self.id)["waits"], self.waiting()))

    def test_a_test_that_you_noted_yourself(self):
        self.store.update_app(self.id, {"status": "oa", "due": self.at(4)})  # without an invitation in the history
        self.save("test", due=self.at(6), test="coding", length="90 minutes")
        a = self.store.app(self.id)
        self.assertEqual((self.at(6), "Coding test, 90 minutes"), (a["due"], a["next"]))
        self.assertEqual(1, sum(x["t"].startswith("Invited: coding test") for x in a["log"]))
        self.store.update_app(self.id, {"log": []})
        other = self.store.create_app({"company": "Tern Compute", "role": "Research Intern", "status": "applied"})["id"]
        self.store.update_app(other, {"status": "oa", "due": self.at(4), "next": "Online test"})
        self.save("interview", app=other, test="ai")
        self.assertEqual([("Tern Compute: coding test, if it is not done yet", self.at(4))], [(t["title"], t["due"]) for t in self.store.tasks().values() if t["app"] == other and not t["done"]])

    def test_an_old_invitation_whose_date_is_still_ahead(self):
        self.save("interview", test="ai", date=self.at(-1))
        got = self.save("test", due=self.at(8), test="coding", date=self.at(-3))
        self.assertEqual(("interview", ["Fathom Grid: coding test, if it is not done yet"]), (self.store.app(self.id)["status"], self.waiting()))
        self.assertIn("to-do list", got["said"])

    def test_done_with_the_one_that_has_no_plan(self):
        self.save("test", due=self.at(8), test="coding", date=self.at(-3))
        self.store.save_task({"title": "Fathom Grid: do the AI interview", "app": self.id, "due": self.at(8), "kind": "interview"})
        self.save("done", quote="You have completed your interview on HackerRank.", date=self.at(0))
        a = self.store.app(self.id)
        self.assertEqual(("oa", self.at(8), "", []), (a["status"], a["due"], a["waits"], self.waiting()))  # the coding test is still ahead

    def test_the_next_round_is_not_a_second_invitation(self):
        self.save("test", due=self.at(-2), test="coding", date=self.at(-9))
        self.save("interview", due=self.at(3), test="technical")  # the test was due before they wrote
        self.assertEqual([], self.waiting())

    def test_a_bad_link_is_not_kept(self):
        self.save("test", test="coding", link="javascript:alert(1)")
        self.assertEqual("", practice.load(self.store, self.id).get("link"))

    def test_done_before_you_noted_the_invitation(self):
        self.save("done")
        a = self.store.app(self.id)
        self.assertEqual(("oa", self.at(-1)), (a["status"], a["waits"]))
        self.assertEqual(["Ask Fathom Grid whether there is news"], self.waiting())

    def test_interview_offer_and_rejection(self):
        self.save("interview", due=self.at(3), test="technical")
        self.assertEqual(("interview", self.at(3)), (self.store.app(self.id)["status"], self.store.app(self.id)["due"]))
        self.save("offer", due=self.at(10), date=self.at(0))
        self.assertEqual(("offer", self.at(10)), (self.store.app(self.id)["status"], self.store.app(self.id)["due"]))
        self.save("rejected", date=self.at(0))
        self.assertEqual(("rejected", ""), (self.store.app(self.id)["status"], self.store.app(self.id)["due"]))

    def test_an_old_email_never_takes_an_application_back(self):
        self.save("interview", due=self.at(3), test="technical", date=self.at(-2))
        got = self.save("test", due=self.at(-20), test="coding", date=self.at(-30))
        a = self.store.app(self.id)
        self.assertEqual(("interview", self.at(3)), (a["status"], a["due"]))
        self.assertIn("history only", got["said"])
        self.assertEqual(self.at(-30), a["log"][-1]["d"])

    def test_the_rest(self):
        self.save("todo", todo="Upload your transcript", due=self.at(2))
        self.assertIn("Fathom Grid: Upload your transcript", self.waiting())
        self.save("pool")
        self.assertEqual("applied", self.store.app(self.id)["status"])
        self.save("news")
        self.assertIn({"d": self.at(-1), "t": "What they wrote."}, self.store.app(self.id)["log"])
        for bad in ({"kind": "nonsense"}, {"kind": "test", "due": "soon"}, {"kind": "received", "app": "", "company": ""}):
            with self.assertRaises(StoreError):
                mail.save(self.store, dict({"app": self.id, "date": self.at(0)}, **bad))

    def test_the_email_itself_is_not_kept(self):
        self.save("test", test="coding", text="A secret sentence of the email.")
        import pathlib
        for f in pathlib.Path(self.root).rglob("*"):
            if f.is_file():
                self.assertNotIn(b"secret sentence", f.read_bytes(), f.name)


class Inboxes(WithStore):
    def test_which_ones_to_look_into(self):
        s, day = self.store, dt.date.today()
        s.save_profile({"inboxes": [{"address": "Nora@Uni.example", "how": "hand"}, {"address": "n@forward.example", "how": "forward"}, {"address": "nora@uni.example"}]})
        p = s.profile()
        self.assertEqual([{"address": "nora@uni.example", "how": "hand"}, {"address": "n@forward.example", "how": "forward"}], p["inboxes"])
        self.assertEqual(["nora@example.com", "nora@uni.example", "n@forward.example"], mail.addresses(p))
        self.assertEqual([], mail.to_look(s, p, []))  # nothing waits for an answer
        waits = [{"status": "applied"}]
        self.assertEqual(["nora@uni.example"], mail.to_look(s, p, waits))
        mail.looked(s, "nora@uni.example")
        self.assertEqual([], mail.to_look(s, p, waits))
        mail.looked(s, "nora@uni.example", (day - dt.timedelta(days=mail.LOOK)).isoformat())
        self.assertEqual(["nora@uni.example"], mail.to_look(s, p, waits))
        with self.assertRaises(StoreError):
            s.save_profile({"inboxes": ["not an address"]})

    def test_an_address_on_your_cv_that_nobody_reads(self):
        with mock.patch.object(self.store, "cvs", lambda: [{"name": "Technical.pdf", "label": "Technical", "path": "x"}]), mock.patch.object(mail.assistant, "cv_text", lambda path: "Nora-Lin Sample | nora@uni.example | nora@example.com"):
            self.assertEqual([{"address": "nora@uni.example", "on": ["Technical"]}], mail.inboxes(self.store)["found"])
            self.store.save_profile({"inboxes": [{"address": "nora@uni.example"}]})
            self.assertEqual([], mail.inboxes(self.store)["found"])


class Commands(WithStore):
    def run_(self, *args, piped=""):
        with mock.patch("sys.stdout", io.StringIO()) as out, mock.patch("sys.stdin", io.TextIOWrapper(io.BytesIO(piped.encode("utf-8")), encoding="utf-8")), mock.patch.object(__main__, "Store", return_value=self.store):
            code = __main__.main(list(args))
        self.assertIn(code, (0, None))
        return out.getvalue()

    def test_an_email_that_is_piped_in(self):
        a = self.store.create_app({"company": "Fathom Grid", "role": "Backend Intern", "status": "applied"})
        text = "From: Fathom Grid <jobs@fathomgrid.example>\nTo: nora@uni.example\nSubject: Coding test\n\nPlease complete our coding assessment by 20 January 2099. It takes 90 minutes."
        self.assertIn("(test)", self.run_("mail", "-", piped=text))
        self.assertEqual("applied", self.store.app(a["id"])["status"])  # without --save nothing changes
        self.run_("mail", "-", "--save", "due=2099-01-21", piped=text)
        self.assertEqual(("oa", "2099-01-21"), (self.store.app(a["id"])["status"], self.store.app(a["id"])["due"]))

    def test_what_stands_behind_an_option(self):
        """Before Python 3.13, argparse alone stops at the option."""
        a = self.store.create_app({"company": "Fathom Grid", "role": "Backend Intern", "status": "applied"})
        self.run_("update", a["id"], "--log", "Called them", "notes=They like robots", "due=2099-01-21")
        self.assertEqual(("They like robots", "2099-01-21"), (self.store.app(a["id"])["notes"], self.store.app(a["id"])["due"]))
        self.run_("inbox", "nora@uni.example", "--looked", "how=assistant")
        self.assertEqual("assistant", self.store.profile()["inboxes"][0]["how"])
        for wrong in (["status", "due=2099-01-21"], ["update", a["id"], "--lgo", "x"], ["mail", "-", "--save", "--quickly"]):
            with mock.patch("sys.stderr", io.StringIO()) as err, self.assertRaises(SystemExit):
                self.run_(*wrong)
            self.assertIn("unrecognized arguments", err.getvalue())

    def test_the_inboxes(self):
        self.store.create_app({"company": "Fathom Grid", "role": "Backend Intern", "status": "applied"})
        self.run_("inbox", "nora@uni.example", "how=hand")
        self.assertIn("Look into: nora@uni.example", self.run_("status"))
        self.run_("inbox", "nora@uni.example", "--looked")
        self.assertNotIn("Look into:", self.run_("status"))
        self.assertIn("to:nora@uni.example OR from:nora@uni.example", self.run_("inbox", "nora@uni.example", "how=forward"))
        self.assertIn("to:nora@uni.example OR from:nora@uni.example", self.run_("status"))
        self.assertEqual([{"address": "nora@uni.example", "how": "forward"}], self.store.profile()["inboxes"])

    def test_letters_that_are_not_encoded(self):
        got = mail.read("From: J\u00f6rg M\u00fcller <jobs@acme.example>\nSubject: Pr\u00e1ctica \u2013 datos\nMIME-Version: 1.0\nContent-Type: text/plain; charset=utf-8\n\nHola, hemos recibido tu candidatura.".encode("utf-8"), "x.eml")
        self.assertEqual(("J\u00f6rg M\u00fcller", "Pr\u00e1ctica \u2013 datos"), (got["name"], got["subject"]))
        got = mail.read(b"From: =?x-unknown?Q?Acme?= <jobs@acme.example>\nSubject: =?utf-8?Q?Pr=C3=A1ctica?=\nMIME-Version: 1.0\n\nHola, hemos recibido tu candidatura.", "x.eml")
        self.assertEqual("Pr\u00e1ctica", got["subject"])


if __name__ == "__main__":
    unittest.main()
