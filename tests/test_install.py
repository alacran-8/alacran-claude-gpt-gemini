"""Unit tests for the root install.py bootstrap script.

All tests run in strict isolation using temporary CLAUDE_CONFIG_DIR / home
directories and mocked Windows registry, ctypes broadcast, shutil.which, and
subprocess.run so the host machine is never modified.
"""

from __future__ import annotations

import contextlib
import ctypes
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import namedtuple
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import install

_FakeVersionInfo = namedtuple("version_info", "major minor micro releaselevel serial")


class FakeRegKey:
    """Minimal context-manager handle returned by FakeWinreg.OpenKey."""

    def __init__(self, reg: FakeWinreg, sub_key: str) -> None:
        self.reg = reg
        self.sub_key = sub_key.lower()
        self.closed = False

    def __enter__(self) -> FakeRegKey:
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        self.closed = True
        return False

    def Close(self) -> None:
        self.closed = True


class FakeWinreg:
    """In-memory stand-in for Windows winreg covering HKCU\\Environment."""

    HKEY_CURRENT_USER = 0x80000001
    KEY_READ = 0x20019
    KEY_WRITE = 0x20006
    KEY_SET_VALUE = 0x0002
    KEY_QUERY_VALUE = 0x0001
    KEY_ALL_ACCESS = 0xF003F
    REG_SZ = 1
    REG_EXPAND_SZ = 2

    def __init__(self, initial_path: str | None = None, reg_type: int = REG_EXPAND_SZ) -> None:
        self.values: dict[str, tuple[str, str, int]] = {}
        self.writes: list[tuple[str, int, str]] = []
        if initial_path is not None:
            self.values["path"] = ("Path", initial_path, reg_type)

    def OpenKey(self, key, sub_key: str, reserved: int = 0, access: int = 0) -> FakeRegKey:
        if key != self.HKEY_CURRENT_USER or sub_key.lower() != "environment":
            raise FileNotFoundError(sub_key)
        return FakeRegKey(self, sub_key)

    def CreateKey(self, key, sub_key: str) -> FakeRegKey:
        return self.OpenKey(key, sub_key)

    def CreateKeyEx(self, key, sub_key: str, reserved: int = 0, access: int = 0) -> FakeRegKey:
        return self.OpenKey(key, sub_key, reserved, access)

    def QueryValueEx(self, key: FakeRegKey, value_name: str) -> tuple[str, int]:
        entry = self.values.get(value_name.lower())
        if entry is None:
            raise FileNotFoundError(2, "The system cannot find the file specified", value_name)
        _, value, reg_type = entry
        return value, reg_type

    def SetValueEx(self, key: FakeRegKey, value_name: str, reserved: int, reg_type: int, value: str) -> None:
        self.values[value_name.lower()] = (value_name, value, reg_type)
        self.writes.append((value_name, reg_type, value))

    def DeleteValue(self, key: FakeRegKey, value_name: str) -> None:
        if value_name.lower() not in self.values:
            raise FileNotFoundError(2, "The system cannot find the file specified", value_name)
        del self.values[value_name.lower()]

    def CloseKey(self, key: FakeRegKey) -> None:
        key.Close()

    def get_path(self) -> tuple[str | None, int | None]:
        entry = self.values.get("path")
        if entry is None:
            return None, None
        return entry[1], entry[2]


