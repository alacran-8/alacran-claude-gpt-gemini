import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from ork import checks, cli, prompts, providers, skills
from ork.config import config
from ork.engine import Engine, Waiting
from ork.gitops import Git, excluded
from ork.store import Store
from tests.test_ork import FAKE, QUOTA, plan, task, write

GOOD = {"text": 'Result:\n```json\n{"ok":true,"issues":[]}\n```'}
HIGH = {"text": {"ok": False, "issues": [{"severity": "high", "file": "a", "detail": "Eksik"}]}}


class Local(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.src = self.base/"claude"
        self.root = self.base/"project"
        self.home = self.base/"home"
        self.scenario = self.base/"scenario.json"
        (self.root/".orkestra").mkdir(parents=True)
        self.home.mkdir()
        env = patch.dict(os.environ, ORK_LANG="tr", ORK_HOME=str(self.home), ORK_CLAUDE_HOME=str(self.src),
                         ORK_CODEX_BIN=FAKE, ORK_AGY_BIN=FAKE, ORK_CLAUDE_BIN=FAKE,
                         FAKE_SCENARIO=str(self.scenario))
        env.start()
        self.addCleanup(env.stop)
        self.cfg = config(self.root) | {"wait_for_quota_minutes": 0}
        self.db = Store(self.root)
        self.g = Mock(root=self.root, folder=self.home, int=self.home/"int", ref="ref/")
        self.g.int.mkdir()
        self.g.checkout.side_effect = self.checkout
        self.g.remove.side_effect = shutil.rmtree
        self.g.manifest.return_value = False
        self.g.changes.return_value = {}
        self.g.apply.return_value = []
        self.g.git.return_value = ""
        self.engine = Engine.new(self.g, self.db, self.cfg, "istek", plan(), True)
        self.engine.save(summary="iş", research=False, usage_checked=True)
        self.r = self.engine.r

    def checkout(self, p, rev="result", deps=False):
        if p.exists():
            shutil.rmtree(p)
        p.mkdir()
        return p

    def script(self, **steps):
        self.scenario.write_text(json.dumps(steps), "utf8")

    def record(self, model, i=0):
        return json.loads((self.base/f"{model}-{i}.json").read_text("utf8"))

    def skill(self, name, desc, folder=None):
        p = (folder or self.src/"skills"/name)/"SKILL.md"
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_text(f"---\nname: {name}\ndescription: {desc}\n---\nBody", "utf8")
        return p

    def review_ready(self):
        self.engine.save(phase="review")
        self.engine.lines = Mock(return_value=30)
        self.db.task(self.engine.rid, task() | dict(status="basarili", lines=30, provider="astra"))


class Audit(Local):
    def test_keyword_guesses_are_few_but_choices_are_not_limited(self):
        words = "alpha beta gamma delta epsilon zeta eta theta".split()
        for w in words:
            self.skill("tests-" + w, f"Testing with {w}")
        catalog = skills.index(self.cfg)
        self.assertEqual(len(skills.select(catalog, "test ekle", [])), skills.GUESSES)
        self.assertEqual(len(skills.select(catalog, "x", [], list(catalog))), len(words))
        self.assertEqual(len(skills.select(catalog, " ".join("/tests-" + w for w in words), [])), len(words))

    def test_locked_folder_does_not_lose_the_answer(self):
        self.script(neon=[{"text": "answer"}])
        self.g.remove.side_effect = PermissionError("busy")
        self.assertEqual(self.engine.readonly("neon", "review", "x"), "answer")
        with patch("os.rmdir", side_effect=PermissionError("busy")):
            self.script(claude=[{"text": "decision"}])
            self.assertEqual(self.engine.readonly("claude", "decision", "x"), "decision")

    def test_advice_after_worktree_removal(self):
        bad = {"error": "broken"}
        self.script(astra=[bad, bad, write(a="ok")], neon=[bad, bad], claude=[{"text": "advice"}])
        call = self.engine.api.call
        def verify(model, purpose, prompt, cwd, readonly=True, task=""):
            self.assertTrue(cwd.is_dir())
            if purpose == "task":
                self.assertEqual(task, "1")
            return call(model, purpose, prompt, cwd, readonly, task=task)
        with patch.object(self.engine.api, "call", verify):
            self.engine.worker(task("1"), "")
        self.assertIn("Advice: advice", self.record("astra", 2)["prompt"])

    def test_review_quota_fallback_and_note(self):
        self.review_ready()
        self.script(neon=[QUOTA], astra=[GOOD])
        self.assertEqual(self.engine.review(), "apply")
        self.assertIn("Bağımsız inceleme yapılamadı, aynı model inceledi", self.r["issues"])
        self.assertIn("neon", self.db.cooldowns())

    def test_review_cooling_and_both_out(self):
        self.review_ready()
        self.db.cool("neon", time.time()+600, "quota")
        self.script(astra=[QUOTA])
        self.assertEqual(self.engine.execute()["status"], "bekliyor")
        self.assertEqual(self.r["phase"], "review")
        self.assertFalse((self.base/"neon-0.json").exists())

    def test_invalid_review_once_then_fallback(self):
        self.review_ready()
        self.script(neon=[{"text": "bad"}, {"text": {"ok": 1, "issues": []}}], astra=[GOOD])
        self.assertEqual(self.engine.review(), "apply")
        self.assertIn("Correct invalid JSON", self.record("neon", 1)["prompt"])
        self.assertTrue(self.record("astra"))

    def test_exhausted_invalid_review_stops_after_fallback(self):
        self.review_ready()
        bad = {"text": "malformed"}
        self.script(neon=[bad, bad], astra=[bad, GOOD])
        with self.assertRaisesRegex(RuntimeError, "inceleme yapılamadı"):
            self.engine.review()
        self.assertEqual(self.db.sql("SELECT count(*) FROM calls"), [(3,)])

    def test_check_quota_resets_partial_and_counts_only_real_fix(self):
        self.script(astra=[QUOTA | write(partial="bad")], neon=[write(a="new")])
        def commit(p, *_):
            self.assertFalse((p/"partial").exists())
            return (p/"a").is_file()
        self.g.commit.side_effect = commit
        with patch("ork.checks.check", side_effect=[("başarısız", "err"), ("geçti", "")]):
            self.assertEqual(self.engine.check(), "review")
        self.assertEqual(self.r["fixes"], 1)
        self.assertEqual(self.r["failures"], {checks.signature("err"): 1})
        self.assertIn("neon", self.r["fix_lines"])

    def test_review_fix_both_out_preserves_pending_fix(self):
        self.review_ready()
        self.script(neon=[HIGH, QUOTA, write(fixed="yes")], astra=[QUOTA])
        self.assertEqual(self.engine.execute()["status"], "bekliyor")
        self.assertEqual(self.r["fixes"], 0)
        self.db.sql("DELETE FROM cooldowns WHERE provider='neon'", shared=True)
        self.assertEqual(self.engine.review(), "check")
        self.assertIn("Fix:", self.record("neon", 2)["prompt"])
        self.assertEqual(self.r["fixes"], 1)

    def test_failed_review_fix_is_retried(self):
        self.review_ready()
        self.script(neon=[HIGH, write(fixed="yes")], astra=[{"text": "nothing"}, {"error": "crashed"}])
        self.g.commit.side_effect = [False, True]
        self.assertEqual(self.engine.review(), "check")
        self.assertEqual(self.r["fixes"], 3)
        self.assertIn("Eksik", self.record("neon", 1)["prompt"])

    def test_locked_folder_does_not_hide_the_result(self):
        self.engine.save(phase="apply")
        self.g.cleanup.side_effect = PermissionError("locked")
        self.assertEqual(self.engine.execute()["status"], "basarili")
        self.assertIn("Geçici klasör silinemedi: locked", [x for x, in self.db.sql("SELECT message FROM events")])

    def test_new_attempt_forgets_login_problems_but_not_quota(self):
        self.engine.save(phase="apply")
        for name, reason in (("astra", "auth"), ("claude", "missing"), ("neon", "quota")):
            self.db.cool(name, time.time()+600, reason)
        self.engine.execute()
        self.assertEqual(list(self.db.cooldowns()), ["neon"])

    def test_live_check_ends_cooldown(self):
        for name in ("astra", "neon"):
            self.db.cool(name, time.time()+600, "quota")
        self.script(astra=[{"text": "OK"}], neon=[QUOTA], claude=[{"text": "OK"}])
        with redirect_stdout(io.StringIO()):
            cli.control(self.db, self.cfg, True)
        self.assertEqual(list(self.db.cooldowns()), ["neon"])

    def test_both_fix_providers_cooling(self):
        for name in ("astra", "neon"):
            self.db.cool(name, time.time()+600, "quota")
        with self.assertRaises(Waiting):
            self.engine.fix("astra", "err")
        self.assertEqual(self.db.waiting(), "quota")
        self.db.cool("neon", time.time()+300, "network")
        self.assertEqual(self.db.waiting(), "network")
        self.assertEqual(self.r["fixes"], 0)

    def test_wrapped_plan_review_decision_and_validation(self):
        self.script(neon=[{"text": "Here " + json.dumps(plan()) + " end"}, HIGH],
                    claude=[{"text": '```json\n{"accept":true,"instructions":""}\n```'}])
        self.assertEqual(self.engine.planning()["summary"], "Örnek")
        self.review_ready()
        self.engine.save(review_step=1, reviewer="neon")
        self.assertEqual(self.engine.review(), "apply")
        for invalid in ('{"a":1} {"a":2}', '[{"a":1}]', 'null', '```json\n[{"a":1}]\n```'):
            with self.assertRaises(ValueError):
                prompts.model_json(invalid)

    def test_truncated_review_names_partial_and_remaining(self):
        self.review_ready()
        self.script(neon=[GOOD])
        self.g.git.side_effect = ["", "diff --git a/a b/a\n+a\ndiff --git a/b b/b\n+" + "x"*61000,
                                  "a\0b\0c.js\0"]
        self.engine.review()
        prompt = self.record("neon")["prompt"]
        self.assertIn("Diff truncated", prompt)
        self.assertTrue(prompt.endswith("worktree:\nb\nc.js"))
        self.assertNotIn("x"*60001, prompt)

    def test_failed_resume_resets_limits_keeps_done(self):
        self.review_ready()
        self.g.git.return_value = "30\t0\ta"
        self.engine.save(status="basarisiz", issues=["inceleme yapılamadı"], fixes=8, failures={"x": 5})
        self.script(neon=[GOOD])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.dispatch(self.g, self.db, Mock(request="devam", id=None)), 0)
        r = self.db.get()
        self.assertEqual((r["fixes"], r["failures"], r["issues"]), (0, {}, []))
        self.assertEqual(self.db.tasks(r["id"])[0]["status"], "basarili")
        self.assertEqual(self.db.sql("SELECT purpose FROM calls"), [("review",)])
        self.g.merge.assert_not_called()

    def test_unittest_without_package_and_empty(self):
        p = self.g.int/"tests/test_a.py"
        p.parent.mkdir()
        self.g.git.return_value = "tests/test_a.py\0"
        self.g.changes.return_value = ["tests/test_a.py"]
        p.write_text("import unittest\nclass T(unittest.TestCase):\n def test_ok(self): pass\n")
        self.assertEqual(checks.check(self.g, self.engine.api), ("geçti", ""))
        p.write_text("import unittest\nclass T(unittest.TestCase):\n def test_bad(self): self.fail()\n")
        self.assertEqual(checks.check(self.g, self.engine.api)[0], "başarısız")
        p.write_text("")
        self.assertEqual(checks.check(self.g, self.engine.api), ("test yok", ""))

    def test_missing_pytest_is_failure(self):
        (self.g.int/"test_x.py").write_text("import pytest")
        self.g.git.return_value = "test_x.py\0"
        with patch("ork.checks.run", return_value=(1, "", "No module named pytest")) as run:
            result, error = checks.check(self.g, self.engine.api)
        self.assertEqual(run.call_args.args[0], [sys.executable, "-m", "pytest"])
        self.assertEqual(result, "başarısız")
        self.assertIn("No module named pytest", error)

    def test_node_fallback_and_real_script(self):
        package = self.g.int/"package.json"
        package.write_text("{}")
        for ext in ("js", "mjs"):
            self.g.git.return_value = f"src/a.test.{ext}\0"
            self.assertEqual(list(checks.commands(self.g, self.cfg)), [["node", "--test"]])
        package.write_text('{"scripts":{"test":"custom"}}')
        self.assertEqual(list(checks.commands(self.g, self.cfg)), [[checks.NPM, "run", "test"]])

    def test_dependency_notice_and_rules(self):
        self.assertIn("npm install --package-lock-only --ignore-scripts", prompts.RULES)
        self.assertIn("Never install", prompts.RULES)
        self.g.changes.return_value = ["package.json"]
        with redirect_stdout(io.StringIO()) as out:
            cli.report(self.g, self.db, self.r)
            self.assertNotIn("kurmanız", out.getvalue())
            cli.report(self.g, self.db, self.r | {"applied": True})
            self.assertIn("kurmanız", out.getvalue())

    def test_daily_cache_and_report_paths(self):
        self.script(neon=[{"text": "first"}, {"text": "second"}])
        with patch("ork.engine.date") as date:
            date.today.side_effect = ["2026-01-01", "2026-01-01", "2026-01-02"]
            for _ in range(3):
                self.engine.worker(task("1", kind="analysis"), "")
        report = self.engine.api.logs/"report-1.md"
        self.assertEqual(report.read_text("utf8"), "second")
        self.assertEqual(self.db.sql("SELECT count(*) FROM calls"), [(2,)])
        with redirect_stdout(io.StringIO()) as out:
            cli.report(self.g, self.db, self.r)
        self.assertIn(str(report.resolve()), out.getvalue())

    def test_answer_words_do_not_classify_failure(self):
        bad = {"text": "quota credits login", "exit": 1}
        self.script(astra=[bad, bad | {"stderr": "login required"}], neon=[bad],
                    claude=[bad, {"usage": {"cache_creation_input_tokens": 13, "cache_read_input_tokens": 7}}])
        for provider in ("astra", "neon", "claude"):
            result = self.engine.api.call(provider, "probe", "test", self.g.int)
            self.assertEqual(result.error_kind, "other")
        self.assertEqual(self.db.cooldowns(), {})
        self.assertEqual(self.engine.api.call("astra", "probe", "test", self.g.int).error_kind, "auth")
        result = self.engine.api.call("claude", "probe", "test", self.g.int)
        self.assertEqual((result.tokens_in, result.tokens_cached), (31, 7))


