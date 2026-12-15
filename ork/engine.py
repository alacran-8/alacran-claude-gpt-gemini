import hashlib
import json
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from datetime import date

from . import checks, prompts
from .config import cancel
from .providers import Providers


class Waiting(Exception):
    pass


class Engine:
    labels = dict(plan="Planlama", tasks="Görevler", check="Kontrol",
                  review="İnceleme", apply="Uygulama", done="Bitti")

    def __init__(self, g, db, cfg, r):
        self.g, self.db, self.cfg, self.r = g, db, cfg, r
        self.rid = r["id"]
        g.bind(self.rid)
        self.api = Providers(db, cfg, self.rid)
        self.mutex = threading.Lock()
        self.stop = threading.Event()
        self.deadline = time.time() + cfg["wait_for_quota_minutes"] * 60

    @classmethod
    def new(cls, g, db, cfg, request, plan, review):
        r = dict(id=uuid.uuid4().hex[:12], request=request, plan=plan, review=review,
                 phase="plan", status="bekliyor", issues=[], tests="çalıştırılmadı", fixes=0)
        obj = cls(g, db, cfg, r)
        g.snapshot()
        db.save(r)
        return obj

    def save(self, **values):
        self.r.update(values)
        self.db.save(self.r)

    def note(self, message):
        self.r["issues"].append(message)
        self.db.event(self.rid, message)

    def available(self, order):
        while not self.stop.is_set():
            cool = self.db.cooldowns()
            if any(k not in cool for k in order):
                return [k for k in order if k not in cool]
            earliest = min(cool[k] for k in order)
            if earliest > self.deadline:
                raise Waiting
            self.stop.wait(max(.1, earliest - time.time()))
        raise Waiting

    def readonly(self, provider, purpose, prompt, effort="medium"):
        if provider in self.db.cooldowns():
            return None
        if provider == "claude":
            res = self.api.call(provider, purpose, prompt, self.g.int)
        else:
            p = self.g.checkout(self.g.folder / "read", deps=False)
            try:
                res = self.api.call(provider, purpose, prompt, p, effort)
            finally:
                self.g.remove(p)
        return res.text if res.ok else None

    def planning(self):
        prompt = prompts.planner(self.r["request"], prompts.repo_map(self.g, self.db))
        attempted = set()
        error = ""
        while True:
            for provider in self.available(["neon", "astra"]):
                if provider in attempted:
                    continue
                for _ in range(2):
                    text = self.readonly(provider, "plan", prompt + error)
                    if text is None:
                        break
                    try:
                        return prompts.validate(json.loads(text))
                    except (ValueError, KeyError, TypeError) as e:
                        error = "\nCorrect invalid plan: " + str(e)[:200]
                if provider not in self.db.cooldowns():
                    attempted.add(provider)
            if attempted:
                raise ValueError("Geçerli plan alınamadı")

    def plan(self):
        r, g = self.r, self.g
        plan = prompts.validate(r["plan"]) if r["plan"] is not None else self.planning()
        research = all(t["kind"] in prompts.READ for t in plan["tasks"])
        self.save(plan=plan, summary=plan["summary"], research=research)
        for t in plan["tasks"]:
            self.db.task(self.rid, {**t, "status": "bekliyor"})
        if plan.get("needs_architect") and "decision" not in r:
            prompt = ("Decide in <=200 Turkish words.\n" + r["request"] + "\n" + plan.get("question", "")
                      + "\n" + "\n".join(t["title"] for t in plan["tasks"])[:2000])
            text = self.readonly("claude", "architecture", prompt) or \
                self.readonly("astra", "architecture", prompt, "high")
            self.save(decision=" ".join((text or "").split()[:200]))
        if r.get("decision") and not research:
            p = g.int / "DECISIONS.md"
            if not p.is_symlink() and (p.exists() or not (g.root/p.name).exists()):
                line = f"\n## {date.today()}\n\n{r['decision']}\n"
                if not p.exists() or line not in p.read_text("utf8"):
                    with p.open("a", encoding="utf8") as f:
                        f.write(line)
                    g.commit(g.int, "ork decision")
        return "tasks"

    def worker(self, t, deps):
        g = self.g
        read = t["kind"] in prompts.READ
        order = ["astra", "neon"] if t["kind"] in prompts.CODE else ["neon", "astra"]
        p = g.folder / ("t" + t["id"])
        prompt = prompts.task(self.r, t, deps)
        attempts = dict.fromkeys(order, 0)
        conflict = False
        advice = None
        while not self.stop.is_set():
            choices = self.available(order)
            provider = next((x for x in choices if attempts[x] < 2), None)
            if provider is None:
                if advice is not None or "astra" not in choices:
                    break
                res = None if "claude" in self.db.cooldowns() else self.api.call(
                    "claude", "advice", "Advise on this failed task:\n"+prompt, p)
                advice = res.text[:1000] if res and res.ok else ""
                prompt += "\nAdvice: " + advice
                provider = "astra"
            with self.mutex:
                g.checkout(p, deps=not read)
            try:
                key = ""
                if read:
                    key = "research:" + hashlib.sha256(prompt.encode()).hexdigest() + \
                        g.git(p, "rev-parse", "HEAD^{tree}")
                text = self.db.cache(key) if read else None
                if text is None:
                    res = self.api.call(provider, "task", prompt, p, t["effort"], read)
                    if not res.ok and res.reset_at:
                        continue
                    attempts[provider] += 1
                    if not res.ok:
                        continue
                    text = res.text
                if read:
                    self.db.cache(key, text)
                    (self.api.logs / f"report-{t['id']}.md").write_text(text, encoding="utf8")
                    lines = 0
                else:
                    if not g.commit(p, "ork task " + t["id"]):
                        self.db.event(self.rid, "Değişiklik yok: " + t["id"])
                        continue
                    lines = self.lines("HEAD^", "HEAD", p)
                with self.mutex:
                    if not read and not g.merge(p):
                        if conflict:
                            break
                        conflict = True
                        attempts[provider] -= 1
                        continue
                    t.update(status="basarili", result=text[:600], provider=provider, lines=lines)
                    self.db.task(self.rid, t)
                return
            finally:
                g.remove(p)
        if self.stop.is_set():
            raise Waiting
        t.update(status="basarisiz")
        self.db.task(self.rid, t)
        raise RuntimeError("Görev başarısız: " + t["title"])

    def tasks(self):
        tasks = self.db.tasks(self.rid)
        done = {t["id"]: t for t in tasks if t["status"] == "basarili"}
        todo = [t for t in tasks if t["id"] not in done]
        pool = ThreadPoolExecutor(max_workers=self.cfg["max_parallel"])
        running = {}
        try:
            while todo or running:
                for t in todo[:]:
                    if len(running) >= self.cfg["max_parallel"]:
                        break
                    if set(t["deps"]) <= done.keys() and not any(
                            prompts.overlap(t["files"], x["files"]) for x in running.values()):
                        deps = "\n".join(i + ": " + done[i]["result"][:600] for i in t["deps"])
                        running[pool.submit(self.worker, t, deps)] = t
                        todo.remove(t)
                if not running:
                    raise RuntimeError("Görev bağımlılıkları çözülemedi")
                for future in wait(running, return_when=FIRST_COMPLETED).done:
                    t = running.pop(future)
                    future.result()
                    done[t["id"]] = t
        except BaseException:
            self.stop.set()
            cancel()
            raise
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
        if not self.r["research"]:
            prompts.memory(self.g, self.db, self.r)
        return "check"

    def lines(self, start, end, p):
        stats = self.g.git(p, "diff", "--numstat", start, end, "--", ".",
                           *[":(exclude)"+x for x in (*prompts.LOCKS, "*.md", "*.rst", "*.txt")])
        return sum(int(v) for row in stats.splitlines() for v in row.split("\t")[:2] if v.isdigit())

    def fix(self, provider, detail):
        g, r = self.g, self.r
        if r["fixes"] >= 8:
            raise RuntimeError("Düzeltme sınırına ulaşıldı")
        self.available([provider])
        stats = g.git(g.int, "diff", "--stat", g.ref+"base", "HEAD")[-2500:]
        prompt = f"Fix: {detail}\nRequest: {r['summary']}\n{stats}\n{r.get('guard','')}\n{prompts.RULES}"
        self.save(fixes=r["fixes"]+1, guard="")
        res = self.api.call(provider, "fix", prompt, g.int, "medium", False)
        try:
            if res.ok and g.commit(g.int, "ork fix", checks.guard):
                written = r.setdefault("fix_lines", {})
                written[provider] = written.get(provider, 0) + self.lines("HEAD^", "HEAD", g.int)
                self.save()
                return True
        except checks.Weakened as e:
            self.save(guard=str(e))
            self.db.event(self.rid, str(e))
        g.checkout(g.int, deps=False)
        return False

    def check(self):
        g, r = self.g, self.r
        while True:
            tests, failure = checks.check(g, self.api)
            self.save(tests=tests)
            g.checkout(g.int, deps=False)
            if not failure:
                return "review"
            if r["research"] or r["fixes"] >= 8:
                raise RuntimeError("Kontroller başarısız")
            sig = checks.signature(failure)
            counts = r.setdefault("failures", {})
            count = counts.get(sig, 0)
            if count >= 5:
                raise RuntimeError("Aynı hata giderilemedi")
            provider = ("astra", "astra", "neon", "neon", "astra")[count]
            if count == 4:
                diagnosis = self.readonly("claude", "diagnosis", "Diagnose:\n" + failure)
                failure += "\nDiagnosis: " + (diagnosis or "")[:1000]
            if provider in self.db.cooldowns() and count < 4:
                provider = self.available(["astra", "neon"])[0]
            self.fix(provider, failure)
            counts[sig] = count + 1
            self.save()

    def review(self):
        g, r = self.g, self.r
        base = g.ref+"base"
        tasks = self.db.tasks(self.rid)
        if not r["review"] or r["research"] or not r.get("review_step") and \
                self.lines(base, "HEAD", g.int) <= 15:
            return "apply"
        totals = {k: r.get("fix_lines", {}).get(k, 0) + sum(t["lines"] for t in tasks if t["provider"] == k)
                  for k in ("astra", "neon")}
        provider = r.get("reviewer") or ("neon" if totals["astra"] >= totals["neon"] else "astra")
        while r.get("review_step", 0) < 2:
            step = r.get("review_step", 0)
            diff = g.git(g.int, "diff", "--no-ext-diff", r.get("review_base", base), "HEAD",
                         "--", ".", *[":(exclude)"+x for x in prompts.LOCKS])[:60000]
            prompt = ("Read only. Only real defects against request, including wrong or weakened tests. "
                      "Strict JSON {ok:boolean,issues:[{severity:high|medium|low,file,detail}]}. "
                      "Turkish details.\n" + r["request"] + "\n" + r.get("review_issues", "") + "\n" + diff)
            raw = self.readonly(provider, "review", prompt)
            try:
                review = json.loads(raw)
                issues = review["issues"]
                if not isinstance(issues, list) or type(review["ok"]) is not bool or \
                        not (review["ok"] or issues) or any(x["severity"] not in ("high", "medium", "low")
                        or not isinstance(x["detail"], str) or not isinstance(x["file"], str) for x in issues):
                    raise ValueError
            except (ValueError, TypeError, KeyError):
                raise RuntimeError("inceleme yapılamadı") from None
            for x in issues:
                if x["severity"] == "low" or step and x["severity"] == "medium":
                    self.note(x["file"] + ": " + x["detail"])
            if not any(x["severity"] == "high" or not step and x["severity"] == "medium" for x in issues):
                return "apply"
            details = json.dumps(issues, ensure_ascii=False)[:4000]
            if step:
                raw = self.readonly("claude", "decision", "Return JSON {accept:bool,instructions:string}\n"
                                    + r["summary"] + "\n" + details)
                try:
                    decision = json.loads(raw)
                    if decision["accept"] is True:
                        return "apply"
                    if decision["accept"] is not False or not isinstance(decision["instructions"], str):
                        raise ValueError
                    details += "\n" + decision["instructions"]
                except (TypeError, KeyError, ValueError):
                    raise RuntimeError("Yüksek risk için karar alınamadı") from None
            before = g.git(g.int, "rev-parse", "HEAD")
            if not self.fix("astra", details):
                raise RuntimeError("İnceleme düzeltmesi başarısız")
            self.save(review_step=step+1, review_base=before, review_issues=details, reviewer=provider)
            return "check"
        return "apply"

    def apply(self):
        conflicts = self.g.apply()
        self.r.update(status="cakisma" if conflicts else "basarili", conflicts=conflicts,
                      applied=not conflicts)
        if conflicts:
            (self.api.logs/"conflicts.log").write_text("\n".join(conflicts), encoding="utf8")
        return "done"

    def execute(self):
        r = self.r
        try:
            if not r.get("usage_checked"):
                self.api.preflight()
                self.save(usage_checked=True)
            self.g.checkout(self.g.int, deps=False)
            while r["phase"] != "done":
                phase = r["phase"]
                print(self.labels[phase], file=sys.stderr, flush=True)
                self.db.event(self.rid, phase)
                self.save(phase=getattr(self, phase)())
        except (Waiting, KeyboardInterrupt):
            self.save(status="bekliyor")
        except Exception as e:
            self.note(str(e))
            self.save(status="basarisiz")
        finally:
            self.g.cleanup()
        return r
