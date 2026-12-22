"""The words of the presentation in English and Spanish. `{name}` placeholders are filled from
`Facts.t`, so no result is typed here. Spanish uses the same number format as English."""

from __future__ import annotations

LANGS = ("en", "es")

FIG = {
    "en": {
        "local": "Local TF-IDF model",
        "baseline_short": "Always one label",
        "baseline": "Always answer “{name}”",
        "chosen": "chosen on validation",
        "llm": "language model only",
        "x": "model cost, US$ per 1,000 complaints",
        "y": "validation accuracy, %",
        "hand": "by hand",
        "auto": "with the cascade",
        "spent": "spent",
        "cap": "cap",
        "kept": "kept the consumer's label",
        "disagree": "strong majority disagrees",
        "none": "no majority",
        "scenario": {"Cautious": "Cautious", "Base": "Base", "Optimistic": "Optimistic"},
        "alt_eval": "Accuracy of each route on the test bank with 95% intervals: the local model leads, the language models follow, the always-one-label baseline is last.",
        "alt_curve": "Validation accuracy against model cost as the cascade threshold moves; the chosen point costs nothing and sits at or above the language-model-only point.",
        "alt_noise": "A bar of the gold candidates split into those whose consumer label was kept, those where the three strong models' majority disagrees and those with no majority.",
        "alt_es": "Accuracy lost between the English and Spanish gold sets per model, with 95% intervals; most intervals include zero.",
        "before": "agent_v1, before",
        "after": "agent_v2, after",
        "alt_faith": "Faithful drafts per drafting model with 95% intervals, before (agent_v1, grey) and after verify and repair (agent_v2, red), each row under its own judge; every model rose and no after interval overlaps its before one.",
        "alt_roi": "Monthly triage cost by hand against with the cascade for three assumed scenarios.",
        "alt_meter": "Total spend so far against the hard cap.",
    },
    "es": {
        "local": "Modelo local TF-IDF",
        "baseline_short": "Siempre una etiqueta",
        "baseline": "Siempre responder «{name}»",
        "chosen": "elegido en validación",
        "llm": "solo modelo de lenguaje",
        "x": "costo del modelo, US$ por 1,000 quejas",
        "y": "exactitud en validación, %",
        "hand": "a mano",
        "auto": "con la cascada",
        "spent": "gastados",
        "cap": "tope",
        "kept": "se mantuvo la etiqueta del consumidor",
        "disagree": "mayoría fuerte en desacuerdo",
        "none": "sin mayoría",
        "scenario": {"Cautious": "Cauto", "Base": "Base", "Optimistic": "Optimista"},
        "alt_eval": "Exactitud de cada ruta en el banco de prueba con intervalos de 95%: el modelo local va primero, los modelos de lenguaje después y la línea base de una sola etiqueta al final.",
        "alt_curve": "Exactitud en validación contra costo del modelo al mover el umbral de la cascada; el punto elegido no cuesta nada y queda igual o por encima del de solo modelo de lenguaje.",
        "alt_noise": "Una barra de los candidatos a oro dividida entre los que conservaron la etiqueta del consumidor, aquellos donde la mayoría de tres modelos fuertes no coincide y los que no tienen mayoría.",
        "alt_es": "Exactitud perdida entre el conjunto oro en inglés y en español por modelo, con intervalos de 95%; casi todos incluyen el cero.",
        "before": "agent_v1, antes",
        "after": "agent_v2, después",
        "alt_faith": "Borradores fieles por modelo redactor con intervalos de 95%, antes (agent_v1, gris) y después de verificar y reparar (agent_v2, rojo), cada fila con su propio juez; todos subieron y ningún intervalo de después se traslapa con el de antes.",
        "alt_roi": "Costo mensual de clasificar a mano contra con la cascada en tres escenarios supuestos.",
        "alt_meter": "Gasto total hasta hoy contra el tope fijo.",
    },
}

