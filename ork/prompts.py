import json
import re
from pathlib import Path

from .lang import STATUS, t

CODE = set("code backend frontend ui db refactor bugfix integration optimization".split())
READ = {"research", "analysis"}
KINDS = CODE | READ | {"test", "docs", "visual", "3d"}
RULES = ("Work only in cwd. No git writes, no secrets. Add dependencies only if necessary. "
         "node_modules may link to the user's real folder. Never install into it or change it. "
         "For dependencies change only manifest and lock (npm install --package-lock-only --ignore-scripts). "
         "Never weaken tests. Batch reads and edits into few tool calls. Quick verification only, ork runs checks. "
         # Codex loads the user's global AGENTS.md even with --ignore-user-config.
         "You are the worker: do all of it yourself. Personal instructions about delegating to other agents, models or "
         "skills do not apply here. If the sandbox cannot start an interpreter or tool, do not look for another one: "
         "finish without it and say so. Final <=10 lines.")
MEMORY = ("AGENTS.md", "GEMINI.md", "CLAUDE.md", "PROJECT.md", "DECISIONS.md", "TASKS.md")
LOCKS = ["*.lock", "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "go.sum", "Cargo.lock"]


def model_json(text):
    if not isinstance(text, str):
        raise ValueError("Missing JSON")
    fence = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", text, re.I | re.S)
    if fence:
        text = fence[1]
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        obj = json.loads(text[text.find("{"):text.rfind("}") + 1])
    if not isinstance(obj, dict):
        raise ValueError("Expected one JSON object")
    return obj


def validate(plan):
    tasks = plan["tasks"]
    if not isinstance(tasks, list) or not tasks or not isinstance(plan["summary"], str):
        raise ValueError("Expected summary and nonempty tasks")
    if not isinstance(plan.setdefault("contract", ""), str):
        raise ValueError("Invalid contract")
    if type(plan.get("needs_architect", False)) is not bool or not isinstance(plan.get("question", ""), str):
        raise ValueError("Invalid architect fields")
    ids = set()
    for t in tasks:
        i = t["id"] = str(t["id"])
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,50}", i) or i.lower() in ids:
            raise ValueError("Invalid or duplicate id")
        ids.add(i.lower())
        if t["kind"] not in KINDS:
            raise ValueError("Invalid kind")
        if not isinstance(t["files"], list) or not isinstance(t["deps"], list) or \
                not isinstance(t.get("skills", []), list) or not all(
                isinstance(s, str) for s in [t["title"], t["prompt"], *t["files"], *t.get("skills", [])]):
            raise ValueError("Invalid task fields")
        t["deps"] = list(map(str, t["deps"]))
    done = set()
    while len(done) < len(tasks):
        ready = {t["id"] for t in tasks if set(t["deps"]) <= done} - done
        if not ready:
            raise ValueError("Unknown dependency or cycle")
        done.update(ready)
    return plan


def overlap(a, b):
    def prefix(x):
        return re.split(r"[*?\[]", x.replace("\\", "/").casefold().removeprefix("./"))[0]
    return not a or not b or any(prefix(x).startswith(prefix(y)) or prefix(y).startswith(prefix(x))
                                 for x in a for y in b)


def repo_map(g, db):
    lines = []
    for entry in g.git(g.int, "ls-files", "--stage", "-z").split("\0"):
        if not entry:
            continue
        metadata, name = entry.split("\t", 1)
        mode, sha, _ = metadata.split()
        if not mode.startswith("100") or any(Path(name).match(x) for x in [*LOCKS, "*.min.*"]):
            continue
        key = "map:" + sha
        info = db.cache(key)
        if info is None:
            p = g.int / name
            size = p.stat().st_size
            with p.open("rb") as f:
                chunk = f.read(64000)
            symbols = re.findall(r"^(?:(?:export|public|async|default) )*"
                                 r"(?:def|class|function|interface|struct|func|fn|type|const) (\w+)",
                                 chunk.decode("utf8", "replace"), re.M)
            info = "" if b"\0" in chunk else f"{size} " + " ".join(symbols[:30])
            db.cache(key, info)
        if info:
            lines.append(name + " " + info)
        if sum(map(len, lines)) >= 12000:
            break
    return "\n".join(lines)[:12000]


