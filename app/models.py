"""Connects a language model of your choice and asks it one question at a time.

    program   an assistant that you already use with your subscription: Codex (ChatGPT), Antigravity, Claude Code
    key       a service that you pay by use, with its key
    local     a model that runs on this computer: Ollama, LM Studio

ask() returns plain text and nothing else: the model gets no tools, no files and no access to this folder. Programs
run in an empty temporary folder with their own restrictions switched on, because the question contains the text of a
posting, and that text comes from a website. What is asked, and what happens with the answer: app/assistant.py.
"""
import base64
import ipaddress
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from . import net
from .net import AGENT
from .store import KEYS, StoreError
from .util import read_text

WINDOWS = sys.platform.startswith("win")
SECONDS = 420  # a careful letter can take a few minutes
PROVIDERS = {
    "codex": {"name": "ChatGPT", "how": "program", "about": "Uses your ChatGPT plan through Codex, OpenAI's program.", "program": "codex", "get": "https://developers.openai.com/codex/cli", "login": ["login"], "status": ["login", "status"]},
    "antigravity": {"name": "Antigravity", "how": "program", "about": "Uses your Google account through agy, the command line of Antigravity.", "program": "agy",
                    "get": "https://antigravity.google/docs/cli/install", "login": ["login"], "status": ["login", "--status"]},
    "claude_code": {"name": "Claude", "how": "program", "about": "Uses your Claude plan through Claude Code.", "program": "claude", "get": "https://code.claude.com/docs/en/setup", "login": ["auth", "login"], "status": ["auth", "status"],
                    "models": ["opus", "sonnet", "haiku"]},
    "openai": {"name": "OpenAI", "how": "key", "about": "The models behind ChatGPT, paid by use.", "base": "https://api.openai.com/v1", "get": "https://platform.openai.com/api-keys", "env": "OPENAI_API_KEY",
               "model": "gpt-6.2-sol"},
    "gemini": {"name": "Google Gemini", "how": "key", "about": "The models behind Antigravity and the Gemini app.", "base": "https://generativelanguage.googleapis.com/v1beta/openai", "get": "https://aistudio.google.com/apikey",
               "env": "GEMINI_API_KEY", "model": "gemini-helium"},
    "anthropic": {"name": "Anthropic", "how": "key", "about": "The Claude models, paid by use. Anthropic keeps requests to its largest models for 30 days.", "base": "https://api.anthropic.com/v1",
                  "get": "https://platform.claude.com/settings/keys", "env": "ANTHROPIC_API_KEY", "model": "claude-opus-5-6"},
    "openrouter": {"name": "OpenRouter", "how": "key", "about": "Hundreds of models from many makers with one key, some of them free.", "base": "https://openrouter.ai/api/v1", "get": "https://openrouter.ai/settings/keys",
                   "env": "OPENROUTER_API_KEY", "model": "openrouter/auto"},
    "ollama": {"name": "Ollama", "how": "local", "about": "Nothing leaves this computer. Letters are weaker than from a large model.", "base": "http://localhost:11434", "get": "https://ollama.com/download"},
    "lmstudio": {"name": "LM Studio", "how": "local", "about": "Nothing leaves this computer. Start its server first, under Developer.", "base": "http://localhost:1234/v1", "get": "https://lmstudio.ai/download"},
    "other": {"name": "Another service", "how": "address", "about": "Any service that speaks the language of the OpenAI API: Mistral, Groq, DeepSeek, your university.", "base": ""},
}
MODEL_NAME = re.compile(r"^[A-Za-z0-9~][\w.:/@+\- ()]{0,119}$")
NOT_FOR_TEXT = re.compile(r"image|audio|tts|speech|whisper|transcri|translat|realtime|live|embed|moderation|dall-e|sora|veo|imagen|lyria|video|computer-use|robotics|rerank|guard|aqa|cyber|babbage|davinci|instruct", re.I)


