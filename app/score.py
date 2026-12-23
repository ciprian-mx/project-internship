"""How well a posting fits you: 0 to 100, made of four parts that the app shows next to the number.

role    up to 30   how much you want this kind of work (Settings, What I look for)
skills  up to 30   how much of what the posting names is in your list of skills (My profile)
apply   up to 25   whether you can apply (fit.py)
place   up to 15   how much you want this place (Settings, What I look for)

needs() reads the skills out of a posting once. They are stored with it, so the score follows every
change in your profile without opening the posting again. Before a posting was read, the two parts
that depend on its text count half and the score is marked as an estimate.
"""
import bisect
import re

from . import fields, fit, places
from .util import fold

ROLE, SKILL, APPLY, PLACE = 30, 30, 25, 15
CLOSED_LIMIT = 30  # a posting that is closed to you never looks like a good one

# ---------------------------------------------------------------- the skills a posting can name
_LIST = r"(?=\s*(?:,|/|\bor\b|\band\b|\)))"
SKILLS = [(name, re.compile(rx, 0 if name in ("C", "R", "Go", "Swift", "Julia", "Spark", "React", "Unity and graphics", "Spring", "Excel", "SPSS or SAS", "Animation and 3D") else re.I)) for name, rx in (
    ("Python", r"\bpython\w*"),
    ("C++", r"(?<!\w)c\+\+|\bcpp\b"),
    ("C", r"(?<![\w.&+#/-])C(?=\s*(?:/|,|and\b|or\b|&)\s*(?:C\+\+|C#|Python|Java|Rust|Go\b|Assembly))|(?<=[,/] )C(?=[,.;)]|\s+(?:and|or|programming)\b)|\bC programming|"
          r"[Pp]rogramming in C\b(?![+#])|[Ee]mbedded C\b(?![+#])|(?<=[,/])C(?=[,/])"),
    ("C#", r"(?<!\w)c#|(?<!\w)\.net\b|\bdotnet\b"),
    ("Java", r"\bjava\b(?! ?script)"),
    ("Kotlin", r"\bkotlin\b"),
    ("Scala", r"\bscala\b"),
    ("Go", r"\b[Gg]olang\b|\bGo\b(?=\s*(?:,|/|\bor\b|\band\b)\s*(?:Python|Java|Rust|C\+\+|C#|C\b|Kotlin|TypeScript|Ruby|Scala|Node))|"
           r"(?<=[,/])\s?Go\b(?=\s*(?:[,/).;\n]|or\b|and\b|$))|(?:or|and) Go\b(?=\s*(?:[,/).;\n]|$))"),
    ("Rust", r"\brust\b(?!y)"),
    ("Swift", r"\bSwift\b(?!ly)|\bSwiftUI\b|Objective-?C"),
    ("Ruby", r"\bruby\b|\brails\b"),
    ("PHP", r"\bphp\b|\blaravel\b"),
    ("Haskell", r"\bhaskell\b|\bocaml\b|functional programming"),
    ("Julia", r"\bJulia\b" + _LIST),
    ("R", r"(?<![\w&-])R" + r"(?=\s*(?:,|/|or\b|and\b)\s*(?:Python|SQL|MATLAB|SAS|Julia|Stata))|(?:Python|SQL|MATLAB)\s*(?:,|/|or|and|, or|, and)\s*R(?![\w&-])"),
    ("MATLAB", r"\bmatlab\b|\bsimulink\b"),
    ("Assembly", r"\bassembly (?:language|code|programming)|\bassembler\b|\bx86\b|\brisc-?v\b"),
    ("SQL", r"\bsql\b|\bt-sql\b|\bpl/sql\b"),
    ("JavaScript", r"\bjavascript\b|\bjs\b|\bes6\b"),
    ("TypeScript", r"\btypescript\b"),
    ("HTML and CSS", r"\bhtml5?\b|\bcss3?\b|\btailwind\b"),
    ("Bash", r"\bbash\b|\bshell script\w*|\bshell\b(?=\s*(?:,|/))"),
    ("Prolog", r"\bprolog\b"),
    # machine learning
    ("Machine learning", r"machine[- ]learning|\bml\b(?!-?ops)|maschinelle\w* lern\w*|apprentissage automatique"),
    ("Deep learning", r"deep[- ]learning|neural net\w*|\btransformer (?:model|architecture)s?|\bcnns?\b"),
    ("PyTorch", r"\bpy ?torch\b"),
    ("TensorFlow", r"\btensor ?flow\b|\bkeras\b"),
    ("JAX", r"\bjax\b"),
    ("scikit-learn", r"\bscikit[- ]?learn\b|\bsklearn\b|\bxgboost\b|\blightgbm\b"),
    ("LLMs", r"\bllms?\b|language models?\b|\bgenerative ai\b|\bgen ?ai\b|\bfoundation models?\b"),
    ("AI agents", r"\bagentic\b|\b(?:ai|llm|autonomous|multi)[- ]?agents?\b|\bagents? (?:framework|workflow|system|orchestrat)\w*|\bmcp\b|\blanggraph\b|\btool[- ]calling\b"),
    ("RAG", r"\brag\b|retrieval[- ]augmented|\bvector (?:database|store|search|db)s?\b|\bembeddings\b"),
    ("LangChain", r"\blang ?chain\b|\bllama ?index\b"),
    ("Prompting", r"\bprompt(?:ing| engineering| design)\b"),
    ("Fine-tuning", r"\bfine[- ]?tun\w+|\blora\b|\bdistillation\b|\bpost[- ]training\b"),
    ("NLP", r"\bnlp\b|natural language (?:processing|understanding|generation)|computational linguist\w*|text mining"),
    ("Computer vision", r"computer vision|image processing|\bopencv\b|object detection|\bslam\b|image recognition"),
    ("Reinforcement learning", r"reinforcement learning|\brlhf\b"),
    ("Speech and audio", r"speech (?:recognition|synthesis|processing)|speech[- ]to[- ]text|\basr\b|\btts\b|audio (?:processing|pipeline|model)\w*"),
    ("Search and recommendations", r"recommend(?:er|ation)s? (?:system|engine|model)s?|learning to rank|search (?:ranking|relevance|quality)|information retrieval"),
    ("Model evaluation", r"(?:model|llm|offline|online|ai) evaluation|evaluation (?:framework|pipeline|harness|metric|suite)\w*|\bevals\b|\bbenchmark\w*|\ba/b test\w*|error analysis"),
    ("MLOps", r"\bmlops\b|\bml infrastructure\b|model (?:deployment|monitoring)|\bmlflow\b|\bkubeflow\b|\bsagemaker\b|\bvertex ai\b|weights (?:&|and) biases"),
    ("Model serving", r"\bvllm\b|\btensorrt\b|\bsglang\b|\bonnx\b|model serving|inference (?:engine|server|stack|optimi[sz]ation|performance)\w*"),
    ("CUDA", r"\bcuda\b|\bopencl\b|gpu (?:programming|kernel)\w*"),
    ("Hugging Face", r"\bhugging ?face\b"),
    ("Statistics", r"\bstatistic\w*|\bprobabilit(?:y|ies)\b|hypothesis test\w*|\bbayesian\b"),
    ("Mathematics", r"\blinear algebra\b|\bcalculus\b|\bmathematics\b|numerical (?:methods|analysis)"),
    ("Data analysis", r"data analy\w*|data science\b|exploratory data"),
    # data
    ("pandas", r"\bpandas\b|\bpolars\b"),
    ("NumPy", r"\bnumpy\b|\bscipy\b"),
    ("Charts and dashboards", r"\bmatplotlib\b|\bplotly\b|\bdata visuali[sz]ation\b|\btableau\b|\bpower ?bi\b|\blooker\b|\bstreamlit\b"),
    ("Spark", r"\bSpark\b|\b[Pp]y[Ss]park\b|\bHadoop\b|\bFlink\b|\bDatabricks\b"),
    ("Kafka", r"\bkafka\b|\bpulsar\b|\bkinesis\b|\brabbitmq\b|\bmessage (?:queue|broker)s?\b|\bevent[- ]driven\b|\bstream(?:ing)? processing\b"),
    ("Data pipelines", r"\bdata (?:pipeline|engineering|ingestion|warehous|platform|lake|processing|infrastructure)\w*|\betl\b|\belt\b|\bairflow\b|\bdbt\b|\bdagster\b"),
    ("BigQuery or Snowflake", r"\bbigquery\b|\bredshift\b|\bsnowflake\b"),
    ("Databases", r"\bpostgres\w*|\bmysql\b|\bsqlite\b|\bdatabases?\b|\brdbms\b"),
    ("NoSQL", r"\bnosql\b|\bmongo ?db\b|\bcassandra\b|\bdynamodb\b|\bredis\b|\belastic ?search\b|\bneo4j\b"),
    # web and services
    ("React", r"\bReact\b(?! to\b)|\bReact\.?JS\b|\breact\.js\b|\breactjs\b|\bRedux\b"),
    ("Next.js", r"\bnext\.?js\b"),
    ("Vue", r"\bvue(?:\.?js)?\b"),
    ("Angular", r"\bangular\b"),
    ("Node.js", r"\bnode\.?js\b|\bnestjs\b|\bnode\b(?=\s*(?:,|/))"),
    ("Django", r"\bdjango\b"),
    ("Flask", r"\bflask\b"),
    ("FastAPI", r"\bfast ?api\b"),
    ("Spring", r"\bSpring (?:Boot|Framework|MVC)\b|\bSpring\b(?=\s*[,/])"),
    ("GraphQL", r"\bgraphql\b"),
    ("gRPC", r"\bgrpc\b|\bprotobuf\b|\bprotocol buffers\b"),
    ("APIs", r"\brest(?:ful)?\b(?=\s*(?:api|service|endpoint|,|/|\)))|\bapis\b|\bapi (?:design|development|integration)\w*|\bweb services?\b"),
    ("Microservices", r"\bmicro[- ]?services?\b"),
    ("Web development", r"\b(?:front|back)[- ]?end (?:development|engineering|technolog\w+|framework\w*|systems?|services?)|\bweb (?:development|app\w*|technolog\w+)|\bfull[- ]?stack\b"),
    ("Mobile apps", r"\bios\b|\bandroid\b|\breact native\b|\bflutter\b|\bmobile (?:app|development)\w*"),
    # infrastructure
    ("Docker", r"\bdocker\w*|\bcontaineri[sz]\w+|\bcontainers\b"),
    ("Kubernetes", r"\bkubernetes\b|\bk8s\b|\bhelm\b"),
    ("Terraform", r"\bterraform\b|\bansible\b|\bpulumi\b|\binfrastructure[- ]as[- ]code\b"),
    ("AWS", r"\baws\b|\bamazon web services\b"),
    ("Azure", r"\bazure\b"),
    ("Google Cloud", r"\bgcp\b|\bgoogle cloud\b"),
    ("Cloud platforms", r"\bcloud (?:platform|computing|infrastructure|service|provider|technolog|environment)\w*|\bcloud[- ]native\b"),
    ("Linux", r"\blinux\b|\bunix\b|\bcommand[- ]line\b"),
    ("Git", r"\bgit\b|\bgithub\b|\bgitlab\b|\b(?:version|source) control\b"),
    ("CI/CD", r"\bci ?/ ?cd\b|\bcontinuous (?:integration|delivery|deployment)\b|\bjenkins\b"),
    ("Automated tests", r"\bunit test\w*|\bautomated test\w*|\btest automation\b|\bpytest\b|\btest[- ]driven\b|\bintegration test\w*|\bwriting tests\b"),
    ("Observability", r"\bobservability\b|\bprometheus\b|\bgrafana\b|\bopentelemetry\b"),
    ("Distributed systems", r"\bdistributed (?:systems?|computing|training|services)\b|\bhigh[- ]availability\b"),
    ("Operating systems", r"\boperating systems?\b|\bsystems programming\b|\b(?:linux|os|operating system) kernel\b"),
    ("Networks", r"\btcp/?ip\b|\bnetwork (?:protocols?|programming|stack|engineering)\b|\bcomputer networks?\b|\bnetworking (?:protocols?|concepts|fundamentals|stack)\b"),
    ("Concurrency", r"\bconcurren(?:cy|t programming)\b|\bmulti[- ]?thread\w*|\bparallel (?:computing|programming|processing)\b"),
    ("Performance tuning", r"\bperformance (?:optimi[sz]ation|engineering|tuning|analysis)\b|\bprofiling\b|\blow[- ]latency\b|\bhigh[- ]performance (?:computing|systems?|code|software)\b|\bhpc\b"),
    ("Compilers", r"\bcompilers?\b|\bllvm\b|\bmlir\b"),
    ("Embedded systems", r"\bembedded (?:systems?|software|devices?|linux|c\b|development|engineering|programming)|\brtos\b|\bmicro[- ]?controllers?\b|\bfirmware\b"),
    ("FPGA", r"\bfpgas?\b|\bverilog\b|\bvhdl\b"),
    ("Robotics", r"\brobotics?\b|\bros ?2\b|\bmotion planning\b"),
    ("Security", r"\bcyber[- ]?security\b|\b(?:information|application|network|cloud) security\b|\bcryptograph\w*|\bpenetration test\w*|\bthreat model\w*"),
    ("Unity and graphics", r"\bUnity\b(?=\s*(?:,|/|3D|or\b|engine))|\bUnreal\b|\bOpenGL\b|\bVulkan\b|\b[Cc]omputer graphics\b"),
    ("Blockchain", r"\bblockchain\w*|\bsmart contracts?\b|\bweb3\b"),
    ("Quantitative finance", r"\bquantitative (?:finance|research|trading|analysis)\b|\balgorithmic trading\b|\bfinancial (?:markets|modell?ing)\b|\btrading (?:systems?|strateg\w+)\b|\bbacktest\w*"),
    # foundations and ways of working
    ("Algorithms", r"\balgorithms\b|\bdata structures?\b|\bcompetitive programming\b|\bicpc\b|\bolympiads?\b"),
    ("Object-oriented design", r"\bobject[- ]oriented\b|\boop\b|\bdesign patterns?\b"),
    ("Software design", r"\bsystems? design\b|\bsoftware (?:architecture|design)\b"),
    ("Agile work", r"\bagile (?:method|develop|environment|team|process|software|practice|work|scrum)\w*|\bagile\b(?=\s*[,/.)])|\bscrum\b|\bkanban\b|\bjira\b"),
    ("Product and design", r"\bfigma\b|\bui ?/ ?ux\b|\bux design\b|\buser research\b|\bwirefram\w+|\badobe xd\b|\busability test\w*"),
    ("Research papers", r"\bpublications?\b|\bresearch papers?\b|\bpeer[- ]reviewed\b|\bneurips\b|\bicml\b|\biclr\b"),
    ("AI coding tools", r"\bai[- ](?:native|assisted) (?:engineer|develop|cod|software)\w*|\bcoding (?:agents?|assistants?)\b|\bcopilot\b|\bclaude code\b|\bcodex\b|\bcursor\b"),
    # business and communication
    ("Excel", r"\bExcel\b(?! (?:in|at)\b)|\b[Ss]preadsheets?\b|\bGoogle Sheets\b|\bVBA\b"),
    ("PowerPoint", r"\bpower ?point\b|\bgoogle slides\b|\bslide decks?\b|\bpitch decks?\b"),
    ("Microsoft Office", r"\b(?:microsoft|ms) office\b|\b(?:office|microsoft) 365\b|\b(?:microsoft|ms) word\b|\bgoogle workspace\b"),
    ("Accounting", r"\baccounting\b|\bbookkeeping\b|\bifrs\b|\bgaap\b|\bfinancial statements?\b|\binvoicing\b|\bdatev\b"),
    ("Valuation and budgeting", r"\b(?:company|business|equity|financial) valuations?\b|\bvaluation (?:methods?|models?|techniques?)\b|\bdcf\b|\blbo\b|\bbudgeting\b|\bfinancial (?:analysis|planning|reporting)\b|\bcash flow\w*"),
    ("Economics", r"\beconometric\w*|\b(?:micro|macro)economics\b|\bstata\b"),
    ("SPSS or SAS", r"\bSPSS\b|\bSAS\b(?=\s*(?:,|/|\)|or\b|and\b))"),
    ("Market research", r"\bmarket (?:research|analysis)\b|\bcompetit(?:or|ive) (?:analysis|research)\b|\bfocus groups?\b|\bconsumer insights?\b"),
    ("Marketing campaigns", r"\bmarketing campaigns?\b|\bcampaign management\b|\b(?:google|meta|facebook|linkedin) ads\b|\bpaid (?:social|media|search)\b|\b(?:performance|email|digital|online) marketing\b|\bmailchimp\b|\bhubspot\b"),
    ("Social media", r"\bsocial media (?:manage|market|content|strateg|channel|campaign|platform|presence|post|trend|ads|experience)\w*|\bcommunity management\b|\bcontent for (?:instagram|tiktok|social)\b"),
    ("SEO", r"\bseo\b|\bsearch engine (?:optimi[sz]ation|marketing)\b|\bkeyword research\b"),
    ("Web analytics", r"\bgoogle analytics\b|\bga4\b|\bweb analytics\b|\bmixpanel\b"),
    ("Writing and content", r"\bcopy ?writing\b|\bcontent (?:creation|writing|marketing|strategy|production)\b|\bblog (?:posts?|articles?)\b|\bstorytelling\b|\bnewsletters?\b|\bproofread\w*"),
    ("Public relations", r"\bpublic relations\b|\bpress releases?\b|\bmedia relations\b"),
    ("Sales", r"\b(?:cold|outbound) (?:calls?|calling|outreach|sales)\b|\blead generation\b|\bprospecting\b|\bnegotiat(?:ion|ing)\b|\bsales (?:experience|process|pipeline)\b"),
    ("CRM tools", r"\bsalesforce\b|\bcrm\b|\bpipedrive\b"),
    ("Customer service", r"\bcustomer (?:service|support|care) (?:experience|skills|requests|inquiries|tickets|roles?)\b|\b(?:experience|work(?:ed|ing)?) in customer (?:service|support|care)\b|\bcustomer relations\b|\bclient[- ](?:relations|service|facing)\b"),
    ("Project management", r"\bproject (?:management|coordination|planning)\b|\btrello\b|\basana\b|\bms project\b"),
    ("Product management", r"\bproduct (?:management|roadmaps?|discovery)\b|\buser stories\b|\bproduct backlog\b"),
    ("Business analysis", r"\bbusiness (?:analysis|cases?|process(?:es)? \w+)\b|\brequirements (?:gathering|analysis|engineering)\b|\bprocess mapping\b"),
    ("Event planning", r"\bevent (?:planning|management|organi[sz]ation|coordination)\b|\borgani[sz](?:e|ing) events\b"),
    ("Recruiting", r"\bcandidate (?:screening|sourcing)\b|\b(?:sourcing|screening|interviewing) (?:candidates|applicants|talent)\b|\brecruit(?:ing|ment) (?:experience|tools|software)\b|\bapplicant tracking\b"),
    ("Supply chain", r"\bsupply chain\b|\bprocurement\b|\binventory (?:management|control)\b|\blogistics (?:management|operations|coordination|planning|experience)\b|\bdemand planning\b"),
    ("SAP and ERP", r"\bsap\b|\berp\b|\bnetsuite\b"),
    ("Legal research", r"\blegal (?:research|writing|drafting)\b|\bcontract (?:law|drafting|review)\b|\bcase law\b|\bwestlaw\b|\blexis ?nexis\b|\bdata protection law\b"),
    ("Policy analysis", r"\bpolicy (?:analysis|research|papers?|briefs?)\b|\bpublic policy\b|\bgrant writing\b"),
    ("Journalism and editing", r"\bjournalistic\w*|\bcopy[- ]?editing\b|\bfact[- ]checking\b|\beditorial (?:work|experience|calendar)\b"),
    ("Translation", r"\btranslations?\b|\btranslating (?:texts?|documents?|content|articles)\b|\bsubtitling\b|\bsimultaneous interpret\w+"),
    ("Teaching", r"\bteaching (?:experience|assistant)\b|\btutoring\b|\bcurriculum (?:design|development)\b|\blesson plan\w*"),
    # design and media
    ("Graphic design", r"\badobe (?:creative|photoshop|illustrator|indesign|suite)\b|\bphotoshop\b|\billustrator\b|\bindesign\b|\bcanva\b|\bgraphic design\b|\btypography\b"),
    ("Video and photo", r"\bvideo (?:editing|production)\b|\bpremiere pro\b|\badobe premiere\b|\bafter effects\b|\bfinal cut\b|\bdavinci resolve\b|\bcapcut\b|\bphotography\b|\blightroom\b"),
    ("Animation and 3D", r"\bBlender\b|\b3[Dd]s? Max\b|\bMaya\b(?=\s*(?:,|/|or\b|and\b|\)))|\bCinema 4D\b|\b[Mm]otion (?:design|graphics)\b|\bHoudini\b"),
    # engineering and sciences
    ("CAD", r"\bsolid ?works\b|\bautocad\b|\bcatia\b|\bptc creo\b|\bcreo\b(?=\s*(?:,|/|or\b|and\b|\)))|\bfusion 360\b|\bsiemens nx\b|\bautodesk inventor\b|\bcad\b"),
    ("Simulation (FEA, CFD)", r"\bansys\b|\babaqus\b|\bcomsol\b|\bfinite element\b|\bfea\b|\bcfd\b|\bopenfoam\b|\bstar-?ccm\b"),
    ("Manufacturing", r"\bcnc\b|\b3d[- ]print\w*|\badditive manufacturing\b|\blean (?:manufacturing|production)\b|\bsix sigma\b|\bgd&t\b|\bmachining\b|\binjection mou?lding\b"),
    ("Thermodynamics and fluids", r"\bthermodynamics\b|\bheat transfer\b|\bfluid (?:dynamics|mechanics)\b"),
    ("Electronics", r"\bcircuit (?:design|boards?|analysis)\b|\bpcbs?\b|\baltium\b|\bkicad\b|\blt ?spice\b|\boscilloscopes?\b|\bsoldering\b|\banalog (?:design|circuits?)\b|\bpower electronics\b"),
    ("Control systems", r"\bcontrol (?:systems?|theory|engineering|algorithms?)\b|\bplcs?\b|\bpid\b|\blabview\b|\bscada\b"),
    ("Building design (BIM)", r"\brevit\b|\bbim\b|\barchicad\b|\brhino\b|\bgrasshopper\b|\bsketchup\b|\bcivil 3d\b"),
    ("Structural engineering", r"\bstructural (?:analysis|engineering|design)\b|\beurocodes?\b|\bsap2000\b|\betabs\b"),
    ("GIS", r"\bgis\b|\bqgis\b|\barcgis\b|\bremote sensing\b"),
    ("Sustainability", r"\blife[- ]cycle assessments?\b|\bcarbon footprint\w*|\besg\b|\bsustainability report\w*"),
    ("Laboratory work", r"\blab(?:oratory)? (?:techniques?|skills|work|experience|equipment)\b|\bwet[- ]lab\b|\bgood laboratory practice\b"),
    ("Molecular biology", r"\bq?pcr\b|\bcell culture\b|\bwestern blots?\b|\belisa\b|\bcrispr\b|\bflow cytometry\b|\bmolecular (?:biology|cloning)\b"),
    ("Analytical chemistry", r"\bhplc\b|\bmass spectrometry\b|\b[lg]c-?ms\b|\bnmr\b|\bchromatography\b|\bspectroscopy\b"),
    ("Bioinformatics", r"\bbioinformatics\b|\bgenomics?\b|\bbioconductor\b|\brna-?seq\b|\bproteomics\b"),
    ("Clinical research", r"\bclinical (?:trials?|research|studies)\b|\bgood clinical practice\b|\bregulatory affairs\b|\bpharmacovigilance\b"),
)]
NAMES = [name for name, _ in SKILLS]

