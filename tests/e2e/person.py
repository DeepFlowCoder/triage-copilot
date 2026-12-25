"""What a person does in the demo, one method per action.

Every way of finding something on a page lives here, by the visible words a person reads, so a new
interface changes this file and leaves the journeys as they are.
"""

import re

from playwright.sync_api import Page, expect


class Person:
    def __init__(self, page: Page):
        self.page = page
        # Chrome logs a CSP refusal to the console and carries on without what it refused, so
        # nothing else on the page shows it.
        self.console: list[str] = []
        page.on("console", lambda message: self.console.append(message.text))

    # ---- Bandeja ------------------------------------------------------------------------

    def opens_bandeja(self):
        self.page.goto("/bandeja")
        expect(self.page.get_by_role("button", name=re.compile(r"\b18407102\b"))).to_be_visible()

    def picks_complaint(self, complaint_id: int):
        self.page.get_by_role("button", name=re.compile(rf"\b{complaint_id}\b")).click()
        expect(self.page.get_by_role("heading", name=f"Queja {complaint_id}")).to_be_visible()

    def writes_reviewer(self, name: str):
        self.page.get_by_label("Revisor").fill(name)
        self.page.get_by_label("Revisor").press("Tab")

    def draft(self, model: str):
        return self.page.locator("div.draft", has_text=model)

    def presses(self, *keys: str):
        """Keys pressed with nothing focused, as a person reading the list does."""
        self.page.locator("body").click(position={"x": 2, "y": 2})
        for key in keys:
            self.page.keyboard.press(key)

    def draft_progress(self, model: str) -> str:
        """The «2 de 6» badge in a draft's header."""
        return self.draft(model).locator(".badge").first.inner_text()

    def draft_is_folded(self, model: str) -> bool:
        return (
            self.draft(model).get_by_role("button", name=model).get_attribute("aria-expanded")
            == "false"
        )

    def sees_selected_complaint(self) -> str:
        return self.page.get_by_role("heading", level=2).first.inner_text()

    def sees_shortcut_help(self):
        expect(self.page.get_by_text("Atajos:")).to_be_visible()

    def asks_to_reset(self):
        self.page.get_by_role("button", name="Reiniciar").click()

    def tab_names(self) -> list[str]:
        return self.page.get_by_role("tab").all_inner_texts()

    def page_overflows_sideways(self) -> bool:
        return self.page.evaluate(
            "document.documentElement.scrollWidth > document.documentElement.clientWidth"
        )

    def rates_claim(self, model: str, number: int, supported: bool):
        """Answers «¿La fuente lo respalda?» for the nth claim of a draft."""
        answer = "Sí" if supported else "No"
        self.draft(model).get_by_role("button", name=answer, exact=True).nth(number - 1).click()

    def sees_judge_verdict(self, model: str) -> str:
        verdict = self.draft(model).get_by_text("Tu calificación")
        expect(verdict).to_be_visible()
        return verdict.inner_text()

    def chooses_category(self, label: str):
        self.page.get_by_label("Categoría final").select_option(value=label)

    def rates_translation(self, faithful: bool):
        self.page.get_by_role(
            "button", name="Correcta" if faithful else "Incorrecta", exact=True
        ).click()

    def exports_files(self) -> dict[str, str]:
        """Presses «Exportar archivos» and downloads every file offered; name -> text."""
        self.page.get_by_role("button", name="Exportar archivos").click()
        links = self.page.locator("#export-panel a[download]")
        expect(links.first).to_be_visible()
        files = {}
        for i in range(links.count()):
            with self.page.expect_download() as d:
                links.nth(i).click()
            download = d.value
            with open(download.path(), encoding="utf-8") as f:
                files[download.suggested_filename] = f.read()
        return files

    def export_listing(self) -> str:
        return self.page.locator("#export-panel").inner_text()

    def opens_new_complaint(self):
        self.page.get_by_role("button", name="Nueva queja").click()
        expect(self.page.get_by_role("button", name="Clasificar y redactar")).to_be_visible()

    def space_above(self, block: str, words: str) -> str:
        """The top margin Chrome draws above the first `block` (a CSS selector) holding `words`."""
        found = self.page.locator(block, has_text=words).first
        return found.evaluate("e => getComputedStyle(e).marginTop")

    def csp_errors(self) -> list[str]:
        return [text for text in self.console if "Content Security Policy" in text]

    def opens_quality(self):
        self.page.get_by_role("tab", name="Calidad").click()
        self.page.get_by_role("button", name="Recalcular").click()

    def quality_text(self) -> str:
        panel = self.page.locator("#quality")
        expect(panel.get_by_text("Conjunto de oro")).to_be_visible()
        return panel.inner_text()

    # ---- Probar -------------------------------------------------------------------------

    def opens_probar(self):
        self.page.goto("/")
        expect(self.page.get_by_role("button", name="Clasificar y redactar")).to_be_visible()

    def picks_example(self, number: int):
        self.page.get_by_label("Queja real precalculada").select_option(index=number - 1)

    def pastes_complaint(self, text: str):
        self.page.get_by_label("O pega una queja").fill(text)

    def presses_classify(self):
        self.page.get_by_role("button", name="Clasificar y redactar").click()

    def sees_result(self):
        expect(self.page.get_by_text("Cascada:")).to_be_visible()

    def reply_box(self):
        return self.page.get_by_label("Borrador de respuesta con citas")

    def page_text(self) -> str:
        return self.page.locator("body").inner_text()

    # ---- Navigation, Evals, ROI -----------------------------------------------------------

    def nav_labels(self) -> list[str]:
        return self.page.get_by_label("Páginas de la demo").get_by_role("link").all_inner_texts()

    def current_page(self) -> str:
        return (
            self.page.get_by_label("Páginas de la demo").locator("[aria-current=page]").inner_text()
        )

    def goes_to(self, name: str):
        self.page.get_by_label("Páginas de la demo").get_by_role(
            "link", name=name, exact=True
        ).click()
        expect(self.page.get_by_role("heading", level=1, name=re.compile(name))).to_be_attached()

    def sets_assumption(self, label: str, value: str):
        self.page.get_by_label(label).fill(value)

    def roi_row(self, name: str) -> str:
        row = self.page.locator("#roi-result tr", has_text=name)
        expect(row).to_be_visible()
        return row.inner_text()