class FakeUser32:
    """Records WM_SETTINGCHANGE broadcasts without touching the OS."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def SendMessageTimeoutW(self, *args) -> int:
        self.calls.append(args)
        return 1


class FakeWindll:
    """Fake ctypes.windll exposing user32."""

    def __init__(self) -> None:
        self.user32 = FakeUser32()


def _extract_c_str(arg) -> str | None:
    if isinstance(arg, str):
        return arg
    val = getattr(arg, "value", None)
    if isinstance(val, str):
        return val
    return None


def _norm_path_entry(entry: str) -> str:
    return entry.strip().rstrip("\\/").lower()


def _split_path(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [part for part in raw.split(";") if part]


def _load_install_copy(repo_dir: Path):
    """Copy install.py into a simulated repo directory and import it cleanly."""
    src = ROOT / "install.py"
    dst = repo_dir / "install.py"
    shutil.copy2(src, dst)
    bin_dir = repo_dir / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    (bin_dir / "ork").write_text("#!/bin/sh\n", encoding="utf-8")
    (bin_dir / "ork.cmd").write_text("@echo off\r\n", encoding="utf-8")
    mod_name = f"install_sim_{abs(hash(str(dst)))}"
    spec = importlib.util.spec_from_file_location(mod_name, dst)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class InstallTestBase(unittest.TestCase):
    """Base test case providing full environment, registry, and subprocess isolation."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.fake_home = self.base / "home"
        self.fake_home.mkdir()
        self.config_dir = self.base / "claude_config"
        self.claude_md = self.config_dir / "CLAUDE.md"
        self.backup_md = self.config_dir / "CLAUDE.md.ork-yedek"
        self.repo_bin = ROOT / "bin"

        self.fake_reg = FakeWinreg()
        self.fake_windll = FakeWindll()
        self.available_tools: dict[str, str | None] = {
            "git": "/fake/bin/git",
            "codex": "/fake/bin/codex",
            "agy": "/fake/bin/agy",
            "claude": "/fake/bin/claude",
        }
        self.run_calls: list[tuple[tuple, dict]] = []
        self.run_side_effect = None

        env_patch = patch.dict(
            os.environ,
            {
                "CLAUDE_CONFIG_DIR": str(self.config_dir),
                "HOME": str(self.fake_home),
                "USERPROFILE": str(self.fake_home),
                "ORK_LANG": "tr",
            },
            clear=False,
        )
        env_patch.start()
        self.addCleanup(env_patch.stop)

        home_patch = patch.object(Path, "home", return_value=self.fake_home)
        home_patch.start()
        self.addCleanup(home_patch.stop)

        which_patch = patch("shutil.which", side_effect=self._fake_which)
        which_patch.start()
        self.addCleanup(which_patch.stop)

        run_patch = patch("subprocess.run", side_effect=self._fake_run)
        run_patch.start()
        self.addCleanup(run_patch.stop)

        windll_patch = patch.object(ctypes, "windll", self.fake_windll, create=True)
        windll_patch.start()
        self.addCleanup(windll_patch.stop)

        winreg_patch = patch.object(install, "winreg", self.fake_reg)
        winreg_patch.start()
        self.addCleanup(winreg_patch.stop)

    def _fake_which(self, name: str, *args, **kwargs) -> str | None:
        return self.available_tools.get(name)

    def _fake_run(self, *args, **kwargs):
        self.run_calls.append((args, kwargs))
        if self.run_side_effect is not None:
            return self.run_side_effect(*args, **kwargs)
        cmd = args[0] if args else kwargs.get("args", [])
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    def run_main(self, argv: list[str], module=None, platform: str = "win32") -> tuple[int, str, str]:
        target_mod = module or install
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
             patch.object(sys, "platform", platform):
            rc = target_mod.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def assert_wm_settingchange_broadcast(self, min_calls: int = 1) -> None:
        calls = self.fake_windll.user32.calls
        self.assertGreaterEqual(len(calls), min_calls, "Expected WM_SETTINGCHANGE broadcast")
        matched = False
        for call in calls:
            if len(call) >= 4 and call[0] == 0xFFFF and call[1] == 0x001A:
                if _extract_c_str(call[3]) == "Environment":
                    matched = True
                    break
        self.assertTrue(matched, f"No valid WM_SETTINGCHANGE 'Environment' call found in {calls}")

    def assert_no_setx_called(self) -> None:
        for args, kwargs in self.run_calls:
            cmd = args[0] if args else kwargs.get("args", "")
            joined = " ".join(str(x) for x in cmd) if isinstance(cmd, (list, tuple)) else str(cmd)
            self.assertNotIn("setx", joined.lower(), f"setx must never be invoked: {joined}")