# What a skill in your list also shows.
IMPLIES = {"Next.js": ["React", "JavaScript", "Web development"], "React": ["JavaScript", "Web development"], "TypeScript": ["JavaScript"], "FastAPI": ["APIs", "Python", "Web development"],
           "Django": ["Python", "APIs", "Web development"], "Flask": ["Python", "APIs", "Web development"], "Node.js": ["JavaScript", "APIs"], "scikit-learn": ["Machine learning", "Python"],
           "PyTorch": ["Deep learning", "Machine learning", "Python"], "TensorFlow": ["Deep learning", "Machine learning", "Python"], "JAX": ["Deep learning", "Machine learning", "Python"],
           "pandas": ["Data analysis", "Python"], "NumPy": ["Python"], "Bash": ["Linux"], "Model serving": ["LLMs"], "RAG": ["LLMs"], "LangChain": ["LLMs"], "AI agents": ["LLMs"], "NLP": ["Machine learning"],
           "Computer vision": ["Machine learning"], "Deep learning": ["Machine learning"], "Reinforcement learning": ["Machine learning"], "AWS": ["Cloud platforms"], "Azure": ["Cloud platforms"],
           "Google Cloud": ["Cloud platforms"], "Kubernetes": ["Docker"], "SQL": ["Databases"], "Spring": ["Java", "APIs"], "C": [], "C++": ["Object-oriented design"], "Java": ["Object-oriented design"],
           "C#": ["Object-oriented design"], "Algorithms": [], "Molecular biology": ["Laboratory work"], "Analytical chemistry": ["Laboratory work"], "SPSS or SAS": ["Statistics"]}

