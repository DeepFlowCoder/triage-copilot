# Checklist: remove personal data before an outside model sees text

An outside model is any model run by another company. Text sent to it leaves your control. Work
through this list before sending real requests, and treat a failure as a reason to keep that
step local.

## Decide

- [ ] List what counts as personal data for your business: names, addresses, emails, phone
      numbers, card and account numbers, government ids, dates of birth, health details,
      anything about minors.
- [ ] Ask legal or privacy staff which of those may never leave your systems, and which may leave
      once masked.
- [ ] Check the outside provider's terms: is text kept, and is it used for training?

## Remove

- [ ] Detect personal data with rules for structured items (card numbers with a checksum,
      emails, phone numbers, ids) and a trained detector for names and places.
- [ ] Replace each item with a placeholder of its kind, such as `[CARD]` or `[EMAIL]`, rather than
      deleting it, so the meaning of the sentence survives.
- [ ] Never leave a masked item partly visible (last four digits, initials).
- [ ] When detection is unsure, refuse to send the text. Masking must never be weaker than refusing.
- [ ] Mask every language you receive; a detector built for English will miss others.

## Prove it

- [ ] Build test text with invented personal data and check what share is caught (recall). Do not
      test with real customers' data.
- [ ] Read the masked output of at least fifty cases by eye.
- [ ] Log what was sent without the text itself.

## Keep proving it

- [ ] Re-run the recall test after every change of detector, model or language.
- [ ] Review a sample of masked text every month.
