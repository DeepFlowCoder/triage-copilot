// The ROI arithmetic of src/triage_copilot/demo/roi.py, for the static page. tests/test_demo_site.py
// runs both on the same inputs and fails when they differ.
(function (root) {
  const FIELDS = [
    "complaints_per_month",
    "minutes_per_manual_triage",
    "hourly_cost_usd",
    "minutes_per_review",
    "llm_cost_per_1000_usd",
  ];

  function validate(a) {
    for (const name of FIELDS) {
      const v = a[name];
      if (typeof v !== "number" || Number.isNaN(v) || v < 0) {
        throw new Error(name + " must be a number of at least 0");
      }
    }
    if (typeof a.local_share !== "number" || !(a.local_share >= 0 && a.local_share <= 1)) {
      throw new Error("local_share must be between 0 and 1");
    }
  }

  function compute(a) {
    validate(a);
    const perMinute = a.hourly_cost_usd / 60;
    const manual = a.complaints_per_month * a.minutes_per_manual_triage * perMinute;
    const review = a.complaints_per_month * a.minutes_per_review * perMinute;
    const llm = (a.complaints_per_month * (1 - a.local_share) * a.llm_cost_per_1000_usd) / 1000;
    const automated = review + llm;
    const saved = manual - automated;
    return {
      manual_cost_usd: manual,
      automated_cost_usd: automated,
      monthly_savings_usd: saved,
      savings_pct: manual ? (100 * saved) / manual : 0,
      hours_saved:
        (a.complaints_per_month * (a.minutes_per_manual_triage - a.minutes_per_review)) / 60,
      llm_cost_usd: llm,
    };
  }

  const fmt = (x, digits) =>
    x.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });

  // Same table as texts.roi_text, in the same words.
  function text(r) {
    return [
      ["Triage manual", fmt(r.manual_cost_usd, 0)],
      ["Con la cascada (revisión humana y LLM)", fmt(r.automated_cost_usd, 0)],
      ["de ellos, LLM", fmt(r.llm_cost_usd, 2)],
      ["Ahorro", fmt(r.monthly_savings_usd, 0) + " (" + fmt(r.savings_pct, 0) + " %)"],
    ];
  }

  root.TriageRoi = { compute, text, fmt };
  if (typeof module !== "undefined") module.exports = root.TriageRoi;
})(typeof window !== "undefined" ? window : globalThis);
