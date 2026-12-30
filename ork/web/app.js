"use strict";

const lang = typeof document !== "undefined" && document.documentElement.lang === "en" ? "en" : "tr";
const locale = lang === "en" ? "en-US" : "tr-TR";
// Each entry pairs the Turkish source with its English translation.
const messages = {
  title: ["Orkestra | Sahne", "Orkestra | Stage"],
  selectRun: ["Çalışma seç", "Select a run"],
  loadingRuns: ["Çalışmalar yükleniyor…", "Loading runs…"],
  stop: ["Durdur", "Stop"],
  resume: ["Devam", "Resume"],
  undo: ["Geri al", "Undo"],
  newJob: ["Yeni iş", "New job"],
  view: ["Görünüm", "View"],
  stage: ["Sahne", "Stage"],
  flow: ["Şema", "Flow"],
  stats: ["Kazanç", "Savings"],
  project: ["Kayıtlı proje", "Registered project"],
  request: ["İstek", "Request"],
  cancel: ["Vazgeç", "Cancel"],
  start: ["Başlat", "Start"],
  undoTitle: ["Değişiklikler geri alınsın mı?", "Undo changes?"],
  offline: ["Bağlantı kesildi. Yeniden bağlanılıyor…", "Connection lost. Reconnecting…"],
  allProjects: ["Tüm kayıtlı projeler", "All registered projects"],
  usage: ["Model kullanımı", "Model usage"],
  model: ["Model", "Model"],
  calls: ["Çağrı", "Calls"],
  duration: ["Süre", "Duration"],
  successRate: ["Başarı", "Success rate"],
  input: ["Girdi tokenı", "Input tokens"],
  cached: ["Önbellek tokenı", "Cached tokens"],
  output: ["Çıktı tokenı", "Output tokens"],
  estimateTitle: ["Claude tasarrufu (tahmin)", "Estimated Claude savings"],
  legacy: ["Zamanlar yaklaşık, bu çalışmada gönderilen metin kaydedilmemiş", "Times are approximate. Sent messages were not saved for this run."],
  orchestra: ["Orkestra sahnesi", "Orkestra stage"],
  workflow: ["Çalışma akışı", "Run workflow"],
  score: ["Partisyon", "Score"],
  play: ["Oynat", "Play"],
  speed: ["Oynatma hızı", "Playback speed"],
  seek: ["Oynatma konumu", "Playback position"],
  live: ["Canlıya dön", "Return to live"],
  notes: ["Çağrı notaları", "Call notes"],
  timeline: ["Zaman çizelgesi", "Timeline"],
  details: ["Ayrıntı paneli", "Details panel"],
  close: ["Ayrıntı panelini kapat", "Close details panel"],
  sent: ["Gönderilen", "Sent"],
  reply: ["Cevap", "Reply"],
  copy: ["Kopyala", "Copy"],
  message: ["Mesaj metni", "Message text"],
  cello: ["Viyolonsel", "Cello"],
  conductor: ["Orkestra şefi", "Conductor"],
  violin: ["Keman", "Violin"],
  plan: ["Planlama", "Planning"],
  tasks: ["Görevler", "Tasks"],
  check: ["Kontrol", "Check"],
  review: ["İnceleme", "Review"],
  apply: ["Uygulama", "Apply"],
  done: ["Bitti", "Done"],
  planning: ["Planı yazıyor", "Writing the plan"],
  fixing: ["Düzeltiyor", "Fixing"],
  reviewing: ["Kodu inceliyor", "Reviewing code"],
  architecture: ["Mimari karar veriyor", "Making an architectural decision"],
  advice: ["Yol gösteriyor", "Giving guidance"],
  diagnosis: ["Hatayı teşhis ediyor", "Diagnosing the error"],
  decision: ["Son kararı veriyor", "Making the final decision"],
  working: ["Görevi yapıyor: {task}", "Working on task: {task}"],
  waiting: ["Bekliyor", "Waiting"],
  idle: ["Bu çalışmada kendisine soru gelmedi", "No questions received during this run"],
  quotaUntil: ["Kota bekliyor, {time}'te açılır", "Waiting for quota until {time}"],
  waitUntil: ["Bekliyor, {time}'te açılır", "Waiting until {time}"],
  metrics: ["{count} çağrı · {input} giriş · {output} çıkış", "{count} calls · {input} in · {output} out"],
  oneCall: ["{count} çağrı · {input} giriş · {output} çıkış", "{count} call · {input} in · {output} out"],
  unassigned: ["Atanmadı", "Unassigned"],
  fixes: ["{count} düzeltme", "{count} fixes"],
  oneFix: ["{count} düzeltme", "{count} fix"],
  noPrompt: ["Gönderilen metin kaydedilmemiş.", "The sent message was not saved."],
  noReply: ["Cevap kaydedilmemiş.", "The reply was not saved."],
  phase: ["Aşama", "Phase"],
  job: ["İş", "Job"],
  task: ["Görev", "Task"],
  none: ["Yok", "None"],
  started: ["Başlangıç", "Start time"],
  tokens: ["Token", "Tokens"],
  tokenCounts: ["{input} giriş, {cache} önbellek, {output} çıkış", "{input} in, {cache} cached, {output} out"],
  result: ["Sonuç", "Outcome"],
  running: ["Çalışıyor", "Running"],
  interrupted: ["kesildi", "Interrupted"],
  succeeded: ["Başarılı", "Succeeded"],
  failed: ["Başarısız", "Failed"],
  conflict: ["Çakışma", "Conflict"],
  unknown: ["Bilinmiyor", "Unknown"],
  noCall: ["Bu seçim için henüz çağrı yok.", "No calls yet for this selection."],
  loadingCall: ["Çağrı yükleniyor…", "Loading call…"],
  callError: ["Çağrı alınamadı. Yeniden deneniyor…", "Could not load the call. Retrying…"],
  copied: ["Kopyalandı.", "Copied."],
  copyError: ["Kopyalanamadı. Metni seçip Ctrl+C kullanın.", "Could not copy. Select the text and press Ctrl+C."],
  starting: ["Başlatılıyor…", "Starting…"],
  noProject: ["Kayıtlı proje yok", "No registered projects"],
  actionError: ["İşlem başarısız oldu ({code}).", "Action failed ({code})."],
  startSent: ["Başlatma isteği gönderildi.", "Start request sent."],
  stopSent: ["Durdurma isteği gönderildi.", "Stop request sent."],
  resumeSent: ["Devam isteği gönderildi.", "Resume request sent."],
  undoSent: ["Geri alma isteği gönderildi.", "Undo request sent."],
  unreachable: ["Sunucuya ulaşılamadı. Yeniden denemeden önce işin durumunu kontrol edin.", "Could not reach the server. Check the job status before retrying."],
  required: ["İsteğinizi yazın.", "Enter your request."],
  changed: ["İşin durumu değişti. Seçiminizi kontrol edin.", "The job status changed. Check your selection."],
  unmeasured: ["ölçülmedi", "not measured"],
  total: ["Toplam", "Total"],
  absent: ["yok", "none"],
  estimate: ["README karşılaştırması · Sohbet {chatTokens} token, {chatTurns} tur · Orkestra {orkTokens} token, {orkTurns} tur", "README comparison · Chat: {chatTokens} tokens, {chatTurns} turns · Orkestra: {orkTokens} tokens, {orkTurns} turns"],
  noRuns: ["Henüz kayıtlı çalışma yok.", "No runs recorded yet."],
  loadingStats: ["İstatistikler yükleniyor…", "Loading statistics…"],
  statsError: ["İstatistikler alınamadı. Kazanç düğmesiyle yeniden deneyin.", "Could not load statistics. Select Savings to retry."],
  stopped: ["Durduruldu", "Stopped"],
  network: ["İnternet bekliyor", "Waiting for network"],
  quota: ["Kota bekliyor", "Waiting for quota"],
  pause: ["Duraklat", "Pause"],
  loadingRun: ["Çalışma yükleniyor…", "Loading run…"],
  empty: ["Henüz kayıtlı çalışma yok. Yeni iş düğmesiyle başlayabilirsiniz.", "No runs recorded yet. Select New job to get started."],
  tests: ["Testler: {result}", "Tests: {result}"],
  notRun: ["çalıştırılmadı", "not run"],
  passed: ["geçti", "passed"],
  noTests: ["test yok", "no tests"],
  testsKnown: ["başarısız, bu işten önce de böyleydi", "failed, already failing before this run"],
  timeout: ["Zaman aşımı", "Timed out"],
  auth: ["Kimlik doğrulama hatası", "Authentication failed"],
  missing: ["Araç bulunamadı", "Tool not found"],
  networkError: ["Bağlantı hatası", "Network error"],
  quotaError: ["Kota aşıldı", "Quota exceeded"],
  undoFailed: ["Geri alma tamamlanamadı", "Could not undo changes"],
  startFailed: ["Çalışma başlatılamadı", "Could not start the run"],
  projectMissing: ["Proje bulunamadı", "Project not found"],
  invalidDirectory: ["Geçersiz proje dizini", "Invalid project directory"],
  alreadyRunning: ["Bu projede bir çalışma sürüyor", "A run is already active in this project"],
  invalidRequest: ["Geçersiz istek", "Invalid request"],
  invalidRun: ["Geçersiz çalışma kimliği", "Invalid run ID"],
  runMissing: ["Çalışma bulunamadı", "Run not found"],
  inactive: ["Çalışma etkin değil", "Run is not active"],
  method: ["Yöntem desteklenmiyor", "Unsupported method"],
  denied: ["Erişim reddedildi", "Access denied"],
  jsonRequired: ["JSON gerekli", "JSON required"],
  invalidLength: ["Geçersiz içerik uzunluğu", "Invalid content length"],
  tooLarge: ["İstek çok büyük", "Request too large"],
  invalidJson: ["Geçersiz JSON", "Invalid JSON"],
  incomplete: ["İşlem tamamlanamadı", "Could not complete the action"],
  recordMissing: ["Kayıt bulunamadı", "Record not found"]
};
function t(key, args) {
  const pair = messages[key];
  const text = pair[lang === "en" ? 1 : 0] ?? pair[0];
  return args ? text.replace(/\{(\w+)\}/g, (_,name) => args[name]) : text;
}
const serverErrors = Object.fromEntries([
  "undoFailed", "startFailed", "projectMissing", "invalidDirectory",
  "alreadyRunning", "invalidRequest", "invalidRun", "runMissing", "inactive", "method",
  "denied", "jsonRequired", "invalidLength", "tooLarge", "invalidJson",
  "incomplete", "recordMissing"
].map(key => [messages[key][0],t(key)]));
const statuses = {
  basarili:t("succeeded"), basarisiz:t("failed"), bekliyor:t("waiting"), cakisma:t("conflict"),
  calisiyor:t("running"), çalışıyor:t("running"), başarısız:t("failed"), bitti:t("done")
};
const statusLabel = key => Object.hasOwn(statuses,key) ? statuses[key].toLocaleLowerCase(locale) : key;
const testResults = {
  "çalıştırılmadı":t("notRun"), "geçti":t("passed"), "başarısız":statusLabel("basarisiz"), "test yok":t("noTests"),
  "önceden kırık":t("testsKnown")
};
const outcomes = {
  ok:t("succeeded"), success:t("succeeded"), basarili:t("succeeded"), done:t("done"),
  quota:t("quotaError"), timeout:t("timeout"), network:t("networkError"), auth:t("auth"),
  missing:t("missing"), other:t("failed"), failed:t("failed"), basarisiz:t("failed"),
  kesildi:t("interrupted")
};

