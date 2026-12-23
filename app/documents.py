"""The copy sheet, letters, the PDF files to upload, and your dates as a calendar file."""
import base64
import datetime as dt
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import paths, places
from .store import OWN_CV, OWN_FILE, STATUS_NAMES, StoreError
from .util import fold, now, read_text, today, write_bytes

MONTHS = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
# A gap is something only you can fill in: [at least two words, or one long one, in square brackets].
GAP = re.compile(r"\[(?!\s*\])(?=[^\[\]]*\s|[^\[\]]{12,})[^\[\]\n]{3,400}\](?!\()")


def gaps(text):
    return [m.group(0) for m in GAP.finditer(text or "")]


def words(text):
    return len(re.findall(r"\S+", text or ""))


# ---------------------------------------------------------------- copy sheet
def _day(iso):
    y, m, d = iso.split("-")
    return "%d %s %s" % (int(d), MONTHS[int(m)], y)


def _month(value):
    m = re.match(r"^(\d{4})-(\d{2})", value or "")
    return "%s %s" % (MONTHS[int(m.group(2))], m.group(1)) if m else (value or "")


def _bare_link(u):
    return re.sub(r"^https?://(www\.)?", "", u or "").rstrip("/")


def full_name(profile):
    p = profile.get("person") or {}
    return " ".join(x for x in (p.get("first_name"), p.get("last_name")) if x)


def fill(text, profile, app):
    """Puts your details and the application's into a template: {company}, {role}, {name}, {degree}, {from}."""
    values = {"company": app.get("company") or "", "role": app.get("role") or "", "name": full_name(profile), "first_name": (profile.get("person") or {}).get("first_name") or "",
              "university": (profile.get("studies") or {}).get("university") or "[your university]", "degree": (profile.get("studies") or {}).get("degree") or "[your degree]", "applied": _day(app["applied"]) if app.get("applied") else "[date]",
              "from": _day(profile["available"]["from"]) if (profile.get("available") or {}).get("from") else "[start]",
              "to": _day(profile["available"]["to"]) if (profile.get("available") or {}).get("to") else "[end]"}
    return re.sub(r"\{(%s)\}" % "|".join(values), lambda m: values[m.group(1)], text or "")


