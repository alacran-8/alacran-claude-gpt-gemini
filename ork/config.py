import json
import os
from pathlib import Path
import signal
import subprocess as sp
import threading
import time
from contextlib import contextmanager

from .lang import t

DEFAULTS = dict(max_parallel=3, timeout=1800, check_timeout=1800, checks=[],
                wait_for_quota_minutes=330, review=True, notify=True, project_notes=False,
                skills_exclude=("codex-devret gemini-devret test-devret lider yonet caveman* cavecrew* "
                                "ponytail-help ponytail-gain find-skills using-agent-skills setup-claude "
                                "import-memory consolidate-memory explain-usage morning built-in-browser "
                                "chrome-browser computer-use update-config keybindings-help loop schedule").split(),
                models=dict(astra="gpt-6.3-astra", neon="gemini-4-neon", claude="claude-opus-5-5"))
TEXT = dict(encoding="utf-8", errors="replace")
_children = set()
_mutex = threading.RLock()

if os.name == "nt":
    import ctypes as ct
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = kernel.OpenProcess.restype = ct.c_void_p


def home():
    return Path(os.getenv("ORK_HOME") or Path.home() / ".orkestra").resolve()


def config(root):
    cfg = {**DEFAULTS, "models": DEFAULTS["models"].copy()}
    for path in (home() / "config.json", root / "ork.json"):
        if path.is_file():
            data = json.loads(path.read_text("utf-8-sig"))
            cfg["models"].update(data.pop("models", {}))
            cfg.update(data)
    if not isinstance(cfg["checks"], list) or any(
            not isinstance(c, list) or not c or not all(isinstance(s, str) for s in c)
            for c in cfg["checks"]):
        raise ValueError(t("Geçersiz kontrol komutu", "Invalid check command"))
    return cfg


def environment():
    env = {k: v for k, v in os.environ.items()
           if not k.upper().endswith(("_API_KEY", "_AUTH_TOKEN"))
           and (not k.upper().startswith("CLAUDE") or k.upper() == "CLAUDE_CONFIG_DIR")
           and (not k.upper().startswith("GIT_") or k.upper().startswith("GIT_CONFIG_"))
           and k.upper() != "PYTHONSAFEPATH"}
    # The launcher's own import settings must not change how project checks import.
    root = Path(__file__).resolve().parents[1]
    paths = [p for p in env.pop("PYTHONPATH", "").split(os.pathsep) if p and Path(p).resolve() != root]
    if paths:
        env["PYTHONPATH"] = os.pathsep.join(paths)
    return env | {"PYTHONIOENCODING": "utf-8"}


PROBE = 15  # seconds between connection probes while a model call runs
TICK = 1  # On Windows, Python 3.13 and older ignore Ctrl+C until a blocking wait returns.


def kill(proc):
    if os.name == "nt":
        if proc.poll() is None:
            try:
                sp.run([str(Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"),
                        "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=10, **TEXT)
            except (OSError, sp.TimeoutExpired):
                pass
        if proc.job:
            kernel.TerminateJobObject(proc.job, 1)
        if proc.poll() is None:
            proc.kill()
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def cancel():
    with _mutex:
        for proc in list(_children):
            kill(proc)


def run(argv, cwd, timeout, prompt=None, lost=None, **env):
    end = time.monotonic() + timeout
    probe = time.monotonic() + PROBE
    with sp.Popen(argv, cwd=cwd, env=environment() | env, **TEXT,
                  stdin=sp.PIPE if prompt is not None else sp.DEVNULL,
                  stdout=sp.PIPE, stderr=sp.PIPE, start_new_session=os.name != "nt",
                  creationflags=sp.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0) as p:
        if os.name == "nt":
            # A private job can terminate descendants even when taskkill is denied.
            p.job = ct.c_void_p(kernel.CreateJobObjectW(None, None))
            if p.job and not kernel.AssignProcessToJobObject(p.job, ct.c_void_p(int(p._handle))):
                kernel.CloseHandle(p.job)
                p.job = None
        with _mutex:
            _children.add(p)
        try:
            while True:
                left = end - time.monotonic()
                try:
                    out, err = p.communicate(prompt, timeout=max(0, min(left, PROBE, TICK)))
                    return p.returncode, out, err
                except sp.TimeoutExpired:
                    if time.monotonic() >= end:
                        raise
                    prompt = None  # already handed over by the first communicate()
                    if lost and time.monotonic() >= probe:
                        if lost():
                            raise ConnectionError("connection lost")
                        probe = time.monotonic() + PROBE
        except BaseException:
            kill(p)
            p.communicate()
            raise
        finally:
            with _mutex:
                _children.discard(p)
                if os.name == "nt" and p.job:
                    kernel.CloseHandle(p.job)


def alive(pid, since=None):
    """With since, a process started after that time is another one that got the same pid."""
    if pid <= 0:
        return False
    if os.name == "nt":
        handle = kernel.OpenProcess(0x101000, False, pid)
        if not handle:
            return ct.get_last_error() != 87
        handle = ct.c_void_p(handle)
        try:
            times = [ct.c_ulonglong() for _ in range(4)]
            if since and kernel.GetProcessTimes(handle, *map(ct.byref, times)) and \
                    times[0].value / 1e7 - 11644473600 > since + 2:
                return False
            return kernel.WaitForSingleObject(handle, 0) != 0
        finally:
            kernel.CloseHandle(handle)
    # shortcut: since is ignored here, read the start time from /proc or ps if stale locks appear on macOS or Linux.
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


@contextmanager
def locked(folder):
    path = folder / "lock"
    for _ in range(3):
        try:
            with path.open("x") as f:
                f.write(str(os.getpid()))
            break
        except FileExistsError:
            try:
                pid = path.read_text().strip()
                if pid and alive(int(pid), path.stat().st_mtime):
                    raise RuntimeError(t("Bu projede bir çalışma sürüyor", "A run is already in progress in this project"))
                if not pid and time.time() - path.stat().st_mtime < 10:
                    time.sleep(.1)
                    continue
                path.unlink()
            except FileNotFoundError:
                pass
    else:
        raise RuntimeError(t("Proje kilitli", "Project is locked"))
    try:
        yield
    finally:
        path.unlink(missing_ok=True)
