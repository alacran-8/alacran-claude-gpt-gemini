import hashlib
import http.client
import json
import os
import sqlite3
import subprocess as sp
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from ork import cli, scene
from ork.config import config
from ork.engine import Engine
from ork.gitops import Git
from ork.providers import Providers
from ork.store import Store

ROOT = Path(__file__).resolve().parents[1]
FAKE = str(ROOT / "tests/fake_cli.py")
OK = [sys.executable, "-c", "print('ok')"]


def file_digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dead_pid():
    proc = sp.Popen([sys.executable, "-c", "pass"])
    proc.wait(timeout=15)
    return proc.pid


def create_legacy_state_db(project_root, rid="legacy001"):
    folder = project_root / ".orkestra"
    folder.mkdir(parents=True, exist_ok=True)
    db_path = folder / "state.db"
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.executescript("""
            CREATE TABLE runs(id PRIMARY KEY, phase, status, data);
            CREATE TABLE tasks(run, id, status, data, PRIMARY KEY(run,id));
            CREATE TABLE calls(run, provider, model, effort, purpose,
                tokens_in, tokens_cached, tokens_out, seconds, outcome);
            CREATE TABLE events(run, at, message);
            CREATE TABLE cache(key PRIMARY KEY, value);
        """)
        run_data = dict(
            id=rid,
            request="Eski çalışma isteği",
            summary="Eski özet",
            phase="done",
            status="basarili",
            tests="geçti",
            issues=["eski uyarı"],
        )
        conn.execute("INSERT INTO runs VALUES(?,?,?,?)",
                     (rid, "done", "basarili", json.dumps(run_data)))
        conn.execute("INSERT INTO tasks VALUES(?,?,?,?)",
                     (rid, "1", "basarili", json.dumps(dict(
                         id="1", title="Eski görev", kind="code",
                         deps=[], provider="astra", lines=12))))
        conn.execute("INSERT INTO events VALUES(?,?,?)", (rid, 1700000000.0, "plan"))
        conn.execute("INSERT INTO events VALUES(?,?,?)", (rid, 1700000005.0, "tasks"))
        conn.execute("INSERT INTO calls VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (rid, "neon", "gemini-4-neon-medium", "medium", "plan", 100, 10, 40, 2.5, "ok"))
        conn.execute("INSERT INTO calls VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (rid, "astra", "gpt-5.4", "medium", "task", 200, 20, 80, 4.0, "ok"))
    return db_path


def create_legacy_global_db(home_dir):
    home_dir.mkdir(parents=True, exist_ok=True)
    db_path = home_dir / "global.db"
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.executescript("""
            CREATE TABLE cooldowns(provider PRIMARY KEY, until REAL, reason);
        """)
    return db_path


class SceneBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home = self.base / "home"
        self.home.mkdir()
        self.scenario = self.base / "scenario.json"
        self.env = dict(
            os.environ,
            PYTHONPATH=str(ROOT),
            ORK_HOME=str(self.home),
            ORK_LANG="tr",
            ORK_CLAUDE_HOME=str(self.base / "claude"),
            ORK_CODEX_BIN=FAKE,
            ORK_AGY_BIN=FAKE,
            ORK_CLAUDE_BIN=FAKE,
            FAKE_SCENARIO=str(self.scenario),
            XDG_CONFIG_HOME=str(self.base),
            GIT_CONFIG_GLOBAL=os.devnull,
            PYTHONUTF8="1",
        )
        self.env.pop("OPENAI_API_KEY", None)
        self.env.pop("CLAUDE_CODE_ENTRYPOINT", None)

    def write_scenario(self, **scenario):
        self.scenario.write_text(json.dumps(scenario), encoding="utf-8")

    def make_git_project(self, name="project"):
        root = self.base / name
        root.mkdir(parents=True, exist_ok=True)
        sp.check_call(
            ["git", "-c", "user.name=test", "-c", "user.email=test@test", "init", "-q"],
            cwd=root, env=self.env,
        )
        sp.check_call(
            ["git", "-c", "user.name=test", "-c", "user.email=test@test", "config", "core.autocrlf", "false"],
            cwd=root, env=self.env,
        )
        (root / "ork.json").write_text(
            json.dumps(dict(wait_for_quota_minutes=0, checks=[OK], notify=False)),
            encoding="utf-8",
        )
        return root

    def start_server(self, cwd, idle_seconds=180):
        server = scene.create_server(cwd=cwd, idle_seconds=idle_seconds)
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        thread.start()

        def stop():
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

        self.addCleanup(stop)
        return server

    def http_request(self, server, method, path, headers=None, payload=None):
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        try:
            req_headers = dict(headers or {})
            if "Host" not in req_headers:
                req_headers["Host"] = f"127.0.0.1:{server.server_port}"
            conn.putrequest(method, path, skip_host=True)
            if payload is not None:
                conn.putheader("Content-Length", str(len(payload)))
            for k, v in req_headers.items():
                if v is not None:
                    conn.putheader(k, v)
            conn.endheaders(payload)
            resp = conn.getresponse()
            body = resp.read()
            return resp.status, resp.headers, body
        finally:
            conn.close()

    def api_json(self, server, path, token=None, headers=None):
        tok = server.token if token is None else token
        sep = "&" if "?" in path else "?"
        full = f"{path}{sep}token={tok}" if tok else path
        status, resp_headers, body = self.http_request(server, "GET", full, headers=headers)
        data = json.loads(body.decode("utf-8")) if status == 200 else None
        return status, resp_headers, data


class TestTraceAndRegistration(SceneBase):
    def test_live_trace_recording_task_and_non_task(self):
        project = self.make_git_project("live_proj")
        (project / ".orkestra").mkdir()
        self.write_scenario(
            astra=[{"sleep": 0.6, "text": "Görev cevabı"}],
            neon=[{"text": "Plan cevabı"}],
        )
        with patch.dict(os.environ, self.env, clear=True):
            db = Store(project)
            cfg = config(project)
            api = Providers(db, cfg, "runlive1")
            prompt_task = "Canlı izleme görev istemi"
            holder = {}

            def run_task_call():
                holder["res"] = api.call("astra", "task", prompt_task, project, readonly=True, task="T1")

            worker = threading.Thread(target=run_task_call)
            worker.start()

            mid_row = None
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                rows = db.sql(
                    "SELECT id, run, call, task, provider, purpose, started, ended, prompt, answer "
                    "FROM trace WHERE run='runlive1'"
                )
                if rows:
                    mid_row = rows[0]
                    break
                time.sleep(0.02)

            self.assertIsNotNone(mid_row, "Çalışma sırasında trace satırı oluşmadı")
            self.assertEqual(mid_row[1], "runlive1")
            self.assertIsNone(mid_row[2])
            self.assertEqual(mid_row[3], "T1")
            self.assertEqual(mid_row[4], "astra")
            self.assertEqual(mid_row[5], "task")
            self.assertIsInstance(mid_row[6], float)
            self.assertIsNone(mid_row[7], "Çağrı sürerken trace.ended NULL olmalı")
            self.assertEqual(mid_row[8], prompt_task)

            worker.join(timeout=15)
            self.assertFalse(worker.is_alive())
            self.assertTrue(holder["res"].ok)

            done_row = db.sql(
                "SELECT id, call, task, started, ended, prompt, answer FROM trace WHERE id=?",
                mid_row[0],
            )[0]
            self.assertIsNotNone(done_row[1])
            self.assertEqual(done_row[2], "T1")
            self.assertIsNotNone(done_row[4])
            self.assertGreaterEqual(done_row[4], done_row[3])
            self.assertEqual(done_row[5], prompt_task)
            self.assertEqual(done_row[6], "Görev cevabı")

            call_rows = db.sql("SELECT rowid, purpose, outcome FROM calls WHERE rowid=?", done_row[1])
            self.assertEqual(len(call_rows), 1)
            self.assertEqual(call_rows[0][0], done_row[1])
            self.assertEqual(call_rows[0][1], "task")
            self.assertEqual(call_rows[0][2], "ok")

            # Non-task call leaves task empty
            res_plan = api.call("neon", "plan", "Plan istemi", project, readonly=True)
            self.assertTrue(res_plan.ok)
            non_task = db.sql(
                "SELECT call, task, ended, prompt, answer FROM trace WHERE purpose='plan'"
            )[0]
            self.assertIsNotNone(non_task[0])
            self.assertEqual(non_task[1], "")
            self.assertIsNotNone(non_task[2])
            self.assertEqual(non_task[3], "Plan istemi")
            self.assertEqual(non_task[4], "Plan cevabı")
            self.assertEqual(db.sql("SELECT rowid FROM calls WHERE rowid=?", non_task[0])[0][0], non_task[0])

    def test_neon_long_prompt_stores_full_prompt_in_trace(self):
        project = self.make_git_project("long_proj")
        (project / ".orkestra").mkdir()
        self.write_scenario(neon=[{"text": "Uzun yanıt"}])
        long_prompt = ("A" * 24500) + "\nSON_ISARET_999"
        self.assertGreater(len(long_prompt), 24000)

        with patch.dict(os.environ, self.env, clear=True):
            db = Store(project)
            cfg = config(project)
            api = Providers(db, cfg, "runlong1")
            res = api.call("neon", "task", long_prompt, project, readonly=True, task="L1")
            self.assertTrue(res.ok)
            self.assertFalse((project / ".ork-brief.md").exists())

            row = db.sql("SELECT prompt, answer, task FROM trace WHERE run='runlong1'")[0]
            self.assertEqual(row[0], long_prompt)
            self.assertIn("SON_ISARET_999", row[0])
            self.assertEqual(row[1], "Uzun yanıt")
            self.assertEqual(row[2], "L1")

            rec = json.loads((self.base / "neon-0.json").read_text("utf-8"))
            self.assertIn("--print=Read .ork-brief.md and do it", rec["args"])

    def test_exception_interruption_records_trace_ended(self):
        project = self.make_git_project("err_proj")
        (project / ".orkestra").mkdir()
        with patch.dict(os.environ, self.env, clear=True):
            db = Store(project)
            cfg = config(project)
            api = Providers(db, cfg, "runerr1")
            with patch.object(api, "_execute", side_effect=KeyboardInterrupt("kullanıcı iptal etti")):
                with self.assertRaises(KeyboardInterrupt):
                    api.call("astra", "task", "Kesilen istem", project, readonly=True, task="E1")

            row = db.sql("SELECT started, ended, call, prompt, answer FROM trace WHERE run='runerr1'")[0]
            self.assertIsNotNone(row[0])
            self.assertIsNotNone(row[1])
            self.assertGreaterEqual(row[1], row[0])
            self.assertIsNone(row[2])
            self.assertEqual(row[3], "Kesilen istem")
            self.assertIn("KeyboardInterrupt", row[4])

    def test_project_registration_engine_yes_kontrol_no(self):
        plain = self.base / "plain_dir"
        plain.mkdir()
        self.write_scenario()

        res = sp.run(
            [sys.executable, "-m", "ork", "kontrol"],
            cwd=plain, env=self.env, capture_output=True, encoding="utf-8", timeout=60,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        with closing(sqlite3.connect(self.home / "global.db")) as conn:
            registered = [r[0] for r in conn.execute("SELECT root FROM projects").fetchall()]
        self.assertEqual(registered, [])

        project = self.make_git_project("reg_proj")
        self.write_scenario(astra=[{"write": {"hello.txt": "merhaba\n"}}])
        with patch.dict(os.environ, self.env, clear=True):
            with tempfile.TemporaryDirectory(dir=self.home) as tmp:
                g = Git(project, Path(tmp), True)
                db = Store(g.root)
                cfg = config(g.root)
                plan = dict(
                    summary="Kayıt testi",
                    needs_architect=False,
                    question="",
                    tasks=[dict(id="1", title="Yaz", prompt="Yaz", kind="code", files=[], deps=[])],
                )
                Engine.new(g, db, cfg, "Kayıt testi", plan, False).execute()

        with closing(sqlite3.connect(self.home / "global.db")) as conn:
            rows = conn.execute("SELECT root, seen FROM projects").fetchall()
        self.assertEqual([r[0] for r in rows], [str(project.resolve())])
        self.assertIsInstance(rows[0][1], float)


class TestSceneServerAndCompatibility(SceneBase):
    def test_legacy_db_compatibility_store_and_scene(self):
        legacy_proj = self.base / "legacy_proj"
        legacy_proj.mkdir()
        create_legacy_state_db(legacy_proj, rid="oldrun1")
        create_legacy_global_db(self.home)

        with patch.dict(os.environ, self.env, clear=True):
            server = self.start_server(cwd=legacy_proj)
            status, _, runs_payload = self.api_json(server, "/api/runs")
            self.assertEqual(status, 200)
            self.assertEqual(len(runs_payload["runs"]), 1)
            run_item = runs_payload["runs"][0]
            self.assertEqual(run_item["run_id"], "oldrun1")
            self.assertTrue(run_item["approx"])
            self.assertFalse(run_item["live"])
            self.assertEqual(run_item["started"], 1700000000.0)
            self.assertGreaterEqual(run_item["ended"], 1700000006.5)

            pid = run_item["project_id"]
            status, _, run_detail = self.api_json(server, f"/api/run?project={pid}&run=oldrun1")
            self.assertEqual(status, 200)
            self.assertTrue(run_detail["approx"])
            self.assertEqual(len(run_detail["events"]), 2)
            self.assertEqual(len(run_detail["calls"]), 2)
            for call in run_detail["calls"]:
                self.assertIsNone(call["trace_id"])
                self.assertIsNotNone(call["call_id"])
                self.assertFalse(call["has_detail"])
                self.assertNotIn("prompt", call)
                self.assertNotIn("answer", call)

            first_call_id = run_detail["calls"][0]["id"]
            status, _, call_detail = self.api_json(
                server, f"/api/call?project={pid}&run=oldrun1&id={first_call_id}"
            )
            self.assertEqual(status, 200)
            self.assertTrue(call_detail["approx"])
            self.assertIsNone(call_detail["prompt"])
            self.assertIsNone(call_detail["answer"])

            # Opening legacy DBs with Store also succeeds and preserves old rows
            store = Store(legacy_proj)
            self.assertEqual(store.get("oldrun1")["request"], "Eski çalışma isteği")
            self.assertEqual(len(store.sql("SELECT * FROM calls WHERE run='oldrun1'")), 2)
            self.assertEqual(store.sql("SELECT name FROM sqlite_master WHERE type='table' AND name='trace'"),
                             [("trace",)])
            self.assertEqual(
                store.sql("SELECT name FROM sqlite_master WHERE type='table' AND name='projects'", shared=True),
                [("projects",)],
            )

    def test_security_auth_headers_methods_and_traversal(self):
        project = self.base / "sec_proj"
        project.mkdir()
        create_legacy_state_db(project, rid="secrun1")
        create_legacy_global_db(self.home)

        with patch.dict(os.environ, self.env, clear=True):
            server = self.start_server(cwd=project)

            # Missing / wrong token -> 403
            status, hdrs, _ = self.http_request(server, "GET", "/api/runs")
            self.assertEqual(status, 403)
            self._assert_security_headers(hdrs)

            status, _, _ = self.http_request(server, "GET", "/api/runs?token=wrongtoken")
            self.assertEqual(status, 403)

            # Invalid Host -> 403
            for bad_host in ("evil.example:80", f"localhost:{server.server_port}", "127.0.0.1:99999"):
                status, _, _ = self.http_request(
                    server, "GET", f"/api/runs?token={server.token}", headers={"Host": bad_host}
                )
                self.assertEqual(status, 403, f"Host reddedilmeliydi: {bad_host}")

            # Valid query token and X-Ork-Token header -> 200
            status, hdrs, data = self.api_json(server, "/api/runs")
            self.assertEqual(status, 200)
            self._assert_security_headers(hdrs)
            self.assertEqual(len(data["runs"]), 1)

            status, hdrs, _ = self.http_request(
                server, "GET", "/api/runs", headers={"X-Ork-Token": server.token}
            )
            self.assertEqual(status, 200)
            self._assert_security_headers(hdrs)

            # Non-GET -> 405
            for method in ("POST", "PUT", "DELETE", "PATCH", "HEAD"):
                status, hdrs, _ = self.http_request(server, method, f"/api/runs?token={server.token}")
                self.assertEqual(status, 405, f"{method} 405 dönmeliydi")

            # Known static asset (favicon always exists) + security headers
            status, hdrs, body = self.http_request(server, "GET", "/favicon.ico")
            self.assertEqual(status, 200)
            self.assertTrue(len(body) > 0)
            self._assert_security_headers(hdrs)

            # Path traversal and unknown static paths -> 404
            for bad_path in (
                "/../cli.py",
                "/%2e%2e/cli.py",
                "/..%2fscene.py",
                "/web/orkestra.ico",
                "/secret.txt",
                "/api/nonexistent?token=" + server.token,
            ):
                status, hdrs, _ = self.http_request(server, "GET", bad_path)
                self.assertEqual(status, 404, f"Yol reddedilmeliydi: {bad_path}")
                self._assert_security_headers(hdrs)

    def _assert_security_headers(self, hdrs):
        self.assertIn("default-src 'self'", hdrs.get("Content-Security-Policy", ""))
        self.assertEqual(hdrs.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(hdrs.get("Cache-Control"), "no-store")
        self.assertEqual(hdrs.get("Referrer-Policy"), "no-referrer")
        self.assertIsNone(hdrs.get("Access-Control-Allow-Origin"))

    def test_read_only_guarantee(self):
        project = self.base / "ro_proj"
        project.mkdir()
        (project / ".orkestra").mkdir()
        empty_cwd = self.base / "empty_cwd"
        empty_cwd.mkdir()

        with patch.dict(os.environ, self.env, clear=True):
            db = Store(project)
            db.register_project(str(project.resolve()))
            db.save(dict(id="rorun1", request="Salt okur", summary="Özet", phase="done",
                         status="basarili", tests="ok", issues=[]))
            tid = db.trace_start("rorun1", "1", "astra", "gpt-5.4", "task", "Prompt")
            cid = db.insert("INSERT INTO calls VALUES(?,?,?,?,?,?,?,?,?,?)",
                            "rorun1", "astra", "gpt-5.4", "medium", "task", 10, 0, 5, 1.0, "ok")
            db.trace_end(tid, "Cevap", cid)

            # Switch to DELETE journal mode so no -wal/-shm sidecars remain before measuring
            for db_file in (project / ".orkestra" / "state.db", self.home / "global.db"):
                with closing(sqlite3.connect(db_file)) as conn:
                    conn.execute("PRAGMA journal_mode=DELETE")

            state_file = project / ".orkestra" / "state.db"
            global_file = self.home / "global.db"
            before_state = (file_digest(state_file), state_file.stat().st_mtime_ns)
            before_global = (file_digest(global_file), global_file.stat().st_mtime_ns)

            server = self.start_server(cwd=empty_cwd)
            status, _, runs = self.api_json(server, "/api/runs")
            self.assertEqual(status, 200)
            pid = runs["runs"][0]["project_id"]

            status, _, run_data = self.api_json(server, f"/api/run?project={pid}&run=rorun1")
            self.assertEqual(status, 200)
            call_id = run_data["calls"][0]["id"]

            status, _, call_data = self.api_json(server, f"/api/call?project={pid}&run=rorun1&id={call_id}")
            self.assertEqual(status, 200)
            self.assertEqual(call_data["prompt"], "Prompt")
            self.assertEqual(call_data["answer"], "Cevap")

            self.assertFalse((empty_cwd / ".orkestra").exists())
            self.assertEqual((file_digest(state_file), state_file.stat().st_mtime_ns), before_state)
            self.assertEqual((file_digest(global_file), global_file.stat().st_mtime_ns), before_global)

    def test_dead_process_liveness_and_interrupted_outcome(self):
        project = self.base / "dead_proj"
        project.mkdir()
        (project / ".orkestra").mkdir()

        with patch.dict(os.environ, self.env, clear=True):
            db = Store(project)
            db.register_project(str(project.resolve()))
            db.save(dict(id="deadrun1", request="Kesilen koşu", summary="", phase="tasks",
                         status="bekliyor", tests="çalıştırılmadı", issues=[]))
            db.trace_start("deadrun1", "1", "astra", "gpt-5.4", "task", "Yarıda kalan")

            server = self.start_server(cwd=project)
            status, _, runs = self.api_json(server, "/api/runs")
            self.assertEqual(status, 200)
            pid = runs["runs"][0]["project_id"]

            # Case 1: lock file missing
            status, _, detail = self.api_json(server, f"/api/run?project={pid}&run=deadrun1")
            self.assertEqual(status, 200)
            self.assertFalse(detail["live"])
            self.assertEqual(detail["calls"][0]["outcome"], "kesildi")
            self.assertIsNotNone(detail["calls"][0]["ended"])

            # Case 2: lock file holds a dead PID
            lock_file = project / ".orkestra" / "lock"
            lock_file.write_text(str(dead_pid()), encoding="ascii")
            status, _, detail = self.api_json(server, f"/api/run?project={pid}&run=deadrun1")
            self.assertEqual(status, 200)
            self.assertFalse(detail["live"])
            self.assertEqual(detail["calls"][0]["outcome"], "kesildi")
            self.assertIsNotNone(detail["calls"][0]["ended"])

            # Case 3: lock file holds live PID (current process) -> live: true, outcome: running
            lock_file.write_text(str(os.getpid()), encoding="ascii")
            status, _, detail = self.api_json(server, f"/api/run?project={pid}&run=deadrun1")
            self.assertEqual(status, 200)
            self.assertTrue(detail["live"])
            self.assertEqual(detail["calls"][0]["outcome"], "running")
            self.assertIsNone(detail["calls"][0]["ended"])

    def test_resilience_against_deleted_corrupt_and_locked_projects(self):
        valid_proj = self.base / "valid_proj"
        deleted_proj = self.base / "deleted_proj"
        corrupt_proj = self.base / "corrupt_proj"
        locked_proj = self.base / "locked_proj"
        for p in (valid_proj, corrupt_proj, locked_proj):
            (p / ".orkestra").mkdir(parents=True)

        with patch.dict(os.environ, self.env, clear=True):
            valid_db = Store(valid_proj)
            valid_db.save(dict(id="okrun1", request="Sağlam proje", summary="Tamam", phase="done",
                               status="basarili", tests="ok", issues=[]))
            valid_db.event("okrun1", "done")
            valid_db.register_project(str(valid_proj.resolve()))

            # Corrupt SQLite file
            (corrupt_proj / ".orkestra" / "state.db").write_bytes(b"not a valid sqlite file!!!")
            valid_db.register_project(str(corrupt_proj.resolve()))

            # Deleted project directory
            valid_db.register_project(str(deleted_proj.resolve()))

            # Locked SQLite file (DELETE mode + exclusive lock)
            locked_db = Store(locked_proj)
            locked_db.save(dict(id="lockrun1", request="Kilitli", summary="", phase="tasks",
                                status="bekliyor", tests="", issues=[]))
            valid_db.register_project(str(locked_proj.resolve()))
            locked_file = locked_proj / ".orkestra" / "state.db"
            with closing(sqlite3.connect(locked_file)) as conn:
                conn.execute("PRAGMA journal_mode=DELETE")

            blocker = sqlite3.connect(locked_file, isolation_level=None)
            self.addCleanup(blocker.close)
            blocker.execute("BEGIN EXCLUSIVE")
            self.addCleanup(lambda: blocker.execute("ROLLBACK") if blocker.in_transaction else None)

            server = self.start_server(cwd=self.base)
            status, _, payload = self.api_json(server, "/api/runs")
            self.assertEqual(status, 200)
            run_ids = [r["run_id"] for r in payload["runs"]]
            self.assertIn("okrun1", run_ids)
            self.assertNotIn("lockrun1", run_ids)


class TestControls(SceneBase):
    rid = "abc012def345"
    actions = ("start", "stop", "resume", "undo")

    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, self.env, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.project = self.make_git_project()
        (self.project / ".orkestra").mkdir()
        self.db = Store(self.project)
        self.db.register_project(str(self.project.resolve()))
        self.db.save(dict(id=self.rid, phase="tasks", status="bekliyor", request="test",
                          applied=False, undone=False, stopped=True, issues=[], tests=""))
        self.server = self.start_server(self.base)
        self.pid = next(iter(scene.projects(self.base)))[0]
        host = f"127.0.0.1:{self.server.server_port}"
        self.headers = {"Host": host, "Origin": "http://" + host, "X-Ork-Token": self.server.token,
                        "Content-Type": "application/json"}

    def request(self, action, method="POST", headers=None, query="", **fields):
        data = dict(request="durum") if action == "start" else dict(run=self.rid)
        payload = json.dumps(dict(project=self.pid) | data | fields).encode() if method == "POST" else None
        return self.http_request(self.server, method, "/api/" + action + query,
                                 self.headers | (headers or {}), payload)

    def rejected(self, action, expected, **options):
        status, headers, body = self.request(action, **options)
        self.assertIn(status, expected, body[:200])
        if options.get("method") != "HEAD":
            self.assertEqual(headers.get_content_type(), "application/json")
            self.assertTrue(json.loads(body)["error"])

    @patch("subprocess.Popen")
    def test_control_authentication_and_json(self, spawn):
        for action in self.actions:
            for key, wrong in (("Host", f"localhost:{self.server.server_port}"),
                               ("Origin", "https://" + self.headers["Host"]),
                               ("X-Ork-Token", self.server.token + "x")):
                for value in (None, wrong):
                    with self.subTest(action=action, header=key, missing=value is None):
                        self.rejected(action, (403,), headers={key: value})
            with self.subTest(action=action, case="query token"):
                self.rejected(action, (403,), headers={"X-Ork-Token": None},
                              query="?token=" + self.server.token)
            for mime in (None, "text/plain", "application/jsonp"):
                with self.subTest(action=action, mime=mime):
                    self.rejected(action, (400, 415), headers={"Content-Type": mime})
            with self.subTest(action=action, case="oversized"):
                self.rejected(action, (413,), padding="x" * 65536)
        spawn.assert_not_called()
        self.assertFalse((self.db.path / "stop").exists())

    def test_methods_and_project_allowlist(self):
        other = self.make_git_project("unregistered")
        create_legacy_state_db(other, self.rid)
        unknown = hashlib.sha256(str(other.resolve()).encode()).hexdigest()[:12]
        with patch("subprocess.Popen") as spawn:
            for action in self.actions:
                for method in ("GET", "HEAD", "PUT", "DELETE", "PATCH", "OPTIONS"):
                    with self.subTest(action=action, method=method):
                        self.rejected(action, (405,), method=method)
                for project in (unknown, str(other), str(self.project)):
                    with self.subTest(action=action, project=project):
                        self.rejected(action, (400, 403, 404), project=project)
            for route in ("runs", "run", "stats", "call"):
                with self.subTest(route=route):
                    self.rejected(route, (405,))
            spawn.assert_not_called()
        for root in (self.project, other):
            self.assertFalse((root / ".orkestra/stop").exists())

    def test_stop_targets_live_run(self):
        lock = self.db.path / "lock"
        lock.write_text(str(os.getpid()), "ascii")
        stop = self.db.path / "stop"
        with patch("subprocess.Popen") as spawn:
            status, _, body = self.request("stop")
            self.assertIn(status, (200, 202), body)
            self.assertEqual(stop.read_text("ascii").strip(), self.rid)
            spawn.assert_not_called()

    def test_registered_projects_and_run_flags(self):
        status, _, listing = self.api_json(self.server, "/api/runs")
        self.assertEqual(status, 200)
        self.assertEqual(listing["projects"], [dict(id=self.pid, name=self.project.name)])
        for applied, undone, stopped in ((False, False, True), (True, False, False), (False, True, False)):
            flags = dict(applied=applied, undone=undone, stopped=stopped)
            self.db.save(self.db.get(self.rid) | flags)
            status, _, detail = self.api_json(self.server, f"/api/run?project={self.pid}&run={self.rid}")
            self.assertEqual(status, 200)
            for key, value in flags.items():
                self.assertIs(detail[key], value)

    def test_start_uses_trusted_module_not_project_package(self):
        package = self.project / "ork"
        package.mkdir()
        marker = self.base / "shadowed"
        (package / "__init__.py").write_text(
            f"from pathlib import Path\nPath({str(marker)!r}).touch()\nraise RuntimeError('shadowed')\n",
            encoding="utf8")
        self.write_scenario(neon=[{"text": dict(summary="ok", needs_architect=False, question="",
                            tasks=[dict(id=1, kind="code", title="test", files=[], prompt="test", deps=[])])}],
                            astra=[{"write": {"result.txt": "ok"}}])
        status, _, body = self.request("start", request="İş başlat")
        self.assertIn(status, (200, 201, 202), body)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and not marker.exists():
            if self.db.get()["id"] != self.rid and not (self.db.path / "lock").exists():
                break
            time.sleep(.05)
        self.assertFalse(marker.exists())
        self.assertEqual(self.db.get()["request"], "İş başlat")
        self.assertEqual(self.db.get()["status"], "basarili")


class TestSceneStats(SceneBase):
    def test_stats_read_only_across_registered_projects(self):
        with patch.dict(os.environ, self.env, clear=True):
            paths = [self.home / "global.db"]
            for index, status in enumerate(("basarili", "basarisiz", "basarili")):
                root = self.base / f"project{index}"
                rid = f"{index:012x}"
                path = create_legacy_state_db(root, rid)
                store = Store(root)
                if index < 2:
                    store.register_project(str(root.resolve()))
                store.save(store.get(rid) | dict(status=status))
                if index == 1:
                    store.sql("UPDATE calls SET outcome='error' WHERE provider='astra'")
                    store.sql("INSERT INTO calls VALUES(?,?,?,?,?,?,?,?,?,?)", rid, "claude", "model",
                              "high", "review", None, None, None, 1.25, "ok")
                paths.append(path)
            before = [file_digest(path) for path in paths]
            server = self.start_server(self.base)
            with patch.object(sqlite3, "connect", wraps=sqlite3.connect) as connect:
                status, _, stats = self.api_json(server, "/api/stats")
            self.assertEqual(status, 200)
            self.assertGreaterEqual(connect.call_count, 3)
            for call in connect.call_args_list:
                self.assertTrue(call.kwargs["uri"])
                self.assertIn("mode=ro", call.args[0])
            self.assertEqual(before, [file_digest(path) for path in paths])
            self.assertAlmostEqual(stats["server_time"], time.time(), delta=10)
            scale = stats["models"]["neon"]["success_rate"]
            self.assertIn(scale, (1, 100))
            self.assertEqual(stats["runs"], dict(total=2, basarili=1, basarisiz=1, bekliyor=0,
                                                 cakisma=0, calisiyor=0, success_rate=scale / 2))
            for model, calls, ok, seconds, tokens in (
                ("astra", 2, 1, 8, (400, 40, 160)), ("neon", 2, 2, 5, (200, 20, 80)),
                ("claude", 1, 1, 1.25, (None, None, None)),
            ):
                self.assertEqual(stats["models"][model], dict(
                    calls=calls, ok_calls=ok, success_rate=scale * ok / calls, seconds=seconds,
                    tokens_in=tokens[0], tokens_cached=tokens[1], tokens_out=tokens[2]))
            self.assertEqual(stats["estimate"], dict(label="tahmin", range_pct="70-90",
                             chat_tokens="600.000-1.200.000", ork_tokens="120.000-160.000",
                             chat_turns="15-30", ork_turns="3-4"))


class TestSceneCliAndShortcut(SceneBase):
    def test_sahne_ac_validates_run_before_opening(self):
        with patch.dict(os.environ, self.env, clear=True), patch.object(scene, "open_window") as opened, \
             patch.object(scene.SceneServer, "serve_forever") as serve:
            self.assertEqual(cli.main(["sahne", "--ac", "0123abcdef45"]), 0)
            opened.assert_called_once()
            self.assertRegex(opened.call_args.args[0],
                             r"^http://127\.0\.0\.1:\d+/\?token=[A-Za-z0-9_-]+&run=0123abcdef45$")
            serve.assert_called_once()
            opened.reset_mock()
            serve.reset_mock()
            for invalid in ("", "0123abcdef4", "0123abcdef456", "0123ABCDEF45", "0123abcdef4g", "../x"):
                with self.subTest(run=invalid):
                    try:
                        code = cli.main(["sahne", "--ac", invalid])
                    except SystemExit as exc:
                        code = exc.code
                    self.assertNotEqual(code, 0)
                    opened.assert_not_called()
                    serve.assert_not_called()

    def test_cli_sahne_outside_git_repo_no_side_effects_no_lock(self):
        plain = self.base / "outside_git"
        plain.mkdir()
        opened_urls = []
        old_cwd = Path.cwd()
        self.addCleanup(os.chdir, old_cwd)
        os.chdir(plain)

        with patch.dict(os.environ, self.env, clear=True), \
             patch("ork.scene.open_window", side_effect=opened_urls.append) as mock_open, \
             patch("ork.scene.SceneServer.serve_forever") as mock_serve, \
             patch("ork.cli.locked") as mock_locked:
            code = cli.main(["sahne"])

        self.assertEqual(code, 0)
        mock_open.assert_called_once()
        mock_serve.assert_called_once()
        mock_locked.assert_not_called()
        self.assertRegex(opened_urls[0], r"^http://127\.0\.0\.1:\d+/\?token=[A-Za-z0-9_-]+$")
        self.assertFalse((plain / ".git").exists())
        self.assertFalse((plain / ".orkestra").exists())

    def test_create_shortcut_writes_only_inside_temp_dir(self):
        tmp_desktop = self.base / "fake_desktop"
        tmp_desktop.mkdir()

        if os.name == "nt":
            lnk = scene.create_shortcut(desktop_dir=tmp_desktop)
            self.assertEqual(lnk.parent.resolve(), tmp_desktop.resolve())
            self.assertEqual(lnk.name, "Alacran Orkestra.lnk")
            self.assertTrue(lnk.is_file())
            self.assertGreater(lnk.stat().st_size, 0)
            self.assertEqual(list(tmp_desktop.iterdir()), [lnk])

        with patch.object(scene.os, "name", "posix"):
            with self.assertRaises(RuntimeError):
                scene.create_shortcut(desktop_dir=tmp_desktop)


if __name__ == "__main__":
    unittest.main()
