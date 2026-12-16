import argparse
import json
import os
import re
import subprocess as sp
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from . import skills
from .config import config, home, launcher_env, locked, run
from .engine import Engine
from .gitops import Git, MANIFEST
from .prompts import READ
from .providers import Providers, BINS, binary, usage
from .store import Store

CODES = dict(basarili=0, basarisiz=1, bekliyor=3, cakisma=4)
KINDS = dict(kod="code", test="test", arastirma="research", belge="docs")
HELP = """Kullanım
  ork "istek" [--plan DOSYA | --tur kod|test|arastirma|belge] [--incelemesiz] [--skill AD ... | --skillsiz]
  ork skill "metin"
  ork init
  ork durum
  ork devam [kimlik]
  ork rapor [kimlik]
  ork uygula <kimlik>
  ork geri-al <kimlik>
  ork kontrol [--canli]
  ork --stdin
  ork sahne [--ac kimlik]
  ork sahne --kisayol

--canli her modele kısa bir gerçek istek gönderir.
"""


class Parser(argparse.ArgumentParser):
    def format_help(self):
        return HELP

    def error(self, message):
        self.exit(1, "Geçersiz veya eksik seçenek.\n" + HELP)


def report(g, db, r):
    status = r["status"]
    names = list(g.changes())
    tasks = db.tasks(r["id"])
    completed = [t["title"] for t in tasks if t["status"] == "basarili"]
    issues = r["issues"] + r.get("conflicts", [])
    phase = Engine.labels[r["phase"]]
    print(f"Durum: {status} ({r['id']}, {phase})" + (" (geri alındı)" if r.get("undone") else ""))
    print("Yapılanlar:", " ".join(", ".join(completed).split())[:200] or "yok")
    for t in tasks:
        if t.get("skills"):
            print(f"Beceriler ({t['id']}):", ", ".join(t["skills"]))
        if t["kind"] in READ and t["status"] == "basarili":
            print("Rapor:", (db.path/"runs"/r["id"]/f"report-{t['id']}.md").resolve())
    rows = db.sql("SELECT provider,count(*),sum(tokens_in),sum(tokens_cached),sum(tokens_out) "
                  "FROM calls WHERE run=? GROUP BY provider", r["id"])
    print("Modeller (çağrı, giriş/önbellek/çıkış):", ", ".join(
        f"{k}: {n}, {a}/{b}/{c}" for k, n, a, b, c in rows) or "yok")
    print("Testler:", r["tests"])
    if r.get("review_skipped"):
        print("İnceleme: yapılmadı, değişiklik 15 satırı geçmiyor")
    print("Kalan sorunlar:", " ".join(", ".join(issues).split())[:350] or "yok")
    print(f"Değişen dosyalar ({len(names)}):", ", ".join(names[:8]).replace("\n", " ")[:300] or "yok")
    if r.get("applied") and MANIFEST.intersection(names):
        print("Bağımlılıklar değişti. Proje dizininde bağımlılıkları kurmanız gerekiyor.")
    return CODES[status]


def control(db, cfg, live):
    api = Providers(db, cfg, "kontrol")
    for provider in BINS:
        try:
            exe = binary(provider)
            _, out, err = run(exe + ["--version"], home(), 15)
            print(provider, (out or err).strip()[:100])
            if provider != "neon":
                cmd = ["login", "status"] if provider == "astra" else ["auth", "status"]
                code, _, _ = run(exe + cmd, home(), 15)
                print("Oturum:", "açık" if not code else "doğrulanamadı")
            if live:
                with tempfile.TemporaryDirectory(dir=home()) as tmp:
                    ok = api.call(provider, "probe", "Reply OK", Path(tmp)).ok
                    print("Canlı deneme:", "başarılı" if ok else "başarısız")
        except (OSError, sp.TimeoutExpired):
            print(provider, "kullanılamıyor")
    quotas = usage()
    print("Neon oturumu:", "açık" if quotas else "doğrulanamadı")
    for name, pct, until in quotas:
        print("Haftalık" if name.startswith("Weekly") else "Beş saatlik", f"%{pct:g}", datetime.fromtimestamp(until))
    for k, until in db.cooldowns().items():
        print("Beklemede:", k, datetime.fromtimestamp(until))
    return 0


