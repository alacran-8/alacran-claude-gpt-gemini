import os
import re
import shutil
import stat
import subprocess as sp
import tempfile
import time
from pathlib import Path

from .lang import t
from .config import environment, home, TEXT

IGNORE = """.env
.env.*
!.env.example
*.pem
*.key
id_rsa*
node_modules/
.venv/
__pycache__/
dist-cache/
.cache/
.pytest_cache/
.ruff_cache/
.orkestra/
.ork-brief.md
.ork-skills
"""
DEPS = ("node_modules", ".venv")
MANIFEST = {"package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "npm-shrinkwrap.json"}


def link(p):
    return p.is_symlink() or (os.name == "nt" and os.path.lexists(p)
        and bool(p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def excluded(name):
    *dirs, file = name.lower().split("/")
    return (any(d in (*DEPS, ".orkestra", ".ork-skills", "__pycache__", "dist-cache") for d in dirs)
            or file in (".env", ".ork-brief.md", ".orkestra", ".ork-skills", *DEPS)
            or file.startswith(".env.") and file != ".env.example"
            or file.startswith("id_rsa") or file.endswith((".pem", ".key")))


def detach(path):
    for name in DEPS:
        p = path / name
        if link(p):
            if os.name == "nt" and not p.is_symlink():
                os.rmdir(p)
            else:
                p.unlink()


def detach_nested(path):
    if os.name != "nt":
        return
    for directory, dirs, _ in os.walk(path, onerror=raise_walk_error):
        for name in dirs[:]:
            sub = Path(directory) / name
            if link(sub):
                dirs.remove(name)
                if not sub.is_symlink():
                    os.rmdir(sub)


def raise_walk_error(error):
    raise error


def junctions(root, path):
    for name in DEPS:
        src, dst = root / name, path / name
        if src.is_dir() and not os.path.lexists(dst):
            if os.name == "nt":
                if re.search(r'[%!&|<>^"\r\n]', str(src) + str(dst)):
                    raise ValueError(t("Bağlantı yolu güvenli değil", "Unsafe link path"))
                sp.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(dst), str(src)],
                       check=True, capture_output=True, **TEXT)
            else:
                dst.symlink_to(src, target_is_directory=True)


class Git:
    def __init__(self, cwd, scratch, init=True):
        hooks = scratch / "empty"
        hooks.mkdir()
        excludes = scratch / "exclude"
        self.args = ["git", "-c", "user.name=ork", "-c", "user.email=ork@localhost",
                     "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={hooks.as_posix()}",
                     "-c", f"core.excludesFile={excludes.as_posix()}", "-c", "core.fsmonitor=false",
                     "-c", "rerere.enabled=false"]
        old = sp.run(["git", "config", "--global", "--path", "--get", "core.excludesFile"],
                     cwd=cwd, capture_output=True, env=environment(), **TEXT).stdout.strip()
        source = Path(old) if old else Path(os.getenv("XDG_CONFIG_HOME", Path.home()/".config"))/"git/ignore"
        try:
            prior = source.read_bytes()
        except FileNotFoundError:
            prior = b""
        excludes.write_bytes(prior + b"\n" + IGNORE.encode())
        root = self.git(cwd, "rev-parse", "--show-toplevel", optional=True)
        self.root = p = Path(root or cwd).resolve()
        temp = Path(tempfile.gettempdir()).resolve()
        if p in (temp, *temp.parents, Path.home().resolve(), home()) or p == p.parent or home() in p.parents:
            raise ValueError(t("Bu dizinde çalışılamaz", "Cannot work in this directory"))
        if p in home().parents and not home().is_relative_to(p / ".orkestra"):
            raise ValueError(t("ORK_HOME proje dışında olmalı", "ORK_HOME must be outside the project"))
        if not root:
            if p.name in ("Desktop", "Documents", "Downloads", "Masaüstü", "Belgeler") and \
                    Path.home().resolve() in p.parents:
                raise ValueError(t("Önce proje için ayrı bir klasör açın",
                                   "Create a separate folder for the project first"))
            if not init or any(os.path.lexists(d / ".git") for d in [p, *p.parents]) or \
                    self.git(p, "rev-parse", "--is-bare-repository", optional=True):
                raise ValueError(t("Git deposu açılamadı", "Could not open the Git repository"))
            self.git(p, "init")
            if not os.path.lexists(p / ".gitignore"):
                (p / ".gitignore").write_text("node_modules\ndist\nbuild\n.venv\n__pycache__\n.env\n")
        state = p / ".orkestra"
        if any(link(state / n) for n in ("", "runs", "state.db", "lock", ".gitignore")):
            raise ValueError(t("Güvenli olmayan durum dizini", "Unsafe state directory"))
        state.mkdir(exist_ok=True)
        if not os.path.lexists(state / ".gitignore"):
            (state / ".gitignore").write_text("*\n")

    def git(self, cwd, *args, optional=False, data=None, **env):
        proc = sp.run([*self.args, *args], cwd=cwd, env=environment() | env,
                      capture_output=True, input=data)
        if proc.returncode:
            if optional:
                return ""
            raise RuntimeError(t("Git hatası: ", "Git error: ") + proc.stderr.decode("utf8", "replace")[-500:])
        return proc.stdout.decode("utf8", "strict" if "-z" in args else "replace").rstrip("\n")

    def bind(self, rid):
        if not re.fullmatch(r"[\w-]+", rid):
            raise ValueError(t("Geçersiz çalışma kimliği", "Invalid run ID"))
        self.ref = "refs/ork/" + rid + "/"
        self.folder = home() / "wt" / rid
        if self.folder.resolve() != self.folder:
            raise ValueError(t("Güvenli olmayan çalışma dizini", "Unsafe working directory"))
        self.int = self.folder / "int"

    def stage(self, p, **env):
        self.git(p, "add", "-u", **env)
        # Ignore rules do not affect tracked or force-added files.
        staged = self.git(p, "ls-files", "-z", "--", ":(icase,glob)**/.ork-skills",
                          ":(icase,glob)**/.ork-skills/**", **env)
        if staged:
            self.git(p, "update-index", "--force-remove", "-z", "--stdin", data=staged.encode(), **env)
        names = self.git(p, "ls-files", "--others", "--exclude-standard", "-z", **env)
        paths = [n for n in names.split("\0") if n and not excluded(n)]
        if paths:
            self.git(p, "--literal-pathspecs", "add", "--pathspec-from-file=-", "--pathspec-file-nul",
                     data=("\0".join(paths) + "\0").encode(), **env)
        return self.git(p, "write-tree", **env)

    def snapshot(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        head = self.git(self.root, "rev-parse", "--verify", "HEAD", optional=True)
        with tempfile.TemporaryDirectory(dir=self.folder, ignore_cleanup_errors=True) as tmp:
            env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
            if head:
                self.git(self.root, "read-tree", head, **env)
            tree = self.stage(self.root, **env)
        parents = ["-p", head] if head else []
        base = self.git(self.root, "commit-tree", tree, *parents, "-m", "ork base")
        for name in ("base", "result"):
            self.git(self.root, "update-ref", self.ref + name, base)

    def remove(self, p):
        if p.parent != self.folder or link(p) or self.folder.resolve() != self.folder:
            raise ValueError(t("Geçersiz çalışma ağacı", "Invalid worktree"))
        for i in range(8):
            try:
                if p.exists():
                    detach(p)
                    detach_nested(p)
                    if i:
                        # A failed "worktree remove" may already have unregistered the folder.
                        shutil.rmtree(p)
                        self.git(self.root, "worktree", "prune")
                    else:
                        self.git(self.root, "worktree", "remove", "--force", str(p))
                return
            except (OSError, RuntimeError):
                if i == 7:
                    raise
                time.sleep(.2 * (i+1))

    def checkout(self, p, rev="result", deps=True):
        self.folder.mkdir(parents=True, exist_ok=True)
        self.remove(p)
        self.git(self.root, "worktree", "add", "--detach", str(p), self.ref + rev)
        if deps and any((self.root / d).is_dir() for d in DEPS) and not self.manifest(p):
            junctions(self.root, p)
        return p

    def manifest(self, p):
        return bool(self.git(p, "diff", "--name-only", self.ref+"base", "HEAD", "--", *MANIFEST))

    def cleanup(self):
        if not self.folder.exists():
            return
        for p in self.folder.iterdir():
            if re.fullmatch(r"int|read|t[\w.-]+", p.name) and p.is_dir() and (p/".git").is_file():
                self.remove(p)
        try:
            self.folder.rmdir()
        except OSError:
            pass

    def publish(self):
        self.git(self.int, "update-ref", self.ref+"result", "HEAD")

    def commit(self, p, title, guard=None):
        detach(p)
        detach_nested(p)
        tree = self.stage(p)
        if tree == self.git(p, "rev-parse", "HEAD^{tree}"):
            return False
        if guard:
            guard(self, p)
        self.git(p, "commit", "-m", title)
        if p == self.int:
            self.publish()
        return True

    def merge(self, p):
        sha = self.git(p, "rev-parse", "HEAD")
        detach(self.int)
        try:
            self.git(self.int, "cherry-pick", sha)
        except RuntimeError:
            self.git(self.int, "cherry-pick", "--abort")
            return False
        self.publish()
        return True

    def changes(self):
        raw = self.git(self.root, "diff", "--raw", "--no-abbrev", "--no-renames", "-z",
                       self.ref+"base", self.ref+"result").split("\0")
        return {n: info[1:].split()[:4] for info, n in zip(raw[::2], raw[1::2])}

    def safe(self, name):
        path = self.root / name
        if not path.is_relative_to(self.root) or ".." in path.parts or excluded(name):
            return False
        for p in (path, *path.parents):
            if p == self.root:
                break
            if link(p) or (p != path and p.exists() and not p.is_dir()):
                return False
        return not path.exists() or path.is_file()

    def apply(self, undo=False):
        changes = self.changes()
        pending, conflicts = [], []
        src = self.checkout(self.int, "base" if undo else "result", deps=False)

        def digest(name, path, length):
            if not self.safe(name):
                return None
            return self.git(self.root, "hash-object", "--path="+name, "--", str(path)) \
                if path.exists() else "0"*length

        for name, (a, b, old, new) in changes.items():
            if undo:
                old, new, a, b = new, old, b, a
            if not self.safe(name) or {a, b} - {"000000", "100644", "100755"}:
                conflicts.append(name)
                continue
            path = self.root / name
            current = digest(name, path, len(old))
            if current == new and (old != new or a == b):
                continue
            if current != old:
                conflicts.append(name)
            else:
                pending.append((name, b, current))
        if conflicts:
            return conflicts
        # Stage all copies first. Keep original bytes until every replacement succeeds.
        stage = Path(tempfile.mkdtemp(prefix="apply-", dir=self.root/".orkestra"))
        moved, installed = [], {}
        try:
            for i, (name, mode, _) in enumerate(pending):
                if mode != "000000":
                    shutil.copy2(src/name, stage/str(i))
            for i, (name, mode, old) in enumerate(pending):
                target, backup = self.root/name, stage/f"{i}.orig"
                if digest(name, target, len(old)) != old:
                    raise FileExistsError(name)
                target.parent.mkdir(parents=True, exist_ok=True)
                if old.strip("0"):
                    target.rename(backup)
                moved.append((target, backup))
                if backup.exists() and digest(name, backup, len(old)) != old:
                    raise FileExistsError(name)
                if mode != "000000":
                    self.install(stage/str(i), target)
                    installed[target] = target.stat()
        except BaseException as error:
            for target, backup in reversed(moved):
                if target in installed and target.exists():
                    before, now = installed[target], target.stat()
                    if os.path.samestat(before, now) and before.st_mtime_ns == now.st_mtime_ns:
                        target.unlink()
                if backup.exists():
                    if os.path.lexists(target):
                        raise RuntimeError(t(f"Özgün dosyalar korundu: {stage}",
                                             f"Original files preserved at {stage}")) from error
                    self.install(backup, target)
            shutil.rmtree(stage)
            if isinstance(error, FileExistsError):
                return [name]
            raise
        shutil.rmtree(stage)
        return []

    @staticmethod
    def install(source, target):
        if os.name == "nt":
            source.rename(target)  # Windows refuses to replace an existing destination.
        else:
            os.link(source, target)