LIMIT = re.compile(r"(?:usage|rate|session|weekly|daily|spend\w*|message|request) limit|limit (?:reached|exceeded)|(?:hit|reached) your [\w ,-]{0,40}limit|out of (?:credits?|usage|quota)|quota|too many requests|credit balance", re.I)


class Problem(StoreError):
    """What went wrong with the model, in a sentence that says what to do."""

    def __init__(self, text, sign_in=False, stops=None):
        """sign_in: the person has to sign in first. stops: the next question would fail in the same way. limit: that ends by itself."""
        text = str(text).strip()
        super().__init__(text if text.endswith((".", "!", "?", "”")) else text + ".")
        self.sign_in, self.limit = sign_in, bool(LIMIT.search(text)) and not sign_in
        self.stops = bool(sign_in or self.limit if stops is None else stops)


# ---------------------------------------------------------------- what you chose
def clean_choice(c):
    """Checks {provider, model, base} as it comes from the page or from profile.json."""
    c = c if isinstance(c, dict) else {}
    provider, model = str(c.get("provider") or ""), str(c.get("model") or "").strip()
    if provider and provider not in PROVIDERS:
        raise Problem("Unknown assistant: %s" % provider[:40])
    if model and not MODEL_NAME.match(model):
        raise Problem("That is not the name of a model.")
    base = clean_base(c.get("base")) if provider and PROVIDERS[provider]["how"] in ("local", "address") else ""
    return {"provider": provider, "model": model if provider else "", "base": re.sub(r"/v1$", "", base) if provider == "ollama" else base}


def clean_base(url):
    """The address of a service. Without encryption only inside your own computer or network."""
    url = re.sub(r"/(chat/completions|completions|models|responses)/?$", "", str(url or "").strip()).rstrip("/")
    if not url:
        return ""
    try:
        u = urlsplit(url if "://" in url else "https://" + url)
        ok = u.scheme in ("http", "https") and u.hostname and not u.username and not u.query and not re.match(r"https?:$", url) and (u.port or True)
    except ValueError:
        ok = False
    if not ok:
        raise Problem("Write the address like this: https://api.example.com/v1")
    if u.scheme == "http" and not is_near(u.hostname):
        raise Problem("Use an address that starts with https://, otherwise your key and your CV travel unencrypted.")
    return u.geturl()


def is_near(host):
    """This computer, or one in your own network."""
    if host in ("localhost",) or host.endswith((".localhost", ".local")):
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


def chosen(profile):
    try:
        return clean_choice(profile.get("assistant"))
    except StoreError:
        return {"provider": "", "model": "", "base": ""}


def base_of(choice):
    return (choice.get("base") or PROVIDERS[choice["provider"]].get("base") or "").rstrip("/")


