"""Reads a posting's text and says whether you can apply, with the reasons.

verdict "open":   the posting accepts your level and nothing in it rules you out
verdict "check":  something needs your eyes (a June start, a visa, no level stated)
verdict "closed": a hard requirement rules you out (PhD only, 6 months, citizens only)

The rules are regular expressions, so they are cautious: a posting is closed only for a clear
statement, and every reason is shown in the app next to a link to the posting.
"""
import datetime as dt
import re

from . import fields, places
from .util import fold, today as _today

MONTHS = {}
for _i, _names in enumerate(["january januar janvier gennaio ianuarie jan", "february februar fevrier febbraio februarie feb", "march marz maerz mars marzo martie mar",
                             "april avril aprile aprilie apr", "may mai maggio", "june juni juin giugno iunie jun", "july juli juillet luglio iulie jul",
                             "august aout agosto aug", "september septembre settembre septembrie sept sep", "october oktober octobre ottobre octombrie oct okt",
                             "november novembre noiembrie nov", "december dezember decembre dicembre decembrie dec dez"], 1):
    for _n in _names.split():
        MONTHS[_n] = _i
MONTH = r"(?:%s)" % "|".join(sorted(MONTHS, key=len, reverse=True))
NAMES = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
NUMBERS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
NUMBERS.update(zip("doua trei patru cinci sase sapte opt noua zece".split(), range(2, 11)))
WEEKS_PER_MONTH = 4.345

SOFT_HEAD = re.compile(r"prefer|nice[- ]to[- ]have|bonus|stand out|desirable|desired|advantage|extra credit|would be great|icing|von vorteil|"
                       r"wunschenswert|atout|serait un plus|\bplus\b|good to have|not required|avantaj|de preferat", re.I)
HARD_HEAD = re.compile(r"requir|qualif|minimum|must|who you|you are|you have|your profile|about you|profil|we expect|we.re looking|looking for|"
                       r"need to see|you.ll need|eligib|basic|chi sei|was du mitbringst|anforderung|cerint|candidat\w* ideal|ce (?:cautam|asteptam)|ne dorim|calificari", re.I)
SOFT = re.compile(r"\b(is|are|would be|considered|seen as) an? (\w+ )?(plus|advantage|asset|bonus)|\ba (strong |big |definite )?plus\b|nice[- ]to[- ]have|"
                  r"prefer(red|ably|ence)|ideally|desirable|beneficial|not (required|necessary|mandatory|needed)|is a bonus|von vorteil|wunschenswert|"
                  r"idealerweise|un plus|un atout|serait|bonus points|optional|(?:constituie|reprezinta|este|sunt|un|ca) (?:un |real |mare )*avantaj|de prefer(?:at|inta)|preferabil|"
                  r"nu (?:este|sunt) (?:necesar|obligatori)", re.I)

BACHELOR = re.compile(r"\bbachelor\w*|\bbsc\b|\bbeng\b|\bundergrad\w*|\blicent[ae]\b|\blicence\b|bac ?\+ ?3\b|\btriennale\b|"
                      r"\bbs\b(?=\s*(/|,|or|and|degree|in\b|student))|\bba\b(?=\s*/)|"
                      r"\bfreshm[ae]n\b|\bsophomores?\b|\brising (junior|senior)s?\b|\bjuniors?,? (or |and |/ ?)?seniors?\b|four[- ]year (degree|college|universit)|"
                      r"\bcollege (student|or graduate)|enrolled in college|\b(?:first|second|third|1st|2nd|3rd)[- ]year (?:university |college )?students?\b|"
                      r"\ban(?:ul|ii) (?:i{1,3}|iv|[1-4])\b(?!.{0,12}\bmaster)", re.I)
MASTER = re.compile(r"(?<!scrum )(?<!web)\bmaster(?:'?s|stud\w*|and\w*|ant\w*|anzi\w*|at\w*|program\w*)?\b(?! data| branch| class| plan\b| agreement| service| of cerem| key| schedule| node| record)|"
                    r"\bmsc\b|\bmeng\b|\bmtech\b|bac ?\+ ?[45]\b|\bmagistrale\b|\bpostgrad\w*|\bgraduate (student|degree|program|school)|ecole d.ing|"
                    r"\bms\b(?=\s*(/|,|or|and|degree|in\b|student)?\s*(phd|degree|in\b|student))", re.I)
PHD = re.compile(r"\bphd\w*|\bdoctora\w*|\bdphil\b", re.I)
STUDY = re.compile(r"pursu|enrol|student|studying|study|studies|degree|currently|candidate|obtain|complet|working toward|in the process|immatrikul|"
                   r"eingeschrieben|studium|studier|\betud|prepar|cursus|formation|\becole|iscritt|laurea|undergrad|universit|qualification|background|\bstudii\w*|\bfacultat|absolv|\bmasteran[dz]", re.I)
PURSUING = re.compile(r"pursu|enrol|student|studying|currently (in|a|an|doing|obtaining|completing)|in the process|working toward|immatrikul|eingeschrieben|"
                      r"studierst|studierende|\betudiant|iscritt|undergrad|candidate|in your .{0,20}year|\bmasteran[dz]\w*|\binscris\w*|\bin curs\b|\ban(?:ul|ii) (?:\w+ )?(?:terminal|universitar|de studi\w*|[iv]+\b|[1-6]\b)|\ban terminal", re.I)
NOT_LEVEL = re.compile(r"work(ing)? (closely |directly |side by side )?(with|alongside)|mentor|our (team|founders|engineers)|team of|founded|colleague|"
                       r"\$ ?\d|/ ?hr|per hour|hourly|salary|compensation|stipend|pay (range|rate)|\u20ac ?\d|chf ?\d|eur ?\d|pln|"
                       r"related field of|return offer|convert|after graduat|\bsalari\w*|\d (?:lei|ron)\b", re.I)