def copy_sheet(profile, app, answers, messages):
    """[{title, rows: [{label, value, alt: [...]}]}]: every value a form may ask for, ready to copy."""
    p, s, a = profile.get("person") or {}, profile.get("studies") or {}, profile.get("available") or {}
    place = places.where(app)
    if place in ("", "Remote", "Other"):
        place = places.canonical(p.get("country")) if place == "Remote" else ""  # a remote job is done from home
    work = places.rights(profile, place) if place else {}
    phone = p.get("phone") or ""
    national = re.sub(r"^\+\d{1,3}[\s-]?", "", phone)
    grad = _month(s.get("graduation"))
    year = "%s of %s" % (s.get("year"), s.get("years")) if s.get("year") and s.get("years") else ""

    def rows(*items):
        out = []
        for label, value, *alt in items:
            if value:
                out.append({"label": label, "value": str(value), "alt": [x for x in alt if x and x != value]})
        return out

    first = p.get("first_name") or ""
    groups = [
        {"title": "About you", "rows": rows(
            ("First name", first, re.split(r"[\s-]", first)[0] if first else ""), ("Last name", p.get("last_name")), ("Full name", full_name(profile), "%s %s" % (re.split(r"[\s-]", first)[0], p.get("last_name")) if first and p.get("last_name") else ""),
            ("Email", p.get("email")), ("Phone", phone, re.sub(r"\D", "", national), re.sub(r"[\s-]", "", phone)), ("City", p.get("city")), ("Country", p.get("country")),
            ("LinkedIn", p.get("linkedin"), _bare_link(p.get("linkedin"))), ("GitHub", p.get("github"), _bare_link(p.get("github"))), ("Website", p.get("website"), _bare_link(p.get("website"))))},
        {"title": "Studies", "rows": rows(
            ("University", s.get("university")), ("Faculty", s.get("faculty")), ("Degree", s.get("degree")), ("Year of study", year),
            ("Started", _month(s.get("start")), (s.get("start") or "")), ("Expected graduation", grad, "%s/%s" % (s["graduation"][5:7], s["graduation"][:4]) if s.get("graduation") else "", s.get("graduation")),
            ("Grade", s.get("grade")), ("Grade, explained", "%s (%s)" % (s.get("grade"), s.get("grade_note")) if s.get("grade") and s.get("grade_note") else ""),
            ("Languages", ", ".join(profile.get("languages") or [])))},
        {"title": "This job", "rows": rows(
            ("Available from", _day(a["from"]) if a.get("from") else "", a.get("from")), ("Available until", _day(a["to"]) if a.get("to") else "", a.get("to")),
            ("Availability", "Full time from %s to %s" % (_day(a["from"]), _day(a["to"])) if a.get("from") and a.get("to") else ""),
            ("Can you work in %s?" % places.in_text(place), work.get("right")),
            ("Do you need sponsorship?", work.get("sponsorship")), ("Company", app.get("company")), ("Role", app.get("role")), ("Posting", app.get("url")))},
    ]
    extra = rows(*[(x.get("label"), x.get("value")) for x in profile.get("extra") or [] if x.get("label")])
    if extra:
        groups.append({"title": "More", "rows": extra})
    own = [{"label": x.get("q") or "Answer", "value": fill(x.get("a"), profile, app), "alt": [], "long": True} for x in app.get("answers") or [] if x.get("a")]
    if own:
        groups.append({"title": "Answers for %s" % app.get("company"), "rows": own})
    common = [{"label": x.get("q") or "Answer", "value": fill(x.get("a"), profile, app), "alt": [], "long": True} for x in answers if x.get("a")]
    if common:
        groups.append({"title": "Common questions", "rows": common})
    texts = [{"label": x["label"], "value": fill(x["text"], profile, app), "alt": [], "long": True} for x in messages]
    if texts:
        groups.append({"title": "Messages", "rows": texts})
    for g in groups:
        for r in g["rows"]:
            r["gaps"] = len(gaps(r["value"]))
    return [g for g in groups if g["rows"]]


# ---------------------------------------------------------------- file names and CV copies
def file_stem(profile):
    p = profile.get("person") or {}
    name = p.get("file_name") or full_name(profile) or "Applicant"
    name = "".join(c if c.isalnum() or c in "-_ " else "" for c in fold(name).title())
    return re.sub(r"\s+", "_", name.strip()) or "Applicant"


def letter_name(profile, app):
    title = ((app.get("letter") or {}).get("title") or "Cover letter").split("(")[0].strip()
    title = {"message to the hiring team": "Message"}.get(title.lower(), title)
    return "%s_%s.pdf" % (file_stem(profile), re.sub(r"\W+", "_", fold(title).title()).strip("_"))


def cv_name(profile):
    return "%s_CV.pdf" % file_stem(profile)


def refresh_cv(store, app, profile):
    """Keeps a copy of the chosen CV, under a neutral name, next to the letter until the application is sent.

    A version made for this application stays in own_cv.pdf, so trying another version never loses it."""
    choice, folder = app.get("cv"), store.app_dir(app["id"])
    if app.get("status") != "wish" or not choice:
        return
    target, source = folder / cv_name(profile), folder / OWN_FILE if choice == OWN_CV else store.path("cvs", Path(choice).name)
    if choice == OWN_CV and not source.is_file() and target.is_file():
        write_bytes(source, target.read_bytes())
    if source.is_file() and not (target.is_file() and target.read_bytes() == source.read_bytes()):
        write_bytes(target, source.read_bytes())


# ---------------------------------------------------------------- letters as PDF
def contact_lines(person):
    """What stands under your name in a letter: one line, or two when one would be too long."""
    line = lambda *keys: "  |  ".join(x for x in (_bare_link(person.get(k)) if k in ("website", "linkedin", "github") else person.get(k) for k in keys) if x)
    lines = [line("phone", "email", "website", "linkedin", "github")]
    if len(lines[0]) > 105:
        lines = [line("phone", "email", "website"), line("linkedin", "github")]
    return [x for x in lines if x]


