"""Citation validity checked by code (goal: valid citations 100% by code, reply in the
complaint's language)."""

import json

from triage_copilot.agent import citations as K

COMPLAINT_EN = (
    "PayPal denied my fraud claim by labeling it authorized, despite clear evidence of "
    "impersonation. The transaction was induced by scammers and I did not intend to send the funds."
)
COMPLAINT_ES = (
    "Abrí una cuenta nueva y la usé algunas veces, y al día siguiente mi cuenta fue limitada "
    "y no puedo comunicarme con nadie; quiero la liberación de mis fondos."
)
KNOWN = {"case:18407102", "reg_e:1005.11(c)", "policy:2.2", "policy:3.1"}
RETRIEVED = {"case:18407102", "reg_e:1005.11(c)", "policy:2.2"}


def draft(claims, language="en"):
    return json.dumps(
        {"language": language, "greeting": "Hello,", "claims": claims, "closing": "Regards."}
    )


def check(raw, complaint=COMPLAINT_EN):
    return K.check_draft(raw, complaint, KNOWN, RETRIEVED)


def test_a_draft_citing_only_retrieved_sources_passes():
    raw = draft(
        [
            {"text": "You reported a scam payment.", "cites": ["complaint"]},
            {
                "text": "We open an error investigation.",
                "cites": ["policy:2.2", "reg_e:1005.11(c)"],
            },
        ]
    )
    result = check(raw)
    assert result.ok and (result.cites_valid, result.cites_total) == (3, 3)


def test_an_invented_id_is_rejected():
    result = check(draft([{"text": "x", "cites": ["reg_e:1005.99(z)"]}]))
    assert not result.ok and result.cites_valid == 0
    assert "not a source id" in result.errors[0]


def test_a_real_id_the_tools_never_returned_is_rejected():
    result = check(draft([{"text": "x", "cites": ["policy:3.1"]}]))
    assert not result.ok and "no tool returned" in result.errors[0]


def test_a_claim_without_citation_is_rejected():
    assert not check(draft([{"text": "We will refund you.", "cites": []}])).ok


def test_prose_around_the_object_is_rejected():
    assert not check("Here is the draft: " + draft([{"text": "x", "cites": ["policy:2.2"]}])).ok


def test_a_json_fence_is_tolerated():
    raw = "```json\n" + draft([{"text": "x", "cites": ["policy:2.2"]}]) + "\n```"
    assert check(raw).ok


def test_spanish_complaint_needs_a_spanish_reply():
    raw = draft([{"text": "x", "cites": ["policy:2.2"]}], language="en")
    result = check(raw, COMPLAINT_ES)
    assert not result.ok and '"es"' in result.errors[0]
    assert check(draft([{"text": "x", "cites": ["policy:2.2"]}], "es"), COMPLAINT_ES).ok


def test_language_detection_on_real_complaints():
    assert K.detect_language(COMPLAINT_EN) == "en"
    assert K.detect_language(COMPLAINT_ES) == "es"
