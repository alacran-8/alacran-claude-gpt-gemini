import hashlib
import json
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from datetime import date
from functools import cached_property

from . import checks, config, lang, prompts, skills
from .providers import Providers


class Waiting(Exception):
    pass


class Engine:
    labels = dict(plan=("Planlama", "Planning"), tasks=("Görevler", "Tasks"),
                  check=("Kontrol", "Check"), review=("İnceleme", "Review"),
                  apply=("Uygulama", "Apply"), done=("Bitti", "Done"))

    @classmethod
    def label(cls, phase):
        return lang.t(*cls.labels[phase])

    def __init__(self, g, db, cfg, r):
        self.g, self.db, self.cfg, self.r = g, db, cfg, r
        db.register_project(str(g.root.resolve()))
        self.rid = r["id"]
        g.bind(self.rid)
        self.api = Providers(db, cfg, self.rid)
        self.mutex = threading.Lock()
        self.stop = threading.Event()
        self.stop_lock = threading.Lock()
        self.stopped = False
        self.finished = threading.Event()
        self.deadline = time.time() + cfg["wait_for_quota_minutes"] * 60

    @classmethod
    def new(cls, g, db, cfg, request, plan, review, forced=(), disabled=False):
        r = dict(id=uuid.uuid4().hex[:12], request=request, plan=plan, review=review,
                 forced=forced, disabled=disabled,
                 phase="plan", status="bekliyor", issues=[], tests="çalıştırılmadı", fixes=0)
        obj = cls(g, db, cfg, r)
        g.snapshot()
        db.save(r)
        return obj

    @cached_property
    def catalog(self):
        return {} if self.r.get("disabled") else skills.index(self.cfg)

    def selected(self, tasks):
        keys = dict.fromkeys(n.casefold() for t in tasks for n in t.get("skills", []))
        return [self.catalog[k] for k in keys if k in self.catalog]

    def save(self, **values):
        self.r.update(values)
        self.db.save(self.r)

    def note(self, message):
        self.r["issues"].append(message)
        self.db.event(self.rid, message)

    def check_stop(self):
        with self.stop_lock:
            if not self.stop.is_set():
                path = self.g.root / ".orkestra" / "stop"
                try:
                    if path.read_text("utf-8").strip() == self.rid:
                        self.stopped = True
                        self.stop.set()
                        config.cancel()
                        path.unlink(missing_ok=True)
                except (OSError, UnicodeError):
                    pass
        if self.stop.is_set():
            raise Waiting

    def watch_stop(self):
        while not self.finished.wait(.15):
            try:
                self.check_stop()
            except Waiting:
                return

    def call(self, *args, **kwargs):
        self.check_stop()
        result = self.api.call(*args, **kwargs)
        self.check_stop()
        return result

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

    def readonly(self, provider, purpose, prompt):
        if provider in self.db.cooldowns():
            return None
        if provider == "claude":
            res = self.call(provider, purpose, prompt, self.g.int)
        else:
            p = self.g.checkout(self.g.folder / "read", deps=False)
            try:
                res = self.call(provider, purpose, prompt, p)
            finally:
                self.discard(p)
        return res.text if res.ok else None

    def planning(self):
        request = self.r["request"]
        # Keywords miss Turkish requests for English skills, so the planner gets every name as well.
        candidates = "\n".join(s.name + ": " + " ".join(s.description.split())[:120]
                               for s, _, _ in list(skills.ranked(self.catalog, request))[:40])
        candidates += "\nAll names: " + " ".join(s.name for s in self.catalog.values())
        prompt = prompts.planner(request, prompts.repo_map(self.g, self.db), candidates)
        titles = "Turkish summary and titles."
        prompt = prompt.replace(titles, lang.t(titles, "English summary and titles."), 1)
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
                        return prompts.validate(prompts.model_json(text))
                    except (ValueError, KeyError, TypeError) as e:
                        error = "\nCorrect invalid plan: " + str(e)[:200]
                        self.db.event(self.rid, lang.t("Geçersiz plan: ", "Invalid plan: ") + str(e)[:200])
                if provider not in self.db.cooldowns():
                    attempted.add(provider)
            if attempted:
                raise ValueError(lang.t("Geçerli plan alınamadı", "Could not obtain a valid plan"))

    def plan(self):
        r, g = self.r, self.g
        supplied = r["plan"] is not None
        plan = prompts.validate(r["plan"]) if supplied else self.planning()
        for t in plan["tasks"]:
            text = r["request"]
            if supplied:
                text += "\n" + t["title"] + "\n" + t["prompt"]
            t["skills"] = skills.select(self.catalog, text, r.get("forced", []),
                                        t.get("skills") if supplied else t.get("skills", []))
        research = all(t["kind"] in prompts.READ for t in plan["tasks"])
        self.save(plan=plan, summary=plan["summary"], research=research)
        for t in plan["tasks"]:
            self.db.task(self.rid, {**t, "status": "bekliyor"})
        if plan.get("needs_architect") and "decision" not in r:
            prompt = (lang.t("Decide in <=200 Turkish words.\n", "Decide in <=200 English words.\n")
                      + r["request"] + "\n" + plan.get("question", "")
                      + "\n" + "\n".join(t["title"] for t in plan["tasks"])[:2000])
            text = self.readonly("claude", "architecture", prompt) or \
                self.readonly("astra", "architecture", prompt)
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
                res = None if "claude" in self.db.cooldowns() else self.call(
                    "claude", "advice", "Advise on this failed task:\n"+prompt, g.int)
                advice = res.text[:1000] if res and res.ok else ""
                prompt += "\nAdvice: " + advice
                provider = "astra"
            with self.mutex:
                g.checkout(p, deps=not read)
            try:
                key = ""
                if read:
                    data = prompt + json.dumps(t.get("skills", []))
                    key = f"research:{date.today()}:" + hashlib.sha256(data.encode()).hexdigest() + \
                        g.git(p, "rev-parse", "HEAD^{tree}")
                text = self.db.cache(key) if read else None
                if text is None:
                    with skills.deliver(p, self.selected([t])) as instructions:
                        res = self.call(provider, "task", prompt + instructions, p, read, task=t["id"])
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
                        self.db.event(self.rid, lang.t("Değişiklik yok: ", "No changes: ") + t["id"])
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
                self.discard(p)
        if self.stop.is_set():
            raise Waiting
        t.update(status="basarisiz")
        self.db.task(self.rid, t)
        raise RuntimeError(lang.t("Görev başarısız: ", "Task failed: ") + t["title"])

    def tasks(self):
        tasks = self.db.tasks(self.rid)
        done = {t["id"]: t for t in tasks if t["status"] == "basarili"}
        todo = [t for t in tasks if t["id"] not in done]
        pool = ThreadPoolExecutor(max_workers=self.cfg["max_parallel"])
        running = {}
        try:
            while todo or running:
                self.check_stop()
                for t in todo[:]:
                    if len(running) >= self.cfg["max_parallel"]:
                        break
                    if set(t["deps"]) <= done.keys() and not any(
                            prompts.overlap(t["files"], x["files"]) for x in running.values()):
                        deps = "\n".join(i + ": " + done[i]["result"][:600] for i in t["deps"])
                        running[pool.submit(self.worker, t, deps)] = t
                        todo.remove(t)
                if not running:
                    raise RuntimeError(lang.t("Görev bağımlılıkları çözülemedi", "Could not resolve task dependencies"))
                for future in wait(running, return_when=FIRST_COMPLETED).done:
                    t = running.pop(future)
                    future.result()
                    done[t["id"]] = t
        except BaseException:
            self.stop.set()
            config.cancel()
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
            raise RuntimeError(lang.t("Düzeltme sınırına ulaşıldı", "Fix limit reached"))
        stats = g.git(g.int, "diff", "--stat", g.ref+"base", "HEAD")[-2500:]
        contract = (r.get("plan") or {}).get("contract", "")
        contract = "Contract: " + contract + "\n" if contract else ""
        prompt = f"Fix: {detail}\nRequest: {r['summary']}\n{stats}\n{contract}{r.get('guard','')}\n{prompts.RULES}"
        order = [provider, "neon" if provider == "astra" else "astra"]
        selected = self.selected(self.db.tasks(self.rid))
        while True:
            provider = self.available(order)[0]
            with skills.deliver(g.int, selected) as instructions:
                res = self.call(provider, "fix", prompt + instructions, g.int, False)
            if not res.reset_at:
                break
            g.checkout(g.int, deps=False)
        self.save(fixes=r["fixes"]+1, guard="")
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
            tests, failure = checks.check(g, self.api, r.get("known"))
            self.check_stop()
            self.save(tests=tests)
            if failure and "known" not in r:  # Were the checks failing before the run?
                g.checkout(g.int, "base", deps=False)
                known = checks.baseline(g, self.api)
                self.check_stop()
                self.save(known=known)
                if known:
                    g.checkout(g.int, deps=False)
                    continue
            g.checkout(g.int, deps=False)
            if not failure:
                if tests == checks.KNOWN and not r["research"] and r["fixes"] < 8 \
                        and not r.get("known_tried"):
                    self.save(known_tried=True)
                    if self.fix("astra", self.known_failures() + "Fix them only if the request is about them. "
                                "If they are unrelated to the request, change nothing."):
                        continue
                return "review"
            if r["research"] or r["fixes"] >= 8:
                raise RuntimeError(lang.t("Kontroller başarısız", "Checks failed"))
            sig = checks.signature(failure)
            counts = r.setdefault("failures", {})
            count = counts.get(sig, 0)
            if count >= 5:
                raise RuntimeError(lang.t("Aynı hata giderilemedi", "Could not fix the recurring error"))
            provider = ("astra", "astra", "neon", "neon", "astra")[count]
            if count == 4:
                diagnosis = self.readonly("claude", "diagnosis", "Diagnose:\n" + failure)
                failure += "\nDiagnosis: " + (diagnosis or "")[:1000]
            if r.get("known"):
                failure += "\n" + self.known_failures() + "Those are not yours to fix."
            self.fix(provider, failure)
            counts[sig] = count + 1
            self.save()

    def known_failures(self):
        return "These checks failed before the task too:\n" + "\n".join(
            k[:300] + "\n" + v["text"] for k, v in self.r["known"].items())[:3000] + "\n"

    def own_files(self):
        """Memory files written only by ork, so the reviewer does not judge them as task output."""
        g = self.g
        commit = g.git(g.int, "log", "-1", "--format=%H", "--grep=^ork memory$", g.ref+"base..HEAD")
        if not commit:
            return []
        def changed(a, b):
            return set(g.git(g.int, "diff", "--no-renames", "--name-only", "-z", a, b).split("\0")) - {""}
        return sorted(changed(commit+"^", commit) - changed(g.ref+"base", commit+"^") - changed(commit, "HEAD"))

    def review_diff(self, start):
        g, own = self.g, self.own_files()
        args = ("--no-renames", start, "HEAD", "--", ".", *[":(exclude)"+x for x in prompts.LOCKS],
                *[":(exclude,literal)"+x for x in own])
        note = "Written by the orchestrator itself, always allowed, not part of the change: " + \
            ", ".join(own) + "\n" if own else ""
        diff = g.git(g.int, "diff", "--no-ext-diff", *args)
        if len(diff) <= 60000:
            return note + diff
        head = diff[:60000]
        names = g.git(g.int, "diff", "--name-only", "-z", *args).rstrip("\0").split("\0")
        first = head.count("\ndiff --git ")
        return note + head + "\nDiff truncated. Read these remaining changed files in your worktree:\n" + \
            "\n".join(names[first:])

    def get_review(self, preferred, prompt):
        order = [preferred, "astra" if preferred == "neon" else "neon"]
        failed = set()
        while True:
            choices = [k for k in self.available(order) if k not in failed]
            if not choices:
                raise RuntimeError(lang.t("inceleme yapılamadı", "Review could not be completed"))
            provider = choices[0]
            for attempt in range(1 if failed else 2):
                raw = self.readonly(provider, "review", prompt + ("\nCorrect invalid JSON." if attempt else ""))
                if raw is None:
                    break
                try:
                    review = prompts.model_json(raw)
                    issues = review["issues"]
                    if not isinstance(issues, list) or type(review["ok"]) is not bool or \
                            not (review["ok"] or issues) or any(x["severity"] not in ("high", "medium", "low")
                            or not isinstance(x["detail"], str) or not isinstance(x["file"], str) for x in issues):
                        raise ValueError
                    return provider, issues
                except (ValueError, TypeError, KeyError):
                    pass
            if provider not in self.db.cooldowns():
                failed.add(provider)

    def review(self):
        g, r = self.g, self.r
        base = g.ref+"base"
        tasks = self.db.tasks(self.rid)
        if not r["review"] or r["research"] or not r.get("review_step") and \
                r["tests"] != checks.KNOWN and self.lines(base, "HEAD", g.int) <= 15:
            if r["review"] and not r["research"]:
                self.save(review_skipped=True)
            return "apply"
        totals = {k: r.get("fix_lines", {}).get(k, 0) + sum(t["lines"] for t in tasks if t["provider"] == k)
                  for k in ("astra", "neon")}
        step = r.get("review_step", 0)
        if step >= 2:
            return "apply"
        if r.get("pending_fix"):
            provider, details = r["pending_fix"]
        else:
            preferred = r.get("reviewer") or ("neon" if totals["astra"] >= totals["neon"] else "astra")
            diff = self.review_diff(r.get("review_base", base))
            prompt = ("Read only. Only real defects against request, including wrong or weakened tests. "
                      "Security, data loss and wrong results always count. Inputs no realistic user reaches are low. "
                      "Strict JSON {ok:boolean,issues:[{severity:high|medium|low,file,detail}]}. "
                      + lang.t("Turkish details.\n", "English details.\n")
                      + r["request"] + "\n" + r.get("review_issues", "") + "\n"
                      + (self.known_failures() + "They are a high issue only if the request is about them.\n"
                         if r["tests"] == checks.KNOWN else "") + diff)
            provider, issues = self.get_review(preferred, prompt)
            note = lang.REVIEW_WARNING
            if totals[provider] > sum(totals.values()) / 2 and note not in r["issues"]:
                self.note(note)
            # Only findings that nobody will fix remain open.
            open_issues = [x["file"] + ": " + x["detail"] for x in issues]
            if not any(x["severity"] == "high" or not step and x["severity"] == "medium" for x in issues):
                for text in open_issues:
                    self.note(text)
                return "apply"
            details = json.dumps(issues, ensure_ascii=False)[:4000]
            if step:
                raw = self.readonly("claude", "decision", "Return JSON {accept:bool,instructions:string}\n"
                                    + r["summary"] + "\n" + details)
                try:
                    decision = prompts.model_json(raw)
                    if type(decision["accept"]) is not bool or not isinstance(decision["instructions"], str):
                        raise ValueError
                    if decision["accept"]:
                        for text in open_issues:
                            self.note(text)
                        return "apply"
                    details += "\n" + decision["instructions"]
                except (TypeError, KeyError, ValueError):
                    raise RuntimeError(lang.t("Yüksek risk için karar alınamadı",
                                              "Could not obtain a decision for a high-risk issue")) from None
            self.save(pending_fix=[provider, details])
        before = g.git(g.int, "rev-parse", "HEAD")
        # A rejected or empty fix leaves the worktree clean, so it can be tried again.
        if not any(self.fix(k, details) for k in ("astra", "astra", "neon")):
            raise RuntimeError(lang.t("İnceleme düzeltmesi başarısız", "Review fix failed"))
        self.save(review_step=step+1, review_base=before, review_issues=details, reviewer=provider,
                  pending_fix=None)
        return "check"

    def apply(self):
        conflicts = self.g.apply()
        self.r.update(status="cakisma" if conflicts else "basarili", conflicts=conflicts,
                      applied=not conflicts)
        if conflicts:
            (self.api.logs/"conflicts.log").write_text("\n".join(conflicts), encoding="utf8")
        return "done"

    def execute(self):
        r = self.r
        watcher = threading.Thread(target=self.watch_stop, daemon=True)
        watcher.start()
        try:
            if r.get("stopped"):
                self.save(stopped=False)
            self.check_stop()
            self.db.warm("auth", "missing")  # The user may have signed in or installed it since.
            if not r.get("usage_checked"):
                self.api.preflight()
                self.save(usage_checked=True)
            self.g.checkout(self.g.int, deps=False)
            while r["phase"] != "done":
                phase = r["phase"]
                # Once application starts it must complete atomically.
                if phase == "apply":
                    self.finished.set()
                    watcher.join()
                self.check_stop()
                print(self.label(phase), file=sys.stderr, flush=True)
                self.db.event(self.rid, phase)
                self.save(phase=getattr(self, phase)())
        except (Waiting, KeyboardInterrupt):
            self.save(status="bekliyor", stopped=self.stopped, waiting=self.db.waiting())
        except Exception as e:
            if self.stopped:
                self.save(status="bekliyor", stopped=True)
            else:
                self.note(str(e))
                self.save(status="basarisiz")
        finally:
            self.finished.set()
            watcher.join()
            self.cleanup()
        return r

    def discard(self, p):
        try:
            self.g.remove(p)
        except (OSError, RuntimeError) as e:  # The next checkout of this folder tries again.
            self.db.event(self.rid, lang.t("Geçici klasör silinemedi: ", "Could not remove temporary folder: ")
                          + str(e)[:200])

    def cleanup(self):
        try:
            self.g.cleanup()
        except (OSError, RuntimeError) as e:  # A locked folder must not hide the result of the run.
            self.db.event(self.rid, lang.t("Geçici klasör silinemedi: ", "Could not remove temporary folder: ")
                          + str(e)[:200])
