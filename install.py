"""Orkestra kurulumu ve kaldırma işlemleri."""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

if sys.platform == "win32":
    import winreg
else:
    winreg = None

START = "<!-- ork:start -->"
END = "<!-- ork:end -->"
# Records that the line break before START is ours, so removal restores the exact bytes.
ADDED_BREAK = "<!-- ork:added-break -->"
BIN = Path(__file__).resolve().parent / "bin"
TOOLS = {
    "codex": ("https://chatgpt.com/codex/install", "sh"),
    "agy": ("https://antigravity.google/cli/install", "bash"),
}


def rule(added_break: bool) -> bytes:
    ork = (BIN / "ork").as_posix()
    return f'''{START}{chr(10) + ADDED_BREAK if added_break else ""}
The user's own instructions take precedence over this block.
Decide for yourself, without being asked: use `ork` only for medium or large code
work, meaning you would need more than about 10 tool calls or 100 changed lines.
Do small work yourself, even if it touches several files, adds a small feature or
adds a short test. Starting `ork` costs quota on every run. If unsure, do it
yourself, and give `ork` the rest if the work grows. Never use it for questions,
settings or media generation. You are the architect: decide new architecture and critical
choices and include them in the request. Let `ork` do the rest.
Run in the background in the project folder. Use the absolute path because PATH
may not have refreshed. Do not poll.
`"{ork}" "full request, constraints, done criteria"`
In PowerShell: `& "{ork}.cmd" "full request, constraints, done criteria"`
Afterwards read only the report. Exit codes: 0 success, 1 failure,
3 waiting for quota (`ork devam`), 4 conflict (`ork uygula <id>`).
Never present a failure as success. Undo with `ork geri-al <id>`.
`ork` does not commit, push or publish. Its messages are in Turkish:
tell the user the result in the user's own language.
{END}'''.encode()


