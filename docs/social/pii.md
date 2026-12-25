# Theme: pii

## English draft

Complaints carry card numbers, emails, phone numbers and names. My demo used to refuse any text that looked like personal data, which was safe but left that complaint untriaged. Now it masks cards, emails, phones, SSNs, names, addresses and account numbers before any model reads the text, and refuses only if the old check still finds personal data after masking. I first measured it on sentences built from the same shapes the rules look for, and it scored 100.0 % recall, which says little. I wrote the rules from one half of a public set of fake personal data in English and Spanish and measured the other half once, without reading it: recall is 83.9 % and precision 70.8 %. About 11 of those points come from shapes common in that set (European addresses and IDs, card numbers failing Luhn), and it has no CURP, RFC or CLABE to test; names are the weak spot. This reduces risk, it does not anonymize. The method and the per-type tables are in the repository.

Images: `social/en/pii/light/1.png` to `4.png` (carousel, 1080x1350), `link.png` (1200x627); dark variants beside them.

Carousel text:

1. **Refuse personal data, or mask it?** Complaints often carry card numbers, emails, phones and SSNs.
2. **Today: mask** The public demo replaces card numbers, emails, phones, SSNs, names, addresses and account numbers with placeholders before any model sees the text. The complaint still gets triage, and the page shows what was masked.
3. **If anything is left: refuse** The old pattern check runs again on the masked text. If it still finds personal data, the demo refuses, so masking is never weaker than refusing.
4. **What it does not do** On the half of a public set of fake personal data that I never read while writing the rules, the masking found 83.9 % of the annotated values, with 70.8 % precision. About 11 points come from shapes common in that set (European addresses and IDs, card numbers failing Luhn), and it has no CURP, RFC or CLABE to test. Names are the weak spot. My own synthetic sentences score 100.0 %, which only shows the rules work on what they were written for. Masking reduces risk; it does not anonymize.

## Borrador en español

Las quejas traen números de tarjeta, correos, teléfonos y nombres. Mi demo rechazaba cualquier texto con datos personales: era seguro, pero esa queja no se clasificaba. Ahora tapa tarjetas, correos, teléfonos, SSN, nombres, direcciones y cuentas antes de que un modelo lea el texto, y rechaza solo si el chequeo aún encuentra un dato personal después de taparlo. Primero lo medí con frases armadas con las mismas formas que buscan las reglas y dio 100.0 % de recall, que dice poco. Escribí las reglas con una mitad de un conjunto público de datos personales falsos en inglés y español y medí la otra mitad una sola vez, sin leerla: el recall es 83.9 % y la precisión 70.8 %. Unos 11 puntos vienen de formas comunes en ese conjunto (direcciones e identificaciones europeas, tarjetas que fallan Luhn) y no tiene CURP, RFC ni CLABE con qué probar; los nombres son lo más débil. Reduce el riesgo, no anonimiza. El método y las tablas por tipo están en el repositorio.

Imágenes: `social/es/pii/light/1.png` a `4.png` (carrusel, 1080x1350), `link.png` (1200x627); variantes oscuras al lado.

Carousel text:

1. **¿Rechazar los datos personales o taparlos?** Las quejas suelen traer números de tarjeta, correos, teléfonos y SSN.
2. **Hoy: tapar** La demo pública cambia tarjetas, correos, teléfonos, SSN, nombres, direcciones y cuentas por marcas antes de que un modelo vea el texto. La queja se clasifica igual, y la página muestra qué tapó.
3. **Si queda algo: rechazar** El chequeo de patrones vuelve a correr sobre el texto tapado. Si aún encuentra un dato personal, la demo rechaza el texto, así que tapar nunca es más débil que rechazar.
4. **Lo que no resuelve** En la mitad de un conjunto público de datos personales falsos que no leí al escribir las reglas, el enmascarado encontró 83.9 % de los valores anotados, con 70.8 % de precisión. Unos 11 puntos vienen de formas comunes en ese conjunto (direcciones e identificaciones europeas, tarjetas que fallan Luhn) y no tiene CURP, RFC ni CLABE con qué probar. Los nombres son lo más débil. Mis frases sintéticas dan 100.0 %, lo que solo muestra que las reglas funcionan con lo que se escribió para ellas. Reduce el riesgo; no anonimiza.
