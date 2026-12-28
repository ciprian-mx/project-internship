"""Emails from companies, whichever inbox they arrive in: you paste one or drop its file, and the app finds the application and what the email says.

The app has no access to a mailbox and never asks for its password. It reads what you give it, shows the sentence that
decides, and changes nothing before you say so. It keeps that sentence and the link of an invitation, not the email.
"""
import datetime as dt
import email
import email.errors
import email.header
import email.policy
import re
from email.utils import getaddresses, parseaddr, parsedate_to_datetime
from urllib.parse import parse_qs, urlsplit

from . import assistant, documents, practice, resume
from .store import StoreError
from .util import fold, is_date, norm, small, strip_html, today

KINDS = {"received": "They received your application", "todo": "They need something from you", "test": "An invitation to an assessment", "done": "They have your assessment",
         "interview": "An invitation to an interview", "offer": "An offer", "rejected": "A rejection", "pool": "You are in their talent pool", "news": "Something else"}
HOW = {"hand": "I look into it myself", "forward": "It is forwarded to another inbox", "assistant": "My assistant reads it"}
LOOK = 2  # days after which the app reminds you to look into an inbox that nobody reads for you
SENT = ("applied", "oa", "interview", "offer", "hold")
STAGES = ["wish", "hold", "applied", "oa", "interview", "offer", "withdrawn", "rejected"]  # how far an application is
STAGE_LINE = re.compile(r"\(was |^(?:Invited|Done):")  # the lines in a history that say so
MOST = 25000000  # bytes of one email with its attachments
ADDRESS = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")

