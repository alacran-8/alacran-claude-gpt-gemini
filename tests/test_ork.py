import json
import os
import sqlite3
import subprocess as sp
import sys
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from ork import checks, prompts, providers
from ork.gitops import Git, detach, junctions, link
from ork.config import alive, locked, run
from ork.providers import arguments

ROOT = Path(__file__).resolve().parents[1]
FAKE = str(ROOT/"tests/fake_cli.py")
QUOTA = {"error": "quota limit reached, try again in 2h 5m"}
OK = ["python", "-c", "print('ok')"]
BAD = ["python", "-c", "raise AssertionError('broken')"]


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
                        ORK_CLAUDE_HOME=str(self.base/"claude"),
                        ORK_CODEX_BIN=FAKE, ORK_AGY_BIN=FAKE, ORK_CLAUDE_BIN=FAKE,
                        FAKE_SCENARIO=str(self.scenario), XDG_CONFIG_HOME=str(self.base),
                        OPENAI_API_KEY="forbidden", CLAUDE_CODE_ENTRYPOINT="forbidden",
                        GIT_CONFIG_GLOBAL=os.devnull, PYTHONUTF8="1")
        self.git("init", "-q")
        self.git("config", "core.autocrlf", "false")
        self.settings()

    def settings(self, checks=None, **more):
        data = dict(wait_for_quota_minutes=0, checks=[OK] if checks is None else checks, **more)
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
        self.settings([["python", "-c", "import os; assert os.path.exists('fixed')"]])
        self.script(astra=[write(a="start"), write(**{"test_x.py": "", "fixed": "bad"}), write(fixed="ok")],
                    neon=[{"text": {"ok": True, "issues": []}}])
        self.call("go", "--tur", "kod")
        self.assertIn("Test weakened", self.record("astra", 2)["prompt"])
        self.assertEqual((self.root/"fixed").read_text(), "ok")
        self.assertIn("assert", (self.root/"test_x.py").read_text())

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
        self.assertEqual(providers.reset("2026-12-21T05:10:29Z"), datetime.fromisoformat(
            "2026-12-21T05:10:29+00:00").timestamp())
