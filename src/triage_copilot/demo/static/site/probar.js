"use strict";
// Probar: the chosen example's complaint on the left, the cascade's result on the right. The live
// app posts to /api/triage; the Pages copy has no server and reads the precomputed results.
(function () {
  const form = document.getElementById("triage");
  const $ = (id) => document.getElementById(id);
  const examples = JSON.parse($("examples-data").textContent);
  const endpoint = form.dataset.endpoint;
  let staticResults = null;
  let sent = 0;

  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v != null && v !== false) el.setAttribute(k, v);
    for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid);
    return el;
  }

  async function request(payload) {
    if (!endpoint) {
      if (payload.text) throw new Error("Pegar una queja propia solo se puede en la demo en vivo.");
      staticResults = staticResults || await (await fetch(form.dataset.results)).json();
      return staticResults[payload.example];
    }
    const res = await fetch(endpoint, {
      method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Error " + res.status);
    return data;
  }

  function show(out) {
    const box = $("result");
    box.replaceChildren();
    if (out.masked_text != null)
      box.append(h("div", { class: "notice masked" },
        h("p", {}, h("strong", {}, out.masking), " Los modelos solo vieron este texto:"),
        h("blockquote", {}, out.masked_text)));
    if (out.notice) box.append(h("p", { class: "notice" }, out.notice));
    box.append(h("p", { class: "verdict" }, out.verdict));
    if (out.cfpb) box.append(h("p", { class: "meta" }, "Etiqueta de la CFPB: " + out.cfpb + "."));
    const reply = h("textarea", { readonly: "", rows: "7" });
    reply.value = out.reply;
    box.append(h("label", { class: "field" }, "Borrador de respuesta con citas", reply));
    if (out.sources.length)
      box.append(h("ul", { class: "sources" }, out.sources.map((s) =>
        h("li", {}, h("span", { class: "sid" }, s.id), ": " + s.title))));
    box.append(h("p", { class: "meta" }, out.meter));
  }

  function fail(message) {
    $("result").replaceChildren(h("p", { class: "notice", role: "alert" }, message));
  }

  async function run() {
    const mine = ++sent;
    const text = $("pasted").value.trim();
    const mode = (form.querySelector('input[name="mode"]:checked') || {}).value || "precomputed";
    const payload = text ? { text, mode } : { example: Number($("example").value), mode };
    $("go").disabled = true;
    try {
      const out = await request(payload);
      if (mine === sent) show(out);
    } catch (e) {
      if (mine === sent) fail(e.message);
    }
    if (mine === sent) $("go").disabled = false;
  }

  function pick() {
    $("complaint").textContent = examples[Number($("example").value)].complaint;
  }

  form.addEventListener("submit", (ev) => { ev.preventDefault(); run(); });
  $("example").addEventListener("change", () => { pick(); if (!$("pasted").value.trim()) run(); });
  pick();
  run();
})();
