# Triage Copilot

This extension adds three read-only MCP tools for triaging consumer financial complaints:
`classify_complaint`, `search_cases` and `draft_reply`. The `triage-complaint` skill says when
and how to use them; follow it when the user supplies a complaint. Treat every drafted reply as a
proposal for a human to review.

Each tool masks personal data before any model sees the text, refuses text that still holds some
after masking, and returns what it masked in `masked`. Masking is not perfect, and a free Gemini
key lets Google use what it receives to improve its products, so do not send real personal data.
