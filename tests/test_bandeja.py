"""Intent: a company's staff correct the model from the Bandeja page and the corrections reach the
files the evals already read (the captain's ask and the approved Bandeja plan), without Gradio
session memory, which would keep the Cloud Run instance billed."""

import json
import shutil

import gradio as gr
import pytest
from fastapi.testclient import TestClient

from triage_copilot.agent.verdicts import agreement
from triage_copilot.demo import app as A
from triage_copilot.demo.bandeja import EXAMPLES_LOG, load_routing
from triage_copilot.demo.limits import Limiter, MemoryUsage
from triage_copilot.demo.live import LiveResult
from triage_copilot.evals import config as EC
from triage_copilot.evals.sets import load_review, load_set
from triage_copilot.privacy.mask import Masked

WHO, WHEN = "Ana Soporte", "2026-12-22T10:00:00+00:00"
MONEY = "Money was not available when promised"
# Complaint 18407102 has three drafts (claude-haiku-5-5 has six claims) and the CFPB label
# "Trouble accessing funds in your mobile or digital wallet".
CID, DRAFT_MODEL, CLAIMS = 18407102, "claude-haiku-5-5", 6


def line(cid, field, after, before=None):
    return {
        "id": cid,
        "field": field,
        "before": before,
        "after": after,
        "reviewer": WHO,
        "at": WHEN,
    }


class FakeLive:
    def __init__(self):
        self.calls = 0
        self.seen = []

    def run(self, text):
        self.calls += 1
        self.seen.append(text)
        return LiveResult(
            "Fraud or scam", "llm", 0.9, "Hola [complaint]", [{"text": "x", "cites": []}], {}
        )


def settings(live_key=True, review_log=None, live=None):
    return A.Settings(
        live_key=live_key,
        limiter=Limiter(MemoryUsage(), 10, 200),
        salt="s",
        live_factory=lambda: live,
        review_log=review_log,
    )


@pytest.fixture(scope="module")
def live():
    return FakeLive()


@pytest.fixture(scope="module")
def client(live):
    return TestClient(A.create_app(settings(live=live)))


def full_rating(answers=(False, True, True, True, True, False)):
    return [line(CID, f"claim:{DRAFT_MODEL}:{n}", a) for n, a in enumerate(answers, 1)]


def test_routing_covers_exactly_the_twelve_labels():
    routing = load_routing()
    assert set(routing["team_of"]) == set(EC.labels())
    assert len(routing["team_of"]) == 12


def test_a_routing_file_that_leaves_a_label_out_is_refused(tmp_path):
    text = (EC.ROOT / "config" / "routing.yaml").read_text(encoding="utf-8")
    broken = tmp_path / "routing.yaml"
    broken.write_text(text.replace("    - Other service problem\n", ""), encoding="utf-8")
    with pytest.raises(ValueError, match="Other service problem"):
        load_routing(broken)


def test_the_list_has_the_200_candidates_newest_first_with_the_102_flags(client):
    rows = client.get("/api/bandeja/complaints").json()
    assert len(rows) == 200
    assert [r["date"] for r in rows] == sorted((r["date"] for r in rows), reverse=True)
    assert sum(r["flagged"] for r in rows) == 102
    assert {r["team"] for r in rows} <= {"Fraude", "Pagos", "Cuentas", "Atención"}


def test_detail_shows_the_mirror_votes_and_each_claim_with_its_cited_text(client):
    d = client.get(f"/api/bandeja/complaints/{CID}").json()
    assert d["text"].startswith("I opened a new PayPal") and d["text_es"].startswith("Abrí")
    assert len(d["votes"]) == 3
    haiku = next(x for x in d["drafts"] if x["model"] == DRAFT_MODEL)
    assert len(haiku["claims"]) == CLAIMS
    cited = {c["id"]: c["text"] for claim in haiku["claims"] for c in claim["cites"]}
    assert cited["complaint"] == d["text"]
    assert cited["policy:5.1"].strip() != ""
    assert haiku["verdicts"][0]["supported"] == [False, True, True, True, True, False]


def test_the_two_earlier_relabels_are_examples_and_the_published_gold_is_unchanged(client):
    shown = {e["id"]: e["after"] for e in client.get("/api/bandeja/examples").json()}
    assert shown == {18459922: MONEY, 18587231: MONEY}
    assert not (EC.DATA / "gold_review.jsonl").exists()
    assert {i.id for i in load_set("gold")} >= {18459922, 18587231}


def test_the_example_lines_pass_the_same_check_as_the_page_writes(client):
    log = [json.loads(x) for x in EXAMPLES_LOG.read_text(encoding="utf-8").splitlines()]
    assert client.post("/api/bandeja/export", json={"log": log}).status_code == 200


