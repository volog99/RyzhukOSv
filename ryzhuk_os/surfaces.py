"""Il registro unico delle superfici UI.

Una superficie e' una pagina della plancia: un id, un titolo, la sezione in cui
vive e chi puo' vederla. Questa e' l'unica lista autorevole: la plancia la legge
da `GET /api/surfaces` invece di tenersene una copia, cosi' una pagina nuova
appare ovunque senza doverla ripetere.
"""

from __future__ import annotations

# sezione -> (id, nome, [(pagina, titolo), ...])
_SECTIONS: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...] = (
    ("plancia", "Plancia", (("oggi", "Oggi"), ("errori", "Errori e avvisi"))),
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
            ("bundle", "Bundle di divisione"),
        ),
    ),
    (
        "org",
        "Organizzazione",
        (
            ("uffici", "Uffici"),
            ("modelliai", "Modelli AI"),
            ("modellab", "Model Lab"),
            ("modellilocali", "Modelli locali"),
            ("governor", "Governor"),
            ("durabile", "Workflow durevole"),
            ("grafo", "Knowledge Graph"),
            ("centro", "Control Center"),
            ("calcolo", "Calcolo & Desktop"),
            ("projectbrain", "Project Brain"),
            ("agency", "Remote Agency & Vault"),
            ("strumenti", "Strumenti"),
            ("sicurezza", "Sicurezza"),
            ("dogfooding", "Dogfooding"),
            ("selfmgmt", "Self-Management"),
            ("cognitive", "Cognitive"),
            ("datacenter", "Data Center"),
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
    (
        "assistente",
        "Ryzhuk Assistant",
        (("pannello", "Ryzhuk Assistant"),),
    ),
)

# Pagine che vede solo il proprietario (amministratore).
#
# `org/cognitive` espone `POST /api/cognitive/command`, cioe' l'esecuzione di
# comandi tipizzati sul sistema. `org/datacenter` amministra ambienti e dati.
# `assistente/pannello` e' il pannello del Ryzhuk Assistant (T-014/AS-2): parla
# con un servizio separato tramite un token del proprietario, quindi resta
# fuori dalla vista di uno staff come le altre due. `controllo/bundle`
# (T-BUNDLE-UI-OS) espone l'anteprima/esportazione firmata di un bundle di
# divisione: come le rotte HTTP che chiama, e' riservata al proprietario.
# `org/modellilocali` (T-041a, RFC-011 SS3.1-SS3.4) espone il profilo di ogni
# modello locale (system prompt, regole, limiti) e le impostazioni del
# server Ollama: come le rotte HTTP `/api/local-model-profiles` e
# `/api/ollama-server-settings` che chiama, e' riservata al proprietario.
# Sono superfici operative, non informative: restano fuori dalla vista di
# uno staff, mentre l'API continua a proteggerle per conto suo.
_OWNER_ONLY: frozenset[str] = frozenset(
    {
        "impost/utenti",
        "org/cognitive",
        "org/datacenter",
        "assistente/pannello",
        "controllo/bundle",
        "org/modellilocali",
    }
)


def sections() -> list[dict]:
    """Le sezioni della plancia, ognuna con le sue superfici."""
    return [
        {
            "id": section_id,
            "name": name,
            "surfaces": [
                {"id": f"{section_id}/{page_id}", "title": title}
                for page_id, title in pages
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


def sections_for(role: str) -> list[dict]:
    """Le sezioni visibili a un ruolo (T-014): stesso filtro di `surfaces_for`,
    ma raggruppato come lo vuole il menu. Una sezione le cui pagine sono tutte
    owner-only (oggi `assistente`) sparisce del tutto per chi non e' il
    proprietario, invece di comparire vuota."""
    if role == "owner":
        return sections()
    visible_ids = {s["id"] for s in surfaces_for(role)}
    out = []
    for section in sections():
        pages = [p for p in section["surfaces"] if p["id"] in visible_ids]
        if pages:
            out.append({**section, "surfaces": pages})
    return out
