# 1. Date splits and one product

## Context

A complaint triage model is used on tomorrow's complaints, so it must be judged on a later period
than the one it learned from. Random splits would let a model see next month's templates and
overstate its accuracy. The CFPB database covers every consumer financial product, but a client
case needs one coherent inbox.

## Decision

Use one product, `Money transfer, virtual currency, or money service`, complaints with a narrative
received from 2021-01-01 to 2026-08-14. Train on 2021 to 2024, validate on 2025, test on 2026. The
label is the CFPB `issue`; issues under 1% of the training split become `Other`. The 2,000-complaint
test bank and the 200 gold candidates are drawn from the test split, stratified by label, and
committed so every result replays without downloading the archive.

## Consequences

- Accuracy reflects drift: the test months differ from the training years, as they would in
  production.
- The label is what the consumer chose, so label noise caps accuracy (see the gold review).
- One product keeps the volume above the 20,000-complaint threshold and the label set small, but
  the results say nothing about other products.
- The CFPB stopped publishing narratives on 14 August 2026, so the archive is fixed and a live
  stream is not available.
