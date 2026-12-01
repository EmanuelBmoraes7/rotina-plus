"use strict";
/*
 * Rotina+ — interface (sem framework).
 *
 * Seções: utilitários → relógio do servidor → API → telas (hoje, dia, mês, adicionar, ajustes) → ações → início.
 * Datas circulam como texto "AAAA-MM-DD" no fuso do SERVIDOR (Palmas), nunca no fuso do aparelho.
 */

// ===================== utilitários =====================
const $ = (id) => document.getElementById(id);
const DOW = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];
const ICON = { evento: "📌", rotina: "🔁", tarefa: "🎯", pausa: "☕" };
const PRIORITY = { 1: "baixa", 2: "média", 3: "alta" };
const PERIOD = { manha: "manhã", tarde: "tarde", noite: "noite" };
const PX_PER_HOUR = 60;

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const toMin = (hm) => { const [h, m] = hm.split(":").map(Number); return h * 60 + m; };
const span = (i) => toMin(i.end) - toMin(i.start);
const dur = (m) => { m = Math.round(m); const h = Math.floor(m / 60), r = m % 60; return h && r ? `${h}h${String(r).padStart(2, "0")}` : h ? `${h}h` : `${r}min`; };
const br = (iso) => iso.split("-").reverse().slice(0, 2).join("/");
const isHidden = (id) => $(id).classList.contains("hide");

// datas ISO sem fuso: a aritmética usa UTC para não sofrer com horário de verão
const isoToUTC = (iso) => { const [y, m, d] = iso.split("-").map(Number); return new Date(Date.UTC(y, m - 1, d)); };
const utcToISO = (d) => d.toISOString().slice(0, 10);
const addDays = (iso, n) => { const d = isoToUTC(iso); d.setUTCDate(d.getUTCDate() + n); return utcToISO(d); };
const weekday0 = (iso) => (isoToUTC(iso).getUTCDay() + 6) % 7; // 0 = segunda
const fmtDate = (iso, opts) => isoToUTC(iso).toLocaleDateString("pt-BR", { timeZone: "UTC", ...opts });

function toast(msg, ms = 3200) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("on");
  clearTimeout(t._timer);
  t._timer = setTimeout(() => t.classList.remove("on"), ms);
}

function showWarnings(list) {
  $("warn").classList.toggle("hide", !(list && list.length));
  $("warnList").innerHTML = (list || []).map((x) => `<li>${esc(x)}</li>`).join("");
}

