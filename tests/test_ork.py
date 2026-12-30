import base64
import json
import os
import sqlite3
import subprocess as sp
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

from ork import checks, cli, config, engine, prompts, providers
from ork.store import Store
from ork.gitops import Git, detach, junctions, link
from ork.config import alive, locked, run
from ork.providers import arguments

ROOT = Path(__file__).resolve().parents[1]
FAKE = str(ROOT/"tests/fake_cli.py")
QUOTA = {"error": "quota limit reached, try again in 2h 5m"}
OK = ["python", "-c", "print('ok')"]
BAD = ["python", "-c", "import os; assert not os.path.exists('a'), 'broken'"]  # broken by the task
OLD = ["python", "-c", "raise AssertionError('old')"]  # broken before the task


def task(i=1, kind="code", files=None, deps=None):
    return dict(id=i, kind=kind, title=f"İş {i}", files=files or [], prompt="Implement", deps=deps or [])


def plan(*tasks, architect=False):
    return dict(summary="Örnek", needs_architect=architect, question="How?", tasks=list(tasks or [task()]))


def write(**files):
    return {"write": files}


class Repo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "project"
        self.root.mkdir()
        self.home = self.base / "home"
        self.scenario = self.base / "scenario.json"
        self.env = dict(os.environ, PYTHONPATH=str(ROOT), ORK_HOME=str(self.home),
                        ORK_LANG="tr",
                        ORK_CLAUDE_HOME=str(self.base/"claude"),
                        ORK_CODEX_BIN=FAKE, ORK_AGY_BIN=FAKE, ORK_CLAUDE_BIN=FAKE,
                        FAKE_SCENARIO=str(self.scenario), XDG_CONFIG_HOME=str(self.base),
                        OPENAI_API_KEY="forbidden", CLAUDE_CODE_ENTRYPOINT="forbidden",
                        GIT_CONFIG_GLOBAL=os.devnull, PYTHONUTF8="1")
        self.git("init", "-q")
        self.git("config", "core.autocrlf", "false")
        self.settings()

    def settings(self, checks=None, **more):
        data = dict(wait_for_quota_minutes=0, notify=False, checks=[OK] if checks is None else checks, **more)
        (self.root/"ork.json").write_text(json.dumps(data), encoding="utf8")

    def git(self, *args):
        return sp.check_output(["git", "-c", "user.name=test", "-c", "user.email=test@test", *args],
                               cwd=self.root, env=self.env).strip()

    def script(self, **scenario):
        self.scenario.write_text(json.dumps(scenario), encoding="utf8")

    def call(self, *args, code=0):
        res = sp.run([sys.executable, "-m", "ork", *args], cwd=self.root, env=self.env,
                     capture_output=True, encoding="utf8", timeout=90)
        self.assertEqual(res.returncode, code, res.stdout + res.stderr)
        return res.stdout

    def sql(self, query):
        conn = sqlite3.connect(self.root/".orkestra/state.db")
        try:
            return conn.execute(query).fetchall()
        finally:
            conn.close()

    def record(self, provider, i):
        return json.loads((self.base/f"{provider}-{i}.json").read_text("utf8"))

    def supplied(self, content, code=0):
        p = self.base/"plan.json"
        p.write_text(json.dumps(content), encoding="utf8")
        return self.call("İstek", "--plan", str(p), code=code)

    def test_happy_dirty_crlf_undo(self):
        self.git("config", "core.autocrlf", "true")
        a = self.root/"a.txt"
        a.write_bytes(b"initial\r\n")
        self.git("add", "a.txt")
        self.git("commit", "-qm", "start")
        head = self.git("rev-parse", "HEAD")
        a.write_bytes(b"staged\r\n")
        self.git("add", "a.txt")
        index = (self.root/".git/index").read_bytes()
        a.write_bytes(b"dirty\r\n")
        (self.root/"extra").write_bytes(b"user")
        (self.root/".env").write_bytes(b"secret")
        (self.root/".gitignore").write_text("!.env\n")
        self.script(neon=[{"text": plan(), "write": {"stray": "no"}}],
                    astra=[{"text": "quota 429", "write": {"a.txt": "çığ\n", "new": "yes"}}])
        out = self.call("Yap")
        self.assertIn("basarili", out)
        self.assertIn("11/2/5", out)
        self.assertEqual(a.read_bytes(), "çığ\r\n".encode())
        self.assertEqual((self.root/"extra").read_bytes(), b"user")
        self.assertFalse((self.base/"leaked").exists())
        self.assertFalse((self.root/"stray").exists())
        rid = self.sql("SELECT id FROM runs")[0][0]
        self.assertIn(b"extra", self.git("ls-tree", "--name-only", f"refs/ork/{rid}/base"))
        self.assertIn("basarili", self.call("rapor", rid))
        self.call("geri-al", rid)
        self.assertEqual(a.read_bytes(), b"dirty\r\n")
        self.assertFalse((self.root/"new").exists())
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(index, (self.root/".git/index").read_bytes())
        self.assertEqual(self.sql("SELECT outcome FROM calls WHERE provider='astra'"), [("ok",)])

    def test_diagnostics_and_shared_folders_create_no_repository(self):
        self.script()
        plain = self.base/"plain"
        desktop = self.base/"user/Desktop"
        desktop.mkdir(parents=True)
        plain.mkdir()
        env = self.env | dict(TEMP=str(self.base), TMP=str(self.base), USERPROFILE=str(self.base/"user"))
        for folder, command, code in ((plain, "kontrol", 0), (self.base, "do", 1), (desktop, "do", 1)):
            res = sp.run([sys.executable, "-m", "ork", command], cwd=folder, env=env,
                         capture_output=True, encoding="utf8", timeout=90)
            self.assertEqual(res.returncode, code, res.stdout + res.stderr)
            for name in (".git", ".orkestra", ".gitignore"):
                self.assertFalse((folder/name).exists(), (folder, name))

    def test_switch_cooldown(self):
        self.script(astra=[{**QUOTA, "write": {"partial": "bad"}}], neon=[write(ok="done"), write(ok="again")])
        self.assertIn("İnceleme: yapılmadı", self.call("do", "--tur", "kod"))
        self.assertFalse((self.root/"partial").exists())
        self.call("do", "--tur", "kod")
        self.assertFalse((self.base/"astra-1.json").exists())
        self.assertEqual((self.root/"ok").read_text(), "again")

    def test_skills_in_worktree_only(self):
        src = self.base/"claude/skills"
        for name in ("layout", "motion", "colors", "typography"):
            (src/name).mkdir(parents=True)
            (src/name/"SKILL.md").write_text(f"---\nname: {name}\ndescription: {name} guide\n---")
        self.script(astra=[QUOTA], neon=[write(ok="done")])
        output = self.call("layout motion colors typography", "--tur", "kod")
        for provider in ("astra", "neon"):
            self.assertEqual(self.record(provider, 0)["skills"], ["colors", "layout", "motion", "typography"])
        self.assertIn("Beceriler (1)", output)
        rid = self.sql("SELECT id FROM runs")[0][0]
        self.assertNotIn(b".ork-skills", self.git("ls-tree", "-r", f"refs/ork/{rid}/result"))
        self.assertFalse((self.root/".ork-skills").exists())

    def test_force_added_skill_is_never_published(self):
        self.home.mkdir()
        with patch.dict(os.environ, self.env), tempfile.TemporaryDirectory(dir=self.home) as tmp:
            g = Git(self.root, Path(tmp))
            g.bind("forced")
            g.snapshot()
            try:
                g.checkout(g.int)
                folder = g.int/".ork-skills/sample"
                folder.mkdir(parents=True)
                (folder/"SKILL.md").write_text("private")
                g.git(g.int, "add", "-f", ".ork-skills")
                (g.int/"ok").write_text("yes")
                self.assertTrue(g.commit(g.int, "result"))
                self.assertEqual(list(g.changes()), ["ok"])
                self.assertNotIn(".ork-skills", g.git(g.int, "diff", "HEAD^", "HEAD"))
                self.assertEqual(g.apply(), [])
                self.assertFalse((self.root/".ork-skills").exists())
            finally:
                g.cleanup()

    def test_stdin_is_always_a_utf8_request(self):
        requests = ("durum", "geri-al", "-x", "İş: çığ, şüphe ve ölçü")
        self.script(neon=[{"text": plan()} for request in requests],
                    astra=[write(result=request) for request in requests])
        for index, request in enumerate(requests, 1):
            with self.subTest(request=request):
                result = sp.run([sys.executable, "-m", "ork", "--stdin"], cwd=self.root, env=self.env,
                                input=request.encode("utf8"), capture_output=True, timeout=90)
                self.assertEqual(result.returncode, 0, result.stderr.decode("utf8", "replace"))
                rows = self.sql("SELECT data FROM runs ORDER BY rowid")
                self.assertEqual(len(rows), index)
                self.assertEqual(json.loads(rows[-1][0])["request"], request)
                self.assertEqual((self.root/"result").read_text("utf8"), request)

    def test_stop_cancels_active_provider_and_resume_finishes(self):
        self.home.mkdir(exist_ok=True)
        self.script(astra=[{"sleep": 15, **write(interrupted="bad")}, write(first="ok"), write(second="ok")])
        with patch.dict(os.environ, self.env, clear=True), tempfile.TemporaryDirectory(dir=self.home) as tmp:
            git = Git(self.root, Path(tmp), True)
            store = Store(git.root)
            job = engine.Engine.new(git, store, config.config(git.root), "stop test",
                                    plan(task(), task(2, deps=[1])), False)
            stop = store.path/"stop"
            with patch.object(config, "cancel", wraps=config.cancel) as cancel, \
                 patch.object(engine, "cancel", cancel, create=True), \
                 patch.object(job.api, "call", wraps=job.api.call) as calls, \
                 ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(job.execute)
                started = self.base/"astra-0.json"
                deadline = time.monotonic() + 15
                while not started.exists() and not future.done() and time.monotonic() < deadline:
                    time.sleep(.02)
                try:
                    self.assertTrue(started.exists(), "Provider did not start")
                    stop.write_text(job.rid + "\n", "ascii")
                    result = future.result(timeout=10)
                finally:
                    if not future.done():
                        job.stop.set()
                        config.cancel()
                cancel.assert_called()
                self.assertTrue(job.stop.is_set())
                self.assertEqual(calls.call_count, 1)
                self.assertEqual(calls.call_args.args[0], "astra")
            self.assertFalse(stop.exists())
            self.assertFalse((self.root/"interrupted").exists())
            for state in (result, store.get(job.rid)):
                self.assertEqual(state["status"], "bekliyor")
                self.assertIs(state["stopped"], True)
            self.call("devam", job.rid)
            resumed = store.get(job.rid)
            self.assertEqual(resumed["status"], "basarili")
            self.assertFalse(resumed.get("stopped"))
            for name in ("first", "second"):
                self.assertEqual((self.root/name).read_text(), "ok")

    def test_stale_stop_does_not_cancel_new_run(self):
        folder = self.root/".orkestra"
        folder.mkdir(exist_ok=True)
        (folder/"stop").write_text("deadbeef0123", "ascii")
        self.script(astra=[{"sleep": .6, **write(result="ok")}])
        self.call("new request", "--tur", "kod")
        state = json.loads(self.sql("SELECT data FROM runs")[0][0])
        self.assertNotEqual(state["id"], "deadbeef0123")
        self.assertEqual(state["status"], "basarili")
        self.assertFalse(state.get("stopped"))
        self.assertEqual((self.root/"result").read_text(), "ok")

    def test_resume(self):
        self.script(astra=[write(a="one"), QUOTA, write(b="two")], neon=[QUOTA])
        self.supplied(plan(task(), task(2, deps=[1])), 3)
        self.assertFalse((self.root/"a").exists())
        with closing(sqlite3.connect(self.home/"global.db")) as conn, conn:
            conn.execute("DELETE FROM cooldowns")
        self.call("devam")
        self.assertEqual((self.root/"a").read_text(), "one")
        self.assertEqual((self.root/"b").read_text(), "two")
        self.assertIn("İş 2", self.record("astra", 2)["prompt"])

    def test_architect_missing(self):
        self.env["ORK_CLAUDE_BIN"] = str(self.base/"missing.py")
        self.script(astra=[{"text": "Choose A"}, write(ok="done")])
        self.supplied(plan(architect=True))
        self.assertIn("Choose A", (self.root/"DECISIONS.md").read_text())
        self.assertIn("Choose A", self.record("astra", 1)["prompt"])

    def test_conflict_atomic_retry_and_undo(self):
        (self.root/"z").write_text("base")
        self.script(astra=[{**write(a="new", z="result"), "user": {"z": "edited"}}])
        self.call("go", "--tur", "kod", code=4)
        self.assertEqual((self.root/"z").read_text(), "edited")
        self.assertFalse((self.root/"a").exists())
        rid = self.sql("SELECT id FROM runs")[0][0]
        (self.root/"z").write_text("base")
        self.call("uygula", rid)
        (self.root/"z").write_text("later")
        self.call("geri-al", rid, code=4)
        self.assertTrue((self.root/"a").exists())

    def test_failure_escalates_and_blocks_apply(self):
        self.settings([BAD])
        self.script(astra=[write(a=str(i)) for i in range(4)], neon=[write(a="4"), write(a="5")], claude=[{}])
        self.call("go", "--tur", "kod", code=1)
        self.assertFalse((self.root/"a").exists())
        self.assertEqual([x[0] for x in self.sql("SELECT provider FROM calls ORDER BY rowid")],
                         "astra astra astra neon neon claude astra".split())
        self.call("uygula", self.sql("SELECT id FROM runs")[0][0], code=1)

    def test_junction_safety(self):
        deps = self.root/"node_modules"
        deps.mkdir()
        (deps/"keep").write_text("user")
        wt = self.base/"tree"
        wt.mkdir()
        junctions(self.root, wt)
        try:
            self.assertTrue(link(wt/"node_modules"))
        finally:
            detach(wt)
        self.assertFalse((wt/"node_modules").exists())
        self.script(astra=[write(ok="done")])
        self.call("go", "--tur", "kod")
        self.assertEqual((deps/"keep").read_text(), "user")
        self.assertFalse(any((self.home/"wt").rglob("node_modules")))

    def test_parallel_and_overlap(self):
        self.script(**{"t1": {**write(a="a"), "sleep": .8}, "t2": {**write(b="b"), "sleep": .8},
                       "t3": write(c="c")})
        self.supplied(plan(task(1, files=["a*"]), task(2, files=["b"]), task(3, files=["abc"])))
        calls = {x["cwd"]: x for x in [self.record("astra", i) for i in range(3)]}
        self.assertLess(max(calls[x]["start"] for x in ("t1", "t2")),
                        min(calls[x]["end"] for x in ("t1", "t2")))
        self.assertGreaterEqual(calls["t3"]["start"], calls["t1"]["end"])

    def test_weakening_guard(self):
        (self.root/"test_x.py").write_text("def test_a():\n    assert 1\n")
        self.settings([["python", "-c", "import os; assert os.path.exists('fixed') or not os.path.exists('a')"]])
        self.script(astra=[write(a="start"), write(**{"test_x.py": "", "fixed": "bad"}), write(fixed="ok")],
                    neon=[{"text": {"ok": True, "issues": []}}])
        self.call("go", "--tur", "kod")
        self.assertIn("Test weakened", self.record("astra", 2)["prompt"])
        self.assertEqual((self.root/"fixed").read_text(), "ok")
        self.assertIn("assert", (self.root/"test_x.py").read_text())

    def test_failures_from_before_the_run_do_not_block_it(self):
        self.settings([OLD])
        self.script(astra=[write(a="x"), {}], neon=[{"text": {"ok": True, "issues": []}}])
        out = self.call("go", "--tur", "kod")
        self.assertIn("bu işten önce de böyleydi", out)
        self.assertEqual((self.root/"a").read_text(), "x")
        self.assertEqual(self.sql("SELECT purpose FROM calls ORDER BY rowid"), [("task",), ("fix",), ("review",)])
        self.assertIn("failed before the task too", self.record("astra", 1)["prompt"])
        self.assertIn("failed before the task too", self.record("neon", 0)["prompt"])

    def test_new_failure_beside_an_old_one_is_fixed(self):
        self.settings([OLD, BAD])
        self.script(astra=[write(a="x"), {"write": {"a": None, "b": "ok"}}, {}],
                    neon=[{"text": {"ok": True, "issues": []}}])
        self.call("go", "--tur", "kod")
        self.assertFalse((self.root/"a").exists())
        self.assertIn("broken", self.record("astra", 1)["prompt"])
        self.assertIn("not yours to fix", self.record("astra", 1)["prompt"])

    def test_known_failures_need_the_same_lines(self):
        old = checks.failures("..F\nFAIL: test_1 (a.T)\nAssertionError: 1 != 2\nFAILED (failures=1)\n1 failed in 0.1s")
        same = "...F\nFAIL: test_1 (a.T)\nAssertionError: 3 != 2\nFAILED (failures=1)\n1 failed, 9 passed in 2.4s"
        self.assertEqual(checks.failures(same), old)
        self.assertNotEqual(checks.failures(same.replace("test_1", "test_2")), old)
        self.assertGreater(len(checks.failures(same + "\nAssertionError: 3 != 2")), len(old))

    def test_report_lists_project_files_before_memory(self):
        self.script(astra=[write(**{"z.txt": "x"})])
        self.assertRegex(self.call("go", "--tur", "kod"), r"Değişen dosyalar \(7\): z\.txt, AGENTS")

    def test_fix_cap(self):
        self.settings([["python", "-c", "raise Exception(open('letter').read())"]])
        self.script(astra=[write(letter=x) for x in "abcdefghi"])
        self.call("go", "--tur", "kod", code=1)
        self.assertEqual(self.sql("SELECT count(*) FROM calls WHERE purpose='fix'"), [(8,)])
        self.assertFalse((self.root/"letter").exists())

    def test_research_cache_and_reports(self):
        self.script(neon=[{"text": "Bulgular", "write": {"stray": "no"}}])
        for _ in range(2):
            self.call("Ara", "--tur", "arastirma")
        self.assertEqual(self.sql("SELECT count(*) FROM calls"), [(1,)])
        self.assertEqual(len(list(self.root.glob(".orkestra/runs/*/report-1.md"))), 2)
        self.assertFalse((self.root/"stray").exists())
        self.assertFalse((self.root/"TASKS.md").exists())

    def test_review_fix_and_rereview(self):
        issue = {"severity": "high", "file": "a", "detail": "Eksik"}
        self.script(astra=[write(a="first\n"*20), write(a="first\n"*20+"fixed")],
                    neon=[{"text": {"ok": False, "issues": [issue]}, "write": {"stray": "bad"}},
                          {"text": {"ok": True, "issues": []}}])
        self.call("go", "--tur", "kod")
        self.assertIn("Eksik", self.record("astra", 1)["prompt"])
        self.assertIn("+fixed", self.record("neon", 1)["prompt"])
        self.assertNotIn("+first", self.record("neon", 1)["prompt"])
        self.assertFalse((self.root/"stray").exists())

    def test_review_skips_memory_written_by_ork(self):
        self.script(astra=[write(a="first\n"*20)], neon=[{"text": {"ok": True, "issues": []}}])
        self.call("go", "--tur", "kod")
        prompt = self.record("neon", 0)["prompt"]
        self.assertIn("+first", prompt)
        self.assertIn("not part of the change: AGENTS.md, CLAUDE.md", prompt)
        self.assertNotIn("diff --git a/AGENTS.md", prompt)
        self.assertNotIn("diff --git a/TASKS.md", prompt)

    def test_review_keeps_memory_files_edited_by_task(self):
        (self.root/"TASKS.md").write_text("old\n")
        self.script(astra=[write(**{"a": "first\n"*20, "AGENTS.md": "task text\n", "TASKS.md": "task row\n"})],
                    neon=[{"text": {"ok": True, "issues": []}}])
        self.call("go", "--tur", "kod")
        prompt = self.record("neon", 0)["prompt"]
        self.assertIn("+task text", prompt)
        self.assertIn("+task row", prompt)
        self.assertIn("not part of the change: CLAUDE.md", prompt)

    def test_fixed_findings_are_not_reported_as_remaining(self):
        issues = [{"severity": "high", "file": "a", "detail": "Eksik"},
                  {"severity": "low", "file": "a", "detail": "Ufak kusur"}]
        self.script(astra=[write(a="first\n"*20), write(a="first\n"*20+"fixed")],
                    neon=[{"text": {"ok": False, "issues": issues}}, {"text": {"ok": True, "issues": []}}])
        out = self.call("go", "--tur", "kod")
        self.assertNotIn("Eksik", out)
        self.assertNotIn("Ufak kusur", out)

    def test_unfixed_low_finding_is_reported(self):
        self.script(astra=[write(a="first\n"*20)],
                    neon=[{"text": {"ok": True, "issues": [{"severity": "low", "file": "a", "detail": "Ufak kusur"}]}}])
        self.assertIn("Ufak kusur", self.call("go", "--tur", "kod"))

    def test_every_provider_uses_medium(self):
        for provider, flag in (("astra", 'model_reasoning_effort="medium"'), ("claude", "medium")):
            self.assertIn(flag, arguments(provider, "m", True, "x"))
        self.script(astra=[QUOTA], neon=[write(a="ok")])
        self.call("go", "--tur", "kod")
        args = self.record("neon", 0)["args"]
        self.assertEqual(args[args.index("--model")+1], "gemini-4-neon-medium")
        self.assertEqual(self.sql("SELECT DISTINCT effort FROM calls"), [("medium",)])

    def test_review_invalid(self):
        self.script(astra=[write(a="first\n"*20)], neon=[{"text": "all good"}])
        self.assertIn("inceleme yapılamadı", self.call("go", "--tur", "kod", code=1))
        self.assertFalse((self.root/"a").exists())

    def test_no_tests(self):
        self.settings([])
        self.script(astra=[write(**{"app.py": "print('ok')\n"})])
        self.assertIn("test yok", self.call("go", "--tur", "kod"))

    def test_contract_reaches_parallel_tasks_and_fix(self):
        self.settings([])
        self.script(astra=[{**write(**{"a.py": "def f():\n    return 1\n"}), "sleep": .8}, write(**{"a.py": "def f():\n    return 2\n"})],
                    neon=[{**write(**{"test_a.py": "import unittest\nfrom a import f\nclass T(unittest.TestCase):\n"
                                                   "    def test_f(self):\n        self.assertEqual(f(), 2)\n"}), "sleep": .8}])
        self.supplied({**plan(task(1, files=["a.py"]), task(2, kind="test", files=["test_a.py"])),
                       "contract": "a.py: f() -> 2"})
        code, test, fix = self.record("astra", 0), self.record("neon", 0), self.record("astra", 1)
        self.assertLess(max(code["start"], test["start"]), min(code["end"], test["end"]))
        for prompt in (code["prompt"], test["args"][-1], fix["prompt"]):
            self.assertIn("a.py: f() -> 2", prompt)

    def test_low_quota_and_invalid_plan(self):
        self.script(usage="Gemini Models\tFive Hour Limit Remaining\t3%\t2036-01-01T00:00:00Z",
                    astra=[{"text": plan(task(deps=[1]))}, {"text": plan()}, write(a="ok")])
        self.call("go")
        self.assertIn("cycle", self.record("astra", 1)["prompt"])
        self.assertFalse((self.base/"neon-0.json").exists())

    def test_long_brief_and_dependency(self):
        t = task(kind="research")
        t["prompt"] = "x" * 25000
        self.script(neon=[{"text": "answer" * 200}], astra=[write(ok="done")])
        self.supplied(plan(t, task(2, deps=[1])))
        self.assertIn("Read .ork-brief.md", self.record("neon", 0)["args"][-1])
        self.assertEqual(self.record("astra", 0)["prompt"].count("answer"), 100)
        self.assertFalse((self.root/".ork-brief.md").exists())

    def test_merge_conflict_retries(self):
        self.script(t1=write(shared="one"), t2={**write(shared="two"), "sleep": .6})
        self.supplied(plan(task(files=["a"]), task(2, files=["b"])))
        self.assertEqual(self.sql("SELECT count(*) FROM calls"), [(3,)])
        self.assertEqual((self.root/"shared").read_text(), "two")

    def test_install_rollback_and_nested_junction(self):
        self.home.mkdir()
        (self.root/"a").write_bytes(b"original")
        with patch.dict(os.environ, self.env), tempfile.TemporaryDirectory(dir=self.home) as tmp:
            g = Git(self.root, Path(tmp))
            g.bind("rollback")
            g.snapshot()
            try:
                g.checkout(g.int)
                (g.int/"a").write_bytes(b"replacement")
                (g.int/"b").write_bytes(b"new")
                g.commit(g.int, "result")
                nested = g.int/"nested"
                nested.mkdir()
                (self.root/".venv").mkdir()
                (self.root/".venv"/"keep").write_text("safe")
                junctions(self.root, nested)
                install = g.install

                def fail_second(source, target):
                    if target.name == "b":
                        raise PermissionError(target)
                    install(source, target)

                with patch.object(g, "install", fail_second), self.assertRaises(PermissionError):
                    g.apply()
                self.assertEqual((self.root/"a").read_bytes(), b"original")
                self.assertFalse((self.root/"b").exists())
                self.assertEqual((self.root/".venv/keep").read_text(), "safe")
            finally:
                g.cleanup()

    def test_existing_memory_and_delete(self):
        (self.root/"AGENTS.md").write_text("keep")
        (self.root/"TASKS.md").write_text("before\n<!-- ork:start -->old<!-- ork:end -->after")
        (self.root/"obsolete").write_text("original")
        self.script(astra=[write(obsolete=None)])
        self.call("go", "--tur", "kod")
        self.assertFalse((self.root/"obsolete").exists())
        self.assertEqual((self.root/"AGENTS.md").read_text(), "keep")
        tasks = (self.root/"TASKS.md").read_text("utf8")
        self.assertTrue(tasks.startswith("before") and tasks.endswith("after") and "old" not in tasks)
        self.call("geri-al", self.sql("SELECT id FROM runs")[0][0])
        self.assertEqual((self.root/"obsolete").read_text(), "original")

    def test_no_diff_failover(self):
        self.script(astra=[{}, {}], neon=[write(ok="yes")])
        self.call("go", "--tur", "kod")
        self.assertEqual(self.sql("SELECT provider FROM calls"), [("astra",), ("astra",), ("neon",)])

    def test_high_review_without_claude(self):
        issue = {"text": {"ok": False, "issues": [{"severity": "high", "file": "a", "detail": "hata"}]}}
        self.script(astra=[write(a="start\n"*16), write(a="end\n"*16)], neon=[issue, issue], claude=[QUOTA])
        self.call("go", "--tur", "kod", code=1)
        self.assertFalse((self.root/"a").exists())

    def test_protected_names_and_global_ignore(self):
        ignore = self.base/"ignore"
        ignore.write_text("private.data\n")
        global_cfg = self.base/"gitconfig"
        global_cfg.write_text(f'[core]\n    excludesFile = "{ignore.as_posix()}"\n')
        self.env["GIT_CONFIG_GLOBAL"] = str(global_cfg)
        items = [".env.dev", "private.data", "id_rsa.pub", "private.key", "server.pem", ".ork-brief.md"]
        for n in items + [".env.example"]:
            (self.root/n).write_text("value")
        self.script(astra=[write(ok="yes")])
        self.call("go", "--tur", "kod")
        rid = self.sql("SELECT id FROM runs")[0][0]
        files = self.git("ls-tree", "--name-only", f"refs/ork/{rid}/base").decode().splitlines()
        self.assertIn(".env.example", files)
        self.assertFalse(set(files).intersection(items))


