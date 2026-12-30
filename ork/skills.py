import json
import math
import os
import re
import shutil
import tempfile
import unicodedata
from collections import Counter
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from .lang import t
from .config import home
from .gitops import link

SKIP = {".trash", "marketplaces", "node_modules", ".git"}
MEDIA = {".mp4", ".mov", ".webm", ".mp3", ".wav", ".zip"}
MB = 1024 ** 2


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    path: Path
    size: int


def metadata(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    fields = {}
    for i, line in enumerate(lines[1:], 1):
        if line == "---":
            return fields
        match = re.match(r"^(name|description):\s*(.*)$", line)
        if not match:
            continue
        key, value = match.groups()
        value = value.strip()
        if re.fullmatch(r"[>|][-+]?", value):
            block = []
            for part in lines[i+1:]:
                if part and not part[0].isspace():
                    break
                block.append(part.strip())
            value = ("\n" if value[0] == "|" else " ").join(block).strip()
        elif value.startswith(("'", '"')):
            if len(value) < 2 or value[-1] != value[0]:
                return {}
            value = value[1:-1].replace("''", "'").replace('\\"', '"')
        fields[key] = value
    return {}


def read_dict(path):
    with suppress(OSError, ValueError, RecursionError):
        if not safe(path):
            return {}
        data = json.loads(path.read_text("utf-8-sig"))
        if isinstance(data, dict):
            return data
    return {}


def safe(path):
    return not any(p.name.lower() in SKIP or link(p) for p in (*reversed(path.parents), path))


def sources(root):
    yield root / "skills", False
    enabled = read_dict(root / "settings.json").get("enabledPlugins")
    plugins = read_dict(root / "plugins/installed_plugins.json").get("plugins")
    if isinstance(enabled, dict) and isinstance(plugins, dict):
        for key, active in enabled.items():
            entries = plugins.get(key)
            if active is True and isinstance(entries, list):
                for entry in entries:
                    path = entry.get("installPath") if isinstance(entry, dict) else None
                    if isinstance(path, str) and path and "\0" not in path:
                        yield root / path, True
    yield root / "plugins/synced", True


def manifests(base, recursive):
    with suppress(OSError, ValueError):
        if not safe(base):
            return
        for folder, dirs, files in os.walk(base):
            p = Path(folder)
            dirs[:] = sorted(d for d in dirs if d.lower() not in SKIP and not link(p/d)
                             and (recursive or p == base))
            if (recursive or p != base) and "SKILL.md" in files and not link(p/"SKILL.md"):
                yield p/"SKILL.md"


def valid_name(name):
    return isinstance(name, str) and re.fullmatch(r"[\w-]+(?:\.[\w-]+)*", name) and not re.fullmatch(
        r"(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", name)


def index(cfg):
    root = Path(os.getenv("ORK_CLAUDE_HOME") or Path.home()/".claude").absolute()
    cache = home() / "skills.json"
    old, current, result = read_dict(cache), {}, {}
    for base, recursive in sources(root):
        for path in manifests(base, recursive):
            with suppress(OSError, ValueError):
                st = path.stat()
                key = f"{path}:{st.st_mtime_ns}:{st.st_size}"
                fields = old.get(key)
                if not isinstance(fields, dict):
                    fields = metadata(path.read_text("utf-8-sig"))
                name, desc = fields.get("name", path.parent.name), fields.get("description")
                if not valid_name(name) or not isinstance(desc, str) or not desc:
                    continue
                current[key] = dict(name=name, description=desc)
                if not any(fnmatchcase(name.casefold(), pat.casefold()) for pat in cfg["skills_exclude"]):
                    result.setdefault(name.casefold(), Skill(name, desc, path, st.st_size))
    if old != current and not home().is_relative_to(root):
        with suppress(OSError):
            home().mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=home(), ignore_cleanup_errors=True) as tmp:
                temp = Path(tmp)/"index"
                temp.write_text(json.dumps(current), encoding="utf8")
                os.replace(temp, cache)
    return result


STOP = set("""a an the in of to and or as is with for from on by use using this that when can
    create make build add update file files project code work skill skills help new please any user
    ve veya bir ile bu icin de da yap ekle yaz olustur kullan kullanarak proje dosya kod yeni lutfen""".split())
GUESSES = 5  # Limit for keyword guesses only. The planner and --skill may choose any number.
SYN = {"arayuz": "ui design frontend", "tasarim": "ui design frontend", "hata": "debug bug debugging",
       "guvenlik": "security", "test": "testing tests", "animasyon": "animation",
       "grafik": "chart charts dataviz", "sunum": "slides pptx presentation", "belge": "docs documentation",
       "veritabani": "database", "performans": "performance optimization"}


