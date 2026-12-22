"""Social carousels, link images, post drafts and the one-page case study, in two languages.

Placeholders are filled from `Facts.t`. Nothing here names an employer or a person, and the
post drafts are text for the author to publish; the build publishes nothing.
"""

from __future__ import annotations

# Carousel slides: (title, body, figure). The first slide of each theme is the cover.
SOCIAL = {
    "local": {
        "en": dict(
            link="A free local model scored above {n_llms} language models",
            slides=[
                (
                    "A free local model scored above {n_llms} language models",
                    "{local_acc}% against {best_llm_acc}% for the best one, on {n_bank} public complaints.",
                    "stat",
                ),
                (
                    "Same complaints, one row per model and prompt",
                    "Accuracy with {ci_level}% intervals. The local models cost nothing per call.",
                    "eval",
                ),
                (
                    "What it means",
                    "The intervals overlap, so no language model is clearly better. The best one costs US${best_llm_cost} per {per_k} complaints; the local one US${local_cost}.",
                    None,
                ),
                (
                    "How to read it",
                    "The cascade threshold was chosen on validation, never on test. Here the chosen rule sends nothing to a language model, yet middle thresholds scored higher on validation ({sweep_best}% against {sweep_chosen_acc}%), so I also tried an accuracy-first rule: it scored {af_val_acc}% on validation and {af_test_acc}% on test, below the local model.",
                    None,
                ),
            ],
            post="I compared {n_llms} language models with a small local model on {n_bank} public complaints about money transfers. The local model scored {local_acc}%; the best language model {best_llm_acc}%. The intervals overlap a little, so I will not claim a win, but I will claim the local model is free. The cascade rule I chose on validation sends nothing to a language model, although middle thresholds scored {sweep_best}% on validation against {sweep_chosen_acc}% for the chosen one; a rule that did use the language model scored {af_val_acc}% on validation and {af_test_acc}% on test, so it lost. Method and numbers are in the repository.",
        ),
        "es": dict(
            link="Un modelo local gratuito obtuvo más que {n_llms} modelos de lenguaje",
            slides=[
                (
                    "Un modelo local gratuito obtuvo más que {n_llms} modelos de lenguaje",
                    "{local_acc}% contra {best_llm_acc}% del mejor, con {n_bank} quejas públicas.",
                    "stat",
                ),
                (
                    "Mismas quejas, una fila por modelo y prompt",
                    "Exactitud con intervalos de {ci_level}%. Los modelos locales no cuestan nada por llamada.",
                    "eval",
                ),
                (
                    "Qué significa",
                    "Los intervalos se traslapan, así que ningún modelo de lenguaje es claramente mejor. El mejor cuesta US${best_llm_cost} por {per_k} quejas; el local, US${local_cost}.",
                    None,
                ),
                (
                    "Cómo leerlo",
                    "El umbral de la cascada se eligió en validación, nunca en prueba. Aquí la regla elegida no manda nada a un modelo de lenguaje, pero los umbrales intermedios obtuvieron más en validación ({sweep_best}% contra {sweep_chosen_acc}%), así que también probé una regla de máxima exactitud: obtuvo {af_val_acc}% en validación y {af_test_acc}% en prueba, menos que el modelo local.",
                    None,
                ),
            ],
            post="Comparé {n_llms} modelos de lenguaje con un modelo local pequeño en {n_bank} quejas públicas sobre envíos de dinero. El local obtuvo {local_acc}%; el mejor modelo de lenguaje, {best_llm_acc}%. Los intervalos se traslapan un poco, así que no digo que ganó, pero sí que es gratis. La regla de cascada que elegí en validación no manda nada a un modelo de lenguaje, aunque los umbrales intermedios obtuvieron {sweep_best}% en validación contra {sweep_chosen_acc}% de la elegida; una regla que sí usó el modelo de lenguaje obtuvo {af_val_acc}% en validación y {af_test_acc}% en prueba, así que perdió. El método y los números están en el repositorio.",
        ),
    },
    "noise": {
        "en": dict(
            link="{flagged} of {gold_n} gold labels are in doubt",
            slides=[
                (
                    "{flagged} of {gold_n} gold labels are in doubt",
                    "Where three strong models agree against the consumer's label, who is right?",
                    "stat",
                ),
                (
                    "Who disagrees with whom",
                    "The consumer picked a label from a menu. A strong-model majority disagrees with it or has no majority.",
                    "noise",
                ),
                (
                    "What it means",
                    "Accuracy cannot exceed label quality. Much of the gap to 100% may be noise in the labels, not weakness in the models.",
                    None,
                ),
                (
                    "How to review",
                    "Keep when the label describes the main problem, relabel when it does not, drop when the text allows no single label. A person writes the gold, never a model.",
                    None,
                ),
            ],
            post="Before tuning anything I asked how good my labels were. For {flagged} of {gold_n} gold candidates, the majority of three strong models disagrees with the label the consumer picked ({disagree}) or cannot agree ({no_majority}). Accuracy cannot beat label quality, so the review of those {flagged} comes before any more modelling. A person does it, never a model, because the models are what the gold set measures.",
        ),
        "es": dict(
            link="{flagged} de {gold_n} etiquetas de oro están en duda",
            slides=[
                (
                    "{flagged} de {gold_n} etiquetas de oro están en duda",
                    "Si tres modelos fuertes coinciden contra la etiqueta del consumidor, ¿quién tiene razón?",
                    "stat",
                ),
                (
                    "Quién no coincide con quién",
                    "El consumidor eligió una etiqueta de un menú. La mayoría de los modelos fuertes no coincide o no hay mayoría.",
                    "noise",
                ),
                (
                    "Qué significa",
                    "La exactitud no puede superar la calidad de las etiquetas. Buena parte de la distancia a 100% puede ser ruido en las etiquetas, no debilidad de los modelos.",
                    None,
                ),
                (
                    "Cómo revisar",
                    "Mantener si la etiqueta describe el problema principal, cambiarla si no, descartar si el texto no permite una sola. Una persona escribe el oro, nunca un modelo.",
                    None,
                ),
            ],
            post="Antes de ajustar nada pregunté qué tan buenas eran mis etiquetas. En {flagged} de {gold_n} candidatos a oro, la mayoría de tres modelos fuertes no coincide con la etiqueta del consumidor ({disagree}) o no logra una mayoría ({no_majority}). La exactitud no supera la calidad de las etiquetas, así que la revisión de esos {flagged} va antes de modelar más. La hace una persona, nunca un modelo, porque los modelos son lo que el conjunto oro mide.",
        ),
    },
    "judge": {
        "en": dict(
            link="Faithful drafts: {faith_hi}% to {faith_lo}%, depending on drafter and judge",
            slides=[
                (
                    "Same job, {faith_hi}% against {faith_lo}% faithful",
                    "{faith_hi_name} under {faith_hi_judge}; {faith_lo_name} under {faith_lo_judge}.",
                    "stat",
                ),
                (
                    "Faithful drafts by drafting model",
                    "Every draft cites its sources. A judge from another provider checks each claim.",
                    "faith",
                ),
                (
                    "What it means",
                    "Whether a draft counts as faithful depends on who drafts it and who judges it. The two judges disagree about how strict to be.",
                    None,
                ),
                (
                    "What I do about it",
                    "Draft and judge come from different providers, and the rates stay provisional until a person rates a sample of drafts.",
                    None,
                ),
            ],
            post="A drafting agent that cites its sources still needs a checker. I used a judge from a different provider than the drafter, and the verdicts swung from {faith_lo}% faithful ({faith_lo_name}, judged by {faith_lo_judge}) to {faith_hi}% ({faith_hi_name}, judged by {faith_hi_judge}). That spread is the finding: the rates stay provisional until a person rates a sample.",
        ),
        "es": dict(
            link="Borradores fieles: de {faith_hi}% a {faith_lo}%, según redactor y juez",
            slides=[
                (
                    "Mismo trabajo, {faith_hi}% contra {faith_lo}% fiel",
                    "{faith_hi_name} con {faith_hi_judge}; {faith_lo_name} con {faith_lo_judge}.",
                    "stat",
                ),
                (
                    "Borradores fieles por modelo redactor",
                    "Cada borrador cita sus fuentes. Un juez de otro proveedor revisa cada afirmación.",
                    "faith",
                ),
                (
                    "Qué significa",
                    "Que un borrador sea fiel depende de quién lo redacta y de quién lo juzga. Los dos jueces no coinciden en qué tan estrictos ser.",
                    None,
                ),
                (
                    "Qué hago al respecto",
                    "Redactor y juez son de proveedores distintos, y las tasas siguen siendo provisionales hasta que una persona califique una muestra.",
                    None,
                ),
            ],
            post="Un agente que redacta con citas aún necesita quien lo revise. Usé un juez de un proveedor distinto al del redactor y los veredictos fueron de {faith_lo}% fiel ({faith_lo_name}, juzgado por {faith_lo_judge}) a {faith_hi}% ({faith_hi_name}, juzgado por {faith_hi_judge}). Esa diferencia es el hallazgo: las tasas son provisionales hasta que una persona califique una muestra.",
        ),
    },
    "pii": {
        "en": dict(
            link="Mask personal data before triage, not refuse it",
            slides=[
                (
                    "Refuse personal data, or mask it?",
                    "Complaints often carry card numbers, emails, phones and SSNs.",
                    None,
                ),
                (
                    "Today: mask",
                    "The public demo replaces card numbers, emails, phones, SSNs, names, addresses and account numbers with placeholders before any model sees the text. The complaint still gets triage, and the page shows what was masked.",
                    None,
                ),
                (
                    "If anything is left: refuse",
                    "The old pattern check runs again on the masked text. If it still finds personal data, the demo refuses, so masking is never weaker than refusing.",
                    None,
                ),
                (
                    "What it does not do",
                    "On synthetic data, cards, emails, phones, SSNs, addresses and accounts were masked in full. Names were the weak spot, and a lone first name can pass. Masking reduces risk; it does not anonymize.",
                    None,
                ),
            ],
            post="Complaints carry card numbers, emails, phone numbers and names. My demo used to refuse any text that looked like personal data, which was safe but left that complaint untriaged. Now it masks cards, emails, phones, SSNs, names, addresses and account numbers before any model reads the text, and refuses only if the old check still finds personal data after masking. On synthetic data, cards, emails, phones, SSNs, addresses and accounts were masked in full; names are the weak spot, and a lone first name can pass. This reduces risk, it does not anonymize. The method and the recall and precision table are in the repository.",
        ),
        "es": dict(
            link="Tapar los datos personales antes de clasificar",
            slides=[
                (
                    "¿Rechazar los datos personales o taparlos?",
                    "Las quejas suelen traer números de tarjeta, correos, teléfonos y SSN.",
                    None,
                ),
                (
                    "Hoy: tapar",
                    "La demo pública cambia tarjetas, correos, teléfonos, SSN, nombres, direcciones y cuentas por marcas antes de que un modelo vea el texto. La queja se clasifica igual, y la página muestra qué tapó.",
                    None,
                ),
                (
                    "Si queda algo: rechazar",
                    "El chequeo de patrones vuelve a correr sobre el texto tapado. Si aún encuentra un dato personal, la demo rechaza el texto, así que tapar nunca es más débil que rechazar.",
                    None,
                ),
                (
                    "Lo que no resuelve",
                    "Con datos sintéticos, se taparon completos tarjetas, correos, teléfonos, SSN, direcciones y cuentas. Los nombres son lo más débil, y un nombre suelto puede pasar. Reduce el riesgo; no anonimiza.",
                    None,
                ),
            ],
            post="Las quejas traen números de tarjeta, correos, teléfonos y nombres. Mi demo rechazaba cualquier texto con datos personales: era seguro, pero esa queja no se clasificaba. Ahora tapa tarjetas, correos, teléfonos, SSN, nombres, direcciones y cuentas antes de que un modelo lea el texto, y rechaza solo si el chequeo aún encuentra un dato personal después de taparlo. Con datos sintéticos se taparon completos tarjetas, correos, teléfonos, SSN, direcciones y cuentas; los nombres son lo más débil, y un nombre suelto puede pasar. Reduce el riesgo, no anonimiza. El método y la tabla de recall y precisión están en el repositorio.",
        ),
    },
    "roi": {
        "en": dict(
            link="US${roi_saved} a month, if the assumptions hold",
            slides=[
                (
                    "US${roi_saved} a month, if the assumptions hold",
                    "{complaints_month} complaints a month, US${hourly} an hour, {roi_manual_min} minutes by hand against {roi_review_min} to review.",
                    "stat",
                ),
                (
                    "Three scenarios",
                    "Cost by hand against with the cascade. The minutes are assumptions; public data cannot measure them.",
                    "roi",
                ),
                (
                    "A hard spend cap",
                    "All the work so far cost US${spend_total} of a US${spend_cap} cap, and the public demo has its own stops.",
                    "meter",
                ),
                (
                    "Measured and assumed",
                    "Measured: model cost, accuracy, latency. Assumed: volume, hourly cost, minutes. Every answer is still reviewed by a person.",
                    None,
                ),
            ],
            post="What would this be worth? In the base scenario, US${roi_saved} a month and {roi_hours} hours, between US${roi_low} and US${roi_high} across scenarios. Those figures rest on assumed volume and minutes, and I say so on every slide. What I measured: the model cost is US${local_cost} against US${best_llm_cost} per {per_k} complaints for the best small language model, and the whole project cost US${spend_total} of a US${spend_cap} cap.",
        ),
        "es": dict(
            link="US${roi_saved} al mes, si los supuestos se cumplen",
            slides=[
                (
                    "US${roi_saved} al mes, si los supuestos se cumplen",
                    "{complaints_month} quejas al mes, US${hourly} la hora, {roi_manual_min} minutos a mano contra {roi_review_min} para revisar.",
                    "stat",
                ),
                (
                    "Tres escenarios",
                    "Costo a mano contra con la cascada. Los minutos son supuestos; los datos públicos no los miden.",
                    "roi",
                ),
                (
                    "Un tope de gasto fijo",
                    "Todo el trabajo hasta hoy costó US${spend_total} de un tope de US${spend_cap}, y la demo pública tiene sus propios frenos.",
                    "meter",
                ),
                (
                    "Medido y supuesto",
                    "Medido: costo del modelo, exactitud, latencia. Supuesto: volumen, costo por hora, minutos. Cada respuesta sigue revisándola una persona.",
                    None,
                ),
            ],
            post="¿Cuánto valdría esto? En el escenario base, US${roi_saved} al mes y {roi_hours} horas; entre US${roi_low} y US${roi_high} según el escenario. Esas cifras dependen de un volumen y unos minutos supuestos, y lo digo en cada lámina. Lo que sí medí: el costo del modelo es US${local_cost} contra US${best_llm_cost} por {per_k} quejas del mejor modelo de lenguaje pequeño, y todo el proyecto costó US${spend_total} de un tope de US${spend_cap}.",
        ),
    },
}

