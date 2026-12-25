"use strict";
/* The Bandeja page. State lives in the correction log: one line {id, field, before, after,
   reviewer, at} per change. The browser keeps it (localStorage) or, when the server runs with a
   review log, the team file keeps it. No framework and no build step. */

const STORE = "bandeja.log.v1", WHO = "bandeja.reviewer";
const S = {
  cfg: null, list: [], seed: [], mine: [], filter: "all", team: "", selected: null,
  detail: null,
  // The claim the keys S and N answer: {id, model, i}. `open` holds the drafts a person folded
  // or unfolded by hand; a decided draft folds itself until then.
  cur: null, open: new Map(), reveal: false,
};
// A no-break space keeps «38 %» on one line.
const PCT = "\u00a0%";
const $ = (id) => document.getElementById(id);

// The page's CSP refuses style attributes (Chrome logs an error and drops them), so attrs carry
// classes from bandeja.css, never a style.
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid);
  return el;
}

// The static copy (GitHub Pages) has no server: its page names a JSON file in <body data-bundle>
// holding what the API would answer. Corrections stay in the browser and the review files are
// written here.
let BUNDLE = null;
const BUNDLE_URL = document.body.dataset.bundle;
const STATIC = typeof BUNDLE_URL === "string";

async function staticApi(path, body) {
  BUNDLE = BUNDLE || await (await fetch(BUNDLE_URL)).json();
  const one = path.match(/^\/api\/bandeja\/complaints\/(\d+)$/);
  if (one) return BUNDLE.details[one[1]];
  if (path === "/api/bandeja/config") return BUNDLE.config;
  if (path === "/api/bandeja/complaints") return BUNDLE.complaints;
  if (path === "/api/bandeja/examples") return BUNDLE.examples;
  if (path === "/api/bandeja/export") {
    const cfpb = {}, drafts = [];
    for (const c of BUNDLE.complaints) cfpb[c.id] = c.cfpb_label;
    for (const d of Object.values(BUNDLE.details))
      for (const dr of d.drafts) drafts.push({ id: d.id, model: dr.model, claims: dr.claims.length });
    return BandejaFiles.files(body.log, cfpb, drafts);
  }
  throw new Error("Esta copia no tiene servidor: eso solo funciona en la demo en vivo.");
}

