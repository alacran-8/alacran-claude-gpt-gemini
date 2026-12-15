import hashlib
import json
import os
import re
import shutil
import subprocess as sp
import sys
from pathlib import Path

from .config import run
from .gitops import detach, junctions, MANIFEST

NPM = "npm.cmd" if os.name == "nt" else "npm"


def commands(g, cfg):
    p = g.int
    detach(p)
    if g.manifest(p):
        if (p/"package.json").is_file():
            yield [NPM, "ci" if any((p/n).exists() for n in ("package-lock.json", "npm-shrinkwrap.json"))
                   else "install"]
    else:
        junctions(g.root, p)
    if cfg["checks"]:
        yield from cfg["checks"]
        return
    names = g.git(p, "ls-files", "-z").split("\0")
    py = [n for n in g.changes() if n.endswith(".py") and (p/n).is_file()]
    if any(n.endswith(".py") for n in names) or (p/"pyproject.toml").exists():
        if py:
            yield [sys.executable, "-m", "compileall", "-q", *("./"+n for n in py)]
        settings = "\n".join((p/n).read_text("utf8", errors="replace") for n in
                             ("pyproject.toml", "setup.cfg", "tox.ini") if (p/n).is_file())
        if ("[tool.ruff" in settings or any((p/n).exists() for n in ("ruff.toml", ".ruff.toml"))) \
                and shutil.which("ruff"):
            yield ["ruff", "check", "."]
        pytest = any(Path(n).name in ("conftest.py", "pytest.ini") for n in names) or \
            "pytest" in settings or any(n.endswith(".py") and (p/n).is_file() and
            re.search(rb"(?:from|import)\s+pytest\b", (p/n).read_bytes()[:64000]) for n in names)
        yield ["pytest"] if pytest and shutil.which("pytest") else [sys.executable, "-m", "unittest", "discover"]
    if (p/"package.json").is_file():
        scripts = json.loads((p/"package.json").read_text("utf-8-sig")).get("scripts", {})
        for name in ("lint", "typecheck", "build", "test"):
            if name in scripts and "no test specified" not in scripts[name].lower():
                yield [NPM, "run", name]
    for marker, cmd in [("Cargo.toml", ["cargo", "test"]), ("go.mod", ["go", "test", "./..."]),
                        ("*.sln", ["dotnet", "test"]), ("*.csproj", ["dotnet", "test"])]:
        if any(p.glob(marker)):
            yield cmd
            if cmd[0] == "dotnet":
                break


def excerpt(output):
    lines = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", output).splitlines()
    keep = set(range(max(0, len(lines) - 8), len(lines)))
    for i, line in enumerate(lines):
        if re.search(r"error|fail|traceback|assert|exception|panic", line, re.I):
            keep.update(range(max(i-2, 0), min(i+3, len(lines))))
    return "\n".join(dict.fromkeys(lines[i] for i in sorted(keep)))[-4000:]


def signature(text):
    normalized = re.sub(r"(?:[A-Za-z]:)?[/\\][^\s]+|\d+(?:[.:]\d+)*", "#", text)
    return hashlib.sha256(normalized.encode()).hexdigest()


def check(g, providers):
    results = []
    try:
        for cmd in commands(g, providers.cfg):
            argv = list(cmd)
            if argv[0] in ("python", "python3"):
                argv[0] = sys.executable
            try:
                code, out, err = run(argv, g.int, providers.cfg["check_timeout"], CI="1")
                output = out + "\n" + err
            except (OSError, sp.TimeoutExpired) as e:
                code, output = 1, str(e)
            label = " ".join(cmd)
            providers.log("check", label + "\n" + output)
            empty = (code in (0, 5) and re.search(r"Ran 0 tests\b", output)) or \
                (code == 5 and any(Path(s).stem == "pytest" for s in cmd))
            results.append("test yok" if empty else "başarısız" if code else "geçti")
            if code and not empty:
                return "başarısız", (label[:500] + "\n" + excerpt(output))[:4000]
        return ("test yok" if "test yok" in results or not results else "geçti"), ""
    finally:
        detach(g.int)


class Weakened(ValueError):
    pass


def guard(g, p):
    files = g.git(p, "diff", "--cached", "--name-only", "--no-renames", "-z").split("\0")
    for name in filter(None, files):
        if not re.search(r"(^|[/._-])(tests?|specs?|__tests__)([/._-]|$)|Test\.", name, re.I):
            continue
        old = g.git(p, "show", "HEAD:"+name, optional=True)
        new = g.git(p, "show", ":"+name, optional=True)
        assertions = r"\b(?:assert\w*|expect|require|should)\b"
        functions = r"""\b(?:def\s+test\w*|func\s+Test\w*|(?:it|test)\s*\(\s*['"][^'"]+)|@Test\b"""
        skips = r"\b(?:skip\w*|xfail|xdescribe|xit)\b|\.only\b"
        def matches(pattern, text):
            return re.findall(pattern, text, re.I)
        if (not (p/name).is_file() or len(matches(assertions, old)) > len(matches(assertions, new))
                or set(matches(functions, old)) - set(matches(functions, new))
                or len(matches(functions, old)) > len(matches(functions, new))
                or len(matches(skips, new)) > len(matches(skips, old))):
            raise Weakened("Test weakened or deleted: " + name)
