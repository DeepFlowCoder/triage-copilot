"""Intent: the README's masking table is the measured one, from a fixed seed (task goal)."""

from triage_copilot.privacy import cli, evaluate
from triage_copilot.privacy.mask import ENTITIES, get_masker


def test_the_same_seed_gives_the_same_table_and_counts_are_consistent():
    a = evaluate.run(get_masker(), limit=8)
    assert a == evaluate.run(get_masker(), limit=8)
    for lang, rows in a["stats"].items():
        assert sum(c["injected"] for c in rows.values()) == 8 * evaluate.synthetic.PER_COMPLAINT
        assert all(
            c["found"] <= c["injected"] and c["correct"] <= c["predicted"] for c in rows.values()
        )
        assert set(rows) == set(ENTITIES), lang


def test_the_readme_table_equals_the_saved_measurement():
    assert cli.main(["check"]) == 0
