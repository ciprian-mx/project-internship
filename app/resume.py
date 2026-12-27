"""Reads a CV on this computer and suggests the details of a profile from it. Nothing is sent anywhere.

lines() understands PDF, Word, OpenDocument and plain text. details() finds names, addresses, studies,
languages and skills by their form and by the headings around them. It only ever suggests: whatever is
not clear stays empty, and you check the rest on the page.
"""
import datetime as dt
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter

from . import fields, fit, net, pdf, places, score
from .util import fold

Unreadable = pdf.Unreadable
MOST = 40 * 1024 * 1024
TYPES = (".pdf", ".docx", ".odt", ".txt", ".md", ".tex")


# ---------------------------------------------------------------- from a file to lines
def _xml(box, name):
    if box.getinfo(name).file_size > MOST:
        raise Unreadable("This file is too large.")
    data = box.read(name)
    if b"<!DOCTYPE" in data[:3000] or b"<!ENTITY" in data[:3000]:
        raise Unreadable("This file could not be read. Save it as PDF.")
    return ET.fromstring(data)


def _word(box):
    w, out, links = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}", [], []
    names = box.namelist()

    def paragraphs(node):
        for x in node:
            if x.tag.endswith("}Fallback"):  # the same text box once more, for old programs
                continue
            if x.tag == w + "p":
                text, size = [], 0
                stack = list(x)[::-1]
                while stack:
                    y = stack.pop()
                    if y.tag == w + "t":
                        text.append(y.text or "")
                    elif y.tag == w + "tab":
                        text.append("\t")
                    elif y.tag in (w + "br", w + "cr"):
                        text.append("\n")
                    elif y.tag == w + "sz":
                        size = max(size, int(float(y.get(w + "val") or 0)) / 2)
                    elif y.tag.endswith("}txbxContent"):
                        paragraphs(y)
                    elif not y.tag.endswith(("}Fallback", "}instrText", "}pPr")):
                        stack += list(y)[::-1]
                out.extend((" ".join(t.split(" ")).strip(), size) for t in "".join(text).split("\n") if t.strip())
            else:
                paragraphs(x)

    for part in sorted(n for n in names if re.match(r"word/header\d*\.xml$", n)) + ["word/document.xml"]:
        paragraphs(_xml(box, part))
    for part in (n for n in names if re.match(r"word/_rels/(document|header\d*)\.xml\.rels$", n)):
        links += [x.get("Target") or "" for x in _xml(box, part) if (x.get("Type") or "").endswith("/hyperlink")]
    return out, links


def _open_document(box):
    text, out, links = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}", [], []

    def words(node):
        yield node.text or ""
        for x in node:
            if x.tag == text + "a":
                links.append(x.get("{http://www.w3.org/1999/xlink}href") or "")
            yield "\t" if x.tag == text + "tab" else "\n" if x.tag == text + "line-break" else " " if x.tag == text + "s" else "".join(words(x))
            yield x.tail or ""

    for x in _xml(box, "content.xml").iter():
        if x.tag in (text + "p", text + "h"):
            out += [(t.strip(), 0) for t in "".join(words(x)).split("\n") if t.strip()]
    return out, links


def _tex(source):
    """The words of a LaTeX file, without its commands."""
    s = re.sub(r"(?<!\\)%.*", "", source.split(r"\begin{document}")[-1].split(r"\end{document}")[0])
    links = re.findall(r"\\href\{([^}]*)\}", s) + re.findall(r"\\url\{([^}]*)\}", s)
    s = re.sub(r"\\href\{[^}]*\}", "", s)
    s = re.sub(r"\\(begin|end)\{[^}]*\}(\[[^\]]*\]|\{[^}]*\})*|\\(vspace|hspace|setlength|usepackage|includegraphics|input)\*?(\[[^\]]*\])?(\{[^}]*\})+", "\n", s)
    s = re.sub(r"\\item\b|\\\\(\[[^\]]*\])?|\\(section|subsection)\*?|\\par\b", "\n", s).replace(r"\hfill", "\t").replace("~", " ").replace("--", "\u2013")
    s = re.sub(r"\\([&%$#_{}])", r"\1", s)
    s = re.sub(r"\\[a-zA-Z@]+\*?(\[[^\]]*\])?", " ", s)
    return [(x.strip(), 0) for x in re.sub(r"[{}$]", "", s).split("\n") if x.strip()], links


