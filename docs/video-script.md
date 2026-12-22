# Three-minute walkthrough

For a screen recording of about three minutes, about 300 spoken words. Times are targets. The
demo page is in Spanish; read the English here as narration over it. Stay on one screen at a
time and never paste personal data.

## 0:00 to 0:20 The problem (title card, then the README)

"A company that moves money gets thousands of written complaints. Each one has to be read,
routed and answered. I took public complaints from the US consumer finance regulator and asked
one question: how much of that first step can software do, and how would we know it is safe?"

On screen: the README title and "The problem" section.

## 0:20 to 0:50 Discovery and data (README: discovery table, Data)

"Before building anything I would ask the client eight questions: volume, who chose the
categories, what a wrong route costs, which text may leave the building. Here I assumed answers
and wrote them down. The data is one product, split by date so the models never see the future.
I found a month with a flood of copy-pasted form letters, removed them, and recorded why."

On screen: the discovery table, then the near-copy section.

## 0:50 to 1:35 Results (README: Results, cost and ROI)

"I compared Gemini, Claude, GPT and a small local model on the same prompt and the same
complaints, with confidence intervals. The surprise: a small local model I trained
beat every language model on this task. All of them are modest, because the label is what a
consumer picked from a menu. I report that instead of hiding it."

On screen: the generated results table; point at the intervals and the cost column.

## 1:35 to 2:05 The cascade and the drift (README: Cascade)

"I built a cascade that answers locally when confident and calls a model otherwise, and chose
its threshold on validation data, never on test. Here that threshold sends nothing to the model,
so the cascade matches the local one. The drift table shows accuracy month by month."

On screen: the threshold sentence and the drift table.

## 2:05 to 2:40 The demo (the demo page)

"This is the demo. Pick a real complaint: the cascade gives a category, and the agent drafts a
reply where every claim cites a past case, a regulation paragraph or a policy section. Citations
are checked by code. The live box has hard daily limits and masks personal data before any model sees it. The ROI tab
lets you change the minutes and the hourly cost."

On screen: Probar tab with an example, then the ROI tab while changing one assumption.

## 2:40 to 3:00 Limits and next steps (README: Limits)

"The honest limits: labels are noisy, the gold review and the judge check by a person are still
to do, and the ROI minutes are assumptions. Next: run this on the client's own labelled sample.
It was built with coding agents, with me deciding and reviewing every trade-off."

On screen: the Limits and Next steps sections.