def fold(text):
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold().replace("ı", "i"))
                   if not unicodedata.combining(c))


def words(text):
    return set(re.findall(r"[^\W_]+", fold(text))) - STOP


def alternatives(word):
    for key, extra in SYN.items():
        if word.startswith(key) and word[len(key):] in ("", "i", "u", "yi", "yu", "si", "ini", "unu",
                "lar", "ler", "lari", "leri", "ni", "de", "da", "nda", "nde"):
            return {word, key, *extra.split()}
    return {word}


def ranked(catalog, text, auto=False):
    query = [alternatives(w) for w in sorted(words(text))]
    docs = [(s, words(s.name), words(s.description)) for s in catalog.values()]
    freq = Counter(w for _, name, desc in docs for w in name | desc)
    matches = []
    request = fold(text)
    for s, name, desc in docs:
        # Bare one-word names such as "design" are ordinary words; they need a slash to count as a command.
        slash = "/?" if "-" in s.name else "/"
        explicit = bool(re.search(r"(?<![\w-])" + slash + re.escape(fold(s.name)) + r"(?![\w-])", request))
        # A single request word contributes once, even if several synonyms match.
        score = sum(max(((3 if w in name else 1) * (1 + math.log((len(docs)+1)/(freq[w]+1)))
                         for w in group & (name | desc)), default=0) for group in query)
        if explicit or score >= 1.0:
            matches.append((s, score, explicit, desc))
    matches.sort(key=lambda m: (not m[2], -m[1], m[0].name.casefold()))
    best = max((m[1] for m in matches if not m[2]), default=0)
    kept = []
    guesses = 0
    for s, score, explicit, desc in matches:
        if auto and not explicit and (guesses >= GUESSES or score < best * .25 or any(
                len(desc & other) >= .8 * len(desc | other) for other in kept if desc and other)):
            continue
        kept.append(desc)
        guesses += not explicit
        yield s, score, explicit


def select(catalog, text, forced, chosen=None):
    matches = list(ranked(catalog, text, auto=chosen is None))
    names = {n.casefold() for n in chosen or []}
    required = {n.casefold() for n in forced}
    for key in required:
        if key not in catalog:
            raise ValueError(t("Beceri bulunamadı: ", "Skill not found: ") + key)
    selected = [s.name for s, _, explicit in matches
                if chosen is None or explicit or s.name.casefold() in names | required]
    # The planner sees every name, so its choice may lie outside the keyword matches.
    return list(dict.fromkeys(selected + [catalog[n.casefold()].name for n in [*(chosen or []), *forced]
                                          if n.casefold() in catalog]))


def copy_skill(skill, dst):
    src = skill.path.parent
    if not safe(skill.path):
        raise ValueError(t("Güvenli olmayan beceri yolu", "Unsafe skill path"))
    dst.mkdir(parents=True)
    shutil.copyfile(skill.path, dst/"SKILL.md")
    total = (dst/"SKILL.md").stat().st_size
    skipped = False
    for folder, dirs, files in os.walk(src):
        p = Path(folder)
        for d in dirs[:]:
            if d.lower() in SKIP or link(p/d):
                dirs.remove(d)
                skipped = True
        for path in sorted(p/f for f in files):
            if path == skill.path:
                continue
            try:
                if path.name.lower() in SKIP or link(path) or not path.is_file() or path.suffix.lower() in MEDIA:
                    skipped = True
                    continue
                size = path.stat().st_size
                if size > 2*MB or total + size > 15*MB:
                    skipped = True
                    continue
                target = dst/path.relative_to(src)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
                total += size
            except OSError:
                skipped = True
    return skipped


@contextmanager
def deliver(p, selected):
    if not selected:
        yield ""
        return
    folder = p/".ork-skills"
    folder.mkdir()
    try:
        lines = []
        skipped = False
        for skill in selected:
            skipped |= copy_skill(skill, folder/skill.name)
            lines.append(f"Read .ork-skills/{skill.name}/SKILL.md")
        lines.append("Read these before starting and follow each where it fits this task; open its other "
                     "files only when needed. The task, its file scope and the security rules win over "
                     "the skill. Skill tools that exist only in Claude Code are unavailable; use the "
                     "closest local equivalent.")
        if skipped:
            lines.append("Some supporting files were skipped for safety or size limits.")
        yield "\n" + "\n".join(lines)
    finally:
        if link(folder):
            folder.unlink() if folder.is_symlink() else os.rmdir(folder)
        elif folder.is_dir():
            shutil.rmtree(folder)
        else:
            folder.unlink(missing_ok=True)
