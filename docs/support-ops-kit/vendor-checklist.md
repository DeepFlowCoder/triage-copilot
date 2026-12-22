# Checklist: judging an AI triage vendor

Questions to put to a vendor, and what a good answer looks like. Ask for the answers in writing.

## Evidence

- [ ] **Measured on whose text?** Look for results on text like yours, from a period after the
      training data. A demo on the vendor's own examples proves little.
- [ ] **Intervals.** Do they report a range or only one number? Ask for the sample size. See
      [metrics](metrics.md).
- [ ] **Labels.** Who decided the correct answers, and how often did reviewers disagree?
- [ ] **A simple baseline.** Does the result beat always answering the commonest category, and a
      small model trained on your own history? The case this kit comes from compared a
      small local model with language models for exactly this reason.
- [ ] **Languages.** Is each language you receive measured, or only English?

## Cost

- [ ] Price per 1,000 requests at your volume, including the extra calls for retries and checks.
- [ ] What happens to the bill at ten times the volume, and is there a hard cap?
- [ ] Minutes saved per reviewed request, measured with your reviewers, not quoted.

## Safety

- [ ] Where does your text go, who can read it, and is it kept or used for training?
- [ ] How is personal data handled before an outside model sees it? See the
      [personal-data checklist](personal-data-checklist.md).
- [ ] Does every drafted claim cite a source you can open, and who checks the claims?
- [ ] Is there a switch that returns the queue to manual handling?
- [ ] What does the tool do when it is unsure or a service is down?

## Contract

- [ ] You can export your data and your reviewed labels.
- [ ] A trial on your own sample, scored by your reviewers, comes before any commitment.
- [ ] The vendor states what it will not claim, such as results on categories it has not measured.
