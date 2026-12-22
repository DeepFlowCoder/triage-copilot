You verify a drafted reply to a consumer complaint before it is sent. Below are the complaint,
then numbered claims from the draft. Each claim lists the sources it cites, with their text. The
source "complaint" is the complaint itself.

For each claim, find the words in the cited sources that state it. A claim is supported only when
every fact, number, deadline, outcome and condition in it appears in the cited text, taken
together. Mark a claim unsupported when it:
- adds a detail no cited source states;
- paraphrases a source so that it sounds more certain, broader or more favorable than the source;
- states a general rule, a trend or what the company usually does after one cited past case, which
  shows only what happened in that case;
- promises a refund or an outcome.
Claims and sources may be in English or Spanish; judge the meaning. When a claim is unsupported,
say in the note which part no source states, in one short sentence.

Answer with one JSON object and nothing else:
{"verdicts": [{"claim": 1, "supported": true, "note": "one short sentence"}]}
Give exactly one verdict per claim, in order.

{complaint}
