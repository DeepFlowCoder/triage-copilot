"""Screen text of the demo, in Spanish: the people it is shown to read Spanish."""

from __future__ import annotations

HEADER = """# Triage Copilot
Clasifica quejas públicas de la CFPB sobre transferencias de dinero con una cascada
(modelo local primero, un LLM pequeño si la confianza es baja) y redacta una respuesta
que cita casos pasados, el Reglamento E y una política sintética de soporte."""

# Only the served demo has the page; the static copy builds its intro from HEADER alone.
BANDEJA_LINK = """[Bandeja de quejas](/bandeja): el equipo de soporte de una empresa gestiona
las quejas con el modelo y lo corrige."""

PROBAR_INTRO = """Elige una de las quejas reales precalculadas o pega la tuya.
El modo precalculado no llama a ningún modelo externo. El modo en vivo usa una clave gratuita
de Gemini: hasta 10 solicitudes al día por visitante y 35 al día en total; al llegar al
límite verás solo el resultado del modelo local."""

GEMINI_TERMS_URL = "https://ai.google.dev/gemini-api/terms"
# What the Gemini API terms say of a free key (section "Unpaid Services", read on 24 December
# 2026): Google uses what it receives to improve its products, people may read it, and the terms
# ask that no personal data be sent. Probar and the Bandeja both show it.
_LIVE_DATA_USE = (
    "En modo en vivo el texto enmascarado va a Google Gemini con una clave gratuita. Google "
    "puede leerlo, también con personas que lo revisan, y usarlo para mejorar sus productos; "
    "{terms} piden no enviarle datos personales."
)
LIVE_DATA_USE = _LIVE_DATA_USE.format(terms="sus términos")

PII_NOTICE = (
    "**Evita pegar datos personales.** Antes de usar cualquier modelo, la página sustituye "
    "nombres, direcciones, números de cuenta o tarjeta, correos, teléfonos y SSN por marcas "
    "como `[PERSON]` y te muestra el texto enmascarado. El enmascarado no es perfecto. "
    + _LIVE_DATA_USE.format(terms=f"[sus términos]({GEMINI_TERMS_URL})")
    + " Las trazas de uso se guardan."
)

# The Bandeja draws this as plain text and links GEMINI_TERMS_URL after it.
BANDEJA_PII_NOTICE = (
    "No pegues datos personales. Antes de usar cualquier modelo se enmascaran nombres, "
    "direcciones, cuentas, tarjetas, correos, teléfonos y SSN, pero el enmascarado no es "
    "perfecto. " + LIVE_DATA_USE
)

PII_REFUSED = (
    "El texto parece contener datos personales que no pude enmascarar por completo (número de "
    "tarjeta, correo, teléfono o SSN). No lo envié a ningún modelo; quítalos y vuelve a intentar."
)

ENTITY_NAMES = {  # singular, plural
    "CARD": ("tarjeta", "tarjetas"),
    "EMAIL": ("correo", "correos"),
    "PHONE": ("teléfono", "teléfonos"),
    "SSN": ("SSN", "SSN"),
    "PERSON": ("nombre", "nombres"),
    "ADDRESS": ("dirección", "direcciones"),
    "ACCOUNT": ("número de cuenta", "números de cuenta"),
}


def mask_summary(masked) -> str:
    """What was masked, in plain text; empty when nothing was found."""
    if not masked.counts:
        return ""
    found = ", ".join(f"{n} {ENTITY_NAMES[e][n > 1]}" for e, n in sorted(masked.counts.items()))
    return f"Enmascaré {found}."


def mask_notice(masked) -> str:
    """The Markdown notice of the Gradio demo: what was masked and the text the models saw."""
    if not masked.counts:
        return ""
    return (
        f"**{mask_summary(masked)}** Los modelos solo vieron este texto:\n\n"
        f"> {' '.join(masked.text.split())}\n\n"
    )


EVALS_INTRO = """Resultados reproducibles desde la caché de respuestas del repositorio. Exactitud
y F1 con intervalos de confianza al 95 %, costo por 1,000 quejas y latencia."""

ROI_INTRO = """Supuestos editables: los valores iniciales son ilustrativos, no datos de una empresa.
El costo del LLM por defecto es el de la tabla de evals."""


def cascade_line(label: str | None, confidence: float, source: str) -> str:
    who = "modelo local" if source == "local" else "LLM de respaldo"
    shown = label if label is not None else "(respuesta no válida)"
    return f"Cascada: **{shown}** · confianza {confidence:.0%} · respondió el {who}."


def meter_line(result) -> str:
    return (
        f"{result.calls} llamadas al modelo · {result.input_tokens:,} tokens de entrada · "
        f"{result.output_tokens:,} de salida · US${result.cost_usd:.5f} · "
        f"{result.latency_s:.1f} s en modelos."
    )


def roi_text(r) -> str:
    return (
        f"| | US$ al mes |\n|---|---:|\n| Triage manual | {r.manual_cost_usd:,.0f} |\n"
        f"| Con la cascada (revisión humana y LLM) | {r.automated_cost_usd:,.0f} |\n"
        f"| de ellos, LLM | {r.llm_cost_usd:,.2f} |\n"
        f"| **Ahorro** | **{r.monthly_savings_usd:,.0f}** ({r.savings_pct:.0f} %) |\n\n"
        f"Horas de trabajo liberadas al mes: **{r.hours_saved:,.0f}**."
    )
