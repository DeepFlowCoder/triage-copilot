# Theme: pii

> Today's text describes the refusal rule. Update it before posting if the masking work has merged and its recall is measured.

## English draft

Complaints carry card numbers, emails and phone numbers. My demo refuses any text that looks like personal data, which is safe and also useless for that complaint. The next step is masking before triage, held to one rule: never weaker than refusing, with recall measured on synthetic data. I will post the result once it is built; the checklist for removing personal data is in the support operations kit.

Images: `social/en/pii/light/1.png` to `4.png` (carousel, 1080x1350), `link.png` (1200x627); dark variants beside them.

Carousel text:

1. **Refuse personal data, or mask it?** Complaints often carry card numbers, emails, phones and SSNs.
2. **Today: refuse** In the public demo, text that looks like a card number, email, phone or SSN is never sent to a model. Safe, but the complaint gets no triage.
3. **Next: mask, then triage** Replace the personal data with placeholders and keep the triage. Masking must never be weaker than refusing, and its recall is measured, not assumed.
4. **Before an outside model sees text** Decide what counts as personal data, mask it, test recall on synthetic examples, and keep a person in the loop.

## Borrador en español

Las quejas traen números de tarjeta, correos y teléfonos. Mi demo rechaza cualquier texto que parezca dato personal: es seguro, pero inútil para esa queja. El siguiente paso es taparlos antes de clasificar, con una regla: nunca más débil que rechazar, con el recall medido en datos sintéticos. Publicaré el resultado cuando esté hecho; la lista para quitar datos personales está en el kit para operaciones de soporte.

Imágenes: `social/es/pii/light/1.png` a `4.png` (carrusel, 1080x1350), `link.png` (1200x627); variantes oscuras al lado.

Carousel text:

1. **¿Rechazar los datos personales o taparlos?** Las quejas suelen traer números de tarjeta, correos, teléfonos y SSN.
2. **Hoy: rechazar** En la demo pública, el texto que parece número de tarjeta, correo, teléfono o SSN nunca se envía a un modelo. Es seguro, pero esa queja no se clasifica.
3. **Después: tapar y clasificar** Cambiar los datos personales por marcas y conservar la clasificación. Taparlos nunca debe ser más débil que rechazar, y su recall se mide, no se supone.
4. **Antes de que un modelo externo vea el texto** Decidir qué cuenta como dato personal, taparlo, probar el recall con ejemplos sintéticos y mantener a una persona en el proceso.