class Skills(Local):
    def test_sources_frontmatter_cache_exclusions(self):
        main = self.skill("Main", ">\n  User guide\n  for layout")
        plugin = self.src/"plugins/cache/example/1"
        self.skill("main", "plugin copy", plugin/"nested/main")
        self.skill("extra", "|\n  Alpha\n  Beta", plugin/"tools/extra")
        self.skill("off", "Disabled", self.src/"plugins/cache/off")
        self.skill("EXTRA", "synced copy", self.src/"plugins/synced/extra")
        self.skill("synced", '"Quoted: value"', self.src/"plugins/synced/deep/s")
        self.skill("plain", "'Single quotes'")
        for name in ("codex-devret", "caveman-more", "loop"):
            self.skill(name, "excluded")
        for name in skills.SKIP:
            self.skill("blocked", "skip", plugin/name/"trap")
        (self.src/"settings.json").write_text(json.dumps(
            {"enabledPlugins": {"on@org": True, "off@org": False}, "secret": "NOT_IN_CACHE"}))
        (self.src/"plugins/installed_plugins.json").write_text(json.dumps({"version": 2, "plugins": {
            "on@org": [None, {"installPath": str(plugin)}],
            "off@org": [{"installPath": str(self.src/"plugins/cache/off")}]
        }}))
        catalog = skills.index(self.cfg)
        self.assertEqual(set(catalog), {"main", "extra", "synced", "plain"})
        self.assertEqual(catalog["main"].description, "User guide for layout")
        self.assertEqual(catalog["extra"].description, "Alpha\nBeta")
        self.assertEqual(catalog["synced"].description, "Quoted: value")
        self.assertEqual(catalog["plain"].description, "Single quotes")
        self.assertEqual(catalog["main"].size, main.stat().st_size)
        self.assertNotIn("NOT_IN_CACHE", (self.home/"skills.json").read_text())
        with patch("ork.skills.metadata", side_effect=AssertionError):
            self.assertEqual(skills.index(self.cfg), catalog)
        self.skill("Main", "new description")
        self.assertEqual(skills.index(self.cfg)["main"].description, "new description")
        (self.src/"settings.json").write_text("not json")
        (self.home/"skills.json").write_text("wrong")
        self.assertEqual(skills.index(self.cfg)["extra"].description, "synced copy")

    def test_turkish_four_matches_no_match_and_explicit(self):
        for name, desc in [("security-check", "security review"), ("move", "animation tooling"),
                           ("graphs", "chart rendering"), ("deck", "slides authoring"),
                           ("sql-tools", "postgres queries")]:
            self.skill(name, desc)
        catalog = skills.index(self.cfg)
        self.assertEqual(set(skills.select(catalog, "GÜVENLİK, animasyon, grafik ve sunum", [])),
                         {"security-check", "move", "graphs", "deck"})
        self.assertEqual(skills.select(catalog, "Bir yemek tarifi yaz", []), [])
        self.assertEqual(skills.select(catalog, "Lütfen /SQL-tools kullan", []), ["sql-tools"])
        self.assertEqual(skills.select(catalog, "Please move the kitchen", [], []), [])
        self.assertEqual(skills.select(catalog, "yemek", ["deck", "move", "DECK"]), ["deck", "move"])
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(["skill", "güvenlik"]), 0)
        self.assertRegex(out.getvalue(), r"security-check \(\d+\.\d+\)")
        self.assertFalse(list(self.base.glob("*-0.json")))

    def test_duplicates_only_collapsed_without_planner(self):
        self.skill("a-guide", "Design responsive frontend layouts with typography and color")
        self.skill("b-guide", "Design responsive frontend layouts with typography and color palettes")
        catalog = skills.index(self.cfg)
        self.assertEqual(len(list(skills.ranked(catalog, "arayüz tasarımı"))), 2)
        self.assertEqual(skills.select(catalog, "arayüz tasarımı", []), ["a-guide"])
        self.assertEqual(set(skills.select(catalog, "a-guide b-guide", [])), {"a-guide", "b-guide"})

    def test_planner_drops_invented_and_may_pick_any_name(self):
        self.skill("layout", "frontend design " + "a"*180)
        self.skill("db-guide", "sql queries")
        self.skill("special", "marine biology")
        self.engine.save(plan=None, request="arayüz tasarımı /special")
        self.script(neon=[{"text": plan(task() | {"skills": ["layout", "fake", "db-guide"]})}])
        self.engine.plan()
        self.assertEqual(self.db.tasks(self.engine.rid)[0]["skills"], ["special", "layout", "db-guide"])
        prompt = self.record("neon")["prompt"]
        self.assertIn("layout: frontend design", prompt)
        self.assertNotIn("a"*121, prompt)
        self.assertNotIn("sql queries", prompt)
        self.assertIn("db-guide", prompt)
        with self.assertRaises(ValueError):
            prompts.validate(plan(task() | {"skills": "layout"}))

    def test_disabled_and_forced_cli(self):
        for name in ("first", "second"):
            self.skill(name, "test skill")
        self.script(astra=[write(ok="yes"), write(ok="yes")])
        with patch("ork.cli.Git", return_value=self.g), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(["go", "--tur", "kod", "--skill", "first", "--skill", "second"]), 0)
            self.assertEqual(cli.main(["first", "--tur", "kod", "--skillsiz"]), 0)
        self.assertIn("Beceriler (1): first, second", out.getvalue())
        self.assertEqual(self.record("astra")["skills"], ["first", "second"])
        self.assertEqual(self.record("astra", 1)["skills"], [])

    def test_provider_switch_fix_review_and_cleanup(self):
        self.skill("motion", "animation")
        self.engine.save(request="animasyon")
        self.engine.plan()
        t, = self.db.tasks(self.engine.rid)
        self.assertEqual(t["skills"], ["motion"])
        self.script(astra=[QUOTA], neon=[write(ok="yes"), write(ok="fix"), GOOD])
        def commit(p, *_):
            self.assertFalse((p/".ork-skills").exists())
            return True
        self.g.commit.side_effect = commit
        self.engine.worker(t, "")
        self.engine.fix("astra", "err")
        self.engine.get_review("neon", "review")
        for record in (self.record("astra"), self.record("neon"), self.record("neon", 1)):
            self.assertEqual(record["skills"], ["motion"])
            self.assertIn("Read .ork-skills/motion/SKILL.md", record["prompt"])
            self.assertIn("security rules win", record["prompt"])
        self.assertEqual(self.record("neon", 2)["skills"], [])
        self.assertFalse((self.root/".ork-skills").exists())

    def test_copy_limits_and_no_links(self):
        src = self.skill("pack", "docs").parent
        for name in ("a.zip", "sound.WAV", ".git/config", "node_modules/lib"):
            (src/name).parent.mkdir(exist_ok=True)
            (src/name).write_text("skip")
        for i in range(9):
            with (src/f"{i}.dat").open("wb") as f:
                f.truncate(2*skills.MB)
        with (src/"big").open("wb") as f:
            f.truncate(2*skills.MB + 1)
        (src/"helper").write_text("small")
        target = self.base/"outside"
        target.mkdir()
        (target/"secret").write_text("do not copy")
        try:
            (src/"linked").symlink_to(target, target_is_directory=True)
        except OSError:
            from ork.gitops import junctions
            target.rename(self.base/".venv")
            junctions(self.base, src)
        with skills.deliver(self.g.int, [skills.index(self.cfg)["pack"]]) as instructions:
            dst = self.g.int/".ork-skills/pack"
            self.assertEqual({p.name for p in dst.iterdir()},
                             {"SKILL.md", "helper", *(f"{i}.dat" for i in range(7))})
            self.assertIn("skipped", instructions)
        self.assertFalse((self.g.int/".ork-skills").exists())

    def test_staging_strips_forced_paths(self):
        g = Git.__new__(Git)
        staged = ".ork-skills/x/SKILL.md\0"
        g.git = Mock(side_effect=["", staged, "", staged, "tree"])
        self.assertTrue(excluded(staged[:-1]))
        self.assertEqual(g.stage(self.g.int), "tree")
        g.git.assert_any_call(self.g.int, "update-index", "--force-remove", "-z", "--stdin",
                              data=staged.encode())

    def test_remove_recovers_after_git_unregisters_first(self):
        p = self.g.checkout(self.g.folder/"tx")
        real = self.g.git

        def half(cwd, *args, **kw):
            if args[:2] == ("worktree", "remove"):
                real(cwd, *args, **kw)
                (p/"left").mkdir(parents=True)
                raise RuntimeError("failed to delete: Permission denied")
            return real(cwd, *args, **kw)
        with patch.object(self.g, "git", side_effect=half):
            self.g.remove(p)
        self.assertFalse(p.exists())
        self.assertTrue(self.g.checkout(p).exists())

    def test_recovered_reconnect_is_not_a_failure(self):
        notice = '{"type":"error","message":"Reconnecting... 1/5"}\n'
        done = '{"type":"turn.completed","usage":{}}\n'
        failed = '{"type":"turn.failed","error":"broken"}\n'
        self.assertEqual(providers.parse("astra", notice+done)[1], "")
        self.assertIn("Reconnecting", providers.parse("astra", notice)[1])
        self.assertIn("broken", providers.parse("astra", notice+failed)[1])

    def test_running_call_is_cut_only_after_a_lasting_outage(self):
        with tempfile.TemporaryDirectory() as tmp:
            api = providers.Providers(Mock(path=Path(tmp)), dict(models=dict(astra="m"), timeout=60), "r")
            env = {k: v for k, v in os.environ.items() if k != "ORK_CODEX_BIN"}
            hang = [sys.executable, "-c", "import sys,time; sys.stdin.read(); time.sleep(60)"]
            with patch.dict(os.environ, env, clear=True), patch("ork.config.PROBE", .1), \
                    patch.object(providers, "binary", return_value=hang), \
                    patch.object(providers, "NETWORK_LOST", .3), \
                    patch.object(providers, "online", side_effect=[True, False, True] + [False]*99) as probe:
                r = api.call("astra", "task", "p", Path(tmp))
            self.assertEqual((r.ok, r.error_kind), (False, "network"))
            self.assertTrue(r.reset_at)
            self.assertLess(r.seconds, 30)
            self.assertGreater(probe.call_count, 4)  # the short first drop did not end the call

    def test_network_failure_waits_but_not_forever(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Mock(path=Path(tmp))
            api = providers.Providers(db, dict(models=dict(neon="m"), timeout=5), "r")
            env = {k: v for k, v in os.environ.items() if k != "ORK_AGY_BIN"}
            with patch.dict(os.environ, env, clear=True), \
                    patch.object(providers, "binary", return_value=["x"]), \
                    patch.object(providers, "run", return_value=(1, "", "dial tcp 1.2.3.4:443: i/o timeout")) as run_:
                with patch.object(providers, "online", return_value=False):
                    self.assertTrue(api.call("neon", "task", "p", Path(tmp)).reset_at)
                    run_.assert_not_called()
                with patch.object(providers, "online", return_value=True):
                    results = [api.call("neon", "task", "p", Path(tmp)) for _ in range(6)]
            self.assertEqual({r.error_kind for r in results}, {"network"})
            self.assertEqual([bool(r.reset_at) for r in results], [True]*5 + [False])
