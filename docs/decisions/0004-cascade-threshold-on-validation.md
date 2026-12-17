# 4. Choose the cascade threshold on validation, never on test

## Context

A cascade answers with the cheap local model when it is confident and asks an LLM otherwise. The
threshold is a tuned number, and tuning it on the test set would leak the test into the result and
overstate the cascade.

## Decision

Calibrate the TF-IDF and logistic regression model on validation, keep 999 validation complaints
aside, have the best small LLM answer them, and pick the largest share answered locally whose
accuracy stays within one point of the LLM alone. Use the test bank once, to report. The model is
logged and registered in MLflow and its file is committed with its checksum.

## Consequences

- On this data the local model alone already scored above the LLM alone on validation, so the
  rule chose a threshold that sends nothing to the LLM. The cascade is built and tested, and the
  rule leaves it with nothing to save. The README reports that rather than changing the rule
  until the cascade looks useful.
- At middle thresholds the mix scored a little higher on validation than either route alone. A
  rule that maximizes accuracy, not coverage, would use the LLM; it is not adopted in this
  version and is listed as a next step.
- The rule trades accuracy for cost in the open: one point is a stated, changeable margin.
- Drift is reported month by month on the full test split, because one test accuracy hides a
  decline.
