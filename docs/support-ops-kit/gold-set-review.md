# Gold-set review method and label-guide template

A gold set is a sample of requests whose correct category a trusted person has decided. Every
accuracy claim is measured against it, so the set is worth a day of a careful person's time.

## Method

1. **Draw the sample.** Pick a few hundred requests at random, balanced across categories so rare
   ones appear. Use text from the period you will run on. Remove personal data first.
2. **Find where the labels are in doubt.** Get answers from two or three independent sources
   (different strong models, or different reviewers). Flag each request where their majority
   disagrees with the existing label or where there is no majority. Only the flagged ones need a
   full decision; the rest keep their label.
3. **Review by a person who knows the categories.** A model never writes the gold labels: the
   models are what the gold set measures, and labels written by a model tilt the truth toward
   model answers.
4. **Decide, per flagged request, one of three things.**
   - **Keep** when the existing label describes the main problem, even if another also fits.
   - **Relabel** when it does not, or when it is generic and a specific one clearly fits.
   - **Drop** when the text does not allow one label: too short, cut off, or two problems equally.
5. **Record each decision** with the request id, the old label, the new label and one line of why.
6. **Have a second person decide a sample** of about a fifth of the flagged requests. Count how
   often you agree. If you disagree often, the label guide is unclear: fix the guide before
   deciding more.
7. **Rescore everything** against the reviewed labels and keep both scores, so you can show how
   much accuracy was lost to label noise.

## Label guide template

Copy this table and fill one row per category. Reviewers decide from it, not from memory.

| Category | Use it when | Do not use it when | Example | Often confused with |
|---|---|---|---|---|
| | | | | |

Rules that keep it usable:

- One sentence for "use it when", written about the customer's main problem.
- Say which category wins when two fit.
- Give one real example per category and one near miss.
- Date the guide and change it only with a note of what changed.
