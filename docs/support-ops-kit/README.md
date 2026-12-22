# Support operations kit

A set of working documents for people who run a support or complaints queue and are asked
whether AI can triage it. You do not need to have seen the repository or to write code.

The kit comes from one worked case, [triage-copilot](../../README.md): routing public complaints
about money transfers, comparing language models with a small local model, and writing cited
first replies. The repository's MIT license already allows you to copy, adapt and reuse these pages.

| Use it to | Document |
|---|---|
| Decide what to ask before anyone builds anything | [Discovery worksheet](discovery-worksheet.md) |
| Read a vendor's or a team's accuracy claims | [Metrics and how to read their intervals](metrics.md) |
| Build a set of correct answers you can trust | [Gold-set review method and label guide template](gold-set-review.md) |
| Run a review session with the Bandeja page | [Reviewing with the Bandeja](reviewing-with-the-bandeja.md) |
| Keep a person in charge of every answer | [Human-review checklist](human-review-checklist.md) |
| Stop personal data reaching an outside model | [Personal-data checklist](personal-data-checklist.md) |
| Judge a vendor's AI triage pitch | [Vendor checklist](vendor-checklist.md) |

To try the numbers with your own volume and minutes, open the ROI tab of the
[public demo](https://triage-copilot-vakaxedora-uc.a.run.app), or run `uv run triage-demo serve`
in the repository.

What the case measured and what it only assumed is spelled out in the main
[README](../../README.md#results-cost-and-roi). The same split is worth asking of anyone else's
numbers: which were measured on your kind of text, and which were assumed.
