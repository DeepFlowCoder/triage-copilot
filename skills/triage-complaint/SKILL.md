---
name: triage-complaint
description: Triage a consumer complaint about a bank, card, loan or payment service. Use when the user pastes or describes a complaint and wants it classified, compared with similar CFPB cases, or answered with a drafted reply that cites its sources. Uses the triage-copilot MCP tools classify_complaint, search_cases and draft_reply.
---

# Triage a complaint

Use the three `triage-copilot` MCP tools, in this order. All three are read-only: they change
nothing in the user's files.

## When to use it

- The user gives a complaint (English or Spanish) and asks what it is about, who should handle
  it, or how to answer it.
- Do not use it for questions that are not a complaint, or for legal advice.
- Each tool masks card numbers, emails, phones, SSNs, names, addresses and account numbers
  before the text goes to the model provider, the embedding service and the verifier's
  provider. Masking is not perfect, and a free Gemini key lets Google use what it receives, so
  still do not paste real personal data.

## Steps

1. `classify_complaint(complaint)` returns the problem, the product, a confidence and a reason.
   Report all four. If the confidence is below 0.6, say the label is uncertain and offer the
   next-best reading instead of presenting it as settled.
2. `search_cases(query, top_k=4)` takes a short description of the complaint (one or two
   sentences, not the whole text) and returns, under `cases`, similar past CFPB complaints with
   how the company responded. Use it to show precedent: which responses were common for this
   problem.
3. `draft_reply(complaint)` returns a reply in the complaint's language where every claim cites a
   retrieved case, a paragraph of 12 CFR part 1005 (Regulation E) or a section of the synthetic
   PayCo support policy, and a second model from another provider has checked each claim
   against its cited text. Show the reply and list the sources it cites. Placeholders such as
   `[PERSON]` or `[CARD]` in the reply stand for masked values: leave them for the human agent.

Every answer has `masked`, the count of each kind of personal data the tool replaced. When it is
not empty, tell the user what was masked, for example "1 name and 1 card number were replaced
before any model saw the text".

## Rules

- Present the draft as a proposal for a human agent to review, never as a sent message.
- Only cite what the tools returned. If `draft_reply` fails because no draft passed its citation
  and verification checks, say so and offer the classification and the cases instead; do not write an uncited
  reply yourself.
- An error such as an empty complaint or a missing API key is the user's to fix: name it and
  stop. Keys are set at install time, see `docs/mcp/README.md`.
- An error saying the text still holds personal data means nothing was sent: name the kinds it
  lists, ask the user to remove them, and stop.