# ---------------------------------------------------------------- what the words mean
_TEST = r"(?:assessments?|(?:(?:online|coding|technical|aptitude|skills?|programming|logic) )*(?:tests?|challenges?)|hacker ?rank|codility|codesignal|take-?home|home assignment|case study)"
_NOT = r"(?:\bnot|n't|\bunable to|\bno longer)\b[^.!?]{0,40}"
# (what it is, weight, words). The sentence with the most weight decides. They are compared with the text in lower case and without accents.
RULES = [(kind, weight, re.compile(rx)) for kind, weight, rx in (
    ("offer", 7, r"\b(?:pleased|delighted|happy|excited|thrilled|glad)\b[^.!?]{0,40}\boffer you (?!an? (?:interview|call|chance))|\boffer letter\b|\bletter of offer\b"),
    ("offer", 6, r"\b(?:would like|want|'d like) to offer you (?:a|an|the)\b[^.!?]{0,60}\b(?:position|role|internship|place|job|contract)\b"),
    ("offer", 6, r"\bfreuen uns\b[^.!?]{0,80}\b(?:praktikum\w*|stelle|platz) (?:anbieten|anzubieten)|\bpropos\w+\b[^.!?]{0,40}\ble (?:stage|poste)\b|\bofrecerte\b|\bva (?:oferim|propunem)\b[^.!?]{0,40}\b(?:post|loc|stagiu)"),
    ("rejected", 6, _NOT + r"\b(?:mov(?:e|ing|ed)|go(?:ing)?|proceed\w*|progress\w*|advanc\w+|continu\w+|tak(?:e|ing))\b[^.!?]{0,60}\b(?:forward|further|ahead|next (?:stage|step|round|phase)|with (?:you|your|it)\b)"),
    ("rejected", 6, r"\b(?:decided|chosen|chose|opted|elected|going|moving|moved|proceed\w*|continu\w+)\b[^.!?]{0,60}\b(?:other|another|different|more suitable|stronger)\b[^.!?]{0,30}\b(?:candidates?|applicants?|profiles?)\b"),
    ("rejected", 6, r"(?:\bnot|n't)\b[^.!?]{0,30}\b(?:selected|successful|shortlisted|chosen)\b|\b(?:application|you)\b[^.!?]{0,40}\bunsuccessful\b"),
    ("rejected", 6, r"\b(?:cannot|can not|unable to|not able to|not be able to) offer you\b|n't (?:be able to )?offer you\b"),
    ("rejected", 5, r"\b(?:regret|sorry)\b[^.!?]{0,20}\b(?:to (?:inform|let you know|tell|say)|that we cannot)\b|\bno longer (?:under consideration|in consideration|(?:being )?consider\w*|hiring|recruiting)\b"),
    ("rejected", 5, r"\b(?:position|role|vacancy|job|opening)\b[^.!?]{0,40}\b(?:has|have) (?:now |already )?been (?:filled|cancell?ed|closed|withdrawn)\b"),
    ("rejected", 6, r"\bleider\b[^.!?]{0,160}\b(?:nicht|keine?n?|absag\w*|ander\w+)\b|\bfur (?:eine?n? )?ander\w* (?:kandidat|bewerb)\w+ entschieden|\b(?:purtroppo|infelizmente|helaas|niestety|tyvarr|desvaerre|bohuzel|sajnos)\b[^.!?]{0,160}\b(?:non|nao|niet|geen|nie|inte|ikke|ne\w*|nem)\b"),
    ("rejected", 6, r"\bmalheureusement\b[^.!?]{0,160}\b(?:pas|suite|autres?)\b|\bregret\w*\b[^.!?]{0,160}\bpas\b|\bpas (?:donner|donne|retenir|retenu\w*)\b|\b(?:lamentablemente|lamentamos|desafortunadamente|desgraciadamente)\b[^.!?]{0,160}\b(?:no|otr[oa]s?)\b|\bno (?:has|ha) sido seleccionad\w"),
    ("rejected", 6, r"\b(?:din pacate|regretam|ne pare rau)\b[^.!?]{0,160}\b(?:nu|alt\w+)\b|\bnu (?:ati|ai|a) fost selectat\w*|\bcu alti candidati\b"),
    ("interview", 6, r"\binvit\w+\b[^.!?]{0,70}\b(?:interviews?|call|conversation|chat|meeting|meet)\b"),
    ("interview", 5, r"\b(?:schedul\w+|book|arrange|set up|pick|choose|select)\b[^.!?]{0,60}\b(?:interviews?|call|conversation|chat|meeting|time ?slot|slot|a time)\b"),
    ("interview", 5, r"(?:\bwould|'d) (?:like|love) to (?:meet|speak|talk|chat|interview)\b|\blook(?:ing)? forward to (?:meeting|speaking|talking|(?:your|our|the) (?:call|chat|interview|conversation))"),
    ("interview", 4, r"\binterview\b[^.!?]{0,40}\b(?:confirm\w*|invitation|details|scheduled|booked)\b|\b(?:confirm\w*|invitation|details)\b[^.!?]{0,30}\binterview\b"),
    ("interview", 5, r"\b(?:complete|start|begin|finish|record|take)\b (?:(?:the|your|this|our|an?) )?(?:[\w-]+ ){0,3}interview\b(?! (?:tips?|guide\w*|prep\w*|process|questions?|advice|resources?|experience|stage|phase|journey))"),
    ("interview", 6, r"\b(?:einlad\w+|laden)\b[^.!?]{0,90}\b(?:gesprach\w*|interview\w*|vorstellungsgesprach\w*|kennenlern\w*)|\b(?:invit\w+|convi\w+|propos\w+|convoc\w+)\b[^.!?]{0,90}\b(?:entretien|echange|entrevista|colloquio|interviu\w*|intalnir\w*|discuti\w+)\b|"
                     r"\b(?:program\w*|agendar|stabil\w+)\b[^.!?]{0,60}\b(?:interviu\w*|entrevista|intalnir\w*)|\b(?:uitnodig\w+|zapras\w+|inbjud\w+|inviter\w*)\b[^.!?]{0,90}\b(?:gesprek|rozmow\w+|intervju|samtale)"),
    ("done", 7, r"\bthank\w*(?: you)?(?: so much| very much)? for (?:taking the time to |having )?complet\w+\b[^.!?]{0,50}\b(?:%s|tasks?|assignment|interview)\b" % _TEST),
    ("done", 7, r"\b(?:you have|you've|has been|was|have been|successfully)\b[^.!?]{0,40}\b(?:completed|finished|submitted)\b[^.!?]{0,50}\b%s" % _TEST),
    ("done", 7, r"\b%s\b[^.!?]{0,40}\b(?:was|has been|have been|successfully) (?:successfully )?(?:completed|submitted|received)\b|\b%s (?:completed|submitted|received)\b" % (_TEST, _TEST)),
    ("done", 7, r"\b(?:you have|you've|successfully) (?:now |just |successfully )?(?:completed|finished|recorded) (?:(?:the|your|this|our|an?) )?(?:[\w-]+ ){0,3}interview\b(?! process)|\binterview (?:was|has been) (?:successfully )?(?:completed|submitted|recorded|received)\b"),
    ("test", 6, r"\binvit\w+\b[^.!?]{0,90}\b%s\b|\binvit\w+\b[^.!?]{0,50}\b(?:tasks?|exercises?|assignment|questionnaire)\b" % _TEST),
    ("test", 5, r"\b(?:complete|take|start|begin|finish|submit|do|solve)\b[^.!?]{0,60}\b%s\b|\bnext (?:step|stage|phase)\b[^.!?]{0,80}\b%s\b" % (_TEST, _TEST)),
    ("test", 4, r"\b%s\b[^.!?]{0,80}\b(?:expires?|is due|due (?:by|on)|deadline|within|must be|is valid|is ready|link)\b" % _TEST),
    ("test", 6, r"\b(?:einlad\w+|laden)\b[^.!?]{0,90}\b(?:\w*test\w*|assessment|aufgabe\w*)|\b(?:invit\w+|merci de|complet\w+|realiz\w+|sustin\w+|rezolv\w+)\b[^.!?]{0,60}\b(?:test\w*|evaluation|evaluacion|evaluar\w+|prueba|prob[ae]|exercice)\b"),
    ("todo", 6, r"\b(?:confirm|verify|validate|activate)\b[^.!?]{0,30}\b(?:e-?mail|identity|account|address)\b"),
    ("todo", 5, r"\bapplication\b[^.!?]{0,40}\b(?:is|remains|still) (?:still )?(?:incomplete|not complete|unfinished|missing)\b|\b(?:finish|complete|continue|finali[sz]e) (?:your|the) (?:\w+ )?application\b|\bhaven't (?:yet )?(?:finished|completed|submitted)\b"),
    ("todo", 3, r"\b(?:please|kindly|we need you to|we ask you to|could you)\b(?! do not)[^.!?]{0,60}\b(?:provide|upload|send us|submit|fill|reply with|respond|answer|sign|let us know (?:your|which|when))\b"),
    ("pool", 6, r"\b(?:add\w*|plac\w+|includ\w+|mov\w+|are (?:now )?in|are (?:now )?on)\b[^.!?]{0,40}\b(?:(?:talent|candidate|matching) (?:pool|community|network|pipeline)|waiting ?list)\b"),
    ("news", 5.5, r"\b(?:code|passcode|pin)\b[^.!?]{0,60}\b(?:is valid|expires|valid for)\b|\buse the following code\b"),
    ("news", 3.5, r"\bno (?:further )?action (?:is )?(?:required|needed)\b|\b(?:currently|still)\b[^.!?]{0,20}\breview\w*\b|\bunder review\b|\btransferred to a new\b"),
    ("received", 4, r"\b(?:received|got) your (?:\w+ ){0,3}(?:application|resume|cv|submission)\b|\bapplication\b[^.!?]{0,110}\b(?:has been|was|have been) (?:successfully )?(?:received|submitted|sent)\b"),
    ("received", 3, r"\bthank\w*\b[^.!?]{0,60}\b(?:apply\w*|applied|application|submitting|interest)\b"),
    ("received", 2, r"\b(?:review|consider)\w*\b[^.!?]{0,30}\byour (?:application|profile|resume|cv)\b|\byour application\b[^.!?]{0,40}\bconsideration\b"),
    ("received", 4, r"\bbewerbung\b[^.!?]{0,60}\b(?:eingegangen|erhalten|eingang)|\b(?:erhalten|eingang)\b[^.!?]{0,40}\bbewerbung|\bdank fur (?:ihre|deine) bewerbung|\bcandidature\b[^.!?]{0,40}\b(?:recue|enregistree)|\brecu votre candidature|\bmerci (?:pour|de) (?:votre|ta) (?:candidature|interet)|"
                    r"\b(?:recibido|gracias por) (?:tu|su) (?:candidatura|solicitud|interes)|\b(?:am primit|inregistrat|multumim)\b[^.!?]{0,60}\b(?:aplicati\w+|aplicare\w*|candidatur\w+|interes\w*)|\baplicati\w+\b[^.!?]{0,60}\b(?:primit\w*|inregistrat\w*|trimis\w*)|\bgrazie per\b[^.!?]{0,40}\bcandidatura"))]
# A sentence about what may happen later says little about what happens now.
SOFT = re.compile(r"\b(?:if|unless|without|whether|might|in case|in the event|wenn|falls|sofern|daca|in cazul)\b|\bnot\b[^.!?]{0,80}\buntil\b|\b(?:we|they|team|recruiters?) may\b|\bmay (?:also )?(?:be|invite|contact|reach)\b|^(?:once|when|should|si|en cas)\b|\bonce (?:you|we)\b|"
                  r"\bshould (?:your|we|there)\b|\b(?:successful|selected|shortlisted|suitable|qualified) (?:candidates?|applicants?)\b|\b(?:will|would) (?:then )?(?:be in touch|contact|reach out|get back|let you know)\b")
NOT_YET = re.compile(r"\b(?:until|once|before|must|please|when|not)\b|n't\b")
ORDER = ["offer", "rejected", "interview", "done", "test", "todo", "pool", "received", "news"]


