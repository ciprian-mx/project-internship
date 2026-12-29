"""What kind of work, what kind of position and what time of the year: the choices of My search, and how titles show them.

A field has two patterns: one that finds it in a title, and one with the words that rule a title out for everybody who
did not choose the field. That is why "Sales Engineer Intern" is no software job, and why somebody who looks for sales
jobs finds it. Fields without a level count as "no"; when nothing is chosen at all, every kind of work is welcome.
"""
import datetime as dt
import re

from .util import fold

# key, name, words that find it in a title, words that rule the title out for others
FIELDS = [
    ("ml", "Machine learning and AI",
     r"machine learning|\bml\b|deep learning|\bnlp\b|\bllms?\b|language model|computer vision|reinforcement learning|perception|mlops|ml infra|"
     r"research engineer|artificial intelligence|\bai (engineer|developer|software|research|scientist|systems|infrastructure|platform|compiler|agents?|product engineer)|"
     r"\bai ?/ ?ml\b|(software|research|ml) engineer.{0,20}\bai\b|\bai\b.{0,25}(engineer|developer|software)|"
     r"\b(applied|generative|gen|agentic|conversational) ?ai\b|\bai (intern|trainee|working student|werkstudent|praktik|stag)|\b(intern|internship|trainee|praktikum|stage)\W{1,4}ai\b", ""),
    ("research", "Research", r"research|forschung|applied scientist|scientist intern|recherche|ricerca|investigaci[oó]n", ""),
    ("data", "Data and analytics", r"data scien|data analy|analytics|data engineer|quant|\bdata intern|business intelligence|\bbi (analyst|intern|developer)|statisti", ""),
    ("software", "Software",
     r"software|\bswe\b|\bsde\b|developer|entwickl|engineer|backend|back-end|frontend|front-end|full[- ]?stack|infrastructure|platform|systems|distributed|"
     r"compiler|cloud|devops|programm|d[ée]veloppeu|informati[ck]|\bqa\b|web dev|mobile dev", ""),
    ("security", "Cyber security", r"security|\bcyber|penetration test|threat|cryptograph|\bsoc analyst|malware|forensic", r"physical security|security (guard|officer)"),
    ("hardware", "Electronics and hardware",
     r"hardware|electrical|electronic|elektro|firmware|embedded|\basic\b|fpga|\brf\b|analog|silicon|\bchips?\b|vlsi|\bpcb\b|photonic|optical|power (module|system|electronic)|verification engineer|semiconductor|signal processing|robotic",
     r"hardware|electrical|firmware|\basic\b|fpga|\brf\b|analog|silicon|chip design|verification engineer|power module|power system|power electronics|optical|photonic|camera systems|harness|physical systems"),
    ("mechanical", "Mechanical, aerospace and manufacturing",
     r"mechanic|mechatronic|aerospace|aerodynamic|airframe|structures engineer|propulsion|avionics|flight|automotive|vehicle|manufactur|thermal|\bcad\b|materials|process engineer|quality engineer|industrial engineer|production|"
     r"test engineer|controls? engineer|robotic|maschinenbau|fertigung|konstruktion|automation|technician|field engineer|structural",
     r"mechanical|manufactur|aerodynamic|airframe|structures engineer|test engineering|controls engineer|automation & controls|flight test|industrial engineer|propulsion|avionics|mechatronic|materials|process engineer|quality engineer|"
     r"field engineer|technician|(?<!distributed )(?<!software )(?<!embedded )(?<!computer )(?<!ml )(?<!ai )(?<!data )(?<!backend )(?<!infrastructure )systems engineer"),
    ("civil", "Architecture, civil engineering and construction",
     r"civil|structural engineer|construction|\barchitect(ure|ural)?\b(?!.{0,12}(software|cloud|solution|data))|architektur|urban|city planning|building|geotechnic|real estate|immobilien|bauingenieur|\bbim\b|surveyor|landscape",
     r"civil engineer|structural engineer|construction (engineer|manage|site)|geotechnic|bauingenieur|real estate|landscape"),
    ("energy", "Energy, climate and environment",
     r"energy|energie|renewable|solar|\bwind\b|sustainab|nachhaltig|climate|environment|\besg\b|carbon|\bwater\b|umwelt|circular economy|hydrogen|nuclear|\bgrid\b|agricultur|forest", r"\besg\b|environmental (science|engineer)"),
    ("life", "Biology, chemistry and health",
     r"biolog|biotech|bioinformatic|bioengineer|biomedical|biochem|chemi|pharma|clinical|laborator|\blab\b|life science|medical|medicine|health|genom|molecul|nutrition|psycholog|neuroscience|veterinar|toxicolog|food science|nurs(e|ing)|"
     r"public health|epidemiolog", r"clinical|bioengineer|wet lab|chemist|nurs(e|ing)\b|pharmac(y|ist)|veterinar"),
    ("product", "Product management", r"product (manage|owner|operations|strategy|analyst|intern|marketing)|\bapm\b|produktmanage|chef de produit|program manage|project manage",
     r"product manager|product management|program manager"),
    ("design", "Design and user experience", r"designer|\bdesign\b(?! verification)|\bux\b|\bui\b|user (experience|research)|graphic|illustrat|animation|motion|creative|art direction|3d artist|fashion|interior|grafik|gestaltung",
     r"designer|design intern|\bux\b|graphic design|illustrator|interior design|fashion"),
    ("marketing", "Marketing and communication",
     r"marketing|social media|\bseo\b|content|copywrit|\bbrand|communication|public relations|\bpr\b|community|growth|influencer|kommunikation|advertis|campaign|market research|e-?commerce|merchandis",
     r"marketing|(?:video|marketing|social) content|content (?:creat|strateg|market)|communications|social media|copywrit|public relations|merchandis"),
    ("sales", "Sales and customer success",
     r"sales|business development|account (manager|executive|management)|customer|partnership|vertrieb|solutions? (engineer|architect|consultant)|pre-?sales|go[- ]to[- ]market|\bgtm\b|revenue|commercial|key account",
     r"sales|account (?:manager|executive)|business development|enablement|\bsupport\b|solutions? engineer|solutions? architect|cloud solution|value engineer|pre-?sales|customer engineer|customer success"),
    ("finance", "Finance, banking and accounting",
     r"financ|accounting|accountant|audit|\btax\b|treasury|controlling|invest(ment|or)|banking|\bbank\b|equity|wealth|asset management|\btrad(er|ing)\b|\bfp&a\b|\brisk\b|actuar|insurance|venture|\bm&a\b|buchhalt|comptab|contab|fiscal|"
     r"economi|valuation|portfolio|payroll", r"finance\b|financial analyst|accounting|accountant|private banking|wealth|audit|\btax\b|actuar|payroll|treasury|investment banking"),
    ("consulting", "Consulting, strategy and management",
     r"consult|strateg|advisory|business analy|transformation|corporate development|chief of staff|founder|beratung|project manage|\bpmo\b|management|entrepreneur|conseil",
     r"business analyst|consult|advisory|low-code|servicenow|\bsap\b|salesforce|process improvement|\bmba\b"),
    ("operations", "Operations, supply chain and logistics",
     r"operations|supply|logisti|procurement|purchas|sourcing|einkauf|warehouse|fulfil|process improvement|process optimi|planner|inventory|lean\b|office manage|administrat|assistant",
     r"supplier|supply chain|business operations|operations engineer|procurement|logistics|warehouse"),
    ("people", "People and recruiting", r"human resource|\bhr\b|recruit|talent|\bpeople\b|employer brand|learning (and|&) development|personalwesen|personalabteilung|ressources humaines|recursos humanos|recruiting",
     r"recruit|\bhr\b|human resources|\bpeople\b"),
    ("law", "Law, policy and public affairs", r"legal|\blaw\b|compliance|policy|public affairs|regulatory|government|juri[sd]|\brecht|paralegal|human rights|diplomat|international relations|\bngo\b|privacy|intellectual property|\bpatent",
     r"legal|compliance|paralegal|public affairs"),
    ("media", "Journalism, film, languages and culture",
     r"journalis|editor|writer|writing|reporter|newsroom|translat|film|video|photo|podcast|radio|publishing|redaktion|locali[sz]ation|museum|curator|gallery|music|theatre|theater|archiv|librar(y|ian)|linguist|audio producer",
     r"journalis|video editor|copy ?editor|reporter|photograph|museum|curator"),
    ("education", "Education and social work", r"teach|educat|tutor|curricul|social work|pedagog|childcare|youth|nonprofit|non-profit|charity|instructor|sozial|\bsport", r"teacher|teaching|tutor\b|social work|childcare"),
    ("hospitality", "Tourism, hospitality and events", r"hotel|hospitality|touris|travel|restaurant|culinary|\bchef\b|event|front office|front desk|guest|catering|\bspa\b", r"hotel|hospitality|culinary|\bchef\b(?! de)|front desk|front office|catering|event (manage|plann)"),
]
NAMES = {key: name for key, name, _, _ in FIELDS}
# the same in one or two words, for a sentence and for the search of other job sites
SHORT = {"ml": "machine learning", "research": "research", "data": "data", "software": "software", "security": "cyber security", "hardware": "electronics", "mechanical": "mechanical engineering", "civil": "civil engineering", "energy": "energy",
         "life": "life sciences", "product": "product management", "design": "design", "marketing": "marketing", "sales": "sales", "finance": "finance", "consulting": "consulting", "operations": "operations", "people": "recruiting", "law": "law",
         "media": "journalism", "education": "education", "hospitality": "tourism"}