class TestInstallScenarios(InstallTestBase):
    """Covers all 10 required scenarios from the install.py contract."""

    # 1. Fresh install
    def test_fresh_install_creates_rule_updates_path_and_prints_summary(self) -> None:
        rc, out, err = self.run_main([])
        self.assertEqual(rc, 0, f"stdout={out}\nstderr={err}")
        self.assertTrue(self.claude_md.is_file())

        text = self.claude_md.read_text(encoding="utf-8")
        self.assertIn(install.START, text)
        self.assertIn(install.END, text)
        start_idx = text.index(install.START)
        end_idx = text.index(install.END)
        self.assertLess(start_idx, end_idx)

        block = text[start_idx + len(install.START):end_idx]
        expected_ork = (ROOT / "bin" / "ork").as_posix()
        self.assertIn(expected_ork, block)
        self.assertIn("ork.cmd", block)
        for token in (
            "ork resume",
            "ork apply <id>",
            "ork undo <id>",
            "Its messages are in Turkish or English; tell the user the result in the user's own language.",
        ):
            self.assertIn(token, block)

        # Windows PATH created as REG_EXPAND_SZ with <repo>/bin and broadcast sent.
        path_val, reg_type = self.fake_reg.get_path()
        self.assertEqual(reg_type, FakeWinreg.REG_EXPAND_SZ)
        entries = [_norm_path_entry(p) for p in _split_path(path_val)]
        self.assertIn(_norm_path_entry(str(self.repo_bin)), entries)
        self.assert_wm_settingchange_broadcast()
        self.assert_no_setx_called()

        # Turkish summary contains required next-step hints.
        combined = out + "\n" + err
        for token in ("codex login", "agy", "claude", "ork kontrol"):
            self.assertIn(token, combined)

    # 2. Idempotent second run
    def test_idempotent_second_run_preserves_backup_and_avoids_duplicates(self) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        original = b"# Existing User Rules\nStay intact.\n"
        self.claude_md.write_bytes(original)

        rc1, out1, err1 = self.run_main(["--aracsiz"])
        self.assertEqual(rc1, 0, f"stdout={out1}\nstderr={err1}")
        self.assertTrue(self.backup_md.is_file())
        self.assertEqual(self.backup_md.read_bytes(), original)

        first_text = self.claude_md.read_text(encoding="utf-8")
        self.assertEqual(first_text.count(install.START), 1)
        self.assertEqual(first_text.count(install.END), 1)

        rc2, out2, err2 = self.run_main(["--aracsiz"])
        self.assertEqual(rc2, 0, f"stdout={out2}\nstderr={err2}")

        second_text = self.claude_md.read_text(encoding="utf-8")
        self.assertEqual(second_text.count(install.START), 1)
        self.assertEqual(second_text.count(install.END), 1)
        self.assertIn("# Existing User Rules", second_text)

        # Backup must still hold the original pre-install bytes.
        self.assertEqual(self.backup_md.read_bytes(), original)

        # PATH entry must not be duplicated.
        path_val, _ = self.fake_reg.get_path()
        entries = [_norm_path_entry(p) for p in _split_path(path_val)]
        self.assertEqual(entries.count(_norm_path_entry(str(self.repo_bin))), 1)

    # 3. Existing CLAUDE.md with UTF-8 BOM and CRLF
    def test_bom_and_crlf_preserved_and_backup_is_byte_identical(self) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        prefix = b"\xef\xbb\xbf# Header\r\nTurkish chars: \xc3\xa7\xc4\x9f\xc4\xb1\xc3\xb6\xc5\x9f\xc3\xbc\r\n"
        suffix = b"\r\n# Footer\r\nKeep CRLF.\r\n"
        existing = prefix + b"<!-- ork:start -->\r\nold rule content\r\n<!-- ork:end -->" + suffix
        self.claude_md.write_bytes(existing)

        rc, out, err = self.run_main(["--aracsiz", "--pathsiz"])
        self.assertEqual(rc, 0, f"stdout={out}\nstderr={err}")

        # Backup created with exact original bytes before modification.
        self.assertTrue(self.backup_md.is_file())
        self.assertEqual(self.backup_md.read_bytes(), existing)

        updated = self.claude_md.read_bytes()
        start_b = install.START.encode("utf-8")
        end_b = install.END.encode("utf-8")
        self.assertIn(start_b, updated)
        self.assertIn(end_b, updated)

        before = updated[:updated.index(start_b)]
        after = updated[updated.index(end_b) + len(end_b):]
        self.assertEqual(before, prefix)
        self.assertEqual(after, suffix)

        # Also verify appending to an existing BOM+CRLF file without prior markers.
        self.backup_md.unlink()
        plain = b"\xef\xbb\xbf# Plain CRLF\r\nKeep exact bytes.\r\n"
        self.claude_md.write_bytes(plain)
        rc2, out2, err2 = self.run_main(["--aracsiz", "--pathsiz"])
        self.assertEqual(rc2, 0, f"stdout={out2}\nstderr={err2}")
        self.assertEqual(self.backup_md.read_bytes(), plain)
        appended = self.claude_md.read_bytes()
        self.assertTrue(appended.startswith(plain))
        self.assertIn(start_b, appended)
        self.assertIn(end_b, appended)

    # 4a. Install then uninstall restores existing BOM/CRLF file and PATH
    def test_install_then_uninstall_restores_existing_file_and_path(self) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        original = b"\xef\xbb\xbf# Personal Rules\r\nLine two.\r\n"
        self.claude_md.write_bytes(original)

        # Pre-populate PATH with other entries and REG_SZ type.
        self.fake_reg = FakeWinreg(r"C:\Windows\System32;C:\Tools", FakeWinreg.REG_SZ)
        orkestra_state = self.fake_home / ".orkestra" / "state.db"
        orkestra_state.parent.mkdir(parents=True, exist_ok=True)
        orkestra_state.write_bytes(b"orkestra-data")

        with patch.object(install, "winreg", self.fake_reg):
            rc_in, out_in, err_in = self.run_main(["--aracsiz"])
            self.assertEqual(rc_in, 0, f"stdout={out_in}\nstderr={err_in}")
            self.assertIn(install.START, self.claude_md.read_text(encoding="utf-8"))

            self.fake_windll.user32.calls.clear()
            rc_out, out_out, err_out = self.run_main(["--kaldir"])
            self.assertEqual(rc_out, 0, f"stdout={out_out}\nstderr={err_out}")

        # Existing CLAUDE.md restored byte-identically (including BOM and CRLF).
        self.assertEqual(self.claude_md.read_bytes(), original)

        # PATH entry removed while preserving other entries and value type.
        path_val, reg_type = self.fake_reg.get_path()
        self.assertEqual(reg_type, FakeWinreg.REG_SZ)
        entries = _split_path(path_val)
        self.assertEqual(entries, [r"C:\Windows\System32", r"C:\Tools"])
        self.assert_wm_settingchange_broadcast()

        # ~/.orkestra untouched.
        self.assertTrue(orkestra_state.is_file())
        self.assertEqual(orkestra_state.read_bytes(), b"orkestra-data")

        # Output mentions clone folder can be deleted.
        combined = (out_out + "\n" + err_out).lower()
        self.assertTrue(
            any(hint in combined for hint in ("sil", "klasör", "klon", "dizin", str(ROOT).lower())),
            f"Expected uninstall message to mention deleting clone folder, got: {combined}",
        )

    # 4b. Uninstall deletes freshly created CLAUDE.md when no other content exists
    def test_uninstall_deletes_freshly_created_claude_md(self) -> None:
        rc_in, out_in, err_in = self.run_main(["--aracsiz", "--pathsiz"])
        self.assertEqual(rc_in, 0, f"stdout={out_in}\nstderr={err_in}")
        self.assertTrue(self.claude_md.is_file())

        rc_out, out_out, err_out = self.run_main(["--kaldir", "--pathsiz"])
        self.assertEqual(rc_out, 0, f"stdout={out_out}\nstderr={err_out}")
        self.assertFalse(self.claude_md.exists())

    # 5. Broken markers
    def test_broken_markers_make_no_changes_and_return_one(self) -> None:
        cases = [
            ("duplicate", (install.START + "\n" + install.END + "\n").encode() * 2),
            ("only_start", b"# Title\n<!-- ork:start -->\nunterminated\n"),
            ("only_end", b"# Title\nunmatched\n<!-- ork:end -->\n"),
            ("end_before_start", b"# Title\n<!-- ork:end -->\nmiddle\n<!-- ork:start -->\n"),
        ]
        for name, content in cases:
            for argv in (["--aracsiz", "--pathsiz"], ["--kaldir", "--pathsiz"]):
                with self.subTest(case=name, argv=argv):
                    self.available_tools["codex"] = None
                    if self.backup_md.exists():
                        self.backup_md.unlink()
                    self.config_dir.mkdir(parents=True, exist_ok=True)
                    self.claude_md.write_bytes(content)

                    rc, _, _ = self.run_main(argv)
                    self.assertEqual(rc, 1)
                    self.assertEqual(self.claude_md.read_bytes(), content)
                    self.assertFalse(self.backup_md.exists())
                    self.assertEqual(self.run_calls, [])

    # 6. Windows PATH handling: types, dedup (case/trailing slash), no setx
    def test_windows_path_preserves_reg_types_and_deduplicates(self) -> None:
        for reg_type in (FakeWinreg.REG_EXPAND_SZ, FakeWinreg.REG_SZ):
            with self.subTest(reg_type=reg_type):
                reg = FakeWinreg(r"%SystemRoot%\system32;C:\Existing", reg_type)
                with patch.object(install, "winreg", reg):
                    rc, out, err = self.run_main(["--aracsiz"])
                self.assertEqual(rc, 0, f"stdout={out}\nstderr={err}")
                path_val, actual_type = reg.get_path()
                self.assertEqual(actual_type, reg_type)
                entries = _split_path(path_val)
                self.assertEqual(entries[:2], [r"%SystemRoot%\system32", r"C:\Existing"])
                self.assertEqual(_norm_path_entry(entries[2]), _norm_path_entry(str(self.repo_bin)))

        # Skip append when already present with different casing or trailing slash/backslash.
        bin_str = str(self.repo_bin)
        variants = [
            bin_str.upper(),
            bin_str.lower() + "\\",
            bin_str + "/",
        ]
        for variant in variants:
            with self.subTest(variant=variant):
                initial = f"C:\\Tools;{variant}"
                reg = FakeWinreg(initial, FakeWinreg.REG_EXPAND_SZ)
                with patch.object(install, "winreg", reg):
                    rc, out, err = self.run_main(["--aracsiz"])
                self.assertEqual(rc, 0, f"stdout={out}\nstderr={err}")
                path_val, _ = reg.get_path()
                self.assertEqual(path_val, initial)
                self.assertEqual(len(reg.writes), 0)

        self.assert_no_setx_called()

    # 7a. Tool installation: missing codex/agy, never installs claude
    def test_missing_tools_installed_with_devnull_and_timeout_never_claude(self) -> None:
        self.available_tools = {
            "git": "/fake/bin/git",
            "codex": None,
            "agy": None,
            "claude": None,
        }
        rc, out, err = self.run_main(["--pathsiz"], platform=sys.platform)
        self.assertEqual(rc, 0, f"stdout={out}\nstderr={err}")
        self.assertEqual(len(self.run_calls), 2, f"Expected 2 tool installs, got {self.run_calls}")

        for args, kwargs in self.run_calls:
            self.assertEqual(kwargs.get("stdin"), subprocess.DEVNULL)
            self.assertEqual(kwargs.get("timeout"), 600)
            self.assertEqual(kwargs["env"]["CODEX_NON_INTERACTIVE"], "1")
            cmd = args[0] if args else kwargs.get("args")
            cmd_list = cmd if isinstance(cmd, (list, tuple)) else [str(cmd)]
            joined = " ".join(str(x) for x in cmd_list)
            self.assertNotIn("claude", joined.lower())
            if os.name == "nt":
                self.assertIn("powershell", str(cmd_list[0]).lower())
                self.assertIn("-NoProfile", cmd_list)
                self.assertIn("-ExecutionPolicy", cmd_list)
                self.assertIn("Bypass", cmd_list)
                self.assertIn("irm ", joined.lower())
                self.assertIn("| iex", joined.lower())
            else:
                self.assertEqual(cmd_list[0], "sh")
                self.assertIn("-c", cmd_list)
                self.assertIn("curl -fsSL", joined)

        self.assert_no_setx_called()

    # 7b. Tool install failures are non-fatal when PATH and rule succeed
    def test_tool_install_failures_report_and_continue_returning_zero(self) -> None:
        failure_modes = [
            ("nonzero", "kurulamadı", lambda *a, **kw: subprocess.CompletedProcess(a[0], 1, stdout="", stderr="boom")),
            ("timeout", "kurulumu zaman aşımına uğradı", lambda *a, **kw: (_ for _ in ()).throw(subprocess.TimeoutExpired(a[0], 600))),
            ("oserror", "kurulum komutu çalıştırılamadı", lambda *a, **kw: (_ for _ in ()).throw(OSError("spawn failed"))),
        ]
        for label, message, side_effect in failure_modes:
            with self.subTest(mode=label):
                self.available_tools = {
                    "git": "/fake/bin/git",
                    "codex": None,
                    "agy": None,
                    "claude": "/fake/bin/claude",
                }
                self.run_calls.clear()
                self.run_side_effect = side_effect
                reg = FakeWinreg()
                if self.claude_md.exists():
                    self.claude_md.unlink()

                with patch.object(install, "winreg", reg):
                    rc, out, err = self.run_main([])

                self.assertEqual(rc, 0, f"stdout={out}\nstderr={err}")
                self.assertTrue(self.claude_md.is_file())
                path_val, _ = reg.get_path()
                self.assertIn(_norm_path_entry(str(self.repo_bin)), [_norm_path_entry(p) for p in _split_path(path_val)])
                self.assertEqual(len(self.run_calls), 2)
                for tool in ("codex", "agy"):
                    self.assertIn(f"{tool} {message}", out)
                self.assertIn("Eksik araçlar: codex, agy\n", out)

    # 7c & 7d. --aracsiz skips tools, --pathsiz skips PATH
    def test_flags_aracsiz_and_pathsiz_skip_respective_steps(self) -> None:
        self.available_tools = {
            "git": "/fake/bin/git",
            "codex": None,
            "agy": None,
            "claude": None,
        }
        rc, out, err = self.run_main(["--aracsiz", "--pathsiz"])
        self.assertEqual(rc, 0, f"stdout={out}\nstderr={err}")
        self.assertEqual(len(self.run_calls), 0)
        self.assertIn("Eksik araçlar: codex, agy, claude\n", out)
        self.assertEqual(len(self.fake_reg.writes), 0)
        self.assertEqual(len(self.fake_windll.user32.calls), 0)
        self.assertTrue(self.claude_md.is_file())

    # 8. Preconditions: Python < 3.11 or missing git
    def test_preconditions_old_python_and_missing_git_return_one(self) -> None:
        with patch.object(sys, "version_info", _FakeVersionInfo(3, 10, 9, "final", 0)):
            rc, out, err = self.run_main(["--aracsiz", "--pathsiz"])
        self.assertEqual(rc, 1)
        self.assertTrue((out + err).strip())
        self.assertFalse(self.claude_md.exists())

        self.available_tools["git"] = None
        rc, out, err = self.run_main(["--aracsiz", "--pathsiz"])
        self.assertEqual(rc, 1)
        self.assertIn("git", (out + err).lower())
        self.assertFalse(self.claude_md.exists())

    # 9. Paths with spaces and non-ASCII characters
    def test_paths_with_spaces_and_non_ascii_install_and_uninstall(self) -> None:
        unicode_root = self.base / "Çalışma Alanı" / "orkestra repo"
        unicode_cfg = self.base / "Çalışma Alanı" / "claude ayar"
        unicode_root.mkdir(parents=True, exist_ok=True)
        unicode_cfg.mkdir(parents=True, exist_ok=True)

        claude_md = unicode_cfg / "CLAUDE.md"
        backup_md = unicode_cfg / "CLAUDE.md.ork-yedek"
        original = "# Türkçe Kurallar — ığüşöç\r\n".encode("utf-8")
        claude_md.write_bytes(original)

        sim_mod = _load_install_copy(unicode_root)
        reg = FakeWinreg()
        with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(unicode_cfg)}, clear=False), \
             patch.object(sim_mod, "winreg", reg):
            rc_in, out_in, err_in = self.run_main(["--aracsiz"], module=sim_mod)
            self.assertEqual(rc_in, 0, f"stdout={out_in}\nstderr={err_in}")

            text = claude_md.read_text(encoding="utf-8")
            self.assertIn((unicode_root / "bin" / "ork").as_posix(), text)
            self.assertEqual(backup_md.read_bytes(), original)

            path_val, _ = reg.get_path()
            entries = [_norm_path_entry(p) for p in _split_path(path_val)]
            self.assertIn(_norm_path_entry(str(unicode_root / "bin")), entries)

            # No temporary files left behind in config directory.
            remaining_names = {p.name for p in unicode_cfg.iterdir()}
            self.assertEqual(remaining_names, {"CLAUDE.md", "CLAUDE.md.ork-yedek"})

            rc_out, out_out, err_out = self.run_main(["--kaldir"], module=sim_mod)
            self.assertEqual(rc_out, 0, f"stdout={out_out}\nstderr={err_out}")

        self.assertEqual(claude_md.read_bytes(), original)
        path_val, _ = reg.get_path()
        entries = [_norm_path_entry(p) for p in _split_path(path_val)]
        self.assertNotIn(_norm_path_entry(str(unicode_root / "bin")), entries)

    def test_round_trip_is_exact_for_awkward_files(self) -> None:
        self.config_dir.mkdir(parents=True)
        mention = f"Use {install.START} and {install.END} here.\nkeep\n".encode()
        for original in (b"", b"# No final newline", b"\xef\xbb\xbfx", b"a\r\nb", mention):
            with self.subTest(original=original):
                self.claude_md.write_bytes(original)
                for _ in range(2):
                    self.assertEqual(self.run_main(["--aracsiz", "--pathsiz"])[0], 0)
                installed = self.claude_md.read_bytes()
                self.assertTrue(installed.startswith(original))
                self.assertIn(install.START, installed.decode("utf-8-sig").splitlines())
                self.assertEqual(self.run_main(["--kaldir"])[0], 0)
                self.assertEqual(self.claude_md.read_bytes(), original)

    def test_windows_1252_output_does_not_crash(self) -> None:
        raw = io.BytesIO()
        out = io.TextIOWrapper(raw, encoding="cp1252")
        with contextlib.redirect_stdout(out):
            self.assertEqual(install.main(["--aracsiz", "--pathsiz"]), 0)
        out.flush()
        self.assertIn("Eksik araçlar: yok", raw.getvalue().decode("utf-8"))

    def test_shell_characters_in_path_are_refused(self) -> None:
        for bad in ("$(touch x)", "`id`", 'a"b', "a;b"):
            with self.subTest(bad=bad), patch.object(install, "BIN", Path(bad) / "bin"):
                self.assertEqual(self.run_main(["--aracsiz", "--pathsiz"])[0], 1)
                self.assertFalse(self.claude_md.exists())

    # 10. Symlinked CLAUDE.md
    def test_symlinked_claude_md_writes_atomically_to_target_and_preserves_link(self) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        real_dir = self.base / "real_target_dir"
        real_dir.mkdir()
        real_target = real_dir / "real_claude.md"
        original = b"# Real Target File\n"
        real_target.write_bytes(original)

        try:
            os.symlink(real_target, self.claude_md)
            symlink_created = True
        except OSError:
            symlink_created = False

        if symlink_created:
            rc_in, out_in, err_in = self.run_main(["--aracsiz", "--pathsiz"])
            self.assertEqual(rc_in, 0, f"stdout={out_in}\nstderr={err_in}")
            self.assertTrue(self.claude_md.is_symlink(), "Symlink must be preserved")
            self.assertIn(install.START, real_target.read_text(encoding="utf-8"))
            self.assertEqual((real_dir / "CLAUDE.md.ork-yedek").read_bytes(), original)

            rc_out, out_out, err_out = self.run_main(["--kaldir", "--pathsiz"])
            self.assertEqual(rc_out, 0, f"stdout={out_out}\nstderr={err_out}")
            self.assertTrue(self.claude_md.is_symlink(), "Symlink must be preserved after uninstall")
            self.assertEqual(real_target.read_bytes(), original)
        else:
            # Windows without symlink privilege: mock symlink resolution to verify
            # atomic replacement and backup happen in the resolved target directory.
            orig_realpath = os.path.realpath
            orig_islink = os.path.islink
            orig_path_is_symlink = Path.is_symlink
            orig_replace = os.replace
            replace_calls: list[tuple[str, str]] = []

            def fake_realpath(p):
                if Path(p) == self.claude_md:
                    return str(real_target)
                return orig_realpath(p)

            def fake_islink(p):
                if Path(p) == self.claude_md:
                    return True
                return orig_islink(p)

            def fake_path_is_symlink(p):
                if p == self.claude_md:
                    return True
                return orig_path_is_symlink(p)

            def spy_replace(src, dst):
                replace_calls.append((str(src), str(dst)))
                return orig_replace(src, dst)

            with patch("os.path.realpath", side_effect=fake_realpath), \
                 patch("os.path.islink", side_effect=fake_islink), \
                 patch.object(Path, "is_symlink", fake_path_is_symlink), \
                 patch("os.replace", side_effect=spy_replace):
                rc_in, out_in, err_in = self.run_main(["--aracsiz", "--pathsiz"])
                self.assertEqual(rc_in, 0, f"stdout={out_in}\nstderr={err_in}")

            self.assertIn(install.START, real_target.read_text(encoding="utf-8"))
            self.assertEqual((real_dir / "CLAUDE.md.ork-yedek").read_bytes(), original)
            self.assertTrue(
                any(Path(src).parent == real_dir and Path(dst) == real_target for src, dst in replace_calls),
                f"Expected atomic os.replace in target dir, got {replace_calls}",
            )


if __name__ == "__main__":
    unittest.main()
