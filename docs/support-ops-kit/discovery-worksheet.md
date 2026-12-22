# Discovery worksheet

Fill this in with the team that owns the queue before choosing any tool. The answers change the
design more than the choice of model does. The right-hand column says what the case assumed when
it had no client to ask.

| # | Question | Why it matters | Your answer | What the case assumed |
|---|---|---|---|---|
| 1 | How many requests a month, and how fast must each be routed? | Sets the value of automation and the delay you can accept. | | A fixed monthly volume in an editable file |
| 2 | What are the categories, who chose them, and how often do people disagree? | A tool cannot be more accurate than the labels it is judged against. | | The category a consumer picked, known to be noisy |
| 3 | What does a wrong route cost compared with a slow one? | Sets how cautious the tool must be before it acts alone. | | Unknown; a person reviews every answer |
| 4 | Which requests must never reach an outside model (card numbers, health, minors)? | Decides local versus hosted models. See the [personal-data checklist](personal-data-checklist.md). | | The demo masks personal data before any model sees the text and refuses what the pattern check still flags |
| 5 | What does a reviewer do with a suggestion: accept, edit or ignore? | Decides the real time saved. | | A review of one to two minutes, an assumption |
| 6 | Which languages arrive? | Each language needs its own test data. | | English, plus a machine translation into Spanish |
| 7 | Which past cases and policies may a reply cite? | Defines what a supported claim is. | | Past complaints with the company's response, a regulation and a synthetic policy |
| 8 | Does it drift? | Models trained on last year degrade silently. | | Monthly checks on newer data |

## Before you leave the meeting

- Write the three numbers you will measure with your own data: accuracy against reviewed labels,
  cost per thousand requests, minutes saved per reviewed request.
- Name who reviews the labels (see [gold-set review](gold-set-review.md)) and who signs off.
- List what is assumed rather than measured, and who can measure it.