_FIND = {key: re.compile(rx, re.I) for key, _, rx, _ in FIELDS}
_OUT = {key: rx for key, _, _, rx in FIELDS if rx}
TECH = ("ml", "data", "software")
# For somebody who chose none of the computer fields.
TECH_OUT = r"software|\bswe\b|\bsde\b|(?<!business )(?<!real estate )(?<!property )developer|back-?end|front-?end|full[- ]?stack|devops|machine learning|\bml\b|\bai engineer|data (engineer|scien)|\bcompiler|cloud engineer|site reliability"
BUSINESS = ("product", "sales", "marketing", "finance", "consulting", "operations", "people", "design", "media", "hospitality", "education", "law")
# Never for a student, whatever the field.
OUT = r"unpaid|volunteer|senior|staff\b(?! intern)|principal|lead\b(?! gen)|high ?school|secondary school|director\b|head of"
# How boards call the departments that most students of a field do not want to see.
DEPARTMENTS = {
    "hardware": r"hardware|electrical|\brf\b|firmware", "mechanical": r"mechanical|manufactur|production|quality|flight|propulsion|structures|avionics|materials|facilities", "life": r"chemistry|clinical",
    "sales": r"sales|go[- ]to[- ]market|\bgtm\b|customer|support", "marketing": r"marketing", "finance": r"finance", "law": r"legal", "people": r"people|recruit|talent", "operations": r"supply|business operations"}