# Close enough to learn quickly: counts half when you have one of the others in the group.
LANGUAGES = ("Python", "C++", "C", "C#", "Java", "Kotlin", "Scala", "Go", "Rust", "Swift", "TypeScript", "JavaScript", "Ruby", "PHP")
RELATED = [LANGUAGES, ("PyTorch", "TensorFlow", "JAX", "scikit-learn"), ("AWS", "Azure", "Google Cloud"), ("React", "Next.js", "Vue", "Angular"), ("Django", "Flask", "FastAPI", "Spring", "Node.js"),
           ("Spark", "pandas", "Data pipelines", "BigQuery or Snowflake"), ("SQL", "Databases", "NoSQL"), ("Docker", "Kubernetes", "Terraform"), ("Machine learning", "Deep learning", "Computer vision", "Reinforcement learning"),
           ("LLMs", "RAG", "LangChain", "Prompting", "Fine-tuning", "AI agents"), ("R", "MATLAB", "Julia", "NumPy", "pandas"), ("Git", "CI/CD"), ("Operating systems", "Linux"), ("Statistics", "Mathematics", "Data analysis"),
           ("Model serving", "MLOps"), ("GraphQL", "gRPC", "APIs", "Microservices"), ("Excel", "Valuation and budgeting", "Accounting"), ("SPSS or SAS", "R", "Economics", "Statistics"), ("PowerPoint", "Microsoft Office"),
           ("Marketing campaigns", "Social media", "SEO", "Web analytics", "Writing and content", "Public relations"), ("Graphic design", "Video and photo", "Animation and 3D", "Product and design"), ("Sales", "CRM tools", "Customer service"),
           ("Project management", "Product management", "Agile work", "Event planning"), ("CAD", "Simulation (FEA, CFD)", "Building design (BIM)"), ("Molecular biology", "Analytical chemistry", "Laboratory work"),
           ("Electronics", "Embedded systems", "FPGA"), ("Supply chain", "SAP and ERP"), ("Writing and content", "Journalism and editing", "Translation"), ("Legal research", "Policy analysis")]