# Each slide: id, kicker, title, body paragraphs, figure name (None for text only).
DECK = {
    "en": [
        dict(
            id="cover",
            kicker="A customer case in public data",
            fig="stat",
            title="Can a small local model triage complaints better than language models?",
            body=[
                "{n_bank} public complaints about money-transfer services, {n_llms} language models and one small local model, scored with intervals and a hard spend cap of US${spend_cap}."
            ],
        ),
        dict(
            id="problem",
            kicker="The problem",
            fig=None,
            title="Someone reads every complaint, routes it and writes a first reply",
            body=[
                "That reading is slow and repetitive, and a wrong route costs days.",
                "The case asks how much of that first step software can do, at what quality and cost, and how we would know it is safe to rely on.",
                "Public CFPB complaints stand in for a client's inbox, which cannot be published.",
            ],
        ),
        dict(
            id="questions",
            kicker="Discovery questions",
            fig=None,
            title="What I would ask a real client first",
            body=[
                "How many complaints a month, and how fast must each be routed?",
                "Who chose the categories, and how often do people disagree?",
                "What does a wrong route cost compared with a slow one?",
                "Which complaints must never reach an outside model?",
                "What does a reviewer do with a suggestion: accept, edit or ignore?",
                "The answers change the design more than the choice of model does.",
            ],
        ),
        dict(
            id="metrics",
            kicker="Metrics",
            fig=None,
            title="Every number comes with its interval and its cost",
            body=[
                "Accuracy and macro F1 over {n_labels} labels, with {ci_level}% bootstrap intervals.",
                "Cost per {per_k} complaints from token counts and dated prices.",
                "Valid JSON share, latency, the Spanish drop and faithfulness of drafts.",
                "Date splits: {n_train} to train, {n_val} to validate, {n_test} to test, after removing {near_copies} near copies of form letters.",
            ],
        ),
        dict(
            id="evals",
            kicker="The eval table",
            fig="eval",
            title="The local model scored {local_acc}%; the best language model {best_llm_acc}%",
            body=[
                "{n_llms} language models were each asked the same question about {n_bank} test complaints.",
                "The intervals overlap a little, so the honest reading is: no language model is clearly better, and the local one is free.",
            ],
        ),
        dict(
            id="cascade",
            kicker="The cascade",
            fig="curve",
            title="The cascade's chosen rule sends nothing to a language model",
            body=[
                "A cascade answers locally when it is confident and asks a language model otherwise.",
                "Choosing the threshold on validation ({sweep_n} complaints), never on test, picked {chosen_threshold}: {chosen_coverage}% answered locally, cost US${chosen_cost}.",
                "Middle thresholds scored higher on validation ({sweep_best}% against {sweep_chosen_acc}%), so I also tried an accuracy-first rule: it scored {af_val_acc}% on validation and {af_test_acc}% on test, below the local model.",
            ],
        ),
        dict(
            id="noise",
            kicker="Label noise",
            fig="noise",
            title="For {flagged} of {gold_n} gold candidates the consumer's label is in doubt",
            body=[
                "The label is what a consumer picked from a menu. Where three strong models' majority disagrees ({disagree}) or has no majority ({no_majority}), a person must decide.",
                "That review is not done, so accuracies on the gold sets are provisional and much of the gap to 100% may be label noise.",
            ],
        ),
        dict(
            id="bandeja",
            kicker="The Bandeja",
            fig=None,
            title="A company's own staff can review the {flagged} doubtful labels and correct the model",
            body=[
                "The Bandeja lists the {gold_n} gold candidates with the local model's label and the team that would take each one.",
                "A reviewer picks the final category, checks the Spanish translation, rates every cited claim of the drafts on {n_drafted} complaints before seeing the judge, and closes the complaint.",
                "One export writes the three review files the evals already read, and the quality tab recomputes accuracy and agreement with no model calls, at no cost.",
                "Corrections measure the model; they do not train it.",
            ],
        ),
        dict(
            id="spanish",
            kicker="Spanish",
            fig="spanish",
            title="Moving from English to Spanish cost between {es_drop_min} and {es_drop_max} points",
            body=[
                "The Spanish set is a machine translation of the English gold set, {gold_n} complaints each.",
                "Most intervals include zero: no clear drop, and no proof of real Spanish complaints either.",
            ],
        ),
        dict(
            id="faithful",
            kicker="Faithful drafts",
            fig="faith",
            title="A verifier lifted faithful drafts for all {ba_count} drafting models, with the same judges",
            body=[
                "Each draft cites its sources and a judge from another provider checks every claim. agent_v2 adds a verifier that reads each claim against what it cites, repairs it once or drops it.",
                "Out of {ba_n} complaints, every model's faithful drafts rose, and no after interval overlaps its before one. It costs up to {ba_cost_ratio} times as much per draft.",
                "The judges still disagree on how strict to be, and no person has checked them yet, so these rates are provisional.",
            ],
        ),
        dict(
            id="demo",
            kicker="Demo limits and spend stops",
            fig="meter",
            title="A public demo that cannot run up a bill",
            body=[
                "Live mode allows {per_visitor} requests a day per visitor and {per_day_total} in total; past a limit, the page shows only the local answer.",
                "Personal data is masked before any model sees the text, and text the pattern check still flags after masking is refused.",
                "All the work so far cost US${spend_total} of a US${spend_cap} cap, across {n_providers} providers.",
            ],
        ),
        dict(
            id="roi",
            kicker="ROI",
            fig="roi",
            title="Between US${roi_low} and US${roi_high} a month, if the assumptions hold",
            body=[
                "Measured: the model cost is US${local_cost} against US${best_llm_cost} per {per_k} for the best small language model.",
                "Assumed, because public data cannot measure them: {complaints_month} complaints a month, US${hourly} an hour and the minutes in each scenario. Every answer is still reviewed by a person.",
            ],
        ),
        dict(
            id="next",
            kicker="Decisions and what is next",
            fig=None,
            title="{n_decisions} decisions are written down; the next step is the client's own data",
            body=[
                "Each decision has a page with the context, the choice and what it gives up.",
                "Next: the person review of the gold set and of a sample of drafts, then replay on a labelled sample and replace the assumed minutes with measured ones.",
                "Nothing here is a promise. The numbers are reproducible from the repository.",
            ],
        ),
    ],
    "es": [
        dict(
            id="cover",
            kicker="Un caso de cliente con datos públicos",
            fig="stat",
            title="¿Puede un modelo local pequeño clasificar quejas mejor que los modelos de lenguaje?",
            body=[
                "{n_bank} quejas públicas sobre servicios de envío de dinero, {n_llms} modelos de lenguaje y un modelo local pequeño, medidos con intervalos y un tope de gasto fijo de US${spend_cap}."
            ],
        ),
        dict(
            id="problem",
            kicker="El problema",
            fig=None,
            title="Alguien lee cada queja, la enruta y escribe una primera respuesta",
            body=[
                "Esa lectura es lenta y repetitiva, y una ruta equivocada cuesta días.",
                "El caso pregunta cuánto de ese primer paso puede hacer el software, con qué calidad y costo, y cómo sabríamos que es seguro confiar en él.",
                "Las quejas públicas de la CFPB sustituyen la bandeja de un cliente, que no se puede publicar.",
            ],
        ),
        dict(
            id="questions",
            kicker="Preguntas de descubrimiento",
            fig=None,
            title="Lo que le preguntaría primero a un cliente real",
            body=[
                "¿Cuántas quejas al mes y qué tan rápido debe enrutarse cada una?",
                "¿Quién eligió las categorías y qué tan seguido la gente no coincide?",
                "¿Cuánto cuesta una ruta equivocada comparada con una lenta?",
                "¿Qué quejas nunca deben llegar a un modelo externo?",
                "¿Qué hace quien revisa con una sugerencia: acepta, edita o ignora?",
                "Las respuestas cambian el diseño más que la elección del modelo.",
            ],
        ),
        dict(
            id="metrics",
            kicker="Métricas",
            fig=None,
            title="Cada número viene con su intervalo y su costo",
            body=[
                "Exactitud y F1 macro sobre {n_labels} etiquetas, con intervalos bootstrap de {ci_level}%.",
                "Costo por {per_k} quejas a partir de tokens y precios con fecha.",
                "Porcentaje de JSON válido, latencia, la caída en español y la fidelidad de los borradores.",
                "Cortes por fecha: {n_train} para entrenar, {n_val} para validar y {n_test} para probar, tras quitar {near_copies} copias casi iguales de cartas modelo.",
            ],
        ),
        dict(
            id="evals",
            kicker="La tabla de evaluación",
            fig="eval",
            title="El modelo local obtuvo {local_acc}%; el mejor modelo de lenguaje, {best_llm_acc}%",
            body=[
                "A {n_llms} modelos de lenguaje se les hizo la misma pregunta sobre {n_bank} quejas de prueba.",
                "Los intervalos se traslapan un poco: ningún modelo de lenguaje es claramente mejor y el local es gratis.",
            ],
        ),
        dict(
            id="cascade",
            kicker="La cascada",
            fig="curve",
            title="La regla elegida de la cascada no manda nada a un modelo de lenguaje",
            body=[
                "Una cascada responde en local cuando tiene confianza y consulta un modelo de lenguaje si no.",
                "El umbral se eligió en validación ({sweep_n} quejas), nunca en prueba: {chosen_threshold}, con {chosen_coverage}% respondido en local y costo de US${chosen_cost}.",
                "Los umbrales intermedios obtuvieron más en validación ({sweep_best}% contra {sweep_chosen_acc}%), así que también probé una regla de máxima exactitud: obtuvo {af_val_acc}% en validación y {af_test_acc}% en prueba, menos que el modelo local.",
            ],
        ),
        dict(
            id="noise",
            kicker="Ruido en las etiquetas",
            fig="noise",
            title="En {flagged} de {gold_n} candidatos a oro la etiqueta del consumidor está en duda",
            body=[
                "La etiqueta es lo que el consumidor eligió de un menú. Donde la mayoría de tres modelos fuertes no coincide ({disagree}) o no hay mayoría ({no_majority}), una persona debe decidir.",
                "Esa revisión no está hecha, así que las exactitudes en el conjunto oro son provisionales y buena parte de la distancia a 100% puede ser ruido.",
            ],
        ),
        dict(
            id="bandeja",
            kicker="La Bandeja",
            fig=None,
            title="El equipo de una empresa puede revisar las {flagged} etiquetas dudosas y corregir al modelo",
            body=[
                "La Bandeja lista los {gold_n} candidatos a oro con la etiqueta del modelo local y el equipo que atendería cada uno.",
                "Quien revisa elige la categoría final, comprueba la traducción al español, califica cada afirmación con cita de los borradores de {n_drafted} quejas antes de ver al juez, y cierra la queja.",
                "Una exportación escribe los tres archivos de revisión que las evaluaciones ya leen, y la pestaña de calidad recalcula exactitud y acuerdo sin llamar a ningún modelo y sin costo.",
                "Las correcciones miden al modelo; no lo entrenan.",
            ],
        ),
        dict(
            id="spanish",
            kicker="Español",
            fig="spanish",
            title="Pasar de inglés a español costó entre {es_drop_min} y {es_drop_max} puntos",
            body=[
                "El conjunto en español es una traducción automática del conjunto oro en inglés, {gold_n} quejas cada uno.",
                "Casi todos los intervalos incluyen el cero: no hay caída clara, ni prueba con quejas reales en español.",
            ],
        ),
        dict(
            id="faithful",
            kicker="Borradores fieles",
            fig="faith",
            title="Un verificador subió los borradores fieles de los {ba_count} modelos redactores, con los mismos jueces",
            body=[
                "Cada borrador cita sus fuentes y un juez de otro proveedor revisa cada afirmación. agent_v2 agrega un verificador que lee cada afirmación contra lo que cita, la repara una vez o la quita.",
                "De {ba_n} quejas, los borradores fieles de cada modelo subieron y ningún intervalo de después se traslapa con el de antes. Cuesta hasta {ba_cost_ratio} veces más por borrador.",
                "Los jueces aún no coinciden en qué tan estrictos ser y ninguna persona los ha revisado, así que estas tasas son provisionales.",
            ],
        ),
        dict(
            id="demo",
            kicker="Límites de la demo y frenos de gasto",
            fig="meter",
            title="Una demo pública que no puede generar una factura",
            body=[
                "El modo en vivo permite {per_visitor} solicitudes al día por visitante y {per_day_total} en total; pasado un límite, la página muestra solo la respuesta local.",
                "Los datos personales se enmascaran antes de que cualquier modelo vea el texto, y se rechaza el que el chequeo de patrones aún marca tras enmascarar.",
                "Todo el trabajo hasta hoy costó US${spend_total} de un tope de US${spend_cap}, repartidos en {n_providers} proveedores.",
            ],
        ),
        dict(
            id="roi",
            kicker="ROI",
            fig="roi",
            title="Entre US${roi_low} y US${roi_high} al mes, si los supuestos se cumplen",
            body=[
                "Medido: el costo del modelo es US${local_cost} frente a US${best_llm_cost} por {per_k} del mejor modelo de lenguaje pequeño.",
                "Supuesto, porque los datos públicos no lo miden: {complaints_month} quejas al mes, US${hourly} la hora y los minutos de cada escenario. Cada respuesta sigue revisándola una persona.",
            ],
        ),
        dict(
            id="next",
            kicker="Decisiones y siguiente paso",
            fig=None,
            title="Hay {n_decisions} decisiones escritas; el siguiente paso son los datos del propio cliente",
            body=[
                "Cada decisión tiene una página con el contexto, la elección y lo que sacrifica.",
                "Sigue: la revisión por una persona del conjunto oro y de una muestra de borradores, luego repetir con una muestra etiquetada y cambiar los minutos supuestos por medidos.",
                "Nada de esto es una promesa. Los números se reproducen desde el repositorio.",
            ],
        ),
    ],
}
