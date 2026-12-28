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
from .store import OWN_CV, OWN_FILE, OWN_TEXT, STATUS_NAMES, StoreError
from .util import fold, now, read_bytes, read_text, today, write_bytes, write_text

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


def fill(text, profile, app, person=None):
    """Puts your details and the application's into a template: {company}, {role}, {name}, {degree}, {from}. person is whom a message goes to."""
    from .people import called
    values = {"company": app.get("company") or "", "role": app.get("role") or "", "name": full_name(profile), "first_name": (profile.get("person") or {}).get("first_name") or "",
              "university": (profile.get("studies") or {}).get("university") or "[your university]", "degree": (profile.get("studies") or {}).get("degree") or "[your degree]", "applied": _day(app["applied"]) if app.get("applied") else "[date]",
              "from": _day(profile["available"]["from"]) if (profile.get("available") or {}).get("from") else "[start]",
              "to": _day(profile["available"]["to"]) if (profile.get("available") or {}).get("to") else "[end]",
              "person": called((person or {}).get("name")) or "[their name]", "written": _day(person["written"]) if (person or {}).get("written") else "[date]"}
    return re.sub(r"\{(%s)\}" % "|".join(values), lambda m: values[m.group(1)], text or "")


def copy_sheet(profile, app, answers, messages, letter=""):
    """[{title, kind, rows: [{label, value, alt: [...]}]}]: every value a form may ask for, ready to copy. kind is "own" for what belongs to this application, "common" or "message"."""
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
    title = "Answers for %s" if own else "For %s"
    if app.get("letter") and letter.strip() and not gaps(letter):
        own.append({"label": "%s, as text" % (app["letter"].get("title") or "Cover letter"), "value": letter.strip(), "alt": [], "long": True})
    if own:
        groups.append({"title": title % app.get("company"), "kind": "own", "rows": own})
    common = [{"label": x.get("q") or "Answer", "value": fill(x.get("a"), profile, app), "alt": [], "long": True} for x in answers if x.get("a")]
    if common:
        groups.append({"title": "Common questions", "kind": "common", "rows": common})
    texts = [{"label": x["label"], "value": fill(x["text"], profile, app), "alt": [], "long": True} for x in messages]
    if texts:
        groups.append({"title": "Messages", "kind": "message", "rows": texts})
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
        write_bytes(source, read_bytes(target))
    if source.is_file() and not (target.is_file() and read_bytes(target) == read_bytes(source)):
        write_bytes(target, read_bytes(source))


# ---------------------------------------------------------------- the paper: letters and CVs
# A letter in another language gets its date in that language too. The greeting tells which one it is.
GREETINGS = (("de", r"sehr geehrte|liebe[rs]?\b|guten tag|hallo", "Januar Februar März April Mai Juni Juli August September Oktober November Dezember", "%d. %s %s"),
             ("fr", r"madame|monsieur|bonjour|cher", "janvier février mars avril mai juin juillet août septembre octobre novembre décembre", "%d %s %s"),
             ("es", r"estimad|hola|querid", "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre", "%d de %s de %s"),
             ("it", r"gentil|egregi|spett|buongiorno", "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre", "%d %s %s"),
             ("nl", r"geachte|beste\b", "januari februari maart april mei juni juli augustus september oktober november december", "%d %s %s"),
             ("pt", r"prezad|exm[oa]|ola\b", "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro", "%d de %s de %s"),
             ("ro", r"stimat|buna ziua|draga\b", "ianuarie februarie martie aprilie mai iunie iulie august septembrie octombrie noiembrie decembrie", "%d %s %s"),
             ("pl", r"szanown|dzien dobry", "stycznia lutego marca kwietnia maja czerwca lipca sierpnia września października listopada grudnia", "%d %s %s"))


def language(text):
    """The language of a letter: "en" unless its greeting is one of another language."""
    first = fold(next((x for x in str(text or "").split("\n") if x.strip()), "")).strip()
    return next((code for code, rx, _, _ in GREETINGS if re.match(r"(?:%s)" % rx, first)), "en")


def day_in(code, iso):
    for lang, _, months, form in GREETINGS:
        if lang == code:
            y, m, d = iso.split("-")
            return form % (int(d), months.split()[int(m) - 1], y)
    return _day(iso)