def _sentences(text):
    """The sentences of an email. Many emails break their lines after 70 characters, so those are joined first."""
    lines, width = [], 0
    for x in text.split("\n"):
        x = x.strip(" \t|*_>-\u2022\u00b7")
        if not x:
            width = 0
            continue
        if width > 55 and not re.search(r"[.!?:;,]$", lines[-1][-1:]) or width > 55 and lines[-1].endswith(","):
            lines[-1] += " " + x
        else:
            lines.append(x)
        width = len(x)
    day = lambda m: m.group(1) + (" " if fold(m.group(2)) in resume.MONTH_WORDS else ". ")  # "22. Januar" is not the end of a sentence
    lines = [re.sub(r"\b(\d{1,2})\.\s+(?=([^\W\d_]{3,}))", day, x) for x in lines]
    return [s.strip() for x in lines for s in re.split(r"(?<=[.!?])[\"')]*\s+(?=[\"'(]?[^\W\d_a-z]|\d)", x) if s.strip()]


def what(subject, text):
    """(kind, the sentence that decides)."""
    best = {}
    for n, s in enumerate([subject] + _sentences(text)[:90]):
        low = fold(s)
        weak = .3 if SOFT.search(low) else 1
        for kind, weight, rx in RULES:
            if rx.search(low) and not (kind == "done" and NOT_YET.search(low)):
                w = weight * weak + (.5 if n == 0 else 0)
                if w > best.get(kind, (0, ""))[0]:
                    best[kind] = (w, s)
    if not best:
        return "news", ""
    if best.get("rejected", (0, ""))[0] >= 5:  # "Thank you for completing the test" is only the friendly part of a rejection
        best = {k: v for k, v in best.items() if k not in ("done", "pool", "received", "news")}
    kind = max(ORDER, key=lambda k: best.get(k, (0, ""))[0])
    return kind, best[kind][1]


# ---------------------------------------------------------------- days and links
_M = resume._MONTH
_DAYS = [(re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b"), "ymd"), (re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](20\d\d|\d\d)\b"), "number"),
         (re.compile(r"\b(\d{1,2})(?:st|nd|rd|th|\.|er)?\s+(?:of |de )?(%s)\b\.?,?\s*(?:de |del )?(20\d\d)?" % _M), "dmy"), (re.compile(r"\b(%s)\b\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?![:.]\d)(?:,?\s*(20\d\d))?" % _M), "mdy")]
_NUMBER = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}
_SPAN = re.compile(r"\b(?:within|in|next|have|for|innerhalb von|sous|dans|en|in termen de|entro|binnen)\s+(?:the (?:next|following) |up to |a )?(\d{1,3}|%s)[\s-]+(business |working |calendar )?(day|hour|week|tag|stunde|woche|jour|heure|semaine|dia|hora|semana|zile?|or[ea]|saptaman|giorn)" % "|".join(_NUMBER))
_WEEKDAY = re.compile(r"\b(?:by|until|before|on|this|bis|am)\s+(?:next |this |coming )?(monday|tuesday|wednesday|thursday|friday|saturday|sunday|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)\b")
_LIMIT = re.compile(r"\b(?:by|until|before|deadline|due|expir\w+|no later than|latest|within|valid|bis|innerhalb|frist|avant|jusqu\w*|sous|antes|hasta|plazo|pana|termen\w*|entro|voor|respond|accept)\b|\b(?:in|have) (?:the next )?\w+ (?:\w+ )?(?:days?|weeks?|hours?)\b")
_WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday montag dienstag mittwoch donnerstag freitag samstag sonntag".split()


def _found(text, base):
    """[(place in the text, [every day it can mean])], in the order in which they stand there."""
    low, out, taken = fold(text), [], []
    for rx, order in _DAYS:
        for m in rx.finditer(low):
            if any(a < m.end() and m.start() < b for a, b in taken):
                continue
            g, can = m.groups(), []
            if order == "ymd":
                can = [(int(g[0]), int(g[1]), int(g[2]))]
            elif order == "number":
                y = int(g[2]) + (2000 if len(g[2]) == 2 else 0)
                can = [(y, int(g[1]), int(g[0])), (y, int(g[0]), int(g[1]))]  # both ways of writing a date
            else:
                d, mo = (int(g[0]), g[1]) if order == "dmy" else (int(g[1]), g[0])
                can = [(y, resume.MONTH_WORDS[mo], d) for y in ([int(g[2])] if g[2] else [base.year, base.year - 1, base.year + 1])]
            days = []
            for x in can:
                try:
                    days.append(dt.date(*x))
                except ValueError:
                    pass
            if days:
                taken.append((m.start(), m.end()))
                out.append((m.start(), days))
    return sorted(out)


def _coming(text, base, most=200):
    """The first day in a text that is still ahead."""
    for _, days in _found(text, base):
        ahead = [d for d in days if base <= d <= base + dt.timedelta(days=most)]
        if ahead:
            return min(ahead)
    return None


def _past(text, base):
    """The first day in a text that is not ahead, for the day an email was sent."""
    for _, days in _found(text, base):
        gone = [d for d in days if base - dt.timedelta(days=500) <= d <= base + dt.timedelta(days=1)]
        if gone:
            return min(max(gone), base)
    return None


def _span(text, base):
    """"within five working days", "by Friday"."""
    low = fold(text)
    m = _SPAN.search(low)
    if m:
        n, unit = int(m.group(1)) if m.group(1).isdigit() else _NUMBER[m.group(1)], m.group(3)
        if re.match(r"hour|stunde|heure|hora|or[ea]", unit):
            n = n // 24 if n >= 24 else 0  # "you have two hours" is how long it takes
        elif re.match(r"week|woche|semain|seman|saptam", unit):
            n *= 7
        elif m.group(2) in ("business ", "working "):
            day, left = base, n
            while left:
                day += dt.timedelta(days=1)
                left -= day.weekday() < 5
            return day
        if 0 < n <= 90:
            return base + dt.timedelta(days=n)
    m = _WEEKDAY.search(low)
    return base + dt.timedelta(days=((_WEEKDAYS.index(m.group(1)) % 7 - base.weekday() - 1) % 7) + 1) if m else None


def due(kind, subject, text, sent):
    """Until when, or on which day. "" when the email does not say."""
    base, lines = dt.date.fromisoformat(sent), [subject] + _sentences(text)[:90]
    if kind in ("test", "todo", "offer", "interview"):
        limits = [s for s in lines if _LIMIT.search(fold(s)) and not re.search(r"\bcode\b", fold(s))]
        order = [(_coming, limits), (_span, limits), (_coming, lines)] if kind != "interview" else [(_coming, lines), (_span, lines)]
        for look_for, where in order:
            for s in where:
                day = look_for(s, base)
                if day:
                    return day.isoformat()
    return ""


