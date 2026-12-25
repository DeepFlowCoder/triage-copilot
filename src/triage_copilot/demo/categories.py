"""Spanish names for the CFPB categories, for the screen only.

The data, the labels the models answer with and the review files keep the CFPB's English names;
a person reads the Spanish name with the CFPB's beside it.
"""

from __future__ import annotations

NAMES_ES = {
    "Confusing or misleading advertising or marketing": "Publicidad confusa o engañosa",
    "Confusing or missing disclosures": "Información confusa o faltante",
    "Fraud or scam": "Fraude o estafa",
    "Incorrect exchange rate": "Tipo de cambio incorrecto",
    "Lost or stolen check": "Cheque perdido o robado",
    "Lost or stolen money order": "Giro postal perdido o robado",
    "Managing, opening, or closing your mobile wallet account": (
        "Administrar, abrir o cerrar la cuenta de la billetera móvil"
    ),
    "Money was not available when promised": "El dinero no estuvo disponible en la fecha prometida",
    "Other": "Otros",
    "Other service problem": "Otro problema de servicio",
    "Other transaction problem": "Otro problema con una transacción",
    "Overdraft, savings, or rewards features": "Sobregiro, ahorro o recompensas",
    "Problem adding money": "Problema al agregar dinero",
    "Problem with customer service": "Problema con el servicio al cliente",
    "Trouble accessing funds in your mobile or digital wallet": (
        "Problemas para acceder a los fondos de la billetera móvil o digital"
    ),
    "Unauthorized transactions or other transaction problem": (
        "Transacciones no autorizadas u otro problema con una transacción"
    ),
    "Unexpected or other fees": "Cargos inesperados u otros cargos",
    "Wrong amount charged or received": "Monto cobrado o recibido incorrecto",
}


def spanish(label: str) -> str:
    return NAMES_ES.get(label, label)


def display(label: str | None) -> str:
    """«Fraude o estafa (Fraud or scam)»: the name a person reads, with the CFPB's beside it."""
    if label is None:
        return "(respuesta no válida)"
    es = spanish(label)
    return label if es == label else f"{es} ({label})"
