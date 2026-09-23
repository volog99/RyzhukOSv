"""Il Prompt Studio: una libreria di template pronti da riempire con le variabili.

Un template e' uno schema riusabile con segnaposto {{NOME}}: il Prompt Studio
lo elenca, mostra quali variabili servono e lo compila al momento con i valori
del contesto. I segnaposto ignoti restano intatti (vedi `templates.render`).
"""

from __future__ import annotations

from .templates import VARIABLE, render

# nome -> (descrizione, template)
TEMPLATES: dict[str, tuple[str, str]] = {
    "supporto": (
        "Risposta di assistenza clienti, cortese e risolutiva",
        "Sei l'assistenza clienti di {{AGENT_NAME}}. Rispondi in modo cortese"
        " e risolutivo a: {{DOMANDA}}",
    ),
    "revisione": (
        "Revisione critica di codice: bug, stile e test mancanti",
        "Rivedi questo codice con occhio critico: segnala bug, problemi di stile"
        " e test mancanti, senza riscriverlo per intero.\n{{CODICE}}",
    ),
    "sintesi": (
        "Sintesi fedele di un documento lungo",
        "Sintetizza il testo qui sotto senza inventare nulla, conservando i punti"
        " chiave e i numeri.\n{{TESTO}}",
    ),
    "triage": (
        "Classificazione di una richiesta per ufficio competente",
        "Classifica la richiesta e indica quale ufficio deve occuparsene, con una"
        " riga di motivazione.\n{{RICHIESTA}}",
    ),
}


def list_templates() -> list[dict]:
    """I template disponibili, con descrizione e variabili richieste."""
    return [
        {
            "name": name,
            "description": description,
            "variables": sorted({m.group(1) for m in VARIABLE.finditer(template)}),
        }
        for name, (description, template) in TEMPLATES.items()
    ]


def build(name: str, context: dict | None = None) -> str:
    """Compila un template coi valori del contesto. Errore se il nome non esiste."""
    if name not in TEMPLATES:
        raise KeyError("template sconosciuto: " + name)
    _description, template = TEMPLATES[name]
    return render(template, context)
