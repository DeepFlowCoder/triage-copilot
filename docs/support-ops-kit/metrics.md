# Metrics and how to read their intervals

## The metrics

| Metric | What it answers | Watch out for |
|---|---|---|
| Accuracy | Of all requests, what share got the right category? | A single share hides rare categories; a model that always answers the biggest category can look decent. |
| Macro F1 | How well does it do on each category, averaged so rare ones count as much as common ones? | Low when rare categories are missed even if accuracy looks fine. |
| Cost per 1,000 requests | What do model calls cost at volume? | Count tokens at current, dated prices; add review time separately. |
| Latency (median and 95th percentile) | How long does a person wait? | The slowest cases matter, not only the typical one. |
| Valid-output share | How often does the tool return something the system can read? | An answer that cannot be parsed must count as wrong. |
| Language drop | How much accuracy is lost in another language? | Needs real text in that language, not only translations. |
| Faithfulness of drafts | Is every claim in a drafted reply supported by the source it cites? | One unsupported claim makes the draft unfaithful. Checking it needs a person or a judge from a different provider than the drafter. |
| Drift | Do the mix of requests and the accuracy change month to month? | Trained on the past, tested on the present. |

## Reading an interval

A result such as "47.5% (95% CI 45.1 to 49.7)" says: with this sample, the true accuracy is
very likely between 45.1% and 49.7%. The sample is only a sample, and the interval is how much
that matters.

1. **Look at the width.** A test of 2,000 requests gives an interval of about 2 points each side
   of the result for accuracy near 50%. A review set of 200 gives about 7. Fewer requests, wider
   interval.
2. **Compare intervals, not numbers.** If two results' intervals overlap a lot, you cannot say
   one is better. If they barely touch, treat the difference as weak evidence; if they are far
   apart, as strong evidence.
3. **Ask what was held out.** The test set must come after the training data in time and must
   never have been used to pick settings. Choosing a threshold on the test set inflates the result.
4. **Ask about the labels.** An interval describes sampling luck, not label errors. If a quarter
   of the labels are wrong, no interval will show it.
5. **Ask for the cost beside the accuracy.** A result that is a point better and forty times
   dearer is a decision, not an upgrade.
