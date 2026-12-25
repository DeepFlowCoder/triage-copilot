"""Intent: the captain's ask that companies correct the model in the Bandeja (TRC-43) and that
personal data is masked before any model sees it (TRC-39), walked in a real browser the way a
person does, against the local app without keys. The steps are written as a person's actions so
they hold when the interface changes."""

import json
import re

import pytest
from person import Person
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e

REVIEWER = "Ana Soporte"
# Complaint 18407102 has three drafts; claude-haiku-5-5 has six claims. The CFPB label is
# "Trouble accessing funds in your mobile or digital wallet".
COMPLAINT, MODEL, CLAIMS = 18407102, "claude-haiku-5-5", 6
RELABEL = "Money was not available when promised"


def test_a_reviewer_corrects_the_model_in_the_bandeja(page):
    person = Person(page)
    person.opens_bandeja()
    person.picks_complaint(COMPLAINT)

    # Without a name nothing is recorded: every change is stored with who made it.
    person.rates_claim(MODEL, 1, False)
    expect(page.get_by_text("Escribe tu nombre")).to_be_visible()
    expect(page.get_by_text("Sin cambios todavía.")).to_be_visible()

    person.writes_reviewer(REVIEWER)
    answers = (False, True, True, True, True, False)
    for n, supported in enumerate(answers[:-1], 1):
        person.rates_claim(MODEL, n, supported)
    # The judge stays hidden until the reviewer has rated every claim.
    expect(person.draft(MODEL)).to_contain_text(
        f"{CLAIMS - 1} de {CLAIMS} afirmaciones calificadas"
    )
    expect(person.draft(MODEL).get_by_text("Tu calificación")).to_have_count(0)

    person.rates_claim(MODEL, CLAIMS, answers[-1])
    verdict = person.sees_judge_verdict(MODEL)
    assert "Tu calificación: no fiel." in verdict
    assert re.search(r"\b(No coinciden|Coinciden)\.", verdict)

    person.chooses_category(RELABEL)
    person.rates_translation(True)

    files = person.exports_files()
    assert sorted(files) == ["gold_review.jsonl", "judge_ratings.jsonl", "translation_review.jsonl"]
    rows = {name: [json.loads(x) for x in text.splitlines()] for name, text in files.items()}
    assert rows["gold_review.jsonl"] == [{"id": COMPLAINT, "decision": "relabel", "label": RELABEL}]
    assert rows["judge_ratings.jsonl"] == [{"id": COMPLAINT, "model": MODEL, "faithful": False}]
    [translation] = rows["translation_review.jsonl"]
    assert translation["id"] == COMPLAINT and translation["translation"] == "fine"
    # The docs say to commit this file to a public repository, so it names no reviewer; the
    # correction log keeps who made each change.
    assert sorted(translation) == ["at", "id", "translation"]
    listing = person.export_listing()
    assert listing.count("1 línea") == 3

    person.opens_quality()
    quality = person.quality_text()
    assert "decisiones tuyas: 1" in quality
    assert "1 borradores calificados por ti" in quality
    assert "kappa de Cohen" in quality
    assert person.csp_errors() == []


def test_the_bandeja_keeps_its_spacing_under_its_own_csp(page):
    # The Bandeja's CSP takes styles only from its stylesheet: a style attribute is refused with
    # a console error and its spacing is lost.
    person = Person(page)
    person.opens_bandeja()
    person.picks_complaint(COMPLAINT)
    person.opens_new_complaint()
    assert person.space_above("#detail .row", "¿La traducción es fiel?") == "8px"
    assert person.space_above("#detail label", "Categoría final") == "12px"
    assert person.space_above("#detail details", "Guía de categorías") == "8px"
    assert person.space_above("div.draft > .row", "Aprobar borrador") == "8px"
    assert person.space_above("#new-panel .row", "Clasificar y redactar") == "8px"
    assert person.csp_errors() == []


