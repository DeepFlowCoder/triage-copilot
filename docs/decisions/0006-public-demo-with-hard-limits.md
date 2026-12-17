# 6. A public demo with hard usage limits

## Context

A portfolio demo that anyone can open can also be abused, and a public model endpoint that bills a
real account can produce a surprise invoice.

## Decision

Serve one container on Cloud Run (zero to two instances) with three tabs: try a complaint, the
evaluation tables, and an editable ROI calculator. Fourteen real complaints with precomputed
answers need no key. Live mode uses a free Gemini key from a project without billing, with a small
daily limit per visitor and a lower total, counted in BigQuery so restarts and instances share one
count. Past a limit, without a key or on an error, the page shows only the local cascade's answer.
Text that looks like a card number, email, phone or SSN is never sent to a model. In the cloud the
agent searches similar cases with BigQuery vector search. Traces are exported without the
complaint text. Infrastructure is Terraform, deploys come only from the main branch through
workload identity, and a budget alert emails the owner.

## Consequences

- Cost is bounded by design: the free key has its own quota, and the instance cap bounds compute.
  The budget alert only emails; it does not stop spending.
- A visitor past the limit still sees a useful answer, not an error.
- The hash of a visitor's address is salted, so the usage table holds no address.
- The first deploy needs the owner to run a one-time setup in their own cloud project.