# ---------------------------------------------------------------- the kind of position
POSITIONS = [
    ("internship", "Internship", r"\binterns?\b|\binternships?\b|praktik\w+|\bstagiaire\b|\bstagista\b|\btirocini\w+|\bstagiu\b|\bstagiar\w*|(?:^|[-\u2013(/|:]\s*)stage\b(?! manager)|"
     r"\bstage (?:de|d'|en|ing|d[ée]v|data|ia\b|ai\b|software|marketing|finance|communication|commercial|rh\b)|summer (?:analyst|student|associate|programme?|school)|student (?:programme?|researcher)|"
     r"\bbecari[oa]s?\b|\bpr[aá]cticas\b|\bpasant[ií]a|\best[aá]gi(?:o|os|[aá]ri[oa]s?)\b|\bsta[żz](?:yst\w*|u)?\b|\bpraktyk\w*|\bstagiair\w*|\bharjoittelija\w*|\bharjoittelu\w*|\bsommarjobb|\bsommerstudent|\bst[aá][žz]\w*|\bgyakornok\w*|\bstajyer\w*|\bprax[ei]\b"),
    ("working_student", "Working student or part-time job", r"working student|werkstudent\w*|studentische\w* (?:hilfskraft|mitarbeit\w*|aushilfe)|student assistant|student worker|part[- ]time(?=.{0,30}student)|(?<=student)\s*\(?part[- ]time|\bjob [ée]tudiant|\bbijbaan"),
    ("thesis", "Thesis with a company", r"\bthesis\b|abschlussarbeit|masterarbeit|bachelorarbeit|diplomarbeit|afstudeer\w*|fin d.?[ée]tudes|\bpfe\b|degree project|examensarbete|\btesi\b|\btfg\b|\btfm\b"),
    ("coop", "Co-op", r"\bco-?ops?\b"),
    ("placement", "Placement year", r"(?:industrial|year|12.month|undergraduate|student) placement|placement (?:year|student)|year in industry|sandwich (?:year|placement)|placement\b|\b1 year|one year|year-long"),
    ("apprenticeship", "Apprenticeship or dual study", r"apprentice\w*|\balternan(?:ce|t)\w*|ausbildung|duales studium|dual study|\bapprenti\w*"),
    ("graduate", "First job after graduation", r"new grad\w*|graduate (?:programme?|scheme|analyst|engineer|consultant|trainee|role)|\btrainee\w*|entry[- ]level|early career|\bjunior\b|berufseinst\w*|absolvent\w*|jeune dipl[oô]m[ée]"),
]
POSITION_NAMES = {key: name for key, name, _ in POSITIONS}
_POSITION = {key: re.compile(rx, re.I) for key, _, rx in POSITIONS}