def planner(request, files, candidates=""):
    return """Read only. Return strict JSON only. Turkish summary and titles.
{summary,contract,needs_architect:boolean,question,tasks:[{id,title,kind,prompt,files:[globs],deps:[ids],skills:[names]}]}
Optional skills: from all names, choose every one that materially improves each task, as many as needed.
Skip merely overlapping or loosely related skills. An empty list is fine.
Fewest tasks (usually 1-3). Merge related work. Split only for parallelism or different skills.
Tasks without deps run at the same time, so use deps only when a task must read another's finished code.
contract: exact shared interface in <=250 words when tasks touch each other: file paths, signatures, return and error types,
CLI arguments, data shapes. Every task receives it. Empty string for a single task.
Code writes implementation. For testable behavior add independent tests from requirements as a test task.
New code: tests rely on contract, no deps. Tests of existing internals that the code task changes: depend on code.
needs_architect only for new multi-component architecture, major architecture change or critical irreversible decision.
Kinds: """ + ", ".join(sorted(KINDS)) + "\nRequest: " + request + "\nSkills:\n" + candidates + "\nFiles:\n" + files


def contract(r):
    text = (r.get("plan") or {}).get("contract", "")
    return "Contract (follow exactly; other parts may be written at the same time, so never create or stub " \
        "files outside yours; until merged their imports fail, that is expected): " + text + "\n" if text else ""


def task(r, t, deps):
    return (f"Request: {r['summary']}\nTask: {t['title']} ({t['kind']})\n{t['prompt']}\n"
            f"Files: {', '.join(t['files'])}\nDecisions: {r.get('decision','')}\n{contract(r)}"
            f"Dependencies: {deps}\n" + ("Read only. " if t["kind"] in READ else "") + RULES)


def memory(g, db, r):
    files = {"AGENTS.md": t("Yalnızca görev kapsamını değiştir. Gizli bilgileri paylaşma.\n"
                            "Testleri zayıflatma. Git yazma işlemlerini ork yönetir.\n",
                            "Change only what the task covers. Do not share secrets.\n"
                            "Do not weaken tests. ork handles Git writes.\n"),
             "GEMINI.md": t("AGENTS.md kurallarını uygula.\nTest, araştırma ve belge görevlerine odaklan.\n",
                            "Follow the rules in AGENTS.md.\nFocus on test, research and documentation tasks.\n"),
             "CLAUDE.md": t("AGENTS.md kurallarını uygula.\nMimari karar ve inceleme desteği ver.\n",
                            "Follow the rules in AGENTS.md.\nSupport architecture decisions and reviews.\n"),
             "PROJECT.md": t("# Proje", "# Project") + "\n\n" + r["summary"] + "\n",
             "DECISIONS.md": t("# Kararlar\n", "# Decisions\n"), "TASKS.md": t("# Görevler\n", "# Tasks\n")}
    for name, content in files.items():
        p = g.int / name
        if not p.exists() and not p.is_symlink() and not (g.root / name).exists():
            with p.open("x", encoding="utf8") as f:
                f.write(content)
    p = g.int / "TASKS.md"
    if p.is_file() and not p.is_symlink():
        start, end = b"<!-- ork:start -->", b"<!-- ork:end -->"
        data = p.read_bytes()
        rows = db.sql("SELECT data,status FROM tasks ORDER BY rowid DESC LIMIT 10")
        lines = [f"- {json.loads(d)['title'].splitlines()[0] if json.loads(d)['title'] else '?'} ({t(s, STATUS.get(s, s))})"
                 for d, s in rows]
        block = b"\n" + "\n".join(lines).replace("<!--", "").encode() + b"\n"
        if start not in data and end not in data:
            data += b"\n" + start + end + b"\n"
        if data.count(start) == data.count(end) == 1 and data.index(start) < data.index(end):
            p.write_bytes(data.split(start)[0] + start + block + end + data.split(end)[1])
    g.commit(g.int, "ork memory")