NEAR = {}
for _group in RELATED:
    for _name in _group:
        NEAR.setdefault(_name, set()).update(x for x in _group if x != _name)


def named(text):
    """The skills in a short text such as your own list, in the order of the table above."""
    return [name for name, rx in SKILLS if rx.search(text or "")]


def own(profile):
    """Your skills that the table does not know, such as "harpsichord": they are looked for word by word."""
    return [x for x in (str(s).strip() for s in profile.get("skills") or []) if len(x) > 2 and not named(x + " ,")]


def mine(profile):
    """Your skills by the names used here, with what they imply."""
    out, todo = set(own(profile)), named(" , ".join(str(x) for x in profile.get("skills") or []) + " ,")
    while todo:
        name = todo.pop()
        if name not in out:
            out.add(name)
            todo += IMPLIES.get(name, [])
    return out


# Which part of the posting a heading opens, tried in this order. Requirements count double, the text about the company hardly.
HEADS = [(1, fit.SOFT_HEAD), (1, re.compile(r"about the (role|job|position|internship|opportunity|project)", re.I)),
         (2, re.compile(fit.HARD_HEAD.pattern + r"|(good|great|right) fit|what makes you|you.ll bring|you bring|skills\b|experience\b|background|ideal candidate|the candidate|you should|we.d love|you might|about your", re.I)),
         (1, re.compile(r"what you.ll (do|be doing|work)|you will (do|work)|responsibilit|your (role|mission|task|impact|job|work)|the (role|work)\b|impact|aufgaben|missions|projects?\b|day[- ]to[- ]day|you.ll work on|how you.ll", re.I)),
         (0.4, re.compile(r"^about\b|who we are|our (team|mission|values|culture|story|company)|the (company|team)|benefit|perk|offer\b|bieten|compensation|salary|\bpay\b|equal|diversity|why (join|us|work|you)|how to apply|process\b|"
                          r"location|logistics|what to expect|accommodat|privacy|you.ll (gain|learn|get)|legal|notice", re.I))]