FINISHED = re.compile(r"hai conseguito|\blaureat[oi]\b|recent(ly)? graduat|abgeschlossenes (studium|bachelor|master)|have (already )?(completed|obtained|earned) (a|your|an) "
                      r"(bachelor|master|bsc|msc|university|degree)|(completed|finished|holds?|hold) (a |your )?(bachelor|bsc)('?s)?( degree)?|"
                      r"\babsolvent\w* (?:de |al |ai |a |cu )?(?:\w+ )?(?:studii|facultat|licent|universit)|\bstudii superioare|diploma de licenta", re.I)
FINAL = re.compile(r"final[- ]year|last year of (your|their|a|the)|end[- ]of[- ]stud|fin d.etudes|graduation (internship|project|assignment)|afstude\w+|abschlussarbeit|"
                   r"final (semester|stage) of|\bpfe\b|derniere annee|(bachelor|master)('?s)? thesis|masterarbeit|bachelorarbeit|\ban(?:ul)? terminal|\bultimul an\b|lucrar\w* de (?:licenta|disertatie|diploma)", re.I)
PENULTIMATE = re.compile(r"penultimate|penultimul an|second[- ]to[- ]last year|(?:one|1) year (left|remaining|before graduat)", re.I)
UNPAID = re.compile(r"\bunpaid\b|\bunbezahlt\w*|non[- ]remunere\w*|(internship|position|role) is (voluntary|not paid|not remunerated)|academic credit only|"
                    r"no (financial |monetary )?(compensation|remuneration) (is|will be)|non retribuito|\bneremunerat\w*|(?<!concediu )\bneplatit\w*", re.I)
PART = re.compile(r"\bpart[- ]time\b|\bteilzeit\b|working student|werkstudent\w*|temps partiel|"
                  r"\b(1\d|20|24)\s*(-\s*\d\d\s*)?(h|hours|hrs|std|stunden|heures|(?:de )?ore)\s*(/|per|a|pro|par|each|pe)?\s*(week|woche|semaine|wk|sapt\w*)|\bnorma (?:redusa|partiala)|\b[4-6]\s*(?:h|ore)\s*(?:/|pe)\s*zi\b", re.I)
FULL = re.compile(r"\bfull[- ]time\b|\bvollzeit\b|temps plein|\b(35|37|37\.5|38|40)\s*(h|hours|hrs|std|stunden|heures|(?:de )?ore)\b|\bnorma intreaga|\b8\s*(?:h|ore)\s*(?:/|pe)\s*zi\b", re.I)
CITIZEN = re.compile(r"\b(us|u\.s\.|united states|american) (citizen|person|national)|security clearance|\bitar\b|must be a (us|u\.s\.)|"
                     r"citizenship (is )?required|green card|lawful permanent resident", re.I)
CLEARANCE_OK = re.compile(r"not required|beneficial but|or (be )?eligib|regardless of|equal (employment )?opportunity|without regard|discriminat|veteran", re.I)
NO_SPONSOR = re.compile(r"(without|not require|no|nor|not need)[^.\n]{0,40}\bsponsorship|(unable|not able|cannot|can.t|won.t|will not|do(es)? not|don.t|not) (to )?"
                        r"(currently )?(offer|provide|sponsor|support)[^.\n]{0,40}(visa|sponsor|work (permit|authori))|sponsorship (is |will )?(not|unavailable|isn.t)", re.I)
SPONSORS = re.compile(r"(visa|immigration) sponsorship (is |will be |may be )?(available|offered|provided|possible)|\b(we|will|can|do|also|and|happy to|able to) (currently |also |gladly )?"
                      r"(sponsor|offer|provide|support|help with|assist with)[^.\n]{0,30}\b(visas?|sponsorship|work permits?)|sponsors? (your |work |j-?1 |student )*visas?", re.I)
RIGHT = re.compile(r"(authori[sz]ed|authori[sz]ation|right|eligib\w+|permit|permission|allowed|entitled) to (legally )?(live and )?work|"
                   r"work (permit|authori[sz]ation|visa)|visa sponsor|legally authori", re.I)
COUNTRY_UNI = re.compile(r"(enrol\w*|registered|student\w*|studying)[^.\n]{0,40}(at|in|with|of) (an? |the )?(accredited |recogni[sz]ed |local )?"
                         r"(us|u\.s\.|american|uk|british|canadian|indian|swiss|german|french|dutch|singapore|australian|chinese|israeli|irish|polish|spanish|italian|swedish|danish|norwegian|finnish|austrian|"
                         r"belgian|portuguese|czech|romanian|hungarian|greek|turkish|japanese|korean|brazilian|mexican|european|eu)( based|-based)? "
                         r"(universit|colleg|school|institution|higher)", re.I)
NATIONS = {"us": "US", "u.s.": "US", "american": "US", "uk": "UK", "british": "UK", "canadian": "Canada", "indian": "India", "swiss": "Switzerland", "german": "Germany", "french": "France", "dutch": "Netherlands",
           "singapore": "Singapore", "australian": "Australia", "chinese": "China", "israeli": "Israel", "irish": "Ireland", "polish": "Poland", "spanish": "Spain", "italian": "Italy", "swedish": "Sweden", "danish": "Denmark",
           "norwegian": "Norway", "finnish": "Finland", "austrian": "Austria", "belgian": "Belgium", "portuguese": "Portugal", "czech": "Czechia", "romanian": "Romania", "hungarian": "Hungary", "greek": "Greece",
           "turkish": "Turkey", "japanese": "Japan", "korean": "South Korea", "brazilian": "Brazil", "mexican": "Mexico", "european": "Europe", "eu": "EU"}
