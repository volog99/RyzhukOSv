"""Un modello che fa da router: sceglie a quale modello girare ogni richiesta.

Il router e' un agente economico che riceve il menu dei modelli disponibili —
la stessa fonte del capo — classifica il compito e risponde con una decisione
JSON. Il codice la valida e inoltra: la scelta e' di un modello, ma l'inoltro
resta sotto il nostro controllo. Niente chiavi inventate, niente modelli fuori
dal menu, e il costo finisce a chi ha risposto davvero.

Se il router non risponde o la decisione non e' valida, si ricade su una regola
deterministica: il primo modello pronto fra quelli con chiave. Meglio una scelta
prudente che nessuna risposta.

T-012 (RFC-007): la stessa politica costi/local-first di `model_routing`
(T-011a) governa anche questo percorso reale. `resolve_model()` e' l'unico
punto che sa ordinare i candidati per modalita' costi — usato sia dal ripiego
deterministico sia dagli agenti con `model="auto"` (in `hub.py`) — cosi' non
c'e' una seconda logica di costo qui dentro (requisito 1).
"""

from __future__ import annotations

import json
import re
import uuid

from . import permissions, providers
from .contracts.codec import encode_contract
from .contracts.routing import RoutingDecisionRecord
from .model_routing import CostMode

DECISION = re.compile(r"```(?:hub|json)?\s*(\{.*?\})\s*```", re.S)

# I modelli gratuiti del catalogo OpenRouter (T-011a §9.6): la convenzione
# ":free" e la voce fissa "openrouter/free" sono le uniche marcate gratuite in
# `providers.CATALOG` fuori da Ollama, che e' gratuito per definizione.
_FREE_SUFFIX = ":free"
_FREE_FIXED = {"openrouter/free"}


def _is_free_model_id(model_id: str) -> bool:
    return model_id.endswith(_FREE_SUFFIX) or model_id in _FREE_FIXED


def cost_mode_of(store) -> CostMode:
    """La modalita' costi effettiva (T-011a, `permissions.setting`), come enum."""
    raw = str(permissions.setting(store, "modalita_costi") or "budget_protetto")
    try:
        return CostMode(raw)
    except ValueError:
        return CostMode.BUDGET_PROTETTO


def _route_fallback_cost_mode(store) -> CostMode:
    """Il cost mode per il ripiego del router (T-012, requisito 3).

    Il percorso reale del router esisteva prima di T-012 e ricadeva sempre
    sulla prima chiave pronta: chi non ha mai salvato «Modalita' costi»
    (`store.setting` grezzo, non il default di `permissions.setting`) non
    vede cambiare quel comportamento sotto i piedi. Il local-first si attiva
    dal primo salvataggio esplicito dell'impostazione — coerente con
    `router_modello`, che di default e' vuoto per la stessa ragione.
    """
    if store.setting("modalita_costi") is None:
        return CostMode.PREMIUM
    return cost_mode_of(store)


def _free_menu(store) -> list[str]:
    """Il menu ridotto ai soli modelli gratuiti (zero_budget, requisito 1)."""
    lines: list[str] = []
    by_provider: dict[str, list[dict]] = {}
    for row in store.credentials():
        by_provider.setdefault(row["provider"], []).append(row)
    for provider, keys in by_provider.items():
        free_models = [
            m for m in providers.CATALOG.get(provider) or [] if _is_free_model_id(m)
        ]
        if not free_models:
            continue
        guide = providers.MODEL_GUIDE.get(provider) or {}
        parts = []
        for model in free_models:
            note = guide.get(model)
            parts.append("[" + model + (" | " + note if note else "") + "]")
        lines.append(
            f"- {provider}: chiavi "
            + ", ".join(f"id {k['id']} ({k['label']})" for k in keys)
            + " · modelli gratuiti: "
            + ", ".join(parts)
        )
    local = providers.installed_models()
    if local:
        lines.append(
            "- ollama (in locale, nessuna chiave): modelli installati "
            + ", ".join(local)
        )
    return lines