def _length(text):
    """How long a test or a conversation takes, as "90 minutes"."""
    for s in _sentences(text)[:90]:
        m = re.search(r"\b(\d{1,3}|%s)[\s-]*(minute|min\b|hour|stunde|heure|hora|or[ea]\b)" % "|".join(_NUMBER), fold(s))
        if m and not re.search(r"\b(?:code|link|before|earl\w+|prior|within)\b", fold(s)):
            n, unit = int(m.group(1)) if m.group(1).isdigit() else _NUMBER[m.group(1)], "minute" if m.group(2).startswith("min") else "hour"
            if (10 if unit == "minute" else 1) <= n <= (300 if unit == "minute" else 12):
                return "%d %s%s" % (n, unit, "" if n == 1 else "s")
    return ""


_URL = re.compile(r"\[\[(https?://[^\s\]]+)\]\]|<(https?://[^\s<>]+)>|(https?://[^\s<>\"\]]+)")
_GOOD = re.compile(r"\b(?:start|begin|take|complete|open|access|assessment|test|challenge|interview|schedule|book|confirm|verify|accept|join|respond|starten|commencer|empezar|incepe|programeaza)\b")
_BAD = re.compile(r"unsubscrib|privacy|preferenc|linkedin|facebook|instagram|twitter|//x\.com|youtube|terms|imprint|impressum|\.(?:png|jpe?g|gif|svg)\b|\bhelp\b|support|\bfaq|glassdoor|cookie|view (?:it )?in (?:your )?browser|abmelden|contact us|learn more|our website|legal")
_SITES = re.compile(r"hackerrank|codesignal|codility|hirevue|testgorilla|\bshl\b|pymetrics|mettl|coderbyte|coderpad|calendly|cronofy|goodtime|teams\.microsoft|teams\.live|zoom\.us|meet\.google|\bcappfinity|harver|\baon\b|arcticshores|willo\.video|sparkhire|leetcode|qualified\.io|karat")


def host(url):
    """The site behind a link, also behind the check that Outlook puts in front of every link."""
    for _ in range(3):
        parts = urlsplit(url)
        inner = parse_qs(parts.query).get("url", [""])[0] if (parts.hostname or "").endswith("safelinks.protection.outlook.com") else ""
        if not inner:
            break
        url = inner
    try:
        return re.sub(r"^www\.", "", urlsplit(url).hostname or "")
    except ValueError:
        return ""


def _link(raw, kind):
    """The link that matters in an invitation: to the test, to the calendar, to confirm something."""
    best, top = "", 0
    if kind not in ("test", "interview", "todo", "offer"):
        return best
    for m in _URL.finditer(raw):
        url = next(g for g in m.groups() if g).rstrip(".,;)")
        line = raw[:m.start()].split("\n")
        near = fold(re.sub(_URL, " ", line[-1].strip() or (line[-2] if len(line) > 1 else ""))[-90:])
        points = 3 * bool(_SITES.search(host(url))) + 2 * bool(_GOOD.search(near)) + bool(_GOOD.search(re.sub(r"[^a-z]+", " ", urlsplit(url).path.lower()))) - 5 * bool(_BAD.search(near) or _BAD.search(url.lower()))
        if points > top and len(url) <= 2000 and host(url):
            best, top = url, points
    return best


# ---------------------------------------------------------------- reading what was pasted or dropped
_HEAD = {w: k for k, words in (("from", "from|von|de la|de|da|van|od|fra|fran"), ("date", "sent|date|gesendet|datum|envoye|enviado|enviado el|enviada em|trimis|inviato|data|fecha|verzonden|wyslano|skickat|sendt"),
                               ("to", "to|an|a|para|catre|aan|do|till|til"), ("subject", "subject|betreff|objet|asunto|assunto|subiect|oggetto|onderwerp|temat|amne|emne")) for w in words.split("|")}
_HISTORY = re.compile(r"^(?:-{2,}\s*(?:original message|forwarded message|urspr\w+ nachricht|weitergeleitete nachricht|message d'origine|message transfere|mesaj (?:original|redirectionat)|mensaje (?:original|reenviado))|(?:on|am|le|el|il|pe|em|op)\b.{5,140}\b(?:wrote|schrieb|a ecrit|escribio|ha scritto|a scris|escreveu|schreef)\s*:?$|_{12,}$)")
_HELLO = re.compile(r"^(?:dear|hi|hello|hey|good (?:morning|afternoon|day)|hallo|liebe[r]?|sehr geehrte|guten tag|bonjour|cher|chere|hola|estimad[oa]|buna|salut|stimat[ae]|ciao|gentile|ola|beste)\b")


def _head(line):
    key, colon, value = line.strip(" \t*_>|").partition(":")
    return (_HEAD.get(fold(key).strip(" *_")), value.strip(" \t*_\u200b")) if colon and len(key) < 16 else (None, "")


def _block(lines):
    """The first lines like "From: …", "Sent: …", "Subject: …": (where they begin, where they end, {what: value})."""
    for i, line in enumerate(lines):
        if not _head(line)[0]:
            continue
        got, j, last = {}, i, i
        while j < len(lines) and j - last < 3:
            key, value = _head(lines[j])
            if key in got:
                break
            if key:
                last = j
                if not value and j + 1 < len(lines) and not _head(lines[j + 1])[0]:  # the value stands on the line below
                    value, last, j = lines[j + 1].strip(), j + 1, j + 1
                got[key] = value
            j += 1
        if len(got) > 1 and ("from" in got or "subject" in got):
            return i, last + 1, got
    return None


def _newest(lines):
    """Only the last message, without what was quoted below it."""
    for i, line in enumerate(lines):
        if i and (_HISTORY.match(fold(line.strip())) or line.startswith(">")):
            return lines[:i]
    below = _block(lines)
    return lines[:below[0]] if below and below[0] > 2 else lines


def _decode(data):
    for code in (("utf-16",) if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ()) + ("utf-8-sig", "cp1252"):
        try:
            return data.decode(code)
        except UnicodeDecodeError:
            pass
    return data.decode("latin-1")


def _plain(page):
    """The text of an HTML email, with its links kept as [[address]]."""
    page = re.sub(r"(?is)<a\b[^>]*?href\s*=\s*([\"'])(.*?)\1[^>]*>(.*?)</a>", lambda m: "%s [[%s]] " % (m.group(3), re.sub(r"\s", "", m.group(2))) if m.group(2).lower().startswith("http") else m.group(3), page)
    return strip_html(re.sub(r"(?is)<head\b.*?</head>|<!--.*?-->|<(?:td|th)\b[^>]*>", " ", page))


def _part(message, kind):
    for p in message.walk():
        if p.get_content_type() == "text/" + kind and not p.is_multipart() and p.get_content_disposition() != "attachment":
            raw = p.get_payload(decode=True) or b""
            try:
                return raw.decode(p.get_content_charset() or "utf-8", "replace")
            except LookupError:
                return raw.decode("utf-8", "replace")
    return ""


