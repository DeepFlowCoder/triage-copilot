"""Intent: the published masking numbers measure text the rules were not written against, and
the README table is the measured one (task goal: an independent English and Spanish set, pinned
by hash in data/MANIFEST.json, recall and precision per type, the synthetic set a smoke test)."""

import json
import re

from triage_copilot.data.pii import luhn_valid
from triage_copilot.privacy import cli, evaluate, independent, report, synthetic
from triage_copilot.privacy.entities import ENTITIES
from triage_copilot.privacy.mask import get_masker


def test_the_same_seed_gives_the_same_counts_and_they_are_consistent():
    a = evaluate.measure(get_masker(), limit=8)
    assert a == evaluate.measure(get_masker(), limit=8)
    for lang, rows in a["smoke"]["stats"].items():
        assert sum(c["injected"] for c in rows.values()) == 8 * synthetic.PER_COMPLAINT
        assert set(rows) == set(ENTITIES), lang
    cells = [
        c
        for split in a["independent"]["stats"].values()
        for rows in split.values()
        for c in rows.values()
    ]
    assert all(c["found"] <= c["injected"] and c["correct"] <= c["predicted"] for c in cells)


def test_the_readme_tables_equal_the_saved_measurement():
    assert cli.main(["check", "--saved-only"]) == 0


def test_check_fails_when_a_fresh_measurement_differs_from_the_saved_one(monkeypatch):
    saved = evaluate.load()
    changed = {**saved, "smoke": {**saved["smoke"], "language_detected_wrong": 999}}
    monkeypatch.setattr(evaluate, "measure", lambda *a, **k: changed)
    assert cli.main(["check"]) == 1


def test_the_committed_independent_set_is_the_one_the_manifest_pins():
    assert independent.pinned_problem() is None


def test_check_fails_when_the_independent_set_stops_matching_its_pin(monkeypatch, capsys):
    monkeypatch.setattr(independent, "pinned_problem", lambda: "pin broken")
    assert cli.main(["check", "--saved-only"]) == 1
    assert "pin broken" in capsys.readouterr().err


def test_a_changed_file_no_longer_matches_its_pin(tmp_path):
    edited = tmp_path / "pii_independent.jsonl"
    edited.write_bytes(independent.FILE.read_bytes() + b" ")
    assert "does not match" in independent.pinned_problem(path=edited)


def test_the_independent_set_covers_both_languages_splits_and_types_with_valid_spans():
    rows = independent.load()
    seen = set()
    for r in rows:
        assert r["split"] in ("dev", "heldout") and r["language"] in ("en", "es")
        for s in r["spans"]:
            assert s["entity"] in ENTITIES and 0 <= s["start"] < s["end"] <= len(r["text"])
            seen.add((r["language"], s["entity"]))
    assert seen == {(lang, e) for lang in ("en", "es") for e in ENTITIES}
    assert {r["split"] for r in rows} == {"dev", "heldout"}


def test_almost_no_independent_document_has_a_sentence_built_like_the_synthetic_templates():
    shapes = []
    for per_entity in synthetic._TEMPLATES.values():
        for templates in per_entity.values():
            for t in templates:
                head, tail = (re.escape(x.strip()) for x in t.split("{}"))
                shapes.append(re.compile(head + (r"[^\n]{1,60}?" + tail if tail else r"\S")))
    texts = [r["text"] for r in independent.load()]
    matching = [t for t in texts if any(rx.search(t) for rx in shapes)]
    # One document says "I live at ..." by chance; a set made from the templates would match all.
    assert len(matching) <= len(texts) // 100


def test_the_source_labels_the_masking_does_not_target_are_dropped():
    row = {
        "pii_spans": json.dumps(
            [
                {"start": 0, "end": 4, "label": "company"},
                {"start": 5, "end": 9, "label": "ssn"},
                {"start": 10, "end": 12, "label": "first_name"},
            ]
        )
    }
    assert independent.convert(row) == [
        {"entity": "SSN", "start": 5, "end": 9},
        {"entity": "PERSON", "start": 10, "end": 12},
    ]


def test_selection_takes_documents_in_hash_order_until_each_type_has_enough(monkeypatch):
    monkeypatch.setattr(independent, "DOCS_PER_ENTITY", 2)
    span = lambda e: {"entity": e, "start": 0, "end": 1}  # noqa: E731
    docs = [{"id": f"en-{i}", "text": "x", "spans": [span("CARD")]} for i in range(5)]
    docs.append({"id": "en-long", "text": "x" * 3000, "spans": [span("EMAIL")]})
    docs.append({"id": "en-none", "text": "x", "spans": []})
    chosen = independent.select({"en": docs})
    assert len(chosen) == 2
    assert all(r["spans"][0]["entity"] == "CARD" for r in chosen)


def test_the_published_numbers_are_the_counts_added_up():
    cell = lambda i, f, p, c: {"injected": i, "found": f, "predicted": p, "correct": c}  # noqa: E731
    zero = cell(0, 0, 0, 0)
    rows = {e: zero for e in ENTITIES} | {"CARD": cell(10, 4, 5, 5), "EMAIL": cell(10, 2, 15, 5)}
    saved = {
        "smoke": {"stats": {"en": rows, "es": {e: zero for e in ENTITIES}}},
        "independent": {
            "stats": {
                "dev": {lang: {e: cell(5, 5, 5, 5) for e in ENTITIES} for lang in ("en", "es")},
                "heldout": {lang: rows for lang in ("en", "es")},
            }
        },
    }
    # smoke: 6 of 20 found, 10 of 20 predicted right. Independent is its heldout half only, with
    # the same rows in en and es; the dev half (all found here) must not enter the number.
    assert report.headline(saved)["smoke"] == {
        "recall": "30.0",
        "precision": "50.0",
        "values": "20",
    }
    assert report.headline(saved)["independent"]["recall"] == "30.0"
    assert report.headline(saved)["independent"]["values"] == "40"
    assert report.headline(saved)["independent_dev"]["recall"] == "100.0"


def test_the_readme_caveat_on_luhn_valid_cards_holds():
    cards = [
        r["text"][s["start"] : s["end"]]
        for r in independent.load()
        for s in r["spans"]
        if s["entity"] == "CARD"
    ]
    digits = ["".join(c for c in x if c.isdigit()) for x in cards]
    valid = sum(13 <= len(d) <= 19 and luhn_valid(d) for d in digits)
    assert (valid, len(cards)) == (47, 92)


def test_documents_with_an_annotated_credential_are_left_out():
    """GitHub push protection refused a fake token-shaped key held in this set."""
    spans = lambda *labels: {  # noqa: E731
        "pii_spans": json.dumps([{"start": 0, "end": 1, "label": x} for x in labels])
    }
    assert independent.has_credentials(spans("name", "api_key"))
    assert not independent.has_credentials(spans("name", "email"))
