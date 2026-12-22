# Theme: judge

## English draft

A drafting agent that cites its sources still wrote claims its sources did not support. I added a verifier that reads each claim against what it cites, repairs it once or drops it, and judged the same 100 complaints again with the same judges. Faithful drafts rose from 8 to 59 for claude-haiku-5-5 (judged by gpt-6-2-sol), from 14 to 79 for gemini-3.1-flash-lite (judged by gpt-6-2-sol) and from 83 to 97 for gpt-6-luna (judged by claude-sonnet-5-5). It costs up to 1.8 times as much per draft. The judges still disagree, 79 against 92 on the same gemini-3.1-flash-lite drafts, so the rates stay provisional until a person rates a sample.

Images: `social/en/judge/light/1.png` to `4.png` (carousel, 1080x1350), `link.png` (1200x627); dark variants beside them.

Carousel text:

1. **A verifier lifted faithful drafts for all 3 drafting models** Faithful drafts out of 100 complaints, after verify and repair, with the same judges as before.
2. **Before and after, by drafting model** Grey is agent_v1, red is agent_v2. Each row keeps its judge from another provider, so the rows differ only in the prompt and the verifier.
3. **What changed** The verifier reads each claim against what it cites, repairs it once or drops it. It dropped 66 claims in all, and a draft that says less is easier to support. It costs up to 1.8 times as much per draft.
4. **What it does not settle** The judges still disagree: on the same 100 gemini-3.1-flash-lite drafts, gpt-6-2-sol marks 79 faithful and claude-sonnet-5-5 92. The rates stay provisional until a person rates a sample of drafts.

## Borrador en español

Un agente que redacta con citas aún escribía afirmaciones que sus fuentes no sostenían. Agregué un verificador que lee cada afirmación contra lo que cita, la repara una vez o la quita, y volví a juzgar las mismas 100 quejas con los mismos jueces. Los borradores fieles subieron de 8 a 59 con claude-haiku-5-5 (juzgado por gpt-6-2-sol), de 14 a 79 con gemini-3.1-flash-lite (juzgado por gpt-6-2-sol) y de 83 a 97 con gpt-6-luna (juzgado por claude-sonnet-5-5). Cuesta hasta 1.8 veces más por borrador. Los jueces aún no coinciden, 79 contra 92 en los mismos borradores de gemini-3.1-flash-lite, así que las tasas son provisionales hasta que una persona califique una muestra.

Imágenes: `social/es/judge/light/1.png` a `4.png` (carrusel, 1080x1350), `link.png` (1200x627); variantes oscuras al lado.

Carousel text:

1. **Un verificador subió los borradores fieles de los 3 modelos redactores** Borradores fieles de 100 quejas, después de verificar y reparar, con los mismos jueces de antes.
2. **Antes y después, por modelo redactor** Gris es agent_v1, rojo es agent_v2. Cada fila conserva su juez de otro proveedor, así que solo cambian el prompt y el verificador.
3. **Qué cambió** El verificador lee cada afirmación contra lo que cita, la repara una vez o la quita. Quitó 66 afirmaciones en total, y un borrador que dice menos es más fácil de sostener. Cuesta hasta 1.8 veces más por borrador.
4. **Lo que no resuelve** Los jueces aún no coinciden: en los mismos 100 borradores de gemini-3.1-flash-lite, gpt-6-2-sol marca 79 fieles y claude-sonnet-5-5, 92. Las tasas son provisionales hasta que una persona califique una muestra.
