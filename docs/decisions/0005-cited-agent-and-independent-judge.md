# 5. A drafting agent whose every claim cites a source, checked by a judge from another provider

## Context

A reply to a complaint is only useful if a person can trust it. A fluent draft that invents a
policy or a regulation is worse than no draft. Models also grade their own provider's output
generously.

## Decision

The agent drafts a reply in the complaint's language where every claim cites a retrieved similar
case, a paragraph of Regulation E or a section of a (synthetic) company policy. Code, not the
model, checks that every citation exists and was retrieved; a draft that fails is sent back for up to two
repairs and otherwise not delivered. A verifier (`agent_v2`) then checks each claim against its
cited text; an unsupported claim is rewritten once and, if it stays unsupported, dropped, and a
draft with no supported claim is not delivered. The verifier is never the drafter's provider and
never a judge; in the public demo, which has only the free Gemini key, Gemini verifies its own
drafts. A separate judge from a different provider decides, claim by claim,
whether the cited text supports it, and one unsupported claim makes the draft unfaithful. The agent
is exposed as an MCP server with read-only tools.

## Consequences

- Citations are always valid in delivered drafts; whether they are faithful is a separate, judged
  question.
- The two judges differ in strictness, so faithfulness rates are not comparable across draft
  models until a person rates 30 drafts (`docs/judge-review.md`). Until then they are provisional.
- Gemini's 98 delivered drafts are judged by both judges, so each judge is shared with another
  draft model: Sol with Haiku and Gemini, Sonnet with Luna and Gemini. On those drafts Sol
  marked 14 faithful and Sonnet 26, agreeing on 80 of 98 (Cohen's kappa 0.45). Sonnet is the
  more lenient judge, but Gemini's drafts under it (26%) still trail Luna's (83%). The extra
  judging cost about US$0.75. The judges are still unchecked against a person.
- The policy corpus is synthetic: it shows the pattern, not a real client's policy.
- The verifier changed the measured rates: with the same judges, faithful drafts rose from 8 to
  59 of 100 (Haiku, judge Sol), from 14 to 79 (Gemini, judge Sol; 92 under Sonnet) and from 83
  to 97 (Luna, judge Sonnet). Some of that is shorter drafts (about one claim fewer). A draft costs
  1.4 to 1.8 times as much, and takes longer for Haiku and Gemini but not for Luna. See the README's `agent_v2` table.
