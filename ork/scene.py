"""Local viewer with read-only database access and authenticated job controls."""
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from contextlib import closing, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .lang import issue_text, lang, t
from . import config
from .gitops import link

WEB = Path(__file__).parent / "web"
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/favicon.ico": ("orkestra.ico", "image/x-icon"),
}
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
       "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
UNAVAILABLE = (sqlite3.Error, OSError, ValueError, TypeError, OverflowError)
CONTROLS = {"/api/start", "/api/stop", "/api/resume", "/api/undo"}
ESTIMATE = dict(range_pct="70-90", chat_tokens="600.000-1.200.000",
                ork_tokens="120.000-160.000", chat_turns="15-30", ork_turns="3-4")


def readonly(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.1)
    db.row_factory = sqlite3.Row
    return closing(db)


def projects(cwd):
    roots = [cwd]
    with suppress(*UNAVAILABLE), readonly(config.home() / "global.db") as db:
        roots.extend(row[0] for row in db.execute("SELECT root FROM projects ORDER BY seen DESC"))
    for root in dict.fromkeys(roots):
        with suppress(*UNAVAILABLE):
            path = Path(root)
            if path.is_absolute() and (path / ".orkestra" / "state.db").is_file():
                yield hashlib.sha256(str(path).encode()).hexdigest()[:12], path


def cooldowns(now):
    with suppress(*UNAVAILABLE), readonly(config.home() / "global.db") as db:
        return dict(db.execute("SELECT provider,until FROM cooldowns WHERE until>?", (now,)))
    return {}


def active(folder):
    with suppress(*UNAVAILABLE):
        lock = folder / "lock"
        return config.alive(int(lock.read_text("ascii")), lock.stat().st_mtime)
    return False


def live_id(db, root):
    if active(root / ".orkestra"):
        # An older run can be resumed. Each phase records an event.
        row = db.execute("SELECT run FROM events ORDER BY rowid DESC LIMIT 1").fetchone()
        if not row:
            row = db.execute("SELECT id FROM runs ORDER BY rowid DESC LIMIT 1").fetchone()
        if row:
            return row[0]


