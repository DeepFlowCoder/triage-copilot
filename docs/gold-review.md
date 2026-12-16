# Gold review

The gold set is the 200 gold candidates in `data/gold_candidates.jsonl` and their Spanish mirror
in `data/gold_es.jsonl`. Its truth is the CFPB `issue` after folding (`data/labels.json`), with any
corrections from a manual review by a person. This page is that review's procedure.

**Status: not done.** `data/gold_review.jsonl` does not exist yet, so the gold and Spanish rows of
the README table are scored against the unreviewed CFPB labels and are provisional.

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
that is 102 of 200: 79 where the majority disagrees and 23 with no majority. Only those 102 need a
decision; the other 98 keep the CFPB label.

## Who does it

A person who knows the CFPB money-transfer issues. A model never writes `data/gold_review.jsonl`:
the models are what the gold set measures, so labels written by a model would tilt the truth
toward model answers. Expect about two minutes per candidate, about three hours for all 102.

## Inputs

For each line of `results/gold_flags.jsonl` (`id`, `cfpb_label`, `majority`, `reason`, `votes`),
read the complaint with the same `id` in `data/gold_candidates.jsonl`: `narrative`, `sub_product`
and the unfolded `issue`.

## How to decide

Decide from the complaint text, among the 12 labels the models see.

- **keep** when the CFPB label describes the main problem, even if another label also does. Only
  candidates where the models disagree are reviewed, so moving a tie toward the models' answer
  would raise their accuracy without making the gold more correct.
- **relabel** when the CFPB label does not describe the main problem, or when it is a generic
  label and a specific one clearly does.
- **drop** when the text does not allow choosing one label: too short, cut off, or about two
  problems equally. A dropped complaint leaves both the English and the Spanish gold sets.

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

## Output

`data/gold_review.jsonl`, one JSON object per reviewed candidate (the ids below are examples):

```
{"id": 10000001, "decision": "relabel", "label": "Money was not available when promised"}
{"id": 10000002, "decision": "drop"}
{"id": 10000003, "decision": "keep"}
```

`label` is required for `relabel` and not allowed otherwise, and must be one of the folded labels
in `data/labels.json`. Each `id` appears once and must be a gold candidate. `triage-evals` refuses
a file that breaks any of these rules and names the record.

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