def contact_lines(person, *more):
    """What stands under your name: one line, or two when one would be too long. Each line is a list of (text, link)."""
    link = {"email": "mailto:%s", "website": "%s", "linkedin": "%s", "github": "%s"}
    part = lambda k: (_bare_link(person[k]) if k in ("website", "linkedin", "github") else person[k], link[k] % person[k] if k in link else "") if person.get(k) else None
    line = lambda *keys: [x for x in (part(k) for k in keys) if x]
    width = lambda parts: sum(len(x[0]) + 5 for x in parts)
    first = [(x, "") for x in more if x]
    rows = [first + line("phone", "email", "website", "linkedin", "github")]
    if width(rows[0]) > 108:
        rows = [first + line("phone", "email", "website"), line("linkedin", "github")]
    return [r for r in rows if r]


def _contact(person, *more):
    show = lambda text, link: '<a href="%s">%s</a>' % (html.escape(link), html.escape(text)) if re.match(r"(?:https?://|mailto:)", link) else html.escape(text)
    return "<br>".join(" <i>|</i> ".join(show(*x) for x in row) for row in contact_lines(person, *more))


_fonts = []


def _sheet(title, lang, style, body):
    """One A4 document in the app's own type, complete in itself."""
    if not _fonts:
        _fonts.append("".join("@font-face{font-family:Letter;font-weight:%d;src:url(data:font/woff2;base64,%s) format('woff2');unicode-range:%s}" % (
            w, base64.b64encode((paths.WEB / "fonts" / ("stix-%s-%d.woff2" % (part, w))).read_bytes()).decode(), rng)
            for w in (400, 600) for part, rng in (("latin", "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+2000-206F,U+20AC,U+2122,U+2212"),
                                                  ("latin-ext", "U+0100-02BA,U+1E00-1E9F,U+20A0-20AB,U+20AD-20C0"))))
    return """<!doctype html><html lang="%s"><head><meta charset="utf-8"><link rel="icon" href="/icon.svg"><title>%s</title><style>%s
html{font-family:Letter,'STIX Two Text','Times New Roman',serif;color:#000;-webkit-print-color-adjust:exact}
body,h1,h2,h3,p,ul{margin:0;padding:0}
h1,h2,h3,b{font-weight:600}
a{color:inherit;text-decoration:none}
i{font-style:normal}
%s</style></head><body>%s</body></html>""" % (lang, html.escape(title), _fonts[0], style, body)


LETTER_STYLE = """@page{size:A4;margin:21mm 24mm 18mm}
html{font-size:%spt;line-height:1.48}
header{border-bottom:.7pt solid #000;padding-bottom:7pt}
h1{font-size:1.72rem;line-height:1.15;letter-spacing:-.005em}
header p{font-size:.86rem;line-height:1.5;margin-top:3pt}
header i{padding:0 .3em}
.to{display:flex;justify-content:space-between;align-items:baseline;gap:18pt;margin:20pt 0 19pt;line-height:1.4}
time{white-space:nowrap}
main p{margin-bottom:.86rem;orphans:3;widows:3;text-wrap:pretty}
main p:last-child{margin-bottom:0;break-before:avoid}
@media screen{body{max-width:162mm;margin:21mm auto;padding:0 5mm}}
"""


def letter_html(profile, app, text, size=11):
    """An A4 letter: your name and contact line, for whom it is, the date, then the text."""
    blocks = [x.strip() for x in re.split(r"\n\s*\n", (text or "").strip()) if x.strip()]
    body = "\n".join("<p>%s</p>" % "<br>".join(html.escape(line.strip()) for line in b.split("\n")) for b in blocks)
    title, lang = (app.get("letter") or {}).get("title") or "Cover letter", language(text)
    to = "<div><b>%s</b>%s</div>" % (html.escape(app.get("company") or ""), "<br>" + html.escape(app["role"]) if app.get("role") else "")
    return _sheet("%s, %s" % (title, full_name(profile)), lang, LETTER_STYLE % size, '<header><h1>%s</h1><p>%s</p></header><div class="to">%s<time>%s</time></div><main>%s</main>' % (
        html.escape(full_name(profile)), _contact(profile.get("person") or {}), to, html.escape(day_in(lang, now()[:10])), body))