DEADLINE = re.compile(r"(deadline|apply (by|before|until|no later than)|applications? (close|due|are open until|open until|must be (submitted|received))|closing date|"
                      r"bewerbungsfrist|bewerbungsschluss|bis zum|date limite|avant le|submit[^.\n]{0,30}\bby|termen(?:ul)? limita|data limita|(?:aplic|inscri|candidat|depun|trimit)\w*[^.\n]{0,60}\bpana\b)", re.I)
PAY = re.compile(r"(?:(?:\u20ac|\$|\u00a3|chf|eur|euro|gbp|usd|pln|sek|dkk|\bron)\s?\d[\d.,' ]*\d?k?|\d[\d.,' ]*\d\s?(?:de )?(?:\u20ac|chf|euros?|eur|gbp|usd|pln|zl|sek|dkk|\u00a3|ron\b|lei\b))"
                 r"(?:\s*(?:-|\u2013|to|bis|and)\s*(?:\u20ac|\$|\u00a3|chf|eur|pln)?\s?\d[\d.,' ]*\d?k?)?"
                 r"(?:\s*(?:gross|brut|brutto|net|before tax)\w*)?"
                 r"(?:\s*(?:/|per|a|an|pro|par|je|each|pe)\s*(?:hour|hr|h\b|month|mo\b|week|year|annum|monat|mois|stunde|heure|day|luna|ora\b))?", re.I)

LANGUAGES = {
    "German": r"german[ae]?|deutsch\w*", "French": r"french|francais\w*|franzosisch\w*|francez[ae]", "Italian": r"italian\w*", "Spanish": r"spanish|espanol\w*|spanisch\w*|spaniol[ae]",
    "Dutch": r"dutch|nederlands\w*|niederlandisch\w*|olandez[ae]|neerlandez[ae]", "Polish": r"polish(?! your| up| and| the)|polonez[ae]", "Swedish": r"swedish", "Danish": r"danish", "Czech": r"czech(?! rep)",
    "Hebrew": r"hebrew", "Japanese": r"japanese", "Mandarin": r"mandarin|chinese", "Portuguese": r"portuguese", "Norwegian": r"norwegian", "Finnish": r"finnish",
    "English": r"english|englisch\w*|anglais\w*|inglese|ingles|englez[ae]", "Romanian": r"romanian|limb(?:a|ii) roman[ae]", "Hungarian": r"hungarian|maghiar[ae]", "Greek": r"greek", "Turkish": r"turkish", "Korean": r"korean", "Arabic": r"arabic", "Russian": r"russian",
    "Ukrainian": r"ukrainian", "Bulgarian": r"bulgarian", "Croatian": r"croatian", "Serbian": r"serbian", "Slovak": r"slovak(?! rep)", "Slovenian": r"slovenian?", "Estonian": r"estonian", "Latvian": r"latvian",
    "Lithuanian": r"lithuanian", "Icelandic": r"icelandic", "Hindi": r"hindi", "Vietnamese": r"vietnamese", "Thai": r"thai", "Catalan": r"catalan",
}
BEGINNER = re.compile(r"\ba[12]\b|basic|beginner|elementary|little|anfanger|debutant", re.I)
FLUENT = (r"fluen\w*|proficien\w*|native|mother tongue|business[- ]level|professional (level|working)|excellent|very good|strong|good|c1|c2|b2|"
          r"fliessend\w*|verhandlungssicher\w*|sehr gute|gute|courant\w*|maitris\w*|required|mandatory|must|speak\w*|command|knowledge|in wort und schrift|"
          r"erforderlich|kenntnisse|sprachkenntnisse|bilingual|avansat\w*|cunostint\w*|cunoas\w*|cunoscator\w*|nivel|bun[ae]?|vorbi\w*|stapan\w*|nativ\w*")
STOPWORDS = {
    "English": "the and of to you with for our we in are your will".split(), "German": "und der die das mit fur wir du ist im eine den zu".split(),
    "French": "et les des vous nous pour dans une est avec sur votre".split(), "Italian": "di che per con una sono nel della dei tuo".split(),
    "Spanish": "los las para con una del que por nuestro tu".split(), "Dutch": "het een van en je met voor wij zijn bij".split(),
    "Polish": "oraz jest sie na do nie dla praca masz".split(), "Swedish": "och att som du vi med ar har till".split(),
    "Danish": "og er til af det som vores dig jobbet".split(), "Norwegian": "og er til av det som vi deg jobben".split(), "Finnish": "ja on olet sinulla seka meilla tyon".split(),
    "Portuguese": "que para com uma nao voce em dos nossa seu".split(), "Romanian": "si pentru din sau este care cu sunt la".split(), "Czech": "nebo jsme pro se na ve prace nabizime mas".split(),
    "Hungarian": "es az hogy vagy egy nem munka".split(),
}


def _tidy(text):
    text = (text or "").replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    for a, b in ((r"\bPh\.?\s?D\.?(?=\W|$)", "PhD"), (r"\bB\.\s?Sc\b\.?", "BSc"), (r"\bM\.\s?Sc\b\.?", "MSc"), (r"\bB\.\s?S\.", "BS"), (r"\bM\.\s?S\.", "MS"),
                 (r"\bB\.\s?Eng\b\.?", "BEng"), (r"\bM\.\s?Eng\b\.?", "MEng"), (r"\bM\.\s?Tech\b\.?", "MTech"), (r"\be\.\s?g\.", "eg"), (r"\bi\.\s?e\.", "ie"),
                 (r"\bU\.\s?S\.(\s?A\.)?", "US"), (r"\bU\.\s?K\.", "UK"), (r"\betc\.", "etc"), (r"\bmin\.", "min"), (r"\bz\.\s?B\.", "zB")):
        text = re.sub(a, b, text)
    return text


