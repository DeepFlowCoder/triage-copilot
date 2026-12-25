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
    assert person.space_above("div.draft-body > .row", "Aprobar borrador") == "8px"
    assert person.space_above("#new-panel .row", "Clasificar y redactar") == "8px"
    assert person.csp_errors() == []


def test_a_reviewer_works_through_a_draft_with_the_keyboard(page):
    """Intent: TRC-68 part revision-teclado, «J y K para la siguiente y la anterior, S y N para
    la afirmación enfocada, A y R para aprobar o rechazar el borrador, con una ayuda visible;
    progreso por borrador y plegar el borrador al decidirlo». Complaint 18407102 asked 18 clicks."""
    person = Person(page)
    person.opens_bandeja()
    person.sees_shortcut_help()
    person.picks_complaint(COMPLAINT)
    person.writes_reviewer(REVIEWER)

    # The cursor starts on the first claim of the first draft; five answers and the sixth.
    person.presses("s", "n", "s", "s", "s")
    assert person.draft_progress(MODEL) == f"{CLAIMS - 1} de {CLAIMS}"
    person.presses("s")
    assert person.draft_progress(MODEL) == f"{CLAIMS} de {CLAIMS}"
    verdict = person.sees_judge_verdict(MODEL)
    assert "Tu calificación: no fiel." in verdict

    # Approving folds the draft and the keys move on to the next one.
    assert not person.draft_is_folded(MODEL)
    person.presses("a")
    assert person.draft_is_folded(MODEL)
    expect(page.get_by_text("1 de 3 decididos")).to_be_visible()
    person.presses("s")
    other = page.locator("div.draft:not(.decided)").first
    assert other.locator(".badge").first.inner_text().startswith("1 de ")

    # A draft with unanswered claims is not approved by the key.
    person.presses("a")
    expect(page.get_by_text("Califica todas las afirmaciones antes de aprobar")).to_be_visible()

    # K and J walk the list; 18407102 is the last row, so K goes first.
    first = person.sees_selected_complaint()
    person.presses("k")
    expect(page.get_by_role("heading", level=2, name=first)).to_have_count(0)
    expect(page.get_by_text("Queja 199 de 200")).to_be_visible()
    person.presses("j")
    expect(page.get_by_role("heading", level=2, name=first)).to_be_visible()
    assert person.csp_errors() == []

    files = person.exports_files()
    ratings = [json.loads(x) for x in files["judge_ratings.jsonl"].splitlines()]
    assert ratings == [{"id": COMPLAINT, "model": MODEL, "faithful": False}]


def test_letters_typed_in_the_reviewer_field_are_not_shortcuts(page):
    person = Person(page)
    person.opens_bandeja()
    person.picks_complaint(COMPLAINT)
    before = person.sees_selected_complaint()
    page.get_by_label("Revisor").press_sequentially("jksnar")
    assert page.get_by_label("Revisor").input_value() == "jksnar"
    assert person.sees_selected_complaint() == before
    expect(page.get_by_text("Sin cambios todavía.")).to_be_visible()


def test_the_reviewer_is_marked_required_before_the_first_change(page):
    """Intent: TRC-68 part revision-teclado, «Revisor marcado como obligatorio antes del primer
    cambio»."""
    person = Person(page)
    person.opens_bandeja()
    expect(page.get_by_label("Revisor (obligatorio)")).to_be_visible()
    expect(page.get_by_text("Obligatorio: cada cambio queda con tu nombre.")).to_be_visible()
    person.writes_reviewer(REVIEWER)
    expect(page.get_by_text("Obligatorio: cada cambio queda con tu nombre.")).to_be_hidden()