CONNECT = re.compile(r"^[\s,/&*+-]*(?:(?:and/or|and|or|oder|und|ou|et|as well as|plus)\b[\s,/&-]*)?(?:(?:modern|some|basic|also|either|experience (?:with|in)|knowledge of)\s+)?$", re.I)
ANY_BEFORE = re.compile(r"(such as|e\.?g\.?,?|like|for example|for instance|including|include|one (?:or more )?of|at least one|any of|one of the following)\W{0,4}(?:\w+\W+){0,4}$", re.I)
ANY_AFTER = re.compile(r"^\W{0,3}(?:or |and |\()?\s*(?:a |an |any |some )?(?:similar|equivalent|other|others|another|comparable|related|etc|alike)\b", re.I)
# "A degree in Computer Science, Statistics or a related field" names subjects, not skills.
DEGREE = re.compile(r"\bdegree|\bpursuing\b|\benrol|\bstudying\b|\bstudents?\b|\bbachelor|\bmaster'?s|\bphd\b|\bmajor|related (?:technical )?(?:field|discipline)|field of study", re.I)
SUBJECTS = {"Mathematics", "Statistics", "Machine learning", "Robotics", "Data analysis", "Security", "NLP", "Computer vision", "Software design", "Quantitative finance", "Deep learning", "Economics", "Accounting", "Bioinformatics",
            "Electronics", "Supply chain", "Graphic design", "Journalism and editing", "Structural engineering", "Control systems", "Translation"}


