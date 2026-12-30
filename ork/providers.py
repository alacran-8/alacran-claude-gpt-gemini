import json
import os
import re
import shutil
import socket
import subprocess as sp
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from urllib.request import getproxies

from .lang import t
from .config import home, run

BINS = {"astra": "codex", "neon": "agy", "claude": "claude"}
QUOTA = r"usage limit|hit your limit|limit reached|quota|resource_exhausted|rate limit|\b429\b|credits"
AUTH = r"authenticat|unauthori[sz]ed|not logged|log ?in|sign ?in|invalid.*token|\b40[13]\b"

NETWORK = (r"dial tcp|i/o timeout|no such host|getaddrinfo|enotfound|econnre|etimedout|network is unreachable|"
           r"connection (?:refused|reset)|error sending request|stream disconnected|discovery timed out")
HOSTS = ("chatgpt.com", "daily-cloudcode-pa.googleapis.com", "api.anthropic.com")
NETWORK_WAIT = 30
NETWORK_RETRIES = 5
NETWORK_LOST = 120  # the CLIs reconnect by themselves after shorter drops


def online():
    # Behind a proxy a direct connection proves nothing.
    if getproxies():
        return True
    for host in HOSTS:
        try:
            socket.create_connection((host, 443), 4).close()
            return True
        except OSError:
            continue
    return False


def outage():
    since = None

    def lost():
        nonlocal since
        now = time.monotonic()
        if online():
            since = None
            return False
        since = now if since is None else since
        return now - since >= NETWORK_LOST
    return lost


@dataclass
class Result:
    ok: bool = False
    text: str = ""
    tokens_in: int = 0
    tokens_cached: int = 0
    tokens_out: int = 0
    seconds: float = 0
    error_kind: str | None = None
    error: str = ""
    reset_at: float | None = None


def binary(provider):
    name = BINS[provider]
    path = os.getenv("ORK_" + name.upper() + "_BIN", name)
    if path.lower().endswith(".py") and Path(path).is_file():
        return [sys.executable, str(Path(path).resolve())]
    exe = shutil.which(path)
    if not exe:
        raise FileNotFoundError(name)
    return [str(Path(exe).resolve())]


def reset(msg):
    now = datetime.now()
    iso = re.search(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)?", msg)
    unit = r"(\d+(?:\.\d+)?)\s*(ms|d(?:ays?)?|h(?:ours?|rs?)?|m(?:in(?:ute)?s?)?|s(?:ec(?:ond)?s?)?)(?![a-z])"
    duration = re.search(rf"try again in\s+((?:{unit}[\s,]*(?:and\s+)?)+)", msg, re.I)
    clock = re.search(r"try again at\s+(?:([a-z]{3})[a-z]*\s+(\d+)(?:st|nd|rd|th)?,?\s+(\d{4}),?\s+)?"
                      r"(\d+):(\d\d)\s*(AM|PM)?", msg, re.I)
    try:
        if duration:
            return time.time() + sum(float(n) * dict(ms=.001, d=86400, h=3600, m=60, s=1)[u if u == "ms" else u[0]]
                                     for n, u in re.findall(unit, duration[1].lower()))
        if clock:
            month, day, year, hour, minute, half = clock.groups()
            hour = int(hour)
            if half:
                hour = hour % 12 + 12 * (half.lower() == "pm")
            then = now.replace(hour=hour, minute=int(minute), second=0, microsecond=0)
            if month:
                months = "jan feb mar apr may jun jul aug sep oct nov dec".split()
                return then.replace(year=int(year), month=months.index(month.lower()) + 1, day=int(day)).timestamp()
            return (then + timedelta(days=then <= now)).timestamp()
        if iso:  # Last, because stderr log lines start with a timestamp too.
            return datetime.fromisoformat(iso[0]).timestamp()
    except ValueError:
        pass
    return time.time() + 3600


def usage():
    try:
        code, out, _ = run(binary("neon") + ["usage"], home(), 20)
    except (OSError, sp.TimeoutExpired):
        return []
    rows = []
    for line in out.splitlines() if not code else []:
        parts = line.split("\t")
        if len(parts) == 4 and parts[0] == "Gemini Models" and parts[1] in (
                "Weekly Limit Remaining", "Five Hour Limit Remaining"):
            try:
                rows.append((parts[1], float(parts[2].rstrip("%")), reset(parts[3])))
            except ValueError:
                continue
    return rows


