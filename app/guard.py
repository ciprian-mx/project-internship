"""Keeps personal data out of the public repository.

.gitignore already leaves private/ and documents out. This is the second lock: before every commit
it checks the names and the content of what is about to be committed, also when someone used
"git add --force" or pasted a real letter into an example. It compares the files with your own
profile, letters, answers and keys, here on your computer.

    python -m app guard            everything git would publish now
    python -m app guard --staged   what the next commit contains (used by .githooks/pre-commit)
"""
import re
import subprocess
import unicodedata
from pathlib import Path

from . import models, paths, people, practice
from .store import Store, StoreError
from .util import fold, read_text

DOCUMENTS = re.compile(r"\.(pdf|docx?|odt|rtf|tex|pages|csv|tsv|xlsx?|ods|eml|msg|ics|vcf|zip|7z|rar|db|sqlite3?|log|pem|key|p12|pfx|env)$", re.I)
PICTURES = re.compile(r"\.(png|jpe?g|gif|webp|heic|bmp|tiff?)$", re.I)
PICTURE_PLACES = ("docs/", "app/web/")
SECRETS = [
    ("a private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY")),
    ("an access key", re.compile(r"\b(sk-[A-Za-z0-9_-]{20,}|(gsk|hf|npm|gh[pousr])_[A-Za-z0-9]{30,}|(xai|pplx)-[A-Za-z0-9]{30,}|sk_live_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{30,}|glpat-[A-Za-z0-9_-]{20,}|"
                                 r"AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|AQ\.[A-Za-z0-9_-]{30,}|xox[abprs]-[0-9A-Za-z-]{10,}|eyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,})")),
]
NAME, FULL_NAME, PASSAGE = "your last name", "your full name", "a passage from your letters or answers"
COMPANIES = "config/companies.json"  # hundreds of company names; some are also people's names
PHONE = re.compile(r"(?<!\w)\+\d{1,3}[ .-]?\(?\d{2,4}\)?(?:[ .-]?\d{2,4}){2,3}(?!\d)")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+\.)+[A-Za-z]{2,}")
FINE_EMAIL = re.compile(r"@((.+\.)?example\.(com|org|net)|users\.noreply\.github\.com|(.+\.)?(test|example))$", re.I)