const players = {
  chatgpt: { name: "ChatGPT", role: t("cello"), color: "#3fae8a", x: 201, y: 344 },
  claude: { name: "Claude", role: t("conductor"), color: "#d97757", x: 560, y: 231 },
  gemini: { name: "Gemini", role: t("violin"), color: "#6d9bf5", x: 919, y: 344 }
};
const phases = { request: t("request"), plan: t("plan"), tasks: t("tasks"), check: t("check"),
  review: t("review"), apply: t("apply"), done: t("done") };
const jobs = { plan: t("planning"), fix: t("fixing"), review: t("reviewing"),
  architecture: t("architecture"), advice: t("advice"),
  diagnosis: t("diagnosis"), decision: t("decision") };
const lookup = (map, key) => Object.hasOwn(map, key) ? map[key] : key;
function provider(key) {
  key = (key || "").toLowerCase();
  return lookup({ astra: "chatgpt", codex: "chatgpt", openai: "chatgpt", neon: "gemini" }, key);
}
const player = key => Object.hasOwn(players, provider(key)) ? players[provider(key)] : null;
const titleOf = (run, c) => run.tasks.find(task => task.id === c.task)?.title || c.task;
const job = (run, c) => c.purpose === "task" ? t("working",{task:titleOf(run,c)}) : lookup(jobs, c.purpose);
const failed = c => c.ended != null && !!c.outcome && !["ok", "success", "basarili", "done"].includes(c.outcome);
const callPhase = c => lookup({ task: "tasks", fix: "check", architecture: "plan",
  decision: "review", diagnosis: "check", advice: "plan" }, c.purpose);
