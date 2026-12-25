# Gold review

The gold set is the 200 gold candidates in `data/gold_candidates.jsonl` and their Spanish mirror
in `data/gold_es.jsonl`. Its truth is the CFPB `issue` after folding (`data/labels.json`), with any
corrections from a review by a person. The review is done in the **Bandeja**, the page served at
`/bandeja` (see [the Demo section of the technical reference](technical-reference.md#demo) and
[decision 0008](decisions/0008-bandeja-corrections-without-session-memory.md)). This page says what
a reviewer decides and what the files look like.

**Status: not published.** `data/gold_review.jsonl` does not exist, so the gold and Spanish rows of
the README table are scored against the unreviewed CFPB labels and are provisional. The Bandeja
shows two earlier relabels (18459922 and 18587231, both to
`Money was not available when promised`) as examples; they are not published, because two decisions
of 102 would make the table look reviewed without being so. The page shows them as decided but
leaves them out of **Exportar archivos** and **Calidad**, so a company's files and numbers hold
only its own staff's decisions; the button «Confirmar esta categoría» beside an example's label makes it the reviewer's own decision.

## Why a person reviews the gold candidates

The CFPB label is the issue the consumer picked when filing, and it is noisy:

- The consumer picks from a list that depends on the sub-product. A `Domestic (US) money transfer`
  complaint is never filed as `Unauthorized transactions or other transaction problem`: in the
  committed sets that issue appears only under mobile wallets. The models see all 12 labels and no
  sub-product.
- Consumers often pick a generic issue (`Other transaction problem`, `Other service problem`) when
  a specific one fits, or `Fraud or scam` for any loss they see as fraud, including a transfer
  someone else made without their consent.

`triage-evals flags` marks every candidate whose CFPB label is not the majority answer of the
three strong models (Gemini 4 Hydrogen, Claude Sonnet 5.5, GPT-6.2 Sol). On the committed results
that is 102 of 200: 79 where the majority disagrees and 23 with no majority. The Bandeja's filter
**Por revisar** lists exactly these; the other 98 keep the CFPB label unless a reviewer changes it.

## Who does it

A person who knows the CFPB money-transfer issues, ideally the company's own support staff. A model
never writes the review: the models are what the gold set measures, so labels written by a model
would tilt the truth toward model answers.

## How to decide

Open a complaint in the Bandeja and choose the **Categoría final** among the 12 labels the models
see, or **No se puede decidir**. The page shows the text with its Spanish mirror, the customer's
label, the local model's label and the three strong models' votes, and a guide to the labels
(`guide` in `config/routing.yaml`).

- **Keep**: choose the CFPB label when it describes the main problem, even if another label also
  does. Only candidates where the models disagree are flagged, so moving a tie toward the models'
  answer would raise their accuracy without making the gold more correct.
- **Relabel**: choose another label when the CFPB label does not describe the main problem, or
  when it is a generic label and a specific one clearly does.
- **Drop**: choose **No se puede decidir** when the text does not allow choosing one label: too
  short, cut off, or about two problems equally. A dropped complaint leaves both the English and
  the Spanish gold sets.

Labels that are easy to confuse:

| Label | Use it when |
|---|---|
| Fraud or scam | the consumer was tricked into paying or into giving access (a fake seller, a job offer, a call or message impersonating a bank) |
| Unauthorized transactions or other transaction problem | someone else moved the money without the consumer's consent (a stolen card or phone, a hacked account); for mobile wallets it also covers other problems with a single transaction |
| Money was not available when promised | the money did not arrive, or arrived late, at the recipient or in the account |
| Other transaction problem | a transfer went wrong in a way no specific label describes |
| Trouble accessing funds in your mobile or digital wallet | the consumer cannot withdraw or use a balance |
| Managing, opening, or closing your mobile wallet account | the account is opened, closed, limited, suspended or blocked for verification |
| Other | one of the rare issues folded together: misleading advertising, exchange rate, lost or stolen check or money order, overdraft, savings or rewards, problems adding money |

The reviewer can also mark the Spanish mirror's translation as correct or incorrect; that feeds
`data/translation_review.jsonl` below and changes no label.

## The correction log

Every change the page makes appends one line `{id, field, before, after, reviewer, at}`. Fields are
`final_label`, `translation`, `claim:<model>:<n>`, `draft:<model>`, `status`, `outcome` and, for a
complaint pasted into the page, `complaint`. The last line for an `id` and `field` wins. In the
public demo the log stays in the reviewer's browser. With
`triage-demo serve --review-log FILE` the server appends it to that file instead, so a team shares
one inbox; the page has no sign-in, so use that only on a company's internal network.

## Exported files

**Exportar archivos** turns the log into three files to copy into `data/`. The same code runs in
`POST /api/bandeja/export`, and the exporter refuses to write a review that `load_review` would
refuse.

`data/gold_review.jsonl`, one object per decided candidate:

```
{"id": 10000001, "decision": "relabel", "label": "Money was not available when promised"}
{"id": 10000002, "decision": "drop"}
{"id": 10000003, "decision": "keep"}
```

`label` is required for `relabel` and not allowed otherwise, and must be one of the folded labels
in `data/labels.json`. Each `id` appears once and must be a gold candidate. `triage-evals` refuses
a file that breaks any of these rules and names the record. The exporter writes `keep` when the
final label equals the CFPB label, `relabel` when it differs and `drop` for **No se puede decidir**.

`data/translation_review.jsonl`, one object per complaint whose Spanish mirror was checked:

```
{"id": 10000001, "translation": "fine", "at": "2026-12-22T10:00:00+00:00"}
```

`translation` is `fine` or `wrong`. The reviewer's name stays in the correction log and out of
this file, which is meant to be committed. Nothing reads this file yet; it records which mirrors a person
found faithful, so a later change can drop or retranslate the `wrong` ones.

`data/judge_ratings.jsonl` is described in [judge-review.md](judge-review.md).

## Applying the review

```
uv run triage-evals run --offline              # rescore every model on the reviewed gold from the cache
uv run triage-evals run --offline --check      # the replay CI runs must still match
```

`--offline` makes no provider call, so the rescore costs nothing and needs no keys. It rewrites
`results/summary.json`, `results/table.md` and the README table. Commit them with
`data/gold_review.jsonl`. In the README, replace the sentence that calls the gold rows
provisional with how many candidates were kept, relabelled and dropped, and update the status
line at the top of this page.

The **Calidad** tab shows the same recomputation without touching any file: accuracy per model on
the reviewed truth next to the published one, from the answers already in `results/summary.json`
(`POST /api/quality`, no model call, US$0).