# Nothing on the page is positioned: programs that read CVs get the text in the order in which it was painted.
# A CV as text: "## Section", "### Title | place | dates", "- point" and "Name: list". The app makes the page from it.
CV_STYLE = """@page{size:A4;margin:16mm 18mm 14mm}
html{font-size:%spt;line-height:1.36}
header{margin-bottom:.9rem}
h1{font-size:2.05rem;line-height:1.12;letter-spacing:-.01em}
header p{font-size:.93rem;margin-top:3pt}
header i{padding:0 .3em}
h2{font-size:1.16rem;line-height:1.2;border-bottom:.5pt solid #555;padding-bottom:2pt;margin:1.05rem 0 .5rem;break-after:avoid}
h3{font-size:1rem;display:flex;justify-content:space-between;align-items:baseline;gap:14pt;margin-top:.55rem;break-after:avoid}
h2+h3{margin-top:0}
h3 span,h3 time{font-weight:400}
h3 time{white-space:nowrap}
ul{list-style:none}
li{padding-left:1.05em;margin-top:.17rem;break-inside:avoid;text-wrap:pretty}
li::before{content:"•";display:inline-block;width:.85em;margin-left:-.85em}
p.line{margin-top:.17rem;text-wrap:pretty}
@media screen{body{max-width:174mm;margin:16mm auto;padding:0 5mm}}
"""
WHEN = re.compile(r"\d{4}|\b(?:present|today|now|heute|aktuell|current|ongoing|expected|oggi|actual\w*|presente|aujourd|heden|prezent)\b", re.I)


def _rich(text):
    """One line of a CV: bold marks and links are kept, everything else is plain text."""
    out = html.escape(re.sub(r"\s+", " ", text).strip(), quote=True)
    out = re.sub(r"\[([^\[\]]+)\]\((https?://[^\s()]+)\)", lambda m: '<a href="%s">%s</a>' % (m.group(2), m.group(1)), out)
    out = re.sub(r"(?<![\w\"/>=])((?:https?://|www\.)[^\s<>()|,;]+[^\s<>()|,;.])", lambda m: '<a href="%s">%s</a>' % (m.group(1) if m.group(1).startswith("http") else "https://" + m.group(1), re.sub(r"^https?://(?:www\.)?", "", m.group(1)).rstrip("/")), out)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out).replace("**", "")


def cv_lines(text):
    """[(kind, text)] of a CV: section, entry, point or line. The highest level of headings that is there makes the sections."""
    rows = [x.rstrip() for x in str(text or "").replace("\r\n", "\n").split("\n")]
    levels = sorted({len(m.group(1)) for m in (re.match(r"^\s{0,3}(#{1,6})\s+\S", x) for x in rows) if m})
    out = []
    for x in rows:
        head, point = re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*$", x), re.match(r"^\s*[-*•‣▪–]\s+(.+)$", x)
        if head:
            out.append(("section" if len(head.group(1)) == levels[0] else "entry", head.group(2).strip("* ")))
        elif point:
            out.append(("point", point.group(1)))
        elif re.match(r"^\s*([-*_])\1{2,}\s*$", x):
            continue
        elif x.strip():
            if out and out[-1][0] == "point" and re.match(r"^\s{2,}\S", x):
                out[-1] = ("point", out[-1][1] + " " + x.strip())  # a point that goes on in the next line
            else:
                out.append(("line", x.strip()))
    return out


def cv_html(profile, text, size=10):
    """A CV on A4 that matches the letter, made from the text of a CV."""
    person, body, points = profile.get("person") or {}, [], False
    home = ", ".join(x for x in (person.get("city"), person.get("country")) if x)
    for kind, x in cv_lines(text) + [("end", "")]:
        if points and kind != "point":
            body.append("</ul>")
            points = False
        if kind == "section":
            body.append("<h2>%s</h2>" % _rich(x))
        elif kind == "entry":
            parts = [p.strip() for p in x.split("|") if p.strip()]
            when = parts.pop() if len(parts) > 1 and WHEN.search(parts[-1]) else ""
            body.append("<h3><div>%s%s</div>%s</h3>" % (_rich(parts[0]) if parts else "", "<span>, %s</span>" % _rich(", ".join(parts[1:])) if len(parts) > 1 else "", "<time>%s</time>" % _rich(when) if when else ""))
        elif kind == "point":
            body.append(("" if points else "<ul>") + "<li>%s</li>" % _rich(x))
            points = True
        elif kind == "line":
            m = re.match(r"^\**([^:*]{2,40}?)\**\s*:\**\s+(.+)$", x)
            body.append('<p class="line">%s</p>' % ("<b>%s:</b> %s" % (_rich(m.group(1)), _rich(m.group(2))) if m else _rich(x)))
    return _sheet("CV, %s" % full_name(profile), "en", CV_STYLE % size, "<header><h1>%s</h1><p>%s</p></header>%s" % (html.escape(full_name(profile)), _contact(person, home), "\n".join(body)))


