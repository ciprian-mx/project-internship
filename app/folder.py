"""The folder to upload from: the files for one form at a time, always in the same place.

private/upload holds copies of what goes into the form that you fill in now, and nothing of another application.
Because it is always the same folder, a window that shows it stays right when the next application comes, and the
browser offers it again whenever a form asks for a file. What you put there yourself stays there.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from . import documents
from .store import OWN_FILE, OWN_TEXT, UPLOAD, StoreError
from .util import fold, patient, read_bytes, read_text, write_bytes, write_json

SOURCES = (".tex", ".cls", ".sty", ".bib", ".md", ".json", ".html")  # what a PDF is made from, not what a company gets


def files(store, a, profile):
    """The files of an application that go into its form: the CV, the letter once its PDF is right, and what you added."""
    names, cv, letter = [f["name"] for f in store.files(a["id"])], documents.cv_name(profile), documents.letter_name(profile, a)
    wrong = documents.letter_pdf(store, a, profile) != "ready" and bool(store.letter(a["id"])["text"].strip())  # an old PDF, or a letter that this form does not take
    return sorted((n for n in names if n not in (OWN_FILE, OWN_TEXT, "posting.txt") and not n.lower().endswith(SOURCES) and not (n == letter and wrong)), key=lambda n: (n != cv, n != letter))


def called(a, profile, name):
    """The name of a file in the folder. The letter says there for which company it is, so that you notice a wrong one before you send it."""
    if name != documents.letter_name(profile, a):
        return name
    company = re.sub(r"\W+", "_", "".join(fold(c).upper() if c.isupper() else fold(c) for c in a.get("company") or ""))[:48].strip("_")
    return "%s%s.pdf" % (name[:-4], "_" + company if company else "")


def _note(store):
    """Whose files are in the folder, and what each looked like when the app put it there: (application, {name: print})."""
    try:
        note = json.loads(read_text(store.path(".cache", "upload.json"), "{}"))
        return str(note.get("app") or ""), dict(note.get("files") or {})
    except (ValueError, TypeError, AttributeError):
        return "", {}


def _print(data):
    return hashlib.sha1(data).hexdigest()


def lay_out(store, app_id):
    """Puts the files of an application into the folder and takes out those of the last one. Returns their names there.

    Only what the app put there is ever replaced, and a copy that you changed goes to the trash first."""
    with store.lock:
        a, profile, place, stuck, now = store.app(app_id), store.profile(), store.path(UPLOAD), [], {}
        was, made = _note(store)[1], re.compile(re.escape(documents.file_stem(profile)) + r"_(?:CV|\w*Letter\w*)\.pdf$", re.I)
        try:
            documents.refresh_cv(store, a, profile)
        except OSError:
            stuck.append(documents.cv_name(profile))
        wanted = {}
        for n in files(store, a, profile):
            if n not in stuck:
                wanted.setdefault(called(a, profile, n), store.app_dir(app_id) / n)
        place.mkdir(parents=True, exist_ok=True)
        for old in [f for f in place.iterdir() if f.is_file() and f.name not in wanted and (f.name in was or made.match(f.name))]:
            try:
                patient(old.unlink) if _print(read_bytes(old)) == was.get(old.name) else store.trash_file(place, old.name)
            except OSError:
                stuck.append(old.name)
        for name, source in wanted.items():
            target = place / name
            try:
                data, there = read_bytes(source), read_bytes(target) if target.is_file() else None
                if there != data:
                    if there is not None and _print(there) != was.get(name):
                        store.trash_file(place, name)
                    write_bytes(target, data)
                    os.utime(str(target), ns=(source.stat().st_mtime_ns,) * 2)  # a form in which you chose this file already still takes it when it comes back
                now[name] = _print(data)
            except OSError:
                stuck.append(name)
        write_json(store.path(".cache", "upload.json"), {"app": "" if stuck else app_id, "files": dict({n: was[n] for n in stuck if n in was}, **now)})
        if stuck:
            raise StoreError("%s is open in another program, so the upload folder is not right yet. Close it there, then open the folder again." % stuck[0])
        return list(wanted)


def look(store, a, profile):
    """What the folder has for an application and whether it is there now. While it holds this application it follows every change, such as a new letter."""
    here, problem = _note(store)[0] == a["id"], ""
    if here:
        try:
            lay_out(store, a["id"])
        except (StoreError, OSError) as e:
            here, problem = False, str(e)
    return {"path": str(store.path(UPLOAD)), "files": [{"name": called(a, profile, n), "file": n} for n in files(store, a, profile)], "here": here, "problem": problem}


# ---------------------------------------------------------------- the file manager
def show(target):
    """Opens a folder, or the folder of a file with the file selected. A window that shows it already comes to the front."""
    target = Path(target).resolve()
    folder = target if target.is_dir() else target.parent
    try:
        if sys.platform.startswith("win"):
            if target.is_dir():
                return os.startfile(str(target))  # noqa: only exists on Windows
            try:
                _select(str(target))
            except (OSError, AttributeError):
                return os.startfile(str(folder))  # noqa
            for _ in range(12):
                if _on_top(folder.name):
                    break
                time.sleep(0.05)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)] if target.is_dir() else ["open", "-R", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(folder)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        raise StoreError("The folder could not be opened. It is here: %s" % folder)


def _select(path):
    """Lets the Windows Explorer show a file. Unlike a call of explorer.exe this uses the window that is open already."""
    import ctypes
    from ctypes import wintypes as w
    shell, ole = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")
    shell.ILCreateFromPathW.restype, shell.ILCreateFromPathW.argtypes, shell.ILFree.argtypes = ctypes.c_void_p, [w.LPCWSTR], [ctypes.c_void_p]
    shell.SHOpenFolderAndSelectItems.argtypes = [ctypes.c_void_p, w.UINT, ctypes.c_void_p, w.DWORD]
    ole.CoInitialize(None)
    try:
        item = shell.ILCreateFromPathW(path)
        if not item:
            raise OSError("no such file")
        try:
            if shell.SHOpenFolderAndSelectItems(item, 0, None, 0):
                raise OSError("the Explorer did not open")
        finally:
            shell.ILFree(item)
    finally:
        ole.CoUninitialize()


def _on_top(name):
    """Puts the Explorer window of a folder above the others. Windows does not let a program in the background activate a window, but it may move one up. False when there is none."""
    import ctypes
    from ctypes import wintypes as w
    user, walk, title = ctypes.WinDLL("user32"), ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM), re.compile(r"(?:^|.*[\\/])%s(?:$|\W)" % re.escape(name), re.I)
    user.EnumWindows.argtypes, user.IsWindowVisible.argtypes, user.SetWindowPos.argtypes = [walk, w.LPARAM], [w.HWND], [w.HWND, w.HWND] + [ctypes.c_int] * 4 + [w.UINT]
    user.GetClassNameW.argtypes = user.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    text, found = ctypes.create_unicode_buffer(400), []

    def one(window, _):
        user.GetClassNameW(window, text, 400)
        if text.value == "CabinetWClass" and user.IsWindowVisible(window):
            user.GetWindowTextW(window, text, 400)
            if title.match(text.value):
                found.append(window)
        return True

    user.EnumWindows(walk(one), 0)
    for order in (-1, -2) if found else ():  # above everything, then back among the others
        user.SetWindowPos(found[0], order, 0, 0, 0, 0, 0x13)  # its size, its place and the keyboard stay as they are
    return bool(found)