# ---------------------------------------------------------------- keys
def _dpapi(data, unlock=False):
    """Windows encrypts for your user account: a copy of the file is of no use on another computer or to another person."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    buffer = ctypes.create_string_buffer(data, len(data))
    given, result = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), Blob()
    call = ctypes.windll.crypt32.CryptUnprotectData if unlock else ctypes.windll.crypt32.CryptProtectData
    if not call(ctypes.byref(given), None, None, None, None, 1, ctypes.byref(result)):
        raise OSError("Windows could not %s the key." % ("open" if unlock else "encrypt"))
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(result.data)


def _keys(store):
    try:
        d = json.loads(read_text(store.path(KEYS), "{}") or "{}")
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def save_key(store, provider, key):
    """Keeps a key in private/keys.json, or takes it away when it is empty. The page never gets it back."""
    key = str(key or "").strip()
    if key and (len(key) > 600 or re.search(r"\s", key) or not key.isascii()):
        raise Problem("That does not look like a key. Copy it again, without spaces.")
    with store.lock:
        d = _keys(store)
        d.pop(provider, None)
        if key:
            try:
                d[provider] = {"windows": base64.b64encode(_dpapi(key.encode("ascii"))).decode("ascii")} if WINDOWS else {"plain": key}
            except (OSError, AttributeError):
                d[provider] = {"plain": key}
        path = store.path(KEYS)
        path.parent.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(d, f)
        if not WINDOWS:
            os.chmod(str(path), 0o600)


def key_of(store, provider):
    """The key you saved, or the one in the usual environment variable."""
    entry = _keys(store).get(provider) or {}
    if entry.get("windows"):
        try:
            return _dpapi(base64.b64decode(entry["windows"]), unlock=True).decode("ascii")
        except (OSError, ValueError, AttributeError):
            return ""  # the folder was copied from another computer
    return entry.get("plain") or os.environ.get(PROVIDERS[provider].get("env") or "", "").strip()


# ---------------------------------------------------------------- programs
def _search_path():
    """Where programs are, including those that were installed after the app was started."""
    parts = [os.environ.get("PATH") or ""]
    if WINDOWS:
        import winreg
        for root, name in ((winreg.HKEY_CURRENT_USER, "Environment"), (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
            try:
                with winreg.OpenKey(root, name) as k:
                    parts.append(os.path.expandvars(str(winreg.QueryValueEx(k, "Path")[0])))
            except OSError:
                pass
        parts.append(os.path.expandvars(r"%APPDATA%\npm"))
    else:
        parts += ["/usr/local/bin", "/opt/homebrew/bin", str(Path.home() / ".npm-global" / "bin")]
    parts.append(str(Path.home() / ".local" / "bin"))
    return os.pathsep.join(x for x in parts if x)


def program(provider):
    """The full path of a provider's program, or ""."""
    return shutil.which(PROVIDERS[provider]["program"], path=_search_path()) or ""


def _environment():
    """The app may have been started from inside Claude Code. What that session set for itself must not reach the program."""
    env = dict(os.environ)
    if env.get("CLAUDECODE"):
        yours = ("CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_GIT_BASH_PATH")
        env = {k: v for k, v in env.items() if k in yours or not re.match(r"CLAUDECODE$|CLAUDE_CODE_|CLAUDE_AGENT_SDK_|CLAUDE_EFFORT$|ANTHROPIC_BASE_URL$", k)}
    env.update(PATH=_search_path(), NO_COLOR="1")
    return env


def _launch(cmd, question, folder, seconds, stop=None):
    """Runs a program with the question on its standard input. Files instead of pipes, so nothing can get stuck."""
    (folder / "question").write_bytes(question.encode("utf-8"))
    how = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {"start_new_session": True}
    with open(folder / "question", "rb") as i, open(folder / "out", "wb") as o, open(folder / "err", "wb") as e:
        p = subprocess.Popen(cmd, stdin=i, stdout=o, stderr=e, cwd=str(folder / "work"), env=_environment(), **how)
        end = time.monotonic() + seconds
        while p.poll() is None:
            if (stop and stop.is_set()) or time.monotonic() > end:
                _end(p)
                raise Problem("Stopped." if stop and stop.is_set() else "There was no answer within %d minutes. Try again." % round(seconds / 60))
            time.sleep(0.15)
    read = lambda name: (folder / name).read_bytes().decode("utf-8", "replace")
    return p.returncode, read("out"), read("err")


def _end(p):
    """Ends a program and everything it started."""
    try:
        if WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW, timeout=20)
        else:
            os.killpg(p.pid, 9)
    except (OSError, subprocess.SubprocessError):
        p.kill()
    try:
        p.wait(10)
    except subprocess.TimeoutExpired:
        pass


def _codex(exe, model, question, folder):
    """https://developers.openai.com/codex/noninteractive"""
    must = [exe, "exec", "--skip-git-repo-check", "--sandbox", "read-only", "-o", str(folder / "answer")] + (["-m", model] if model else [])
    return must, ["--ephemeral", "--ignore-user-config", "--ignore-rules"], ["-"], question, lambda out: read_text(folder / "answer")


