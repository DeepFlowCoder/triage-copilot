"""Intent: a person's review of the flagged gold candidates becomes the truth for both the English
gold set and its Spanish mirror, and a review that cannot mean what its writer wanted is refused."""

import json

import pytest

from triage_copilot.evals.sets import ReviewError, load_set

CANDIDATES = [
    (1, "Fraud or scam"),
    (2, "Other transaction problem"),
    (3, "Other transaction problem"),
]


def write(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


@pytest.fixture
def data(tmp_path):
    write(
        tmp_path / "gold_candidates.jsonl",
        [{"id": i, "narrative": f"complaint {i}", "label": label} for i, label in CANDIDATES],
    )
    write(
        tmp_path / "gold_es.jsonl",
        [{"id": i, "narrative": f"queja {i}", "label": label} for i, label in CANDIDATES],
    )
    return tmp_path


def truth(name, data):
    return {i.id: i.label for i in load_set(name, data)}


def test_without_a_review_the_cfpb_labels_are_the_truth(data):
    assert truth("gold", data) == dict(CANDIDATES)
    assert truth("gold_es", data) == dict(CANDIDATES)


def test_keep_drop_and_relabel_apply_to_both_gold_sets(data):
    write(
        data / "gold_review.jsonl",
        [
            {"id": 1, "decision": "keep"},
            {"id": 2, "decision": "drop"},
            {"id": 3, "decision": "relabel", "label": "Money was not available when promised"},
        ],
    )
    expected = {1: "Fraud or scam", 3: "Money was not available when promised"}
    assert truth("gold", data) == expected
    assert truth("gold_es", data) == expected


@pytest.mark.parametrize(
    "record",
    [
        {"id": 1, "decision": "remove"},
        {"id": 1, "decision": "relabel"},
        {"id": 1, "decision": "relabel", "label": "Wrong amount"},
        {"id": 1, "decision": "keep", "label": "Other"},
        {"id": 99, "decision": "drop"},
    ],
    ids=["bad-decision", "no-label", "bad-label", "keep-with-label", "not-gold"],
)
def test_a_review_that_cannot_mean_what_was_written_is_refused(data, record):
    write(data / "gold_review.jsonl", [record])
    with pytest.raises(ReviewError):
        load_set("gold", data)


def test_a_complaint_reviewed_twice_is_refused(data):
    write(
        data / "gold_review.jsonl",
        [{"id": 1, "decision": "keep"}, {"id": 1, "decision": "drop"}],
    )
    with pytest.raises(ReviewError, match="twice"):
        load_set("gold", data)
