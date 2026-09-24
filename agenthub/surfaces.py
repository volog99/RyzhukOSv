"""Il registro unico delle superfici UI.

Una superficie e' una pagina della plancia: un id, un titolo, la sezione in cui
vive e chi puo' vederla. Questa e' l'unica lista autorevole: la plancia la legge
da `GET /api/surfaces` invece di tenersene una copia, cosi' una pagina nuova
appare ovunque senza doverla ripetere.
"""

from __future__ import annotations

# sezione -> (id, nome, [(pagina, titolo), ...])
_SECTIONS: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...] = (
    ("plancia", "Plancia", (("oggi", "Oggi"),)),
    ("conv", "Conversazioni", (("chat", "Chat"), ("cerca", "Cerca"))),
    (
        "squadra",
        "Squadra",
        (
            ("agenti", "Agenti"),
            ("stanze", "Stanze"),
            ("modelli", "Modelli"),
            ("connettori", "Connettori"),
        ),
    ),
    (
        "auto",
        "Automazioni",
        (
            ("missioni", "Missioni"),
            ("flussi", "Flussi"),
            ("orari", "Orari"),
            ("prompt", "Prompt"),
        ),
    ),
    (
        "progetto",
        "Progetto",
        (
            ("file", "File"),
            ("terminale", "Terminale"),
            ("codice", "Cerca nel codice"),
            ("conoscenza", "Conoscenza"),
            ("proposte", "Proposte di modifica"),
            ("materiale", "Materiale"),
        ),
    ),
    (
        "qualita",
        "Qualità",
        (
            ("valutazione", "Valutazione"),
            ("confronto", "Confronto"),
            ("arena", "Arena e metrica"),
            ("tracce", "Tracce"),
            ("osservabilita", "Osservabilità"),
        ),
    ),
    (
        "controllo",
        "Controllo",
        (
            ("permessi", "Permessi"),
            ("limiti", "Limiti"),
            ("costi", "Costi"),
            ("registro", "Registro"),
            ("firmato", "Registro firmato"),
        ),
    ),
    (
        "org",
        "Organizzazione",
        (
            ("uffici", "Uffici"),
            ("modelliai", "Modelli AI"),
            ("governor", "Governor"),
            ("durabile", "Workflow durevole"),
            ("grafo", "Knowledge Graph"),
            ("centro", "Control Center"),
            ("calcolo", "Calcolo & Desktop"),
            ("strumenti", "Strumenti"),
            ("sicurezza", "Sicurezza"),
            ("dogfooding", "Dogfooding"),
        ),
    ),
    (
        "impost",
        "Impostazioni",
        (
            ("generale", "Generale"),
            ("chiavi", "Chiavi dei servizi"),
            ("api", "Chiavi API"),
            ("utenti", "Utenti"),
            ("esporta", "Esporta"),
        ),
    ),
)

# Pagine che vede solo il proprietario (amministratore).
_OWNER_ONLY: frozenset[str] = frozenset({"impost/utenti"})


def sections() -> list[dict]:
    """Le sezioni della plancia, ognuna con le sue superfici."""
    return [
        {
            "id": section_id,
            "name": name,
            "surfaces": [
                {"id": f"{section_id}/{page_id}", "title": title} for page_id, title in pages
            ],
        }
        for section_id, name, pages in _SECTIONS
    ]


def surfaces() -> list[dict]:
    """Tutte le superfici, piatte: una voce per pagina."""
    out: list[dict] = []
    for section_id, _name, pages in _SECTIONS:
        for page_id, title in pages:
            out.append(
                {
                    "id": f"{section_id}/{page_id}",
                    "title": title,
                    "section": section_id,
                    "ownerOnly": f"{section_id}/{page_id}" in _OWNER_ONLY,
                }
            )
    return out


def surfaces_for(role: str) -> list[dict]:
    """Le superfici visibili a un ruolo; il proprietario vede tutto."""
    if role == "owner":
        return surfaces()
    return [s for s in surfaces() if not s["ownerOnly"]]
