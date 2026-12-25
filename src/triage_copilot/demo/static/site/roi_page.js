"use strict";
// Draws the ROI table of roi.js from the form's numbers each time one changes.
(function () {
  const root = document.getElementById("roi");
  const fields = JSON.parse(root.dataset.fields);
  const body = document.querySelector("#roi-result tbody");
  const hours = document.getElementById("roi-hours");
  const err = document.getElementById("roi-error");

  function draw() {
    const a = {};
    for (const name of fields) a[name] = parseFloat(document.getElementById("roi-" + name).value);
    try {
      const r = TriageRoi.compute(a);
      body.replaceChildren();
      for (const [k, v] of TriageRoi.text(r)) {
        const tr = body.insertRow();
        tr.insertCell().textContent = k;
        const td = tr.insertCell();
        td.className = "num";
        td.textContent = v;
      }
      hours.textContent = "Horas de trabajo liberadas al mes: " + TriageRoi.fmt(r.hours_saved, 0) + ".";
      err.textContent = "";
    } catch (e) {
      body.replaceChildren();
      hours.textContent = "";
      err.textContent = "Revisa los supuestos: " + e.message;
    }
  }

  document.getElementById("roi-form").addEventListener("input", draw);
  draw();
})();