STAT = {
    "local": [("{local_acc}%", "local model"), ("{best_llm_acc}%", "best language model")],
    "noise": [("{flagged}", "of {gold_n} in doubt")],
    "judge": [("{faith_hi}%", "{faith_hi_name}"), ("{faith_lo}%", "{faith_lo_name}")],
    "roi": [("US${roi_saved}", "saved a month, base scenario")],
}
STAT_ES = {
    "local": [("{local_acc}%", "modelo local"), ("{best_llm_acc}%", "mejor modelo de lenguaje")],
    "noise": [("{flagged}", "de {gold_n} en duda")],
    "judge": [("{faith_hi}%", "{faith_hi_name}"), ("{faith_lo}%", "{faith_lo_name}")],
    "roi": [("US${roi_saved}", "ahorrados al mes, escenario base")],
}

CASE = {
    "en": dict(
        kicker="Case study",
        title="Triage of money-transfer complaints: how much can software do, and how would we know?",
        stats=[
            ("{local_acc}%", "local model accuracy, {n_bank} test complaints"),
            (
                "US${local_cost}",
                "model cost per {per_k}, against US${best_llm_cost} for the best language model",
            ),
            ("{flagged} of {gold_n}", "gold labels in doubt"),
            ("US${roi_saved}", "a month saved in the base scenario, assumed"),
        ],
        sections=[
            (
                "The problem",
                "A company that moves money reads every written complaint, routes it and writes a first reply. I used {n_bank} public complaints from the CFPB, split by date ({n_train} to train, {n_val} to validate, {n_test} to test), as a stand-in for a client's inbox.",
            ),
            (
                "What I did",
                "Compared {n_llms} language models with a small local model, built a cascade that asks a language model only when the local one is unsure, wrote a drafting agent whose every claim cites a source and is checked by a judge from another provider, and shipped a public demo with hard usage limits and a US${spend_cap} spend cap.",
            ),
            (
                "What I found",
                "The local model scored {local_acc}% and the best language model {best_llm_acc}%, with overlapping intervals. The cascade rule chosen on validation sends nothing to a language model. {flagged} of {gold_n} gold labels are in doubt. Faithful drafts ranged from {faith_lo}% to {faith_hi}% depending on drafter and judge. Everything cost US${spend_total}.",
            ),
            (
                "Limits",
                "One product and one regulator's data. Labels are the consumer's pick. The Spanish set is machine translation. The judge has not been checked by a person. The ROI minutes are assumptions.",
            ),
            (
                "Next",
                "Run the person review of the gold set and of a sample of drafts, replay on a client's labelled sample and replace the assumed minutes with measured ones.",
            ),
        ],
    ),
    "es": dict(
        kicker="Caso de estudio",
        title="Clasificar quejas de envíos de dinero: cuánto puede hacer el software y cómo sabríamos",
        stats=[
            ("{local_acc}%", "exactitud del modelo local, {n_bank} quejas de prueba"),
            (
                "US${local_cost}",
                "costo del modelo por {per_k}, contra US${best_llm_cost} del mejor modelo de lenguaje",
            ),
            ("{flagged} de {gold_n}", "etiquetas de oro en duda"),
            ("US${roi_saved}", "ahorrados al mes en el escenario base, supuesto"),
        ],
        sections=[
            (
                "El problema",
                "Una empresa que mueve dinero lee cada queja escrita, la enruta y redacta una primera respuesta. Usé {n_bank} quejas públicas de la CFPB, separadas por fecha ({n_train} para entrenar, {n_val} para validar, {n_test} para probar), como sustituto de la bandeja de un cliente.",
            ),
            (
                "Qué hice",
                "Comparé {n_llms} modelos de lenguaje con un modelo local pequeño, construí una cascada que consulta un modelo de lenguaje solo cuando el local duda, escribí un agente redactor donde cada afirmación cita una fuente y la revisa un juez de otro proveedor, y publiqué una demo con límites de uso fijos y un tope de gasto de US${spend_cap}.",
            ),
            (
                "Qué encontré",
                "El modelo local obtuvo {local_acc}% y el mejor modelo de lenguaje {best_llm_acc}%, con intervalos que se traslapan. La regla de cascada elegida en validación no manda nada a un modelo de lenguaje. {flagged} de {gold_n} etiquetas de oro están en duda. Los borradores fieles variaron de {faith_lo}% a {faith_hi}% según redactor y juez. Todo costó US${spend_total}.",
            ),
            (
                "Límites",
                "Un producto y los datos de un regulador. Las etiquetas son la elección del consumidor. El conjunto en español es traducción automática. Una persona no ha revisado al juez. Los minutos del ROI son supuestos.",
            ),
            (
                "Siguiente",
                "Hacer la revisión por una persona del conjunto oro y de una muestra de borradores, repetir con una muestra etiquetada de un cliente y cambiar los minutos supuestos por medidos.",
            ),
        ],
    ),
}

UI = {
    "en": {"deck": "Deck", "case": "Case study", "social": "Social"},
    "es": {"deck": "Presentación", "case": "Caso de estudio", "social": "Redes"},
}