def lines(name, data):
    """{"lines": [(text, size of the letters or 0)], "links": [...]} of a CV. Raises Unreadable with a sentence that says what to do."""
    ending = "." + (name or "").lower().rsplit(".", 1)[-1]
    if b"%PDF" in data[:2048]:
        try:
            d = pdf.read(data)
        except Unreadable:
            raise
        except Exception:
            raise Unreadable("This PDF could not be read. Paste the text of your CV instead.")
        letters = "".join(t for t, _ in d["lines"])
        if len(re.findall(r"[^\W\d_]", letters)) < 80 or not net.readable(letters):
            raise Unreadable("This PDF holds a picture of your CV, not its text. Upload the Word file or paste the text.")
        return d
    if data[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as box:
                names = box.namelist()
                found, links = _word(box) if "word/document.xml" in names else _open_document(box) if "content.xml" in names else ([], [])
        except Unreadable:
            raise
        except Exception:
            raise Unreadable("This file could not be read. Save it as PDF.")
    elif ending in (".doc", ".rtf", ".pages") or data[:4] == b"\xd0\xcf\x11\xe0" or data[:5] == b"{\\rtf":
        raise Unreadable("The app does not read this kind of file. Save it as PDF or Word (.docx).")
    else:
        text = data.decode("utf-16", "replace") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else net.decode(data) if not _is_utf8(data) else data.decode("utf-8-sig", "replace")
        if not net.readable(text):
            raise Unreadable("The app does not read this kind of file. Use PDF, Word or plain text.")
        found, links = _tex(text) if ending == ".tex" else ([(re.sub(r"^#+\s*|\*\*", "", x).strip(), 0) for x in text.split("\n") if x.strip()], re.findall(r"\]\((https?://[^)\s]+)\)", text))
    if sum(len(t) for t, _ in found) < 40:
        raise Unreadable("There is almost no text in this file.")
    return {"lines": found, "links": links}


def _is_utf8(data):
    try:
        data.decode("utf-8-sig")
        return True
    except UnicodeDecodeError:
        return False


def text_of(name, data):
    return "\n".join(t for t, _ in lines(name, data)["lines"])


# ---------------------------------------------------------------- the headings of a CV, in several languages
SECTIONS = {
    "education": r"(education|studies|academic (background|training|qualifications?|history)|qualifications|ausbildung|bildung(sweg)?|studium|akademische ausbildung|formations?|parcours academique|etudes|educacion|formacion|"
                 r"formacion academica|estudios|istruzione|formazione|educatie|studii|formare|educacao|formacao|opleiding(en)?|utbildning|uddannelse|utdanning|koulutus|wyksztalcenie|edukacja|vzdelani|vzdelanie|tanulmanyok|egitim|obrazovanje)",
    "experience": r"((work|professional|relevant|practical|industry|research|teaching|internship)? ?(experience|employment)( history)?|work history|employment history|career|internships?|berufserfahrung|praxiserfahrung|praktische erfahrung(en)?|praktika|"
                  r"experiences? professionnelles?|experiences|experiencia( (laboral|profesional))?|esperienz[ae]( (professional[ei]|lavorativ[ae]))?|experienta( profesionala)?|experiencia profissional|werkervaring|arbetslivserfarenhet|doswiadczenie( zawodowe)?)",
    "projects": r"((personal|selected|academic|side|key|own|student|university) )?(projects?|projekte|projets|proyectos|progetti|proiecte|projetos|projecten|projekty)",
    "skills": r"((technical|key|core|digital|computer|it|professional|hard|soft|relevant|other|programming) )*(skills|competenc(es?|ies)|tools|technologies|software|expertise|stack|abilities|proficiencies)( summary)?|(it )?kenntnisse|fahigkeiten|"
              r"edv( kenntnisse)?|competences( (techniques|cles|informatiques))?|habilidades|competencias( (digitales|tecnicas))?|aptitudes|conocimientos|competenze( (digitali|tecniche|informatiche))?|abilita|aptitudini|competente( (digitale|tehnice))?|vaardigheden|"
              r"kompetenser|umiejetnosci|programming languages|languages and technologies",
    "languages": r"(foreign |spoken |human )?languages?( skills| proficiency)?|sprachen|sprachkenntnisse|langues( etrangeres)?|idiomas|lingue( straniere)?|limbi( straine)?|linguas|talen|talenkennis|sprak|sprog|jezyki( obce)?|jazyky|nyelvek|diller",
    "other": r"(interests?|hobb(y|ies)|activities|extracurriculars?|volunteer(ing)?( (experience|work))?|awards?|hono(u)?rs?|scholarships?|certificat(es?|ions?)|licen[sc]es|courses?|coursework|relevant coursework|publications?|references?|summary|"
             r"(personal |professional )?(profile|statement|summary)|about( me)?|objective|achievements?|leadership|contact( (details|information))?|personal (details|information|data)|personliche daten|kontakt|interessen|ehrenamt|centres d.interet|loisirs|"
             r"benevolat|contacto|datos personales|intereses|voluntariado|interessi|volontariato|contatti|interese|voluntariat|premii|premios|premi|auszeichnungen|zertifikate|additional information|positions of responsibility|societies|competitions)",
}
_HEAD = {k: re.compile(r"^(?:%s)$" % rx) for k, rx in SECTIONS.items()}
BULLET = re.compile(r"^[\s\u2022\u25cf\u25aa\u25e6\u2023\u2219\u00b7\u2013\u2014*>\-\uf0b7o]*(?<!\w)(?=\S)")


def _heading(line):
    """The section that a line opens, or ""."""
    text = re.sub(r"[^a-z ]+", " ", fold(line).replace("&", " and ").replace("/", " and ")).strip()
    # "S K I L L S", a heading whose letters are spaced out
    text = text.replace(" ", "") if re.match(r"^(\w ){3,}\w$", text) else re.sub(r"\s+", " ", text)
    if not text or len(text) > 46 or line.rstrip().endswith((".", ",")):
        return ""
    for key, rx in _HEAD.items():
        if rx.match(text):
            return key
    first = re.split(r" (?:and|und|et|y|e|si|en|och|i) ", text)[0]
    return next((k for k, rx in _HEAD.items() if first != text and rx.match(first)), "")


def sections(found):
    """{section: [lines]}; "" holds what stands before the first heading. "Languages: English, French" counts as a section of its own."""
    out, now = {"": []}, ""
    sizes = sorted(s for _, s in found if s)
    large = 1.5 * sizes[len(sizes) // 2] if sizes else 0
    for line, size in found:
        head = _heading(line)
        if large and size > large and not head:  # your name, after the column at the side
            now = ""
        m = re.match(r"^\W*([^:\t]{3,40})\s*[:\t]\s*(\S.*)$", line)
        inline = _heading(m.group(1)) if m and not head else ""
        if head:
            now = head
            out.setdefault(now, [])
        elif inline == "languages" and not any(rx.search(fold(m.group(2))) for rx in _TONGUES.values()):
            out.setdefault("skills", []).append(line)  # programming languages
        elif inline in ("languages", "skills") and inline != now:
            out.setdefault(inline, []).append(m.group(2))
        else:
            out.setdefault(now, []).append(line)
    return out


# ---------------------------------------------------------------- dates
MONTH_WORDS = dict(fit.MONTHS, **{w: i for i, names in enumerate(["enero ene ianuarie ian janeiro januari styczen", "febrero februarie fevereiro februari luty", "marzo martie marco mart maart marzec", "abril abr aprilie apr kwiecien",
                                                                 "mayo mai maio maj mei", "junio iunie iun junho juni czerwiec", "julio iulie iul julho juli lipiec", "agosto august ago augustus sierpien",
                                                                 "septiembre septembrie setembro wrzesien", "octubre octombrie outubro pazdziernik", "noviembre noiembrie novembro listopad", "diciembre decembrie dezembro grudzien dic"], 1) for w in names.split()})
_MONTH = r"(?:%s)" % "|".join(sorted(MONTH_WORDS, key=len, reverse=True))



def _point_rx(side):
    """A month and a year, or a year alone, in the ways people write them."""
    return (r"(?:(?P<#0>MONTH)\.?,? ?(?:de )?(?P<#1>(?:19|20)\d\d|['\u2019]\d\d)|(?P<#2>0?[1-9]|1[0-2])\s?[/.]\s?(?P<#3>(?:19|20)\d\d)|(?P<#4>(?:19|20)\d\d)-(?P<#5>0[1-9]|1[0-2])(?!\d)|(?P<#6>(?:19|20)\d\d))"
            .replace("#", side).replace("MONTH", _MONTH))


NOW = r"present|today|now|current(?:ly)?|ongoing|heute|aktuell|laufend|aujourd'?hui|en cours|actualidad|actual(?:mente)?|presente|prezent|oggi|in corso|heden|nu\b|obecnie|dnes"
_SPAN = re.compile(r"(?<![\w/])" + _point_rx("a") + r"\s*(?:-|\u2013|\u2014|\bto\b|\buntil\b|\bbis\b|\ba\b|\bal\b|\bau\b|\bpana la\b|\btill\b|\btot\b|>)+\s*(?:\(?(?:expected|est\.?|exp\.?|anticipated|voraussichtlich|prevu|previsto|estimat)\)?:? ?)*"
                   r"(?:" + _point_rx("b") + r"|(?P<now>" + NOW + r"))", re.I)
ONLY_DATE = re.compile(r"^(?:\w{3,10}\.? )?(?:\d{1,2}[./-])?(?:19|20)\d{2}$")
FINISH = re.compile(r"(expected|anticipated|estimated|graduat\w*|class of|voraussichtlich\w*|abschluss|diplome? prevu|previst[oa]|absolvire|degree expected|completion|finishing)[^\d]{0,40}?" + _point_rx("a"), re.I)


def _point(m, side):
    """(year, month or 0) of one end of a span."""
    g = m.groupdict()
    if g.get(side + "0"):
        y = g[side + "1"]
        return (int(y) if len(y) == 4 else 2000 + int(y[-2:]), MONTH_WORDS[g[side + "0"].lower()])
    if g.get(side + "3"):
        return int(g[side + "3"]), int(g[side + "2"])
    if g.get(side + "4"):
        return int(g[side + "4"]), int(g[side + "5"])
    return (int(g[side + "6"]), 0) if g.get(side + "6") else (0, 0)


def spans(line):
    """[(start, end, still going on)] of the periods in a line; both ends are (year, month or 0)."""
    text = fold(line).replace("\t", " ")
    return [(_point(m, "a"), (9999, 0) if m.group("now") else _point(m, "b"), bool(m.group("now"))) for m in _SPAN.finditer(text)]


# ---------------------------------------------------------------- studies
SCHOOL = re.compile(r"(?i:universi[td]|\buniv\b|hochschule|politehnic|polit[eé]cnic|polytechni|\bcollege\b|institut|\b[eé]cole\b|\b(business|law|medical|management) school\b|\bschool of\b|academy|akademi|academia|"
                    r"egyetem|uniwersytet|univerzit|sapienza|hogeschool|yliopisto|[üu]niversite|sveu[cč]ili)|\bETH\b|\bEPFL\b|\bTU\b|\bMIT\b|\bKTH\b|\bUCL\b|\bLSE\b|\bUC [A-Z]|\bHEC\b|\bESADE\b|\bINSEAD\b")
FACULTY = re.compile(r"((?:faculty|department|school) of [^,|\t()]+|facultatea (?:de )?[^,|\t()]+|facult[aeé]d? d[ei][^,|\t()]+|fakult[aä]t (?:f[uü]r )?[^,|\t()]+|facolt[aà] di [^,|\t()]+)", re.I)
HIGH_SCHOOL = re.compile(r"high school|secondary|gymnasi|lyc[eé]e|liceu|liceo|colegiul|instituto de educaci|bachillerato|\babitur\b|baccalaur[eé]a|a[- ]levels?|matura|\bgcse|sixth form|highschool|grammar school|\bIB diploma|international baccalaureate", re.I)
DEGREE = re.compile(r"\b(bachelor|master|ph\.?d|doctor|b\.?\s?sc|m\.?\s?sc|b\.?\s?eng|m\.?\s?eng|b\.?a\.?(?=\s|,|$)|m\.?a\.?(?=\s|,|$)|bba|mba|ll\.?b|ll\.?m|b\.?tech|m\.?tech|licen[cțt]|licenciatura|licenta|grado en|grado|laurea|magistrale|triennale|diplom|dipl\.|staatsexamen|ing[eé]nieur|"
                    r"undergraduate|degree in|major in|double major|joint honou?rs|beng|bsc|msc|meng|mst|foundation degree|inginer|magister|master[ae]t|studium)", re.I)
GRADE = re.compile(r"(?:\bgpa\b|\bcgpa\b|\bgrade\b|\baverage\b|\bnote\b|durchschnitt|notenschnitt|\bmoyenne\b|\bmedia\b|\bmedie\b|\bnota\b|\bmark\b|overall)[^\d\n]{0,18}(\d{1,3}(?:[.,]\d{1,2})?\s*(?:/\s*\d{1,3}(?:[.,]\d{1,2})?|%| out of \d{1,3}(?:\.\d)?)?)", re.I)
HONOURS = re.compile(r"\b(first[- ]class(?: honou?rs)?|upper second|2:1|summa cum laude|magna cum laude|cum laude|with distinction)\b", re.I)


def level_of(text):
    low = fold(text)
    if fit.PHD.search(low):
        return "phd"
    if fit.MASTER.search(low) or re.search(r"\bm\.?\s?(sc|eng|a|tech|phil|st)\b\.?|\bmba\b|\bll\.?m\b|magistral|masterat", low):
        return "master"
    return "bachelor"


def _clean(text):
    text = re.sub(r"\s*\t.*$", "", BULLET.sub("", text))
    text = _SPAN.sub("", text) if spans(text) else text
    text = FINISH.sub("", text) if FINISH.search(fold(text)) else text
    text = re.sub(r"\(\s*\)", "", text)
    return re.sub(r"\s+", " ", text).strip(" ,;:|\u2013\u2014-\u00b7\u2022")


def study(edu):
    """The studies that count now: the latest entry of the education section that is no school."""
    rows, out = [x for x in edu if x.strip()], {}
    best = None
    for i, line in enumerate(rows):
        near = " ".join(rows[max(0, i - 1):i + 2])
        for start, end, going in spans(line):
            if HIGH_SCHOOL.search(line) or (HIGH_SCHOOL.search(near) and not (SCHOOL.search(line) or DEGREE.search(line))):
                continue
            key = (end, start)
            if best is None or key > best[0]:
                best = (key, i, start, end, going)
    schools = [i for i, x in enumerate(rows) if SCHOOL.search(x) and not HIGH_SCHOOL.search(x)]
    degrees = [i for i, x in enumerate(rows) if DEGREE.search(x) and not HIGH_SCHOOL.search(x) and not GRADE.match(x)]
    at = best[1] if best else (degrees or schools or [0])[0]
    close = lambda found: min(found, key=lambda i: (abs(i - at), i)) if found else None
    s, d = close(schools), close(degrees)
    parts = lambda i: [x.strip() for x in re.split(r"\t|\s[|\u2013\u2014\u00b7\u2022]\s|\s-\s", rows[i]) if x.strip()]
    if s is not None and abs(s - at) <= 4:
        piece = next((x for x in parts(s) if SCHOOL.search(x)), rows[s])
        piece = _clean(piece)
        inside = [x.strip() for x in piece.split(",")]
        keep = next((n for n, x in enumerate(inside) if SCHOOL.search(x)), 0)
        name = ", ".join(inside[:keep + 1]) if keep and not DEGREE.search(inside[0]) else inside[keep]
        out["university"] = name[:120]
        rest = ", ".join(inside[keep + 1:]) or next((x for x in parts(s) if x != piece and places.country_of(x)), "")
        country = places.country_of(rest) or places.country_of(rows[s]) or (places.country_of(rows[s + 1]) if s + 1 < len(rows) and len(rows[s + 1]) < 60 else "")
        if country:
            out["country"] = places.label(country)
    if d is not None and abs(d - at) <= 4:
        piece = _clean(next((x for x in parts(d) if DEGREE.search(x)), rows[d]))
        halves = [x.strip() for x in piece.split(",") if not ONLY_DATE.match(x.strip())]
        piece = ", ".join(halves) or piece
        if len(halves) > 1 and any(SCHOOL.search(x) for x in halves):
            piece = ", ".join(x for x in halves if not SCHOOL.search(x) and not places.country_of(x)) or piece
        faculty = FACULTY.search(piece) or FACULTY.search(rows[s] if s is not None else "")
        if faculty and not (s is not None and faculty.group().strip() in out.get("university", "")):
            out["faculty"] = _clean(faculty.group())[:120]
            piece = FACULTY.sub("", piece) if len(FACULTY.sub("", piece).split()) > 1 else piece
        piece = re.sub(r"\s*,(\s*,)+", ",", GRADE.sub("", piece)).strip(" ,;:|()-\u2013")
        out["degree"], out["level"] = piece[:140], level_of(rows[d])
    window = rows[max(0, min(x for x in (at, s, d) if x is not None) - 1):max(x for x in (at, s, d) if x is not None) + 5]
    if best:
        _, _, start, end, going = best
        if start[0]:
            out["start"] = "%d-%02d" % (start[0], start[1] or 9)
        if end[0] < 9999:
            out["graduation"] = "%d-%02d" % (end[0], end[1] or 7)
    for x in window:
        m = FINISH.search(fold(x))
        if m and _point(m, "a")[0]:
            y, month = _point(m, "a")
            out["graduation"] = "%d-%02d" % (y, month or 7)
            break
    for x in window:
        m = GRADE.search(x) or HONOURS.search(x)
        if m:
            out["grade"] = re.sub(r"\s*/\s*", "/", m.group(1)).strip()
            break
    return out


def year_of_study(start, graduation, date=None):
    """(year you are in, years in total)."""
    d = date or dt.date.today()
    month = lambda x: int(x[:4]) * 12 + int(x[5:7])
    try:
        total = max(1, min(8, round((month(graduation) - month(start) + 2) / 12))) if graduation else None
        now = max(1, (d.year * 12 + d.month - month(start)) // 12 + 1)
    except (ValueError, TypeError):
        return None, None
    return min(now, total or 8), total


# ---------------------------------------------------------------- the person
EMAIL = re.compile(r"[A-Za-z0-9][\w.+-]*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
PHONE = re.compile(r"(?<![\w/.-])(?:\+|00)\d{1,3}(?:[\s().\-/]*\d){6,13}(?!\d)|(?<![\w/.-])\(?0\d{1,4}\)?(?:[\s.\-/]*\d){6,10}(?!\d)|(?<![\w/.-])\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{3,4}(?!\d)")
SITE = re.compile(r"(?<![\w@/.])(?:https?://)?(?:www\.)?((?:[a-z0-9-]+\.)+(?:com|org|net|io|dev|me|ai|eu|co|app|tech|page|site|xyz|info|de|fr|es|it|ro|nl|be|ch|at|pl|pt|se|dk|no|fi|cz|hu|uk|ca|us)(?:/[\w./~%-]*)?)", re.I)
NOT_MINE = re.compile(r"linkedin|github\.com|mailto|@|google|doi\.org|arxiv|youtube|play\.|apple\.com|overleaf|goo\.gl|maps|facebook|twitter|x\.com|instagram|certificat|credential|coursera|udemy|\.edu|univ|kaggle|leetcode|npmjs|pypi|medium\.com/|medal", re.I)
PARTICLES = {"de", "da", "di", "del", "della", "van", "von", "der", "den", "la", "le", "dos", "das", "bin", "al", "el", "ter", "ten", "zu", "af"}
NOT_A_NAME = re.compile(r"curriculum|vitae|resume|r[eé]sum[eé]|lebenslauf|\bcv\b|student|engineer|developer|university|street|road|phone|email|address|profile|analyst|manager|designer|intern\b|scientist|software|computer|marketing|business|page \d|europass", re.I)


def _is_name(text):
    words = text.split()
    return 2 <= len(words) <= 5 and len(text) <= 48 and not NOT_A_NAME.search(text) and not re.search(r"[\d@/\\:,;|()&+\u2022]", text) \
        and all(re.match(r"^[^\W\d_]+(?:[-'\u2019.][^\W\d_]*)*$", w) for w in words) and all(w[0].isupper() or w.lower() in PARTICLES for w in words) and not places.country_of(text)


def _cased(text):
    """NORA-LIN SAMPLE -> Nora-Lin Sample, but McDonald stays as it is."""
    return re.sub(r"[^\W\d_]{3,}", lambda m: m.group()[0] + m.group()[1:].lower() if m.group().isupper() else m.group(), text)


def _order(words, hints):
    """The first name comes last in some countries. An address such as nora-lin.sample@ shows which part is which."""
    for hint in hints:
        letters = re.sub(r"[^a-z]", "", fold(hint))
        a, b = (letters.find(fold(w).split("-")[0]) for w in (words[0], words[-1]))
        if a >= 0 and b >= 0 and a != b:
            return a < b
    return True


def name_of(found, email="", hints=()):
    """(first name, last name): the largest line that looks like a name, otherwise the first one."""
    first_page = found[:60]
    big = max((s for _, s in first_page), default=0)
    pieces = [(re.split(r"\t|\s[|\u2013\u2014\u2022\u00b7]\s|,", t)[0].strip(), s, n) for n, (t, s) in enumerate(first_page)]
    pieces = [(re.sub(r"^(name|nume|nom|nombre|nome)\s*:?\s+|\s+(ph\.?d|msc|bsc|mba)\.?$", "", t, flags=re.I), s, n) for t, s, n in pieces]
    if re.match(r"^(\S ){3,}\S$", pieces[0][0] if pieces else ""):
        pieces[0] = (re.sub(r"(\S) (?=\S)", r"\1", pieces[0][0].replace("   ", " \x00 ").replace("  ", " \x00 ")).replace("\x00", " "), pieces[0][1], 0)
    # a first and a last name on two lines, both set large
    for a, b in zip(pieces, pieces[1:]):
        if big and a[1] == b[1] >= 0.85 * big and a[1] > 13 and not _is_name(a[0]) and _is_name("%s %s" % (a[0], b[0])):
            pieces.insert(0, ("%s %s" % (a[0], b[0]), a[1], a[2]))
            break
    good = [(t, s, n) for t, s, n in pieces if _is_name(t)]
    if not good:
        return "", ""
    box = re.split(r"[^a-z]+", fold(email.split("@")[0])) if email else []
    in_email = lambda t: sum(1 for w in fold(t).replace("-", " ").split() if len(w) > 2 and any(w in b or (len(b) > 3 and b in w) for b in box))
    text = _cased(max(good, key=lambda g: (min(in_email(g[0]), 1) if g[2] < 12 or g[1] >= 0.85 * big else 0, g[1] >= 0.85 * big if big else False, -g[2]))[0])
    words = text.split()
    if not _order(words, list(hints) + [email.split("@")[0]]):
        return " ".join(words[1:]), words[0]
    cut = next((i for i, w in enumerate(words) if i and w.lower() in PARTICLES), len(words) - 1)
    return " ".join(words[:cut]), " ".join(words[cut:])


def person(found, links):
    """Name and addresses, from the lines and from the links behind them."""
    text = "\n".join(t for t, _ in found)
    out, everything = {}, text + "\n" + "\n".join(links)
    mails = [m.group() for m in EMAIL.finditer("\n".join(x.replace("mailto:", "") for x in links if "mailto:" in x) + "\n" + text)]
    if mails:
        out["email"] = Counter(m.strip(".") for m in mails[:3]).most_common(1)[0][0]
    head = "\n".join(t for t, _ in found[:25])
    for block in (head, text):
        good = [m.group().strip() for m in PHONE.finditer(block) if not re.match(r"^\d{4}\s?[-/.]\s?\d{4}", m.group()) and not spans(m.group())]
        if good:
            out["phone"] = re.sub(r"^00", "+", re.sub(r"\s+", " ", good[0]))
            break
    m = re.search(r"linkedin\.com/(?:in|pub)/([\w%.\-]+)", everything, re.I)
    if m:
        out["linkedin"] = "https://www.linkedin.com/in/%s" % m.group(1).strip(".-/")
    m = re.search(r"github\.com/([A-Za-z0-9][A-Za-z0-9-]*)(?![\w-])", everything, re.I)
    if m:
        out["github"] = "https://github.com/%s" % m.group(1)
    own = [x for x in links if re.match(r"^https?://", x) and not NOT_MINE.search(x)] or [m.group(1) for m in SITE.finditer(EMAIL.sub(" ", head)) if not NOT_MINE.search(m.group(1))]
    own = [x for x in own if len(re.sub(r"^https?://", "", x).strip("/").split("/")) <= 2]
    if own:
        out["website"] = own[0] if own[0].startswith("http") else "https://" + own[0]
    first, last = name_of(found, out.get("email") or "", [out["linkedin"].rsplit("/", 1)[-1]] if out.get("linkedin") else [])
    if first:
        out["first_name"], out["last_name"] = first, last
    for line, _ in found[:14]:  # "Valencia, Spain" among the lines at the top
        for piece in re.split(r"\t|\s[|\u2013\u2014\u2022\u00b7]\s|\s{2,}|;", EMAIL.sub(" ", PHONE.sub(" ", line))):
            piece = re.sub(r"^(address|location|based in|adresse?|direcci[oó]n|indirizzo|adresa|lives in)\s*:?\s*", "", piece.strip(" ,|"), flags=re.I)
            country = places.country_of(piece) if "," in piece and len(piece) < 90 and not DEGREE.search(piece) and not SCHOOL.search(piece) else ""
            if country:
                parts = [re.sub(r"\b[A-Z]{0,2}-?\d[\d\s-]*\b", "", x).strip() for x in piece.split(",")]
                city = next((x for x in reversed(parts[:-1]) if x and not re.search(r"\d|street|str\.|\bstr\b|avenue|road|calle|via\b|rue\b", x, re.I)), "")
                out["city"], out["country"] = city[:60], places.label(country)
                return out
    return out


# ---------------------------------------------------------------- languages and skills
_TONGUES = {k: re.compile(r"\b(?:%s)\b" % rx) for k, rx in dict(fit.LANGUAGES, **{
    "German": r"german|deutsch|allemand|aleman|tedesco|germana|duits|tyska|niemiecki", "French": r"french|francais|franzosisch|frances|francese|franceza|frans|franska|francuski", "Italian": r"italian|italienisch|italien|italiano|italiana|italiaans",
    "Spanish": r"spanish|espanol|castellano|spanisch|espagnol|spagnolo|spaniola|spaans|spanska|hiszpanski", "English": r"english|englisch|anglais|ingles|inglese|engleza|engels|engelska|angielski", "Portuguese": r"portuguese|portugues|portugiesisch|portugais|portoghese|portugheza",
    "Romanian": r"romanian|romana|rumanisch|roumain|rumano|rumeno", "Dutch": r"dutch|nederlands|niederlandisch|neerlandais|holandes|olandese", "Polish": r"polish|polnisch|polonais|polaco|polacco|polski", "Hungarian": r"hungarian|ungarisch|hongrois|hungaro|ungherese|maghiara|magyar",
    "Russian": r"russian|russisch|russe|ruso|russo|rusa", "Mandarin": r"mandarin|chinese|chinesisch|chinois|chino|cinese|chineza", "Arabic": r"arabic|arabisch|arabe|arabo|araba", "Turkish": r"turkish|turkisch|turc|turco|turca|turkce",
    "Persian": r"persian|farsi", "Urdu": r"urdu", "Bengali": r"bengali|bangla", "Tamil": r"tamil", "Punjabi": r"punjabi", "Indonesian": r"indonesian|bahasa indonesia", "Malay": r"malay", "Albanian": r"albanian|shqip", "Macedonian": r"macedonian", "Irish": r"irish|gaeilge",
    "Basque": r"basque|euskera", "Galician": r"galician|gallego", "Luxembourgish": r"luxembourgish", "Maltese": r"maltese", "Georgian": r"georgian", "Armenian": r"armenian", "Swahili": r"swahili", "Latin": r"latin(?! america)"}).items()}
GOOD = r"native|mother tongue|fluent|bilingual|proficient|advanced|intermediate|basic|beginner|elementary|conversational|limited working|full professional|professional working|muttersprache|flie(?:ss|ß)end|grundkenntnisse|langue maternelle|courant|" \
       r"nativo|lengua materna|avanzado|madrelingua|fluente|nativ|avansat|mediu|incepator|\b[abc][12]\b\+?"


def languages_of(parts):
    """["Spanish (native)", "English (C1)"] from the section about languages."""
    out = {}
    text = "\n".join(parts.get("languages") or [])
    if not text:  # a sentence such as "fluent in English and Dutch" elsewhere
        text = "\n".join(x for v in parts.values() for x in v if re.search(GOOD, x, re.I) and sum(bool(rx.search(fold(x))) for rx in _TONGUES.values()))
    for piece in re.split(r"[\n;\u2022\u00b7|\t]|,(?![^()]*\))", text):
        low = fold(piece)
        names = [(m.start(), k) for k, rx in _TONGUES.items() for m in [rx.search(low)] if m]
        for at, name in sorted(names):
            grade = re.search(r"\b(%s)" % GOOD, low[at:] if len(names) > 1 else low, re.I)
            word = grade.group(1).strip() if grade else ""
            word = {"mother tongue": "native", "muttersprache": "native", "langue maternelle": "native", "nativo": "native", "nativ": "native", "lengua materna": "native", "madrelingua": "native", "fliessend": "fluent",
                    "courant": "fluent", "fluente": "fluent", "avanzado": "advanced", "avansat": "advanced", "mediu": "intermediate", "incepator": "beginner", "grundkenntnisse": "basic"}.get(word, word)
            if name not in out:
                out[name] = "%s (%s)" % (name, word.upper() if re.match(r"^[abc][12]", word) else word) if word else name
    return list(out.values())[:12]


NOISE = re.compile(r"^(and|or|with|etc|others?|various|good|strong|excellent|basic|advanced|intermediate|proficient|knowledge|experience|including|e\.g)\b|\b(19|20)\d\d\b|https?:|@", re.I)


def skills_of(parts):
    """The items of the skills section, then the skills that the rest of the CV names."""
    out = []
    for line in parts.get("skills") or []:
        line = BULLET.sub("", line)
        line = re.sub(r"^[^:\t]{2,40}[:\t]\s*", "", line) if re.match(r"^[^,:]{2,40}[:\t]", line) else line
        for x in re.split(r"[,;\u2022\u00b7|\t\u25aa\u25cf]|\s/\s|\s\u2013\s|\s-\s", line):
            x = re.sub(r"\((?:basic|advanced|intermediate|fluent|proficient|good|expert|beginner)[^)]*\)|^(?:and|und|et|y)\s+", "", x, flags=re.I).strip(" .:()*-")
            if 1 <= len(x) <= 36 and len(x.split()) <= 4 and not NOISE.search(x) and re.search(r"[^\W\d_]", x):
                out.append(x)
    text = "\n".join(x for k in ("skills", "experience", "projects", "education", "other") for x in parts.get(k) or [])
    known = score.named(" , ".join(out) + " ,")
    out += [n for n in score.named(text) if n not in known]
    seen, final = set(), []
    for x in out:
        if fold(x) not in seen:
            seen.add(fold(x))
            final.append(x)
    return final[:45]


# ---------------------------------------------------------------- what to look for
BY_DEGREE = [
    (r"data scien|statisti|analytics", {"data": 3, "ml": 2, "research": 1}), (r"artificial intelligence|machine learning|k[uü]nstliche", {"ml": 3, "data": 2, "software": 2, "research": 2}),
    (r"cyber|security", {"security": 3, "software": 2}), (r"computer|informati[ckq]|software|calculatoare|computing", {"software": 3, "data": 2, "ml": 2}),
    (r"electr|elektro|telecom|mechatronic|embedded", {"hardware": 3, "software": 1, "energy": 1}), (r"mechanic|mecanic|maschinenbau|aerospace|industrial|automotive|materials|manufactur", {"mechanical": 3, "operations": 1, "energy": 1}),
    (r"civil|architect|architektur|urban|construction", {"civil": 3, "design": 1}), (r"energy|environment|climate|sustainab|agric|forest|geolog", {"energy": 3, "research": 2, "civil": 1}),
    (r"biolog|chemi|biotech|pharma|medic|health|nursing|biomed|nutrition|veterin|psycholog|neurosci", {"life": 3, "research": 2}), (r"mathemati|physic|physik|mate(ma)?tica", {"data": 3, "research": 3, "finance": 1, "software": 1}),
    (r"marketing|communicat|advertis|kommunikation|public relations", {"marketing": 3, "media": 2, "sales": 1}), (r"financ|account|econom|bank|actuar|contabil|volkswirt", {"finance": 3, "consulting": 2, "data": 1}),
    (r"business|management|betriebswirt|\bbwl\b|administra|gestion|commerce|entrepreneur|afaceri", {"consulting": 2, "marketing": 2, "finance": 2, "operations": 2, "sales": 1, "people": 1}),
    (r"\blaw\b|\blaws\b|jurispru|\bdroit\b|derecho|\bdrept\b|giurisprud|rechts|political|international relations|public (policy|administration)|european studies", {"law": 3, "consulting": 1}),
    (r"design|\barts?\b|graphic|fashion|animation", {"design": 3, "media": 1}), (r"journalis|film|media|literature|linguist|translation|history|philosoph|language|musicolog|cultural", {"media": 3, "marketing": 1, "education": 1}),
    (r"education|pedagog|teach|social work|sociolog", {"education": 3, "people": 1}), (r"tourism|hospitality|hotel|event", {"hospitality": 3, "marketing": 1}), (r"human resources|organi[sz]ational", {"people": 3, "consulting": 1}),
    (r"logisti|supply chain|operations research", {"operations": 3, "data": 1}), (r"robotic", {"hardware": 3, "ml": 2, "mechanical": 2, "software": 2}),
]


COMMON_JOB = re.compile(r"\b(?:student|teaching|lab\w*|library|\w*graduate|course) assistant\b|(?<=research) assistant\b|\b(?:university|college|campus) library\b", re.I)  # many students have these jobs, so they say little about a field


def suggested_roles(degree, titles=()):
    """{field: 1-3}: what people with this degree usually look for, and what you have worked in before."""
    low, out = fold(degree or ""), {}
    for rx, about in BY_DEGREE:
        if re.search(rx, low):
            for k, v in about.items():
                out[k] = max(out.get(k, 0), v)
            if len(out) >= 6:
                break
    for t in titles:
        for _, name in fields.kinds(COMMON_JOB.sub(" ", t), {})[:1]:
            key = next(k for k, n in fields.NAMES.items() if n == name)
            out[key] = max(out.get(key, 0), 2)
    best = sorted(out, key=lambda k: -out[k])[:4]  # with more fields the first search would be vague
    return {k: out[k] for k in fields.NAMES if k in best}


def details(found, links=(), date=None):
    """Suggestions for a profile, only with the parts that were found."""
    parts = sections(found)
    who = person(found, list(links))
    edu = parts.get("education") or [t for t, _ in found if SCHOOL.search(t) or DEGREE.search(t) or spans(t)]
    s = study(edu) if edu else {}
    if s.get("start"):
        s["year"], s["years"] = year_of_study(s["start"], s.get("graduation"), date)
    titles = [x for x in parts.get("experience") or [] if len(x) < 110 and fields.position_of(x)]
    out = {"person": who, "studies": {k: v for k, v in s.items() if v}, "languages": languages_of(parts), "skills": skills_of(parts),
           "search": {"roles": suggested_roles(s.get("degree"), titles[:6])}}
    if who.get("country"):
        out["search"]["home"] = places.canonical(who["country"])
    return out


def read(name, data, date=None):
    """The suggestions for an uploaded CV, with its text."""
    d = lines(name, data)
    return dict(details(d["lines"], d["links"], date), text="\n".join(t for t, _ in d["lines"]))