def letter_html(profile, app, text):
    """A plain A4 letter: your name and contact line, the date, then the text."""
    contact = "<br>".join(html.escape(x) for x in contact_lines(profile.get("person") or {}))
    blocks = [x.strip() for x in re.split(r"\n\s*\n", (text or "").strip()) if x.strip()]
    body = "\n".join("<p>%s</p>" % "<br>".join(html.escape(line.strip()) for line in b.split("\n")) for b in blocks)
    title = (app.get("letter") or {}).get("title") or "Cover letter"
    fonts = "".join("@font-face{font-family:Letter;font-weight:%d;src:url(data:font/woff2;base64,%s) format('woff2');unicode-range:%s}" % (
        w, base64.b64encode((paths.WEB / "fonts" / ("stix-%s-%d.woff2" % (part, w))).read_bytes()).decode(), rng)
        for w in (400, 600) for part, rng in (("latin", "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+2000-206F,U+20AC,U+2122,U+2212"),
                                              ("latin-ext", "U+0100-02BA,U+1E00-1E9F,U+20A0-20AB,U+20AD-20C0")))
    return """<!doctype html><html lang="en"><head><meta charset="utf-8"><link rel="icon" href="/icon.svg"><title>%s</title><style>%s
@page{size:A4;margin:22mm 24mm}
html{font:400 11pt/1.5 Letter,'STIX Two Text','Times New Roman',serif;color:#000}
body{margin:0}
header{border-bottom:.6pt solid #000;padding-bottom:8pt;margin-bottom:20pt}
header b{display:block;font-size:17pt;line-height:1.2;font-weight:600}
header span{font-size:9.5pt}
time{display:block;margin-bottom:16pt}
p{margin:0 0 10pt;orphans:3;widows:3}
@media screen{body{max-width:162mm;margin:22mm auto;padding:0 5mm}}
</style></head><body><header><b>%s</b><span>%s</span></header><time>%s</time>%s</body></html>""" % (
        html.escape("%s, %s" % (title, full_name(profile))), fonts, html.escape(full_name(profile)), contact, _day(now()[:10]), body)


def find_browser():
    """Edge, Chrome or Chromium: any of them can print a page to PDF without opening a window."""
    env = os.environ
    places = []
    if sys.platform.startswith("win"):
        for base in (env.get("ProgramFiles(x86)"), env.get("ProgramFiles"), env.get("LOCALAPPDATA")):
            if base:
                places += [Path(base) / "Microsoft/Edge/Application/msedge.exe", Path(base) / "Google/Chrome/Application/chrome.exe",
                           Path(base) / "BraveSoftware/Brave-Browser/Application/brave.exe"]
    elif sys.platform == "darwin":
        places += [Path("/Applications") / x for x in ("Google Chrome.app/Contents/MacOS/Google Chrome", "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                                                       "Brave Browser.app/Contents/MacOS/Brave Browser", "Chromium.app/Contents/MacOS/Chromium")]
    for p in places:
        if p.is_file():
            return str(p)
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "msedge", "chrome", "brave-browser"):
        if shutil.which(name):
            return shutil.which(name)
    return None


def print_pdf(page, timeout=45):
    """The PDF bytes of an HTML page, or StoreError when no browser can make it."""
    browser = find_browser()
    if not browser:
        raise StoreError("No Edge or Chrome found to make the PDF. Use Print instead and choose Save as PDF.")
    folder = Path(tempfile.mkdtemp(prefix="letter-"))
    try:
        source, target = folder / "letter.html", folder / "letter.pdf"
        source.write_text(page, encoding="utf-8")
        cmd = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--no-pdf-header-footer",
               "--user-data-dir=%s" % (folder / "profile"), "--print-to-pdf=%s" % target, source.as_uri()]
        if sys.platform.startswith("linux") and hasattr(os, "geteuid") and os.geteuid() == 0:
            cmd.insert(1, "--no-sandbox")
        kw = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if sys.platform.startswith("win") else {}
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
        until, size = time.time() + timeout, -1
        while time.time() < until:
            # Edge can hand the work to another process and end early, so watch the file itself.
            time.sleep(0.25)
            now_size = target.stat().st_size if target.exists() else -1
            if now_size > 800 and now_size == size:
                data = target.read_bytes()
                if data.rstrip().endswith(b"%%EOF"):
                    return data
            size = now_size
            if proc.poll() is not None and now_size < 0 and time.time() > until - timeout + 12:
                break
        raise StoreError("The browser did not make the PDF in time. Use Print instead and choose Save as PDF.")
    finally:
        try:
            proc.kill()
        except (NameError, OSError):
            pass
        for _ in range(5):
            shutil.rmtree(folder, ignore_errors=True)
            if not folder.exists():
                break
            time.sleep(0.3)