def pages(data):
    """How many pages a PDF has that a browser printed."""
    return len(re.findall(rb"/Type\s*/Page\b(?!s)", data)) or 1


def fit_on_one_page(make, sizes):
    """Prints with the first size that needs one page. When none does, the first size stays: two full pages read better than one with tiny letters."""
    first = None
    for size in sizes:
        data = print_pdf(make(size))
        first = first or data
        if pages(data) < 2:
            return data
    return first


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


def letter_pdf(store, app, profile=None):
    """What there is to say about the PDF of a letter: "" (no letter to print), "gaps", "missing", "old" or "ready"."""
    title = ((app.get("letter") or {}).get("title") or "").lower()
    text = store.letter(app["id"])["text"] if app.get("letter") and not title.startswith("message") else ""
    if not text.strip():
        return ""
    folder = store.app_dir(app["id"])
    pdf, state = folder / letter_name(profile or store.profile(), app), "missing"
    try:
        state = "ready" if pdf.stat().st_mtime >= (folder / "letter.md").stat().st_mtime else "old"
    except OSError:
        pass
    return "gaps" if state != "ready" and gaps(text) else state


def make_cv_pdf(store, app_id, text):
    """The CV of one application, from its text. The text is kept next to it, so that you can change a line."""
    if len(cv_lines(text)) < 4:
        raise StoreError("There is no CV in this text.")
    app, profile, folder = store.app(app_id), store.profile(), store.app_dir(app_id)
    data = fit_on_one_page(lambda size: cv_html(profile, text, size), (10, 9.6, 9.2, 8.8))
    with store.lock:
        for name in (OWN_FILE, OWN_TEXT):
            if (folder / name).is_file() and (name == OWN_FILE or read_text(folder / name) != text):
                store.keep_file(app_id, name)
        write_text(folder / OWN_TEXT, text)
        write_bytes(folder / OWN_FILE, data)
        app = store.update_app(app_id, {"cv": OWN_CV}) if app.get("cv") != OWN_CV else app
    refresh_cv(store, app, profile)
    return pages(data)


def make_letter_pdf(store, app_id, allow_gaps=False):
    app, profile = store.app(app_id), store.profile()
    text = store.letter(app_id)["text"]
    if not text.strip():
        raise StoreError("There is no letter yet.")
    left = gaps(text)
    if left and not allow_gaps:
        raise StoreError("Fill in the %s first: %s" % ("gap" if len(left) == 1 else "%d gaps" % len(left), left[0][:120]))
    name = letter_name(profile, app)
    data = fit_on_one_page(lambda size: letter_html(profile, app, text, size), (11, 10.5, 10))
    try:
        write_bytes(store.app_dir(app_id) / name, data)
    except OSError:
        raise StoreError("%s is open in another program. Close it there and try again." % name)
    return name


# ---------------------------------------------------------------- calendar
def dates(store):
    """[(id, day, title, details)] of everything that has a date and is not done."""
    from . import people
    out = []
    for app_id in store.app_ids():
        a = store.app(app_id)
        name, more = ", ".join(x for x in (a["company"], a.get("role")) if x), "\n".join(x for x in (a.get("next"), a.get("url")) if x)
        if a["status"] == "wish":
            out += [("%s-%s" % (k, app_id), a[k], title % name, more) for k, title in (("opens", "Opens: %s"), ("due", "Send application: %s"), ("deadline", "Deadline: %s")) if a.get(k)]
        elif a["status"] in ("oa", "interview", "offer") and a.get("due"):
            out.append(("next-" + app_id, a["due"], "%s: %s" % (STATUS_NAMES[a["status"]], name), more))
    out += [("task-" + i, t["due"], t["title"], "") for i, t in store.tasks().items() if t.get("due") and not t.get("done")]
    out += [("person-" + i, p["next"], "Write to %s, %s" % (p["name"], p.get("company") or "")) + (p.get("link") or p.get("email") or "",) for i, p in people.load(store).items() if p.get("next") and p.get("state") != "done"]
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