const duration = (c, t) => Math.max(0, Math.min(t, c.ended ?? t) - c.started);
function boundaries(run) {
  const events = run.events.filter(e => Object.hasOwn(phases, e.message))
    .map(e => ({ at: e.at, phase: e.message }));
  if (!events.length) {
    for (const c of [...run.calls].sort((a,b) => a.started - b.started)) {
      const phase = callPhase(c);
      if (Object.hasOwn(phases, phase) && phase !== events.at(-1)?.phase)
        events.push({ at: c.started, phase });
    }
  }
  if (run.ended != null && run.phase === "done" && events.at(-1)?.phase !== "done")
    events.push({ at: run.ended, phase: "done" });
  return events.sort((a,b) => a.at - b.at);
}

function stateAt(run, t) {
  const calls = run.calls.filter(c => c.started <= t).sort((a,b) => a.started - b.started);
  const active = calls.filter(c => c.ended == null || t < c.ended);
  const latest = run.ended != null ? t >= run.ended : t >= run.server_time;
  const phase = latest ? run.phase : boundaries(run).filter(e => e.at <= t).at(-1)?.phase || "request";
  const people = {}, flights = [], tasks = [];
  for (const key of Object.keys(players)) {
    const history = calls.filter(c => provider(c.provider) === key);
    const work = active.filter(c => provider(c.provider) === key);
    const finished = history.filter(c => c.ended != null && c.ended <= t);
    const until = Object.entries(run.cooldowns).find(([id]) => provider(id) === key)?.[1];
    // The API has only a current expiry. Never project it onto earlier successful calls.
    const lastEnd = finished.reduce((a,c) => !a || c.ended >= a.ended ? c : a, null);
    const cooldown = until > t && !work.length && (lastEnd?.outcome === "quota" ||
      latest && run.live) ? until : null;
    people[key] = {
      active: work, last: history.at(-1), count: history.length, cooldown, quota: lastEnd?.outcome === "quota",
      input: finished.reduce((sum,c) => sum + (c.tokens_in || 0), 0),
      output: finished.reduce((sum,c) => sum + (c.tokens_out || 0), 0)
    };
    for (const c of history) {
      const back = c.ended != null && t >= c.ended;
      const age = t - (back ? c.ended : c.started);
      const span = back ? 1.4 : Math.min(1.4, (c.ended ?? Infinity) - c.started);
      if (age < span) flights.push({ id: c.id, key, progress: back ? 1 - age/span : age/span,
        error: back && failed(c) });
    }
  }
  for (const task of run.tasks) {
    const history = calls.filter(c => c.task === task.id);
    const last = history.findLast(c => active.includes(c)) ||
      history.reduce((a,c) => !a || c.ended >= a.ended ? c : a, null);
    let status = "bekliyor";
    if (history.some(c => active.includes(c))) status = "çalışıyor";
    else if (latest && ["basarisiz","failed","başarısız"].includes(task.status)) status = "başarısız";
    else if (latest && ["basarili","done","bitti","completed"].includes(task.status)) status = "bitti";
    else if (last) status = failed(last) ? "başarısız" : "bitti";
    else if (latest && ["running","calisiyor","çalışıyor"].includes(task.status)) status = "çalışıyor";
    tasks.push({ ...task, status, last, provider: last?.provider || task.provider,
      seconds: history.reduce((sum,c) => sum + duration(c,t), 0) });
  }
  return { t, phase, people, tasks, calls, active, flights };
}