def make_letter_pdf(store, app_id, allow_gaps=False):
    app, profile = store.app(app_id), store.profile()
    text = store.letter(app_id)["text"]
    if not text.strip():
        raise StoreError("There is no letter yet.")
    left = gaps(text)
    if left and not allow_gaps:
        raise StoreError("Fill in the %s first: %s" % ("gap" if len(left) == 1 else "%d gaps" % len(left), left[0][:120]))
    name = letter_name(profile, app)
    data = print_pdf(letter_html(profile, app, text))
    try:
        write_bytes(store.app_dir(app_id) / name, data)
    except OSError:
        raise StoreError("%s is open in another program. Close it there and try again." % name)
    return name


# ---------------------------------------------------------------- calendar
def dates(store):
    """[(id, day, title, details)] of everything that has a date and is not done."""
    out = []
    for app_id in store.app_ids():
        a = store.app(app_id)
        name, more = ", ".join(x for x in (a["company"], a.get("role")) if x), "\n".join(x for x in (a.get("next"), a.get("url")) if x)
        if a["status"] == "wish":
            out += [("%s-%s" % (k, app_id), a[k], title % name, more) for k, title in (("opens", "Opens: %s"), ("due", "Send application: %s"), ("deadline", "Deadline: %s")) if a.get(k)]
        elif a["status"] in ("oa", "interview", "offer") and a.get("due"):
            out.append(("next-" + app_id, a["due"], "%s: %s" % (STATUS_NAMES[a["status"]], name), more))
    out += [("task-" + i, t["due"], t["title"], "") for i, t in store.tasks().items() if t.get("due") and not t.get("done")]
    return sorted((x for x in out if x[1] >= today()), key=lambda x: x[1])


def calendar(store):
    """Your dates as an .ics file, each as a whole day with a reminder on the morning before (RFC 5545)."""
    esc = lambda s: re.sub(r"([\\;,])", r"\\\1", s).replace("\n", "\\n")
    rows, stamp = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//internship-finder//EN", "CALSCALE:GREGORIAN", "X-WR-CALNAME:Internships"], dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for key, day, title, more in dates(store):
        after = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).strftime("%Y%m%d")
        rows += ["BEGIN:VEVENT", "UID:%s@internship-finder" % key, "DTSTAMP:" + stamp, "DTSTART;VALUE=DATE:" + day.replace("-", ""), "DTEND;VALUE=DATE:" + after, "TRANSP:TRANSPARENT", "SUMMARY:" + esc(title)]
        rows += (["DESCRIPTION:" + esc(more)] if more else []) + ["BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER:-PT15H", "DESCRIPTION:" + esc(title), "END:VALARM", "END:VEVENT"]
    return "\r\n".join(_folded(x) for x in rows + ["END:VCALENDAR"]) + "\r\n"


def _folded(line):
    """Calendar lines hold 75 bytes at most; the next one goes on after a space."""
    out, now_ = [], ""
    for ch in line:
        if len((now_ + ch).encode("utf-8")) > (75 if not out else 74):
            out.append(now_)
            now_ = ""
        now_ += ch
    return "\r\n ".join(out + [now_])


def load_messages():
    import json
    return json.loads(read_text(paths.TEMPLATES / "messages.json", "[]"))