# ---------------------------------------------------------------- the time of the year
TERMS = [("spring", "Spring"), ("summer", "Summer"), ("autumn", "Autumn"), ("winter", "Winter")]
_TERM = re.compile(r"\b(spring|summer|fall|autumn|winter)\b(?=\W*(?:20\d\d|\d\d\b|intern|co-?op|term|semester|placement|student|programme?\b|break|$|[/,&+]|and\b|or\b))", re.I)
MONTHS_OF = {"spring": (3, 4, 5), "summer": (6, 7, 8), "autumn": (9, 10, 11), "winter": (12, 1, 2)}


def term(word):
    w = (word or "").strip().lower()
    return "autumn" if w == "fall" else w


def next_season(date=None):
    """The year of the summer that people apply for now."""
    d = date or dt.date.today()
    return d.year + (d.month > 8)


def season(prefs):
    """The year you look for; 0 means any."""
    s = (prefs or {}).get("season")
    return next_season() if s in (None, "") else int(s)


def terms(prefs):
    return {term(t) for t in (prefs or {}).get("terms") or ["summer"]}


def terms_between(start, end):
    """The times of the year that somebody can cover who is free between two dates (YYYY-MM-DD): at least six weeks of each."""
    try:
        a, b = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    except (TypeError, ValueError):
        return ["summer"]
    days, b = {}, min(b, a + dt.timedelta(days=730))
    while a <= b:
        key = next(k for k, months in MONTHS_OF.items() if a.month in months)
        days[key] = days.get(key, 0) + 1
        a += dt.timedelta(days=1)
    good = [k for k, _ in TERMS if days.get(k, 0) >= 42]
    return good or ([max(days, key=days.get)] if days else ["summer"])


def term_fits(title, listed, prefs):
    """False when a posting is clearly for another time of the year than yours. listed: ["Summer 2027"] when its source says so."""
    want, year = terms(prefs), season(prefs)
    if listed:
        for x in listed:
            w = [term(m) for m in re.findall(r"spring|summer|fall|autumn|winter", x, re.I)]
            y = [int(m) for m in re.findall(r"20\d\d", x)]
            if (not w or set(w) & want) and (not year or not y or any(year <= v <= year + ("winter" in want) for v in y)):
                return True
        return False
    named = {term(m) for m in _TERM.findall(title or "")}
    if named and not named & want:
        return False
    years = {int(y) for y in re.findall(r"\b20[2-3]\d\b", title or "")}
    return not (year and years) or bool(years & {year, year + ("winter" in want)})


