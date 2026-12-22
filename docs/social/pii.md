# Theme: pii

## English draft

Complaints carry card numbers, emails, phone numbers and names. My demo used to refuse any text that looked like personal data, which was safe but left that complaint untriaged. Now it masks cards, emails, phones, SSNs, names, addresses and account numbers before any model reads the text, and refuses only if the old check still finds personal data after masking. On synthetic data, cards, emails, phones, SSNs, addresses and accounts were masked in full; names are the weak spot, and a lone first name can pass. This reduces risk, it does not anonymize. The method and the recall and precision table are in the repository.

Images: `social/en/pii/light/1.png` to `4.png` (carousel, 1080x1350), `link.png` (1200x627); dark variants beside them.

Carousel text:

1. **Refuse personal data, or mask it?** Complaints often carry card numbers, emails, phones and SSNs.
2. **Today: mask** The public demo replaces card numbers, emails, phones, SSNs, names, addresses and account numbers with placeholders before any model sees the text. The complaint still gets triage, and the page shows what was masked.
3. **If anything is left: refuse** The old pattern check runs again on the masked text. If it still finds personal data, the demo refuses, so masking is never weaker than refusing.
4. **What it does not do** On synthetic data, cards, emails, phones, SSNs, addresses and accounts were masked in full. Names were the weak spot, and a lone first name can pass. Masking reduces risk; it does not anonymize.

## Borrador en español

Las quejas traen números de tarjeta, correos, teléfonos y nombres. Mi demo rechazaba cualquier texto con datos personales: era seguro, pero esa queja no se clasificaba. Ahora tapa tarjetas, correos, teléfonos, SSN, nombres, direcciones y cuentas antes de que un modelo lea el texto, y rechaza solo si el chequeo aún encuentra un dato personal después de taparlo. Con datos sintéticos se taparon completos tarjetas, correos, teléfonos, SSN, direcciones y cuentas; los nombres son lo más débil, y un nombre suelto puede pasar. Reduce el riesgo, no anonimiza. El método y la tabla de recall y precisión están en el repositorio.

Imágenes: `social/es/pii/light/1.png` a `4.png` (carrusel, 1080x1350), `link.png` (1200x627); variantes oscuras al lado.

Carousel text:

1. **¿Rechazar los datos personales o taparlos?** Las quejas suelen traer números de tarjeta, correos, teléfonos y SSN.
2. **Hoy: tapar** La demo pública cambia tarjetas, correos, teléfonos, SSN, nombres, direcciones y cuentas por marcas antes de que un modelo vea el texto. La queja se clasifica igual, y la página muestra qué tapó.
3. **Si queda algo: rechazar** El chequeo de patrones vuelve a correr sobre el texto tapado. Si aún encuentra un dato personal, la demo rechaza el texto, así que tapar nunca es más débil que rechazar.
4. **Lo que no resuelve** Con datos sintéticos, se taparon completos tarjetas, correos, teléfonos, SSN, direcciones y cuentas. Los nombres son lo más débil, y un nombre suelto puede pasar. Reduce el riesgo; no anonimiza.