def sentences(text):
    """[(sentence, soft)]: soft sentences sit under a "nice to have" heading or say so themselves."""
    out, soft_section = [], False
    for line in _tidy(text).split("\n"):
        line = line.strip(" \t-*\u2022\u00b7\u25cf\u2013")
        if not line:
            continue
        low = fold(line)
        if len(line) < 70 and (line.endswith(":") or not re.search(r"[.!?;]$", line)):
            if SOFT_HEAD.search(low) and not re.search(r"\d", low):
                soft_section = len(low.split()) <= 9
            elif HARD_HEAD.search(low) and len(low.split()) <= 9:
                soft_section = False
        for s in re.split(r"(?<=[.!?;])\s+(?=[A-Z0-9\"'(\u00c0-\u00de\u0102\u0218\u021a\u015e\u0162])", line):
            if s.strip():
                out.append((s.strip(), soft_section or bool(SOFT.search(fold(s)))))
    return out


def _cut(s, limit=170):
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= limit else s[:limit].rsplit(" ", 1)[0] + "\u2026"


# ---------------------------------------------------------------- facts
# "Students in their final year or in a master's programme": the first half are bachelor's students.
FINAL_OR_MASTER = re.compile(r"(?:final[- ]year|last year|\ban(?:ul)? terminal|ultimul an)(?:(?!\bof (?:an? |your |their |the )?master|\bde master)[^.;]){0,40}\b(?:or|sau)\b[^.;]{0,30}\bmaster", re.I)
# A thesis that you may write there is no condition, and work "alongside your final year" is an offer.
MAY_WRITE = re.compile(r"\b(?:alongside|parallel to|next to)\b[^.;]{0,20}\b(?:final|last) year|\b(?:can|could|may|possib\w*|opportunit\w*|option\w*|poti|optional\w*)\b[^.;]{0,80}(?:thesis|arbeit|licenta|disertati)|(?:thesis|arbeit|licenta|disertati)\w*[^.;]{0,40}\b(?:possible|optional)", re.I)


# "You are a student or recently graduated": no level, but no doubt either.
ANY_STUDENT = re.compile(r"\b(?:enrolled|studying)\b[^.;]{0,50}\b(?:universit|college|degree|higher education)|\bpursuing (?:an? |your )?(?:\w+ ){0,2}degree\b|\b(?:esti|sunteti|fii) student|"
                         r"\bstudent\w*(?: ?\(?/?[aei]+\)?)?(?:,| sau| ori| /) (?:\w+ )?absolvent|\bstudent\w*(?: ?\(?/?[aei]+\)?)? (?:la|in|al|ai) (?:o |un )?(?:\w+ )?(?:facult|universit|an\b|anul|anii)", re.I)


def levels(sents):
    """({'bachelor','master','phd'} accepted, the sentence that says so)."""
    primary, other = [], []
    for s, soft in sents:
        low = fold(s)
        if soft and not PURSUING.search(low):
            continue
        found = {n for n, rx in (("bachelor", BACHELOR), ("master", MASTER), ("phd", PHD)) if rx.search(low)}
        if not found or not STUDY.search(low) or NOT_LEVEL.search(low):
            continue
        if re.search(r"or (higher|above|equivalent)|and above", low) and "bachelor" in found:
            found |= {"master", "phd"}
        if "master" in found and FINAL_OR_MASTER.search(low):
            found.add("bachelor")
        (primary if PURSUING.search(low) else other).append((found, s))
    chosen = primary or other
    accepted = set().union(*[f for f, _ in chosen]) if chosen else set()
    return accepted, (chosen[0][1] if chosen else "")


DURATION = re.compile(r"(?P<pre>(?:at least|min(?:imum)?(?:\s+\w+){0,2}?(?:\s+(?:of|is))?|mindestens|au moins|almeno|minim\w*(?: de)?|cel putin|up to|max(?:imum)?(?: of)?|maxim\w*(?: de)?|bis zu|jusqu.a|pana la)\s*:?\s*(?:a\s)?)?"
                      r"\b(?P<a>\d{1,2})\s*(?P<plus>\+)?(?:\s*(?:-|\u2013|\u2014|to|or|bis|a|/|and|sau|si)\s*(?P<b>\d{1,2}))?\s*(?P<plus2>\+)?[\s-]*(?:de\s+)?"
                      r"(?P<u>months?|monat\w*|mois|mesi|weeks?|woch\w*|semaines?|mos?\b|lun[ai]\b|saptaman\w*)", re.I)
DUR_CONTEXT = re.compile(r"intern|praktik|\bstage|stagi|placement|duration|dauer|duree|period|program|commit|availab|length|full[- ]time|vollzeit|minimum|at least|"
                         r"mindestens|contract|verfugbar|durata|fellowship|residency|\bstart|summer|consecutive|perioad|practica|minim|cel putin|norma intreaga", re.I)
DUR_NOISE = re.compile(r"experience|within|first \d|every \d|last \d|past \d|previous|notice|hear back|respon|vest|parental|\bleave\b|vacation|holiday|probation|"
                       r"runway|\bago\b|in just|roadmap|\bold\b|before|return offer|full[- ]time offer|look back|months later|review|paid time|days off|growth|raised|"
                       r"since|graduat\w* (within|in the)|on[- ]?site week|enrol\w* for|remaining|after (?:\w+ing )?(?:the|this|your) (?:internship|programme?)|(?:months?|weeks?) (?:per|a|each|every) year|experient|vechime|\bproba\b|concediu|\bultimele\b", re.I)
# "Gain experience in our programme (duration of 6 months)": what stands right before the number counts more than the rest.
DUR_SAID = re.compile(r"\b(?:duration|length|dauer|duree|durata|perioada)\b([^.;\d]{0,25})$", re.I)


