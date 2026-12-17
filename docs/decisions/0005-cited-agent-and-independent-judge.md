# 5. A drafting agent whose every claim cites a source, checked by a judge from another provider

## Context

A reply to a complaint is only useful if a person can trust it. A fluent draft that invents a
policy or a regulation is worse than no draft. Models also grade their own provider's output
generously.

## Decision

The agent drafts a reply in the complaint's language where every claim cites a retrieved similar
case, a paragraph of Regulation E or a section of a (synthetic) company policy. Code, not the
model, checks that every citation exists and was retrieved; a draft that fails is sent back for up to two
repairs and otherwise not delivered. A separate judge from a different provider decides, claim by claim,
whether the cited text supports it, and one unsupported claim makes the draft unfaithful. The agent
is exposed as an MCP server with read-only tools.

## Consequences

- Citations are always valid in delivered drafts; whether they are faithful is a separate, judged
  question.
- The two judges differ in strictness, so faithfulness rates are not comparable across draft
  models until a person rates 30 drafts (`docs/judge-review.md`). Until then they are provisional.
- The policy corpus is synthetic: it shows the pattern, not a real client's policy.
