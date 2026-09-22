"""Un modello che fa da router: sceglie a quale modello girare ogni richiesta.

Il router e' un agente economico che riceve il menu dei modelli disponibili —
la stessa fonte del capo — classifica il compito e risponde con una decisione
JSON. Il codice la valida e inoltra: la scelta e' di un modello, ma l'inoltro
resta sotto il nostro controllo. Niente chiavi inventate, niente modelli fuori
dal menu, e il costo finisce a chi ha risposto davvero.

Se il router non risponde o la decisione non e' valida, si ricade su una regola
deterministica: il primo modello pronto fra quelli con chiave. Meglio una scelta
prudente che nessuna risposta.
"""

from __future__ import annotations

import json
import re
import uuid

from . import providers

DECISION = re.compile(r"```(?:hub|json)?\s*(\{.*?\})\s*```", re.S)


def compose_router_prompt(store) -> str:
    """Il prompt del router: cosa fa, come risponde, e fra cosa sceglie."""
    menu = providers.models_menu(store)
    lines = [
        "Sei un router di modelli. Scegli a quale modello affidare una richiesta.",
        "",
        "Classifica il compito (ragionamento profondo, codice, scrittura,"
        " estrazione, giudizio/verifica, ripetitivo, visione) e scegli il modello"
        " piu' adatto: economico per il ripetitivo, forte per il giudizio e il"
        " ragionamento.",
        "",
        "Rispondi SOLO con un blocco JSON cosi':",
        "```hub",
        '{"provider": "...", "modello": "...", "chiave": "<id>", "motivo": "..."}',
        "```",
        "",
        "Scegli provider e modello SOLO fra quelli elencati, indicando l'id di una"
        " chiave valida. Se non c'e' nulla di adatto, metti \"motivo\":"
        ' "niente di adatto".',
        "",
        "MODELLI DISPONIBILI",
    ]
    lines += menu if menu else ["- nessuno"]
    return "\n".join(lines)


def parse_decision(text: str) -> dict | None:
    """La decisione del router, o None se non ha prodotto un oggetto valido."""
    for match in DECISION.finditer(text or ""):
        try:
            parsed = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict) and (parsed.get("provider") or parsed.get("modello")):
            return parsed
    return None


def _valid_target(store, decision: dict) -> tuple[dict | None, str]:
    """Risolve la decisione in un agente utilizzabile, o spiega perche' no."""
    provider = (decision.get("provider") or "").strip()
    model = (decision.get("modello") or decision.get("model") or "").strip()
    credential = (decision.get("chiave") or decision.get("credential") or "").strip()
    if not provider or not model:
        return None, "decisione senza provider o modello"
    if provider != "ollama":
        if not credential:
            return None, "decisione senza id di credenziale"
        if not store.credential(credential):
            return None, f"credenziale {credential} inesistente"
    catalogue = providers.CATALOG.get(provider)
    if catalogue and model not in catalogue:
        return None, f"modello {model} non nel catalogo di {provider}"
    agent: dict = {
        "id": "__router__",
        "name": "Inoltro",
        "kind": "api",
        "provider": provider,
        "model": model,
        "credentialId": credential,
        "params": {},
    }
    secret = store.credential_secret(credential) if credential else ""
    ready, why = providers.probe(agent, secret)
    if not ready:
        return None, f"destinazione non pronta: {why}"
    return agent, ""


def deterministic_target(store) -> tuple[dict | None, str]:
    """Il primo modello pronto fra quelli con chiave: la scelta prudente."""
    for row in store.credentials():
        provider = row["provider"]
        for model in providers.CATALOG.get(provider) or []:
            agent = {
                "id": "__router__",
                "name": "Inoltro",
                "kind": "api",
                "provider": provider,
                "model": model,
                "credentialId": row["id"],
                "params": {},
            }
            secret = store.credential_secret(row["id"])
            ready, _why = providers.probe(agent, secret)
            if ready:
                return agent, ""
    return None, "nessun servizio utilizzabile"


def route(store, hub, text, router_agent, thread="", system="") -> dict:
    """Classifica una richiesta e la inoltra al modello scelto dal router.

    Ritorna il testo, chi ha risposto davvero e il motivo della scelta.
    """
    thread = thread or ("route:" + uuid.uuid4().hex[:12])
    prompt = compose_router_prompt(store)
    job = hub.ask(
        router_agent, prompt, [{"role": "user", "content": [{"text": text}]}], thread, wait=True
    )
    decision = parse_decision((job.text or "").strip())
    reason = ""
    if decision and (decision.get("motivo") or "").strip() != "niente di adatto":
        reason = (decision.get("motivo") or "").strip()
        target, error = _valid_target(store, decision)
    else:
        target, error = None, "il router non ha scelto"
    if target is None:
        target, fallback_error = deterministic_target(store)
        if target is None:
            return {"error": error or fallback_error}
        reason = (reason or fallback_error) + " (scelta prudente)"
    forwarded = hub.ask(
        target, system, [{"role": "user", "content": [{"text": text}]}], thread, wait=True
    )
    store.note_action(
        "router", "fatto", router_agent, f"{target['provider']}/{target['model']} — {reason}"
    )
    return {
        "text": (forwarded.text or "").strip(),
        "agent": target["name"],
        "provider": target["provider"],
        "model": target["model"],
        "reason": reason,
        "thread": thread,
    }


def choose(store, hub, text, router_agent, thread="") -> dict:
    """Solo la decisione del router, senza inoltrare nulla."""
    thread = thread or ("route:" + uuid.uuid4().hex[:12])
    prompt = compose_router_prompt(store)
    job = hub.ask(
        router_agent, prompt, [{"role": "user", "content": [{"text": text}]}], thread, wait=True
    )
    decision = parse_decision((job.text or "").strip())
    if not decision:
        return {"error": "il router non ha prodotto una decisione valida"}
    return decision