def _lines(text):
    """(sentence, weight) in reading order."""
    weight, known = 0.4, False
    out = []
    for line in fit._tidy(text).split("\n"):
        line = line.strip(" \t-*\u2022\u00b7\u25cf\u2013")
        if not line:
            continue
        low = fold(line)
        if len(line) < 70 and (line.endswith(":") or not re.search(r"[.!?;]$", line)) and len(low.split()) <= 9 and not re.search(r"\d", low):
            opened = next((w for w, rx in HEADS if rx.search(low)), None)
            if opened:
                weight, known = opened, True
        for s in re.split(r"(?<=[.!?;])\s+(?=[A-Z0-9\"'(])", line):
            out.append((s, min(weight, 1) if weight > 1 and fit.SOFT.search(fold(s)) else weight))
    return out if known else [(s, 1) for s, _ in out]


def needs(text, company="", extra=()):
    """[[names, weight], ...]: the skills a posting names. Several names in one entry mean "one of these".

    extra: skills of your own that the table does not know, see own()."""
    lines = _lines(text or "")
    whole, starts, at = "\n".join(s for s, _ in lines), [], 0
    for s, _ in lines:
        starts.append(at)
        at += len(s) + 1
    hits, company_words = {}, set(named(company)) if company else set()
    more = [(x, re.compile(r"(?<!\w)%s(?!\w)" % r"\s+".join(re.escape(w) for w in x.split()), re.I)) for x in extra]
    for name, rx in SKILLS + more:
        if name in company_words:
            continue  # "Snowflake" in a posting of Snowflake is the company
        for m in rx.finditer(whole):
            hits.setdefault(bisect.bisect_right(starts, m.start()) - 1, []).append((m.start(), m.end(), name))
    single, groups = {}, {}
    for i, found in sorted(hits.items()):
        weight, end_of_line, group = lines[i][1], starts[i] + len(lines[i][0]), []

        def close():
            if not group:
                return
            between = " ".join(whole[a[1]:b[0]] for a, b in zip(group, group[1:]))
            names = list(dict.fromkeys(g[2] for g in group))
            one_of = len(names) > 1 and (re.search(r"/|\b(?:or|oder|ou)\b", between, re.I) or ANY_BEFORE.search(whole[max(starts[i], group[0][0] - 60):group[0][0]])
                                         or ANY_AFTER.search(whole[group[-1][1]:min(end_of_line, group[-1][1] + 30)])
                                         or (len(names) > 2 and any(set(names) <= set(g) for g in RELATED)))  # "we use Ruby, Java, Go and Scala"
            if one_of:
                key = tuple(sorted(names))
                if groups.get(key, ([], 0))[1] < weight:
                    groups[key] = (names, weight)
            else:
                w = round(weight * min(1.0, 3.0 / len(names)), 1)
                for n in names:
                    single[n] = max(single.get(n, 0), w)
            del group[:]

        for hit in sorted(found):
            if (group and hit[0] < group[-1][1]) or (hit[2] in SUBJECTS and DEGREE.search(lines[i][0])):
                continue  # inside the name before it, or the subject of a degree
            if group and not CONNECT.match(whole[group[-1][1]:hit[0]]):
                close()
            group.append(hit)
        close()
    out = [[[n], w] for n, w in single.items()] + [[n, w] for n, w in groups.values()]
    return sorted(out, key=lambda x: -x[1])[:40]