function startScene() {
  const $ = id => document.getElementById(id);
  document.title = t("title");
  for (const el of document.querySelectorAll("[data-i18n]")) write(el,t(el.dataset.i18n));
  for (const el of document.querySelectorAll("[data-aria]")) attr(el,{"aria-label":t(el.dataset.aria)});
  const panel = document.querySelector("aside"), main = document.querySelector("main");
  const query = new URLSearchParams(location.search);
  const token = query.get("token") || "";
  let requestedRun = query.get("run");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const number = new Intl.NumberFormat(locale);
  const percent = new Intl.NumberFormat(locale,{style:"percent"});
  // Legacy estimates contain Turkish thousands separators even on English pages.
  const range = value => String(value).replace(/[0-9][0-9.,]*/g,
    part => number.format(Number(part.replace(/[.,]/g,""))));
  const local = (seconds, short = false) => new Date(seconds * 1000).toLocaleTimeString(locale,
    short ? { hour: "2-digit", minute: "2-digit" } : {});
  function clock(seconds) {
    const n = Math.max(0, Math.floor(seconds));
    const parts = [Math.floor(n/60)%60, n%60];
    if (n >= 3600) parts.unshift(Math.floor(n/3600));
    return parts.map(v => String(v).padStart(2,"0")).join(":");
  }
  function write(el, value) {
    if (el.textContent !== String(value)) el.textContent = value;
  }
  function attr(el, attrs) {
    for (const [key,value] of Object.entries(attrs))
      if (el.getAttribute(key) !== String(value)) el.setAttribute(key,value);
    return el;
  }
  function svg(parent, tag, attrs, value) {
    const node = attr(document.createElementNS("http://www.w3.org/2000/svg", tag), attrs);
    if (value != null) write(node,value);
    parent.append(node);
    return node;
  }
  function clickable(node, label, action) {
    attr(node, { tabindex: 0, role: "button", "aria-label": label });
    node.addEventListener("click", () => action(node));
    node.addEventListener("keydown", e => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); action(node); }
    });
  }
  const fitted = new WeakMap();
  function fit(node, text, width, suffix = "") {
    if (fitted.get(node) === text+suffix) return;
    fitted.set(node,text+suffix);
    text = String(text);
    if (suffix) {
      write(node,suffix);
      width -= node.getComputedTextLength();
    }
    write(node,text);
    if (node.getComputedTextLength() > width) {
      let lo = 0, hi = text.length;
      while (hi-lo > 1) {
        const mid = (lo+hi)>>1;
        write(node,text.slice(0,mid)+"…");
        if (node.getComputedTextLength() <= width) lo = mid;
        else hi = mid;
      }
      write(node,text.slice(0,lo)+"…");
    }
    if (suffix) write(node,node.textContent+suffix);
  }
  async function api(path, params = {}) {
    const query = new URLSearchParams({ ...params, token });
    const response = await fetch("/api/" + path + "?" + query, { signal: AbortSignal.timeout(7000) });
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
  }
  const identity = r => JSON.stringify([r.project_id,r.run_id]);
  const params = r => ({ project: r.project_id, run: r.run_id });
  let run, state, start, end, synced, cursor = null, playing = false, previous, signature;
  let optionsKey, pending = false, revision = 0, selected, previousFocus, tab = "prompt", detail;
  const figures = {}, papers = new Map();
  for (const [key,p] of Object.entries(players)) {
    const figure = $(key), light = svg($("lights"),"g",{});
    svg(light,"path",{ d: `M${p.x-23} 0h46L${p.x+134} ${p.y}h-268Z`, fill:"url(#beam)" });
    svg(light,"ellipse",{ cx:p.x, cy:p.y, rx:134, ry:22, fill:"#ffedbc", opacity:.42 });
    const plaque = svg($("plaques"),"g",{ transform:`translate(${p.x} 380)`, "text-anchor":"middle" });
    svg(plaque,"rect",{ x:-172, width:344, height:94, class:"plaque" });
    svg(plaque,"path",{ d:"M-171 2H171", stroke:p.color, "stroke-width":4 });
    svg(plaque,"text",{ y:26, fill:p.color, class:"name" },p.name);
    svg(plaque,"text",{ y:46, class:"metrics" },p.role);
    const info = svg(plaque,"text",{ y:67, class:"plaqueText" });
    const totals = svg(plaque,"text",{ y:86, class:"metrics" });
    const open = node => inspect(state.people[key].last,node,p.name);
    clickable(figure,p.name,open);
    plaque.addEventListener("click",()=>open(figure));
    attr(plaque,{ cursor:"pointer" });
    figures[key] = { figure, light, plaque, info, totals, title:svg(figure,"title",{}),
      body:figure.querySelector(".body"), head:figure.querySelector(".head"),
      arm:figure.querySelector(".arm"), other:figure.querySelector(".other") };
  }

  function stage(s,now) {
    for (const [key,f] of Object.entries(figures)) {
      const p = players[key], a = s.people[key], c = a.active.at(-1);
      const busy = !!c, conductor = key === "claude";
      const timer = busy ? "  " + clock(duration(c,s.t)) : "";
      let label = busy ? job(run,c) : t("waiting");
      if (!busy && s.phase === "done" && a.last) label = t("done");
      if (conductor && !run.calls.some(c => provider(c.provider) === key))
        label = t("idle");
      if (a.cooldown) label = t(a.quota ? "quotaUntil" : "waitUntil",{time:local(a.cooldown,true)});
      const total = t(a.count === 1 ? "oneCall" : "metrics",{
        count:number.format(a.count), input:number.format(a.input), output:number.format(a.output)
      });
      const description = [p.name,p.role,label+timer,total].join(", ");
      attr(f.figure,{"aria-label":description});
      write(f.title,description);
      fit(f.info,label,326,timer);
      fit(f.totals,total,326);
      attr(f.light,{ visibility:busy ? "visible":"hidden" });
      f.plaque.classList.toggle("working",busy);
      const wave = reduced.matches || !busy ? 0 : Math.sin(s.t*5);
      const breath = reduced.matches || conductor && !busy ? 0 : Math.sin(now*.0018+p.x)*1.7;
      attr(f.body,{ transform:`translate(0 ${breath}) rotate(${a.cooldown ? -11 : wave*2} 0 105)` });
      attr(f.head,{ transform:`rotate(${a.cooldown ? -18 : wave*4} 0 45)` });
      attr(f.arm,{ transform:conductor ? `rotate(${wave*21} -30 63)` :
        key === "gemini" ? `translate(${wave*12} ${wave*19})` : `translate(${wave*24} ${wave*4})` });
      if (f.other) attr(f.other,{ transform:`rotate(${wave*-16} 30 64)` });
    }
    const flying = reduced.matches || !run.live && s.t >= end ? [] : s.flights;
    for (const [id,node] of papers) if (!flying.some(a => a.id === id)) {
      node.remove(); papers.delete(id);
    }
    for (const a of flying) {
      if (!papers.has(a.id)) {
        const g = svg($("papers"),"g",{});
        svg(g,"use",{ href:"#page" });
        svg(g,"path",{ d:"M4 -20H15V-9Z", fill:"#bb2626" });
        papers.set(a.id,g);
      }
      const g = papers.get(a.id), p = players[a.key], u = a.progress;
      const x = 560 + (p.x-560)*u + (a.key === "claude" ? 95*Math.sin(Math.PI*u) : 0);
      const y = 273 + (p.y-380)*u - 112*Math.sin(Math.PI*u);
      attr(g,{ transform:`translate(${x} ${y}) rotate(${u*35-18})` });
      attr(g.lastChild,{ visibility:a.error ? "visible":"hidden" });
    }
  }

  const phasesList = Object.keys(phases);
  let nodes, edges, loop, bars, notes, head, width, timeline;
  function makeGraph() {
    const graph = $("graph");
    const focus = nodes?.find(n => n.g === document.activeElement);
    graph.replaceChildren();
    nodes = []; edges = [];
    const levels = new Map(), tasks = new Map(run.tasks.map(task => [task.id,task]));
    function level(task, visited = new Set()) {
      if (!task || visited.has(task.id)) return -1;
      if (levels.has(task.id)) return levels.get(task.id);
      visited.add(task.id);
      const depth = Math.max(-1,...task.deps.map(id => level(tasks.get(id),visited))) + 1;
      visited.delete(task.id);
      levels.set(task.id,depth);
      return depth;
    }
    const cols = [];
    for (const task of run.tasks) (cols[level(task)] ??= []).push(task);
    const rows = Math.max(1,...cols.map(col => col.length)), h = rows*112+135;
    const center = h/2+10, extra = cols.length ? cols.length*276-156 : 0;
    attr(graph,{ width:7*156+extra+20, height:h });
    const marker = svg(svg(graph,"defs",{}),"marker",{ id:"arrow", markerWidth:8, markerHeight:8,
      refX:7, refY:4, orient:"auto" });
    svg(marker,"path",{ d:"M0 0L8 4L0 8Z",fill:"#d1bbb0" });
    const paths = svg(graph,"g",{}), points = new Map();
    function node(phase,x,y,task) {
      const w = task ? 226 : 122;
      const g = svg(graph,"g",{ transform:`translate(${x} ${y})` });
      const box = svg(g,"rect",{ width:w,height:84,y:-42,class:"box",fill:"#311f26",stroke:"#aa9086" });
      const label = task?.title || phases[phase];
      svg(g,"title",{},label);
      const heading = svg(g,"text",{ x:12,y:-15,fill:"#f3e8d2","font-weight":600 });
      fit(heading,label,w-24);
      const owner = svg(g,"text",{ x:12,y:6 });
      const status = svg(g,"text",{ x:12,y:task ? 28 : 15,fill:"#e3cdc0","font-size":14 });
      const n = {phase,x,y,w,g,box,owner,status,task,label};
      clickable(g,label,el => inspect(n.call,el,label));
      if (focus?.phase === phase && focus.task?.id === task?.id) g.focus();
      nodes.push(n);
      points.set(task || phase,n);
    }
    phasesList.forEach((phase,i) => {
      if (phase !== "tasks" || !cols.length) node(phase,20+i*156+(i>2 ? extra : 0),center);
      else {
        svg(graph,"text",{ x:332,y:32,fill:"#f3e8d2",class:"name" },t("tasks"));
        cols.forEach((col,j) => col.forEach((task,k) =>
          node(phase,332+j*276,center+(k-(col.length-1)/2)*112,task)));
      }
    });
    function edge(from,to) {
      const a = points.get(from), b = points.get(to);
      if (!a || !b || a === b) return;
      const x = a.x+a.w, y = a.y, mid = (x+b.x)/2;
      const route = b.x-x > 100
        ? `M${x} ${y}h15V${h-33}H${b.x-16}V${b.y}H${b.x}`
        : `M${x} ${y}C${mid} ${y} ${mid} ${b.y} ${b.x} ${b.y}`;
      const path = svg(paths,"path",{ d:route, fill:"none", stroke:"#aa9086","stroke-width":1.6,"marker-end":"url(#arrow)" });
      const dot = svg(paths,"rect",{ width:9,height:12,fill:"#f3e8d2" });
      edges.push({path,dot,b,len:path.getTotalLength()});
    }
    for (let i=1;i<phasesList.length;i++) {
      if (!cols.length || i!==2 && i!==3) edge(phasesList[i-1],phasesList[i]);
    }
    for (const task of run.tasks) {
      const deps = task.deps.map(id => tasks.get(id)).filter(Boolean);
      if (!deps.length) edge("plan",task);
      for (const dep of deps) edge(dep,task);
      if (!run.tasks.some(other => other.deps.includes(task.id))) edge(task,"check");
    }
    loop = svg(graph,"g",{fill:"#f3e8d2"});
    svg(loop,"path",{stroke:"#d1bbb0",fill:"none","marker-end":"url(#arrow)"});
    svg(loop,"text",{x:points.get("check").x-120,y:24});
  }
  function flow(s) {
    const phaseIndex = phasesList.indexOf(s.phase);
    for (const n of nodes) {
      const task = n.task && s.tasks.find(a => a.id === n.task.id);
      const index = phasesList.indexOf(n.phase);
      n.call = task ? task.last : s.calls.findLast(c => phaseFor(c) === n.phase);
      n.active = task ? task.status === "çalışıyor" : n.phase === s.phase;
      n.box.classList.toggle("current",n.active);
      if (task) {
        const p = player(task.provider);
        attr(n.owner,{ fill:p?.color || "#f3e8d2" });
        write(n.owner,p?.name || task.provider || t("unassigned"));
        write(n.status,statusLabel(task.status) + "   " + clock(task.seconds));
      } else write(n.status,statusLabel(index < phaseIndex || n.active && n.phase === "done" ? "bitti" :
        n.active ? (run.status === "basarisiz" && !run.live ? "başarısız" : "çalışıyor") : "bekliyor"));
      attr(n.g,{"aria-label":[n.label,n.owner.textContent,n.status.textContent].join(" ")});
    }
    for (const e of edges) {
      attr(e.dot,{visibility:e.b.active ? "visible":"hidden"});
      if (!e.b.active) continue;
      const pos = e.path.getPointAtLength(e.len*(reduced.matches ? .5 : s.t%1));
      attr(e.dot,{x:pos.x-4.5,y:pos.y-6});
    }
    const fixes = s.calls.filter(c => c.purpose === "fix");
    attr(loop,{visibility:fixes.length ? "visible":"hidden"});
    if (fixes.length) {
      const source = phaseFor(fixes.at(-1)) === "review" ? "review" : "check";
      const a = nodes.find(n => n.phase === source);
      const b = nodes.find(n => n.phase === "tasks" && n.task?.id === fixes.at(-1).task)
        || nodes.find(n => n.phase === "tasks");
      attr(loop.firstChild,{d:`M${a.x+61} ${a.y-42}V44H${b.x+b.w/2}V${b.y-42}`});
      write(loop.lastChild,t(fixes.length === 1 ? "oneFix" : "fixes",{count:number.format(fixes.length)}));
    }
  }
  function phaseFor(c) {
    return timeline.findLast(e => e.at <= c.started)?.phase || callPhase(c);
  }

  function makeScore() {
    const staff = $("staff");
    const focusId = notes?.find(n=>n.g === document.activeElement)?.c.id;
    staff.replaceChildren();
    width = Math.max(500,$("music").clientWidth-2);
    let y = 29;
    notes = [];
    const available = ($("music").clientHeight-y-4)/3;
    const layers = svg(staff,"g",{});
    for (const key of ["claude","chatgpt","gemini"]) {
      const p = players[key], lanes = [];
      const calls = run.calls.filter(c => provider(c.provider) === key).sort((a,b) => a.started-b.started);
      for (const c of calls) {
        const separation = (end-start)*18/(width-128);
        let lane = lanes.findIndex(last => last <= c.started);
        if (lane < 0) lane = lanes.length;
        lanes[lane] = Math.max(c.ended ?? Infinity,c.started+separation);
        const g = svg(layers,"g",{class:"note",fill:p.color});
        const title = p.name + ", " + job(run,c) + ", " + local(c.started);
        clickable(g,title,el => inspect(c,el,title));
        svg(g,"title",{},title);
        const bar = svg(g,"rect",{height:7,y:-4,rx:2});
        svg(g,"ellipse",{rx:8,ry:5.5,transform:"rotate(-24)"});
        svg(g,"path",{d:"M7 0V-14",stroke:p.color,"stroke-width":2});
        if (failed(c)) svg(g,"path",{d:"M-3 -3L3 3M-3 3L3 -3",stroke:"#23171c","stroke-width":2});
        notes.push({g,c,bar,lane});
      }
      const height = Math.max(32,available,lanes.length*22+10);
      const mid = y+height/2;
      svg(staff,"text",{x:6,y:mid+5,fill:p.color,"font-weight":600},p.name);
      for (let k=-2;k<=2;k++)
        svg(staff,"line",{x1:94,x2:width-12,y1:mid+k*5,y2:mid+k*5,stroke:"#765b5d"});
      for (const note of notes) if (note.y == null) note.y = mid+(note.lane-(lanes.length-1)/2)*22;
      y += height;
    }
    attr(staff,{width,height:y+2});
    bars = timeline.map(e => {
      const g = svg(staff,"g",{});
      svg(g,"path",{d:`M0 23V${y}`,stroke:"#bba097"});
      const text = svg(g,"text",{y:16,fill:"#e0cabe","font-size":13},lookup(phases,e.phase));
      return {g,e,text,len:text.getComputedTextLength()};
    });
    staff.append(layers);
    if (focusId != null) notes.find(n=>n.c.id===focusId)?.g.focus();
    head = svg(staff,"path",{d:`M-5 18H5L0 25ZM0 24V${y}`,fill:"#d2a24c",stroke:"#d2a24c","stroke-width":2,"pointer-events":"none"});
  }
  const staff = $("staff");
  function scrub(event) {
    if (!staff.hasPointerCapture(event.pointerId)) return;
    const u = (event.clientX-staff.getBoundingClientRect().left-105)/(width-128);
    cursor = start+Math.max(0,Math.min(1,u))*(end-start);
    playing = false;
    paint();
  }
  staff.addEventListener("pointerdown",event => {
    if (event.button !== 0 || event.target.closest(".note")) return;
    staff.setPointerCapture(event.pointerId);
    scrub(event);
  });
  staff.addEventListener("pointermove",scrub);
  function score(s) {
    const x = t => 105+(width-128)*Math.min(1,Math.max(0,(t-start)/Math.max(.001,end-start)));
    let right = 0;
    for (const b of bars) {
      const pos = x(b.e.at), shift = Math.min(0,width-pos-b.len-3);
      attr(b.g,{transform:`translate(${pos} 0)`});
      const show = pos+shift > right;
      attr(b.text,{x:shift,visibility:show ? "visible":"hidden"});
      if (show) right = pos+shift+b.len+8;
    }
    for (const n of notes) {
      const pos = x(n.c.started);
      attr(n.g,{transform:`translate(${pos} ${n.y})`,opacity:n.c.started > s.t ? .58 : 1});
      attr(n.bar,{width:Math.max(2,x(n.c.ended ?? end)-pos)});
    }
    attr(head,{transform:`translate(${x(s.t)} 0)`});
  }

  function closePanel() {
    revision++;
    selected = detail = null;
    panel.hidden = true;
    if (previousFocus?.isConnected) previousFocus.focus();
    else $("runs").focus();
  }
  function showMessage() {
    const text = detail?.[tab];
    write($("content"),text ?? (tab === "prompt" ? t("noPrompt") : t("noReply")));
    $("content").scrollTop = 0;
    $("copy").disabled = !text;
    write($("feedback"),"");
    attr($("sent"),{"aria-pressed":tab === "prompt"});
    attr($("reply"),{"aria-pressed":tab === "answer"});
  }
  function metadata(c) {
    const routes = "Python → " + (player(c.provider)?.name || c.provider);
    write($("subject"),routes);
    $("meta").replaceChildren();
    const phase = phaseFor(c);
    const data = [
      [t("phase"),lookup(phases,phase)],[t("job"),job(run,c)],[t("task"),titleOf(run,c) || t("none")],
      [t("model"),c.model],[t("started"),local(c.started)],[t("duration"),clock(c.ended == null ? duration(c,end) : c.seconds ?? duration(c,c.ended))],
      [t("tokens"),t("tokenCounts",{input:measured(c.tokens_in), cache:measured(c.tokens_cached), output:measured(c.tokens_out)})],
      [t("result"),c.ended == null ? t("running") : lookup(outcomes,c.outcome)]
    ];
    for (const [name,value] of data) {
      const dt = document.createElement("dt"), dd = document.createElement("dd");
      write(dt,name); write(dd,value || t("unknown"));
      $("meta").append(dt,dd);
    }
  }
  async function inspect(c,node,label,refresh = false) {
    const request = ++revision;
    if (!refresh) {
      previousFocus = node;
      panel.hidden = false;
      $("close").focus();
      tab = "prompt";
      detail = null;
      showMessage();
      $("meta").replaceChildren();
      write($("subject"),label);
    }
    selected = c;
    if (!c) {
      write($("content"),t("noCall"));
      return;
    }
    metadata(c);
    if (!refresh) write($("content"),t("loadingCall"));
    try {
      const result = await api("call",{...params(run),id:c.id});
      if (revision !== request) return;
      detail = result;
      metadata(result);
      showMessage();
    } catch {
      if (revision === request) {
        write($("content"),t("callError"));
        setTimeout(() => {
          if (revision === request) inspect(c,node,label,true);
        },2000);
      }
    }
  }
  $("close").onclick = closePanel;
  $("sent").onclick = () => { tab = "prompt"; showMessage(); };
  $("reply").onclick = () => { tab = "answer"; showMessage(); };
  $("copy").onclick = async () => {
    try {
      await navigator.clipboard.writeText(detail[tab]);
      write($("feedback"),t("copied"));
    } catch { write($("feedback"),t("copyError")); }
  };

  let busy = false, projectKey, undoTarget, feedbackTimer;
  function controls() {
    $("stop").hidden = run?.live !== true;
    $("resume").hidden = !(["bekliyor","basarisiz"].includes(run?.status) && run.phase !== "done");
    $("undo").hidden = !(run?.applied && !run.undone && run.phase === "done");
    for (const id of ["newJob","stop","resume","undo","request","project"]) $(id).disabled = busy;
    $("start").disabled = busy || !$("project").value;
    write($("start"),busy ? t("starting") : t("start"));
  }
  function projectsList(projects) {
    const key = JSON.stringify(projects);
    if (key === projectKey) return;
    projectKey = key;
    const select = $("project"), previous = select.value;
    select.replaceChildren(...projects.map(p => new Option(p.name,p.id)));
    if (previous && projects.some(p => String(p.id) === previous)) select.value = previous;
    else if (previous && $("request").value) select.selectedIndex = -1;
    if (!projects.length) select.append(new Option(t("noProject"),""));
    controls();
  }
  async function post(action, body) {
    if (busy) return;
    busy = true;
    clearTimeout(feedbackTimer);
    controls();
    const starting = action === "start";
    write($("jobError"),"");
    write($("actionFeedback"),"");
    try {
      const response = await fetch("/api/" + action, {
        method:"POST", headers:{"X-Ork-Token":token,"Content-Type":"application/json"},
        body:JSON.stringify(body), referrerPolicy:"no-referrer", redirect:"error"
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || result?.error) {
        write($(starting && $("jobDialog").open ? "jobError" : "actionFeedback"),
          result?.error ? lookup(serverErrors,result.error) : t("actionError",{code:response.status}));
        return;
      }
      if (starting) {
        $("jobDialog").close();
        $("request").value = "";
        requestedRun = result.run;
        if ($("viewer").hidden) view("showStage");
      }
      write($("actionFeedback"),{
        start:t("startSent"),stop:t("stopSent"),
        resume:t("resumeSent"),undo:t("undoSent")
      }[action]);
      feedbackTimer = setTimeout(() => write($("actionFeedback"),""),5000);
      poll();
    } catch {
      write($(starting && $("jobDialog").open ? "jobError" : "actionFeedback"),
        t("unreachable"));
    } finally {
      busy = false;
      controls();
    }
  }
  $("newJob").onclick = () => {
    write($("jobError"),"");
    if (run && !$("request").value && [...$("project").options].some(p => p.value === String(run.project_id)))
      $("project").value = run.project_id;
    controls();
    $("jobDialog").showModal();
  };
  $("project").onchange = controls;
  $("cancelJob").onclick = () => $("jobDialog").close();
  $("jobForm").onsubmit = e => {
    e.preventDefault();
    const request = $("request").value.trim();
    if (!request) {
      write($("jobError"),t("required"));
      $("request").focus();
      return;
    }
    post("start",{project:$("project").value,request});
  };
  for (const action of ["stop","resume"]) $(action).onclick = () => {
    if (run && !$(action).hidden) post(action,params(run));
  };
  $("undo").onclick = () => {
    undoTarget = identity(run);
    write($("undoText"),$("runs").selectedOptions[0].textContent);
    $("undoDialog").showModal();
  };
  $("cancelUndo").onclick = () => $("undoDialog").close();
  $("confirmUndo").onclick = () => {
    $("undoDialog").close();
    if (run && identity(run) === undoTarget && !$("undo").hidden) post("undo",params(run));
    else write($("actionFeedback"),t("changed"));
  };

  const measured = n => n == null ? t("unmeasured") : number.format(n);
  function renderStats({runs,models,estimate}) {
    const percentages = [runs,...Object.values(models)].some(item => item.success_rate > 1);
    const rate = n => n == null ? t("unmeasured") : percent.format(percentages ? n/100 : n);
    const totals = $("totals");
    totals.replaceChildren();
    for (const [key,label] of Object.entries({total:t("total"),basarili:t("succeeded"),basarisiz:t("failed"),
      bekliyor:t("waiting"),cakisma:t("conflict"),calisiyor:t("running"),success_rate:t("successRate")})) {
      const group = document.createElement("div");
      write(group.appendChild(document.createElement("dt")),label);
      write(group.appendChild(document.createElement("dd")),key === "success_rate" ? rate(runs[key]) : measured(runs[key]));
      totals.append(group);
    }
    $("models").replaceChildren();
    for (const name of ["Astra","Neon","Claude"]) {
      const m = models[name.toLowerCase()];
      const row = $("models").insertRow();
      const heading = document.createElement("th");
      heading.scope = "row";
      write(heading,name);
      row.append(heading);
      for (const value of [measured(m.calls),m.seconds == null ? t("unmeasured") : clock(m.seconds),
        m.calls ? rate(m.success_rate) : t("absent"),measured(m.tokens_in),measured(m.tokens_cached),measured(m.tokens_out)])
        write(row.insertCell(),value);
    }
    const savings = range(estimate.range_pct);
    write($("estimateTitle"),t("estimateTitle") + " · " + (lang === "en" ? savings+"%" : "%"+savings));
    write($("estimate"),t("estimate",{
      chatTokens:range(estimate.chat_tokens), chatTurns:range(estimate.chat_turns),
      orkTokens:range(estimate.ork_tokens), orkTurns:range(estimate.ork_turns)
    }));
    write($("statsStatus"),runs.total ? "" : t("noRuns"));
    $("statsData").hidden = false;
  }
  let statsRevision = 0;
  async function loadStats() {
    const id = ++statsRevision;
    $("statsData").hidden = true;
    write($("statsStatus"),t("loadingStats"));
    try {
      const data = await api("stats");
      if (id === statsRevision) renderStats(data);
    } catch {
      if (id === statsRevision) write($("statsStatus"),t("statsError"));
    }
  }
  const views = ["showStage","showFlow","showStats"];
  function view(id) {
    const stats = id === "showStats";
    $("viewer").hidden = stats;
    $("stats").hidden = !stats;
    document.querySelector(".clock").hidden = stats;
    $("stage").hidden = id !== "showStage";
    $("flow").hidden = id !== "showFlow";
    for (const button of views) attr($(button),{"aria-pressed":button === id});
    if (stats) {
      playing = false;
      loadStats();
    } else if (run) {
      if (id === "showFlow") makeGraph();
      makeScore();
      paint();
    }
  }
  for (const id of views) $(id).onclick = () => view(id);
  document.addEventListener("keydown",e => {
    if ($("jobDialog").open || $("undoDialog").open) return;
    if (e.key === "Escape" && !panel.hidden) { closePanel(); return; }
    if (e.ctrlKey || e.altKey || e.metaKey || e.target.matches("input, textarea, select")) return;
    if (/^[123]$/.test(e.key) && !e.repeat) view(views[Number(e.key)-1]);
  });
  $("play").onclick = () => {
    if (cursor == null || cursor >= end) cursor = start;
    playing = !playing;
    previous = performance.now();
    paint();
  };
  $("seek").oninput = () => {
    cursor = start + $("seek").valueAsNumber;
    playing = false;
    paint();
  };
  $("live").onclick = () => { cursor = null; playing = false; paint(); };
  function paint(now = performance.now()) {
    if (!run || $("viewer").hidden) return;
    if (run.live) end = Math.max(start,run.server_time+(now-synced)/1000);
    if (playing) {
      cursor = Math.min(end,cursor+Math.max(0,now-previous)*Number($("speed").value)/1000);
      if (cursor >= end) playing = false;
    }
    previous = now;
    state = stateAt(run,cursor ?? end);
    const waiting = run.status === "bekliyor" && !run.live && state.t >= end;
    const phaseLabel = !waiting ? lookup(phases,state.phase) : run.stopped ? t("stopped") :
      run.waiting === "network" ? t("network") : run.waiting ? t("quota") : t("waiting");
    const tests = run.tests && state.t >= end ? t("tests",{result:lookup(testResults,run.tests)}) : "";
    write($("phase"),tests ? phaseLabel + " · " + tests : phaseLabel);
    write($("elapsed"),clock(state.t-start));
    write($("end"),clock(end-start));
    write($("play"),playing ? t("pause") : t("play"));
    $("play").disabled = $("speed").disabled = $("seek").disabled = end <= start;
    $("live").disabled = cursor == null;
    $("seek").max = end-start;
    $("seek").value = state.t-start;
    attr($("seek"),{"aria-valuetext":clock(state.t-start)});
    if ($("flow").hidden) stage(state,now);
    else flow(state);
    score(state);
  }
  let frameId;
  function animate(now) {
    if (document.hidden) return;
    if (run && !$("viewer").hidden && now-previous >= 30) {
      if (playing || run.live) paint(now);
      else if (!reduced.matches && !$("stage").hidden) {
        previous = now;
        stage(state,now);
      }
    }
    frameId = requestAnimationFrame(animate);
  }
  document.addEventListener("visibilitychange",() => {
    cancelAnimationFrame(frameId);
    if (!document.hidden) {
      previous = performance.now();
      paint();
      frameId = requestAnimationFrame(animate);
    }
  });
  new ResizeObserver(() => {
    if (run && !$("viewer").hidden) { makeScore(); paint(); }
  }).observe($("music"));

  function reset() {
    if (!panel.hidden) closePanel();
    run = state = signature = cursor = null;
    controls();
    playing = false;
    main.hidden = $("legacy").hidden = true;
    $("message").hidden = false;
    write($("message"),t("loadingRun"));
    write($("elapsed"),"00:00");
    write($("phase"),"");
  }
  function receive(data) {
    if (run && identity(run) !== identity(data)) reset();
    run = data;
    controls();
    synced = performance.now();
    start = run.started ?? Math.min(...run.calls.map(c=>c.started),...run.events.map(e=>e.at),run.ended ?? run.server_time);
    end = Math.max(start,run.ended ?? (run.live ? run.server_time :
      Math.max(start,...run.calls.map(c=>c.ended ?? c.started+c.seconds),...run.events.map(e=>e.at))));
    if (cursor != null) cursor = Math.min(end,Math.max(start,cursor));
    $("legacy").hidden = !run.approx;
    main.hidden = false;
    $("message").hidden = true;
    const key = JSON.stringify([run.tasks,run.events,run.phase,run.ended,
      run.calls.map(c=>[c.id,c.started,c.ended,c.provider,c.task,c.outcome,c.purpose])]);
    if (signature !== key) {
      signature = key;
      timeline = boundaries(run);
      if (!$("viewer").hidden) makeScore();
      if (!$("flow").hidden) makeGraph();
      if (selected && selected.ended == null) {
        const fresh = run.calls.find(c=>c.id===selected.id);
        if (fresh?.ended != null) inspect(fresh,previousFocus,"",true);
      }
    }
    paint();
  }

  async function poll() {
    if (pending) return;
    pending = true;
    try {
      const {runs,projects = []} = await api("runs");
      projectsList(projects);
      const select = $("runs");
      const linked = requestedRun && runs.find(r=>r.run_id === requestedRun);
      if (linked) requestedRun = null;
      const choice = linked || runs.find(r=>identity(r)===select.value) || runs[0];
      if (run && choice && identity(run) !== identity(choice)) reset();
      const options = runs.map(r => [identity(r),[r.project_name,r.request.split(/\r?\n/)[0],
        statusLabel(r.status)].join(" · ")]);
      const key = JSON.stringify(options);
      if (key !== optionsKey) {
        optionsKey = key;
        select.replaceChildren();
        for (const [value,label] of options) {
          const option = document.createElement("option");
          option.value = value;
          write(option,label);
          select.append(option);
        }
        select.disabled = !choice;
      }
      if (choice && select.value !== identity(choice)) select.value = identity(choice);
      if (!choice) {
        reset();
        write($("message"),t("empty"));
      } else {
        const data = await api("run",params(choice));
        if (identity(data) === select.value) receive(data);
      }
      $("offline").hidden = true;
    } catch {
      $("offline").hidden = false;
    } finally { pending = false; }
  }
  $("runs").onchange = () => {
    requestedRun = null;
    write($("actionFeedback"),"");
    reset();
    poll();
  };
  poll();
  setInterval(poll,1000);
  frameId = requestAnimationFrame(animate);
}

if (typeof document !== "undefined") startScene();
