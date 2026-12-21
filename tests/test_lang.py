import ast
import contextlib
import ctypes
import io
import json
import os
import subprocess as sp
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import install
from ork import cli, lang, scene
from ork.engine import Engine
from ork.store import Store
from tests.test_install import FakeWinreg, InstallTestBase
from tests.test_ork import FAKE, OK, plan, task, write
from tests.test_scene import SceneBase, create_legacy_global_db, create_legacy_state_db

ROOT = Path(__file__).resolve().parents[1]
TR_CHARS = set("çğıöşüÇĞİÖŞÜ")


def turkish_chars_in(text: str) -> set[str]:
    return TR_CHARS.intersection(text)


class TestLanguageSelection(unittest.TestCase):
    def _clean_env(self, **extra):
        env = {k: v for k, v in os.environ.items() if k not in ("ORK_LANG", "LC_ALL", "LC_MESSAGES", "LANG")}
        env.update(extra)
        return env

    def test_ork_lang_override_and_invalid_values(self):
        with patch.dict(os.environ, self._clean_env(ORK_LANG="tr", LC_ALL="en_US.UTF-8"), clear=True), \
             patch.object(sys, "platform", "linux"):
            self.assertEqual(lang.lang(), "tr")
        with patch.dict(os.environ, self._clean_env(ORK_LANG="en", LC_ALL="tr_TR.UTF-8"), clear=True), \
             patch.object(sys, "platform", "linux"):
            self.assertEqual(lang.lang(), "en")
        for invalid in ("", "fr", "TR", "EN", "tr_TR", "invalid"):
            with self.subTest(ork_lang=invalid), \
                 patch.dict(os.environ, self._clean_env(ORK_LANG=invalid, LANG="tr_TR.UTF-8"), clear=True), \
                 patch.object(sys, "platform", "linux"):
                self.assertEqual(lang.lang(), "tr")
            with self.subTest(ork_lang=invalid, fallback="en"), \
                 patch.dict(os.environ, self._clean_env(ORK_LANG=invalid), clear=True), \
                 patch.object(sys, "platform", "linux"):
                self.assertEqual(lang.lang(), "en")

    def test_windows_ui_language_detection_and_error_fallback(self):
        for lang_id, expected in ((0x041F, "tr"), (0x081F, "tr"), (0x0409, "en"), (0x0407, "en")):
            fake_windll = SimpleNamespace(kernel32=SimpleNamespace(GetUserDefaultUILanguage=lambda lid=lang_id: lid))
            with self.subTest(lang_id=hex(lang_id)), \
                 patch.dict(os.environ, self._clean_env(), clear=True), \
                 patch.object(sys, "platform", "win32"), \
                 patch.object(ctypes, "windll", fake_windll, create=True):
                self.assertEqual(lang.lang(), expected)

        def broken():
            raise OSError("GetUserDefaultUILanguage failed")

        broken_windll = SimpleNamespace(kernel32=SimpleNamespace(GetUserDefaultUILanguage=broken))
        with patch.dict(os.environ, self._clean_env(), clear=True), \
             patch.object(sys, "platform", "win32"), \
             patch.object(ctypes, "windll", broken_windll, create=True):
            self.assertEqual(lang.lang(), "en")

    def test_posix_locale_precedence_and_fallback(self):
        cases = [
            (dict(LC_ALL="tr_TR.UTF-8"), "tr"),
            (dict(LC_MESSAGES="tr_TR.UTF-8"), "tr"),
            (dict(LANG="tr.UTF-8"), "tr"),
            (dict(LC_ALL="en_US.UTF-8", LANG="tr_TR.UTF-8"), "en"),
            (dict(LC_ALL="C", LC_MESSAGES="tr_TR.UTF-8"), "en"),
            (dict(LC_ALL="", LC_MESSAGES="tr_TR.UTF-8"), "tr"),
            (dict(), "en"),
        ]
        for locale_env, expected in cases:
            with self.subTest(locale_env=locale_env), \
                 patch.dict(os.environ, self._clean_env(**locale_env), clear=True), \
                 patch.object(sys, "platform", "linux"):
                self.assertEqual(lang.lang(), expected)

    def test_t_and_issue_text_evaluate_at_call_time(self):
        with patch.dict(os.environ, self._clean_env(ORK_LANG="tr"), clear=True):
            self.assertEqual(lang.t("merhaba", "hello"), "merhaba")
            self.assertEqual(lang.issue_text(lang.REVIEW_WARNING), lang.REVIEW_WARNING)
            os.environ["ORK_LANG"] = "en"
            self.assertEqual(lang.t("merhaba", "hello"), "hello")
            self.assertNotEqual(lang.issue_text(lang.REVIEW_WARNING), lang.REVIEW_WARNING)
            self.assertFalse(turkish_chars_in(lang.issue_text(lang.REVIEW_WARNING)))
            self.assertEqual(lang.issue_text("custom issue"), "custom issue")