BALLOON = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$tray = New-Object System.Windows.Forms.NotifyIcon
try {
    $tray.Icon = [Drawing.Icon]::new($env:ORK_ICON)
    $tray.add_BalloonTipClicked({
        Start-Process -FilePath $env:ORK_PYTHON -WorkingDirectory $env:ORK_REPO -WindowStyle Hidden -ArgumentList '-m','ork','sahne','--ac',$env:ORK_RUN
        $tray.Visible = $false
    })
    $tray.Visible = $true
    $tray.ShowBalloonTip(60000, $env:ORK_TITLE, $env:ORK_BODY, [Windows.Forms.ToolTipIcon]::Info)
    $clock = [Diagnostics.Stopwatch]::StartNew()
    while ($tray.Visible -and $clock.ElapsedMilliseconds -lt 60000) {
        [Windows.Forms.Application]::DoEvents()
        Start-Sleep -Milliseconds 100
    }
} finally { $tray.Dispose() }
"""


def notify(cfg, project_name, run_dict):
    if os.name != "nt" or not cfg.get("notify", True):
        return
    try:
        titles = dict(basarili="Bitti", basarisiz="Başarısız", cakisma="Çakışma",
                      bekliyor="Durduruldu" if run_dict.get("stopped") else
                      "İnternet bekliyor" if run_dict.get("waiting") == "network" else
                      "Kota bekliyor" if run_dict.get("waiting") else "Bekliyor")
        repo = Path(__file__).resolve().parents[1]
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        env = dict(launcher_env(), ORK_TITLE=titles[run_dict["status"]],
                   ORK_BODY=f"{project_name}: {run_dict['request'][:100]}", ORK_RUN=run_dict["id"],
                   ORK_PYTHON=str(pythonw) if pythonw.is_file() else sys.executable,
                   ORK_REPO=str(repo), ORK_ICON=str(repo / "ork/web/orkestra.ico"))
        exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        sp.Popen([str(exe), "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", BALLOON],
                 cwd=repo, env=env, creationflags=sp.CREATE_NO_WINDOW | sp.CREATE_NEW_PROCESS_GROUP,
                 stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    except Exception:
        pass  # Desktop integration must never affect the run result.


def execute(job, cfg, project):
    # A stop request that arrived too late must not stop the next attempt.
    (job.g.root / ".orkestra/stop").unlink(missing_ok=True)
    job.db.event(job.rid, "Başlatıldı")
    if os.environ.pop("ORK_SCENE_STARTUP", None):
        print(job.rid, flush=True)
        sys.stdout = sys.stderr
    result = job.execute()
    notify(cfg, project, result)
    return result


def dispatch(g, db, args):
    cmd = args.request
    cfg = config(g.root)
    if cmd == "init":
        print("Proje hazır:", g.root)
        return 0
    if cmd in ("durum", "rapor", "uygula", "geri-al", "devam"):
        if cmd in ("uygula", "geri-al") and not args.id:
            raise ValueError("Çalışma kimliği gerekli")
        r = db.get(args.id)
        g.bind(r["id"])
        if cmd == "devam":
            if r["status"] not in ("bekliyor", "basarisiz") or r["phase"] == "done":
                raise ValueError("Sürdürülebilir bir çalışma yok")
            if r["status"] == "basarisiz":
                r.update(fixes=0, failures={}, status="bekliyor")
                if r["issues"]:
                    r["issues"].pop()  # The previous failure remains in events.
                db.save(r)
            r = execute(Engine(g, db, cfg, r), cfg, g.root.name)
        elif cmd in ("uygula", "geri-al"):
            undo = cmd == "geri-al"
            if r["phase"] != "done" or undo != r["applied"]:
                raise ValueError("Bu çalışmada işlem yapılamaz")
            try:
                conflicts = g.apply(undo)
                r.update(status="cakisma" if conflicts else "basarili", conflicts=conflicts)
                if not conflicts:
                    r.update(applied=not undo, undone=undo)
                db.save(r)
            finally:
                g.cleanup()
    else:
        if cmd is None:
            cmd = args.text
        if args.id:
            raise ValueError("İsteği tırnak içinde yazın")
        plan = None
        if args.plan:
            plan = json.loads(args.plan.read_text("utf-8-sig"))
        elif args.tur:
            plan = dict(summary=cmd, needs_architect=False, question="", tasks=[
                dict(id="1", title=cmd, prompt=cmd, kind=KINDS[args.tur], files=[], deps=[])])
        job = Engine.new(g, db, cfg, cmd, plan, cfg["review"] and not args.incelemesiz,
                         args.skill, args.skillsiz)
        r = execute(job, cfg, g.root.name)
    return report(g, db, r)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = Parser(prog="ork", allow_abbrev=False)
    parser.add_argument("request", metavar="istek", nargs="?")
    parser.add_argument("--stdin", action="store_true")
    parser.add_argument("--ac")
    parser.add_argument("id", nargs="?")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--plan", type=Path)
    group.add_argument("--tur", choices=KINDS)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--skill", action="append", default=[], metavar="AD")
    group.add_argument("--skillsiz", action="store_true")
    parser.add_argument("--incelemesiz", action="store_true")
    parser.add_argument("--canli", action="store_true")
    parser.add_argument("--kisayol", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.stdin == (args.request is not None):
            parser.error("istek")
        if args.stdin:
            args.text = sys.stdin.buffer.read().decode("utf-8")
            if not args.text.strip():
                raise ValueError("İstek gerekli")
        if args.request == "sahne":
            from .scene import run_scene
            if args.ac is not None and (args.kisayol or not re.fullmatch("[0-9a-f]{12}", args.ac)):
                raise ValueError("Geçersiz çalışma kimliği")
            return run_scene(shortcut=args.kisayol, run_id=args.ac)
        if args.kisayol or args.ac is not None:
            parser.error("--kisayol")
        home().mkdir(parents=True, exist_ok=True)
        if args.request == "skill":
            if not args.id:
                raise ValueError("Beceri araması için metin gerekli")
            cwd = Path.cwd()
            root = next((p for p in (cwd, *cwd.parents) if (p/".git").exists()), cwd)
            matches = list(skills.ranked(skills.index(config(root)), args.id))
            for s, score, _ in matches:
                print(f"{s.name} ({score:.2f})", " ".join(s.description.split())[:120])
            if not matches:
                print("Uygun beceri bulunamadı.")
            return 0
        if args.request == "kontrol":  # Diagnostics must not turn the current folder into a project.
            (home()/".orkestra").mkdir(exist_ok=True)
            db = Store(home())
            with locked(db.path):
                return control(db, config(home()), args.canli)
        with tempfile.TemporaryDirectory(dir=home()) as tmp:
            g = Git(Path.cwd(), Path(tmp), args.request not in ("durum", "rapor", "devam", "uygula", "geri-al"))
            db = Store(g.root)
            if args.request in ("durum", "rapor"):
                return dispatch(g, db, args)
            with locked(db.path):
                return dispatch(g, db, args)
    except KeyboardInterrupt:
        print("Çalışma kesildi", file=sys.stderr)
    except Exception as e:
        print("Hata:", e, file=sys.stderr)
    return 1