def duration(sents):
    """(min_weeks, wording, sentence) of the shortest internship the posting offers, or None.

    An explicit minimum ("at least 4 months") counts before a plain length ("a 6-month internship"),
    and a plain length before an upper limit ("up to 12 months").
    """
    found = {"least": [], "plain": [], "most": []}
    for s, soft in sents:
        low = fold(s)
        low = re.sub(r"\b(%s)\b(?=[\s-]*(?:\(\d+\)\s*)?(?:to |or |- ?)?(?:\w+[\s-])?(?:month|week|luni\b|saptaman))" % "|".join(NUMBERS), lambda m: str(NUMBERS[m.group(1)]), low)
        low = re.sub(r"(\d)\s*\((\d+)\)", r"\1", low)
        noise = DUR_NOISE.search(low)
        if not DUR_CONTEXT.search(low):
            continue
        for m in DURATION.finditer(low):
            said = DUR_SAID.search(low[:m.start()]) if noise else None
            if noise and (not said or DUR_NOISE.search(said.group(1))):
                continue
            weekly = bool(re.match(r"w|s", m.group("u")))
            unit = 1 if weekly else WEEKS_PER_MONTH
            a, b = int(m.group("a")), int(m.group("b") or m.group("a"))
            if (weekly and not 4 <= a <= 60) or (not weekly and not 1 <= a <= 24):
                continue
            pre, name = m.group("pre") or "", "weeks" if weekly else "months"
            if re.match(r"up|max|bis zu|jusqu|pana", pre):
                found["most"].append((0, "up to %d %s" % (a, name), s))
            elif pre or m.group("plus") or m.group("plus2"):
                found["least"].append((a * unit, "at least %d %s" % (a, name), s))
            else:
                found["plain"].append((a * unit, "%d to %d %s" % (a, b, name) if b > a else "%d %s" % (a, name if a > 1 else name[:-1]), s))
    for kind in ("least", "plain", "most"):
        if found[kind]:
            return min(found[kind], key=lambda x: x[0])
    return None


def _date(month, year, last=False):
    first = dt.date(year, month, 1)
    if not last:
        return first
    return (dt.date(year + (month == 12), month % 12 + 1, 1)) - dt.timedelta(days=1)


RANGE = re.compile(r"\b(%s)\b\.?(?:\s+\d{1,2}(?:st|nd|rd|th)?\b)?(?:,?\s*(20\d\d))?\s*(?:-|\u2013|\u2014|to|through|thru|until|till|and|bis|a|au|pana (?:in|la)|si|/)\s*(?:the\s|end of\s|late\s|early\s|mid[- ])?"
                   r"(?:\d{1,2}(?:st|nd|rd|th)?\s+)?(%s)\b\.?(?:\s+\d{1,2}(?:st|nd|rd|th)?\b)?(?:,?\s*(20\d\d))?" % (MONTH, MONTH), re.I)
START = re.compile(r"(?:start(?:s|ing)?(?: date| dates| on| in| from| as of| around| by|:)*|begin(?:s|ning)?(?: in| on)?|commenc\w+(?: in| on)?|beginn\w*:?(?: ab| im| zum)?|"
                   r"startdatum:?|debut\w*:?(?: en| a partir de)?|a partir de|a compter de|incep\w*(?: cu| din| de la)?|din|ab(?: sofort oder)?|from|as of|kick(?:s|ing)?[- ]?off(?: in)?)\s*:?\s*(?:early |mid[- ]|late |the |around |of |in )*"
                   r"(?:\d{1,2}(?:st|nd|rd|th|\.)?\s+(?:of )?)?\b(%s)\b\.?(?:\s+\d{1,2}(?:st|nd|rd|th)?\b)?(?:,?\s*(20\d\d))?" % MONTH, re.I)
DATE_CONTEXT = re.compile(r"intern|praktik|\bstage|stagi|program|start|begin|summer|placement|availab|period|duration|dates|week|month|full[- ]time|fellowship|perioad|practica|incep|durat|disponib|desfas", re.I)
DATE_NOISE = re.compile(r"appl(y|ication)|review|interview|hiring|graduat|deadline|founded|raised|since|series [a-e]\b|launched|recruit|rolling|posted|closed? on|bewerb|candidature|"
                        r"\bsupport from\b|academic year|aplic|inscri|candidat|interviu|recrutar|absolv|termen|fondat|infiint|\bmerg(?:e[sd]?|er|ing)\b|acqui[rs]|fuzion", re.I)


def dates(sents, season):
    """{'range': (start, end, wording)} or {'start': (date, wording, year_given)} or {}."""
    found = {}
    for s, soft in sents:
        low = fold(s)
        if not DATE_CONTEXT.search(low) or DATE_NOISE.search(low):
            continue
        for m in RANGE.finditer(low):
            a, b = MONTHS[m.group(1)], MONTHS[m.group(3)]
            y2 = int(m.group(4) or m.group(2) or season)
            y1 = int(m.group(2) or (y2 if a <= b else y2 - 1))
            if a == b or not season - 1 <= y1 <= season + 2:
                continue
            if (b - a) % 12 == 1:  # "May/June start dates"
                found.setdefault("start", (_date(b, y2), "%s or %s" % (NAMES[a], NAMES[b]), bool(m.group(2) or m.group(4)), s))
                continue
            found.setdefault("range", (_date(a, y1), _date(b, y2, True), "%s to %s" % (NAMES[a], NAMES[b]), s))
        for m in START.finditer(low):
            y = int(m.group(2) or season)
            if season - 2 <= y <= season + 2:
                found.setdefault("start", (_date(MONTHS[m.group(1)], y), "%s%s" % (NAMES[MONTHS[m.group(1)]], " %d" % y if m.group(2) else ""), bool(m.group(2)), s))
    return found


GRADUATING = re.compile(r"\bgraduat(ing|ion)\b|\bgraduate (in|by|between|from|no|on|with a)\b|\bgraduate:")
SEASONS = {"winter": 1, "spring": 4, "summer": 7, "fall": 10, "autumn": 10}
# "Students graduating in 2030 or later are not eligible": the date is the one of those who may not apply.
NOT_THEM = re.compile(r"\b(?:not|cannot|can.?t|aren.?t|unable|no longer)\b[^.;]{0,30}\b(?:eligible|apply|consider\w*|accept\w*|qualif\w*|suitable)\b|\bineligible\b")