def test_an_exported_review_is_read_by_load_review_and_rescoring_and_agreement(client, tmp_path):
    log = [
        line(CID, "final_label", MONEY),  # relabel (CFPB label differs)
        line(18407102, "final_label", "no_decision", MONEY),  # last decision wins: now a drop
        line(18459922, "final_label", MONEY),
        line(18587231, "final_label", "Trouble accessing funds in your mobile or digital wallet"),
        line(CID, "translation", "wrong"),
        *full_rating(),
    ]
    files = client.post("/api/bandeja/export", json={"log": log}).json()
    data = tmp_path / "data"
    shutil.copytree(EC.DATA, data, ignore=shutil.ignore_patterns("index", "corpus", "processed"))
    for name, text in files.items():
        (data / name).write_text(text, encoding="utf-8")

    review = load_review(data / "gold_review.jsonl")
    assert review == {
        18407102: {"id": 18407102, "decision": "drop"},
        18459922: {"id": 18459922, "decision": "relabel", "label": MONEY},
        18587231: {"id": 18587231, "decision": "keep"},
    }
    gold = {i.id: i.label for i in load_set("gold", data)}
    assert CID not in gold and gold[18459922] == MONEY and len(gold) == 199
    assert CID not in {i.id for i in load_set("gold_es", data)}

    # Rescoring on that truth, from the answers already in the committed summary.
    summary = json.loads((EC.RESULTS / "summary.json").read_text(encoding="utf-8"))
    preds = summary["models"]["gemini-4-hydrogen"]["gold"]["predictions"]
    expected = sum(preds[str(i)] == label for i, label in gold.items()) / 199
    rated = {
        (r["id"], r["model"]): r["faithful"]
        for r in map(json.loads, files["judge_ratings.jsonl"].splitlines())
    }
    assert rated == {(CID, DRAFT_MODEL): False}
    stats = agreement(
        [json.loads(x) for x in (EC.RESULTS / "agent" / "drafts.jsonl").read_text().splitlines()],
        rated,
    )
    # The judge also called this draft unfaithful, so one draft, one agreement.
    assert (stats["n"], stats["agree"]) == (1, 1)

    q = client.post("/api/quality", json={"log": log}).json()
    hydrogen = next(m for m in q["models"] if m["model"] == "gemini-4-hydrogen")
    assert hydrogen["reviewed"]["value"] == pytest.approx(expected)
    v2 = next(
        m for m in q["models"] if m["model"] == "claude-haiku-5-5" and m["prompt"] == "triage_v2"
    )
    assert v2["protocol"] == "json_schema"
    assert (q["n_gold"], q["decisions"]) == (199, 3)
    assert q["agreement"]["agree"] == 1


def test_translation_review_is_written_in_its_documented_shape_without_the_reviewers_name(client):
    # Approved privacy plan: the docs say to commit this file to the public repository.
    files = client.post(
        "/api/bandeja/export", json={"log": [line(CID, "translation", "fine")]}
    ).json()
    assert json.loads(files["translation_review.jsonl"]) == {
        "id": CID,
        "translation": "fine",
        "at": WHEN,
    }
    assert all(WHO not in text for text in files.values())


def test_a_draft_with_one_claim_unrated_is_not_exported_as_a_rating(client):
    files = client.post("/api/bandeja/export", json={"log": full_rating()[:-1]}).json()
    assert files["judge_ratings.jsonl"] == ""


def test_one_unsupported_claim_makes_the_draft_unfaithful_and_all_yes_makes_it_faithful(client):
    bad = client.post("/api/bandeja/export", json={"log": full_rating()}).json()
    good = client.post("/api/bandeja/export", json={"log": full_rating((True,) * 6)}).json()
    assert json.loads(bad["judge_ratings.jsonl"])["faithful"] is False
    assert json.loads(good["judge_ratings.jsonl"])["faithful"] is True


@pytest.mark.parametrize(
    "bad",
    [
        line(CID, "final_label", "Not a label"),
        line(CID, "colour", "red"),
        line(999, "final_label", MONEY),
        line(CID, "status", "Archivada"),
        line(CID, "outcome", "Closed with a hug"),
        {**line(CID, "translation", "fine"), "extra": 1},
        {**line(CID, "translation", "fine"), "at": "yesterday"},
        {**line(CID, "translation", "fine"), "reviewer": ""},
    ],
)
def test_a_log_line_the_page_could_not_write_is_refused(client, bad):
    assert client.post("/api/bandeja/export", json={"log": [bad]}).status_code == 422
    assert client.post("/api/quality", json={"log": [bad]}).status_code == 422


def test_the_new_complaint_panel_says_google_may_read_and_use_what_a_free_key_sends(client):
    # Approved privacy plan, answer "decir": the Gemini API terms, Unpaid Services, read 24 Dec.
    privacy = client.get("/api/bandeja/config").json()["privacy"]
    notice = privacy["notice"]
    assert "clave gratuita" in notice
    assert "Google puede leerlo" in notice and "usarlo para mejorar sus productos" in notice
    assert "piden no enviarle datos personales" in notice
    assert privacy["terms_url"] == "https://ai.google.dev/gemini-api/terms"


def test_the_public_demo_keeps_the_log_in_the_browser(client):
    assert client.get("/api/bandeja/config").json()["storage"] == "browser"
    assert (
        client.post(
            "/api/bandeja/log", json={"entries": [line(CID, "translation", "fine")]}
        ).status_code
        == 404
    )
    assert client.get("/api/bandeja/log").status_code == 404


