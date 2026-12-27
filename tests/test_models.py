"""Connecting a model and asking it. The services and programs here are imitations: nothing leaves this computer."""
import http.server
import json
import os
import shutil
import stat
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

from app import models
from tests.helpers import WithStore

SECRET = "sk-test-0123456789"


class Service:
    """Answers like a model service and remembers what it was asked."""

    def __init__(self, case):
        self.asked, self.answers, me = [], {}, self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                me.asked.append((self.path, {k.lower(): v for k, v in self.headers.items()}, json.loads(body) if body else None))
                found = me.answers.get(self.path.split("?")[0], (404, {"error": {"message": "no such page"}}))
                status, data = found.pop(0) if isinstance(found, list) else found
                raw = data if isinstance(data, bytes) else json.dumps(data).encode()
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", "/elsewhere")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            do_POST = do_GET

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        case.addCleanup(self.server.server_close)
        case.addCleanup(self.server.shutdown)
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]


class Services(WithStore):
    def setUp(self):
        super().setUp()
        self.service = Service(self)
        for name in ("OPENAI_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY"):
            patch = mock.patch.dict(os.environ)
            patch.start()
            self.addCleanup(patch.stop)
            os.environ.pop(name, None)

    def at(self, provider, model="test-model", key=SECRET):
        patch = mock.patch.dict(models.PROVIDERS[provider], base=self.service.base)
        patch.start()
        self.addCleanup(patch.stop)
        if key:
            models.save_key(self.store, provider, key)
        return {"provider": provider, "model": model, "base": self.service.base if provider == "other" else ""}

    def ask(self, choice, question="How are you?"):
        return models.ask(self.store, choice, question)

    def problem(self, choice, path, *answer):
        self.service.answers[path] = answer if len(answer) == 2 else list(answer)
        with mock.patch.object(models.time, "sleep"), self.assertRaises(models.Problem) as e:
            self.ask(choice)
        return str(e.exception)

    def test_each_service_in_its_own_form(self):
        self.service.answers = {
            "/responses": (200, {"status": "completed", "output": [{"type": "reasoning"}, {"type": "message", "content": [{"type": "output_text", "text": "Fine."}]}]}),
            "/messages": (200, {"stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "Fine."}]}),
            "/api/chat": (200, {"done_reason": "stop", "message": {"content": "<think>Hm.</think>\nFine."}}),
            "/chat/completions": (200, {"choices": [{"finish_reason": "stop", "message": {"content": "Fine."}}]})}
        for provider in ("openai", "anthropic", "ollama", "gemini", "openrouter", "lmstudio", "other"):
            self.assertEqual(self.ask(self.at(provider)), "Fine.", provider)
        asked = [(path, head, body) for path, head, body in self.service.asked]
        self.assertEqual([a[0] for a in asked], ["/responses", "/messages", "/api/chat"] + ["/chat/completions"] * 4)
        self.assertEqual(asked[0][1]["authorization"], "Bearer " + SECRET)
        self.assertIs(asked[0][2]["store"], False)
        self.assertNotIn("gzip", asked[0][1].get("accept-encoding", ""))
        self.assertEqual(asked[1][1]["x-api-key"], SECRET)
        self.assertIn("anthropic-version", asked[1][1])
        self.assertGreater(asked[2][2]["options"]["num_ctx"], 8000)
        self.assertTrue(all("How are you?" in json.dumps(a[2]) for a in asked))
        self.assertFalse(any(self.root in json.dumps(a[2]) or "nora" in json.dumps(a).lower() for a in asked))

    def test_a_problem_says_what_to_do(self):
        o, a, c = self.at("openai"), self.at("anthropic"), self.at("other")
        self.assertIn("did not accept the key", self.problem(o, "/responses", 401, {"error": {"message": "Incorrect API key"}}))
        self.assertIn("no credit left", self.problem(o, "/responses", 429, {"error": {"message": "You exceeded your current quota"}}))
        self.assertIn("does not know the model", self.problem(o, "/responses", 404, {"error": {"message": "nope"}}))
        self.assertIn("too long", self.problem(c, "/chat/completions", 400, {"error": {"message": "maximum context length is 8192 tokens"}}))
        self.assertIn("busy", self.problem(c, "/chat/completions", (500, {}), (500, {}), (500, {})))
        self.assertIn("cut off", self.problem(a, "/messages", 200, {"stop_reason": "max_tokens", "content": [{"type": "text", "text": "Dear"}]}))
        self.assertIn("declined", self.problem(a, "/messages", 200, {"stop_reason": "refusal", "content": []}))
        self.assertIn("declined", self.problem(o, "/responses", 200, {"status": "completed", "output": [{"type": "message", "content": [{"type": "refusal", "refusal": "No."}]}]}))
        self.assertIn("empty answer", self.problem(c, "/chat/completions", 200, {"choices": [{"message": {"content": ""}}]}))
        self.assertIn("Check the address", self.problem(c, "/chat/completions", 200, b"<html>Welcome</html>"))
        self.assertIn("Nothing answers", self.problem(dict(c, base="http://127.0.0.1:9"), "/x", 200, {}))
        self.assertIn("Connect one", self.problem({"provider": ""}, "/x", 200, {}))

    def test_busy_for_a_moment(self):
        self.service.answers["/chat/completions"] = [(429, {"error": {"message": "slow down"}}), (503, {}), (200, {"choices": [{"message": {"content": "Fine."}}]})]
        with mock.patch.object(models.time, "sleep") as sleep:
            self.assertEqual(self.ask(self.at("other")), "Fine.")
        self.assertEqual(sleep.call_count, 2)

    def test_the_key_does_not_follow_to_another_address(self):
        self.problem(self.at("other"), "/chat/completions", 302, {})
        self.assertEqual(len(self.service.asked), 1)

    def test_connecting_tries_it_first(self):
        o = self.at("openai", "", key="")
        with self.assertRaises(models.Problem):
            models.connect(self.store, o)
        self.service.answers["/models"] = (401, {"error": {"message": "Incorrect API key"}})
        with self.assertRaises(models.Problem):
            models.connect(self.store, o, "sk-wrong")
        self.assertEqual(models.key_of(self.store, "openai"), "")
        self.service.answers["/models"] = (200, {"data": [{"id": "gpt-6.2-sol", "created": 2}, {"id": "gpt-image-3", "created": 3}, {"id": "gpt-6", "created": 1}, {"id": "text-embedding-3", "created": 1}]})
        self.service.answers["/responses"] = (429, {"error": {"code": "insufficient_quota", "message": "You exceeded your current quota"}})
        with mock.patch.object(models.time, "sleep"), self.assertRaises(models.Problem):  # the list is there, but an answer costs money
            models.connect(self.store, o, SECRET)
        self.assertEqual(models.key_of(self.store, "openai"), "")
        self.service.answers["/responses"] = (200, {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": "ready"}]}]})
        got = models.connect(self.store, o, SECRET)
        self.assertEqual(got, {"choice": {"provider": "openai", "model": "gpt-6.2-sol", "base": ""}, "models": ["gpt-6.2-sol", "gpt-6"]})
        self.assertEqual(models.key_of(self.store, "openai"), SECRET)

    def test_a_service_without_a_list(self):
        o = self.at("other", "", key="")
        with self.assertRaises(models.Problem):
            models.connect(self.store, o)
        self.service.answers["/chat/completions"] = (200, {"choices": [{"finish_reason": "stop", "message": {"content": "ready"}}]})
        self.assertEqual(models.connect(self.store, dict(o, model="small-1"))["models"], [])

    def test_a_local_model(self):
        o = self.at("ollama", "", key="")
        self.service.answers["/api/tags"] = (200, {"models": []})
        with self.assertRaisesRegex(models.Problem, "no model yet"):
            models.connect(self.store, o)
        self.service.answers["/api/tags"] = (200, {"models": [{"name": "qwen4:14b"}, {"name": "nomic-embed-text"}]})
        self.assertEqual(models.connect(self.store, o), {"choice": {"provider": "ollama", "model": "qwen4:14b", "base": ""}, "models": ["qwen4:14b"]})

    def test_the_key_stays_hidden(self):
        models.save_key(self.store, "openai", SECRET)
        file = Path(self.root, "keys.json")
        if models.WINDOWS:
            self.assertNotIn(SECRET, file.read_text())
        else:
            self.assertEqual(stat.S_IMODE(file.stat().st_mode), 0o600)
        profile = self.store.save_profile({"assistant": {"provider": "openai", "model": "gpt-6"}})
        shown = models.describe(self.store, profile)
        self.assertEqual((shown["name"], shown["key"]), ("OpenAI", True))
        self.assertNotIn(SECRET, json.dumps(shown) + json.dumps(models.offers()))
        self.assertNotIn("keys.json", [f.name for f in self.store._text_files()])
        models.save_key(self.store, "openai", "")
        self.assertEqual(models.key_of(self.store, "openai"), "")
        with mock.patch.dict(os.environ, OPENAI_API_KEY="from-outside"):
            self.assertEqual(models.key_of(self.store, "openai"), "from-outside")
        for bad in ("two words", "x" * 700, "schlüssel"):
            with self.assertRaises(models.Problem):
                models.save_key(self.store, "openai", bad)

    def test_what_to_call_it(self):
        for base, model, name in (("https://api.mistral.ai/v1", "large", "mistral.ai"), ("http://192.168.1.20:8080/v1", "small-1", "small-1"), ("https://chat.example.edu/api", "", "chat.example.edu"), ("http://localhost:8000/v1", "", "Another service")):
            self.assertEqual(models.name_of({"provider": "other", "base": base, "model": model}), name)
        self.assertEqual((models.name_of({"provider": "codex"}), models.name_of({})), ("ChatGPT", ""))

    def test_addresses(self):
        self.assertEqual(models.clean_base("https://api.example.com/v1/chat/completions"), "https://api.example.com/v1")
        self.assertEqual(models.clean_base("api.example.com/v1/"), "https://api.example.com/v1")
        self.assertEqual(models.clean_base("http://192.168.1.20:8080/v1"), "http://192.168.1.20:8080/v1")
        for bad in ("http://api.example.com/v1", "ftp://example.com", "https://me:pw@example.com", "https://"):
            with self.assertRaises(models.Problem, msg=bad):
                models.clean_base(bad)
        self.assertEqual(models.clean_choice({"provider": "ollama", "base": "http://localhost:11434/v1"})["base"], "http://localhost:11434")
        for bad in ({"provider": "nobody"}, {"provider": "codex", "model": "a & calc"}):
            with self.assertRaises(models.Problem):
                models.clean_choice(bad)
        self.assertEqual(models.chosen({"assistant": {"provider": "nobody"}})["provider"], "")


class Programs(WithStore):
    """The command-line assistants, replaced by a small Python program that behaves like them."""

    def install(self, provider, code):
        folder = Path(self.root, "bin")
        folder.mkdir(exist_ok=True)
        script = folder / "fake.py"
        script.write_text("import json, os, sys, time\nargs = sys.argv[1:]\nasked = sys.stdin.buffer.read().decode('utf-8')\nseen = lambda **k: json.dump(k, open(%r, 'w'))\n%s\n" % (str(folder / "seen.json"), code), "utf-8")
        exe = folder / ("fake.cmd" if models.WINDOWS else "fake")
        exe.write_text('@"%s" "%s" %%*\r\n' % (sys.executable, script) if models.WINDOWS else '#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, script))
        exe.chmod(0o755)
        patch = mock.patch.object(models, "program", lambda p: str(exe) if p == provider else "")
        patch.start()
        self.addCleanup(patch.stop)
        return {"provider": provider, "model": "", "base": ""}

    def seen(self):
        return json.loads(Path(self.root, "bin", "seen.json").read_text())

    def test_chatgpt_through_codex(self):
        c = self.install("codex", "seen(args=args, asked=asked, files=os.listdir('.'), where=os.getcwd())\nopen(args[args.index('-o') + 1], 'w', encoding='utf-8').write('Schöne Grüße')\nprint('working')")
        self.assertEqual(models.ask(self.store, dict(c, model="gpt-6"), "Wie geht’s?"), "Schöne Grüße")
        seen = self.seen()
        self.assertEqual((seen["asked"], seen["files"]), ("Wie geht’s?", []))
        self.assertEqual(seen["args"][seen["args"].index("--sandbox") + 1], "read-only")
        self.assertIn("gpt-6", seen["args"])
        self.assertFalse(Path(seen["where"]).exists())  # nothing of the question stays behind

    def test_whether_you_are_signed_in(self):
        for code, says in (("print(json.dumps({'loggedIn': True}))", True), ("print('Not logged in'); sys.exit(1)", False), ("print(\"error: unknown command 'auth'\"); sys.exit(1)", None)):
            self.install("claude_code", "seen(args=args)\n" + code)
            self.assertEqual(models.signed_in("claude_code"), says, code)
        self.assertEqual(self.seen()["args"], ["auth", "status"])
        self.assertEqual(models.signed_in("codex"), False)  # it is not installed

    def test_connecting_without_a_sign_in_asks_nothing(self):
        c = self.install("claude_code", "seen(args=args)\nsys.exit(1)")
        with self.assertRaises(models.Problem) as e:
            models.connect(self.store, c, "")
        self.assertEqual((e.exception.sign_in, self.seen()["args"]), (True, ["auth", "status"]))

    def test_what_stops_every_request(self):
        for text, stops in (("You've hit your usage limit. It resets at 9 pm.", True), ("Your credit balance is too low", True), ("429 Too Many Requests", True), ("The answer was empty.", False)):
            self.assertEqual(models.Problem(text).stops, stops, text)
        self.assertTrue(models.Problem("Sign in.", sign_in=True).stops)

    def test_a_terminal_of_its_own(self):
        cmd, folder = ["/opt/my tools/claude", "auth", "login", "it's & that"], Path(self.root)
        with mock.patch.object(models.subprocess, "Popen") as started, mock.patch.object(models, "WINDOWS", True), mock.patch.object(models.subprocess, "CREATE_NEW_CONSOLE", 16, create=True), \
                mock.patch.object(models, "_search_path", return_value=""):  # it asks the registry, which only Windows has
            self.assertTrue(models.open_terminal(cmd, folder, "Sign in"))
        self.assertEqual((started.call_args[0][0], started.call_args[1]["cwd"], started.call_args[1]["creationflags"]), ('cmd.exe /d /s /c "title Sign in & "/opt/my tools/claude" auth login "it\'s & that" || pause"', str(folder), 16))
        with mock.patch.object(models.subprocess, "Popen") as started, mock.patch.object(models, "WINDOWS", False), mock.patch.object(models.sys, "platform", "darwin"):
            self.assertTrue(models.open_terminal(cmd, folder))
        said = started.call_args[0][0]
        script = Path(said[-1]).read_text(encoding="utf-8")
        shutil.rmtree(str(Path(said[-1]).parent))
        self.assertEqual(said[:3], ["open", "-a", "Terminal"])
        self.assertIn("""'/opt/my tools/claude' auth login 'it'"'"'s & that'""", script)
        with mock.patch.object(models.subprocess, "Popen") as started, mock.patch.object(models, "WINDOWS", False), mock.patch.object(models.sys, "platform", "linux"), mock.patch.object(models.shutil, "which", lambda name: name if name == "konsole" else None):
            self.assertTrue(models.open_terminal(cmd, folder))
        shutil.rmtree(str(Path(started.call_args[0][0][-1]).parent))
        self.assertEqual(started.call_args[0][0][:2], ["konsole", "-e"])
        with mock.patch.object(models, "WINDOWS", False), mock.patch.object(models.sys, "platform", "linux"), mock.patch.object(models.shutil, "which", return_value=None):
            self.assertFalse(models.open_terminal(cmd, folder))  # then the page shows the command

    def test_antigravity(self):
        c = self.install("antigravity", "q = json.loads(asked)['message']['content']\nprint(json.dumps({'event': 'step'}))\nprint(json.dumps({'event': 'result', 'result': {'status': 'SUCCESS', 'response': 'You asked: ' + q}}))")
        self.assertEqual(models.ask(self.store, c, "One\nTwo"), "You asked: One\nTwo")

    def test_claude_code(self):
        c = self.install("claude_code", "seen(args=args)\nprint(json.dumps({'is_error': False, 'result': 'Fine.'}))")
        self.assertEqual(models.ask(self.store, c, "Hi"), "Fine.")
        args = self.seen()["args"]
        self.assertEqual(args[args.index("--tools") + 1], "")

    def test_an_older_version(self):
        c = self.install("codex", "if '--ephemeral' in args:\n    sys.exit(print(\"error: unexpected argument '--ephemeral' found\", file=sys.stderr) or 2)\nopen(args[args.index('-o') + 1], 'w').write('Fine.')")
        self.assertEqual(models.ask(self.store, c, "Hi"), "Fine.")
        c = self.install("codex", "sys.exit(print(\"error: unexpected argument '--sandbox' found\", file=sys.stderr) or 2)")
        with self.assertRaisesRegex(models.Problem, "too old"):
            models.ask(self.store, c, "Hi")

    def test_not_signed_in(self):
        c = self.install("claude_code", "print(json.dumps({'is_error': True, 'result': 'Not logged in · Please run /login'}))\nsys.exit(1)")
        with self.assertRaisesRegex(models.Problem, "not signed in to Claude.*run “claude auth login”"):
            models.ask(self.store, c, "Hi")
        c = self.install("codex", "sys.exit(print('401 Unauthorized', file=sys.stderr) or 1)")
        with self.assertRaisesRegex(models.Problem, "run “codex login”"):
            models.ask(self.store, c, "Hi")

    def test_not_installed(self):
        with mock.patch.object(models, "program", lambda p: ""):
            with self.assertRaisesRegex(models.Problem, "not installed"):
                models.connect(self.store, {"provider": "codex"})
            with self.assertRaisesRegex(models.Problem, "not installed"):
                models.ask(self.store, {"provider": "codex", "model": "", "base": ""}, "Hi")

    def test_it_can_be_stopped(self):
        c = self.install("codex", "time.sleep(60)")
        with self.assertRaisesRegex(models.Problem, "no answer within"):
            models.ask(self.store, c, "Hi", seconds=1)
        stop = threading.Event()
        threading.Timer(0.5, stop.set).start()
        with self.assertRaisesRegex(models.Problem, "Stopped"):
            models.ask(self.store, c, "Hi", stop=stop)

    def test_nothing_leaks_from_a_surrounding_session(self):
        with mock.patch.dict(os.environ, CLAUDECODE="1", CLAUDE_CODE_SOMETHING="x", ANTHROPIC_BASE_URL="http://127.0.0.1:1", HOME_OF_TESTS="y"):
            env = models._environment()
        self.assertNotIn("CLAUDECODE", env)
        self.assertNotIn("CLAUDE_CODE_SOMETHING", env)
        self.assertNotIn("ANTHROPIC_BASE_URL", env)
        self.assertEqual(env["HOME_OF_TESTS"], "y")


if __name__ == "__main__":
    unittest.main()