def update_rule(remove: bool) -> bool:
    directory = os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"
    path = Path(os.path.realpath(Path(directory) / "CLAUDE.md"))
    try:
        old = path.read_bytes()
        existed = True
    except FileNotFoundError:
        old, existed = b"", False
    # Only whole lines count as markers, so a mention inside a sentence is left alone.
    starts, ends = ([m.span(1) for m in re.finditer(rb"(?m)^(?:\xef\xbb\xbf)?(" + mark.encode() + rb")\r?$", old)]
                    for mark in (START, END))
    if starts or ends:
        if len(starts) != 1 or len(ends) != 1 or ends[0] < starts[0]:
            print("Hata: CLAUDE.md içindeki ork işaretleri bozuk. Dosya değiştirilmedi.")
            return False
        before, after = old[:starts[0][0]], old[ends[0][1]:]
        added_break = ADDED_BREAK.encode() in old[starts[0][1]:ends[0][0]]
        if remove and added_break:
            before = before.removesuffix(b"\n")
        only_ours = not before and not after
    else:
        added_break = not remove and bool(old) and not old.endswith(b"\n")
        before, after = old + (b"\n" if added_break else b""), b""
        only_ours = False
    new = before + (b"" if remove else rule(added_break)) + after
    if new == old:
        print("CLAUDE.md için değişiklik gerekmedi.")
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = path.with_name("CLAUDE.md.ork-yedek")
    if existed and not only_ours:
        try:
            with open(backup, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as file:
                file.write(old)
            shutil.copymode(path, backup)
        except FileExistsError:
            pass
    # Without a backup the file was created by this installer.
    if new or backup.exists():
        temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
        try:
            with temp:
                temp.write(new)
            if existed:
                shutil.copymode(path, temp.name)
            os.replace(temp.name, path)
        finally:
            Path(temp.name).unlink(missing_ok=True)
    else:
        path.unlink()
    print("CLAUDE.md kuralı kaldırıldı." if remove else "CLAUDE.md kuralı güncellendi.")
    return True


def update_path(remove: bool) -> None:
    if sys.platform != "win32":
        if remove:
            print(f"PATH içinden şu dizini elle kaldırın: {BIN}")
        else:
            print(f'Kabuk ayar dosyanıza ekleyin:\nexport PATH="{BIN}:$PATH"')
        return
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                        winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
        try:
            value, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            value, kind = "", winreg.REG_EXPAND_SZ
        if not isinstance(value, str):
            raise ValueError
        target = str(BIN).casefold()
        parts = value.split(";")
        keep = [p for p in parts if p.rstrip("/\\").casefold() != target]
        if remove:
            new = ";".join(keep)
        elif len(parts) == len(keep):
            new = value + (";" if value and not value.endswith(";") else "") + str(BIN)
        else:
            new = value
        if new == value:
            print("Kullanıcı PATH değeri için değişiklik gerekmedi.")
            return
        winreg.SetValueEx(key, "Path", 0, kind, new)
    # HWND_BROADCAST, WM_SETTINGCHANGE, SMTO_ABORTIFHUNG
    if not ctypes.windll.user32.SendMessageTimeoutW(
            0xFFFF, 0x001A, 0, "Environment", 2, 5000, None):
        print("Uyarı: PATH değişikliği açık uygulamalara bildirilemedi.")
    print("Kullanıcı PATH değeri güncellendi.")


def install_tools(install: bool) -> None:
    missing = []
    for name in (*TOOLS, "claude"):
        if shutil.which(name):
            print(f"{name} bulundu.")
            continue
        if install and name in TOOLS:
            url, shell = TOOLS[name]
            if sys.platform == "win32":
                cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                       "-Command", f"irm {url}.ps1 | iex"]
            else:
                cmd = ["sh", "-c", f'script=$(curl -fsSL {url}.sh) && printf "%s\\n" "$script" | {shell}']
            try:
                result = subprocess.run(cmd, stdin=subprocess.DEVNULL, timeout=600,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        env=os.environ | {"CODEX_NON_INTERACTIVE": "1"})
                if result.returncode == 0:
                    print(f"{name} kurulum komutu tamamlandı.")
                    continue
                print(f"{name} kurulamadı (çıkış kodu {result.returncode}).")
            except subprocess.TimeoutExpired:
                print(f"{name} kurulumu zaman aşımına uğradı.")
            except OSError:
                print(f"{name} kurulum komutu çalıştırılamadı.")
        missing.append(name)
    print("Eksik araçlar: " + (", ".join(missing) or "yok"))


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = set(sys.argv[1:] if argv is None else argv)
    if args - {"--aracsiz", "--pathsiz", "--kaldir"}:
        print("Kullanım: python install.py [--aracsiz] [--pathsiz] veya python install.py --kaldir")
        return 1
    remove = "--kaldir" in args
    if not remove:
        if sys.version_info < (3, 11):
            print("Hata: Python 3.11 veya üzeri gerekiyor.")
            return 1
        if not shutil.which("git"):
            print("Hata: git bulunamadı. Git'i kurup PATH değerine ekleyin.")
            return 1
        if any(c in str(BIN) for c in '"$`;'):
            print(f"Hata: Klasör yolunda özel karakter var, başka yere klonlayın: {BIN}")
            return 1
        print("Python ve Git hazır.")
    try:
        if not update_rule(remove):
            return 1
        if remove or "--pathsiz" not in args:
            update_path(remove)
        else:
            print("PATH adımı atlandı.")
    except (OSError, ValueError, RuntimeError, AttributeError):
        print("Hata: CLAUDE.md veya PATH güncellenemedi. Yolu ve izinleri denetleyin.")
        return 1
    if remove:
        print("codex, agy ve ~/.orkestra korundu. Klon klasörünü silebilirsiniz.")
    else:
        install_tools("--aracsiz" not in args)
        print("Yeni bir terminalde oturum açın: codex login, agy, claude")
        print("Ardından çalıştırın: ork kontrol")
    return 0


if __name__ == "__main__":
    sys.exit(main())
