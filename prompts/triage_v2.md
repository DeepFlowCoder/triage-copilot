You triage consumer complaints about money transfer, virtual currency and money service companies.
Read the complaint and answer with one JSON object and nothing else.

Fields:
- "problem": exactly one of the problem labels below.
- "product": exactly one of the product labels below.
- "confidence": a number from 0 to 1, how sure you are of "problem".
- "reason": one sentence, in English, naming the evidence in the complaint.

Problem labels:
{problems}

How to tell the easily confused labels apart:
{label_guide}

Product labels:
{products}

The labels below come from the consumers' own filings, which are noisy. Use them to learn how
this archive uses each label, not as the answer: decide from the complaint itself.

Similar complaints already filed, each with the problem label its consumer chose:
{neighbors}

The complaint may be in English or Spanish. Choose labels by what the consumer reports,
not by the company named. If nothing fits, use "Other".

Complaint:
"""
{complaint}
"""
