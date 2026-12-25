"""Intent: rebuilding the CFPB splits keeps the pin of the independent PII set in
data/MANIFEST.json (task goal: the set is fixed by hash there)."""

import json

from triage_copilot.data import cli


def test_a_manifest_rewrite_keeps_the_independent_set_pin(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    pinned = {"file": "data/pii_independent.jsonl", "sha256": "ab" * 32, "rows": 3}
    old = {"pii_independent": pinned, "committed_files": {"data/pii_independent.jsonl": "ab" * 32}}
    (tmp_path / cli.MANIFEST).write_text(json.dumps(old), encoding="utf-8")
    rebuilt = {"committed_files": {"data/bank.jsonl": "cd" * 32}, "splits": {}, "sampled": {}}
    monkeypatch.setattr(cli, "load_sources", lambda _: [])
    monkeypatch.setattr(cli, "download", lambda *_: [])
    monkeypatch.setattr(cli, "build", lambda *_: rebuilt)

    cli.main(["--root", str(tmp_path), "--write-manifest"])

    written = json.loads((tmp_path / cli.MANIFEST).read_text(encoding="utf-8"))
    assert written["pii_independent"] == pinned
    assert written["committed_files"] == {
        "data/bank.jsonl": "cd" * 32,
        "data/pii_independent.jsonl": "ab" * 32,
    }