def compose_router_prompt(store, cost_mode: CostMode | None = None) -> str:
    """Il prompt del router: cosa fa, come risponde, e fra cosa sceglie.

    In `zero_budget` il menu non contiene nessun modello a pagamento (requisito
    1, criterio 2): la stessa `permissions.setting(store, "modalita_costi")`
    che governa il Governor (T-006) governa anche cosa il router puo' vedere.
    """
    cost_mode = cost_mode if cost_mode is not None else cost_mode_of(store)
    menu = (
        _free_menu(store)
        if cost_mode is CostMode.ZERO_BUDGET
        else providers.models_menu(store)
    )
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
        if isinstance(parsed, dict) and (
            parsed.get("provider") or parsed.get("modello")
        ):
            return parsed
    return None


def _valid_target(
    store, decision: dict, cost_mode: CostMode | None = None
) -> tuple[dict | None, str]:
    """Risolve la decisione in un agente utilizzabile, o spiega perche' no.

    `cost_mode` e' opzionale (compatibilita' con le chiamate esistenti, che
    ignoravano la modalita' costi): senza di esso il comportamento resta
    quello di prima. Con `zero_budget`, un modello a pagamento e' rifiutato
    anche se la chiave indicata esiste (requisito 2, criterio 2) — nessuna
    seconda via per un modello che il menu gia' escludeva.
    """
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
    elif model.lower().startswith("ryzhuk-"):
        # Un candidato Model Lab non promosso: non e' una destinazione di
        # routing generale (vedi `resolve_model`).
        return (
            None,
            f"{model} e' un candidato Model Lab, non una destinazione di routing",
        )
    if (
        cost_mode is CostMode.ZERO_BUDGET
        and provider != "ollama"
        and not _is_free_model_id(model)
    ):
        return None, "zero_budget: modello a pagamento rifiutato"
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


def resolve_model(
    store, cost_mode: CostMode | None = None
) -> tuple[str, str, str] | None:
    """La scelta prudente secondo la politica costi: (provider, modello, credenziale).

    E' la sola politica del requisito 1: la usa sia `deterministic_target` (il
    ripiego del router) sia `hub._call` per gli agenti con `model="auto"`
    (requisito 6). In `premium` ignora i modelli locali, byte per byte come
    prima di T-012 (criterio 4). In `budget_protetto` prova prima un modello
    Ollama installato; se nessuno e' pronto, ricade sull'ordine di sempre
    (la prima chiave pronta, nell'ordine del catalogo). In `zero_budget` non
    esce mai da Ollama o dai modelli OpenRouter marcati gratuiti: senza uno
    dei due pronti, ritorna `None` — mai un modello a pagamento (criterio 2).
    """
    cost_mode = cost_mode if cost_mode is not None else cost_mode_of(store)

    def _ollama_ready() -> str | None:
        for model in providers.installed_models():
            if model.lower().startswith("ryzhuk-"):
                # Un candidato Model Lab (T-011c: `ryzhuk-<nome>:<versione>`),
                # non ancora promosso: resta nel suo percorso di valutazione,
                # non diventa una destinazione di routing generale solo
                # perche' e' installato in Ollama.
                continue
            agent = {
                "id": "__router__",
                "name": "Inoltro",
                "kind": "api",
                "provider": "ollama",
                "model": model,
                "credentialId": "",
                "params": {},
            }
            ready, _why = providers.probe(agent, "")
            if ready:
                return model
        return None

    if cost_mode is not CostMode.PREMIUM:
        local_model = _ollama_ready()
        if local_model:
            return "ollama", local_model, ""
        if cost_mode is CostMode.ZERO_BUDGET:
            for row in store.credentials():
                for model in providers.CATALOG.get(row["provider"]) or []:
                    if not _is_free_model_id(model):
                        continue
                    agent = {
                        "id": "__router__",
                        "name": "Inoltro",
                        "kind": "api",
                        "provider": row["provider"],
                        "model": model,
                        "credentialId": row["id"],
                        "params": {},
                    }
                    secret = store.credential_secret(row["id"])
                    ready, _why = providers.probe(agent, secret)
                    if ready:
                        return row["provider"], model, row["id"]
            return None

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
                return provider, model, row["id"]
    return None


def deterministic_target(
    store, cost_mode: CostMode | None = None
) -> tuple[dict | None, str]:
    """Il ripiego prudente: `resolve_model()` incapsulato in un agente utilizzabile.

    Senza candidati ammessi dalla modalita' costi, l'errore e' esplicito — mai
    un modello a pagamento non consentito (requisito 3).
    """
    resolved = resolve_model(store, cost_mode)
    if resolved is None:
        reason = (
            "nessun modello gratuito o locale disponibile (zero_budget)"
            if cost_mode is CostMode.ZERO_BUDGET
            else "nessun servizio utilizzabile"
        )
        return None, reason
    provider, model, credential_id = resolved
    agent = {
        "id": "__router__",
        "name": "Inoltro",
        "kind": "api",
        "provider": provider,
        "model": model,
        "credentialId": credential_id,
        "params": {},
    }
    return agent, ""