def test_probar_shows_a_precomputed_example(page):
    person = Person(page)
    person.opens_probar()
    person.picks_example(4)
    person.presses_classify()
    person.sees_result()
    # Example 4 (complaint 18670568) is an investment scam the local model labels with 67 %.
    expect(page.get_by_text("Fraud or scam").first).to_be_visible()
    text = person.page_text()
    assert re.search(r"67\s?%", text)
    assert "Etiqueta de la CFPB" in text
    expect(person.reply_box()).to_have_value(re.compile(r"investment scam .* \[policy:3\.1\]"))
    assert "no hizo llamadas en vivo" in text


def test_probar_masks_a_name_and_a_phone_before_any_model(page):
    person = Person(page)
    person.opens_probar()
    person.pastes_complaint(
        "Mi nombre es Carlos Ramirez y mi telefono es 415-555-0123. Zelle me quito 500 dolares "
        "de mi cuenta y el banco no responde mis reclamos desde hace un mes."
    )
    person.presses_classify()
    masked = page.get_by_text("Mi nombre es [PERSON] y mi telefono es [PHONE].")
    expect(masked).to_be_visible()
    person.sees_result()
    text = person.page_text()
    assert "Enmascaré 1 nombre, 1 teléfono" in text
    # The model only saw the masked text; the shown result is the local model's.
    assert "respondió el modelo local" in text
    seen = page.get_by_text("Los modelos solo vieron este texto").locator("..").inner_text()
    assert "Carlos" not in seen and "415-555-0123" not in seen


LAPTOP = {"width": 1366, "height": 768}


def test_probar_shows_the_result_beside_the_complaint_without_scrolling_on_a_laptop(page):
    """Intent: TRC-68 part una-interfaz, «el resultado junto a la queja y visible sin desplazar a
    1366×768»."""
    page.set_viewport_size(LAPTOP)
    person = Person(page)
    person.opens_probar()
    person.picks_example(4)
    person.presses_classify()
    person.sees_result()
    complaint = page.locator("#complaint")
    verdict = page.get_by_text("Cascada:")
    reply = person.reply_box()
    for shown in (complaint, verdict, reply):
        expect(shown).to_be_in_viewport(ratio=1)
    beside, result = complaint.bounding_box(), reply.bounding_box()
    assert result["x"] >= beside["x"] + beside["width"]
    assert page.evaluate("document.documentElement.scrollHeight <= window.innerHeight")


def test_categories_read_in_spanish_with_the_cfpb_name_beside_them_and_the_data_unchanged(page):
    """Intent: TRC-68 part una-interfaz, «nombres de categoría en español en pantalla con el
    nombre de la CFPB al lado o al pasar el cursor, sin cambiar los datos»."""
    person = Person(page)
    person.opens_probar()
    person.picks_example(4)
    person.presses_classify()
    person.sees_result()
    expect(page.get_by_text("Cascada: Fraude o estafa (Fraud or scam)")).to_be_visible()

    person.opens_bandeja()
    person.picks_complaint(COMPLAINT)
    # The list shows the Spanish name and keeps the CFPB's in its tooltip.
    row = page.get_by_role("button", name=re.compile(rf"\b{COMPLAINT}\b"))
    assert row.locator("abbr").first.get_attribute("title").startswith("CFPB: ")
    # The CFPB label, in both languages, next to the customer's category.
    expect(
        page.get_by_text(
            "Problemas para acceder a los fondos de la billetera móvil o digital (Trouble"
        ).first
    ).to_be_visible()
    # What is stored is still the CFPB's name.
    options = (
        page.get_by_label("Categoría final")
        .locator("option")
        .evaluate_all("os => os.map(o => o.value)")
    )
    assert RELABEL in options


def test_one_navigation_leads_through_probar_evals_roi_and_the_bandeja(page):
    """Intent: TRC-68 part una-interfaz, «la misma navegación en las tres»; the ROI calculator
    answers in the browser."""
    person = Person(page)
    person.opens_probar()
    for name in ("Evals", "ROI", "Bandeja", "Probar"):
        assert person.nav_labels() == ["Probar", "Evals", "ROI", "Bandeja"]
        person.goes_to(name)
        assert person.current_page() == name
    person.goes_to("ROI")
    before = person.roi_row("Ahorro")
    person.sets_assumption("Quejas por mes", "20000")
    assert person.roi_row("Ahorro") != before
