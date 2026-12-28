"""Small helpers shared by the other modules."""
import datetime as dt
import hashlib
import html
import json
import os
import queue
import re
import threading
import time
import unicodedata
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def small(text):
    """For the middle of a sentence. The other capitals stay, because "AI" is no word in small letters."""
    return text[:1].lower() + text[1:]


def today():
    return dt.date.today().isoformat()


def now():
    return dt.datetime.now().replace(microsecond=0).isoformat()


def utc_offset():
    """Minutes between this computer's clock and UTC."""
    return int(dt.datetime.now().astimezone().utcoffset().total_seconds() // 60)


def use_clock_of(minutes):
    """An assistant's evening run may work on a computer whose clock shows UTC. The times it writes should be yours."""
    try:
        minutes = int(minutes)
    except (TypeError, ValueError):
        return
    if minutes and abs(minutes) <= 14 * 60 and hasattr(time, "tzset") and set(time.tzname) <= {"UTC", "GMT"} and utc_offset() == 0:
        os.environ["TZ"] = "<app>%s%d:%02d" % ("-" if minutes > 0 else "+", abs(minutes) // 60, abs(minutes) % 60)  # the sign is the other way round here
        time.tzset()


class Crew:
    """Works through a list with a few threads: iterate over it to get (item, result, error) as they finish.

    After over() has become true nothing new begins, and what still runs a few seconds later is left behind.
    So one site that never answers does not hold up the rest, and neither does it when the program ends.
    idle() is called again and again while nothing has finished."""

    def __init__(self, work, items, workers, over=None, grace=4, idle=None):
        items = list(items)
        self.work, self.over, self.grace, self.end, self.todo, self.done = work, over or (lambda: False), grace, 0, queue.Queue(), queue.Queue()
        self.idle = idle or (lambda: None)
        for x in items:
            self.todo.put(x)
        self.threads = [threading.Thread(target=self._run, daemon=True) for _ in range(min(workers, len(items)))]
        for t in self.threads:
            t.start()

    def _run(self):
        while not self.over():
            try:
                x = self.todo.get_nowait()
            except queue.Empty:
                return
            try:
                self.done.put((x, self.work(x), None))
            except Exception as e:
                self.done.put((x, None, e))

    def finished(self):
        if not any(t.is_alive() for t in self.threads):
            return True
        if self.over():
            self.end = self.end or time.time() + self.grace
        return bool(self.end) and time.time() > self.end

    def __iter__(self):
        while True:
            try:
                yield self.done.get(timeout=0.1)
            except queue.Empty:
                if self.finished() and self.done.empty():
                    return
                self.idle()


def is_date(value):
    if not isinstance(value, str) or not DATE.match(value):
        return False
    try:
        dt.date.fromisoformat(value)
        return True
    except ValueError:
        return False


def fold(s):
    """Lower case without accents: 'Zürich' -> 'zurich'."""
    s = (s or "").replace("ß", "ss").replace("ł", "l").replace("Ł", "L").replace("ø", "o").replace("Ø", "O")
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", fold(s)).strip()


RESERVED = {"con", "prn", "aux", "nul"} | {"com%d" % i for i in range(1, 10)} | {"lpt%d" % i for i in range(1, 10)}


def slug(*parts, limit=60):
    """A folder-safe name made of the given parts."""
    s = "-".join(x for x in (re.sub(r"[^a-z0-9]+", "-", fold(p)).strip("-") for p in parts) if x)
    if len(s) > limit:
        s = s[:limit].rsplit("-", 1)[0] if "-" in s[:limit] else s[:limit]
    s = s.strip("-") or "item"
    return s + "-x" if s in RESERVED else s


def digest(text):
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()[:12]


JOB_PARAMS = re.compile(r"^(gh_jid|ashby_jid|jid|job|jobid|job_id|jobreq\w*|opportunityid|token|id|rid|req|reqid|pid|positionid|postingid|vacancyid|showjob)$", re.I)


def posting_id(url):
    """The same posting gets the same id, whatever site shows it and whatever tracking its link carries."""
    u = urlsplit((url or "").strip())
    host, path = u.netloc.lower(), u.path.rstrip("/")
    query = {k.lower(): v for k, v in parse_qsl(u.query)}
    key, m = "", re.search(r"/jobs/(\d{5,})", path)
    if query.get("gh_jid", "").isdigit():
        key = "greenhouse:" + query["gh_jid"]
    elif host.endswith("greenhouse.io") and (m or query.get("token")):
        key = "greenhouse:" + (m.group(1) if m else query["token"])
    elif host.endswith(("lever.co", "ashbyhq.com")) and re.search(r"/([0-9a-f]{8}-[0-9a-f-]{27})", path):
        key = "uuid:" + re.search(r"/([0-9a-f]{8}-[0-9a-f-]{27})", path).group(1)
    elif host.endswith("smartrecruiters.com") and re.search(r"/(\d{9,})", path):
        key = "smartrecruiters:" + re.search(r"/(\d{9,})", path).group(1)
    elif host in ("amazon.jobs", "www.amazon.jobs", "atoz.amazon") and re.search(r"/jobs?/(\d+)", path):
        key = "amazon:" + re.search(r"/jobs?/(\d+)", path).group(1)
    elif host == "jobs.apple.com" and re.search(r"/details/(\d+)", path):
        key = "apple:" + re.search(r"/details/(\d+)", path).group(1)
    elif "myworkday" in host and "_" in path:
        last = next((x for x in reversed(path.split("/")) if "_" in x), "")
        key = "workday:%s:%s" % (host.split(".")[0], re.sub(r"-\d$", "", last.rsplit("_", 1)[-1]).lower())
    if not key:
        extra = sorted("%s=%s" % (k, v) for k, v in query.items() if JOB_PARAMS.match(k) and v and v.lower() not in path.lower())
        key = "https://" + host + path + ("?" + "&".join(extra) if extra else "")
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:14]


def strip_html(s):
    s = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", s or "")
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|li|ul|ol|h[1-6]|tr|section)>", "\n", s)
    s = re.sub(r"(?i)<li[^>]*>", "\n- ", s)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    s = s.replace("\xa0", " ").replace("\u200b", "")
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    return re.sub(r"\s*\n\s*(\n\s*)*", "\n", s).strip()


def write_bytes(path, data):
    """Replace a file in one step, so a crash never leaves half a file behind.

    OneDrive and antivirus programs sometimes hold a file open for a moment on Windows,
    so a refused replace is retried, and as a last resort the file is written in place.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    for attempt in range(6):
        try:
            os.replace(tmp, path)
            return
        except OSError:
            time.sleep(0.05 * 2 ** attempt)
    with open(path, "wb") as f:
        f.write(data)
    try:
        os.unlink(tmp)
    except OSError:
        pass


def write_text(path, text):
    write_bytes(path, text.encode("utf-8"))


def write_json(path, obj):
    write_text(path, json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


def patient(action):
    """Runs something that reads a file. On Windows a file that is being replaced is closed to everybody else for a moment."""
    for wait in (0.02, 0.05, 0.1, 0.2, 0.4):
        try:
            return action()
        except PermissionError:
            time.sleep(wait)
    return action()


def read_text(path, default=""):
    try:
        return patient(lambda: Path(path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return default


def read_bytes(path):
    return patient(Path(path).read_bytes)
