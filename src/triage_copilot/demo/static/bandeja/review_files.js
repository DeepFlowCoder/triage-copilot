// The review files of src/triage_copilot/demo/bandeja.py (gold_review, judge_ratings and
// translation_review), written in the browser for the static copy, which has no server. The last
// line for each (complaint, field) wins. tests/test_bandeja_static.py runs this and the Python on
// the same log and fails when the files differ.
(function (root) {
  const NO_DECISION = "no_decision";

  // Python's json.dumps spacing, so the static copy writes byte-identical files.
  const dump = (row) =>
    "{" + Object.entries(row).map(([k, v]) => JSON.stringify(k) + ": " + JSON.stringify(v)).join(", ") + "}\n";

  function latest(log) {
    const out = new Map();
    for (const e of log) out.set(JSON.stringify([e.id, e.field]), e);
    return out;
  }
  const get = (map, id, field) => map.get(JSON.stringify([id, field]));

  // cfpb: {id: the consumer's label}. Entries about new complaints (string ids) are not exported.
  function goldReview(log, cfpb) {
    const rows = [];
    for (const e of latest(log).values()) {
      if (e.field !== "final_label" || typeof e.id !== "number" || e.after === null) continue;
      if (e.after === NO_DECISION) rows.push({ id: e.id, decision: "drop" });
      else if (e.after === cfpb[e.id]) rows.push({ id: e.id, decision: "keep" });
      else rows.push({ id: e.id, decision: "relabel", label: e.after });
    }
    return rows.sort((a, b) => a.id - b.id);
  }

  // drafts: [{id, model, claims}] with the number of claims of every stored draft.
  function judgeRatings(log, drafts) {
    const map = latest(log), rows = [];
    const sorted = [...drafts].sort((a, b) => a.id - b.id || (a.model < b.model ? -1 : a.model > b.model ? 1 : 0));
    for (const d of sorted) {
      const given = [];
      for (let n = 1; n <= d.claims; n++) given.push(get(map, d.id, `claim:${d.model}:${n}`));
      if (given.every((g) => g && typeof g.after === "boolean"))
        rows.push({ id: d.id, model: d.model, faithful: given.every((g) => g.after) });
    }
    return rows;
  }

  function translationReview(log) {
    const rows = [];
    for (const e of latest(log).values())
      if (e.field === "translation" && typeof e.id === "number" && e.after !== null)
        rows.push({ id: e.id, translation: e.after, reviewer: e.reviewer, at: e.at });
    return rows.sort((a, b) => a.id - b.id);
  }

  function files(log, cfpb, drafts) {
    const lines = (rows) => rows.map(dump).join("");
    return {
      "gold_review.jsonl": lines(goldReview(log, cfpb)),
      "judge_ratings.jsonl": lines(judgeRatings(log, drafts)),
      "translation_review.jsonl": lines(translationReview(log)),
    };
  }

  root.BandejaFiles = { files };
  if (typeof module !== "undefined") module.exports = root.BandejaFiles;
})(typeof window !== "undefined" ? window : globalThis);
