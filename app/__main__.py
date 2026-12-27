"""Command line, for you and for your assistant.

    python -m app                     open the app in the browser
    python -m app --demo              open it with made-up data
    python -m app search              look for new internships now
    python -m app status              what is due, what is new, what is waiting
    python -m app requests            open requests, with everything needed to do them
    python -m app list [STAGE]        all applications with their IDs
    python -m app show ID             one application: facts, posting, letter, copy sheet
    python -m app new company=.. role=.. url=.. [status=applied applied=2027-01-10]
    python -m app update ID due=2027-01-10 next="Online test" status=oa --log "Test invitation came"
    python -m app prepare ID          read the posting and the form, fill in what the profile knows, choose the CV, and say what is left
    python -m app letter ID FILE      save a letter (a Markdown or text file) and make its PDF
    python -m app cv ID FILE          save a CV made for this application (as text, see AGENTS.md) and make its PDF
    python -m app questions ID FILE   save drafts for the questions of a form (lines that start with Q: and A:)
    python -m app pdf ID              make the PDF of a letter again
    python -m app task "Title" [due=2027-01-10 app=ID kind=oa]
    python -m app task --done ID
    python -m app matches             new postings, the best fit first (--unread: those the app could not read)
    python -m app match ID --save     turn a posting into an application (or --dismiss)
    python -m app read ID FILE        check a posting from its text, for sites that the app cannot read
    python -m app answer REQUEST "What was done"  (--result FILE for a longer text to read)
    python -m app sources             where the search looks, and what went wrong there
    python -m app follow LINK         add a company's careers page to every search (--name "Company")
    python -m app unfollow NAME       take it out again
    python -m app discover            look for startup job boards that are not known yet
    python -m app assistant           which model is connected (--test asks it something)
    python -m app work                let the connected model do the open requests
    python -m app routine             search, pick and prepare, do the requests, save a backup, say what is new: for a daily task
    python -m app guard               check that nothing personal would be published

Add --json to status, requests, list, show and matches for output that is easy to parse.
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from . import documents, forms, guard, prepare, score
from .store import REQUEST_KINDS, STATUS_NAMES, Store, StoreError
from .util import today, use_clock_of


def fields(pairs):
    out = {}
    for x in pairs:
        if "=" not in x:
            raise StoreError("Write %r as name=value." % x)
        k, v = x.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def overview(store):
    apps = [store.app(i) for i in store.app_ids()]
    soon = (dt.date.today() + dt.timedelta(days=7)).isoformat()
    state = store.state()
    due = [{"what": "apply" if a["status"] == "wish" else a["status"], "id": a["id"], "title": "%s, %s" % (a["company"], a.get("role") or ""), "due": min(x for x in (a.get("due"), a.get("deadline")) if x),
            "next": a.get("next") or ""} for a in apps if a["status"] in ("wish", "oa", "interview", "offer") and (a.get("due") or a.get("deadline"))]
    due += [{"what": "task", "id": i, "title": t["title"], "due": t["due"], "app": t.get("app") or ""} for i, t in store.tasks().items() if not t["done"] and t.get("due")]
    counts = {}
    for a in apps:
        counts[a["status"]] = counts.get(a["status"], 0) + 1
    matches = store.matches()
    new = {k: m for k, m in matches.items() if m["state"] == "new"}
    profile = store.profile()
    ready = [a["id"] for a in apps if a["status"] == "wish" and (a.get("fit") or {}).get("verdict") != "closed" and not prepare.left(store, a, profile)]
    return {"today": today(), "due_within_7_days": sorted((x for x in due if x["due"] <= soon), key=lambda x: x["due"]), "applications": counts, "ready_to_send": ready, "not_begun": prepare.unprepared(store),
            "new_matches": len(new), "you_can_apply": sum((m.get("fit") or {}).get("verdict") == "open" for m in new.values()),
            "open_requests": sum(r["status"] == "open" for r in store.requests()), "last_search": state.get("last_search") or "", "last_mail": state.get("mail") or "",
            "last_search_summary": (state.get("searches") or [None])[0]}


def full(store, app_id):
    a, profile, d = store.app(app_id), store.profile(), store.app_dir(app_id)
    return {"application": a, "folder": str(d), "files": [f["name"] for f in store.files(app_id)], "letter": store.letter(app_id)["text"], "gaps": documents.gaps(store.letter(app_id)["text"]),
            "posting": store.posting(app_id), "cvs": [{k: c[k] for k in ("name", "label", "use")} for c in store.cvs()], "form": forms.address(a.get("url")), "no_ai": prepare.no_ai(store, a), "left": prepare.left(store, a, profile),
            "tasks": {i: t for i, t in store.tasks().items() if t.get("app") == app_id},
            "sheet": {g["title"]: {r["label"]: r["value"] for r in g["rows"]} for g in documents.copy_sheet(profile, a, store.answers(), [])}}


def ranked(store, unread=False):
    """New postings with their score, the best first; or the ones that nobody could read yet."""
    profile, out = store.profile(), []
    have = score.mine(profile)
    for k, m in store.matches().items():
        verdict = (m.get("fit") or {}).get("verdict") or "unread"
        if m.get("state") == "new" and m.get("kind") != "research" and (verdict == "unread") == unread:
            r = score.of(m, profile, have)
            out.append({"id": k, "fit": r["total"], "verdict": verdict, "company": m["company"], "title": m["title"], "location": m["location"], "posted": m.get("posted") or "", "url": m["url"],
                        "why": (m.get("fit") or {}).get("why") or [], "has": r["has"], "lacks": r["lacks"]})
    return sorted(out, key=lambda x: -x["fit"])


def questions(a):
    """The questions of a form as an assistant needs them: with their options, and with who wrote the answer."""
    who = {"profile": "  (from the profile)", "model": "  (a draft)"}
    return "\n\n".join("Q: %s\nA: %s" % (forms.line(x), x["a"] + who.get(x.get("by"), "") if x["a"].strip() else "no answer yet" + (" (this question speaks to an AI: leave it to the person)" if x.get("self") else "")) for x in a.get("answers") or [])


def read_again(store, app_id):
    try:
        prepare.read_posting(store, app_id)
        return "Read the posting again."
    except StoreError as e:
        return str(e)


def compare(store, app_id, part, text):
    """Looks for the numbers and names of a draft in the sources, before it is saved. What is nowhere is noted for the person."""
    from . import assistant
    known = assistant.sources(store, app_id, part == "cv")
    odd = (assistant.made_up(text, known) + assistant.strangers(text, known, part == "cv"))[:12] if known else []
    if odd:
        store.update_app(app_id, {"check": assistant.to_check(store.app(app_id), {part: odd})}, quiet=True)
    return "\nNone of the sources has this: %s. Correct it. What is right all the same stays on the person's list until they confirm it." % ", ".join(odd) if odd else ""


def print_left(x):
    """What an application still needs, and what only the person can do."""
    a = x["application"]
    if a["status"] != "wish":
        return
    form = a.get("form") or {}
    print("Left to do: %s" % (", ".join(x["left"]) or "nothing, it is ready to send"))
    if x["no_ai"]:
        print("This company asks for applications without AI: “%s” Write nothing for it, and tell the person." % x["no_ai"])
    if form.get("read"):
        print("Form: %s, a letter %s" % (x["form"], {"must": "is needed", "yes": "is possible", "no": "is not possible"}[form.get("letter") or "yes"]))
    if form.get("yours"):
        print("Only the person can do this in the form: %s" % "; ".join(form["yours"]))


def print_full(x):
    a = x["application"]
    print("%s, %s\n%s\n%s" % (a["company"], a.get("role") or "", a.get("location") or "", a.get("url") or ""))
    print("Stage: %s   Due: %s   Deadline: %s" % (STATUS_NAMES[a["status"]], a.get("due") or "-", a.get("deadline") or "-"))
    f = a.get("fit") or {}
    if f:
        print("Fit: %s. %s\nFacts: %s" % (f.get("verdict"), "; ".join(f.get("why") or []), json.dumps(f.get("facts") or {}, ensure_ascii=False)))
    if a.get("notes"):
        print("Notes: %s" % a["notes"])
    print("Folder: %s\nFiles: %s\nCV: %s" % (x["folder"], ", ".join(x["files"]) or "none", a.get("cv") or "not chosen"))
    print_left(x)
    for title, body in (("Letter", x["letter"]), ("Questions of the form", questions(a)), ("Posting", x["posting"])):
        print("\n--- %s ---\n%s" % (title, body.strip() or "none yet"))


def print_status(x):
    print("Applications: %s" % (", ".join("%s %d" % (STATUS_NAMES[k].lower(), n) for k, n in x["applications"].items()) or "none yet"))
    print("New matches: %d, of which %d are clearly open to you" % (x["new_matches"], x["you_can_apply"]))
    print("Ready to send: %s" % (", ".join(x["ready_to_send"]) or "none"))
    print("Not begun: %d   Open requests: %d" % (len(x["not_begun"]), x["open_requests"]))
    print("Last search: %s   Last look at the mail: %s" % (x["last_search"] or "never", x["last_mail"] or "never"))
    print("Due within 7 days:")
    for d in x["due_within_7_days"]:
        print("  %s  %-9s  %s  [%s]%s" % (d["due"], d["what"], d["title"], d["id"], "  " + d["next"] if d.get("next") else ""))
    if not x["due_within_7_days"]:
        print("  nothing")


def look(store, minutes=0, check_only=False):
    """One search, with the new postings at the end."""
    from . import search
    r = search.run(store, progress(), minutes * 60 or None, check_only)
    print("%d new, %d not open to you, %d gone, %d opened, %d postings read in %d seconds." % (r["new"], r["closed"], r["gone"], r["checked"], r["scanned"], r["seconds"]))
    if r["missed"]:
        print("Not reached: %s" % ", ".join(r["missed"]))
    if not check_only:
        fresh = {k for k, m in store.matches().items() if m["found"] == today()}
        for x in [x for x in ranked(store) if x["id"] in fresh][:20]:
            print("  %s  fit %d  %s, %s, %s (%s)" % (x["id"], x["fit"], x["company"], x["title"], x["location"], x["verdict"]))


def work(store):
    """The connected model does the open requests, the oldest first."""
    from . import assistant, models
    name = models.describe(store, store.profile())["name"]
    if not name:
        raise StoreError("No model is connected. Connect one in the app under Settings, or let an assistant that works in this folder do the requests (AGENTS.md).")
    desk = assistant.Desk(store, lambda step: print("  %s ..." % step, flush=True))
    desk.recover(False)
    todo = [r for r in reversed(store.requests()) if r["status"] == "open" and r["kind"] not in assistant.IN_FOLDER]
    for n, r in enumerate(todo):
        print("%s%s" % (REQUEST_KINDS[r["kind"]], " for %s" % store.app(r["app"])["company"] if r["app"] in store.app_ids() else ""), flush=True)
        done = desk.do(r)
        now = done or next((x for x in store.requests() if x["id"] == r["id"]), {})
        print("  %s" % ((done["answer"] or "Done.") if done else now.get("problem") or desk.paused or {"working": "The open app is doing this at the moment.", "done": "This was done in the meantime."}.get(now.get("status"), "Not done.")))
        if done and r["app"] and r["kind"] in assistant.WRITES:
            print("  Left for you: %s" % (", ".join(prepare.left(store, store.app(r["app"]))) or "read everything and send it"))
        if desk.paused:
            print("The other %d requests wait." % (len(todo) - n - 1) if len(todo) - n > 1 else "", end="\n" if len(todo) - n > 1 else "")
            break
    if not todo:
        print("No open requests for %s." % name)


def print_letters(store):
    """The PDF of every letter that is complete and has none yet."""
    for app_id in prepare.to_print(store):
        try:
            print("Made %s for %s" % (prepare.print_letter(store, app_id), store.app(app_id)["company"]))
        except StoreError as e:
            print("No PDF for %s: %s" % (store.app(app_id)["company"], e))
            break  # without a browser the next one would fail too


def progress():
    last = [""]

    def emit(stage, done, total, note=""):
        if stage != last[0]:
            last[0] = stage
            print(stage + " ...", flush=True)
    return emit


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("--demo", "--port", "--no-browser"):
        argv.insert(0, "serve")
    ap = argparse.ArgumentParser(prog="python -m app", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("serve")
    c.add_argument("--port", type=int, default=8787)
    c.add_argument("--no-browser", action="store_true")
    c.add_argument("--demo", action="store_true")
    c = sub.add_parser("search")
    c.add_argument("--minutes", type=float, default=0, help="stop after this many minutes; the rest is done next time")
    c.add_argument("--check-only", action="store_true", help="only read postings that are already in the list")
    c = sub.add_parser("discover")
    c.add_argument("--minutes", type=float, default=10)
    for name in ("status", "requests", "sources"):
        sub.add_parser(name).add_argument("--json", action="store_true")
    c = sub.add_parser("follow")
    c.add_argument("link")
    c.add_argument("--name", default="")
    sub.add_parser("unfollow").add_argument("name")
    sub.add_parser("assistant").add_argument("--test", action="store_true")
    sub.add_parser("work")
    sub.add_parser("routine").add_argument("--minutes", type=float, default=15, help="stop the search after this many minutes")
    c = sub.add_parser("list")
    c.add_argument("stage", nargs="?", default="")
    c.add_argument("--json", action="store_true")
    c = sub.add_parser("show")
    c.add_argument("id")
    c.add_argument("--json", action="store_true")
    c = sub.add_parser("new")
    c.add_argument("fields", nargs="+")
    c = sub.add_parser("update")
    c.add_argument("id")
    c.add_argument("fields", nargs="*")
    c.add_argument("--log", default="")
    c = sub.add_parser("letter")
    c.add_argument("id")
    c.add_argument("file")
    c.add_argument("--title", default="")
    sub.add_parser("pdf").add_argument("id")
    for name in ("questions", "cv"):
        c = sub.add_parser(name)
        c.add_argument("id")
        c.add_argument("file")
    c = sub.add_parser("prepare")
    c.add_argument("id", nargs="+")
    c.add_argument("--again", action="store_true", help="read the posting and the form again")
    c = sub.add_parser("task")
    c.add_argument("title", nargs="?")
    c.add_argument("fields", nargs="*")
    c.add_argument("--done", default="")
    c = sub.add_parser("matches")
    c.add_argument("--unread", action="store_true")
    c.add_argument("--limit", type=int, default=30)
    c.add_argument("--json", action="store_true")
    c = sub.add_parser("read")
    c.add_argument("id")
    c.add_argument("file")
    c = sub.add_parser("match")
    c.add_argument("id")
    c.add_argument("--save", action="store_true")
    c.add_argument("--dismiss", action="store_true")
    c = sub.add_parser("answer")
    c.add_argument("id")
    c.add_argument("text")
    c.add_argument("--result", default="", help="a file with a longer text to read in the app")
    c = sub.add_parser("state")
    c.add_argument("fields", nargs="+")
    sub.add_parser("guard").add_argument("--staged", action="store_true")
    o = ap.parse_args(argv)
    store = Store()

    if o.command == "guard":
        return guard.main(o.staged)
    if o.command == "serve":
        from . import server
        if o.demo:
            from . import demo
            store = Store(demo.make())
        elif guard.install_hook():
            print("Switched on the privacy check that runs before every commit.")
        server.serve(store, o.port, not o.no_browser, o.demo)
        return 0
    if not store.exists():
        print("There is no data yet. Start the app first: python -m app")
        return 1
    use_clock_of(store.state().get("utc_offset"))

    if o.command == "search":
        look(store, o.minutes, o.check_only)
    elif o.command == "routine":
        look(store, o.minutes)
        for a in prepare.daily_pick(store):
            print("Picked to prepare: %s, %s" % (a["company"], a.get("role") or ""))
        if (store.profile().get("assistant") or {}).get("provider"):
            work(store)
        print_letters(store)
        store.backup()
        print()
        print_status(overview(store))
    elif o.command == "work":
        work(store)
    elif o.command == "assistant":
        from . import models
        x = models.describe(store, store.profile())
        print("Connected: %s%s" % (x["name"], ", %s" % x["model"] if x["model"] else "") if x["name"] else "No model is connected.")
        if o.test:
            print("It answers: %s" % models.ask(store, models.chosen(store.profile()), "This is a test of the connection. Answer with one word: ready", seconds=150))
    elif o.command == "sources":
        from .server import App
        x = App(store).sources(store.profile())
        if o.json:
            print(json.dumps(x, ensure_ascii=False, indent=1))
        for s in x["list"] if not o.json else []:
            last = s["last"] or {}
            print("%-3s  %-22s %s" % ("on" if s["on"] else "off", s["name"], last.get("problem") or ("%d postings on %s" % (last.get("read") or 0, last["time"][:10]) if last.get("time") else "not read yet")))
        for f in x["followed"] if not o.json else []:
            print("you  %-22s %s" % (f["name"], f["url"]))
    elif o.command == "follow":
        from . import search
        x = search.follow(store, o.link, o.name)
        print("Every search now reads %s. It has %d postings at the moment, %d of them for you." % (x["name"], x["total"], x["suitable"]))
    elif o.command == "unfollow":
        from . import search
        hit = next((f for f in search.load_companies(store)["followed"] if o.name.lower() in (str(f.get("name")).lower(), f["slug"].lower())), None)
        if not hit:
            raise StoreError("You do not follow %s." % o.name)
        search.unfollow(store, hit["platform"], hit["slug"])
        print("The search no longer reads %s." % hit["name"])
    elif o.command == "discover":
        from . import discover
        r = discover.run(store, progress(), o.minutes * 60)
        print("Looked at %d companies, found %d job boards." % (r["looked"], r["found"]))
    elif o.command == "status":
        x = overview(store)
        print(json.dumps(x, ensure_ascii=False, indent=1)) if o.json else print_status(x)
    elif o.command == "requests":
        items = [r for r in store.requests() if r["status"] == "open"]
        if o.json:
            print(json.dumps([dict(r, details=full(store, r["app"]) if r["app"] else None) for r in items], ensure_ascii=False, indent=1))
        for r in items if not o.json else []:
            print("\n===== %s  %s  %s\n%s" % (r["id"], r["kind"], r["app"] or "no application", r["text"]))
            if r["app"]:
                print_full(full(store, r["app"]))
        if not items and not o.json:
            print("No open requests.")
    elif o.command == "list":
        rows = [a for a in map(store.app, store.app_ids()) if o.stage in ("", a["status"])]
        if o.json:
            keep = ("id", "company", "role", "location", "status", "applied", "due", "deadline", "next", "url", "mail")
            print(json.dumps([{k: a.get(k) or "" for k in keep} for a in rows], ensure_ascii=False, indent=1))
        for a in rows if not o.json else []:
            print("%-10s %-10s %s, %s  [%s]" % (a["status"], a.get("applied") or a.get("due") or "", a["company"], a.get("role") or "no role yet", a["id"]))
    elif o.command == "show":
        x = full(store, o.id)
        print(json.dumps(x, ensure_ascii=False, indent=1)) if o.json else print_full(x)
    elif o.command == "new":
        a = store.create_app(fields(o.fields))
        print("Added %s" % a["id"])
    elif o.command == "update":
        changes = fields(o.fields)
        if "cv" in changes:
            documents.refresh_cv(store, store.app(o.id), store.profile())  # keeps the version made for this application
        a = store.update_app(o.id, changes, o.log or None)
        if "cv" in changes:
            documents.refresh_cv(store, a, store.profile())
        print("Saved %s: %s" % (a["id"], STATUS_NAMES[a["status"]]))
    elif o.command == "letter":
        text = Path(o.file).read_text(encoding="utf-8-sig") if o.file != "-" else sys.stdin.read()
        odd = compare(store, o.id, "letter", text)
        if store.letter(o.id)["text"].strip() not in ("", text.strip()):
            print("The earlier letter is kept in %s" % store.keep_letter(o.id))
        store.save_letter(o.id, text)
        if o.title or not store.app(o.id).get("letter"):
            store.update_app(o.id, {"letter": {"title": o.title or "Cover letter"}})
        print("Letter saved: %d words, %d gaps to fill.%s" % (documents.words(text), len(documents.gaps(text)), odd))
        if documents.letter_pdf(store, store.app(o.id)) in ("missing", "old"):
            try:
                print("Made %s" % documents.make_letter_pdf(store, o.id))
            except StoreError as e:
                print("No PDF yet: %s" % e)
    elif o.command == "cv":
        text = (Path(o.file).read_text(encoding="utf-8-sig") if o.file != "-" else sys.stdin.read()).strip() + "\n"
        odd, n = compare(store, o.id, "cv", text), documents.make_cv_pdf(store, o.id, text)
        print("Made %s: %s. This application now uses it.%s" % (documents.cv_name(store.profile()), "one page" if n == 1 else "%d pages, so shorten it if one page is usual here" % n, odd))
    elif o.command == "prepare":
        for app_id in o.id:
            if o.again:
                store.update_app(app_id, {"form": None}, quiet=True)
                print(read_again(store, app_id))
            problems = prepare.certain(store, app_id, lambda step: print("%s ..." % step, flush=True))
            for part in ("posting", "form"):
                if problems[part]:
                    print(problems[part])
            x = full(store, app_id)
            print("\n%s, %s  [%s]\nCV: %s" % (x["application"]["company"], x["application"].get("role") or "", app_id, x["application"].get("cv") or "not chosen, there are: %s" % (", ".join(c["name"] for c in x["cvs"]) or "none")))
            print_left(x)
            print(questions(x["application"]))
    elif o.command == "questions":
        from . import assistant
        new, wrong = assistant.fit_answers(store.app(o.id), Path(o.file).read_text(encoding="utf-8-sig") if o.file != "-" else sys.stdin.read())
        if not new:
            raise StoreError("There are no answers in this file that fit the form. Write each question on a line that starts with Q: and the answer below it with A:, and choose from the options word for word.")
        odd = compare(store, o.id, "answers", "\n".join(x["a"] for x in new))
        store.update_app(o.id, {"answers": assistant.add_answers(store.app(o.id).get("answers"), new)}, "Drafts for the form: %d" % len(new))
        print("Saved %d answers. What the person wrote stays.%s%s" % (len(new), " %d named none of the options and were left out." % wrong if wrong else "", odd))
    elif o.command == "pdf":
        print("Made %s" % documents.make_letter_pdf(store, o.id))
    elif o.command == "task":
        if o.done:
            print("Done: %s" % store.save_task({"done": True}, o.done)["title"])
        else:
            print("Added %s" % store.save_task(dict(fields(o.fields), title=o.title or ""))["id"])
    elif o.command == "matches":
        rows = ranked(store, o.unread)[:o.limit]
        if o.json:
            print(json.dumps(rows, ensure_ascii=False, indent=1))
        for x in rows if not o.json else []:
            print("%s  fit %d  %s, %s, %s (%s)\n    %s\n    %s" % (x["id"], x["fit"], x["company"], x["title"], x["location"], x["verdict"], "; ".join(x["why"]) or "not opened yet", x["url"]))
    elif o.command == "read":
        text = Path(o.file).read_text(encoding="utf-8-sig") if o.file != "-" else sys.stdin.read()
        if o.id in store.app_ids():
            from .server import App
            f = App(store).do_posting({"id": o.id, "text": text})["fit"]
        else:
            from . import search
            f = search.take_text(store, o.id, text)["fit"]
        print("%s: %s" % (f["verdict"], "; ".join(f["why"])))
    elif o.command == "match":
        if o.save:
            print("Saved as %s" % store.save_match(o.id)["id"])
        elif o.dismiss:
            store.update_matches({o.id: {"state": "dismissed"}})
            print("Set aside.")
        else:
            print(json.dumps(store.matches().get(o.id), ensure_ascii=False, indent=1))
    elif o.command == "answer":
        print("Closed %s" % store.close_request(o.id, o.text, result=Path(o.result).read_text(encoding="utf-8-sig") if o.result else "")["id"])
    elif o.command == "state":
        store.set_state(**fields(o.fields))
        print("Saved.")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # company names in an old Windows console
        except (AttributeError, ValueError):
            pass
    try:
        sys.exit(main())
    except StoreError as e:
        print(e)
        sys.exit(1)

