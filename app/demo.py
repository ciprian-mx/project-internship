"""Made-up data for trying the app and for screenshots: python -m app --demo

Every person and company here is invented. The data goes to a temporary folder.
"""
import atexit
import datetime as dt
import json
import shutil
import tempfile
import time
from pathlib import Path

from . import documents, people, score
from .store import Store
from .util import read_text, write_bytes, write_json, write_text

LETTER = """Dear Petrel team,

Your write-up on teaching small speech models from a large one is the reason I am applying: [name the one result from the article that surprised you].

For my third-year project I trained a keyword spotter that runs on a phone. I collected the recordings, wrote the training code in PyTorch and brought the error rate from 9% to 4% by cleaning the labels rather than by making the model larger.

I also tutor first-year students in algorithms, so I am used to explaining a decision to people who will question it. [Say in one sentence what you want to learn from this team.]

I can work full time from 14 June to 12 September.

Ines Vale
"""

SECOND = """Dear Northlight team,

Your stair climber learned its first staircase in one night of recordings. Getting that far with little data is what I would like to learn, and it is why I am applying.

My third-year project had the same problem on a smaller scale. I trained a keyword spotter that runs on a phone, and there were never enough recordings. I collected more myself, cleaned the labels and brought the error rate from 9% to 4% without making the model larger.

I also tutor first-year students in algorithms, so I am used to explaining a decision to people who will question it.

I can work full time from 14 June to 12 September.

Ines Vale
"""

THIRD = """Dear Marram team,

You predict which patients need a call before they need a bed. My tutoring taught me what such a list is worth: the students who asked nothing were the ones who needed help.

For the keyword spotter in my third year I learned to distrust a good number. The first version had an error rate of 9%, and most of it came from wrong labels. I listened to the recordings again, corrected them and arrived at 4%.

I can work full time from 14 June to 12 September.

Ines Vale
"""

POSTING = """Machine Learning Intern

We build speech recognition for ships and harbours, where the noise never stops.

What you will do
- Train and evaluate small speech models
- Build the tools that clean our recordings
- Show your results to the whole team at the end

Who we look for
- You are studying computer science or a related field (bachelor's or master's)
- You write clear Python and have used PyTorch or JAX
- You can work with us for 10 to 12 weeks between June and September
"""

ROBOTS = """Perception Intern

Our robots carry parcels up the stairs of old houses. You help them see where the next step is.

What you will do
- Train models that find steps and edges in camera pictures
- Test them on a real robot twice a week

Who we look for
- You graduate in 2027 or later
- You write Python or C++ and work with Linux
- You have trained a model on data that you collected yourself
"""

ALONE = """Summer research programme

Ten students spend eight weeks with one of our groups in marine acoustics.

We would like to get to know you, so please write your motivation letter yourself, without ChatGPT or other AI tools.

You are studying for a bachelor's degree in science or engineering.
"""

CHECKED = """## Check
You can apply: “You are studying computer science or a related field (bachelor's or master's)”.
- Dates: 10 to 12 weeks between June and September, and you are free for 13 weeks.
- Right to work: you are a citizen of Spain, so you need no visa in the Netherlands.

## Corrected in the second check
- “Led a team of three” became “worked in a team of three”, as in your CV."""


