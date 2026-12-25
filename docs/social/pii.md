# Theme: pii

## English draft

Complaints carry card numbers, emails, phone numbers and names. My demo used to refuse any text that looked like personal data, which was safe but left that complaint untriaged. Now it masks cards, emails, phones, SSNs, names, addresses and account numbers before any model reads the text, and refuses only if the old check still finds personal data after masking. I first measured it on sentences built from the same shapes the rules look for, and it scored 99.9 % recall, which says little. On a public set of fake personal data in English and Spanish that the rules never saw, recall is 31.0 % and precision 60.8 %; addresses, account numbers and names are the weak spots. I did not tune the rules to that set. This reduces risk, it does not anonymize. The method and the per-type tables are in the repository.

Images: `social/en/pii/light/1.png` to `4.png` (carousel, 1080x1350), `link.png` (1200x627); dark variants beside them.

Carousel text:

1. **Refuse personal data, or mask it?** Complaints often carry card numbers, emails, phones and SSNs.
2. **Today: mask** The public demo replaces card numbers, emails, phones, SSNs, names, addresses and account numbers with placeholders before any model sees the text. The complaint still gets triage, and the page shows what was masked.
3. **If anything is left: refuse** The old pattern check runs again on the masked text. If it still finds personal data, the demo refuses, so masking is never weaker than refusing.
4. **What it does not do** On a public set of fake personal data the rules never saw, the masking found 31.0 % of the annotated values, with 60.8 % precision. Addresses, account numbers and names are the weak spots. My own synthetic sentences score 99.9 %, which only shows the rules work on what they were written for. Masking reduces risk; it does not anonymize.

## Borrador en español

Las quejas traen números de tarjeta, correos, teléfonos y nombres. Mi demo rechazaba cualquier texto con datos personales: era seguro, pero esa queja no se clasificaba. Ahora tapa tarjetas, correos, teléfonos, SSN, nombres, direcciones y cuentas antes de que un modelo lea el texto, y rechaza solo si el chequeo aún encuentra un dato personal después de taparlo. Primero lo medí con frases armadas con las mismas formas que buscan las reglas y dio 99.9 % de recall, que dice poco. En un conjunto público de datos personales falsos en inglés y español que las reglas nunca vieron, el recall es 31.0 % y la precisión 60.8 %; direcciones, cuentas y nombres son lo más débil. No ajusté las reglas a ese conjunto. Reduce el riesgo, no anonimiza. El método y las tablas por tipo están en el repositorio.

Imágenes: `social/es/pii/light/1.png` a `4.png` (carrusel, 1080x1350), `link.png` (1200x627); variantes oscuras al lado.

Carousel text:

1. **¿Rechazar los datos personales o taparlos?** Las quejas suelen traer números de tarjeta, correos, teléfonos y SSN.
2. **Hoy: tapar** La demo pública cambia tarjetas, correos, teléfonos, SSN, nombres, direcciones y cuentas por marcas antes de que un modelo vea el texto. La queja se clasifica igual, y la página muestra qué tapó.
3. **Si queda algo: rechazar** El chequeo de patrones vuelve a correr sobre el texto tapado. Si aún encuentra un dato personal, la demo rechaza el texto, así que tapar nunca es más débil que rechazar.
4. **Lo que no resuelve** En un conjunto público de datos personales falsos que las reglas nunca vieron, el enmascarado encontró 31.0 % de los valores anotados, con 60.8 % de precisión. Direcciones, cuentas y nombres son lo más débil. Mis frases sintéticas dan 99.9 %, lo que solo muestra que las reglas funcionan con lo que se escribió para ellas. Reduce el riesgo; no anonimiza.