def _header(value):
    """One of the first lines of an email, with its =?utf-8?...?= put into letters."""
    try:
        return str(email.header.make_header(email.header.decode_header(str(value))))
    except (LookupError, UnicodeError, ValueError, email.errors.MessageError):
        return str(value)


def read(data, name="", own=()):
    """What was pasted or dropped, as {name, address, to, date, dated, subject, text, raw}. raw still has the links. dated is False when the day it was sent is not known."""
    if len(data) > MOST:
        raise StoreError("This file is too large for an email. Save the email without its attachments, or paste its text.")
    if data[:4] == b"\xd0\xcf\x11\xe0":
        raise StoreError("This is a file of the older Outlook. Open the email, press Ctrl+A and Ctrl+C, and paste it here.")
    if data[:4] in (b"%PDF", b"PK\x03\x04"):
        raise StoreError("Paste the text of the email, or drop it as an .eml file.")
    text, own = _decode(data).replace("\r\n", "\n").replace("\r", "\n"), {x.lower() for x in own}
    got = {"name": "", "address": "", "to": [], "date": "", "subject": ""}
    if name.lower().endswith(".eml") or re.match(r"(?:[A-Za-z][\w-]*:.*\n(?:[ \t].*\n)*){3,}", text) and re.search(r"(?im)^content-type:|^mime-version:", text[:20000]):
        m = email.message_from_bytes(data, policy=email.policy.compat32)
        top = email.message_from_string(re.split(r"\n[ \t]*\n", text, maxsplit=1)[0] + "\n\n", policy=email.policy.compat32)  # from the text, because some programs write accents into the first lines as they are
        words = lambda k: _header(top[k]) if top.get(k) else ""
        got["name"], got["address"] = parseaddr(words("from"))
        got["to"] = [a.lower() for _, a in getaddresses([words(k) for k in ("to", "cc", "delivered-to", "x-original-to", "x-forwarded-to", "x-forwarded-for") if m.get(k)])]
        got["subject"] = re.sub(r"\s+", " ", words("subject"))
        try:
            got["date"] = parsedate_to_datetime(words("date")).astimezone().date().isoformat()
        except (TypeError, ValueError, OverflowError, IndexError):
            pass
        text, page = _part(m, "plain"), _part(m, "html")
        if page and (len(re.sub(r"https?://\S+|\s", "", text)) < 80 or "[[" not in text and not _URL.search(text)):
            text = _plain(page)
    elif re.search(r"(?i)<(?:html|body|div|p|table)\b", text[:4000]) or name.lower().endswith((".html", ".htm")):
        text = _plain(text)
    text = re.sub(r"[\u200b-\u200f\u2060\ufeff\u00ad\u034f]", "", text.replace("\xa0", " ").replace("\u2019", "'").replace("\u2018", "'").replace("\u02bc", "'"))
    lines = [re.sub(r"[ \t]+", " ", x).strip() for x in text.split("\n")]
    top = _block(lines)
    if top and len(" ".join(x for x in lines[:top[0]] if not _HISTORY.match(fold(x)))) < 250:  # an email with its first lines, or one that was forwarded
        lines, h = lines[top[1]:], top[2]
        who = ADDRESS.search(h.get("from", ""))
        got.update(name=re.sub(r"[<(\[].*", "", h.get("from", "")).strip(" \"'") if h.get("from") else got["name"], address=who.group(0) if who else "" if h.get("from") else got["address"], subject=h.get("subject") or got["subject"])
        got["to"] += [x.lower() for x in ADDRESS.findall(h.get("to", ""))]
        day = _past(h.get("date", ""), dt.date.fromisoformat(today()))
        got["date"] = day.isoformat() if day else got["date"]
    elif not got["address"]:  # copied from the page of a mailbox: a subject, a sender and a date somewhere on top
        head = [x for x in lines if x][:14]
        for x in head:
            who = next((a for a in ADDRESS.findall(x) if a.lower() not in own), "")
            if who and not got["address"] and len(x) < 200:
                got["address"], got["name"] = who, re.sub(r"[<(\[]?%s.*" % re.escape(who), "", x).strip(" \"'<>|")
            got["to"] += [a.lower() for a in ADDRESS.findall(x) if a.lower() in own]
            if not got["date"] and len(x) < 90:
                day = _past(x, dt.date.fromisoformat(today()))
                got["date"] = day.isoformat() if day else ""
        if head and len(head[0]) <= 160 and "@" not in head[0] and not _HELLO.match(fold(head[0])) and not re.search(r"[.!]$", head[0]) and (got["address"] or got["date"]):
            got["subject"] = head[0]
    lines = _newest(lines)
    raw = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    got.update(raw=raw, text=re.sub(r"[ \t]{2,}", " ", re.sub(_URL, "", raw)).strip(), date=got["date"] or today(), dated=bool(got["date"]) and got["address"].lower() not in own, subject=re.sub(r"^(?:(?:re|fwd?|wg|aw|tr|rv|enc|i|sv|vs)\s*:\s*)+", "", got["subject"], flags=re.I))
    if len(got["text"]) < 20 and not got["subject"]:
        raise StoreError("There is no text in this. Open the email, press Ctrl+A and Ctrl+C, and paste it here.")
    return got


# ---------------------------------------------------------------- which application it is about
_LEGAL = re.compile(r"\b(?:gmbh|ag|se|inc|llc|ltd|limited|plc|corp|corporation|co|company|group|holding|srl|sa|spa|bv|nv|oy|ab|as|sas|kg|ug|the)\b")
_SYSTEMS = re.compile(r"(?:^|\.)(?:my)?workday(?:jobs)?\.|greenhouse|(?:^|\.)lever\.|smartrecruiters|icims|successfactors|ashbyhq|workable|personio|teamtailor|recruitee|jobvite|taleo|avature|eightfold|phenom|bamboohr|breezy|join\.com|softgarden|umantis|hackerrank|codesignal|codility|"
                      r"hirevue|calendly|testgorilla|(?:^|\.)(?:gmail|outlook|hotmail|yahoo|gmx|proton|icloud|live)\.")
_STAFF = re.compile(r"\b(?:recruit\w*|careers?|talents?|acquisition|team|jobs?|hiring|hr|people|human resources|no-?reply|do ?not ?reply|notifications?|notification|workday|university|campus|early|emerging|worldwide|global|candidates?|experience|assessments?|via|mail\w*|system\w*|info|support|internships?|graduates?)\b", re.I)
_COMMON = set(norm("intern internship interns internships the and for of in a an at with student students trainee programme program summer winter spring autumn fall placement working werkstudent praktikum stage f m d w x 2025 2026 2027 2028 2029").split())


