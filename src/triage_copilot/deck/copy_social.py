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
            link="A verifier lifted faithful drafts for all {ba_count} drafting models",
            slides=[
                (
                    "A verifier lifted faithful drafts for all {ba_count} drafting models",
                    "Faithful drafts out of {ba_n} complaints, after verify and repair, with the same judges as before.",
                    "stat",
                ),
                (
                    "Before and after, by drafting model",
                    "Grey is agent_v1, red is agent_v2. Each row keeps its judge from another provider, so the rows differ only in the prompt and the verifier.",
                    "faith",
                ),
                (
                    "What changed",
                    "The verifier reads each claim against what it cites, repairs it once or drops it. It dropped {ba_dropped} claims in all, and a draft that says less is easier to support. It costs up to {ba_cost_ratio} times as much per draft.",
                    None,
                ),
                (
                    "What it does not settle",
                    "The judges still disagree: on the same {cross_n} {cross_name} drafts, {cross_j1} marks {cross_j1_k} faithful and {cross_j2} {cross_j2_k}. The rates stay provisional until a person rates a sample of drafts.",
                    None,
                ),
            ],
            post="A drafting agent that cites its sources still wrote claims its sources did not support. I added a verifier that reads each claim against what it cites, repairs it once or drops it, and judged the same {ba_n} complaints again with the same judges. Faithful drafts rose from {ba1_before} to {ba1_after} for {ba1_name} (judged by {ba1_judge}), from {ba2_before} to {ba2_after} for {ba2_name} (judged by {ba2_judge}) and from {ba3_before} to {ba3_after} for {ba3_name} (judged by {ba3_judge}). It costs up to {ba_cost_ratio} times as much per draft. The judges still disagree, {cross_j1_k} against {cross_j2_k} on the same {cross_name} drafts, so the rates stay provisional until a person rates a sample.",
        ),
        "es": dict(
            link="Un verificador subió los borradores fieles de los {ba_count} modelos redactores",
            slides=[
                (
                    "Un verificador subió los borradores fieles de los {ba_count} modelos redactores",
                    "Borradores fieles de {ba_n} quejas, después de verificar y reparar, con los mismos jueces de antes.",
                    "stat",
                ),
                (
                    "Antes y después, por modelo redactor",
                    "Gris es agent_v1, rojo es agent_v2. Cada fila conserva su juez de otro proveedor, así que solo cambian el prompt y el verificador.",
                    "faith",
                ),
                (
                    "Qué cambió",
                    "El verificador lee cada afirmación contra lo que cita, la repara una vez o la quita. Quitó {ba_dropped} afirmaciones en total, y un borrador que dice menos es más fácil de sostener. Cuesta hasta {ba_cost_ratio} veces más por borrador.",
                    None,
                ),
                (
                    "Lo que no resuelve",
                    "Los jueces aún no coinciden: en los mismos {cross_n} borradores de {cross_name}, {cross_j1} marca {cross_j1_k} fieles y {cross_j2}, {cross_j2_k}. Las tasas son provisionales hasta que una persona califique una muestra.",
                    None,
                ),
            ],
            post="Un agente que redacta con citas aún escribía afirmaciones que sus fuentes no sostenían. Agregué un verificador que lee cada afirmación contra lo que cita, la repara una vez o la quita, y volví a juzgar las mismas {ba_n} quejas con los mismos jueces. Los borradores fieles subieron de {ba1_before} a {ba1_after} con {ba1_name} (juzgado por {ba1_judge}), de {ba2_before} a {ba2_after} con {ba2_name} (juzgado por {ba2_judge}) y de {ba3_before} a {ba3_after} con {ba3_name} (juzgado por {ba3_judge}). Cuesta hasta {ba_cost_ratio} veces más por borrador. Los jueces aún no coinciden, {cross_j1_k} contra {cross_j2_k} en los mismos borradores de {cross_name}, así que las tasas son provisionales hasta que una persona califique una muestra.",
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
                    "On the half of a public set of fake personal data that I never read while writing the rules, the masking found {pii_real_recall} % of the annotated values, with {pii_real_precision} % precision. About {pii_shape_points} points come from shapes common in that set (European addresses and IDs, card numbers failing Luhn), and it has no CURP, RFC or CLABE to test. Names are the weak spot. My own synthetic sentences score {pii_smoke_recall} %, which only shows the rules work on what they were written for. Masking reduces risk; it does not anonymize.",
                    None,
                ),
            ],
            post="Complaints carry card numbers, emails, phone numbers and names. My demo used to refuse any text that looked like personal data, which was safe but left that complaint untriaged. Now it masks cards, emails, phones, SSNs, names, addresses and account numbers before any model reads the text, and refuses only if the old check still finds personal data after masking. I first measured it on sentences built from the same shapes the rules look for, and it scored {pii_smoke_recall} % recall, which says little. I wrote the rules from one half of a public set of fake personal data in English and Spanish and measured the other half once, without reading it: recall is {pii_real_recall} % and precision {pii_real_precision} %. About {pii_shape_points} of those points come from shapes common in that set (European addresses and IDs, card numbers failing Luhn), and it has no CURP, RFC or CLABE to test; names are the weak spot. This reduces risk, it does not anonymize. The method and the per-type tables are in the repository.",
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
                    "En la mitad de un conjunto público de datos personales falsos que no leí al escribir las reglas, el enmascarado encontró {pii_real_recall} % de los valores anotados, con {pii_real_precision} % de precisión. Unos {pii_shape_points} puntos vienen de formas comunes en ese conjunto (direcciones e identificaciones europeas, tarjetas que fallan Luhn) y no tiene CURP, RFC ni CLABE con qué probar. Los nombres son lo más débil. Mis frases sintéticas dan {pii_smoke_recall} %, lo que solo muestra que las reglas funcionan con lo que se escribió para ellas. Reduce el riesgo; no anonimiza.",
                    None,
                ),
            ],
            post="Las quejas traen números de tarjeta, correos, teléfonos y nombres. Mi demo rechazaba cualquier texto con datos personales: era seguro, pero esa queja no se clasificaba. Ahora tapa tarjetas, correos, teléfonos, SSN, nombres, direcciones y cuentas antes de que un modelo lea el texto, y rechaza solo si el chequeo aún encuentra un dato personal después de taparlo. Primero lo medí con frases armadas con las mismas formas que buscan las reglas y dio {pii_smoke_recall} % de recall, que dice poco. Escribí las reglas con una mitad de un conjunto público de datos personales falsos en inglés y español y medí la otra mitad una sola vez, sin leerla: el recall es {pii_real_recall} % y la precisión {pii_real_precision} %. Unos {pii_shape_points} puntos vienen de formas comunes en ese conjunto (direcciones e identificaciones europeas, tarjetas que fallan Luhn) y no tiene CURP, RFC ni CLABE con qué probar; los nombres son lo más débil. Reduce el riesgo, no anonimiza. El método y las tablas por tipo están en el repositorio.",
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
    "judge": [
        ("{ba1_after}", "{ba1_name}, from {ba1_before}"),
        ("{ba2_after}", "{ba2_name}, from {ba2_before}"),
        ("{ba3_after}", "{ba3_name}, from {ba3_before}"),
    ],
    "roi": [("US${roi_saved}", "saved a month, base scenario")],
}
STAT_ES = {
    "local": [("{local_acc}%", "modelo local"), ("{best_llm_acc}%", "mejor modelo de lenguaje")],
    "noise": [("{flagged}", "de {gold_n} en duda")],
    "judge": [
        ("{ba1_after}", "{ba1_name}, antes {ba1_before}"),
        ("{ba2_after}", "{ba2_name}, antes {ba2_before}"),
        ("{ba3_after}", "{ba3_name}, antes {ba3_before}"),
    ],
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
                "Compared {n_llms} language models with a small local model, built a cascade that asks a language model only when the local one is unsure, wrote a drafting agent whose every claim cites a source and is checked by a judge from another provider, then added a verifier that repairs or drops each claim its source does not support, and shipped a public demo with hard usage limits and a US${spend_cap} spend cap.",
            ),
            (
                "What I found",
                "The local model scored {local_acc}% and the best language model {best_llm_acc}%, with overlapping intervals. The cascade rule chosen on validation sends nothing to a language model. {flagged} of {gold_n} gold labels are in doubt. With the verifier and the same judges, faithful drafts out of {ba_n} rose from {ba1_before} to {ba1_after} for {ba1_name}, from {ba2_before} to {ba2_after} for {ba2_name} and from {ba3_before} to {ba3_after} for {ba3_name}, at up to {ba_cost_ratio} times the cost per draft. Everything cost US${spend_total}.",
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
                "Comparé {n_llms} modelos de lenguaje con un modelo local pequeño, construí una cascada que consulta un modelo de lenguaje solo cuando el local duda, escribí un agente redactor donde cada afirmación cita una fuente y la revisa un juez de otro proveedor, luego agregué un verificador que repara o quita cada afirmación que su fuente no sostiene, y publiqué una demo con límites de uso fijos y un tope de gasto de US${spend_cap}.",
            ),
            (
                "Qué encontré",
                "El modelo local obtuvo {local_acc}% y el mejor modelo de lenguaje {best_llm_acc}%, con intervalos que se traslapan. La regla de cascada elegida en validación no manda nada a un modelo de lenguaje. {flagged} de {gold_n} etiquetas de oro están en duda. Con el verificador y los mismos jueces, los borradores fieles de {ba_n} quejas subieron de {ba1_before} a {ba1_after} con {ba1_name}, de {ba2_before} a {ba2_after} con {ba2_name} y de {ba3_before} a {ba3_after} con {ba3_name}, a hasta {ba_cost_ratio} veces el costo por borrador. Todo costó US${spend_total}.",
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
