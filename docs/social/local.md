# Theme: local

## English draft

I compared 4 language models with a small local model on 2,000 public complaints about money transfers. The local model scored 51.0%; the best language model 47.5%. The intervals overlap a little, so I will not claim a win, but I will claim the local model is free. The cascade rule I chose on validation sends nothing to a language model, although middle thresholds scored 46.5% on validation against 43.6% for the chosen one. Method and numbers are in the repository.

Images: `social/en/local/light/1.png` to `4.png` (carousel, 1080x1350), `link.png` (1200x627); dark variants beside them.

Carousel text:

1. **A free local model scored above 4 language models** 51.0% against 47.5% for the best one, on 2,000 public complaints.
2. **Same complaints, same prompt** Accuracy with 95% intervals. The local models cost nothing per call.
3. **What it means** The intervals overlap, so no language model is clearly better. The best one costs US$0.2323 per 1,000 complaints; the local one US$0.
4. **How to read it** The cascade threshold was chosen on validation, never on test. Here the chosen rule sends nothing to a language model, yet middle thresholds scored higher on validation (46.5% against 43.6%), so another rule could use them.

## Borrador en español

Comparé 4 modelos de lenguaje con un modelo local pequeño en 2,000 quejas públicas sobre envíos de dinero. El local obtuvo 51.0%; el mejor modelo de lenguaje, 47.5%. Los intervalos se traslapan un poco, así que no digo que ganó, pero sí que es gratis. La regla de cascada que elegí en validación no manda nada a un modelo de lenguaje, aunque los umbrales intermedios obtuvieron 46.5% en validación contra 43.6% de la elegida. El método y los números están en el repositorio.

Imágenes: `social/es/local/light/1.png` a `4.png` (carrusel, 1080x1350), `link.png` (1200x627); variantes oscuras al lado.

Carousel text:

1. **Un modelo local gratuito obtuvo más que 4 modelos de lenguaje** 51.0% contra 47.5% del mejor, con 2,000 quejas públicas.
2. **Mismas quejas, mismo prompt** Exactitud con intervalos de 95%. Los modelos locales no cuestan nada por llamada.
3. **Qué significa** Los intervalos se traslapan, así que ningún modelo de lenguaje es claramente mejor. El mejor cuesta US$0.2323 por 1,000 quejas; el local, US$0.
4. **Cómo leerlo** El umbral de la cascada se eligió en validación, nunca en prueba. Aquí la regla elegida no manda nada a un modelo de lenguaje, pero los umbrales intermedios obtuvieron más en validación (46.5% contra 43.6%), así que otra regla podría aprovecharlos.