def read(text, profile, region="", title="", company=""):
    """What the app keeps about a posting's text: whether you can apply (fit.py) and the skills it names.

    region is the country, or the place in your list when the country is not known."""
    f = fit.judge(text, profile, region, title)
    if (text or "").strip():
        f["needs"] = needs(text, company, own(profile))
    return f


# ---------------------------------------------------------------- the score
WISH = {3: "what you want most", 2: "on your list", 1: "a little on your list"}


def _skills(items, have):
    """(share 0-1 or None, has, lacks, how many of the entries you cover)."""
    got = total = 0.0
    has, lacks, covered = [], [], 0
    for names, weight in items:
        own = [n for n in names if n in have]
        credit = 1.0 if own else 0.5 if any(NEAR.get(n, set()) & have for n in names) else 0.0
        got, total = got + weight * credit, total + weight
        covered += bool(own)
        has += [n for n in own if n not in has]
        if not own:
            label = " or ".join(names[:3]) + (" or others" if len(names) > 3 else "")
            if label not in lacks:
                lacks.append(label)
    lacks = [x for x in lacks if " or " in x or not any(x in y.split(" or ") for y in lacks if y != x)]
    return (got + 1.2) / (total + 2), has, lacks, covered  # a posting that names one skill says little, so it stays near the middle


