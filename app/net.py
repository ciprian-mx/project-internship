"""Fetches pages: compressed, with a limit on size, and with another try when a server is busy.

The app gives a neutral name and nothing about you. Postings and lists come from strangers, so an
address that leads into your own computer or home network is refused.
"""
import http.client
import ipaddress
import os
import re
import socket
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request
import zlib
from urllib.parse import urlsplit

AGENT = {"User-Agent": "internship-finder/2.0", "Accept-Encoding": "gzip"}
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36",
           "Accept-Language": "en,*;q=0.5"}
MB = 1024 * 1024
WINDOWS = os.name == "nt"
BUSY = (429, 500, 502, 503, 504)
ROOTS = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt")  # root certificates of macOS and Linux
UNKNOWN_ROOT = (2, 19, 20, 21)  # OpenSSL's numbers for "I do not know who signed this"


def is_public(url):
    """False for this computer and for addresses inside a home or office network."""
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa")):
        return False
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return "." in host and not re.match(r"^(0x[0-9a-f]*|\d+)$", host.split(".")[-1])  # "127.1" and "0x7f.0.0.1" are addresses too


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_public(newurl):
            raise urllib.error.URLError("the page leads into a private network")
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            new.first = getattr(req, "first", req)
            new.first.now_at = newurl
        return new


def system_roots():
    """A Python from python.org knows no root certificates on a Mac until you run a script, so it gets the system's list."""
    known = ssl.get_default_verify_paths()
    if WINDOWS or known.cafile or (known.capath and os.listdir(known.capath)):
        return ""
    return next((f for f in ROOTS if os.path.isfile(f)), "")


def opener(*handlers):
    """Opens pages with the usual strict check of certificates."""
    context, more = ssl.create_default_context(), system_roots()
    if more:
        context.load_verify_locations(more)
    context.set_alpn_protocols(["http/1.1"])
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), *handlers)


_opener = opener(_Redirects)
_lock, _asked = threading.Lock(), {}


def _windows_looks(site):
    """Windows checks a site with its own program, and fetches the root certificate for that if Microsoft trusts it."""
    curl = os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", "System32", "curl.exe")
    try:
        subprocess.run([curl, "--disable", "--silent", "--head", "--max-time", "12", "--user-agent", AGENT["User-Agent"], "--output", "NUL", site], timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass


def learnt(url, error, began):
    """True when a site failed because Python did not know a root certificate, and another try makes sense.

    Windows keeps a short list of these certificates and fetches others when one of its own programs needs them. Python
    only reads the list. So Windows looks at the site once, and the list is read again. The checks stay as strict as before."""
    global _opener
    if not WINDOWS or getattr(getattr(error, "reason", error), "verify_code", 0) not in UNKNOWN_ROOT:
        return False
    site = "https://%s/" % urlsplit(url).netloc.split("@")[-1]
    with _lock:
        if site not in _asked:
            _windows_looks(site)
            _opener = opener(_Redirects)
            _asked[site] = time.perf_counter()  # finer than the clock that Python had on Windows before 3.13
        return began < _asked[site]


def why(error):
    """What went wrong, in words for people."""
    code, e = getattr(error, "code", None), getattr(error, "reason", error)
    if code in (404, 410):
        return "the page does not exist"
    if code:
        return "the site answered %s" % code
    if isinstance(e, ssl.SSLCertVerificationError):
        return "the site's certificate could not be checked"
    if isinstance(e, socket.gaierror):
        return "the address was not found, or there is no internet connection"
    if isinstance(e, (socket.timeout, TimeoutError)):
        return "no answer in time"
    if isinstance(e, str):
        return e
    return "the connection broke" if isinstance(e, (OSError, http.client.HTTPException)) else "the page has an unexpected form"


def unpack(data, limit=64 * MB):
    """Some servers compress their answer without being asked, and a few do it twice."""
    for _ in range(2):
        if data[:2] != b"\x1f\x8b":
            break
        try:
            data = zlib.decompressobj(31).decompress(data, limit)
        except zlib.error:
            break
    return data


def mended(text):
    """Some sites encode their letters twice, so that "\u0219" arrives as two others. The second of them never stands in real text, which shows it."""
    def once(m):
        try:
            return m.group(0).encode("latin-1").decode("utf-8")
        except UnicodeDecodeError:
            return m.group(0)
    return re.sub("[\xc2-\xf4][\x80-\xbf]+", once, text) if re.search("[\x80-\x9f]", text) else text


def decode(data, charset=""):
    if not charset:
        m = re.search(rb"""charset=["']?([A-Za-z0-9_-]{3,20})""", data[:2048])
        charset = m.group(1).decode("ascii") if m else "utf-8"
    try:
        return mended(data.decode(charset, "replace"))
    except LookupError:
        return mended(data.decode("utf-8", "replace"))


def readable(text):
    """False for a picture, a PDF or a compressed page that was taken for text."""
    text = text or ""
    odd = text.count("\ufffd") + sum(text.count(chr(i)) for i in range(32) if i not in (9, 10, 12, 13))
    return odd <= max(3, len(text) // 200)


def fetch(url, timeout=40, headers=None, data=None, tries=3, **kw):
    """Text of a page. Busy servers (429, 5xx) are asked again after a pause."""
    return fetch_page(url, timeout, headers, data, tries, **kw)[0]


def fetch_page(url, timeout=40, headers=None, data=None, tries=3, limit=64 * MB, again=BUSY):
    """(text, address after redirects)."""
    if not is_public(url):
        raise urllib.error.URLError("not an address on the internet")
    attempt = 0
    while True:
        began, last = time.perf_counter(), attempt >= tries - 1
        req = urllib.request.Request(url, headers=dict(AGENT, **(headers or {})), data=data)
        try:
            with _opener.open(req, timeout=timeout) as r:
                return decode(unpack(r.read(limit), limit), r.headers.get_content_charset() or ""), r.geturl()
        except urllib.error.HTTPError as e:
            if e.code not in again or last:
                raise
            time.sleep(2 + 3 * attempt)
        except (OSError, http.client.HTTPException) as e:
            if learnt(getattr(req, "now_at", url), e, began):
                continue
            # A connection that breaks at once is worth another try; no network, a bad certificate and a long silence are not.
            broken = getattr(e, "reason", e)
            if last or time.perf_counter() - began > 10 or isinstance(broken, (socket.gaierror, ssl.SSLCertVerificationError, str)):
                raise
            time.sleep(1)
        attempt += 1