async function api(path, body) {
  if (STATIC) return staticApi(path, body);
  const res = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Error ${res.status}`);
  return data;
}

function say(text) { const n = $("notice"); n.textContent = text; n.hidden = !text; }

// ---- the log -------------------------------------------------------------------------------

// The seed holds the two example decisions: shown as decided, never exported or counted, so a
// team's files and numbers hold only its own staff's lines.
const log = () => S.seed.concat(S.mine);
// Rebuilt once per render: every row of the list reads it.
let LATEST = null;
const latest = () => { if (!LATEST) { LATEST = new Map(); for (const e of log()) LATEST.set(`${e.id}|${e.field}`, e); } return LATEST; };
const value = (id, field) => { const e = latest().get(`${id}|${field}`); return e ? e.after : null; };
const statusOf = (id) => value(id, "status") || "Nueva";
const finalOf = (id) => value(id, "final_label");

async function record(id, field, after, beforeRender) {
  const who = $("reviewer").value.trim();
  if (!who) { say("Escribe tu nombre en «Revisor» antes de cambiar algo: cada cambio queda con quién lo hizo."); markReviewer(true); $("reviewer").focus(); return; }
  const before = value(id, field);
  // Compared with the reviewer's own last line, so re-picking an example's label makes it theirs.
  const own = S.mine.findLast((e) => e.id === id && e.field === field);
  if (JSON.stringify(own ? own.after : before) === JSON.stringify(after) && (own || before === null)) return;
  const at = new Date().toISOString();
  const entries = [{ id, field, before, after, reviewer: who, at }];
  const status = statusOf(id);
  const want = field === "outcome" && after ? "Cerrada"
    : field.startsWith("draft:") && after === "approved" ? "Respondida"
    : status === "Nueva" && field !== "status" && field !== "complaint" ? "En revisión" : null;
  if (want && status !== "Cerrada" && want !== status) entries.push({ id, field: "status", before: status, after: want, reviewer: who, at });
  say("");
  try {
    if (S.cfg.storage === "file") S.mine = await api("/api/bandeja/log", { entries });
    else { S.mine.push(...entries); localStorage.setItem(STORE, JSON.stringify(S.mine)); }
  } catch (e) { say(`No se guardó el cambio: ${e.message}`); return; }
  if (beforeRender) beforeRender();
  render();
}

function markReviewer(asked) {
  const empty = !$("reviewer").value.trim();
  $("reviewer-field").classList.toggle("needs", empty);
  $("reviewer").setAttribute("aria-invalid", String(empty && asked));
}

// ---- complaints ----------------------------------------------------------------------------

function newComplaints() {
  return log().filter((e) => e.field === "complaint" && e.after).map((e) => ({
    id: e.id, date: e.at.slice(0, 10), company: "Queja nueva", cfpb_label: null, new: true,
    local_label: e.after.label, local_confidence: e.after.confidence, team: e.after.team, flagged: false,
    data: e.after,
  }));
}
const all = () => newComplaints().concat(S.list);
const shown = () => all().filter((c) =>
  (S.filter === "all" || (S.filter === "review" && c.flagged) || (S.filter === "decided" && finalOf(c.id))) &&
  (!S.team || c.team === S.team));

function renderFilters() {
  const items = all();
  const defs = [["all", `Todas · ${items.length}`], ["review", `Por revisar · ${items.filter((c) => c.flagged).length}`],
    ["decided", `Decididas · ${items.filter((c) => finalOf(c.id)).length}`]];
  const box = $("filters"); box.replaceChildren();
  for (const [key, text] of defs) box.append(h("button", { "aria-pressed": String(S.filter === key), onclick: () => { S.filter = key; render(); } }, text));
}

// Screen names are Spanish; the CFPB's name stays in the data, in the tooltip and beside the
// Spanish one where there is room.
const es = (label) => (S.cfg.labels_es && S.cfg.labels_es[label]) || label;
const named = (label) => es(label) === label ? label : `${es(label)} (${label})`;
const cat = (label) => h("abbr", { title: `CFPB: ${label}` }, es(label));

function renderList() {
  const ul = $("list"); ul.replaceChildren();
  const rows = shown();
  if (!rows.length) ul.append(h("li", { class: "empty" }, "No hay quejas con este filtro."));
  for (const c of rows) {
    const st = statusOf(c.id), decided = finalOf(c.id);
    // The visible row repeats the company, tags and counts; the name read aloud keeps to what tells rows apart.
    const name = `${c.new ? "Queja nueva" : `Queja ${c.id}`}, ${es(c.local_label)}, ${st}${c.flagged ? ", por revisar" : ""}`;
    ul.append(h("li", {}, h("button", { "aria-current": String(S.selected === c.id), "aria-label": name, "data-id": c.id, onclick: () => select(c.id) },
      h("div", { class: "row between" }, h("span", { class: "id" }, `${c.new ? "nueva" : c.id} · ${c.date}`), h("span", { class: "badge" }, st)),
      h("div", { class: "lbl" }, c.company),
      h("div", { class: "row" },
        h("span", { class: "lbl" }, cat(c.local_label), ` · ${Math.round(c.local_confidence * 100)}${PCT}`),
        h("span", { class: "badge accent" }, c.team),
        c.flagged && h("span", { class: "badge" }, "por revisar"),
        c.drafts > 0 && h("span", { class: "badge" }, `${c.drafts} borradores`),
        decided && h("span", { class: "badge ok" }, "decidida")))));
  }
}

async function select(id) {
  S.selected = id;
  S.detail = null;
  const c = newComplaints().find((x) => x.id === id);
  if (c) S.detail = { ...c, text: c.data.text, drafts: [] };
  else {
    try { S.detail = await api(`/api/bandeja/complaints/${id}`); } catch (e) { say(e.message); }
  }
  S.cur = null;
  render();
  if (S.detail && window.matchMedia("(max-width: 800px)").matches) $("detail").scrollIntoView({ block: "start" });
}

// Rows in the order the list shows them, for J, K and the previous and next buttons.
function step(by) {
  const rows = shown(), at = rows.findIndex((c) => c.id === S.selected);
  const next = rows[at < 0 ? (by > 0 ? 0 : rows.length - 1) : at + by];
  if (next) { S.reveal = true; select(next.id); }
}

function seg(options, current, onpick) {
  return h("span", { class: "seg" }, options.map(([val, text, cls]) =>
    h("button", { class: cls, "aria-pressed": String(current === val), onclick: () => onpick(current === val ? null : val) }, text)));
}

function renderDetail() {
  const box = $("detail"); box.replaceChildren();
  const d = S.detail;
  if (!d) { box.append(h("p", { class: "empty" }, "Elige una queja de la lista.")); return; }
  const id = d.id, st = statusOf(id), isNew = !!d.new;
  const rows = shown(), at = rows.findIndex((c) => c.id === id);
  box.append(h("div", { class: "row between pager" },
    h("button", { onclick: () => step(-1), disabled: at <= 0, "aria-keyshortcuts": "K" }, "← Anterior"),
    h("span", { class: "muted", role: "status" }, at < 0 ? "Fuera del filtro actual" : `Queja ${at + 1} de ${rows.length}`),
    h("button", { onclick: () => step(1), disabled: at < 0 || at >= rows.length - 1, "aria-keyshortcuts": "J" }, "Siguiente →")));
  box.append(
    h("div", { class: "row between" },
      h("h2", {}, isNew ? "Queja nueva" : `Queja ${id}`),
      h("label", { class: "field" }, "Estado",
        h("select", { onchange: (ev) => record(id, "status", ev.target.value) },
          S.cfg.statuses.map((s) => h("option", { value: s, selected: s === st }, s))))),
    h("p", { class: "muted" }, isNew ? `Registrada el ${d.date}` : `${d.company} · ${d.date} · ${d.sub_product}`));

  box.append(h("h3", {}, "Texto"));
  if (isNew) box.append(h("div", { class: "text" }, d.text));
  else {
    const tr = value(id, "translation");
    box.append(h("div", { class: "cols" },
      h("div", {}, h("div", { class: "muted" }, "Original en inglés"), h("div", { class: "text" }, d.text)),
      h("div", {}, h("div", { class: "muted" }, "Espejo en español (traducido por un modelo)"), h("div", { class: "text" }, d.text_es))),
      h("div", { class: "row mt-8" }, h("span", {}, "¿La traducción es fiel?"),
        seg([["fine", "Correcta", "yes"], ["wrong", "Incorrecta", "no"]], tr, (v) => record(id, "translation", v))));
  }

  box.append(h("h3", {}, "Categoría"));
  const noDecision = S.cfg.no_decision, fin = finalOf(id);
  const kv = h("dl", { class: "kv" },
    !isNew && [h("dt", {}, "Etiqueta del cliente (CFPB)"), h("dd", {}, named(d.cfpb_label))],
    h("dt", {}, isNew && d.data.source !== "local" ? "LLM de respaldo" : "Modelo local"),
    h("dd", {}, `${named(d.local_label)} · confianza ${Math.round(d.local_confidence * 100)}${PCT} · equipo ${d.team}`));
  if (!isNew) {
    kv.append(h("dt", {}, "Modelos fuertes"),
      h("dd", {}, Object.entries(d.votes).map(([m, v]) => h("div", {}, `${m}: ${v ? named(v) : "(sin respuesta válida)"}`))));
  }
  box.append(kv);
  box.append(h("label", { class: "field mt-12" }, "Categoría final",
    h("select", { onchange: (ev) => record(id, "final_label", ev.target.value || null) },
      h("option", { value: "" }, "Sin decidir"),
      S.cfg.labels.map((l) => h("option", { value: l, selected: fin === l }, `${named(l)} · ${S.cfg.team_of[l]}`)),
      h("option", { value: noDecision, selected: fin === noDecision }, "No se puede decidir (sale del conjunto de oro)"))));
  // An example's label is already selected, so choosing it again fires no event: a button
  // makes the decision the reviewer's own.
  if (fin && !S.mine.some((e) => e.id === id && e.field === "final_label"))
    box.append(h("p", { class: "muted" }, "Esta categoría viene de un ejemplo y no se exporta. ",
      h("button", { onclick: () => record(id, "final_label", fin) }, "Confirmar esta categoría")));
  box.append(h("details", { class: "mt-8" }, h("summary", {}, "Guía de categorías"),
    h("dl", { class: "kv" }, S.cfg.labels.map((l) => [h("dt", {}, cat(l)), h("dd", {}, S.cfg.guide[l])]))));

  const decidedDrafts = isNew ? 0 : d.drafts.filter((dr) => value(id, "draft:" + dr.model)).length;
  box.append(h("h3", {}, "Borradores de respuesta", !isNew && d.drafts.length > 1 && ` · ${decidedDrafts} de ${d.drafts.length} decididos`));
  ensureCursor(d);
  if (isNew) renderNewDraft(box, d); else if (!d.drafts.length) box.append(h("p", { class: "muted" }, "Esta queja no tiene borradores guardados."));
  else for (const dr of d.drafts) box.append(renderDraft(id, dr));

  box.append(h("h3", {}, "Cierre"));
  const out = value(id, "outcome");
  box.append(h("div", { class: "row" },
    h("label", { class: "field" }, "Resultado para la CFPB",
      h("select", { id: "outcome" }, h("option", { value: "" }, "Elige…"),
        S.cfg.outcomes.map((o) => h("option", { value: o, selected: o === out }, o)))),
    h("button", { class: "primary", onclick: () => { const v = $("outcome").value; if (v) record(id, "outcome", v); else say("Elige un resultado para cerrar la queja."); } }, "Cerrar queja")));

  const mine = log().filter((e) => e.id === id);
  box.append(h("h3", {}, `Registro de correcciones · ${mine.length}`),
    mine.length ? h("ul", { class: "log" }, mine.map((e) => h("li", {}, `${e.at.slice(0, 19).replace("T", " ")} · ${e.reviewer} · ${e.field}: ${JSON.stringify(e.before)} → ${e.field === "complaint" ? "…" : JSON.stringify(e.after)}`)))
      : h("p", { class: "muted" }, "Sin cambios todavía."));
}

function sourceCite(c) {
  return h("details", { class: "cite" }, h("summary", {}, `${c.id} · ${c.title}`), h("pre", {}, c.text || "(texto no disponible)"));
}

// Where the keys S and N land: the first claim of the first undecided draft that has no answer yet.
function firstTarget(d) {
  if (d.new) return value(d.id, "draft:live") ? null : { id: d.id, model: "live", i: -1 };
  for (const dr of d.drafts) {
    if (value(d.id, "draft:" + dr.model)) continue;
    const i = dr.claims.findIndex((_, k) => value(d.id, `claim:${dr.model}:${k + 1}`) === null);
    return { id: d.id, model: dr.model, i: i < 0 ? 0 : i };
  }
  return null;
}
function ensureCursor(d) {
  const ok = S.cur && S.cur.id === d.id && (d.new ? S.cur.model === "live" : d.drafts.some((dr) => dr.model === S.cur.model));
  if (!ok) S.cur = firstTarget(d);
}
const draftOf = (model) => S.detail.drafts.find((dr) => dr.model === model);

function decide(id, model, v) {
  const dr = S.detail.new ? null : draftOf(model);
  if (v === "approved" && dr && dr.claims.some((_, i) => value(id, `claim:${model}:${i + 1}`) === null)) {
    say("Califica todas las afirmaciones antes de aprobar el borrador.");
    S.cur = { id, model, i: dr.claims.findIndex((_, i) => value(id, `claim:${model}:${i + 1}`) === null) }; S.reveal = true; S.open.set(`${id}|${model}`, true); render();
    return;
  }
  return record(id, "draft:" + model, v, () => {
    S.open.delete(`${id}|${model}`);
    S.cur = null;
    S.reveal = true;
  });
}

async function rateClaim(id, model, i, v, advance) {
  const n = draftOf(model).claims.length;
  // Without a reviewer nothing is recorded, so the cursor stays on the claim that was refused.
  if ($("reviewer").value.trim()) S.cur = { id, model, i: advance ? Math.min(i + 1, n - 1) : i };
  await record(id, `claim:${model}:${i + 1}`, v);
  render();
}

function renderDraft(id, dr) {
  const n = dr.claims.length;
  const given = dr.claims.map((_, i) => value(id, `claim:${dr.model}:${i + 1}`));
  const rated = given.filter((g) => g !== null).length, complete = rated === n;
  const dec = value(id, "draft:" + dr.model);
  const key = `${id}|${dr.model}`;
  const open = S.open.has(key) ? S.open.get(key) : !dec;
  const body = h("div", { class: "draft-body", id: `draft-${dr.model}`, hidden: !open }, h("p", {}, dr.greeting));
  const el = h("div", { class: "draft" + (dec ? " decided" : "") },
    h("div", { class: "row between" },
      h("button", { class: "fold", "aria-expanded": String(open), "aria-controls": body.id,
        onclick: () => { S.open.set(key, !open); render(); } }, h("strong", {}, dr.model)),
      h("span", { class: "row" },
        h("span", { class: "badge" + (complete ? " ok" : "") }, `${rated} de ${n}`),
        dec && h("span", { class: "badge " + (dec === "approved" ? "ok" : "bad") }, dec === "approved" ? "aprobado" : "rechazado"),
        h("span", { class: "badge" }, `borrador en ${dr.language === "es" ? "español" : "inglés"}`))),
    body);
  dr.claims.forEach((c, i) => {
    const here = S.cur && S.cur.model === dr.model && S.cur.i === i;
    body.append(h("div", { class: "claim" + (here ? " current" : ""), "data-current": here ? "true" : false,
      onclick: () => { S.cur = { id, model: dr.model, i }; } },
      h("p", {}, `${i + 1}. ${c.text}`), c.cites.map(sourceCite),
      h("div", { class: "row" }, h("span", {}, "¿La fuente lo respalda?"),
        seg([[true, "Sí", "yes"], [false, "No", "no"]], given[i], (v) => rateClaim(id, dr.model, i, v, v !== null)),
        complete && dr.verdicts.map((v) => h("span", { class: "badge " + (v.supported[i] ? "ok" : "bad"), title: v.notes[i] }, `${v.judge}: ${v.supported[i] ? "sí" : "no"}`)))));
  });
  body.append(h("p", {}, dr.closing));
  if (!complete) body.append(h("p", { class: "muted" }, `${rated} de ${n} afirmaciones calificadas. El veredicto del juez aparece cuando califiques todas.`));
  else {
    const mine = given.every(Boolean);
    body.append(h("div", { class: "verdict" }, `Tu calificación: ${mine ? "fiel" : "no fiel"}. `,
      dr.verdicts.map((v) => `${v.judge}: ${v.supported.every(Boolean) ? "fiel" : "no fiel"}. `).join(""),
      dr.verdicts.some((v) => v.supported.every(Boolean) !== mine) ? "No coinciden." : "Coinciden."));
  }
  body.append(h("div", { class: "row mt-8" },
    seg([["approved", "Aprobar borrador", "yes"], ["rejected", "Rechazar borrador", "no"]], dec, (v) => decide(id, dr.model, v))));
  return el;
}

function renderNewDraft(box, d) {
  const r = d.data;
  if (r.notice) box.append(h("p", { class: "notice" }, r.notice));
  if (!r.reply) { box.append(h("p", { class: "muted" }, "Sin borrador: el modo en vivo no respondió.")); return; }
  const dec = value(d.id, "draft:live");
  box.append(h("div", { class: "draft" }, h("div", { class: "text" }, r.reply),
    h("details", {}, h("summary", {}, "Fuentes citadas"), h("ul", {}, Object.entries(r.sources).map(([k, t]) => h("li", {}, `${k}: ${t}`)))),
    h("div", { class: "row mt-8" },
      seg([["approved", "Aprobar borrador", "yes"], ["rejected", "Rechazar borrador", "no"]], dec, (v) => decide(d.id, "live", v)))));
}

// ---- new complaint, export, quality ---------------------------------------------------------

function newPanel() {
  const p = $("new-panel"); p.hidden = !p.hidden; if (p.hidden) return;
  const L = S.cfg.limits;
  p.replaceChildren(
    h("p", {}, "Pega una queja. Si el modo en vivo está activo se redacta un borrador con citas; si no, responde solo el modelo local."),
    h("p", { class: "muted" }, `Límites del modo en vivo: ${L.per_visitor_per_day} por visitante y ${L.total_per_day} en total al día; ${L.min_chars} a ${L.max_chars} caracteres.`),
    h("p", { class: "notice" }, `${S.cfg.privacy.notice} `,
      h("a", { href: S.cfg.privacy.terms_url, target: "_blank", rel: "noopener" }, "Términos de la API de Gemini")),
    h("textarea", { id: "new-text", placeholder: "Texto en inglés o español" }),
    h("div", { class: "row mt-8" },
      h("button", { class: "primary", id: "new-go", onclick: sendNew }, "Clasificar y redactar"), h("button", { onclick: () => { p.hidden = true; } }, "Cancelar")));
}

async function sendNew() {
  const text = $("new-text").value;
  if (!$("reviewer").value.trim()) { say("Escribe tu nombre en «Revisor» primero."); $("reviewer").focus(); return; }
  $("new-go").disabled = true; say("");
  try {
    const out = await api("/api/bandeja/new", { text });
    const id = "N-" + Date.now().toString(36);
    await record(id, "complaint", out);
    $("new-panel").hidden = true;
    select(id);
  } catch (e) { say(e.message); }
  $("new-go").disabled = false;
}

async function exportFiles() {
  const panel = $("export-panel");
  try {
    const files = await api("/api/bandeja/export", { log: S.mine });
    panel.hidden = false;
    panel.replaceChildren(h("p", {}, "Archivos listos con tus decisiones; las 2 de ejemplo no se exportan. Cópialos a la carpeta data/ del repositorio y corre triage-evals run --offline y triage-agent agreement."),
      h("ul", {}, Object.entries(files).map(([name, text]) => {
        const lines = text.split("\n").filter(Boolean).length;
        return h("li", {}, h("a", { download: name, href: URL.createObjectURL(new Blob([text], { type: "application/x-ndjson" })) }, `data/${name}`), ` · ${lines} ${lines === 1 ? "línea" : "líneas"}`);
      })));
  } catch (e) { say(e.message); }
}

// The static copy cannot recompute accuracy or kappa (that runs on a server), so it counts what the
// reviewer did and points to the live demo, which recomputes with no model calls.
async function qualityStatic() {
  const box = $("quality");
  const files = await api("/api/bandeja/export", { log: S.mine });
  const rows = (name) => files[name].split("\n").filter(Boolean).map((x) => JSON.parse(x));
  const gold = rows("gold_review.jsonl"), judged = rows("judge_ratings.jsonl"), tr = rows("translation_review.jsonl");
  const by = (d) => gold.filter((r) => r.decision === d).length;
  const closed = new Set(S.mine.filter((e) => e.field === "outcome" && e.after).map((e) => e.id)).size;
  const counts = [
    ["Categorías decididas", gold.length], ["…que confirman la etiqueta de la CFPB", by("keep")],
    ["…que la cambian", by("relabel")], ["…que no se pueden decidir", by("drop")],
    ["Borradores con todas las afirmaciones calificadas", judged.length],
    ["Traducciones revisadas", tr.length], ["Quejas cerradas", closed],
  ];
  box.replaceChildren(
    h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Lo que has hecho en este navegador"), h("th", { class: "num" }, "Cantidad"))),
      h("tbody", {}, counts.map(([k, v]) => h("tr", {}, h("td", {}, k), h("td", { class: "num" }, String(v)))))),
    h("p", {}, "Para recalcular la exactitud de cada modelo y el acuerdo con el juez, exporta los archivos y ábrelos en ",
      h("a", { href: `${S.cfg.live_url}/bandeja` }, "la demo en vivo"), " (pestaña Calidad), o corre ",
      h("code", {}, "triage-evals run --offline"), " y ", h("code", {}, "triage-agent agreement"), " en el repositorio."));
}

const pct = (x) => `${(x * 100).toFixed(1)}`;
async function quality() {
  const box = $("quality"); box.replaceChildren(h("p", { class: "muted" }, "Calculando…"));
  try {
    if (STATIC) return await qualityStatic();
    const q = await api("/api/quality", { log: S.mine });
    const a = q.agreement;
    box.replaceChildren(
      h("p", {}, `Conjunto de oro: ${q.n_gold} quejas (${q.n_published} publicadas); decisiones tuyas: ${q.decisions}.`),
      h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Modelo"), h("th", { class: "num" }, "Publicado,\u00a0%"), h("th", { class: "num" }, "Con tu revisión,\u00a0% (IC\u00a095\u00a0%)"), h("th", { class: "num" }, "Cambio, pts"))),
        h("tbody", {}, q.models.map((m) => h("tr", {}, h("td", {}, m.model + (m.protocol === "free_text" && m.prompt === "triage_v1" ? "" : ` (${[m.protocol, ...(m.prompt === "triage_v1" ? [] : [m.prompt])].join(", ")})`)),
          h("td", { class: "num" }, pct(m.published.value)),
          h("td", { class: "num" }, `${pct(m.reviewed.value)} [${pct(m.reviewed.low)}, ${pct(m.reviewed.high)}]`),
          h("td", { class: "num" }, ((m.reviewed.value - m.published.value) * 100).toFixed(1)))))),
      h("h3", {}, "Acuerdo entre tú y el juez"),
      a.n ? h("p", {}, `${a.n} borradores calificados por ti: coinciden ${a.agree} (${pct(a.agreement)}${PCT}); kappa de Cohen ${a.kappa.toFixed(2)}.`)
        : h("p", { class: "muted" }, "Todavía no calificaste todas las afirmaciones de ningún borrador."));
  } catch (e) { box.replaceChildren(h("p", { class: "notice" }, e.message)); }
}

// ---- start ---------------------------------------------------------------------------------

function render() {
  LATEST = null; renderFilters(); renderList(); renderDetail();
  if (!S.reveal) return;
  S.reveal = false;
  const row = document.querySelector('#list [aria-current="true"]');
  if (row) row.scrollIntoView({ block: "nearest" });
  const claim = document.querySelector("#detail .claim.current");
  if (claim) claim.scrollIntoView({ block: "nearest" });
}

const TABS = ["bandeja", "calidad"];
function tab(name) {
  for (const t of TABS) {
    $(`tab-${t}`).setAttribute("aria-selected", String(t === name)); $(`view-${t}`).hidden = t !== name;
    $(`tab-${t}`).tabIndex = t === name ? 0 : -1;
  }
}

// ARIA tabs pattern: arrows move between tabs and open them, Home and End jump to the ends, and
// only the open tab sits in the Tab order.
function tabKeys(ev) {
  const at = TABS.indexOf(ev.target.id.replace("tab-", ""));
  const to = { ArrowRight: (at + 1) % TABS.length, ArrowLeft: (at + TABS.length - 1) % TABS.length, Home: 0, End: TABS.length - 1 }[ev.key];
  if (to === undefined) return;
  ev.preventDefault(); tab(TABS[to]); $(`tab-${TABS[to]}`).focus();
}

// The keys act on the page, not on a field: typing J in a name or a note must stay typing.
function keys(ev) {
  if (ev.ctrlKey || ev.metaKey || ev.altKey || ev.defaultPrevented) return;
  if (ev.target.closest("input, select, textarea, [contenteditable]") || $("view-bandeja").hidden) return;
  const k = ev.key.toLowerCase(), c = S.cur, id = S.selected;
  if (k === "j") step(1);
  else if (k === "k") step(-1);
  else if (!c || !S.detail || S.detail.id !== id) return;
  else if ((k === "s" || k === "n") && !S.detail.new) { S.open.set(`${id}|${c.model}`, true); rateClaim(id, c.model, c.i, k === "s", true); S.reveal = true; }
  else if (k === "a" || k === "r") decide(id, c.model, k === "a" ? "approved" : "rejected");
  else return;
  ev.preventDefault();
}

function resetPanel() {
  const p = $("reset-panel"), n = S.mine.length;
  p.hidden = !p.hidden;
  if (p.hidden) return;
  p.replaceChildren(
    h("p", { id: "reset-title" }, h("strong", {}, n ? `¿Borrar ${n === 1 ? "tu cambio guardado" : `tus ${n} cambios guardados`} en este navegador?` : "No hay cambios guardados que borrar.")),
    n ? h("p", {}, "No se puede deshacer. Los archivos que ya exportaste no cambian. Si aún no los exportas, usa «Exportar archivos» antes.") : null,
    h("div", { class: "row" },
      n ? h("button", { class: "danger", id: "reset-go", onclick: () => { S.mine = []; localStorage.removeItem(STORE); p.hidden = true; render(); say("Se borraron los cambios de este navegador."); } }, `Sí, borrar ${n}`) : null,
      h("button", { onclick: () => { p.hidden = true; $("reset-btn").focus(); } }, n ? "No, conservarlos" : "Cerrar")));
  p.querySelector("button").focus();
}

async function start() {
  for (const t of TABS) { $(`tab-${t}`).onclick = () => tab(t); $(`tab-${t}`).addEventListener("keydown", tabKeys); }
  document.addEventListener("keydown", keys);
  $("quality-btn").onclick = quality; $("export-btn").onclick = exportFiles; $("new-btn").onclick = newPanel;
  $("reviewer").value = localStorage.getItem(WHO) || "";
  $("reviewer").addEventListener("change", (e) => localStorage.setItem(WHO, e.target.value.trim()));
  $("reviewer").addEventListener("input", () => markReviewer(false));
  markReviewer(false);
  try {
    [S.cfg, S.list, S.seed] = await Promise.all([api("/api/bandeja/config"), api("/api/bandeja/complaints"), api("/api/bandeja/examples")]);
  } catch (e) { say(`No pude cargar la Bandeja: ${e.message}`); return; }
  if (STATIC) {
    $("new-btn").hidden = true;
    $("quality-intro").textContent = "Esta copia no tiene servidor, así que aquí solo se cuentan tus decisiones. Costo: US$0.";
    $("quality-btn").textContent = "Contar mis decisiones";
  }
  const teams = $("team");
  for (const t of S.cfg.teams) teams.append(h("option", { value: t }, t));
  teams.onchange = () => { S.team = teams.value; render(); };
  if (S.cfg.storage === "file") {
    S.mine = await api("/api/bandeja/log").catch(() => []);
    $("storage").textContent = "Guardado en el archivo del equipo: todas las personas ven el mismo registro.";
    $("reset-btn").hidden = true;
  } else {
    S.mine = JSON.parse(localStorage.getItem(STORE) || "[]");
    $("storage").textContent = STATIC
      ? "Guardado solo en este navegador: esta copia no tiene servidor. Exporta los archivos para llevarlos al repositorio; pegar una queja nueva solo se puede en la demo en vivo."
      : "Guardado solo en este navegador: no llega al servidor. Exporta los archivos para llevarlos al repositorio.";
    $("reset-btn").onclick = resetPanel;
  }
  render();
  const linked = location.hash.match(/^#(\d+)$/);
  if (linked) select(Number(linked[1]));
}
start();
