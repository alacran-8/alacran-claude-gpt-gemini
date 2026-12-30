import json
import sqlite3
import threading
import time
from contextlib import closing

from .lang import t
from .config import home


class Store:
    def __init__(self, root):
        self.root = root
        self.path = root / ".orkestra"
        self.db = self.path / "state.db"
        self.global_db = home() / "global.db"
        self.lock = threading.RLock()
        for db, schema in [(self.global_db, """
            CREATE TABLE IF NOT EXISTS cooldowns(provider PRIMARY KEY, until REAL, reason);
            CREATE TABLE IF NOT EXISTS projects(root PRIMARY KEY, seen REAL);
        """), (self.db, """
            CREATE TABLE IF NOT EXISTS runs(id PRIMARY KEY, phase, status, data);
            CREATE TABLE IF NOT EXISTS tasks(run, id, status, data, PRIMARY KEY(run,id));
            CREATE TABLE IF NOT EXISTS calls(run, provider, model, effort, purpose,
                tokens_in, tokens_cached, tokens_out, seconds, outcome);
            CREATE TABLE IF NOT EXISTS events(run, at, message);
            CREATE TABLE IF NOT EXISTS trace(id INTEGER PRIMARY KEY, run, call, task,
                provider, model, purpose, started REAL, ended REAL, prompt, answer);
            CREATE INDEX IF NOT EXISTS trace_run ON trace(run);
            CREATE TABLE IF NOT EXISTS cache(key PRIMARY KEY, value);
        """)]:
            with closing(sqlite3.connect(db, timeout=30)) as conn:
                conn.executescript("PRAGMA journal_mode=WAL;" + schema)

    def sql(self, query, *args, shared=False):
        with self.lock, closing(sqlite3.connect(
                self.global_db if shared else self.db, timeout=30)) as conn, conn:
            return conn.execute(query, args).fetchall()

    def insert(self, query, *args):
        with self.lock, closing(sqlite3.connect(self.db, timeout=30)) as conn, conn:
            return conn.execute(query, args).lastrowid

    def trace_start(self, rid, task, provider, model, purpose, prompt):
        return self.insert("INSERT INTO trace(run,task,provider,model,purpose,started,prompt) "
                           "VALUES(?,?,?,?,?,?,?)", rid, task, provider, model, purpose,
                           time.time(), prompt)

    def trace_end(self, tid, answer, call=None):
        self.sql("UPDATE trace SET ended=?,answer=?,call=? WHERE id=?",
                 time.time(), answer, call, tid)

    def register_project(self, root):
        self.sql("INSERT INTO projects VALUES(?,?) ON CONFLICT(root) DO UPDATE SET seen=excluded.seen",
                 root, time.time(), shared=True)

    def save(self, r):
        self.sql("INSERT INTO runs VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                 "phase=excluded.phase,status=excluded.status,data=excluded.data",
                 r["id"], r["phase"], r["status"], json.dumps(r))

    def get(self, rid=None):
        rows = self.sql("SELECT data FROM runs WHERE (? IS NULL OR id=?) ORDER BY rowid DESC LIMIT 1",
                        rid, rid)
        if not rows:
            raise ValueError(t("Çalışma bulunamadı", "Run not found"))
        return json.loads(rows[0][0])

    def task(self, rid, t):
        self.sql("INSERT INTO tasks VALUES(?,?,?,?) ON CONFLICT(run,id) DO UPDATE SET "
                 "status=excluded.status,data=excluded.data",
                 rid, t["id"], t["status"], json.dumps(t))

    def tasks(self, rid):
        return [json.loads(x[0]) for x in self.sql(
            "SELECT data FROM tasks WHERE run=? ORDER BY rowid", rid)]

    def event(self, rid, message):
        self.sql("INSERT INTO events VALUES(?,?,?)", rid, time.time(), message)

    def cache(self, key, value=None):
        if value is not None:
            self.sql("INSERT OR REPLACE INTO cache VALUES(?,?)", key, value)
        rows = self.sql("SELECT value FROM cache WHERE key=?", key)
        return rows[0][0] if rows else None

    def cool(self, provider, until, reason):
        self.sql("INSERT OR REPLACE INTO cooldowns VALUES(?,?,?)", provider, until, reason, shared=True)

    def warm(self, *reasons, provider=None):
        for reason in reasons:
            self.sql("DELETE FROM cooldowns WHERE reason=?", reason, shared=True)
        if provider:
            self.sql("DELETE FROM cooldowns WHERE provider=?", provider, shared=True)

    def cooldowns(self):
        return dict(self.sql("SELECT provider,until FROM cooldowns WHERE until>?", time.time(), shared=True))

    def waiting(self):
        rows = self.sql("SELECT reason FROM cooldowns WHERE until>? ORDER BY until LIMIT 1", time.time(), shared=True)
        return rows[0][0] if rows else None