def _core(company):
    """The part of a company's name that everybody uses: "Example Labs (Berlin) GmbH" -> "example labs"."""
    name = norm(re.split(r"\s*[(,/|]|\s+[-\u2013]\s+", str(company or ""))[0])
    return re.sub(r"\s+", " ", _LEGAL.sub(" ", name)).strip() or name


def _numbers(a):
    return {x.lower() for x in re.findall(r"(?<![\w-])[A-Za-z]{0,3}-?\d{5,}(?![\w-])", "%s %s" % (a.get("url") or "", a.get("role") or ""))}


def find(store, m):
    """[(points, id)] of the applications that an email can be about, the most likely first."""
    from_, subject, text = " %s " % norm(m["name"]), " %s " % norm(m["subject"]), " %s " % norm(m["text"][:9000])
    local, _, site = m["address"].lower().partition("@")
    labels, both, out = {re.sub(r"[^a-z0-9]", "", x) for x in [local] + re.split(r"[.@_+-]", local) + site.split(".")[:-1]}, (m["subject"] + " " + m["raw"][:9000]).lower(), []
    for app_id in store.app_ids():
        try:
            a = store.app(app_id)
        except StoreError:
            continue
        name = _core(a.get("company"))
        if not name:
            continue
        plain, said, points = name.replace(" ", ""), re.split(r"\s*[(,/|]", a["company"])[0].strip(), 0
        if " %s " % name in from_ or plain in labels or len(plain) > 4 and any(plain in x for x in labels):
            points += 5
        if " %s " % name in subject:
            points += 4
        if " %s " % name in text and (" " in name or re.search(r"(?<!\w)%s(?!\w)" % re.escape(said), m["text"])):  # "Bolt" is a company, "bolt" is not
            points += 2
        if any(re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(x), both) for x in _numbers(a)):
            points += 6
        if not points:
            continue
        role, words = norm(a.get("role")), [w for w in dict.fromkeys(norm(a.get("role")).split()) if w not in _COMMON]
        points += 3 if len(role) > 8 and role in subject + text else 2 * sum(" %s " % w in subject + text for w in words) / len(words) if words else 0
        points += .5 if a.get("status") in SENT else -1 if a.get("status") in ("rejected", "withdrawn") else 0
        points += 0 if not a.get("applied") else .3 if a["applied"] <= m["date"] else -.5
        out.append((round(points, 2), app_id))
    return sorted(out, key=lambda x: (-x[0], x[1]))


_NAME = r"([A-Z0-9][\w&.'+-]*(?:\s+(?:&\s+|of\s+|and\s+)?[A-Z][\w&.'+-]*){0,3})"
_JOB = r"(?:[Ii]ntern|[Ee]ngineer|[Dd]eveloper|[Ss]cientist|[Aa]nalyst|[Ss]tudent|[Tt]rainee|[Rr]esearcher|[Dd]esigner|[Pp]lacement|[Pp]raktik|[Ss]tag|[Aa]ssistant|[Pp]rogramme|INTERN)"
_ROLE = r"((?:[^\s.!?,;:]+,? ){0,14}?[^\s.!?,;:]*" + _JOB + r"[^.!?;\n(|]{0,70}?(?:\s\([^()\n]{2,40}\))?)"
_END = r"(?=\s+(?:at|with|in our|bei|role|position|has|was|and|here)\b|\s*[.!?;|\n(]|,\s|\s*$)"
_NO_NAME = re.compile(r"(?i)^(?:the|our|your|this|we|you|i|thanks?|dear|re|fwd?)\b|\b(?:intern\w*|engineer\w*|develop\w*|analyst|position|role|application|applying|apply|invit\w+|interview|update|next|steps?|confirm\w+|received|status|assessment|test|thanks?|welcome|bewerbung|candidat\w+)\b")
_GAP = re.compile(r"\s+[-\u2013\u2014|]\s+|:\s+")


def _is_person(m):
    """"Jana Novak <jana.novak@...>" is somebody who works there, and "Acme <jobs@acme...>" is the company."""
    words, (local, _, site) = [w for w in norm(m["name"]).split() if len(w) > 1], m["address"].lower().partition("@")
    return len(words) > 1 and any(w in fold(local) for w in words) and not any(w in fold(site) for w in words)


def _guess(m):
    """(company, role) of an email that is about something new, to be checked by the person."""
    company, role, texts = "", "", (m["subject"], m["text"][:1500])
    for text in texts:
        for rx in (r"\b(?:[Aa]ppl(?:ying|ication|ied)|[Ii]nterest(?: in)?|[Oo]pportunit(?:y|ies)|[Pp]osition|[Rr]ole|[Ii]nternship|[Ii]ntern)\b[^.!?\n]{0,90}?\b(?:to|at|with|joining|working (?:at|with|for))\s+(?:the\s+|our\s+)?", r"\b(?:Bewerbung|Praktik\w+)\b[^.!?\n]{0,90}?\bbei\s+(?:der\s+)?"):
            got = re.search(rx + _NAME, text)
            if got and not company and not _NO_NAME.search(got.group(1)):
                company = re.sub(r"\s+(?:Team|Recruiting|Careers|Talent)\b.*", "", got.group(1)).strip(" .'")
    pieces = [x.strip() for x in _GAP.split(m["subject"]) if x.strip()]
    if not company and len(pieces) > 1 and any(re.search(_JOB, x) for x in pieces):  # "Acme - Data Intern"
        company = next((x for x in pieces if re.match(_NAME + "$", x) and not _NO_NAME.search(x)), "")
    if not company and m["name"] and "," not in m["name"] and not _is_person(m):
        company = re.sub(r"\s+", " ", _STAFF.sub(" ", m["name"])).strip(" -|@")
    if not company:
        local, _, site = m["address"].partition("@")
        company = (local if _SYSTEMS.search(site) else (site.split(".")[-2:] or [""])[0]).title() if site else ""
        company = "" if _STAFF.search(company) else company
    for text in texts:
        for rx in (r"(?:position|role|job) (?:of|as)\s+(?:an? |the |our )?", r"\b(?:for|to|in|as|als)\s+(?:an? |the |our )?", r"\b(?:[Rr]ole|[Pp]osition|[Jj]ob title|[Aa]pplication|[Bb]ewerbung)\s*[:\u2013-]\s*", r"(?:^|:\s+)" if text is m["subject"] else None):
            got = re.search(rx + _ROLE + _END, text) if rx and not role else None
            if got and len(got.group(1)) < 130:
                said = re.sub(r"^.*\b(?:for|to|in|as|of|the|our|an?|your|als)\s+(?=.*%s)" % _JOB, "", re.sub(r"\s+", " ", got.group(1)))
                parts = [x for x in re.split(r"(\s+[-\u2013\u2014]\s+)", said)]
                while len(parts) > 2 and (norm(parts[-1]) == norm(company) or not parts[-1].strip()):
                    parts = parts[:-2]
                while len(parts) > 2 and (norm(parts[0]) == norm(company) or _NO_NAME.search(parts[0]) and not re.search(_JOB, parts[0])):
                    parts = parts[2:]
                said = re.sub(r"\s+(?:role|position)$", "", "".join(parts)).strip(" -,\u2013\u2014")
                role = said if re.search(_JOB, said) else ""
    return company[:120], role[:200]