def _antigravity(exe, model, question, folder):
    """https://antigravity.google/docs/cli/headless: long questions only fit through its stream of events.
    With accept-edits it may write into the empty folder. Everything else would need a yes, and nobody is there to give it."""
    def answer(out):
        for line in reversed(out.splitlines()):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("event") == "result":
                r = d.get("result") or {}
                if r.get("status") not in (None, "SUCCESS"):
                    raise Problem(_short(r.get("error")) or "Antigravity stopped without an answer.")
                return r.get("response") or ""
        return ""
    must = [exe, "--input-format", "stream-json", "--output-format", "stream-json", "--sandbox", "--mode", "accept-edits"] + (["--model", model] if model else [])
    return must, [], [], json.dumps({"event": "user", "message": {"content": question}}) + "\n", answer


def _claude_code(exe, model, question, folder):
    """https://code.claude.com/docs/en/headless: no tools at all, and none of your own settings or servers."""
    def answer(out):
        try:
            d = json.loads(out)
        except ValueError:
            return out
        if d.get("is_error"):
            raise Problem(_short(d.get("result")) or "Claude Code stopped without an answer.")
        return d.get("result") or ""
    must = [exe, "-p", "--output-format", "json", "--tools", "", "--strict-mcp-config"] + (["--model", model] if model else [])
    return must, ["--safe-mode", "--no-session-persistence"], [], question, answer


SIGNED_OUT = re.compile(r"not (?:logged|signed) in|authentication required|please (?:run|sign|log)|/login|codex login|log ?in (?:again|required|to)|unauthori[sz]ed|\b401\b|invalid (?:api key|authentication)|token (?:has )?expired|oauth", re.I)
OLD = re.compile(r"unexpected argument|unknown (?:option|argument|flag|shorthand|command)|unrecognized (?:option|argument|flag|subcommand)|flag provided but not defined", re.I)


def _by_program(choice, question, seconds, stop):
    p, exe = PROVIDERS[choice["provider"]], program(choice["provider"])
    if not exe:
        raise Problem("The program “%s” is not installed on this computer. Install it, sign in, and try again: %s" % (p["program"], p["get"]), stops=True)
    folder = Path(tempfile.mkdtemp(prefix="internship-question-"))
    try:
        (folder / "work").mkdir()
        must, extra, last, given, answer = {"codex": _codex, "antigravity": _antigravity, "claude_code": _claude_code}[choice["provider"]](exe, choice["model"], question, folder)
        code, out, err = _launch(must + extra + last, given, folder, seconds, stop)
        if code and extra and OLD.search(err):  # an older version that does not know the newest restrictions; the important ones are in "must"
            code, out, err = _launch(must + last, given, folder, seconds, stop)
        said = (err + "\n" + out)[-6000:]
        if code and OLD.search(err):
            raise Problem("This version of %s is too old for the app. Update it and try again." % p["program"])
        try:
            text = answer(out)
        except Problem as e:
            if SIGNED_OUT.search(str(e)):
                raise Problem(_sign_in(p), sign_in=True)
            raise
        if text.strip() and not code:
            return text
        if SIGNED_OUT.search(said):
            raise Problem(_sign_in(p), sign_in=True)
        lines = [x.strip() for x in said.splitlines() if x.strip()]
        raise Problem("%s gave no answer. %s" % (p["name"], _short(lines[-1]) if lines else "Open it once in a terminal to see why."))
    except OSError as e:
        raise Problem("%s could not be started: %s" % (p["program"], e))
    finally:
        shutil.rmtree(str(folder), ignore_errors=True)


def login_command(provider):
    p = PROVIDERS[provider]
    return " ".join([p["program"]] + p["login"])


def _sign_in(p):
    return "You are not signed in to %s. Sign in and try again: the button is in the settings, or run “%s” in a terminal." % (p["name"], " ".join([p["program"]] + p["login"]))