def _months_on(month, n):
    n += month[0] * 12 + month[1] - 1
    return n // 12, n % 12 + 1


def graduation_window(sents):
    """((year, month) earliest, latest, sentence) that the posting asks for, or None."""
    for s, soft in sents:
        low = fold(s)
        if not GRADUATING.search(low) or soft or re.search(r"recent(ly)? graduat|graduate (program|school|degree|student)|undergraduate(?!.*graduat\w* (date|in|between|by))|"
                                                     r"after graduation|post[- ]graduat|new grad", low):
            continue
        points = []
        for m in re.finditer(r"(?:\b(%s|winter|spring|summer|fall|autumn)\b\.?(?:\s*/\s*\w+)?(?:\s+of)?[\s,]*)?\b(20[2-3]\d)\b" % MONTH, low):
            w, y = m.group(1), int(m.group(2))
            if w in SEASONS:
                points.append(((y, max(1, SEASONS[w] - 2)), (y, SEASONS[w] + 2)))
            elif w:
                points.append(((y, MONTHS[w]), (y, MONTHS[w])))
            else:
                points.append(((y, 1), (y, 12)))
        if not points:
            continue
        lo, hi = min(p[0] for p in points), max(p[1] for p in points)
        if NOT_THEM.search(low):
            if re.search(r"or (later|after|beyond|onwards?)|\bonwards?\b", low):
                lo, hi = (2000, 1), _months_on(lo, -1)
            elif re.search(r"or (earlier|before)\b", low):
                lo, hi = _months_on(hi, 1), (2099, 12)
            elif re.search(r"\bafter\b", low):
                lo = (2000, 1)
            elif re.search(r"\bbefore\b", low):
                hi = (2099, 12)
            else:
                continue
        elif re.search(r"or (later|after|beyond|onwards?)|no earlier than|after|\bonwards?\b|\+", low):
            hi = (2099, 12)
        elif re.search(r"or (earlier|before)|no later than|\bbefore\b|\bby\b", low) and len(points) == 1:
            lo = (2000, 1)
        return lo, hi, s
    return None


def required_languages(sents, known):
    """Languages the posting demands and you do not list: [(name, sentence)]."""
    out = []
    for s, soft in sents:
        low = fold(s)
        if soft or len(low) > 400:
            continue
        named = {n for n, rx in LANGUAGES.items() if re.search(r"\b(?:%s)\b" % rx, low)}
        if not named or not re.search(r"\b(?:%s)\b" % FLUENT, low):
            continue
        for name in sorted(named - known):
            rx = LANGUAGES[name]
            if re.search(r"\b(?:%s)\b[^.;]{0,40}\b(?:plus|asset|advantage|bonus|nice|not required|not necessary|optional|helpful)" % rx, low):
                continue
            if re.search(r"\b(?:or|oder|ou|and/or|/)\s+(?:\w+\s+){0,2}(?:%s)\b|\b(?:%s)\b\s*(?:,|/|\bor\b|\boder\b|\bou\b)" % (rx, rx), low) and named & known \
                    and re.search(r"\bor\b|\boder\b|\bou\b|/", low) and not re.search(r"\band\b(?!/or)|\bund\b|\bet\b", low):
                continue
            if re.search(r"(?:speaking|knowledge of|no) (?:%s) is not|not (?:need|have) to speak" % rx, low):
                continue
            if name not in [n for n, _ in out]:
                out.append((name, s))
    return out


def written_in(text):
    words = re.findall(r"[a-z]+", fold(text)[:6000])
    if len(words) < 60:
        return "English"
    counts = {lang: sum(words.count(w) for w in ws) for lang, ws in STOPWORDS.items()}
    top = max(counts, key=counts.get)
    return top if counts[top] > 1.5 * counts["English"] else "English"


def find_deadline(sents, today):
    for s, soft in sents:
        low = fold(s)
        if not DEADLINE.search(low):
            continue
        for rx, order in ((r"\b(\d{1,2})(?:st|nd|rd|th|\.)?\s+(?:of\s+)?(%s)\b\.?,?\s*(20\d\d)?" % MONTH, "dmy"), (r"\b(%s)\b\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b,?\s*(20\d\d)?" % MONTH, "mdy"),
                          (r"\b(\d{1,2})[./](\d{1,2})[./](20\d\d)\b", "num"), (r"\b(20\d\d)-(\d\d)-(\d\d)\b", "iso")):
            m = re.search(rx, low)
            if not m:
                continue
            g = m.groups()
            try:
                if order == "dmy":
                    d, mo, y = int(g[0]), MONTHS[g[1]], g[2]
                elif order == "mdy":
                    d, mo, y = int(g[1]), MONTHS[g[0]], g[2]
                elif order == "num":
                    d, mo, y = int(g[0]), int(g[1]), g[2]
                else:
                    y, mo, d = g[0], int(g[1]), int(g[2])
                year = int(y) if y else today.year
                when = dt.date(year, mo, d)
                if not y and when < today - dt.timedelta(days=60):
                    when = dt.date(year + 1, mo, d)
                return when.isoformat()
            except (ValueError, KeyError):
                continue
    return ""


# Money, but not the pay. The last of these words before an amount says what it is, otherwise what follows it at once.
EXTRA = re.compile(r"(?P<extra>meal|lunch|voucher|ticket|tichet|\bbon(?:uri)?\b|vacation|vacant|referral|recomandare|\bprima de\b)|salar|\bpay|\bpaid|wage|compensat|stipend|remunerat|gehalt|lohn|vergut|retribu|gratific", re.I)