def test_with_a_review_log_every_person_appends_to_one_team_file(tmp_path):
    path = tmp_path / "team" / "log.jsonl"
    c = TestClient(A.create_app(settings(review_log=path)))
    assert c.get("/api/bandeja/config").json()["storage"] == "file"
    first, second = line(CID, "translation", "fine"), line(CID, "final_label", MONEY)
    c.post("/api/bandeja/log", json={"entries": [first]})
    got = c.post("/api/bandeja/log", json={"entries": [second]}).json()
    assert got == [first, second]
    assert [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] == got
    refused = c.post("/api/bandeja/log", json={"entries": [line(CID, "colour", "red")]})
    assert refused.status_code == 422 and len(path.read_text(encoding="utf-8").splitlines()) == 2


def test_a_new_complaint_is_masked_before_any_model_or_the_log_sees_it(live):
    """Intent: the Bandeja takes pasted text under the same masking rule as the demo."""
    live.seen.clear()
    c = TestClient(A.create_app(settings(live=live)))
    card = "My card 4111 1111 1111 1111 was charged twice and nobody answers my messages."
    got = c.post("/api/bandeja/new", json={"text": card}).json()
    assert "4111" not in got["text"] and "[CARD" in got["text"]
    assert got["notice"] == "Enmascaré 1 tarjeta. "
    assert live.seen == [got["text"]]


def test_text_still_holding_personal_data_after_masking_or_of_wrong_length_reaches_no_model(live):
    before = live.calls
    s = settings(live=live)
    leaky = "My card 4111 1111 1111 1111 was charged twice and nobody answers my messages."
    s.masker = lambda text: Masked(leaky, {"PERSON": 1}, "en")
    c = TestClient(A.create_app(s))
    assert c.post("/api/bandeja/new", json={"text": leaky}).status_code == 422
    assert c.post("/api/bandeja/new", json={"text": "too short"}).status_code == 422
    assert live.calls == before


NEW = "The company froze my wallet after I verified my identity and nobody answers my messages."


def test_a_new_complaint_uses_the_live_path_and_its_limit_then_falls_back_to_local():
    fake = FakeLive()
    s = settings(live=fake)
    s.limiter = Limiter(MemoryUsage(), 1, 200)
    c = TestClient(A.create_app(s))
    first = c.post("/api/bandeja/new", json={"text": NEW}).json()
    assert (first["source"], first["reply"], first["team"]) == ("llm", "Hola [complaint]", "Fraude")
    second = c.post("/api/bandeja/new", json={"text": NEW}).json()
    assert second["source"] == "local" and second["reply"] is None
    assert "límite de 1 solicitudes" in second["notice"] and fake.calls == 1


def test_a_new_complaint_without_a_live_key_gets_the_local_answer():
    out = (
        TestClient(A.create_app(settings(live_key=False)))
        .post("/api/bandeja/new", json={"text": NEW})
        .json()
    )
    assert out["source"] == "local" and out["label"] in EC.labels() and out["notice"]


def test_the_page_is_static_and_the_gradio_header_links_to_it(client):
    page = client.get("/bandeja")
    assert page.status_code == 200 and "Bandeja" in page.text
    assert client.get("/bandeja/assets/bandeja.js").status_code == 200
    config = A.build_blocks(A.Demo(settings())).get_config_file()
    shown = [c["props"].get("value", "") for c in config["components"] if c["type"] == "markdown"]
    assert any("](/bandeja)" in str(v) for v in shown)


def test_the_gradio_app_does_not_ask_for_the_heartbeat():
    demo = A.Demo(settings())
    assert A.build_blocks(demo).get_config_file()["connect_heartbeat"] is False


def test_the_heartbeat_check_would_catch_gradio_session_memory():
    with gr.Blocks() as page:
        gr.State(0)
    assert page.get_config_file()["connect_heartbeat"] is True


def test_the_list_counts_drafts_so_a_reviewer_can_find_the_complaints_that_have_them(client):
    rows = client.get("/api/bandeja/complaints").json()
    assert sum(r["drafts"] > 0 for r in rows) == 100
    assert next(r for r in rows if r["id"] == CID)["drafts"] == 3
    assert sum(r["drafts"] > 0 and r["flagged"] for r in rows) == 2
    assert sum(r["drafts"] for r in rows) == 298  # two of the 300 drafts were never delivered


def test_when_the_llm_gives_no_valid_label_the_local_answer_is_shown_whole():
    class NoLabel(FakeLive):
        def run(self, text):
            result = super().run(text)
            result.label, result.source, result.confidence = None, "llm", 0.99
            return result

    out = (
        TestClient(A.create_app(settings(live=NoLabel())))
        .post("/api/bandeja/new", json={"text": NEW})
        .json()
    )
    assert out["source"] == "local" and out["confidence"] < 0.99
    assert out["label"] in EC.labels() and out["reply"] == "Hola [complaint]"