# ---------------------------------------------------------------- choosing
def level(value):
    try:
        return max(0, min(3, int(value or 0)))
    except (TypeError, ValueError):
        return 0


def wanted(prefs):
    """{field: 1..3} of what you chose; every field when you chose nothing."""
    chosen = {k: level(v) for k, v in ((prefs or {}).get("roles") or {}).items() if k in NAMES}
    if any(chosen.values()) or any(level(v) for v in ((prefs or {}).get("words") or {}).values()):
        return {k: v for k, v in chosen.items() if v}
    return {k: 2 for k in NAMES}


def _own(prefs):
    return [(w, level(v)) for w, v in ((prefs or {}).get("words") or {}).items() if level(v) and w.strip()]


def _names(word, text):
    return bool(re.search(r"(?<![a-z0-9])%s" % re.escape(fold(word).strip()), text))


def kinds(title, prefs, software=False, department=""):
    """[(importance 1-3, name)] of the kinds of work in a title that you want, the most wanted first."""
    want, title = wanted(prefs), title or ""
    text = fold(title)
    out = [(lvl, w[:1].upper() + w[1:]) for w, lvl in _own(prefs) if _names(w, text)]
    for key, name, _, _ in FIELDS:
        if want.get(key) and (_FIND[key].search(title) or (key == "software" and software)):
            out.append((want[key], name))
    if not out and department:  # "Summer Intern" in the department "Marketing"
        out = [(want[key], name) for key, name, _, _ in FIELDS if want.get(key) and _FIND[key].search(department)]
    return sorted(out, key=lambda k: -k[0])


def kind_of(title, prefs=None):
    """The one kind of work that a title belongs to: what you want most, or else the first that it names. Empty when it names none."""
    mine = kinds(title, prefs) if prefs else []
    return mine[0][1] if mine else next((name for key, name, _, _ in FIELDS if _FIND[key].search(title or "")), "")


_cache = {}


def _out_pattern(want):
    key = tuple(sorted(want))
    if key not in _cache:
        parts = [OUT] + [rx for k, rx in _OUT.items() if k not in want]
        parts.append(r"manager\b" if not set(want) & set(BUSINESS) else r"manager\b(?!.{0,14}\bintern)(?!.{0,14}\btrainee)")
        if not set(want) & set(TECH):
            parts.append(TECH_OUT)
        departments = "|".join(rx for k, rx in DEPARTMENTS.items() if k not in want)
        _cache[key] = re.compile("|".join(parts), re.I), re.compile(departments, re.I) if departments else None
    return _cache[key]


def ruled_out(title, prefs, department=""):
    """True when the title belongs to a kind of work, or a level, that is not for you."""
    if any(_names(w, fold(title)) for w, _ in _own(prefs)):
        return bool(re.search(OUT, title, re.I))
    titles, departments = _out_pattern(wanted(prefs))
    return bool(titles.search(title) or (department and departments and departments.search(department)))


def positions(prefs):
    chosen = {k for k, v in ((prefs or {}).get("positions") or {}).items() if v and k in POSITION_NAMES}
    return chosen or {"internship"}


def position_of(title):
    """The kinds of position that a title names."""
    return {k for k, rx in _POSITION.items() if rx.search(title or "")}


def position_fits(title, prefs, is_intern=False):
    """Whether a title is a kind of position you look for. "Part-time working student" is no internship unless you want one."""
    found, want = position_of(title), positions(prefs)
    if is_intern:
        found = found or {"internship"}
    others = found - {"internship"}
    if others:
        return bool(others & want)
    return bool(found & want)


def options():
    return {"fields": [[k, NAMES[k]] for k in NAMES], "short": [[k, SHORT[k]] for k in NAMES], "positions": [[k, n] for k, n, _ in POSITIONS], "terms": [list(t) for t in TERMS]}