def _extra(text, m):
    before = list(EXTRA.finditer(fold(text[max(0, m.start() - 50):m.start()])))
    behind = EXTRA.search(re.split(r"[,;+&]|\b(?:and|plus|si|und|et|cu|with)\b", fold(text[m.end():m.end() + 25]))[0])
    said = before[-1] if before else behind
    return bool(said and said.group("extra"))


def find_pay(sents):
    for s, _ in sents:
        low = fold(s)
        if not re.search(r"salary|pay|compens|stipend|remunerat|allowance|gratification|vergut|gehalt|wage|gross|brut|/ ?h|per (hour|month)|a month|hourly|retribu|lohn|salari|\d (?:de )?(?:lei|ron)\b", low):
            continue
        if re.search(r"raised|series [a-f]\b|valuation|funding|revenue|million|billion|\bbn\b|budget|referral|\d ?m\b", low):
            continue
        # fold() keeps the currency signs, so the wording can be shown as it is
        for where in (s, low):
            for m in PAY.finditer(where):
                if re.search(r"\d{2}", m.group(0)) and not _extra(where, m):
                    return re.sub(r"\s+", " ", m.group(0)).strip(" ,.")
    return ""


def known_languages(profile):
    """The languages you speak well enough for work. "German (A2)" in your profile does not count."""
    out = {"English"}
    for x in profile.get("languages") or []:
        low = fold(str(x))
        if BEGINNER.search(low):
            continue
        out |= {n for n, rx in LANGUAGES.items() if re.search(r"\b(?:%s)\b" % rx, low)} or {str(x).strip().title()}
    return out


# ---------------------------------------------------------------- verdict
def _level_words(levels_):
    order = [x for x in ("bachelor", "master", "phd") if x in levels_]
    names = {"bachelor": "bachelor's", "master": "master's", "phd": "PhD"}
    words = [names[x] for x in order]
    return " or ".join([", ".join(words[:-1]), words[-1]] if len(words) > 1 else words)