class Notifications(unittest.TestCase):
    def setUp(self):
        windows = Mock(wraps=os)
        windows.name = "nt"
        windows.environ = os.environ
        for context in (patch.dict(os.environ, {"ORK_LANG": "tr"}),
                        patch.object(cli, "os", windows, create=True), patch.object(sys, "platform", "win32"),
                        patch.object(sp, "CREATE_NO_WINDOW", 0x08000000, create=True),
                        patch.object(sp, "DETACHED_PROCESS", 8, create=True),
                        patch.object(sp, "CREATE_NEW_PROCESS_GROUP", 512, create=True)):
            context.start()
            self.addCleanup(context.stop)
        self.project = "Proje-'$Özel"
        self.run_data = dict(id="a123b456c789", request="İş '$() " + "ş" * 92 + "TRUNCATE_HERE",
                             status="basarili")

    @patch("subprocess.Popen")
    def test_notify_maps_status_and_passes_values_only_in_environment(self, spawn):
        self.assertIs(config.DEFAULTS["notify"], True)
        for status, stopped, waiting, title in (
                ("basarili", False, None, "Bitti"), ("basarisiz", False, None, "Başarısız"),
                ("bekliyor", False, None, "Bekliyor"), ("bekliyor", False, "quota", "Kota bekliyor"),
                ("bekliyor", False, "network", "İnternet bekliyor"), ("bekliyor", True, "network", "Durduruldu"),
                ("cakisma", False, None, "Çakışma")):
            with self.subTest(status=status, stopped=stopped, waiting=waiting):
                spawn.reset_mock()
                data = dict(self.run_data, status=status, stopped=stopped, waiting=waiting)
                cli.notify({}, self.project, data)
                spawn.assert_called_once()
                argv = spawn.call_args.args[0]
                self.assertEqual(Path(argv[0]).name.lower(), "powershell.exe")
                self.assertFalse(spawn.call_args.kwargs.get("shell"))
                script = " ".join(argv[1:])
                if "-encodedcommand" in script.lower():
                    script += " " + base64.b64decode(argv[-1]).decode("utf-16le")
                options = spawn.call_args.kwargs
                flags = options.get("creationflags", 0)
                self.assertTrue(flags & (sp.CREATE_NO_WINDOW | sp.DETACHED_PROCESS)
                                or "hidden" in script.lower() or options.get("startupinfo"))
                self.assertIn("notifyicon", script.lower())
                self.assertIn("sahne", script)
                self.assertIn("--ac", script)
                env = spawn.call_args.kwargs["env"]
                for value in (title, data["id"], self.project, data["request"][:8]):
                    self.assertNotIn(value, script)
                used = [value for key, value in env.items() if f"$env:{key}".lower() in script.lower()]
                self.assertIn(title, used)
                self.assertIn(data["id"], used)
                self.assertTrue(any(self.project in value and data["request"][:100] in value
                                    and "TRUNCATE_HERE" not in value for value in used))

    @patch("subprocess.Popen")
    def test_notify_disabled(self, spawn):
        cli.notify({"notify": False}, self.project, self.run_data)
        spawn.assert_not_called()

    def test_spawn_failure_preserves_new_and_resume_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, ORK_HOME=tmp), \
             patch.object(cli, "Git") as git, patch.object(cli.Engine, "execute", autospec=True) as execute, \
             patch("subprocess.Popen", side_effect=OSError("no powershell")) as spawn:
            root = Path(tmp)/"project"
            (root/".orkestra").mkdir(parents=True)
            git.return_value.root = root
            git.return_value.changes.return_value = []

            def finish(job):
                self.assertFalse((root/".orkestra/stop").exists())
                job.save(status="basarili" if job.r["request"] == "new" else "basarisiz")
                return job.r

            execute.side_effect = finish
            self.assertEqual(cli.main(["new"]), 0)
            spawn.assert_called_once()
            spawn.reset_mock()
            store = Store(root)
            store.save(store.get() | dict(status="bekliyor", request="resume"))
            (store.path/"stop").write_text(store.get()["id"], "ascii")  # Arrived after the run ended.
            self.assertEqual(cli.main(["devam"]), 1)
            spawn.assert_called_once()
            self.assertEqual(execute.call_count, 2)