def look(store, data, name="", prefer="", page=""):
    """What an email says and which application it is about, for the person to check. Nothing is changed.
    page is the same email as it was copied from a browser: only there are the links behind its buttons."""
    profile = store.profile()
    own = addresses(profile)
    m = read(data, name, own)
    kind, quote = what(m["subject"], m["text"])
    found = find(store, m)
    top = found[0][0] if found else 0
    a = store.app(found[0][1]) if top >= 3 else store.app(prefer) if prefer in store.app_ids() else None
    company, role = _guess(m)
    says = {"from": m["name"] or m["address"], "address": m["address"], "date": min(m["date"], today()), "subject": m["subject"][:300], "text": m["text"][:12000], "kind": kind, "quote": cut(quote or m["subject"]),
            "due": due(kind, m["subject"], m["text"], m["date"]), "link": _link(_plain(page[:MOST]) if page else m["raw"], kind), "inbox": next((x for x in m["to"] if x in own), ""), "app": a["id"] if a else "", "company": company, "role": role,
            "maybe": [i for p, i in found if p > top - 1.5][:6] if top >= 3 else [i for _, i in found][:6]}
    says["counted"] = says["due"] if not m["dated"] and says["due"] != due(kind, m["subject"], m["text"], (dt.date.fromisoformat(m["date"]) - dt.timedelta(days=1)).isoformat()) else ""  # "within 7 days" of a day that nobody knows
    says["host"], says["length"] = host(says["link"]) if says["link"] else "", _length(m["text"]) if kind in ("test", "interview") else ""
    if kind in ("test", "interview"):
        stage, now = practice.TESTS if kind == "test" else practice.TALKS, _open(store, a, profile, says["date"]) if a else ""
        which = practice.named(["%s %s %s" % (m["subject"], quote, says["host"]), m["text"][:3000]], stage)
        if not which and now and practice.kinds()[now]["stage"] == stage:  # a reminder often does not say which test it is about
            which = now
        says["test"] = which or practice.guess({"status": stage, "kind": (a or {}).get("kind")}, practice.field_of(a, profile) if a else "")
    if kind == "todo":
        says["todo"] = "Confirm your email address" if re.search(r"\b(?:confirm|verify|validate|activate)\b[^.!?]{0,30}\b(?:e-?mail|address|account)\b", fold(quote)) else cut(quote, 120)
    return says


def as_text(store, x):
    """What look() found, for the command line."""
    a = store.app(x["app"]) if x["app"] else None
    named = lambda i: "%s, %s  [%s]" % (store.app(i)["company"], store.app(i).get("role") or "", i)
    out = ["%s, %s: %s" % (x["from"] or "Unknown sender", documents._day(x["date"]), x["subject"] or "(no subject)"), "It is: %s (%s)" % (KINDS[x["kind"]], x["kind"])]
    out += ["Because it says: \u201c%s\u201d" % x["quote"]] if x["quote"] else []
    out += ["Application: %s" % named(a["id"])] if a else ["Application: none on the list fits. It would be added as %s, %s" % (x["company"] or "?", x["role"] or "?")]
    out += ["Or: %s" % named(i) for i in x["maybe"] if i != x["app"]]
    out += ["%s: %s" % (label, x[k]) for label, k in (("Date", "due"), ("Kind of test", "test"), ("It takes", "length"), ("Link", "link"), ("To do", "todo"), ("Written to", "inbox")) if x.get(k)]
    out += ["Check the date: it is counted from %s, because the email does not show when it was sent." % documents._day(x["date"])] if x.get("counted") and x["counted"] == x["due"] else []
    return "\n".join(out)


def cut(text, limit=260):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "\u2026"