def git(*args):
    r = subprocess.run(["git", "-c", "core.quotepath=off"] + list(args), cwd=str(paths.ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip() or "git failed")
    return r.stdout


def personal(profile, texts=(), keys=(), known=()):
    """{what it is: [values]} that must never appear in a public file, taken from your own data."""
    p, out = profile.get("person") or {}, {}

    def add(label, *values):
        values = [v for v in values if v]
        if values:
            out[label] = out.get(label, []) + values
    digits = re.sub(r"\D", "", p.get("phone") or "")
    handle = re.search(r"linkedin\.com/in/([^/?#]+)", p.get("linkedin") or "")
    site = re.sub(r"^https?://(www\.)?", "", fold(p.get("website") or "")).rstrip("/")
    add("your email address", fold(p.get("email") or ""))
    add("the address of another inbox of yours", *[fold(x.get("address") or "") for x in profile.get("inboxes") or []])
    add("your phone number", digits[-9:] if len(digits) >= 8 else "")
    add(NAME, p["last_name"] if len(p.get("last_name") or "") >= 4 else "")
    first, last = [re.sub(r"[\W_]+", r"[\\W_]*", fold(p.get(k) or "").strip()) for k in ("first_name", "last_name")]
    add(FULL_NAME, r"%s[\W_]{0,3}%s|%s[\W_]{0,3}%s" % (first, last, last, first) if first and last else "")  # also as in a link or a file name
    add("your LinkedIn address", fold(handle.group(1)) if handle else "")
    add("your website", site if len(site) >= 6 else "")
    add("a detail from your profile", *[_flat(x.get("value") or "") for x in profile.get("extra") or [] if len(re.sub(r"\D", "", x.get("value") or "")) >= 5])  # an address, a student number
    add(PASSAGE, *{x for t in texts for x in map(_flat, re.split(r"\n\s*\n", t)) if len(x) >= 80 and "[" not in x and "{" not in x})
    add("the key of your model", *[k for k in keys if len(k) >= 12])
    add("somebody you know", *[_flat(p["name"]) for p in known if len(p["name"].split()) > 1], *[fold(p["email"]) for p in known if p.get("email")])
    return out


def _plain(text):
    """Without accents, but with capital letters."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def _flat(text):
    return re.sub(r"\s+", " ", fold(text)).strip()


def _all_of(store):
    """The same from everything in private/."""
    try:
        texts = [store.letter(a)["text"] for a in store.app_ids()] + [x.get("a") or "" for x in store.answers()]
        known = people.load(store).values()
        texts += [x for p in known for x in [p.get("message") or "", p.get("notes") or ""] + [y.get("text") or "" for y in p.get("log") or []]]
        texts += practice.texts(store)
        mine = personal(store.profile(), texts, [models.key_of(store, x) for x in models.PROVIDERS], known)
    except StoreError as e:
        raise RuntimeError(e)
    home = _flat(str(Path.home()).replace("\\", "/"))
    if store.exists() and home.count("/") >= 2:
        mine["the path of your own folder"] = [home]
    if _accepted("name"):
        mine.pop(NAME, None)
    return mine


def _accepted(what):
    """What you allowed once and for all with "git config internship.name ok"."""
    try:
        return git("config", "--get", "internship." + what).decode().strip() == "ok"
    except (RuntimeError, OSError):
        return False


def _has(label, value, name, text, flat, digits):
    if label in (NAME, FULL_NAME) and (name == COMPANIES or Path(name).name.upper().startswith("LICENSE")):
        return False  # a licence names its owner on purpose
    if label == FULL_NAME:
        return bool(re.search(value, flat))
    if label == NAME:  # as a word of its own, and written like a name: "Page" is one, "page" is not
        value = _plain(value)
        shapes = {value, value[:1].upper() + value[1:], value.upper()}
        return bool(re.search(r"(?<![^\W\d_])(%s)(?![^\W\d_])" % "|".join(map(re.escape, shapes)), _plain(text)))
    if label == "the key of your model":
        return value in text
    if label == "the path of your own folder":
        return value in re.sub(r"[\\/]+", "/", flat)
    return value in (digits if value.isdigit() and label == "your phone number" else flat)


def look(name, data, mine):
    """Reasons why this file should not be published."""
    low, why = name.lower(), []
    if low.startswith("private/") or "/private/" in low:
        why.append("it is in private/")
    if DOCUMENTS.search(low):
        why.append("files of this type usually hold personal data")
    if PICTURES.search(low) and not low.startswith(PICTURE_PLACES):
        why.append("pictures belong in docs/, after you checked that they show no personal data")
    if data is None or b"\0" in data[:4000]:
        return why
    text = data.decode("utf-8", "replace")
    flat, digits = _flat(text), re.sub(r"[\s().-]", "", text)
    why += ["it contains " + label for label, values in mine.items() if any(_has(label, v, name, text, flat, digits) for v in values)]
    why += ["it contains " + label for label, pattern in SECRETS if pattern.search(text)]
    if "it contains your phone number" not in why and any(m.group(0).count("0") < 8 for m in PHONE.finditer(text)):
        why.append("it contains a phone number")  # +40 700 000 000 is an example, not a number
    if any(not FINE_EMAIL.search(m.group(0)) for m in EMAIL.finditer(text)) and "it contains your email address" not in why:
        why.append("it contains an email address")
    return why


def check(staged=False):
    """[(file, [reasons])] for everything git would publish, how many files that are, and those that name you by your first name."""
    store, called, first = Store(), [], ""
    mine = _all_of(store) if store.exists() else {}
    if store.exists():
        first = (store.profile().get("person") or {}).get("first_name") or ""
    if staged:
        names = [n for n in git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").decode("utf-8", "replace").split("\0") if n]
    else:
        names = [n for n in git("ls-files", "--cached", "--others", "--exclude-standard", "-z").decode("utf-8", "replace").split("\0") if n]
    out = []
    for n in dict.fromkeys(names):
        if staged:
            data = git("show", ":" + n)
        else:
            f = paths.ROOT / n
            data = f.read_bytes() if f.is_file() else None
        why = look(n, data, mine)
        if why:
            out.append((n, why))
        elif len(first) >= 3 and data and n != COMPANIES and _has(NAME, first[:1].upper() + first[1:], n, data.decode("utf-8", "replace"), "", ""):
            called.append(n)
    return out, len(set(names)), called


def commit_email():
    """The address that the next commit shows to everyone, or "" when it is GitHub's private one or you accepted it."""
    try:
        who = re.search(r"<([^>]*)>", git("var", "GIT_AUTHOR_IDENT").decode("utf-8", "replace"))
    except (RuntimeError, OSError):
        return ""
    return "" if not who or who.group(1).endswith("@users.noreply.github.com") or _accepted("email") else who.group(1)


def main(staged=False):
    try:
        problems, count, called = check(staged)
    except (RuntimeError, OSError) as e:
        print("The privacy check could not run: %s" % e)
        return 1
    email = commit_email()
    if email:
        print("Your commits would show %s to everyone, and .gitignore cannot hide that." % email)
        print("Use the private address that GitHub shows under Settings, Emails:")
        print('    git config user.email "12345678+name@users.noreply.github.com"')
        print("If you do not mind, say so once with: git config internship.email ok\n")
    if called:
        print("Your first name, or a word that looks like it, is in: %s. That is up to you.\n" % ", ".join(called[:8]))
    if not problems:
        print("Privacy check: %d files, nothing personal found in them." % count)
        return 1 if email and staged else 0
    print("Privacy check: do not publish these files yet.\n")
    for name, why in problems:
        print("  %s\n    %s" % (name, "; ".join(why)))
    print("\nTake a file out of the commit with: git restore --staged <file>")
    if any("it contains " + NAME in why for _, why in problems):
        print("If your last name is also an ordinary word and this is a false alarm: git config internship.name ok")
    print("If a file is really fine, commit with: git commit --no-verify")
    return 1


def install_hook():
    """Points git at .githooks, once per clone. Returns True when it was switched on now."""
    try:
        for name in (".githooks/pre-commit", "start.sh"):
            (paths.ROOT / name).chmod(0o755)  # a commit made on Windows forgets that these can be run
    except OSError:
        pass
    config = paths.ROOT / ".git" / "config"
    text = read_text(config, None)
    if text is None or re.search(r"(?im)^\s*hookspath\s*=", text):
        return False
    try:
        subprocess.run(["git", "config", "core.hooksPath", ".githooks"], cwd=str(paths.ROOT), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        # GitHub Desktop brings its own git, which is not on the path, but it reads the same file.
        with open(config, "a", encoding="utf-8", newline="\n") as f:
            f.write("%s[core]\n\thooksPath = .githooks\n" % ("" if text.endswith("\n") else "\n"))
    return True