def small_pdf(lines):
    """A plain one-page PDF, written by hand so that no library is needed."""
    esc = lambda s: s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    text = "BT /F1 11 Tf 15 TL 60 780 Td " + " ".join("(%s) Tj T*" % esc(x) for x in lines) + " ET"
    parts = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
             "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
             "<< /Length %d >>\nstream\n%s\nendstream" % (len(text), text), "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, places = "%PDF-1.4\n", []
    for i, p in enumerate(parts, 1):
        places.append(len(out))
        out += "%d 0 obj\n%s\nendobj\n" % (i, p)
    start = len(out)
    out += "xref\n0 6\n0000000000 65535 f \n" + "".join("%010d 00000 n \n" % x for x in places)
    return (out + "trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % start).encode("latin-1")


def _folder():
    """A temporary folder that goes away with the demo, or a day later if the window was simply closed."""
    for old in Path(tempfile.gettempdir()).glob("internship-demo-*"):
        try:
            if time.time() - old.stat().st_mtime > 86400:
                shutil.rmtree(str(old), ignore_errors=True)
        except OSError:
            continue
    folder = tempfile.mkdtemp(prefix="internship-demo-")
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    return folder


def make(folder=None):
    root = Path(folder or _folder())
    store, day = Store(root), lambda n: (dt.date.today() + dt.timedelta(days=n)).isoformat()
    year = dt.date.today().year + (dt.date.today().month > 8)
    store.create({
        "inboxes": [{"address": "ines.vale@student.example.com", "how": "hand"}],
        "person": {"first_name": "Ines", "last_name": "Vale", "email": "ines.vale@example.com", "phone": "+34 600 000 000", "city": "Valencia", "country": "Spain", "citizenship": ["Spain"],
                   "linkedin": "https://www.linkedin.com/in/example", "github": "https://github.com/example"},
        "studies": {"university": "Example University", "country": "Spain", "faculty": "Computer Science", "degree": "Bachelor of Computer Science", "level": "bachelor", "year": 3, "years": 4,
                    "start": "%d-09" % (year - 3), "graduation": "%d-07" % (year + 1), "grade": "8.4 / 10", "grade_note": "10 is the top grade, 5 a pass"},
        "available": {"from": "%d-06-14" % year, "to": "%d-09-12" % year}, "languages": ["Spanish", "English", "German"],
        "search": {"season": year, "every_day": False, "regions": {"EU": 3, "Switzerland": 3, "UK": 2, "Remote": 2}, "roles": {"ml": 3, "software": 2, "research": 2, "data": 1}},
        "skills": ["Python", "PyTorch", "C++", "SQL", "Git", "Linux", "React", "speech recognition", "algorithms"],
        "extra": [{"label": "English level", "value": "C1 (IELTS 7.5)"}]})
    school = ["Education", "Bachelor of Computer Science, Example University, Valencia", "", "Languages", "Spanish (native), English (C1), German (A2)"]
    for name, label, use, lines in (("ML.pdf", "Machine learning", "ML, research and data roles",
                                     ["Projects", "Keyword spotter on a phone, third-year project", "- Collected the recordings and wrote the training code in PyTorch", "- Cut the error rate from 9% to 4% by cleaning the labels", "Tide tables, own project", "- Predicts the tide of one harbour with scikit-learn and SQL",
                                      "", "Skills", "Python, PyTorch, scikit-learn, SQL, Git, Linux, speech recognition"]),
                                    ("Software.pdf", "Software", "Backend and full-stack roles",
                                     ["Experience", "Student job, university library", "- Built the booking system for study rooms with React and FastAPI", "- Packed it with Docker, so that the library can run it alone", "Tutor for algorithms, first-year students",
                                      "", "Skills", "Python, React, FastAPI, Docker, SQL, Git, Linux"])):
        write_bytes(store.path("cvs", name), small_pdf(["Ines Vale", "ines.vale@example.com", "", "This is a made-up CV for the demo.", ""] + lines + [""] + school))
        store.label_cv(name, label, use)
    asks = {"ml": "Requirements:\n- Python and PyTorch or TensorFlow\n- Machine learning\n- Git\nNice to have:\n- Docker and Kubernetes", "web": "Requirements:\n- React and TypeScript\n- SQL\n- Git and CI/CD\nNice to have:\n- AWS",
            "vision": "Requirements:\n- C++ or Python\n- Computer vision\n- Linux\nNice to have:\n- Robotics and CUDA", "data": "Requirements:\n- Python and SQL\n- Statistics\nNice to have:\n- Spark and Airflow"}

    def fit(verdict, *why, **facts):
        needs = score.needs(asks[facts.pop("asks", "ml")])
        return dict({"verdict": verdict, "why": list(why), "facts": facts, "quote": "", "checked": day(0), "needs": needs}, **({"asks": len(why)} if verdict == "check" else {}))

    refused = {"verdict": "unread", "why": ["This site does not let programs read its postings. Open it, copy its text and paste it here."], "facts": {}, "quote": "", "checked": day(0), "kind": "refused",
               "tries": 1, "again": day(14) + "T09:00:00"}
    apps = [
        dict(company="Petrel Speech", role="Machine Learning Intern", location="Rotterdam, Netherlands", url="https://example.com/petrel", region="EU", due=day(1), deadline=day(6), cv="ML.pdf", kind="startup",
             letter={"title": "Cover letter"}, fit=fit("open", "Open to bachelor's students", Level="Bachelor's or master's students", Length="10 to 12 weeks", Pay="EUR 1,400 per month"),
             answers=[{"q": "What did you build that you are proud of?", "a": "A keyword spotter that runs on a phone without a connection. I cut its error rate from 9% to 4% by cleaning the training labels.", "by": "model", "must": True, "name": "question_1"},
                      {"q": "Are you allowed to work in the Netherlands?", "a": "Yes", "options": ["Yes", "No"], "by": "profile", "must": True, "name": "question_2"},
                      {"q": "Which of these have you used?", "a": "Python\nPyTorch", "options": ["Python", "PyTorch", "JAX", "Rust"], "many": True, "by": "model", "name": "question_3"},
                      {"q": "How did you hear about us?", "a": "", "options": ["A friend", "Your website", "A job site", "An event"], "must": True, "name": "question_4"}],
             form={"system": "Greenhouse", "letter": "yes", "yours": ["Pronouns (voluntary)", "I agree that my data is kept for a year"], "read": day(0)}, notes="Mira from the robotics club worked there last summer."),
        dict(company="Northlight Robotics", role="Perception Intern", location="Zurich, Switzerland", url="https://example.com/northlight", region="Switzerland", due=day(4), posted=day(-5), cv="ML.pdf", letter={"title": "Cover letter"}, fit=fit("open", "Your graduation date fits", Graduation="2027 or later", asks="vision"),
             answers=[{"q": "When can you start?", "a": day(173), "date": True, "by": "profile", "must": True, "name": "start"}, {"q": "Which of our robots would you work on, and why?", "a": "The stair climber. It learns from few recordings, and that was the hard part of my keyword spotter too.", "by": "model", "must": True, "name": "why"}],
             form={"system": "Lever", "letter": "yes", "yours": [], "read": day(0)}),
        dict(company="Marram Health", role="Data Science Intern", location="Stockholm, Sweden", url="https://example.com/marram", region="EU", due=day(6), posted=day(-9), cv="ML.pdf", letter={"title": "Cover letter"}, fit=fit("open", "Open to bachelor's students", asks="data"),
             answers=[{"q": "Why do you want to work in health care?", "a": "My mother is a nurse, and I have seen how much of the day goes into lists that a computer could keep.", "must": True, "name": "why"}], form={"system": "Greenhouse", "letter": "yes", "yours": ["I agree that my data is kept for a year"], "read": day(0)}),
        dict(company="Tideline Labs", role="Audio Research Intern", location="Hamburg, Germany", url="https://example.com/tideline", region="EU", deadline=day(1), posted=day(-24), cv="ML.pdf", kind="job", fit=fit("open", "Open to bachelor's students", Length="3 months"),
             answers=[{"q": "When can you start?", "a": day(173), "date": True, "by": "profile", "must": True, "name": "start"}], form={"system": "Lever", "letter": "no", "yours": [], "read": day(0)}),
        dict(company="Foxglove Games", role="Gameplay Programming Intern", location="Malmö, Sweden", url="https://example.com/foxglove", region="EU", deadline=day(-3), posted=day(-50), letter={"title": "Cover letter"}, fit=fit("check", "The posting does not say which students can apply", asks="web")),
        dict(company="Quillwork", role="Software Engineering Intern", location="Berlin, Germany", url="https://example.com/quillwork", region="EU", due=day(9), letter={"title": "Cover letter"}, fit=fit("check", "The posting does not say which students can apply", asks="web")),
        dict(company="Harbour Institute", role="Summer research programme", location="Copenhagen, Denmark", url="https://example.com/harbour", region="EU", deadline=day(31), cv="ML.pdf", kind="research", letter={"title": "Motivation letter"}),
        dict(company="Fathom Grid", role="Backend Intern", location="Remote, Europe", region="Remote", status="oa", applied=day(-12), posted=day(-13), cv="Software.pdf", due=day(2), next="Online test, 90 minutes", fit=fit("open", "Open to bachelor's students", asks="web")),
        dict(company="Tern Compute", role="Compiler Intern", location="Cambridge, UK", region="UK", status="interview", applied=day(-25), posted=day(-27), cv="Software.pdf", due=day(5), next="Call with the team at 15:00"),
        dict(company="Oakline Maps", role="Data Engineering Intern", location="Vienna, Austria", region="EU", status="applied", applied=day(-1), posted=day(-3), cv="ML.pdf"),
        dict(company="Sable Studio", role="Full-stack Intern", location="Lisbon, Portugal", region="EU", status="applied", applied=day(-2)),
        dict(company="Lumen Atlas", role="AI Engineering Intern", location="Paris, France", region="EU", status="applied", applied=day(-9), posted=day(-16), cv="ML.pdf"),
        dict(company="Kestrel Pay", role="Software Intern", location="London, UK", region="UK", status="rejected", applied=day(-40)),
    ]
    # What went out before: company, role, place, region, kind, CV, days ago, days after it was posted, how far it came, days until the answer
    past = [("Plover Robotics", "Machine Learning Intern", "Zurich, Switzerland", "Switzerland", "startup", "ML.pdf", 71, 1, "oa", 8), ("Cinder Audio", "Speech Research Intern", "Berlin, Germany", "EU", "startup", "ML.pdf", 64, 2, "interview", 11),
            ("Osprey Health", "Data Science Intern", "Utrecht, Netherlands", "EU", "job", "ML.pdf", 58, 2, "oa", 14), ("Thistle Mobility", "Computer Vision Intern", "Munich, Germany", "EU", "job", "ML.pdf", 50, 3, "oa", 6),
            ("Bramble Works", "Frontend Intern", "Dublin, Ireland", "EU", "startup", "Software.pdf", 49, 3, "no", 12), ("Quarry Bank", "Software Engineering Intern", "London, UK", "UK", "job", "Software.pdf", 70, 19, "no", 21),
            ("Kelpie Systems", "Platform Intern", "Edinburgh, UK", "UK", "job", "Software.pdf", 66, 25, "no", 17), ("Larkspur Data", "Data Engineering Intern", "Paris, France", "EU", "job", "Software.pdf", 57, 12, "", 0),
            ("Fernhill Research", "Machine Learning Intern", "Cambridge, UK", "UK", "job", "ML.pdf", 51, 30, "no", 9), ("Dunlin Energy", "Software Intern", "Oslo, Norway", "EU", "job", "Software.pdf", 44, 16, "", 0),
            ("Sorrel Games", "Gameplay Intern", "Barcelona, Spain", "EU", "startup", "Software.pdf", 43, 9, "no", 5), ("Amberline", "Backend Intern", "Vienna, Austria", "EU", "job", "Software.pdf", 37, 22, "oa", 13),
            ("Yarrow Security", "Security Intern", "Madrid, Spain", "EU", "job", "Software.pdf", 36, 28, "no", 10), ("Cobble Street", "Data Analyst Intern", "Lisbon, Portugal", "EU", "job", "ML.pdf", 30, 11, "", 0),
            ("Heron Optics", "Machine Learning Intern", "Ghent, Belgium", "EU", "job", "ML.pdf", 29, 17, "", 0)]
    names_ = {"oa": "Assessment", "interview": "Interview"}
    for company, role, place, region, kind, cv, ago, after, far, wait in past:
        i = store.create_app({"company": company, "role": role, "location": place, "region": region, "kind": kind, "cv": cv, "status": "rejected" if far else "applied", "applied": day(-ago), "posted": day(-ago - after)})["id"]
        log = [{"d": day(-ago), "t": "Applied (was to apply)"}] + ([{"d": day(wait - ago), "t": "%s (was applied)" % names_[far]}] if far in names_ else []) + ([{"d": day(wait - ago + (9 if far != "no" else 0)), "t": "Rejected (was %s)" % names_.get(far, "applied").lower()}] if far else [])
        file = store.app_dir(i) / "application.json"
        write_json(file, dict(json.loads(read_text(file)), log=log[::-1], updated=day(-ago)))
    ids = {a["company"].split()[0]: store.create_app(a)["id"] for a in apps}
    urls = {a["company"].split()[0]: a.get("url") for a in apps}
    for name, text in (("Petrel", LETTER), ("Northlight", SECOND), ("Marram", THIRD)):
        store.save_letter(ids[name], text)
    for name, text in (("Petrel", POSTING), ("Northlight", ROBOTS), ("Harbour", ALONE)):
        write_text(store.app_dir(ids[name]) / "posting.txt", "%s\n\n%s" % (urls[name], text))
    for i in ids.values():
        documents.refresh_cv(store, store.app(i), store.profile())
    store.save_task({"title": "Ask Professor Marin for a recommendation letter", "due": day(3), "app": ids["Harbour"]})
    store.save_task({"title": "Follow up with Lumen Atlas if there is no answer", "due": day(5), "app": ids["Lumen"], "kind": "follow-up"})
    names = [("Gannet Systems", "Machine Learning Intern", "Amsterdam, Netherlands", "EU", 91, "startup", "YC W24", fit("open", "Open to bachelor's students", "Your graduation date fits", Level="Bachelor's or master's students", Dates="June to September", Pay="EUR 2,000 per month")),
             ("Alder Vision", "Computer Vision Intern", "Lausanne, Switzerland", "Switzerland", 88, "job", "", fit("open", "Wants penultimate-year students, which you are", Length="12 weeks", asks="vision")),
             ("Moss and Reed", "Software Engineer Intern", "Munich, Germany", "EU", 79, "job", "", fit("open", "Open to bachelor's students", asks="web")),
             ("Copperline", "AI Research Intern", "London, UK", "UK", 77, "startup", "a16z", fit("check", "The posting does not say which students can apply", "You would need a visa for the UK")),
             ("Brightwater", "Platform Engineering Intern", "Dublin, Ireland", "EU", 74, "job", "", fit("check", "Runs May to August; you are free from 14 June", Dates="May to August", asks="web")),
             ("Juniper Lane", "Data Science Intern", "Stockholm, Sweden", "EU", 70, "job", "", None),
             ("Saltmarsh", "Software Intern", "Ghent, Belgium", "EU", 76, "job", "", refused),
             ("Halyard", "NLP Intern", "Paris, France", "EU", 86, "startup", "", fit("closed", "Takes 6 months; you are free for 13 weeks", Length="6 months"))]
    store.add_matches({"demo%02d" % i: dict(company=c, title=t, location=l, region=r, score=s, kind=k, tag=tag, fit=f or {}, url="https://example.com/%d" % i, posted=day(-3 - i), source="Demo",
                                            why=[], state="closed" if f and f["verdict"] == "closed" else "new", found=day(0)) for i, (c, t, l, r, s, k, tag, f) in enumerate(names)})
    asked = people.save(store, {"name": "Joost Merel", "role": "Speech engineer", "app": ids["Petrel"], "how": "alumni", "link": "https://www.linkedin.com/in/example-joost", "notes": "Studied at Example University until 2023. Gave a talk on training with noisy recordings."})["id"]
    people.save(store, {"message": people.draft(store, asked, "talk")["text"], "kind": "talk"}, asked)
    known = people.save(store, {"name": "Priya Sandoval", "role": "University recruiter", "app": ids["Lumen"], "how": "recruiter", "email": "priya@example.com", "message": "Hi Priya,\n\nI applied for the AI Engineering internship last week. Would the team in Lyon also be possible?\n\nThank you,\nInes"})["id"]
    people.sent(store, known, day(-8))
    known = people.save(store, {"name": "Aino Kask", "role": "Compiler engineer", "app": ids["Tern"], "how": "team", "link": "https://www.linkedin.com/in/example-aino", "message": "Hi Aino, I read your article on inlining. May I ask you one short question about your team?"})["id"]
    people.sent(store, known, day(-20))
    people.save(store, {"state": "answered"}, known)
    store.add_request("interview", ids["Tern"], "They build a compiler for Rust, and I have only written C++")
    done = store.add_request("prepare", ids["Petrel"])
    store.close_request(done["id"], "The letter is built around your keyword spotter. Two gaps only you can fill: what surprised you in their article, and what you want to learn there.", result=CHECKED, changed=["letter", "answers", "cv"])
    store.set_state(sessions=[{"d": day(-2), "sent": 2, "minutes": 14}], last_search=day(0) + "T08:12:00", searches=[{"time": day(0) + "T08:12:00", "new": 6, "closed": 1, "missed": [], "checked": 7, "gone": 0, "startups": 2, "scanned": 9120, "seconds": 41}])
    return root