// ===================== relógio do servidor =====================
const clock = {
  tz: "America/Araguaina",
  skewMs: 0, // diferença entre o relógio do servidor e o do aparelho
  async sync() {
    const r = await api("/api/now");
    this.tz = r.tz;
    this.skewMs = Date.parse(r.now) - Date.now();
  },
  /** Agora no fuso do servidor: { date: "AAAA-MM-DD", minutes, hour } */
  now() {
    const parts = Object.fromEntries(
      new Intl.DateTimeFormat("en-CA", { timeZone: this.tz, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" })
        .formatToParts(new Date(Date.now() + this.skewMs))
        .map((p) => [p.type, p.value]),
    );
    const hour = Number(parts.hour), minute = Number(parts.minute), second = Number(parts.second);
    return { date: `${parts.year}-${parts.month}-${parts.day}`, hour, minutes: hour * 60 + minute + second / 60 };
  },
  today() { return this.now().date; },
};

// ===================== API =====================
function errorMessage(detail, fallback) {
  if (!detail) return fallback;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((e) => String(e.msg || e).replace(/^Value error, /, "")).join(" · ");
  if (detail.message) return detail.message;
  return fallback;
}

/** Vira true quando a página está sendo fechada/recarregada: requisições cortadas não são erro. */
let leaving = false;
window.addEventListener("pagehide", () => { leaving = true; });
window.addEventListener("pageshow", () => { leaving = false; });

async function api(path, options = {}) {
  let r;
  try {
    r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  } catch {
    if (leaving) return new Promise(() => {}); // a página está saindo: não mostra erro
    throw new Error("Sem conexão. Confira a internet e tente de novo.");
  }
  if (r.status === 401) {
    location.href = "/login";
    throw new Error("Faça login");
  }
  if (!r.ok) {
    let detail = null;
    try { detail = (await r.json()).detail; } catch { /* corpo não-JSON */ }
    const err = new Error(errorMessage(detail, `Erro ${r.status}`));
    err.detail = detail;
    throw err;
  }
  return r.status === 204 ? null : r.json();
}

/** Executa uma ação de tela mostrando o erro em vez de falhar em silêncio. */
const safe = (fn) => async (...args) => {
  try { return await fn(...args); } catch (e) { toast("Ops: " + e.message, 5000); }
};

/** Garante que só a resposta mais recente de cada tela seja desenhada (cliques rápidos). */
const latest = {};
const ticket = (name) => (latest[name] = (latest[name] || 0) + 1);
const isLatest = (name, t) => latest[name] === t;

// ===================== estado =====================
const state = {
  settings: {},
  day: null, // dia aberto na aba "Hoje"
  month: null, // { y, m } aberto na aba "Mês"
  today: null, // "hoje" no fuso do servidor
  dayItems: [],
  todayItems: [],
};

// ===================== navegação =====================
document.querySelectorAll("[data-tab]").forEach((b) => (b.onclick = () => show(b.dataset.tab)));

function show(tab) {
  document.querySelectorAll("[data-tab]").forEach((b) => {
    const on = b.dataset.tab === tab;
    b.classList.toggle("on", on);
    if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
  });
  ["dia", "mes", "add", "cfg"].forEach((t) => {
    const s = $("tab-" + t);
    s.classList.toggle("hide", t !== tab);
    if (t === tab) { s.classList.remove("fade"); void s.offsetWidth; s.classList.add("fade"); }
  });
  safe({ mes: renderMonth, dia: renderDay, add: renderLists, cfg: renderSettings }[tab])();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

// ===================== hoje (cartão do topo) =====================
function renderHero() {
  const now = clock.now();
  const name = (state.settings.user_name || "").trim();
  $("hello").textContent = now.hour < 12 ? "☀️ Bom dia" : now.hour < 18 ? "🌤️ Boa tarde" : "🌙 Boa noite";
  $("greet").innerHTML = name ? `Oi, <span class="grad-text">${esc(name)}</span>! ✨` : `Seu dia, <span class="grad-text">organizado</span> ✨`;
  $("todayDate").textContent = fmtDate(now.date, { weekday: "long", day: "numeric", month: "long" });

  const items = state.todayItems, nm = now.minutes;
  const cur = items.find((i) => toMin(i.start) <= nm && nm < toMin(i.end));
  const next = items.find((i) => toMin(i.start) > nm);
  let html;
  if (cur) {
    const pct = ((nm - toMin(cur.start)) / span(cur)) * 100;
    html = `<div class="now"><div class="dot"></div><div class="grow"><b>${ICON[cur.kind] || ""} ${esc(cur.title)}</b>
      <span class="left">faltam ${dur(toMin(cur.end) - nm)}</span> <span>· até ${cur.end}${next ? ` · depois: ${esc(next.title)}` : ""}</span>
      <div class="bar"><i style="width:${pct}%"></i></div></div></div>`;
  } else if (next) {
    html = `<div class="now"><div class="dot" style="background:var(--violet)"></div><div><b>Próxima: ${esc(next.title)}</b><span>às ${next.start} · em ${dur(toMin(next.start) - nm)}</span></div></div>`;
  } else if (items.length) {
    html = `<div class="now"><div class="dot" style="background:var(--rose)"></div><div><b>Dia concluído 💜</b><span>Hora de descansar.</span></div></div>`;
  } else {
    html = `<div class="now"><div class="dot" style="background:var(--sky)"></div><div><b>Nada por aqui ainda</b><span>Vá em <b>Adicionar</b> e conte o que tem no mês.</span></div></div>`;
  }
  $("curBox").innerHTML = html;

  const tasks = items.filter((i) => i.kind === "tarefa");
  const total = tasks.reduce((a, i) => a + span(i), 0);
  const done = tasks.filter((i) => i.done).reduce((a, i) => a + span(i), 0);
  const pct = total ? Math.round((done / total) * 100) : 0;
  $("ringPct").textContent = pct + "%";
  $("ringArc").style.strokeDashoffset = 351.86 * (1 - pct / 100);
  $("ringSub").textContent = total ? `${dur(done)} de ${dur(total)}` : "sem tarefas hoje";

  const count = (k) => items.filter((i) => i.kind === k).length;
  $("heroChips").innerHTML = [["evento", "compromisso"], ["rotina", "rotina"], ["tarefa", "tarefa"]]
    .filter(([k]) => count(k))
    .map(([k, label]) => `<span class="pill"><i style="background:var(--${k})"></i>${count(k)} ${label}${count(k) > 1 ? "s" : ""}</span>`)
    .join("");
}

async function loadToday() {
  const t = ticket("today"), day = clock.today();
  const items = await api(`/api/plan?start=${day}&end=${day}`);
  if (!isLatest("today", t)) return;
  state.todayItems = items;
  renderHero();
}

// ===================== dia =====================
/** Minutos livres dentro do horário do dia (blocos sobrepostos contam uma vez só). */
function freeMinutes(items, dayStart, dayEnd) {
  const busy = items.map((i) => [Math.max(dayStart, toMin(i.start)), Math.min(dayEnd, toMin(i.end))]).filter(([a, b]) => b > a).sort((x, y) => x[0] - y[0]);
  let used = 0, curStart = null, curEnd = null;
  for (const [a, b] of busy) {
    if (curEnd === null || a > curEnd) { if (curEnd !== null) used += curEnd - curStart; curStart = a; curEnd = b; }
    else curEnd = Math.max(curEnd, b);
  }
  if (curEnd !== null) used += curEnd - curStart;
  return Math.max(0, dayEnd - dayStart - used);
}

async function renderDay() {
  const t = ticket("day"), day = state.day, isToday = day === clock.today();
  const items = await api(`/api/plan?start=${day}&end=${day}`);
  if (!isLatest("day", t)) return;
  state.dayItems = items;
  if (isToday) { state.todayItems = items; renderHero(); }

  $("dTitle").textContent = isToday ? "Sua agenda de hoje" : fmtDate(day, { weekday: "long", day: "numeric", month: "long" });
  drawTimeline(items, isToday);
  drawDayStats(items);
}

function drawTimeline(items, isToday) {
  const tl = $("tl");
  if (!items.length) {
    tl.style.height = "auto";
    tl.innerHTML = `<div class="empty" style="margin-left:-58px"><div class="big">🌸</div>Dia livre! Aproveite.</div>`;
    return;
  }
  const s0 = Math.min(toMin(state.settings.day_start || "07:00"), ...items.map((i) => toMin(i.start)));
  const e0 = Math.max(toMin(state.settings.day_end || "22:00"), ...items.map((i) => toMin(i.end)));
  const H0 = Math.floor(s0 / 60), H1 = Math.min(24, Math.ceil(e0 / 60));
  const y = (m) => (m / 60 - H0) * PX_PER_HOUR;
  const nm = clock.now().minutes;

  let h = "";
  for (let H = H0; H <= H1; H++) h += `<div class="hr" style="top:${(H - H0) * PX_PER_HOUR}px"><span>${String(H).padStart(2, "0")}:00</span></div>`;
  items.forEach((i, idx) => {
    const top = y(toMin(i.start)) + 1, height = Math.max(24, y(toMin(i.end)) - top - 3);
    const live = isToday && toMin(i.start) <= nm && nm < toMin(i.end);
    const control = i.kind === "tarefa"
      ? `<input type="checkbox" class="chk" ${i.done ? "checked" : ""} data-id="${i.id}" aria-label="Concluir: ${esc(i.title)}">`
      : `<span class="ico" aria-hidden="true">${ICON[i.kind]}</span>`;
    h += `<div class="blk ${i.kind} ${i.done ? "done" : ""} ${height < 46 ? "compact" : ""} ${live ? "live" : ""}" style="top:${top}px;height:${height}px;animation-delay:${idx * 30}ms">
      ${control}<div class="inner"><b>${esc(i.title)}</b><span class="t">${i.start} – ${i.end} · ${dur(span(i))}</span></div></div>`;
  });
  if (isToday && nm >= H0 * 60 && nm <= H1 * 60) h += `<div class="nowline" style="top:${y(nm)}px"></div>`;
  tl.style.height = (H1 - H0) * PX_PER_HOUR + 8 + "px";
  tl.innerHTML = h;
  tl.querySelectorAll(".chk").forEach((c) => (c.onchange = () => toggleDone(c)));
}

async function toggleDone(checkbox) {
  checkbox.disabled = true;
  try {
    await api(`/api/plan/${checkbox.dataset.id}`, { method: "PATCH", body: JSON.stringify({ done: checkbox.checked }) });
    toast(checkbox.checked ? "Arrasou! Tarefa concluída 💜" : "Tarefa reaberta");
    await renderDay();
  } catch (e) {
    checkbox.checked = !checkbox.checked; // volta ao estado real
    toast("Não deu para salvar: " + e.message, 5000);
  } finally {
    checkbox.disabled = false;
  }
}

function drawDayStats(items) {
  const sum = (k) => items.filter((i) => i.kind === k).reduce((a, i) => a + span(i), 0);
  const done = items.filter((i) => i.kind === "tarefa" && i.done).reduce((a, i) => a + span(i), 0);
  const free = freeMinutes(items, toMin(state.settings.day_start || "07:00"), toMin(state.settings.day_end || "22:00"));
  const stat = (bg, ic, label, value) => `<div class="stat"><div class="ic" style="background:${bg}">${ic}</div><span>${label}</span><b>${value}</b></div>`;
  $("dStats").innerHTML =
    stat("var(--evento-bg)", "📌", "Compromissos", dur(sum("evento"))) +
    stat("var(--rotina-bg)", "🔁", "Rotinas", dur(sum("rotina"))) +
    stat("var(--tarefa-bg)", "🎯", "Tarefas", dur(sum("tarefa"))) +
    stat("#f3edff", "✅", "Concluído", dur(done)) +
    stat("#e8f6ff", "🌿", "Tempo livre", dur(free));
}

$("dPrev").onclick = safe(() => { state.day = addDays(state.day, -1); return renderDay(); });
$("dNext").onclick = safe(() => { state.day = addDays(state.day, 1); return renderDay(); });
$("dToday").onclick = safe(() => { state.day = clock.today(); return renderDay(); });

// ===================== mês =====================
async function renderMonth() {
  const t = ticket("month"), { y, m } = state.month;
  const first = `${y}-${String(m + 1).padStart(2, "0")}-01`;
  const start = addDays(first, -weekday0(first));
  const daysInMonth = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
  const cells = Math.ceil((weekday0(first) + daysInMonth) / 7) * 7;
  const items = await api(`/api/plan?start=${start}&end=${addDays(start, cells - 1)}`);
  if (!isLatest("month", t)) return;

  $("mTitle").textContent = fmtDate(first, { month: "long", year: "numeric" });
  const byDay = {};
  items.forEach((i) => (byDay[i.date] = byDay[i.date] || []).push(i));
  const today = clock.today();
  let h = DOW.map((d) => `<div class="dow">${d}</div>`).join("");
  for (let n = 0; n < cells; n++) {
    const k = addDays(start, n), d = isoToUTC(k);
    const list = (byDay[k] || []).filter((x) => x.kind !== "pausa");
    const taskMin = list.filter((x) => x.kind === "tarefa").reduce((a, x) => a + span(x), 0);
    const label = `${fmtDate(k, { weekday: "long", day: "numeric", month: "long" })}${list.length ? "" : ", livre"}`;
    h += `<div class="cell ${d.getUTCMonth() !== m ? "out" : ""} ${k === today ? "today" : ""}" data-d="${k}" role="button" tabindex="0"${k === today ? ' aria-current="date"' : ""}>
      <span class="sr-only">${esc(label)}:</span>
      <div class="n" aria-hidden="true"><b>${d.getUTCDate()}</b>${taskMin ? `<span>🎯 ${dur(taskMin)}</span>` : ""}</div>
      ${list.slice(0, 4).map((x) => `<div class="chip ${x.kind} ${x.done ? "done" : ""}" title="${esc(x.start + "–" + x.end + " " + x.title)}">${x.start} ${esc(x.title)}</div>`).join("")}
      ${list.length > 4 ? `<div class="more">+${list.length - 4} mais</div>` : ""}
      <div class="dots">${list.slice(0, 6).map((x) => `<i style="background:var(--${x.kind})"></i>`).join("")}</div></div>`;
  }
  $("mGrid").innerHTML = h;
  document.querySelectorAll(".cell").forEach((c) => {
    const open = () => { state.day = c.dataset.d; show("dia"); };
    c.onclick = open;
    c.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } };
  });
}

const shiftMonth = (delta) => { const { y, m } = state.month; const d = new Date(Date.UTC(y, m + delta, 1)); state.month = { y: d.getUTCFullYear(), m: d.getUTCMonth() }; };
const currentMonth = () => { const [y, m] = clock.today().split("-").map(Number); return { y, m: m - 1 }; };
$("mPrev").onclick = safe(() => { shiftMonth(-1); return renderMonth(); });
$("mNext").onclick = safe(() => { shiftMonth(1); return renderMonth(); });
$("mToday").onclick = safe(() => { state.month = currentMonth(); return renderMonth(); });

// ===================== adicionar =====================
async function renderLists() {
  const [events, routines, tasks] = await Promise.all(["events", "routines", "tasks"].map((t) => api("/api/" + t)));
  const del = (table, id) => `<button class="x" data-del-table="${table}" data-del-id="${id}" aria-label="Excluir" title="Excluir">✕</button>`;
  const none = (text) => `<li class="mut small">${text}</li>`;
  $("lEvents").innerHTML = events.length
    ? events.map((e) => `<li><span class="badge" style="background:var(--evento-bg);color:#c2185b">${br(e.date)}</span><span class="grow"><b>${esc(e.title)}</b><br><span class="mut small">${e.start} – ${e.end}${e.category === "google" ? " · Google" : ""}</span></span>${del("events", e.id)}</li>`).join("")
    : none("Nenhum compromisso ainda.");
  $("lRoutines").innerHTML = routines.length
    ? routines.map((r) => `<li><span class="badge" style="background:var(--rotina-bg);color:#5b3fd6">${r.days.split(",").map((d) => DOW[d]).join(" · ")}</span><span class="grow"><b>${esc(r.title)}</b><br><span class="mut small">${r.start} – ${r.end}</span></span>${del("routines", r.id)}</li>`).join("")
    : none("Nenhuma rotina ainda.");
  $("lTasks").innerHTML = tasks.length
    ? tasks.map((t) => {
        const extra = [PERIOD[t.preferred] && " · " + PERIOD[t.preferred], t.start_date && " · a partir de " + br(t.start_date)].filter(Boolean).join("");
        return `<li><span class="badge" style="background:var(--tarefa-bg);color:#0d7d6b">${dur(t.total_minutes)}</span><span class="grow"><b>${esc(t.title)}</b><br><span class="mut small">até ${br(t.deadline)} · prioridade ${PRIORITY[t.priority]}${esc(extra)}</span></span>${del("tasks", t.id)}</li>`;
      }).join("")
    : none("Nenhuma tarefa ainda.");
}

document.addEventListener("click", safe(async (e) => {
  const b = e.target.closest("[data-del-table]");
  if (!b || !confirm("Excluir? Sua rotina será reorganizada.")) return;
  await api(`/api/${b.dataset.delTable}/${b.dataset.delId}`, { method: "DELETE" });
  await generate(true);
  await renderLists();
}));

document.querySelectorAll(".excard").forEach((c) => (c.onclick = () => {
  const box = $("bulk");
  box.value = (box.value.trim() ? box.value.trimEnd() + "\n" : "") + c.dataset.ex;
  box.focus();
}));

$("imp").onclick = async () => {
  const text = $("bulk").value, replace = $("impReplace").checked;
  if (!text.trim()) return toast("Escreva algo primeiro 🙂");
  if (replace && !confirm("Apagar tudo e começar do zero?")) return;
  try {
    const r = await api("/api/import", { method: "POST", body: JSON.stringify({ text, replace }) });
    $("impRes").innerHTML =
      `<span class="pill" style="border-color:#bfeadf;background:#effbf7">✨ ${r.events} compromissos · ${r.routines} rotinas · ${r.tasks} tarefas · ${r.plan.created} blocos até ${br(r.plan.until)}</span>` +
      (r.errors.length ? `<div style="color:#c2185b;margin-top:10px;font-size:13px">${r.errors.map(esc).join("<br>")}</div>` : "");
    if (!r.errors.length) $("bulk").value = "";
    showWarnings(r.plan.warnings);
    await Promise.all([renderLists(), loadToday()]);
    toast("Tudo organizado! ✨");
  } catch (e) {
    const errors = e.detail && e.detail.errors;
    $("impRes").innerHTML = errors
      ? `<div style="color:#c2185b;font-size:13px"><b>${esc(e.message)}</b><br>${errors.map(esc).join("<br>")}</div>`
      : "";
    toast("Ops: " + e.message, 5000);
  }
};

$("gpull").onclick = safe(async () => {
  const r = await api("/api/gcal/pull", { method: "POST" });
  toast(`Google: ${r.imported} novos · ${r.updated} alterados · ${r.removed} removidos`);
  await generate(true);
  await renderLists();
});

// ===================== ajustes =====================
async function renderSettings() {
  state.settings = await api("/api/settings");
  const form = $("cfgForm");
  Object.entries(state.settings).forEach(([k, v]) => {
    const el = form.querySelector(`[name=${k}]`);
    if (!el) return;
    if (el.type === "checkbox") el.checked = v; else el.value = v;
  });
  try { $("icsUrl").textContent = (await api("/api/ics-url")).url; } catch { $("icsUrl").textContent = location.origin + "/calendar.ics"; }
}

$("cfgSave").onclick = safe(async () => {
  const body = {};
  for (const el of $("cfgForm").querySelectorAll("[name]")) {
    if (el.type === "number" && el.value.trim() === "") {
      el.focus();
      throw new Error(`preencha "${el.labels && el.labels[0] ? el.labels[0].textContent : el.name}"`);
    }
    body[el.name] = el.type === "checkbox" ? el.checked : el.type === "number" ? Number(el.value) : el.value;
  }
  state.settings = await api("/api/settings", { method: "PUT", body: JSON.stringify(body) });
  await generate(true);
  renderHero();
  toast("Ajustes salvos e rotina reorganizada 💜");
});

// ===================== ações =====================
async function generate(silent) {
  const r = await api("/api/plan/generate", { method: "POST", body: "{}" });
  showWarnings(r.warnings);
  if (!silent) toast(`✨ Mês organizado: ${r.created} blocos até ${br(r.until)}`);
  await loadToday();
  if (!isHidden("tab-mes")) await renderMonth();
  if (!isHidden("tab-dia")) await renderDay();
}

$("gen").onclick = $("fab").onclick = safe(() => generate(false));
$("logout").onclick = async () => { await fetch("/api/logout", { method: "POST" }); location.href = "/login"; };
$("logoutAll").onclick = safe(async () => {
  if (!confirm("Sair de todos os aparelhos? Vai ser preciso digitar a senha de novo em cada um.")) return;
  await api("/api/logout-all", { method: "POST" });
  location.href = "/login";
});
$("test").onclick = $("test2").onclick = safe(async () => {
  await api("/api/test", { method: "POST" });
  toast("Mensagem enviada no WhatsApp 📲");
});
$("gpush").onclick = $("gpush2").onclick = safe(async () => {
  toast("Enviando para o Google Agenda…");
  const r = await api("/api/gcal/push", { method: "POST" });
  toast(`🗓️ ${r.created} eventos no Google Agenda`, 5000);
});

// ===================== atualização periódica =====================
/** A cada 30 s (e ao voltar para o app): acompanha a virada do dia e atualiza o "agora". */
async function refresh() {
  if (document.hidden) return;
  const today = clock.today();
  if (today !== state.today) {
    const wasOnToday = state.day === state.today;
    state.today = today;
    if (wasOnToday) state.day = today;
    await loadToday();
  }
  renderHero();
  if (!isHidden("tab-dia") && state.day === today) await renderDay();
}

document.addEventListener("visibilitychange", () => { if (!document.hidden) safe(refresh)(); });

// ===================== início =====================
safe(async () => {
  await clock.sync();
  state.today = state.day = clock.today();
  state.month = currentMonth();
  state.settings = await api("/api/settings");
  await renderDay();
  setInterval(safe(refresh), 30_000);
  setInterval(() => clock.sync().catch(() => {}), 30 * 60_000); // ressincroniza o relógio a cada 30 min
})();
