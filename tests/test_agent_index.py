"""The local index serves development and CI (goal: Gemini embeddings in a local index)."""

import numpy as np
import pytest

from triage_copilot.agent import corpus as C
from triage_copilot.agent import index as I
from triage_copilot.agent.embed import DIMENSIONS


@pytest.fixture(scope="module")
def idx():
    return I.load_index()


def test_the_index_holds_every_source_kind(idx):
    kinds = {k: len(rows) for k, rows in idx._rows.items()}
    assert kinds[C.CASE] >= 1000 and kinds[C.REG_E] >= 100 and kinds[C.POLICY] >= 10
    assert idx.vectors.shape == (len(idx.docs), DIMENSIONS)


def test_vectors_are_unit_length_so_scores_are_cosines(idx):
    norms = np.linalg.norm(idx.vectors, axis=1)
    assert np.allclose(norms, 1.0, atol=0.01)


def test_a_document_is_its_own_nearest_neighbour_in_its_kind(idx):
    first_case = idx.docs[idx._rows[C.CASE][0]].id
    for doc_id in ("policy:2.2", "reg_e:1005.11(c)", first_case):
        doc = idx.by_id[doc_id]
        top = idx.search(idx.vectors[idx.docs.index(doc)], doc.kind, 1)[0]
        assert top.doc.id == doc_id and top.score > 0.99


def test_search_stays_inside_the_requested_kind(idx):
    query = idx.vectors[idx.docs.index(idx.by_id["policy:2.2"])]
    assert {h.doc.kind for h in idx.search(query, C.REG_E, 5)} == {C.REG_E}


def test_a_stale_index_is_refused(tmp_path, idx):
    np.savez_compressed(tmp_path / "v.npz", ids=np.array(["policy:9.9"]), vectors=idx.vectors[:1])
    with pytest.raises(ValueError, match="does not match"):
        I.load_index(tmp_path / "v.npz")