def _classifier_agent(store, router_agent: dict) -> dict:
    """Chi classifica il compito: il router impostato, o il router locale (requisito 5).

    Con `router_modello` impostato (default vuoto = comportamento attuale), la
    classificazione stessa costa zero: gira su Ollama. Se non risponde, il
    chiamante ricade comunque sul deterministico, come per ogni altro router
    muto o indeciso (nessun percorso di chiamata in piu').
    """
    local_model = str(permissions.setting(store, "router_modello") or "").strip()
    if not local_model:
        return router_agent
    return {
        "id": router_agent.get("id", "__router_locale__"),
        "name": router_agent.get("name", "Router"),
        "kind": "api",
        "provider": "ollama",
        "model": local_model,
        "credentialId": "",
        "params": {},
    }


def _label_of(target: dict) -> str:
    """L'etichetta della sezione 9.1/requisito 8: «locale · gratis» o il costo."""
    if target["provider"] == "ollama":
        return "locale · gratis"
    if _is_free_model_id(target.get("model") or ""):
        return "gratis"
    return "a pagamento"


def route(store, hub, text, router_agent, thread="", system="") -> dict:
    """Classifica una richiesta e la inoltra al modello scelto dal router.

    Ritorna il testo, chi ha risposto davvero e il motivo della scelta.
    """
    thread = thread or ("route:" + uuid.uuid4().hex[:12])
    cost_mode = _route_fallback_cost_mode(store)
    classifier = _classifier_agent(store, router_agent)
    prompt = compose_router_prompt(store, cost_mode)
    try:
        job = hub.ask(
            classifier,
            prompt,
            [{"role": "user", "content": [{"text": text}]}],
            thread,
            wait=True,
        )
        classifier_text = (job.text or "").strip()
    except Exception:  # noqa: BLE001 - router locale muto o irraggiungibile
        classifier_text = ""
    decision = parse_decision(classifier_text)
    reason = ""
    if decision and (decision.get("motivo") or "").strip() != "niente di adatto":
        reason = (decision.get("motivo") or "").strip()
        target, error = _valid_target(store, decision, cost_mode)
    else:
        target, error = None, "il router non ha scelto"
    if target is None:
        target, fallback_error = deterministic_target(store, cost_mode)
        if target is None:
            return {"error": error or fallback_error}
        reason = (reason or fallback_error) + " (scelta prudente)"
    forwarded = hub.ask(
        target,
        system,
        [{"role": "user", "content": [{"text": text}]}],
        thread,
        wait=True,
    )
    label = _label_of(target)
    candidates = tuple(
        f"{row['provider']}/{model}"
        for row in store.credentials()
        for model in (providers.CATALOG.get(row["provider"]) or [])
    ) + tuple("ollama/" + m for m in providers.installed_models())
    record = RoutingDecisionRecord(
        candidates=candidates,
        chosen=f"{target['provider']}/{target['model']}",
        reason=reason or "scelto dal router",
        cost_mode=cost_mode.value,
        warning="",
        label=label,
    )
    store.note_action(
        "router",
        "fatto",
        router_agent,
        f"{target['provider']}/{target['model']} — {reason}",
    )
    return {
        "text": (forwarded.text or "").strip(),
        "agent": target["name"],
        "provider": target["provider"],
        "model": target["model"],
        "reason": reason,
        "thread": thread,
        "label": label,
        "costMode": cost_mode.value,
        "routingDecision": encode_contract(record),
    }


def choose(store, hub, text, router_agent, thread="") -> dict:
    """Solo la decisione del router, senza inoltrare nulla."""
    thread = thread or ("route:" + uuid.uuid4().hex[:12])
    prompt = compose_router_prompt(store)
    job = hub.ask(
        router_agent,
        prompt,
        [{"role": "user", "content": [{"text": text}]}],
        thread,
        wait=True,
    )
    decision = parse_decision((job.text or "").strip())
    if not decision:
        return {"error": "il router non ha prodotto una decisione valida"}
    return decision