def has_trace_table(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trace'").fetchone() is not None


def summaries(db, pid, root, rid, now):
    current = live_id(db, root)
    traced = has_trace_table(db)
    # Aggregate once per project, without loading message bodies.
    scope = "WHERE run=:rid" if rid is not None else ""
    trace = ("SELECT run,min(started) first,max(max(started,coalesce(ended,started))) last "
             f"FROM trace {scope} GROUP BY run" if traced else
             "SELECT NULL run,NULL first,NULL last WHERE 0")
    rows = db.execute(f"""
        WITH t AS ({trace}),
             e AS (SELECT run,min(at) first,max(at) last FROM events {scope} GROUP BY run),
           c AS (SELECT run,total(seconds) duration FROM calls {scope} GROUP BY run)
      SELECT r.*, e.first event_start,e.last event_end,t.first,t.last,t.run traced_run,c.duration
        FROM runs r LEFT JOIN e ON e.run=r.id LEFT JOIN t ON t.run=r.id
        LEFT JOIN c ON c.run=r.id WHERE :rid IS NULL OR r.id=:rid
        ORDER BY coalesce(min(e.first,t.first),e.first,t.first,0) DESC,r.rowid DESC LIMIT 50
    """, {"rid": rid})
    for row in rows:
        with suppress(ValueError, TypeError):
            data = json.loads(row["data"])
            if not isinstance(data, dict):
                continue
            live = current == row["id"]
            start = min((x for x in (row["event_start"], row["first"]) if x is not None), default=None)
            end = max((x for x in (row["event_end"], row["last"]) if x is not None), default=None)
            approx = row["traced_run"] is None and row["duration"] is not None
            if approx:
                start = start if start is not None else 0.
                end = max(end or 0., start + row["duration"])
            yield dict(project_id=pid, project_name=root.name, run_id=row["id"],
                       request=data.get("request", ""), phase=row["phase"],
                       status="calisiyor" if live else row["status"],
                       live=live, started=start, ended=None if live else end, approx=approx), data


def timeline(db, run, now):
    rid = run["run_id"]
    if run["approx"]:
        cursor = run["started"] or 0.
        for row in db.execute("SELECT rowid AS id,* FROM calls WHERE run=? ORDER BY rowid", (rid,)):
            seconds = float(row["seconds"] or 0)
            yield dict(id=row["id"], trace_id=None, call_id=row["id"], task="",
                       provider=row["provider"], model=row["model"], purpose=row["purpose"],
                       started=cursor, ended=cursor + seconds, seconds=seconds,
                       tokens_in=row["tokens_in"], tokens_cached=row["tokens_cached"],
                       tokens_out=row["tokens_out"], outcome=row["outcome"], has_detail=False)
            cursor += seconds
        return
    if not has_trace_table(db):
        return
    rows = db.execute("""
        SELECT t.id,t.id trace_id,t.call call_id,t.task,t.provider,t.model,t.purpose,
               t.started,t.ended,c.seconds,c.tokens_in,c.tokens_cached,c.tokens_out,c.outcome
        FROM trace t LEFT JOIN calls c ON c.rowid=t.call AND c.run=t.run
        WHERE t.run=? ORDER BY t.started,t.id
    """, (rid,))
    for row in rows:
        call = dict(row)
        if row["ended"] is None and not run["live"]:
            call["ended"] = max(row["started"], min(now, run["ended"]))
        if row["seconds"] is None:
            call["seconds"] = max(0., (call["ended"] or now) - row["started"])
        for key in ("tokens_in", "tokens_cached", "tokens_out"):
            call[key] = row[key] or 0
        call["outcome"] = row["outcome"] or ("running" if call["ended"] is None else "kesildi")
        yield dict(call, has_detail=True)


def detail(db, run, data, now):
    rid = run["run_id"]
    tasks = []
    for row in db.execute("SELECT id,status,data FROM tasks WHERE run=? ORDER BY rowid", (rid,)):
        task = json.loads(row["data"])
        if isinstance(task, dict):
            tasks.append(dict(id=row["id"], status=row["status"], title=task.get("title", ""),
                              kind=task.get("kind", ""), deps=task.get("deps", []),
                              provider=task.get("provider", ""), lines=task.get("lines", 0)))
    events = db.execute("SELECT at,message FROM events WHERE run=? ORDER BY at,rowid", (rid,))
    return dict(run, lang=lang(), server_time=now, summary=data.get("summary", ""), tests=data.get("tests", ""),
                applied=bool(data.get("applied")), undone=bool(data.get("undone")),
                stopped=bool(data.get("stopped")), waiting=data.get("waiting"),
                issues=[issue_text(x) for x in data.get("issues", [])] + data.get("conflicts", []),
                cooldowns=cooldowns(now),
                tasks=tasks, events=[dict(row, message=issue_text(row["message"])) for row in events],
                calls=list(timeline(db, run, now)))


def stats(roots, now):
    runs = dict(total=0, basarili=0, basarisiz=0, bekliyor=0, cakisma=0, calisiyor=0)
    models = {name: dict(calls=0, ok_calls=0, seconds=0., tokens_in=None,
                         tokens_cached=None, tokens_out=None) for name in ("astra", "neon", "claude")}
    for root in roots.values():
        with suppress(*UNAVAILABLE), readonly(root / ".orkestra" / "state.db") as db:
            db.execute("BEGIN")
            current = live_id(db, root)
            for status, count in db.execute("""
                SELECT CASE WHEN id=? THEN 'calisiyor' ELSE status END, count(*)
                FROM runs GROUP BY 1
            """, (current,)):
                runs["total"] += count
                if status in runs and status != "total":
                    runs[status] += count
            # Legacy providers use an all-zero tuple when usage is unavailable.
            for row in db.execute("""
                SELECT provider, count(*) calls, count(*) FILTER(WHERE outcome='ok') ok_calls,
                       total(seconds) seconds,
                       sum(tokens_in) FILTER(WHERE measured) tokens_in,
                       sum(tokens_cached) FILTER(WHERE measured) tokens_cached,
                       sum(tokens_out) FILTER(WHERE measured) tokens_out
                FROM (SELECT *, tokens_in>0 OR tokens_cached>0 OR tokens_out>0 AS measured FROM calls)
                GROUP BY provider
            """):
                model = models.get(row["provider"])
                if model is not None:
                    for key in model:
                        if row[key] is not None:
                            model[key] = (model[key] or 0) + row[key]
    runs["success_rate"] = runs["basarili"] / runs["total"] if runs["total"] else 0
    for model in models.values():
        model["success_rate"] = model["ok_calls"] / model["calls"] if model["calls"] else 0
    return dict(lang=lang(), server_time=now, runs=runs, models=models,
                estimate=dict(ESTIMATE, label=t("tahmin", "estimate")))


def api(cwd, path, query):
    now = time.time()
    roots = dict(projects(cwd))
    if path == "/api/stats":
        return stats(roots, now)
    runs = []
    if path == "/api/runs":
        for pid, root in roots.items():
            with suppress(*UNAVAILABLE), readonly(root / ".orkestra" / "state.db") as db:
                runs.extend(run for run, _ in summaries(db, pid, root, None, now))
        runs.sort(key=lambda r: r["started"] or 0., reverse=True)
        return dict(lang=lang(), server_time=now, runs=runs[:50],
                    projects=[dict(id=pid, name=root.name) for pid, root in roots.items()])

    pid, rid = query.get("project"), query.get("run")
    if pid not in roots or not rid:
        return None
    root = roots[pid]
    with suppress(*UNAVAILABLE), readonly(root / ".orkestra" / "state.db") as db:
        db.execute("BEGIN")
        for run, data in summaries(db, pid, root, rid, now):
            if path == "/api/run":
                return detail(db, run, data, now)
            if path == "/api/call":
                for call in timeline(db, run, now):
                    if str(call["id"]) != query.get("id"):
                        continue
                    prompt = answer = None
                    if call.pop("has_detail"):
                        prompt, answer = db.execute("SELECT prompt,answer FROM trace WHERE run=? AND id=?",
                                                    (rid, call["id"])).fetchone()
                    del call["trace_id"], call["call_id"]
                    return dict(call, prompt=prompt, answer=answer, approx=run["approx"])
    return None


def launch(root, args, request=None):
    env = config.launcher_env()
    undo = args[0] == "geri-al"
    if not undo:
        env["ORK_SCENE_STARTUP"] = "1"
    flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    proc = subprocess.Popen([sys.executable, "-m", "ork", *args], cwd=root, env=env,
                            stdin=subprocess.PIPE if request is not None else subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL if undo else subprocess.PIPE, stderr=subprocess.DEVNULL,
                            creationflags=flags, start_new_session=os.name != "nt")
    if undo:
        if proc.wait():
            raise ValueError(t("Geri alma tamamlanamadı", "Could not complete undo"))
        return dict(ok=True, run=args[1])
    # The CLI acknowledges only after locking, validating and saving the run.
    threading.Thread(target=proc.wait, daemon=True).start()
    with proc.stdout:
        if request is not None:
            with proc.stdin:
                proc.stdin.write(request.encode("utf-8"))
        rid = proc.stdout.readline(32).strip().decode("ascii")
    if not re.fullmatch("[0-9a-f]{12}", rid):
        raise ValueError(t("Çalışma başlatılamadı", "Could not start run"))
    return dict(ok=True, run=rid)


def control(cwd, path, data):
    pid = data.get("project")
    root = dict(projects(cwd)).get(pid) if isinstance(pid, str) else None
    if root is None:
        raise ValueError(t("Proje bulunamadı", "Project not found"))
    folder = root / ".orkestra"
    if link(folder) or link(folder / "state.db"):
        raise ValueError(t("Geçersiz proje dizini", "Invalid project directory"))
    if path != "/api/stop" and active(folder):
        raise ValueError(t("Bu projede bir çalışma sürüyor", "A run is already in progress in this project"))
    if path == "/api/start":
        request = data.get("request")
        if not isinstance(request, str) or not request.strip() or "\0" in request:
            raise ValueError(t("Geçersiz istek", "Invalid request"))
        return launch(root, ["--stdin"], request)
    rid = data.get("run")
    if not isinstance(rid, str) or not re.fullmatch("[0-9a-f]{12}", rid):
        raise ValueError(t("Geçersiz çalışma kimliği", "Invalid run ID"))
    with readonly(folder / "state.db") as db:
        if not db.execute("SELECT 1 FROM runs WHERE id=?", (rid,)).fetchone():
            raise ValueError(t("Çalışma bulunamadı", "Run not found"))
        if path == "/api/stop":
            if live_id(db, root) != rid:
                raise ValueError(t("Çalışma etkin değil", "Run is not active"))
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
                tmp.write(rid.encode("ascii"))
            try:
                os.replace(tmp.name, folder / "stop")
            finally:
                Path(tmp.name).unlink(missing_ok=True)
            return dict(ok=True, run=rid)
    return launch(root, ["devam" if path == "/api/resume" else "geri-al", rid])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # The URL may contain the session token.

    def end_headers(self):
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def parse_request(self):
        self.server.last_request = time.monotonic()
        if not super().parse_request():
            return False
        expected = "POST" if self.path.partition("?")[0] in CONTROLS else "GET"
        if self.command != expected:
            self.reply(405, error=t("Yöntem desteklenmiyor", "Method not supported"))
            return False
        return True

    def reply(self, status, **data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        if status >= 400 and self.command == "POST":
            # On Windows, closing with unread input may reset the connection
            # before the client receives the error. Bound both time and bytes.
            with suppress(OSError):
                self.connection.shutdown(socket.SHUT_WR)
                self.connection.settimeout(.2)
                for _ in range(16):
                    if not self.rfile.read1(8192):
                        break

    def do_POST(self):
        host = f"127.0.0.1:{self.server.server_port}"
        tokens = self.headers.get_all("X-Ork-Token", [])
        if (self.headers.get_all("Host") != [host] or self.headers.get_all("Origin") != ["http://" + host]
                or "?" in self.path or len(tokens) != 1 or not tokens[0].isascii()
                or not secrets.compare_digest(tokens[0], self.server.token)):
            return self.reply(403, error=t("Erişim reddedildi", "Access denied"))
        if (len(self.headers.get_all("Content-Type", [])) != 1
                or self.headers.get_content_type() != "application/json"):
            return self.reply(415, error=t("JSON gerekli", "JSON required"))
        lengths = self.headers.get_all("Content-Length", [])
        if ("Transfer-Encoding" in self.headers or len(lengths) != 1
                or not re.fullmatch("[0-9]+", lengths[0])):
            return self.reply(400, error=t("Geçersiz içerik uzunluğu", "Invalid content length"))
        length = lengths[0].lstrip("0") or "0"
        if len(length) > 5 or int(length) > 65536:
            return self.reply(413, error=t("İstek çok büyük", "Request too large"))
        try:
            raw = self.rfile.read(int(length))
            data = json.loads(raw.decode("utf-8"))
            if len(raw) != int(length) or not isinstance(data, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return self.reply(400, error=t("Geçersiz JSON", "Invalid JSON"))
        try:
            result = control(self.server.cwd, self.path, data)
        except (UnicodeError, OSError, sqlite3.Error, subprocess.SubprocessError):
            return self.reply(500, error=t("İşlem tamamlanamadı", "Could not complete the operation"))
        except ValueError as exc:
            return self.reply(400, error=str(exc))
        self.reply(200, **result)

    def do_GET(self):
        try:
            url = urlsplit(self.path)
        except ValueError:
            return self.send_error(400)
        if url.path in STATIC:
            name, mime = STATIC[url.path]
            try:
                body = (WEB / name).read_bytes()
                if url.path == "/" and lang() == "en":
                    body = body.replace(b'<html lang="tr">', b'<html lang="en">', 1)
            except OSError:
                return self.send_error(404)
        elif url.path.startswith("/api/"):
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            if (self.headers.get_all("Host") != [f"127.0.0.1:{self.server.server_port}"] or
                    self.server.token not in (query.get("token"), self.headers.get("X-Ork-Token"))):
                return self.reply(403, error=t("Erişim reddedildi", "Access denied"))
            result = api(self.server.cwd, url.path, query)
            if result is None:
                return self.reply(404, error=t("Kayıt bulunamadı", "Record not found"))
            body = json.dumps(result).encode()
            mime = "application/json"
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class SceneServer(ThreadingHTTPServer):
    def service_actions(self):
        if time.monotonic() - self.last_request >= self.idle_seconds:
            # shutdown waits for serve_forever, so call it from another thread.
            threading.Thread(target=self.shutdown, daemon=True).start()


def create_server(cwd=None, idle_seconds=180):
    server = SceneServer(("127.0.0.1", 0), Handler)
    server.cwd = str(Path(cwd or Path.cwd()).resolve())
    server.token = secrets.token_urlsafe(24)
    server.url = f"http://127.0.0.1:{server.server_port}/?token={server.token}"
    server.idle_seconds = idle_seconds
    server.last_request = time.monotonic()
    return server


def open_window(url):
    if os.name == "nt":
        for key in ("ProgramFiles(x86)", "ProgramFiles"):
            folder = os.getenv(key)
            if folder:
                edge = Path(folder) / "Microsoft/Edge/Application/msedge.exe"
                if edge.is_file():
                    break
        else:
            edge = shutil.which("msedge.exe")
        if edge:
            with suppress(OSError):
                subprocess.Popen([str(edge), "--app=" + url, "--window-size=1440,900"])
                return
    webbrowser.open(url)


def create_shortcut(desktop_dir=None):
    if os.name != "nt":
        raise RuntimeError(t("Masaüstü kısayolu yalnızca Windows üzerinde oluşturulabilir.",
                             "A desktop shortcut can only be created on Windows."))
    env = dict(os.environ, ORK_DESKTOP=str(Path(desktop_dir).resolve()) if desktop_dir else "",
               ORK_PYTHONW=str(Path(sys.executable).with_name("pythonw.exe")),
               ORK_REPO=str(WEB.parent.parent.resolve()), ORK_ICON=str(WEB / "orkestra.ico"))
    script = """
    $ErrorActionPreference = 'Stop'
    $dir = $env:ORK_DESKTOP
    if (!$dir) { $dir = [Environment]::GetFolderPath('Desktop') }
    $path = Join-Path $dir 'Alacran Orkestra.lnk'
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
    $link.TargetPath = $env:ORK_PYTHONW
    $link.Arguments = '-m ork sahne'
    $link.WorkingDirectory = $env:ORK_REPO
    $link.IconLocation = $env:ORK_ICON
    $link.Save()
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    Write-Output $path
    """
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                            env=env, check=True, capture_output=True, encoding="utf-8", errors="replace")
    return Path(result.stdout.strip())


def run_scene(shortcut=False, cwd=None, run_id=None):
    if shortcut:
        print(create_shortcut())
        return 0
    with create_server(cwd) as server:
        try:
            open_window(server.url + ("&run=" + run_id if run_id else ""))
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