class TestCliAliasesAndParsing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home = self.base / "home"
        self.home.mkdir()
        env = patch.dict(os.environ, {"ORK_LANG": "en", "ORK_HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)

    def test_command_aliases_normalize_to_canonical_turkish(self):
        for alias, canonical in (
            ("status", "durum"),
            ("resume", "devam"),
            ("report", "rapor"),
            ("apply", "uygula"),
            ("undo", "geri-al"),
        ):
            with self.subTest(alias=alias), \
                 patch.object(cli, "Git") as mock_git, \
                 patch.object(cli, "Store"), \
                 patch.object(cli, "locked"), \
                 patch.object(cli, "dispatch", return_value=0) as mock_dispatch:
                mock_git.return_value.root = self.base
                argv = [alias, "0123abcdef45"] if alias in ("apply", "undo") else [alias]
                self.assertEqual(cli.main(argv), 0)
                parsed = mock_dispatch.call_args.args[2]
                self.assertEqual(parsed.request, canonical)

    def test_check_and_live_alias(self):
        with patch.object(cli, "Store") as mock_store, \
             patch.object(cli, "locked"), \
             patch.object(cli, "control", return_value=0) as mock_control:
            mock_store.return_value.path = self.home / ".orkestra"
            self.assertEqual(cli.main(["check", "--live"]), 0)
            mock_control.assert_called_once()
            self.assertIs(mock_control.call_args.args[2], True)

    def test_viewer_open_and_shortcut_aliases(self):
        with patch("ork.scene.run_scene", return_value=0) as mock_scene:
            self.assertEqual(cli.main(["viewer", "--open", "0123abcdef45"]), 0)
            mock_scene.assert_called_once_with(shortcut=False, run_id="0123abcdef45")

        with patch("ork.scene.run_scene", return_value=0) as mock_scene:
            self.assertEqual(cli.main(["viewer", "--shortcut"]), 0)
            mock_scene.assert_called_once_with(shortcut=True, run_id=None)

    def test_type_no_review_and_no_skills_aliases(self):
        for en_type, tr_type in (("code", "kod"), ("test", "test"), ("research", "arastirma"), ("docs", "belge")):
            with self.subTest(type_value=en_type), \
                 patch.object(cli, "Git") as mock_git, \
                 patch.object(cli, "Store"), \
                 patch.object(cli, "locked"), \
                 patch.object(cli, "dispatch", return_value=0) as mock_dispatch:
                mock_git.return_value.root = self.base
                rc = cli.main(["build feature", "--type", en_type, "--no-review", "--no-skills"])
                self.assertEqual(rc, 0)
                parsed = mock_dispatch.call_args.args[2]
                self.assertEqual(parsed.request, "build feature")
                self.assertEqual(parsed.tur, tr_type)
                self.assertTrue(parsed.incelemesiz)
                self.assertTrue(parsed.skillsiz)

    def test_quoted_multi_word_request_never_treated_as_command(self):
        for request in (
            "status check for login",
            "report generation fix",
            "apply new theme",
            "undo button styling",
            "resume parsing flow",
            "viewer layout update",
            "check database migrations",
        ):
            with self.subTest(request=request), \
                 patch.object(cli, "Git") as mock_git, \
                 patch.object(cli, "Store"), \
                 patch.object(cli, "locked"), \
                 patch.object(cli, "dispatch", return_value=0) as mock_dispatch:
                mock_git.return_value.root = self.base
                self.assertEqual(cli.main([request]), 0)
                parsed = mock_dispatch.call_args.args[2]
                self.assertEqual(parsed.request, request)


class TestEnglishCliOutput(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "project"
        self.root.mkdir()
        self.home = self.base / "home"
        self.home.mkdir()
        self.scenario = self.base / "scenario.json"
        self.env = dict(
            os.environ,
            PYTHONPATH=str(ROOT),
            ORK_HOME=str(self.home),
            ORK_LANG="en",
            ORK_CLAUDE_HOME=str(self.base / "claude"),
            ORK_CODEX_BIN=FAKE,
            ORK_AGY_BIN=FAKE,
            ORK_CLAUDE_BIN=FAKE,
            FAKE_SCENARIO=str(self.scenario),
            XDG_CONFIG_HOME=str(self.base),
            OPENAI_API_KEY="forbidden",
            CLAUDE_CODE_ENTRYPOINT="forbidden",
            GIT_CONFIG_GLOBAL=os.devnull,
            PYTHONUTF8="1",
        )
        sp.check_call(
            ["git", "-c", "user.name=test", "-c", "user.email=test@test", "init", "-q"],
            cwd=self.root, env=self.env,
        )
        sp.check_call(
            ["git", "-c", "user.name=test", "-c", "user.email=test@test", "config", "core.autocrlf", "false"],
            cwd=self.root, env=self.env,
        )
        (self.root / "ork.json").write_text(
            json.dumps(dict(wait_for_quota_minutes=0, notify=False, checks=[OK])),
            encoding="utf-8",
        )

    def script(self, **scenario):
        self.scenario.write_text(json.dumps(scenario), encoding="utf-8")

    def call(self, *args, code=0):
        res = sp.run(
            [sys.executable, "-m", "ork", *args],
            cwd=self.root, env=self.env, capture_output=True, encoding="utf-8", timeout=90,
        )
        self.assertEqual(res.returncode, code, res.stdout + res.stderr)
        return res.stdout

    def sql(self, query):
        import sqlite3
        conn = sqlite3.connect(self.root / ".orkestra/state.db")
        try:
            return conn.execute(query).fetchall()
        finally:
            conn.close()

    def assertNoTurkish(self, text: str, allowed: tuple[str, ...] = ()):
        cleaned = text
        for item in allowed:
            cleaned = cleaned.replace(item, "")
        found = turkish_chars_in(cleaned)
        self.assertFalse(found, f"Unexpected Turkish characters {sorted(found)} in:\n{text}")

    def test_english_help_output(self):
        res = sp.run(
            [sys.executable, "-m", "ork", "--help"],
            cwd=self.root, env=self.env, capture_output=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        for token in (
            "Usage",
            "ork status",
            "ork resume [id]",
            "ork report [id]",
            "ork apply <id>",
            "ork undo <id>",
            "ork check [--live]",
            "ork viewer [--open id]",
            "ork viewer --shortcut",
            "--type code|test|research|docs",
            "--no-review",
            "--no-skills",
        ):
            self.assertIn(token, res.stdout)
        self.assertNoTurkish(res.stdout)

    def test_english_report_status_check_and_undo_keep_internal_state(self):
        self.script(
            neon=[{"text": plan(task(1, kind="code", files=["app.py"]))}],
            astra=[write(**{"app.py": "print('ok')\n"})],
        )
        out = self.call("Add greeting")
        self.assertIn("Status: succeeded (", out)
        self.assertIn(", Done)", out)
        self.assertIn("Completed:", out)
        self.assertIn("Models (calls, in/cache/out):", out)
        self.assertIn("Tests: passed", out)
        self.assertIn("Review: skipped, changes do not exceed 15 lines", out)
        self.assertIn("Remaining issues: none", out)
        self.assertIn("Changed files (", out)
        self.assertIn("app.py", out)
        # Task title in plan() is Turkish ("İş 1"), which is allowed as project/task content.
        self.assertNoTurkish(out, allowed=("İş 1",))

        for name in ("AGENTS.md", "GEMINI.md", "CLAUDE.md", "DECISIONS.md", "TASKS.md"):
            self.assertNoTurkish((self.root / name).read_text("utf8"), allowed=("İş 1",))
        self.assertIn("(succeeded)", (self.root / "TASKS.md").read_text("utf8"))

        # Stored DB state must remain canonical Turkish.
        self.assertEqual(self.sql("SELECT status, phase FROM runs"), [("basarili", "done")])
        rid = self.sql("SELECT id FROM runs")[0][0]

        status_out = self.call("status")
        self.assertIn(f"Status: succeeded ({rid}, Done)", status_out)
        self.assertNoTurkish(status_out, allowed=("İş 1",))

        report_out = self.call("report", rid)
        self.assertIn(f"Status: succeeded ({rid}, Done)", report_out)
        self.assertNoTurkish(report_out, allowed=("İş 1",))

        undo_out = self.call("undo", rid)
        self.assertIn(f"Status: succeeded ({rid}, Done) (undone)", undo_out)
        self.assertNoTurkish(undo_out, allowed=("İş 1",))

        check_out = self.call("check", "--live")
        self.assertIn("Session:", check_out)
        self.assertIn("Live check:", check_out)
        self.assertIn("Neon session:", check_out)
        self.assertNoTurkish(check_out)

    def test_english_report_covers_all_statuses_phases_tests_skills_and_deps(self):
        (self.root / ".orkestra").mkdir(exist_ok=True)
        with patch.dict(os.environ, {"ORK_LANG": "en", "ORK_HOME": str(self.home)}):
            g = Mock()
            g.changes.return_value = ["package.json"]
            db = Store(self.root)
            rid = "0123abcdef45"
            db.task(rid, dict(id="1", title="Proje Başlığı", kind="research", status="basarili", skills=["layout"]))
            for status, en_status in (
                ("basarili", "succeeded"),
                ("basarisiz", "failed"),
                ("bekliyor", "waiting"),
                ("cakisma", "conflict"),
            ):
                for phase, en_phase in (
                    ("plan", "Planning"),
                    ("tasks", "Tasks"),
                    ("check", "Check"),
                    ("review", "Review"),
                    ("apply", "Apply"),
                    ("done", "Done"),
                ):
                    for test_token, en_test in (
                        ("çalıştırılmadı", "not run"),
                        ("geçti", "passed"),
                        ("başarısız", "failed"),
                        ("test yok", "no tests"),
                    ):
                        r = dict(
                            id=rid,
                            status=status,
                            phase=phase,
                            tests=test_token,
                            issues=[lang.REVIEW_WARNING],
                            applied=True,
                            undone=False,
                            review_skipped=True,
                        )
                        buf = io.StringIO()
                        with contextlib.redirect_stdout(buf):
                            code = cli.report(g, db, r)
                        self.assertEqual(code, cli.CODES[status])
                        text = buf.getvalue()
                        self.assertIn(f"Status: {en_status} ({rid}, {en_phase})", text)
                        self.assertIn("Skills (1): layout", text)
                        self.assertIn("Report:", text)
                        self.assertIn(f"Tests: {en_test}", text)
                        self.assertIn("Review: skipped, changes do not exceed 15 lines", text)
                        self.assertIn("Independent review was unavailable.", text)
                        self.assertIn("Changed files (1): package.json", text)
                        self.assertIn("Dependencies changed. Install dependencies in the project directory.", text)
                        self.assertNoTurkish(text, allowed=("Proje Başlığı",))

    def test_english_error_outputs_have_no_turkish_letters(self):
        cases = [
            (["--unknown-flag"], 1, "Invalid or missing option."),
            (["apply"], 1, "Run ID required"),
            (["undo"], 1, "Run ID required"),
            (["viewer", "--open", "bad"], 1, "Invalid run ID"),
            (["hello", "world"], 1, "Enclose the request in quotes"),
            (["skill", "nonexistent_xyz_term"], 0, "No matching skills found."),
        ]
        for argv, expected_code, expected_text in cases:
            with self.subTest(argv=argv):
                res = sp.run(
                    [sys.executable, "-m", "ork", *argv],
                    cwd=self.root, env=self.env, capture_output=True, encoding="utf-8", timeout=30,
                )
                self.assertEqual(res.returncode, expected_code, res.stdout + res.stderr)
                combined = res.stdout + "\n" + res.stderr
                self.assertIn(expected_text, combined)
                self.assertNoTurkish(combined)

        empty_stdin = sp.run(
            [sys.executable, "-m", "ork", "--stdin"],
            cwd=self.root, env=self.env, input="", capture_output=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(empty_stdin.returncode, 1)
        self.assertIn("Request required", empty_stdin.stderr)
        self.assertNoTurkish(empty_stdin.stdout + empty_stdin.stderr)


class TestEnglishViewer(SceneBase):
    def setUp(self):
        super().setUp()
        self.env["ORK_LANG"] = "en"

    def test_viewer_html_api_and_errors_in_english(self):
        project = self.base / "en_scene_proj"
        project.mkdir()
        create_legacy_state_db(project, rid="enrun0000001")
        create_legacy_global_db(self.home)

        with patch.dict(os.environ, self.env, clear=True):
            server = self.start_server(cwd=project)

            status, _, body = self.http_request(server, "GET", "/")
            self.assertEqual(status, 200)
            html = body.decode("utf-8")
            self.assertIn('<html lang="en">', html)
            self.assertNotIn('<html lang="tr">', html)

            status, _, runs_data = self.api_json(server, "/api/runs")
            self.assertEqual(status, 200)
            self.assertEqual(runs_data["lang"], "en")
            pid = runs_data["runs"][0]["project_id"]

            status, _, run_data = self.api_json(server, f"/api/run?project={pid}&run=enrun0000001")
            self.assertEqual(status, 200)
            self.assertEqual(run_data["lang"], "en")

            status, _, stats_data = self.api_json(server, "/api/stats")
            self.assertEqual(status, 200)
            self.assertEqual(stats_data["lang"], "en")
            self.assertEqual(stats_data["estimate"]["label"], "estimate")

            # English error responses
            host = f"127.0.0.1:{server.server_port}"
            post_headers = {
                "Host": host,
                "Origin": "http://" + host,
                "X-Ork-Token": server.token,
                "Content-Type": "application/json",
            }
            error_cases = [
                ("GET", "/api/runs", {}, None, 403, "Access denied"),
                ("GET", f"/api/run?project={pid}&run=missing&token={server.token}", {}, None, 404, "Record not found"),
                ("POST", f"/api/runs?token={server.token}", {}, b"{}", 405, "Method not supported"),
                ("POST", "/api/start", post_headers | {"Content-Type": "text/plain"}, b"{}", 415, "JSON required"),
                ("POST", "/api/start", post_headers, b"{invalid", 400, "Invalid JSON"),
                ("POST", "/api/start", post_headers, json.dumps({"project": "unknown", "request": "hi"}).encode(),
                 400, "Project not found"),
            ]
            for method, path, hdrs, payload, expected_status, expected_msg in error_cases:
                with self.subTest(method=method, path=path, expected_status=expected_status):
                    st, _, raw = self.http_request(server, method, path, headers=hdrs, payload=payload)
                    self.assertEqual(st, expected_status)
                    err_text = json.loads(raw.decode("utf-8"))["error"]
                    self.assertEqual(err_text, expected_msg)
                    self.assertFalse(turkish_chars_in(err_text))


class TestEnglishInstaller(InstallTestBase):
    def setUp(self):
        super().setUp()
        env_en = patch.dict(os.environ, {"ORK_LANG": "en"}, clear=False)
        env_en.start()
        self.addCleanup(env_en.stop)

    def test_english_install_aliases_and_uninstall(self):
        self.available_tools = {
            "git": "/fake/bin/git",
            "codex": None,
            "agy": None,
            "claude": None,
        }
        rc, out, err = self.run_main(["--no-tools", "--no-path"])
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(len(self.run_calls), 0)
        self.assertEqual(len(self.fake_reg.writes), 0)
        self.assertTrue(self.claude_md.is_file())
        for expected in (
            "Python and Git are ready.",
            "Updated the CLAUDE.md rule.",
            "Skipped PATH setup.",
            "Missing tools: codex, agy, claude",
            "Then run: ork check",
        ):
            self.assertIn(expected, out)
        self.assertFalse(turkish_chars_in(out + err), out + err)

        reg = FakeWinreg(f"C:\\Tools;{self.repo_bin}", FakeWinreg.REG_EXPAND_SZ)
        with patch.object(install, "winreg", reg):
            rc_un, out_un, err_un = self.run_main(["--uninstall"])
        self.assertEqual(rc_un, 0, out_un + err_un)
        self.assertFalse(self.claude_md.exists())
        self.assertIn("Removed the CLAUDE.md rule.", out_un)
        self.assertIn("Updated the user PATH.", out_un)
        self.assertIn("Kept codex, agy and ~/.orkestra. You can delete the clone directory.", out_un)
        self.assertFalse(turkish_chars_in(out_un + err_un), out_un + err_un)

    def test_english_install_invalid_argument_usage(self):
        rc, out, err = self.run_main(["--invalid"])
        self.assertEqual(rc, 1)
        self.assertIn("Usage: python install.py [--no-tools] [--no-path] or python install.py --uninstall", out)
        self.assertFalse(turkish_chars_in(out + err), out + err)


class TestSourceAstNoRawTurkishPrint(unittest.TestCase):
    @staticmethod
    def _is_t_call(node: ast.AST) -> bool:
        if not isinstance(node, ast.Call):
            return False
        if isinstance(node.func, ast.Name) and node.func.id == "t":
            return True
        if isinstance(node.func, ast.Attribute) and node.func.attr == "t":
            return True
        return False

    def _collect_strings_outside_t(self, node: ast.AST) -> list[str]:
        if self._is_t_call(node):
            return []
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return [node.value]
        found = []
        for child in ast.iter_child_nodes(node):
            found.extend(self._collect_strings_outside_t(child))
        return found

    def test_no_turkish_text_printed_outside_t_in_sources(self):
        files = sorted((ROOT / "ork").glob("*.py")) + [ROOT / "install.py"]
        self.assertTrue(files)
        violations = []
        for path in files:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print":
                    for arg in (*node.args, *(kw.value for kw in node.keywords)):
                        for text in self._collect_strings_outside_t(arg):
                            if turkish_chars_in(text):
                                violations.append(f"{path.name}:{node.lineno}: {text!r}")
                if self._is_t_call(node) and len(node.args) >= 2:
                    for sub in ast.walk(node.args[1]):
                        if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and turkish_chars_in(sub.value):
                            violations.append(f"{path.name}:{node.lineno}: Turkish text in en arg: {sub.value!r}")
        self.assertEqual(violations, [], "Found untranslated Turkish text:\n" + "\n".join(violations))


if __name__ == "__main__":
    unittest.main()