def judge(text, profile, region="", title="", today=None):
    """{'verdict', 'why': [...], 'facts': {...}, 'quote'} for a posting's text. region: its country, or a place of your list."""
    now = dt.date.fromisoformat(today or _today())
    studies, avail, search = profile.get("studies") or {}, profile.get("available") or {}, profile.get("search") or {}
    level = (studies.get("level") or "bachelor").lower()
    season = fields.season(search) or fields.next_season(now)
    kinds, known = fields.positions(search), known_languages(profile)
    sents = sentences((title + "\n" if title else "") + (text or ""))
    closed, check, good, facts, quotes, visa = [], [], [], {}, {}, False

    def stop(reason, s=""):
        closed.append(reason)
        quotes.setdefault("closed", _cut(s))

    def ask(reason, s=""):
        check.append(reason)
        quotes.setdefault("check", _cut(s))

    # who can apply
    accepted, s = levels(sents)
    name = fold(_tidy(title))
    if PHD.search(name) and not (BACHELOR.search(name) or MASTER.search(name)):
        accepted, s = {"phd"}, title
    elif re.search(r"\bmaster'?s\b|\bmsc\b", name) and not (BACHELOR.search(name) or re.search(r"\bor\b|/", name)):
        accepted, s = {"master"}, title
    whole = fold(" ".join(x for x, _ in sents))
    if accepted:
        facts["Level"] = (_level_words(accepted) + " students").replace("phd", "PhD")
        if level in accepted:
            good.append("Open to %s students" % _level_words({level}))
        elif level == "bachelor":
            stop("For %s students only" % _level_words(accepted), s)
        elif level == "master" and "bachelor" in accepted:
            ask("Aimed at bachelor's students", s)
        elif level == "phd" and "master" in accepted:
            ask("Aimed at %s students" % _level_words(accepted), s)
        else:
            stop("For %s students only" % _level_words(accepted), s)
    elif any(not soft and ANY_STUDENT.search(fold(x)) and not NOT_LEVEL.search(fold(x)) for x, soft in sents):
        good.append("Open to students, no level is named")
    done = next((x for x, soft in sents if not soft and FINISHED.search(fold(x)) and not PURSUING.search(fold(x))), "")
    if done and level not in accepted and "graduate" not in kinds:
        ask("They seem to want a finished degree", done)
    year, years = studies.get("year"), studies.get("years")
    final = next((x for x, soft in sents if not soft and FINAL.search(fold(x)) and not PENULTIMATE.search(fold(x)) and not MAY_WRITE.search(fold(x))), "")
    if final and year and years and int(year) < int(years) and "thesis" not in kinds and not re.search(r"\bor\b.{0,40}(penultimate|second|2nd|any year)|\ban(?:ul|ii) (?:de studi\w* )?(?:i{1,3}|[1-3])\b", fold(final)):
        if re.search(r"end[- ]of[- ]stud|fin d.etudes|thesis|afstude|abschluss|masterarbeit|bachelorarbeit|\bpfe\b|graduation (internship|project|assignment)", fold(final)) \
                and re.search(r"\bor\b|\boder\b|\bou\b", fold(final)):
            ask("Mentions a final-year or thesis project", final)
        else:
            stop("For final-year students", final)
    elif PENULTIMATE.search(whole) and year and years and int(years) - int(year) == 1:
        good.append("Wants penultimate-year students, which you are")
    window = graduation_window(sents)
    grad = re.match(r"^(\d{4})-(\d{2})", studies.get("graduation") or "")
    if window and grad:
        g = (int(grad.group(1)), int(grad.group(2)))
        lo, hi, s = window
        words = "%s %d" % (NAMES[lo[1]], lo[0]) if lo[0] > 2000 else ""
        if hi[0] == 2099:
            words += " or later"
        elif lo != hi:
            words = ("up to %s %d" if not words else words + " to %s %d") % (NAMES[hi[1]], hi[0])
        facts["Graduation"] = words
        months_off = max((lo[0] - g[0]) * 12 + lo[1] - g[1], (g[0] - hi[0]) * 12 + g[1] - hi[1])
        reason = "Wants graduation %s; yours is %s %d" % (words, NAMES[g[1]], g[0])
        if months_off <= 0:
            good.append("Your graduation date fits")
        elif months_off <= 2:
            ask(reason + ", so ask", s)
        else:
            stop(reason, s)

    # when and how long
    start_free = dt.date.fromisoformat(avail["from"]) if avail.get("from") else None
    end_free = dt.date.fromisoformat(avail["to"]) if avail.get("to") else None
    free_weeks = ((end_free - start_free).days + 1) / 7 if start_free and end_free else None
    length = duration(sents)
    need = 10
    if length:
        lo, wording, s = length
        facts["Length"] = wording
        need = lo or need
        if free_weeks and lo > free_weeks + 1.2:
            stop("%s %s; you are free for %d weeks" % ("Needs" if wording.startswith("at") else "Takes", wording, int(free_weeks)), s)
    when = dates(sents, season)
    if "range" in when and start_free:
        a, b, wording, s = when["range"]
        facts["Dates"] = wording
        overlap = (min(b, end_free) - max(a, start_free)).days / 7
        if str(season) in title and b.year < season:
            ask("The dates in the text are from %d" % b.year, s)
        elif not length and (b - a).days > 150 and (start_free - a).days > 45:
            ask("Runs %s; you are free from %d %s" % (wording, start_free.day, NAMES[start_free.month]), s)
        elif overlap < min(need, 10) - 1.2:
            if overlap >= 4:
                ask("Runs %s; you are free from %d %s" % (wording, start_free.day, NAMES[start_free.month]), s)
            elif (b - a).days >= 45:
                stop("Runs %s %d" % (wording, b.year), s)
    elif "start" in when and start_free:
        d, wording, year_given, s = when["start"]
        facts["Start"] = wording
        early = (start_free.year - d.year) * 12 + start_free.month - d.month
        late = (d.year - end_free.year) * 12 + d.month - end_free.month
        if d < now - dt.timedelta(days=31) and year_given:
            stop("Started in %s" % wording, s)
        elif early >= 3 and year_given:
            stop("Starts in %s" % wording, s)
        elif early >= 1:
            ask("Starts in %s; you are free from %d %s" % (wording, start_free.day, NAMES[start_free.month]), s)
        elif late >= 0 and year_given:
            stop("Starts in %s, after your free months" % wording, s)
    part = next((x for x, soft in sents if not soft and PART.search(fold(x))), "")
    if part and not FULL.search(whole) and "working_student" not in kinds:
        ask("Part-time work next to your studies", part)

    # money
    unpaid = next((x for x, _ in sents if UNPAID.search(fold(x))), "")
    if unpaid and search.get("paid_only", True):
        stop("Unpaid", unpaid)
    pay = find_pay(sents)
    if pay:
        facts["Pay"] = pay

    # languages
    missing = required_languages(sents, known)
    for name, s in missing[:2]:
        stop("Requires %s" % name, s)
    own = written_in(text)
    if own not in known and own not in [n for n, _ in missing]:
        ask("The posting is in %s, so they may expect it" % own)

    # permission to work
    can_work = places.rights(profile, region)["ok"]
    citizen = next((x for x, soft in sents if not soft and CITIZEN.search(fold(x)) and not CLEARANCE_OK.search(fold(x))), "")
    if citizen and region in ("US", "Remote", "Other", "North America", "") and not places.rights(profile, "US")["ok"]:
        stop("US citizens or permanent residents only", citizen)
    if can_work is False:
        # "without sponsorship for an export licence" is about technology, not about visas
        sponsor = next((x for x, soft in sents if NO_SPONSOR.search(fold(x)) and not re.search(r"export|\bnot\b[^.]{0,20}(limited|restrict)", fold(x))), "")
        right = next((x for x, soft in sents if not soft and RIGHT.search(fold(x)) and not CLEARANCE_OK.search(fold(x))), "")
        where = places.in_text(region)
        if sponsor:
            stop("No visa sponsorship, and you would need a visa for %s" % where, sponsor)
        elif right:
            visa = True
            ask("Asks for the right to work in %s: check that they sponsor interns" % where, right)
        elif any(SPONSORS.search(fold(x)) for x, _ in sents):
            good.append("They sponsor visas for %s" % where)
        else:
            visa = True
            ask("You would need a visa for %s, and the posting does not say that they sponsor" % where)
    uni = next((x for x, soft in sents if not soft and COUNTRY_UNI.search(fold(x))), "")
    if uni:
        nation = COUNTRY_UNI.search(fold(uni)).group(5)
        there, home = NATIONS[nation], places.canonical(studies.get("country") or (profile.get("person") or {}).get("country"))
        if not home or home not in (there,) + tuple(places.GROUPS.get(there, ())):
            (stop if home else ask)("Only for students at %s universities" % {"us": "US", "u.s.": "US", "uk": "UK", "eu": "EU"}.get(nation, nation.title()), uni)

    until = find_deadline(sents, now)
    if until:
        facts["Deadline"] = until
        if until < now.isoformat():
            stop("The deadline has passed", "")
    if closed:
        verdict, why = "closed", closed
    elif check:
        silent = [] if accepted or good else ["The posting does not say which students can apply"]
        verdict, why = "check", check + silent + good
    elif accepted or good:
        verdict, why = "open", good
    else:
        verdict, why = "check", ["The posting does not say which students can apply"]
    out = {"verdict": verdict, "why": list(dict.fromkeys(why))[:4], "facts": facts, "quote": quotes.get(verdict, ""), "checked": now.isoformat()}
    if verdict == "check":
        out["asks"] = max(1, len(set(check)))
        if visa:
            out["visa"] = True
    return out