EFFORT = "medium"  # user decision: same effort for every model and job


def arguments(provider, model, readonly, prompt):
    if provider == "astra":
        return ["exec", "--json", "--ephemeral", "--ignore-user-config", "-c",
                'windows.sandbox="elevated"', "-c", "skills.include_instructions=false",
                "-c", "skills.bundled.enabled=false", "--disable", "plugins", "--disable", "apps",
                "--disable", "multi_agent", "--skip-git-repo-check", "-m", model, "-c",
                f'model_reasoning_effort="{EFFORT}"', "-s", "read-only" if readonly else "workspace-write", "-"]
    if provider == "neon":
        return ["--mode", "auto", "--sandbox", "--disable-slash-commands", "--output-format",
                "json", "--model", model, "--print=" + prompt]
    return ["-p", "--model", model, "--effort", EFFORT, "--tools", "", "--setting-sources", "",
            "--strict-mcp-config", "--no-session-persistence", "--output-format", "json",
            "--system-prompt", "Decide from the supplied facts. Be concise."]


def parse(provider, out):
    message, error, tokens = "", "", {}
    notices, completed = "", False
    if provider == "astra":
        for line in out.splitlines():
            if not line.strip():
                continue
            e = json.loads(line)
            kind, item = e.get("type"), e.get("item", {})
            if kind == "item.completed" and item.get("type") == "agent_message":
                message = item["text"]
            elif kind == "turn.completed":
                tokens = e.get("usage") or {}
                completed = True
            elif kind == "turn.failed":
                error += str(e.get("message") or e.get("error") or kind)
            elif kind == "error":
                notices += str(e.get("message") or kind) + " "
        if not completed:
            error += notices  # Codex reports recovered reconnects as errors too.
    else:
        e = json.loads(out)
        tokens = e.get("usage") or {}
        if provider == "neon":
            message = e.get("response") or ""
            if e.get("status") != "SUCCESS":
                error = str(e.get("error") or "ERROR")
        else:
            message = e.get("result") if e.get("is_error") else e["result"]
            if e.get("is_error"):
                error = str(e.get("error") or message or "ERROR")
                message = ""
    if not isinstance(message, str):
        raise ValueError(t("Geçersiz yanıt", "Invalid response"))
    return message, error, tokens