class Units(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows process tree")
    def test_timeout_kills_child(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = ("import sys, subprocess, time; from pathlib import Path; "
                      "child=subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(10)']); "
                      "Path('pid').write_text(str(child.pid)); time.sleep(10)")
            started = time.monotonic()
            with self.assertRaises(sp.TimeoutExpired):
                run([sys.executable, "-c", script], tmp, 1.5)
            pid = int((Path(tmp)/"pid").read_text())
            while alive(pid) and time.monotonic() - started < 4:
                time.sleep(.05)
            self.assertLess(time.monotonic() - started, 5)
            self.assertFalse(alive(pid))

    def test_launcher_python_settings_do_not_leak(self):
        from ork.config import environment
        root = str(Path(__file__).resolve().parents[1])
        with patch.dict(os.environ, PYTHONSAFEPATH="1", PYTHONPATH=os.pathsep.join([root, "kept"])):
            env = environment()
        self.assertNotIn("PYTHONSAFEPATH", env)
        self.assertEqual(env["PYTHONPATH"], "kept")

    def test_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/"lock").write_text("0")
            with locked(folder):
                with self.assertRaises(RuntimeError), locked(folder):
                    self.fail("Second lock acquired")
            self.assertFalse((folder/"lock").exists())

    def test_lock_of_reused_pid_is_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp)/"lock"
            lock.write_text(str(os.getpid()))
            self.assertTrue(alive(os.getpid(), lock.stat().st_mtime))
            if os.name == "nt":
                os.utime(lock, (1e9, 1e9))  # Written long before this process started.
                with locked(Path(tmp)):
                    pass
                self.assertFalse(lock.exists())

    def test_filters(self):
        self.assertTrue(prompts.overlap(["src/*.py"], ["src/sub/**"]))
        self.assertTrue(prompts.overlap([], ["a"]))
        self.assertFalse(prompts.overlap(["abc/"], ["def/"]))
        self.assertEqual(checks.signature("fault /one/a:12 123"), checks.signature("fault /two/b:34 456"))
        self.assertNotIn("\x1b", checks.excerpt("\x1b[31mERROR"))
        self.assertLessEqual(len(checks.excerpt("traceback"+"x"*9000)), 4000)

    def test_reset_times(self):
        now = datetime.now().timestamp()
        self.assertAlmostEqual(providers.reset("try again in 2h 5m")-now, 7500, delta=2)
        self.assertEqual(datetime.fromtimestamp(providers.reset("try again at 3:45 PM")).hour, 15)
        log = "try again at 3:45 PM. 2026-12-16T07:30:29.971406Z ERROR codex_models_manager"
        self.assertEqual(providers.reset(log), providers.reset("try again at 3:45 PM"))
        self.assertEqual(providers.reset("try again at Jan 5th, 2031 3:05 PM"), datetime(2031, 1, 5, 15, 5).timestamp())
        for text, seconds in (("2 days 3 hours 5 minutes", 183900), ("1 hour and 20 min", 4800), ("2h5m", 7500),
                              ("1.5s", 1.5), ("500ms", .5)):
            self.assertAlmostEqual(providers.reset("try again in " + text)-datetime.now().timestamp(), seconds, delta=2)
        self.assertEqual(providers.reset("2026-12-21T05:10:29Z"), datetime.fromisoformat(
            "2026-12-21T05:10:29+00:00").timestamp())
