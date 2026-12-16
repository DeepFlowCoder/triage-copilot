"""Screen text of the demo, in Spanish: the people it is shown to read Spanish."""

from __future__ import annotations

HEADER = """# Triage Copilot
Clasifica quejas públicas de la CFPB sobre transferencias de dinero con una cascada
(modelo local primero, un LLM pequeño si la confianza es baja) y redacta una respuesta
que cita casos pasados, el Reglamento E y una política sintética de soporte."""

PROBAR_INTRO = """Elige una de las quejas reales precalculadas o pega la tuya.
El modo precalculado no llama a ningún modelo externo. El modo en vivo usa una clave gratuita
de Gemini: hasta 10 solicitudes al día por visitante y 200 al día en total; al llegar al
límite verás solo el resultado del modelo local."""

PII_NOTICE = (
    "**No pegues datos personales** (nombres, números de cuenta o tarjeta, correos, teléfonos). "
    "Lo que pegues en modo en vivo se envía a Google Gemini y las trazas de uso se guardan."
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