class Providers:
    def __init__(self, db, cfg, rid):
        self.db, self.cfg, self.rid = db, cfg, rid
        self.logs = db.path / "runs" / rid
        self.logs.mkdir(parents=True, exist_ok=True)
        self.dropped = 0

    def log(self, label, text):
        (self.logs / f"{label}-{uuid.uuid4().hex[:10]}.log").write_text(text, encoding="utf-8")

    def preflight(self):
        low = [t for _, pct, t in usage() if pct <= 3]
        if low:
            self.db.cool("neon", max(low), "quota")
            self.db.event(self.rid, t("neon: kota düşük", "neon: low quota"))

    def probed(self, provider):
        # A custom binary may use another host, so only the known ones are probed.
        return not os.getenv("ORK_" + BINS[provider].upper() + "_BIN")

    def call(self, provider, purpose, prompt, cwd, readonly=True, task=""):
        model = self.cfg["models"][provider]
        if provider == "neon":
            model += "-" + EFFORT
        if self.probed(provider) and not online():
            r = Result(error_kind="network", error=t("İnternet bağlantısı yok",
                                                     "No internet connection"), reset_at=time.time() + NETWORK_WAIT)
            self.db.cool(provider, r.reset_at, "network")
            self.db.event(self.rid, t(f"{provider}: internet yok, bekleniyor",
                                      f"{provider}: offline, waiting for internet access"))
            return r
        tid = self.db.trace_start(self.rid, task, provider, model, purpose, prompt)
        try:
            r = self._execute(provider, model, purpose, prompt, cwd, readonly)
            call = self.db.insert("INSERT INTO calls VALUES(?,?,?,?,?,?,?,?,?,?)",
                                  self.rid, provider, model, EFFORT, purpose, r.tokens_in,
                                  r.tokens_cached, r.tokens_out, r.seconds, r.error_kind or "ok")
        except BaseException as exc:
            self.db.trace_end(tid, f"{type(exc).__name__}: {exc}"[:300])
            raise
        self.db.trace_end(tid, r.text if r.ok else r.error, call)
        return r

    def _execute(self, provider, model, purpose, prompt, cwd, readonly):
        start = time.monotonic()
        out = err = ""
        code = 0
        r = Result()
        brief = neutral = None
        try:
            exe = binary(provider)
            if provider == "claude":
                neutral = tempfile.TemporaryDirectory(dir=home(), ignore_cleanup_errors=True)
                cwd = Path(neutral.name)
            if provider == "neon" and len(prompt) > 24000:
                with (cwd / ".ork-brief.md").open("x", encoding="utf-8") as f:
                    brief = Path(f.name)
                    f.write(prompt)
                prompt = "Read .ork-brief.md and do it"
            args = arguments(provider, model, readonly, prompt)
            code, out, err = run(exe + args, cwd, self.cfg["timeout"],
                                 None if provider == "neon" else prompt,
                                 outage() if self.probed(provider) else None)
            r.text, failure, u = parse(provider, out)
            r.tokens_in = int(u.get("input_tokens", 0))
            r.tokens_cached = int(u.get("cached_input_tokens", u.get("cache_read_tokens",
                                  u.get("cache_read_input_tokens", 0))))
            if provider == "claude":
                r.tokens_in += int(u.get("cache_creation_input_tokens", 0)) + r.tokens_cached
            r.tokens_out = int(u.get("output_tokens", 0)) + int(u.get("thinking_tokens", 0))
            r.ok = not code and not failure
            if not r.ok:
                r.error = (failure + " " + err).strip() or t(f"Çıkış kodu {code}", f"Exit code {code}")
        except sp.TimeoutExpired as e:
            out, err = [(s.decode("utf-8", "replace") if isinstance(s, bytes) else s or "")
                        for s in [e.output, e.stderr]]
            r.error_kind, r.error = "timeout", t("Zaman aşımı", "Timed out")
        except ConnectionError:
            r.error_kind, r.error = "network", t("İnternet koptu, çağrı kesildi",
                                                 "Internet connection lost, call interrupted")
        except FileNotFoundError as e:
            r.error_kind, r.error = "missing", str(e)
        except (ValueError, TypeError, AttributeError, KeyError, OSError):
            # A failing CLI may print a plain diagnostic instead of its JSON protocol.
            plain = out if code and not re.search(r'^\s*[{"\[]', out, re.M) else ""
            r.error = (err + " " + plain).strip() or t("Geçersiz sağlayıcı yanıtı", "Invalid provider response")
        finally:
            if brief:
                brief.unlink(missing_ok=True)
            if neutral:
                neutral.cleanup()
        r.seconds = time.monotonic() - start
        self.log(provider + "-" + purpose, out + "\n" + err)
        if not r.ok:
            if not r.error_kind:
                r.error_kind = ("quota" if re.search(QUOTA, r.error, re.I) else
                                "network" if re.search(NETWORK, r.error, re.I) else
                                "auth" if re.search(AUTH, r.error, re.I) else "other")
            if r.error_kind in ("quota", "auth", "missing"):
                r.reset_at = reset(r.error)
                if provider == "neon" and r.error_kind == "quota":
                    r.reset_at = max([t for _, pct, t in usage() if pct <= 3] or [r.reset_at])
                if r.reset_at <= time.time():
                    r.reset_at = time.time() + 3600
                self.db.cool(provider, r.reset_at, r.error_kind)
            if r.error_kind == "network":
                self.dropped += 1
                if self.dropped <= NETWORK_RETRIES:  # after that the attempt counts as a normal failure
                    r.reset_at = time.time() + NETWORK_WAIT
                    self.db.cool(provider, r.reset_at, "network")
            r.error = r.error.strip()[:300]
            self.db.event(self.rid, f"{provider}: {r.error_kind}")
        return r