def signed_in(provider):
    """True or False as the program itself says, None when it does not say. It opens nothing and reads no files of the program."""
    exe = program(provider)
    if not exe:
        return False
    how = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}
    try:
        r = subprocess.run([exe] + PROVIDERS[provider]["status"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=_environment(), cwd=tempfile.gettempdir(), timeout=25, **how)
    except (OSError, subprocess.SubprocessError):
        return None
    return None if r.returncode and OLD.search(r.stdout.decode("utf-8", "replace")) else r.returncode == 0


def open_terminal(cmd, folder=None, title="Internship app"):
    """Runs a command in a new terminal window that you can see and answer. False when this computer has no terminal that the app knows."""
    folder, env = str(folder or Path.home()), dict(_environment(), **{"NO_COLOR": os.environ.get("NO_COLOR", "")})
    if not env["NO_COLOR"]:
        del env["NO_COLOR"]  # here a person reads what the program writes
    if WINDOWS:
        # cmd keeps the window open when something goes wrong, so that the message can be read
        subprocess.Popen('cmd.exe /d /s /c "title %s & %s || pause"' % (title, subprocess.list2cmdline(cmd)), cwd=folder, env=env, creationflags=subprocess.CREATE_NEW_CONSOLE)
        return True
    line = "cd %s && export PATH=%s && clear && %s" % (shlex.quote(folder), shlex.quote(env["PATH"]), " ".join(shlex.quote(x) for x in cmd))
    script = Path(tempfile.mkdtemp(prefix="internship-terminal-")) / "start.command"
    script.write_text("#!/bin/sh\nrm -rf %s\n%s\n" % (shlex.quote(str(script.parent)), line), encoding="utf-8")
    script.chmod(0o700)
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-a", "Terminal", str(script)])
        return True
    for name, before in (("x-terminal-emulator", ["-e"]), ("gnome-terminal", ["--"]), ("konsole", ["-e"]), ("xfce4-terminal", ["-x"]), ("xterm", ["-e"])):
        if shutil.which(name):
            subprocess.Popen([name] + before + [str(script)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return True
    shutil.rmtree(str(script.parent), ignore_errors=True)
    return False


def sign_in(provider):
    """Opens a terminal with the program's own sign-in, which goes on in the browser. The app never sees a password or a token."""
    if PROVIDERS.get(provider, {}).get("how") != "program":
        raise Problem("This service works with a key, not with a sign-in.")
    exe = program(provider)
    if not exe:
        raise Problem("The program “%s” is not installed on this computer yet. Install it first: %s" % (PROVIDERS[provider]["program"], PROVIDERS[provider]["get"]))
    if not open_terminal([exe] + PROVIDERS[provider]["login"], title="Sign in to %s" % PROVIDERS[provider]["name"]):
        raise Problem("Open a terminal and run “%s”." % login_command(provider))


# What an assistant with hands is started with when it should work in the folder of the app, together with you.
HANDS = {"claude_code": lambda exe, text, browser: [exe] + (["--chrome"] if browser else []) + [text], "codex": lambda exe, text, browser: [exe, text], "antigravity": lambda exe, text, browser: [exe, "-i", text]}


def start_in_folder(provider, text, folder, browser=False):
    """Opens the assistant itself in the folder of the app, with a first task. You see everything it does and say yes or no."""
    exe = program(provider) if provider in HANDS else ""
    if not exe:
        raise Problem("There is no assistant on this computer that could do this. Copy the task and give it to one that can open a folder.")
    # the text holds the names of companies and roles from the web, so nothing may stay in it that a command line reads
    text = re.sub(r"\s*%", " percent", re.sub(r"[\s\x00-\x1f]+", " ", text).replace('"', "'"))
    if not open_terminal(HANDS[provider](exe, text, browser), folder, PROVIDERS[provider]["name"]):
        raise Problem("The app found no terminal on this computer. Copy the task instead.")


# ---------------------------------------------------------------- services and local models
class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kw):
        return None  # a key must not follow to another address


def _short(text, limit=300):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"


def _said(raw):
    """The message inside an error, as the different services write it."""
    try:
        d = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return ""
    d = d[0] if isinstance(d, list) and d else d
    e = d.get("error", d) if isinstance(d, dict) else d
    return _short(e.get("message") or e.get("detail") if isinstance(e, dict) else e)


def _call(choice, path, headers=None, body=None, seconds=30, stop=None):
    p, who, near = PROVIDERS[choice["provider"]], name_of(choice), is_near(urlsplit(base_of(choice)).hostname or "")
    head = dict({"User-Agent": AGENT["User-Agent"], "Accept": "application/json"}, **({"Content-Type": "application/json"} if body is not None else {}))
    head.update(headers or {})
    wait = [3, 12]
    while True:
        began, opener = time.perf_counter(), net.opener(_Stay, *([urllib.request.ProxyHandler({})] if near else []))
        try:
            req = urllib.request.Request(base_of(choice) + path, data=None if body is None else json.dumps(body).encode("utf-8"), headers=head)
            with opener.open(req, timeout=seconds) as r:
                return json.loads(r.read(32 * 1024 * 1024).decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            said = _said(e.read(200000))
            broke = re.search(r"quota|credit|billing|balance|spend", said, re.I)
            if e.code in (429, 500, 502, 503, 504, 529) and wait and not broke and not (stop and stop.is_set()):
                asked = e.headers.get("Retry-After") or ""
                time.sleep(min(30, int(asked)) if asked.isdigit() else wait[0])
                wait.pop(0)
                continue
            raise Problem(_explain(e.code, said, who, choice, broke), stops=bool(broke) or e.code in (401, 402, 403, 404))
        except (socket.timeout, TimeoutError):
            raise Problem("%s did not answer in time. Try again." % who)
        except (urllib.error.URLError, OSError) as e:
            if net.learnt(base_of(choice), e, began):
                continue
            if isinstance(getattr(e, "reason", None), (socket.timeout, TimeoutError)):
                raise Problem("%s did not answer in time. Try again." % who)
            raise Problem("Nothing answers at %s. Start %s and try again." % (base_of(choice), who if p["how"] == "local" else "the service") if near else "%s cannot be reached. Check your connection." % who)
        except ValueError:
            raise Problem("%s answered with something that is not a model's answer. Check the address." % who)


def _explain(code, said, who, choice, broke):
    more = " It says: %s" % said if said else ""
    if broke or code == 402:
        return "The account at %s has no credit left, or reached its limit.%s" % (who, more)
    if code in (401, 403):
        return "%s did not accept the key.%s" % (who, more)
    if code == 404:
        return "%s does not know the model “%s”. Choose another one in the settings.%s" % (who, choice["model"], more)
    if code == 413 or re.search(r"context|too long|maximum.{0,20}tokens", said, re.I):
        return "The question is too long for this model. Choose a larger one.%s" % more
    if code == 429 or code >= 500:
        return "%s is busy. Try again in a few minutes.%s" % (who, more)
    return "%s refused the question (%d).%s" % (who, code, more)


CUT = "The answer was cut off because it became too long. Ask for something shorter."
DECLINED = "The model declined to answer this. Change the request, or choose another model."


def _headers(choice, key):
    if choice["provider"] == "anthropic":
        return {"x-api-key": key, "anthropic-version": "2026-10-21"}
    return {"Authorization": "Bearer " + key} if key else {}


def _openai(choice, key, question, seconds, stop):
    d = _call(choice, "/responses", _headers(choice, key), {"model": choice["model"], "input": question, "store": False}, seconds, stop)
    parts = [c for o in d.get("output") or [] if o.get("type") == "message" for c in o.get("content") or []]
    if any(c.get("type") == "refusal" for c in parts):
        raise Problem(DECLINED)
    if d.get("status") == "incomplete":
        raise Problem(CUT if (d.get("incomplete_details") or {}).get("reason") == "max_output_tokens" else DECLINED)
    return "".join(c.get("text") or "" for c in parts if c.get("type") == "output_text")


def _anthropic(choice, key, question, seconds, stop):
    model, headers = choice["model"], _headers(choice, key)
    body = {"model": model, "max_tokens": 16000, "messages": [{"role": "user", "content": question}]}
    if re.match(r"claude-(?:fable|mythos|opus|sonnet|haiku)-5(?:-|$)", model):
        body["output_config"] = {"effort": "medium"}
    if re.match(r"claude-(?:fable-5-|opus-5|sonnet-5-[56])", model):  # another Claude model takes over when a safety filter stops this one by mistake
        body["fallbacks"], headers["anthropic-beta"] = "default", "server-side-fallback-2026-07-01"
    d = _call(choice, "/messages", headers, body, seconds, stop)
    if d.get("stop_reason") == "refusal":
        raise Problem(DECLINED)
    if d.get("stop_reason") == "max_tokens":
        raise Problem(CUT)
    return "".join(c.get("text") or "" for c in d.get("content") or [] if c.get("type") == "text")


def _ollama(choice, key, question, seconds, stop):
    """Its own interface, because only that one can make room for a CV and a posting."""
    d = _call(choice, "/api/chat", _headers(choice, key), {"model": choice["model"], "messages": [{"role": "user", "content": question}], "stream": False, "options": {"num_ctx": 16384}}, seconds, stop)
    if d.get("done_reason") == "length":
        raise Problem(CUT)
    return (d.get("message") or {}).get("content") or ""


def _chat(choice, key, question, seconds, stop):
    """The form that nearly every other service understands."""
    d = _call(choice, "/chat/completions", _headers(choice, key), {"model": choice["model"], "messages": [{"role": "user", "content": question}]}, seconds, stop)
    first = (d.get("choices") or [{}])[0]
    if first.get("finish_reason") == "length":
        raise Problem(CUT)
    if first.get("finish_reason") == "content_filter" or (first.get("message") or {}).get("refusal"):
        raise Problem(DECLINED)
    text = (first.get("message") or {}).get("content") or ""
    return "".join(x.get("text") or "" for x in text if isinstance(x, dict)) if isinstance(text, list) else text


TEST = "This is a test of the connection. Answer with one word: ready"


def ask(store, choice, question, seconds=SECONDS, stop=None, key=""):
    """The model's answer as plain text. Raises Problem with a sentence for the person. key: one that is not saved yet."""
    p = PROVIDERS.get(choice.get("provider"))
    if not p:
        raise Problem("No model is connected. Connect one in the settings.", stops=True)
    if p["how"] == "program":
        text = _by_program(choice, question, seconds, stop)
    else:
        key = key or key_of(store, choice["provider"])
        if p["how"] == "key" and not key:
            raise Problem("The key for %s is missing. Enter it in the settings." % p["name"], stops=True)
        if not choice["model"]:
            raise Problem("Choose a model in the settings.", stops=True)
        text = {"openai": _openai, "anthropic": _anthropic, "ollama": _ollama}.get(choice["provider"], _chat)(choice, key, question, seconds, stop)
    text = re.sub(r"(?s)<think(?:ing)?>.*?</think(?:ing)?>", "", text).strip()  # some local models think aloud
    if not text:
        raise Problem("%s gave an empty answer. Try again, or choose another model." % p["name"])
    return text


def names(store, choice, key=None):
    """The models that you can choose from, the newest first. This also shows whether a key works."""
    p = PROVIDERS[choice["provider"]]
    if p["how"] == "program":
        return p.get("models") or []
    head = _headers(choice, key if key is not None else key_of(store, choice["provider"]))
    if choice["provider"] == "ollama":
        return [m.get("name") for m in _call(choice, "/api/tags", head, seconds=8).get("models") or [] if m.get("name") and not NOT_FOR_TEXT.search(m["name"])]
    d = _call(choice, "/models" + ("?limit=100" if choice["provider"] == "anthropic" else ""), head, seconds=20)
    found = [m for m in (d.get("data") if isinstance(d, dict) else d) or [] if isinstance(m, dict) and m.get("id")]
    found.sort(key=lambda m: str(m.get("created") or m.get("created_at") or ""), reverse=True)
    out = [re.sub(r"^models/", "", str(m["id"])) for m in found]
    return [x for x in out if MODEL_NAME.match(x) and not NOT_FOR_TEXT.search(x) and (choice["provider"] != "openai" or re.match(r"(gpt|o\d|chat)", x))]


def connect(store, choice, key=""):
    """Tries a choice with a short question before it is saved: {choice, models}. Nothing is kept when it does not work.

    A list of models alone says too little: some services give it to everybody, and an account can be without credit."""
    choice, p = clean_choice(choice), PROVIDERS.get(choice.get("provider"))
    if not p:
        raise Problem("Choose an assistant first.")
    if p["how"] == "program":
        if not program(choice["provider"]):
            raise Problem("The program “%s” is not installed on this computer yet. Install it, sign in, and try again." % p["program"])
        if signed_in(choice["provider"]) is False:
            raise Problem(_sign_in(p), sign_in=True)
        ask(store, choice, TEST, 150)
        return {"choice": choice, "models": names(store, choice)}
    if p["how"] == "address" and not choice["base"]:
        raise Problem("Write the address of the service, for example https://api.example.com/v1")
    key = str(key or "").strip()
    if p["how"] == "key" and not (key or key_of(store, choice["provider"])):
        raise Problem("Paste the key first.")
    try:
        models = names(store, choice, key or None)
    except Problem:
        if p["how"] != "address" or not choice["model"]:
            raise
        models = []  # a small service may have no list; the question below decides
    if not models and p["how"] == "local":
        raise Problem("%s is running but has no model yet. Download one there first." % p["name"])
    if not choice["model"]:
        choice["model"] = p["model"] if p.get("model") in models or (p.get("model") and not models) or p.get("model") == "openrouter/auto" else (models or [""])[0]
    if p["how"] != "local":  # a model on this computer may need minutes to load; "Test it" is there for that
        ask(store, choice, TEST, 90, key=key)
    if key:
        save_key(store, choice["provider"], key)
    return {"choice": choice, "models": models}


_found, _hands = {"time": 0, "list": {}}, {"time": 0, "list": []}


def hands():
    """The programs on this computer that can do requests with your plan, and work in the folder of the app."""
    if time.time() - _hands["time"] > 30:
        _hands.update(time=time.time(), list=[k for k in PROVIDERS if k in HANDS and program(k)])
    return list(_hands["list"])


def look_around(fresh=False):
    """{provider: True} for the programs and local models that are ready on this computer."""
    if fresh or time.time() - _found["time"] > 60:
        out = {k: bool(program(k)) for k, p in PROVIDERS.items() if p["how"] == "program"}

        def answers(k):
            u = urlsplit(PROVIDERS[k]["base"])
            try:
                socket.create_connection((u.hostname, u.port), 0.6).close()
                out[k] = True
            except OSError:
                out[k] = False
        threads = [threading.Thread(target=answers, args=(k,), daemon=True) for k, p in PROVIDERS.items() if p["how"] == "local"]
        for t in threads:
            t.start()
        for t in threads:
            t.join(1.5)
        _found.update(time=time.time(), list=out)
        _hands["time"] = 0
    return dict(_found["list"])


def name_of(choice):
    """What to call a connected model in a sentence: "OpenAI", "mistral.ai"."""
    p = PROVIDERS.get(choice.get("provider")) or {}
    if p.get("how") != "address":
        return p.get("name") or ""
    try:
        host = re.sub(r"^(api|www|openai|inference)\.", "", urlsplit(choice.get("base") or "").hostname or "")
    except ValueError:
        host = ""
    return host if "." in host and re.search(r"[a-z]", host) else choice.get("model") or p["name"]


def describe(store, profile):
    """What the page may know: never the key itself."""
    c = chosen(profile)
    p = PROVIDERS.get(c["provider"]) or {}
    return dict(c, name=name_of(c), how=p.get("how") or "", key=bool(p.get("env") or p.get("how") == "address") and bool(key_of(store, c["provider"])) if p else False)


def offers():
    """The list for the settings page."""
    return [dict({k: p[k] for k in ("name", "how", "about") + tuple(x for x in ("get", "program", "base", "model") if x in p)}, id=i, env=bool(os.environ.get(p.get("env") or "-")), **({"login": login_command(i)} if p.get("login") else {}))
            for i, p in PROVIDERS.items()]