# ---------------------------------------------------------------- saving it
def save(store, b):
    """What the person confirmed. Returns the application, whether it is new, and one sentence that says what changed."""
    kind, day = b.get("kind"), b.get("date") if is_date(b.get("date")) and b["date"] <= today() else today()
    if kind not in KINDS:
        raise StoreError("Say what the email is about.")
    if b.get("due") and not is_date(b["due"]):
        raise StoreError("Write the date as YYYY-MM-DD.")
    until, link, quote, profile = b.get("due") or "", str(b.get("link") or "")[:2000], cut(b.get("quote"), 200), store.profile()
    link = link if re.match(r"https?://", link) else ""
    with store.lock:
        app_id, new = b.get("app") or "", False
        if not app_id:
            if not str(b.get("company") or "").strip():
                raise StoreError("Choose the application, or write which company it is.")
            a = store.create_app({"company": b["company"], "role": b.get("role") or "", "status": "applied", "applied": day, "source": "email"}, log="Added from an email")
            app_id, new = a["id"], True
        a, back = store.app(app_id), None if new else store.snapshot(app_id)
        name, changes = a["company"], {"inbox": b["inbox"]} if b.get("inbox") in addresses(profile) else {}
        if a["status"] == "wish":
            changes.update(status="applied", applied=a.get("applied") or day, due="", next="")
        elif kind == "received" and a["status"] in SENT and not a.get("applied"):
            changes["applied"] = day
        if changes:
            a = store.update_app(app_id, changes, day=day)
        known = practice.kinds()
        which = b.get("test") if b.get("test") in known else practice.guess({"status": practice.TESTS if kind == "test" else practice.TALKS}, practice.field_of(a, profile))
        said, stage = "", {"test": practice.TESTS, "done": practice.TESTS, "pool": practice.TESTS, "interview": practice.TALKS, "offer": "offer"}.get(kind)
        if stage and STAGES.index(a["status"]) > STAGES.index(stage) and day < max([x["d"] for x in a.get("log") or [] if STAGE_LINE.search(x.get("t") or "")] or [day]):
            store.update_app(app_id, {}, log="%s: %s" % (KINDS[kind], quote) if quote else KINDS[kind], day=day)  # an old email never takes an application back
            said = "%s is already further, so this went into its history only" % name
            if kind in ("test", "interview") and until >= today():
                said = "%s is already further. %s" % (name, _remember(store, app_id, name, known[which], until))
        elif kind == "received":
            said = "%s is on your list, sent on %s" % (name, documents._day(day)) if new else "%s has your application" % name
            store.update_app(app_id, {}, log="They confirmed the application", day=day)
        elif kind == "todo":
            title = cut(b.get("todo") or quote, 200)
            store.save_task({"title": title if name.lower() in title.lower() else "%s: %s" % (name, title), "app": app_id, "due": until, "kind": "other"})
            store.update_app(app_id, {}, log="They asked: %s" % title, day=day)
            said = "%s: what they ask for is on your to-do list" % name
        elif kind in ("test", "interview"):
            now, ends, length = _open(store, a, profile, day), a.get("due") or "", cut(b.get("length"), 40)
            if now and now == which and (kind == "test" or until in ("", ends)):  # a reminder, or you noted it before their email: what you have done so far stays done
                again = "Reminder" if _invited(a, known[which]) else "Invited"
                practice.begin(store, app_id, which, until or None, link=link or None)
                store.update_app(app_id, {"next": "%s, %s" % (known[which]["name"], length)} if length and not a.get("next") else {}, log="%s: %s%s" % (again, small(known[which]["name"]), ", " + documents._day(until or ends) if until or ends else ""), day=day)
                said = "%s: your plan for the %s stays as it is" % (name, small(known[which]["name"]))
            else:
                practice.begin(store, app_id, which, until, new=True, day=day, link=link, length=length)
                said = "%s: your plan for the %s is ready" % (name, small(known[which]["name"]))
                if now and now != which:  # perhaps you did the first one without saying so, perhaps they want both
                    said += ". " + _remember(store, app_id, name, known[now], ends)
        elif kind == "done":
            about = practice.TALKS if re.search(r"\binterview\b", fold(quote)) and not re.search(r"\b(?:tests?|assessments?|challenges?|assignment|case study)\b", fold(quote)) else practice.TESTS
            now = practice.about(store, a, profile) if a["status"] in (practice.TESTS, practice.TALKS) else {}
            other = [i for i, t in store.tasks().items() if t.get("app") == app_id and not t.get("done") and t.get("kind") == about] if now and known[now["kind"]]["stage"] != about else []
            if other:  # they wanted two things at the same time, and this is the one without the plan
                store.save_task({"done": True}, other[0])
                store.update_app(app_id, {}, log=quote or KINDS[kind], day=day)
                said = "%s: noted and ticked off. The %s stays as it is" % (name, small(now["name"]))
            else:
                if a["status"] not in (practice.TESTS, practice.TALKS):
                    store.update_app(app_id, {"status": practice.TESTS}, day=day)
                practice.over(store, app_id, day)
                said = "%s has your assessment. Now it is their turn" % name
        elif kind == "offer":
            store.update_app(app_id, {"status": "offer", "due": until, "next": "Answer the offer"}, log=quote, day=day)
            said = "%s made you an offer. Congratulations" % name
        elif kind == "rejected":
            store.update_app(app_id, {"status": "rejected", "due": "", "next": ""}, day=day)
            said = "%s is marked as rejected" % name
        elif kind == "pool":
            waits = {"waits": a.get("waits") or day, "due": "", "next": ""} if a["status"] in (practice.TESTS, practice.TALKS) else {}
            store.update_app(app_id, waits, log="In their talent pool", day=day)
            said = "%s: noted that you are in their talent pool" % name
        else:
            store.update_app(app_id, {}, log=quote or "They wrote", day=day)
            said = "%s: noted in its history" % name
    return {"id": app_id, "new": new, "said": said + ("." if not said.endswith((".", "!")) else ""), "kind": kind, "back": back}


def _invited(a, test):
    return any((x.get("t") or "").startswith("Invited: " + small(test["name"])) for x in a.get("log") or [])


def _open(store, a, profile, day):
    """The kind of the test or interview that was still ahead on this day, as far as the app knows: with a date, or with an invitation in the history."""
    if a["status"] not in (practice.TESTS, practice.TALKS) or a.get("waits"):
        return ""
    now = practice.about(store, a, profile)
    return now["kind"] if (a["due"] >= day if a.get("due") else _invited(a, now)) else ""


def _remember(store, app_id, name, test, until):
    """A second invitation next to the one that has the plan: it becomes a task, so that nobody forgets it."""
    store.save_task({"title": "%s: %s, if it is not done yet" % (name, small(test["name"])), "app": app_id, "due": until, "kind": test["stage"]})
    return "The %s is on your to-do list until you tick it off" % small(test["name"])


def undo(store, saved):
    """Everything as it was before save()."""
    if saved["new"]:
        store.delete_app(saved["id"])
    else:
        store.put_back(saved["id"], saved["back"])


# ---------------------------------------------------------------- the inboxes
def addresses(profile):
    """The addresses that companies can write to: the main one first."""
    first = (profile.get("person") or {}).get("email") or ""
    return list(dict.fromkeys(x.lower() for x in [first] + [i.get("address") or "" for i in profile.get("inboxes") or []] if x))


def inboxes(store, profile=None):
    """What the page about emails shows: your inboxes with the day of your last look, and addresses on your CVs that are on none of your lists."""
    profile = profile or store.profile()
    own, seen, other = addresses(profile), store.state().get("inboxes") or {}, {}
    for cv in store.cvs():
        for x in ADDRESS.findall(assistant.cv_text(cv["path"])):
            other.setdefault(x.lower().strip("."), []).append(cv.get("label") or cv["name"])
    for x in profile.get("extra") or []:
        for y in ADDRESS.findall(str(x.get("value") or "")):
            other.setdefault(y.lower(), []).append("your profile")
    apps = [a for a in (store.app(i) for i in store.app_ids()) if a.get("status") in ("applied", practice.TESTS, practice.TALKS)]
    return {"main": (profile.get("person") or {}).get("email") or "", "how": [[k, v] for k, v in HOW.items()], "kinds": [[k, v] for k, v in KINDS.items()], "tests": [[k["id"], k["name"], k["stage"]] for k in practice.template()["kinds"]],
            "inboxes": [{"address": i["address"], "how": i.get("how") or "hand", "seen": seen.get(i["address"].lower(), ""), "apps": sum((a.get("inbox") or "").lower() == i["address"].lower() for a in apps)} for i in profile.get("inboxes") or []],
            "found": [{"address": k, "on": list(dict.fromkeys(v))} for k, v in other.items() if k not in own], "waiting": len(apps)}


def to_look(store, profile, apps):
    """The inboxes to look into today: nobody reads them for you, something waits for an answer, and your last look was days ago."""
    if not any(a.get("status") in ("applied", practice.TESTS, practice.TALKS) for a in apps):
        return []
    seen, limit = store.state().get("inboxes") or {}, (dt.date.fromisoformat(today()) - dt.timedelta(days=LOOK)).isoformat()
    return [i["address"] for i in profile.get("inboxes") or [] if (i.get("how") or "hand") == "hand" and seen.get(i["address"].lower(), "") <= limit]


def looked(store, address, day=None):
    """You looked into this inbox today, or on another day. "" takes the note away."""
    with store.lock:
        seen = dict(store.state().get("inboxes") or {})
        seen[str(address).lower()] = day if day == "" or is_date(day) else today()
        store.set_state(inboxes={k: v for k, v in seen.items() if v})
    return {"seen": seen}