def of(x, profile, have=None):
    """The score of a match or an application: total, the four parts, and your skills against the posting."""
    prefs, f = profile.get("search") or {}, x.get("fit") or {}
    verdict = f.get("verdict") or "unread"
    title = x.get("title") or x.get("role") or ""
    parts, has, lacks = [], [], []

    roles = prefs.get("roles") or {}
    wanted = fields.kinds(title, prefs, "news.ycombinator" in (x.get("url") or ""), x.get("dept") or "")
    if x.get("kind") == "research" and fields.level(roles.get("research", 2)):
        wanted = sorted(wanted + [(fields.level(roles.get("research", 2)), "Research")], key=lambda k: -k[0])
    level, name = wanted[0] if wanted else (0, "")
    parts.append(["Role", {3: 30, 2: 23, 1: 14, 0: 6}[level], ROLE, "%s, %s" % (name, WISH[level]) if level else "Not a kind of work on your list"])

    have = mine(profile) if have is None else have
    if verdict == "unread" or "needs" not in f:
        parts.append(["Skills", SKILL // 2, SKILL, "Not %s yet, so this counts half" % ("read" if verdict == "unread" else "compared")])
    elif not have:
        parts.append(["Skills", SKILL // 2, SKILL, "Add your skills to your profile to compare them"])
    elif not f["needs"]:
        parts.append(["Skills", round(SKILL * 0.6), SKILL, "The posting names no skills"])
    else:
        share, has, lacks, covered = _skills(f["needs"], have)
        n = len(f["needs"])  # "Python, Java or Go" is one of them
        words = "You meet %s of the %d things it asks for" % (covered or "none", n) if n > 1 else "It asks for one thing, and %s" % ("you have it" if covered else "it is not on your list")
        parts.append(["Skills", round(SKILL * share ** 1.25), SKILL, words])

    asks = int(f.get("asks") or 1)
    points, words = {"open": (APPLY, "Nothing rules you out"),
                     "check": (max(5, APPLY - 6 * asks - (5 if f.get("visa") else 0)), "%d %s to check%s" % (asks, "point" if asks == 1 else "points", ", the visa above all" if f.get("visa") else "")),
                     "closed": (0, (f.get("why") or ["Closed to you"])[0]), "unread": (APPLY // 2, "Not read yet, so this counts half")}.get(verdict, (APPLY // 2, "Not known"))
    parts.append(["Can you apply", points, APPLY, words])

    region, wish = x.get("region") or "Other", prefs.get("regions") or {}
    level = fields.level(wish.get(region, 0)) if wish else 2
    where = {"Other": "Elsewhere", "Remote": "Remote work", "US": "The US", "UK": "The UK", "EU": "The EU"}.get(region, places.label(region))
    if region == "Other" and not (x.get("location") or "").strip():
        parts.append(["Place", PLACE // 2, PLACE, "No place given, so this counts half"])
    else:
        parts.append(["Place", {3: 15, 2: 11, 1: 6, 0: 0}[level], PLACE, "%s, %s" % (where, WISH[level]) if level else "%s, not on your list" % where])

    total = sum(p[1] for p in parts)
    if verdict == "closed" or x.get("state") in ("closed", "gone"):
        total = min(total, CLOSED_LIMIT)
    return {"total": total, "parts": parts, "has": has[:12], "lacks": lacks[:9], "sure": verdict != "unread" and "needs" in f}