def test_the_tabs_follow_the_aria_arrow_key_pattern(page):
    """Intent: TRC-68 part revision-teclado, «pestañas con flechas según el patrón ARIA»."""
    person = Person(page)
    person.opens_bandeja()
    bandeja, calidad = (
        page.get_by_role("tab", name="Bandeja"),
        page.get_by_role("tab", name="Calidad"),
    )
    bandeja.focus()
    page.keyboard.press("ArrowRight")
    expect(calidad).to_be_focused()
    expect(calidad).to_have_attribute("aria-selected", "true")
    expect(page.get_by_role("tabpanel")).to_contain_text("Recalcula la exactitud")
    # Only the open tab sits in the Tab order.
    expect(bandeja).to_have_attribute("tabindex", "-1")
    page.keyboard.press("ArrowRight")
    expect(bandeja).to_be_focused()
    page.keyboard.press("End")
    expect(calidad).to_be_focused()
    page.keyboard.press("Home")
    expect(bandeja).to_be_focused()


def test_reset_is_apart_from_export_and_asks_before_deleting(page):
    """Intent: TRC-68 part revision-teclado, «Reiniciar separado de Exportar archivos y con
    confirmación clara»."""
    person = Person(page)
    person.opens_bandeja()
    person.picks_complaint(COMPLAINT)
    person.writes_reviewer(REVIEWER)
    person.rates_translation(True)
    toolbar = page.locator(".toolbar")
    expect(toolbar.get_by_role("button", name="Exportar archivos")).to_be_visible()
    expect(toolbar.get_by_role("button", name="Reiniciar")).to_have_count(0)

    person.asks_to_reset()
    expect(page.get_by_text("¿Borrar tus 2 cambios guardados en este navegador?")).to_be_visible()
    page.get_by_role("button", name="No, conservarlos").click()
    expect(page.get_by_text("Sin cambios todavía.")).to_have_count(0)

    person.asks_to_reset()
    page.get_by_role("button", name="Sí, borrar 2").click()
    expect(page.get_by_text("Sin cambios todavía.")).to_be_visible()


def test_the_bandeja_fits_a_phone_and_keeps_percentages_whole(page):
    """Intent: TRC-68 part revision-teclado, «espacio duro entre número y %; filtros y barra que
    no se partan a 390 px»."""
    page.set_viewport_size({"width": 390, "height": 844})
    person = Person(page)
    person.opens_bandeja()
    assert not person.page_overflows_sideways()
    for filtro in ("Todas", "Por revisar", "Decididas"):
        box = page.get_by_role("button", name=re.compile(filtro)).bounding_box()
        assert box["height"] < 48, f"«{filtro}» breaks over two lines"
    row = page.get_by_role("button", name=re.compile(rf"\b{COMPLAINT}\b"))
    assert re.search(r"\d\u00a0%", row.inner_text())
    person.picks_complaint(COMPLAINT)
    assert not person.page_overflows_sideways()
    assert (
        page.get_by_role("button", name=re.compile(rf"\b{COMPLAINT}\b"))
        .get_attribute("aria-label")
        .startswith(f"Queja {COMPLAINT}, ")
    )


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


def test_probar_masks_a_label_name_an_address_and_an_account_before_any_model(page):
    """Intent: TRC-86 part reglas-por-tipo, «cambia lo que la demo y el MCP ocultan antes de
    cualquier modelo»: a name on a form label line, a street address and an account number."""
    person = Person(page)
    person.opens_probar()
    person.pastes_complaint(
        "Nombre del cliente: Carlos Ramirez\nVivo en Calle Morelos 123, Colonia Centro, 64000 "
        "Monterrey. Mi IBAN es ES91 2100 0418 4502 0005 1332 y sigue congelada y nadie responde."
    )
    person.presses_classify()
    masked = page.get_by_text("Nombre del cliente: [PERSON]")
    expect(masked).to_be_visible()
    person.sees_result()
    assert "Enmascaré 1 número de cuenta, 1 dirección, 1 nombre." in person.page_text()
    seen = page.get_by_text("Los modelos solo vieron este texto").locator("..").inner_text()
    assert not any(v in seen for v in ("Carlos", "Calle Morelos", "ES91 2100"))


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
