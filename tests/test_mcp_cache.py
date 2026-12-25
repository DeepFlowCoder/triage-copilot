"""The MCP server's cache keeps no call older than 30 days (approved privacy plan: the cache
holds only masked text and deletes entries of more than 30 days)."""

import datetime as dt
import json

from triage_copilot.agent import mcp_cache as MC
from triage_copilot.evals.cache import Entry

ON = dt.date(2026, 12, 24)


def touch(root, rel):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")
    return path


def test_files_written_30_or_more_days_ago_and_undated_ones_go_younger_ones_stay(tmp_path):
    gone = [
        "evals/claude-haiku-5-5.2026-11-24.jsonl",  # 30 days before ON
        "agent/gemini-3.1-flash-lite.2026-10-01.jsonl",
        "queries.2026-11-24.jsonl",
        "evals/claude-haiku-5-5.jsonl",  # the layout of earlier versions, never masked
        "agent/claude-haiku-5-5.jsonl",
        "queries.jsonl",
    ]
    kept = [
        "evals/claude-haiku-5-5.2026-11-25.jsonl",  # 29 days before ON
        "agent/claude-haiku-5-5.2026-12-24.jsonl",
        "queries.2026-12-24.jsonl",
        "notes.txt",  # not a cache file
    ]
    for rel in gone + kept:
        touch(tmp_path, rel)

    deleted = MC.prune(tmp_path, ON)

    assert sorted(str(p.relative_to(tmp_path)) for p in deleted) == sorted(gone)
    left = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*") if p.is_file())
    assert left == sorted(kept)


def test_a_new_entry_is_appended_to_the_file_of_its_day_and_read_back_on_restart(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(MC, "today", lambda: ON)
    entry = Entry("k1", "claude-haiku-5-5", "triage_v1", "{}", 10, 2, 0.1, 0.00002, "stop")
    MC.DailyCache(tmp_path / "evals").put(entry)

    path = tmp_path / "evals" / "claude-haiku-5-5.2026-12-24.jsonl"
    assert json.loads(path.read_text(encoding="utf-8"))["key"] == "k1"
    assert MC.DailyCache(tmp_path / "evals").get("k1") == entry
