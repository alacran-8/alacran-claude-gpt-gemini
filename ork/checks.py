import hashlib
import json
import os
import re
import shutil
import subprocess as sp
import sys
from collections import Counter
from pathlib import Path

from .lang import t
from .config import run
from .gitops import detach, junctions

NPM = "npm.cmd" if os.name == "nt" else "npm"


FAILURE = r"error|fail|traceback|assert|exception|panic"
KNOWN = "önceden kırık"  # Stored value: every failure already existed before the run.


def result_label(value):
    if value == KNOWN:
        return t("başarısız, bu işten önce de böyleydi", "failed, already failing before this run")
    labels = {"çalıştırılmadı": "not run", "geçti": "passed", "başarısız": "failed", "test yok": "no tests"}
    return t(value, labels.get(value, value))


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
        pytest = any(Path(n).name in ("conftest.py", "pytest.ini", ".pytest.ini") for n in names) or \
            "pytest" in settings or any(n.endswith(".py") and (p/n).is_file() and
            re.search(rb"^\s*(?:from|import)\s+pytest\b|^(?:async )?def test_\w+\(", (p/n).read_bytes()[:64000], re.M)
            for n in names)
        if pytest:
            # Missing pytest must fail in the same interpreter that runs the checks.
            yield [sys.executable, "-m", "pytest"]
        else:
            discover = [sys.executable, "-m", "unittest", "discover"]
            yield discover
            if (p/"tests").is_dir() and not (p/"tests/__init__.py").exists():
                yield [*discover, "-s", "tests"]
    has_test = False
    if (p/"package.json").is_file():
        scripts = json.loads((p/"package.json").read_text("utf-8-sig")).get("scripts", {})
        for name in ("lint", "typecheck", "build", "test"):
            if name in scripts and "no test specified" not in scripts[name].lower():
                yield [NPM, "run", name]
                has_test |= name == "test"
    if not has_test and any(n.endswith((".test.js", ".test.mjs")) for n in names):
        yield ["node", "--test"]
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
        if re.search(FAILURE, line, re.I):
            keep.update(range(max(i-2, 0), min(i+3, len(lines))))
    return "\n".join(dict.fromkeys(lines[i] for i in sorted(keep)))[-4000:]


def signature(text):
    normalized = re.sub(r"(?:[A-Za-z]:)?[/\\][^\s]+|\d+(?:[.:]\d+)*", "#", text)
    return hashlib.sha256(normalized.encode()).hexdigest()


def failures(output):
    """Failure lines without numbers that change between runs. Names keep their digits: test_1 is not test_2."""
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]|[\s,|]*\b\d+ (?:passed|warnings?)\b", "", output)
    text = re.sub(r"0x[0-9a-fA-F]+|(?<![\w\[])\d+(?:\.\d+)*", "#", text)
    return [line.strip() for line in text.splitlines() if re.search(FAILURE, line, re.I)]


def baseline(g, providers):
    """Failures of the user's own files. The integration worktree must hold the base revision."""
    found = {}
    try:
        for cmd in commands(g, providers.cfg):
            code, output, comparable, empty = execute(cmd, g, providers, "baseline")
            if code and comparable and not empty and failures(output):
                found[" ".join(cmd)] = dict(lines=failures(output), text=excerpt(output)[-1500:])
        return found
    finally:
        detach(g.int)


def execute(cmd, g, providers, log="check"):
    argv = list(cmd)
    if argv[0] in ("python", "python3"):
        argv[0] = sys.executable
    comparable = True
    try:
        code, out, err = run(argv, g.int, providers.cfg["check_timeout"], CI="1")
        output = out + "\n" + err
    except (OSError, sp.TimeoutExpired) as e:
        code, output, comparable = 1, str(e), False
    providers.log(log, " ".join(cmd) + "\n" + output)
    empty = (code in (0, 5) and re.search(r"Ran 0 tests\b", output)) or \
        (code == 5 and any(Path(s).stem == "pytest" for s in cmd)) or \
        (not code and cmd == ["node", "--test"] and "# tests 0" in output)
    return code, output, comparable, empty


def check(g, providers, known=None):
    results = []
    unittest_found = None
    try:
        for cmd in commands(g, providers.cfg):
            code, output, comparable, empty = execute(cmd, g, providers)
            label = " ".join(cmd)
            if "unittest" in cmd and "discover" in cmd and (not code or empty):
                unittest_found = bool(unittest_found) or not empty
                continue
            old = (known or {}).get(label)
            now = failures(output)
            if code and not empty and comparable and old and now and Counter(now) <= Counter(old["lines"]):
                results.append(KNOWN)
                continue
            results.append("test yok" if empty else "başarısız" if code else "geçti")
            if code and not empty:
                return "başarısız", (label[:500] + "\n" + excerpt(output))[:4000]
        if unittest_found is not None:
            results.append("geçti" if unittest_found else "test yok")
        if KNOWN in results:
            return KNOWN, ""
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
