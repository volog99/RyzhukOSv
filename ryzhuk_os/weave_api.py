"""API locali di Weave v1 (SPEC 002 §3, §8, §10; SPEC 003 §8), senza HTTP.

`WeaveApi.handle(metodo, percorso, agente, body, query)` instrada una richiesta verso il
`LiveWorkspace` e risponde sempre con una busta stabile:
`{"ok": True, "data": ...}` oppure `{"ok": False, "error": {code, message, retryable, details,
correlation_id}}`. I codici sono quelli di SPEC 003 §8 piu' `INVALID_REQUEST`, `NOT_FOUND`,
`BLOB_MISSING` e `INTERNAL`; i `details` sono mascherati (`guardrails`) e tagliati.

Ogni richiesta passa dal `Gate` con il permesso `weave_scrittura` e lascia una riga di audit:
le scritture lo fanno dentro il Workspace, le letture con `LiveWorkspace.authorize`. La verifica
chiede anche `comandi`. `gate_approval` collega le approvazioni al Gate: una persona risponde
nella plancia. Le rotte HTTP in `server.py` sono di S10c: questo modulo non apre porte.
"""

from __future__ import annotations

import base64
import binascii
import difflib
import math
import uuid
from dataclasses import asdict, fields
from typing import TYPE_CHECKING, Any, Callable, Iterable, Mapping

from . import weave_assign
from .contracts.weave import (  # noqa: F401 - i codici restano importabili da qui
    ERROR_CODES,
    SPEC_003_CODES,
    WeaveError,
    WeaveResponse,
)
from .guardrails import redact, redact_credentials
from .weave_live import CAPABILITY, CONFLICT, STALE, LiveWorkspace
from .weave_live_fs import LiveError

if TYPE_CHECKING:
    from .weave_api_fusion import FusionDesk

MAX_DETAIL = 500
MAX_DIFF = 20_000


class BadRequest(Exception):
    """Richiesta malformata: diventa `INVALID_REQUEST` con il messaggio in italiano."""


def _clean(value: object) -> object:
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    return redact(redact_credentials(str(value)))[:MAX_DETAIL]


def gate_approval(gate, owners: Iterable[str]) -> Callable[[dict, str], bool]:
    """`approval_check` del Workspace che chiede a una persona dal Gate (il silenzio e' un no).

    Approva solo chi e' fra `owners`; il sì e il no restano nel registro delle azioni.
    """
    allowed = {str(o).strip() for o in owners if str(o or "").strip()}

    def check(subject: dict, by: str) -> bool:
        who = {"id": by, "name": by}
        what = subject.get("transaction_id") or subject.get("claim_id") or "?"
        proposer = str(subject.get("agent_id") or "?")
        candidate = str(subject.get("candidate_hash") or "-")
        detail = (
            f"approvazione Weave di {what} (propone {proposer}, candidato {candidate}): "
            f"{str(subject.get('intent') or subject.get('kind') or '')[:120]}"
        )
        if by not in allowed:
            gate.store.note_action(CAPABILITY, "rifiutato", who, detail, "non e' un proprietario")
            return False
        approved = gate.ask(who, CAPABILITY, detail) is True
        gate.store.note_action(CAPABILITY, "approvato" if approved else "negato", who, detail)
        return approved

    return check


def _text(body: Mapping, key: str, required: bool = True) -> str:
    value = body.get(key)
    if value is None and not required:
        return ""
    if not isinstance(value, str) or (required and not value.strip()):
        raise BadRequest(f"Manca il campo «{key}»")
    return value


def _ttl(body: Mapping, default: float = 300.0) -> float:
    """La durata del claim in secondi; assente o vuota vale `default`."""
    raw = body.get("ttl")
    if raw is None or raw == "" or raw == 0:
        return default
    if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
        raise BadRequest("Il ttl deve essere un numero di secondi")
    try:
        value = float(raw)
    except ValueError:
        raise BadRequest("Il ttl deve essere un numero di secondi") from None
    if not math.isfinite(value):
        raise BadRequest("Il ttl deve essere un numero di secondi")
    return value


def _writes(raw: object) -> dict[str, bytes | None]:
    if not isinstance(raw, Mapping):
        raise BadRequest("«writes» deve essere un elenco percorso -> contenuto")
    out: dict[str, bytes | None] = {}
    for path, value in raw.items():
        if value is None:
            out[str(path)] = None
        elif isinstance(value, str):
            out[str(path)] = value.encode("utf-8")
        elif isinstance(value, Mapping) and isinstance(value.get("base64"), str):
            try:
                out[str(path)] = base64.b64decode(value["base64"], validate=True)
            except (binascii.Error, ValueError):
                raise BadRequest(f"Contenuto base64 non valido per {path}") from None
        else:
            raise BadRequest(f"Contenuto non valido per {path}")
    return out


def _build(cls, items: object) -> list:
    if not isinstance(items, list) or not items:
        raise BadRequest(f"Serve almeno un elemento di {cls.__name__}")
    names = {f.name for f in fields(cls)}
    built = []
    for item in items:
        if not isinstance(item, Mapping):
            raise BadRequest("Elemento non valido")
        data = {k: tuple(v) if isinstance(v, list) else v for k, v in item.items() if k in names}
        try:
            built.append(cls(**data))
        except TypeError:
            raise BadRequest(f"Mancano campi obbligatori in {cls.__name__}") from None
    return built


Route = tuple[str, str, str]
ROUTES: tuple[Route, ...] = (
    # SPEC 003 §8
    ("POST", "/v1/weave/sessions", "open_session"),
    ("GET", "/v1/weave/projects/{id}/head", "head"),
    ("GET", "/v1/weave/projects/{id}/manifest/{rev}", "manifest"),
    ("POST", "/v1/weave/claims", "claim"),
    ("POST", "/v1/weave/claims/{id}/heartbeat", "heartbeat"),
    ("POST", "/v1/weave/transactions", "propose"),
    ("GET", "/v1/weave/transactions/{id}", "transaction"),
    ("POST", "/v1/weave/transactions/{id}/reconcile", "reconcile"),
    ("POST", "/v1/weave/transactions/{id}/verify", "verify"),
    ("POST", "/v1/weave/transactions/{id}/approve", "approve"),
    ("POST", "/v1/weave/transactions/{id}/promote", "promote"),
    ("GET", "/v1/weave/transactions/{id}/receipts/{rid}/log", "receipt_log"),
    ("GET", "/v1/weave/projects/{id}/events", "events"),
    ("GET", "/v1/weave/projects/{id}/diff", "diff"),
    # SPEC 002 §10
    ("POST", "/v1/weave/features", "feature"),
    ("POST", "/v1/weave/tasks/plan", "plan"),
    ("POST", "/v1/weave/agents/select", "plan"),
    ("GET", "/v1/weave/projects/{id}/snapshot", "snapshot"),
    ("GET", "/v1/weave/conflicts", "conflicts"),
    ("POST", "/v1/weave/conflicts/{id}/resolve", "resolve"),
    ("GET", "/v1/weave/audit", "audit"),
    # SPEC 005 §3: il candidato della fusione verificato entra in coda (S10b)
    ("POST", "/v1/weave/fusions/{id}/submit", "fusion_submit"),
)


def _match(pattern: str, path: str) -> dict[str, str] | None:
    want, got = pattern.strip("/").split("/"), path.strip("/").split("/")
    if len(want) != len(got):
        return None
    params: dict[str, str] = {}
    for w, g in zip(want, got):
        if w.startswith("{"):
            if not g:
                return None
            params[w[1:-1]] = g
        elif w != g:
            return None
    return params


class WeaveApi:
    """Facciata delle API v1 sopra un `LiveWorkspace`: istradamento, busta, errori stabili."""

    def __init__(self, workspace: LiveWorkspace, fusion: "FusionDesk | None" = None) -> None:
        self.ws = workspace
        self.fusion = fusion

    # ---- busta ----------------------------------------------------------------
    @staticmethod
    def error_envelope(
        code: str, message: str, *, retryable: bool = False, details: Mapping | None = None,
        correlation_id: str = "",
    ) -> dict:  # fmt: skip
        """La busta d'errore passa dal contratto `WeaveError`: forma e codici sono quelli registrati."""
        stable = code if code in ERROR_CODES else "INTERNAL"
        return WeaveError(
            code=stable,
            message=str(_clean(message)) or "Errore di Weave senza descrizione",
            retryable=bool(retryable),
            details={str(k): _clean(v) for k, v in (details or {}).items()},
            correlation_id=correlation_id or uuid.uuid4().hex,
        ).to_dict()

    def handle(
        self,
        method: str,
        path: str,
        agent: dict,
        *,
        body: Mapping | None = None,
        query: Mapping | None = None,
    ) -> dict:
        """Esegue una richiesta e risponde sempre con la busta; non solleva mai."""
        for verb, pattern, name in ROUTES:
            params = _match(pattern, str(path or "").split("?")[0])
            if params is None or verb != str(method or "").upper():
                continue
            try:
                data = getattr(self, "_" + name)(agent or {}, params, body or {}, query or {})
                # la busta passa dal contratto: dati JSON puri (tuple come liste), forma registrata
                return WeaveResponse(ok=True, data=data).to_dict()
            except LiveError as e:
                error = self.error_envelope(
                    e.code, e.message, retryable=e.retryable, details=e.details,
                    correlation_id=e.correlation_id,
                )  # fmt: skip
                return {"ok": False, "error": error}
            except (BadRequest, weave_assign.AssignError) as e:
                return {"ok": False, "error": self.error_envelope("INVALID_REQUEST", str(e))}
            except Exception:  # noqa: BLE001 - un guasto interno non esce con i suoi dettagli
                error = self.error_envelope("INTERNAL", "Errore interno di Weave: riprova o avvisa")
                return {"ok": False, "error": error}
        error = self.error_envelope("NOT_FOUND", "Rotta di Weave sconosciuta")
        return {"ok": False, "error": error}

    # ---- progetto e sessioni ---------------------------------------------------
    def _open_session(self, agent: dict, _p: dict, body: Mapping, _q: Mapping) -> dict:
        return self.ws.open_session(agent, _text(body, "project_id"), _text(body, "task_id"))

    def _head(self, agent: dict, p: dict, _b: Mapping, _q: Mapping) -> dict:
        self.ws.authorize(agent, f"legge la testa di {p['id']}")
        return {"project_id": p["id"], "head": self.ws.head(p["id"])}

    def _manifest(self, agent: dict, p: dict, _b: Mapping, _q: Mapping) -> dict:
        self.ws.authorize(agent, f"legge il manifesto {p['rev']} di {p['id']}")
        return {"revision": p["rev"], "manifest": self.ws.manifest(p["id"], p["rev"])}

    def _snapshot(self, agent: dict, p: dict, _b: Mapping, _q: Mapping) -> dict:
        self.ws.authorize(agent, f"legge lo snapshot di {p['id']}")
        head = self.ws.head(p["id"])
        return {"project_id": p["id"], "head": head, "manifest": self.ws.manifest(p["id"], head)}

    def _feature(self, agent: dict, _p: dict, body: Mapping, _q: Mapping) -> dict:
        project, spec_id = _text(body, "project_id"), _text(body, "spec_id")
        return self.ws.set_spec(agent, project, spec_id, _text(body, "text"))

    # ---- claim -----------------------------------------------------------------
    def _claim(self, agent: dict, _p: dict, body: Mapping, _q: Mapping) -> dict:
        return self.ws.claim(
            agent, _text(body, "project_id"), _text(body, "resource"), _text(body, "mode"),
            _text(body, "task_id"), ttl=_ttl(body),
        )  # fmt: skip

    def _heartbeat(self, agent: dict, p: dict, body: Mapping, _q: Mapping) -> dict:
        token = body.get("fencing_token")
        if not isinstance(token, int) or isinstance(token, bool):
            raise BadRequest("Manca il fencing_token del claim")
        return self.ws.heartbeat(agent, p["id"], token, ttl=_ttl(body))

    # ---- transazioni -----------------------------------------------------------
    def _propose(self, agent: dict, _p: dict, body: Mapping, _q: Mapping) -> dict:
        def listed(key: str) -> list:
            value = body.get(key) or []
            if not isinstance(value, list):
                raise BadRequest(f"«{key}» deve essere un elenco")
            return value

        return self.ws.propose(
            agent,
            _text(body, "project_id"),
            task_id=_text(body, "task_id"),
            base_revision=_text(body, "base_revision"),
            intent=_text(body, "intent"),
            writes=_writes(body.get("writes")),
            idempotency_key=_text(body, "idempotency_key"),
            reads=listed("reads"),
            tests=listed("tests"),
            spec_id=_text(body, "spec_id", required=False),
            claims=listed("claims"),
            executable=listed("executable"),
        )

    def _transaction(self, agent: dict, p: dict, _b: Mapping, _q: Mapping) -> dict:
        self.ws.authorize(agent, f"legge la transazione {p['id']}")
        data = self.ws.proposal(p["id"])
        return {**data, "receipts": self.ws.receipts(p["id"])}

    def _reconcile(self, agent: dict, p: dict, _b: Mapping, _q: Mapping) -> dict:
        return self.ws.reconcile(agent, p["id"])

    def _verify(self, agent: dict, p: dict, _b: Mapping, _q: Mapping) -> dict:
        return self.ws.verify(agent, p["id"])

    def _approve(self, agent: dict, p: dict, body: Mapping, _q: Mapping) -> dict:
        return self.ws.approve(agent, p["id"], _text(body, "approved_by"))

    def _promote(self, agent: dict, p: dict, body: Mapping, _q: Mapping) -> dict:
        expected = body.get("expected_head")
        if expected is not None and not isinstance(expected, str):
            raise BadRequest("«expected_head» deve essere una revisione")
        return self.ws.promote(agent, p["id"], expected_head=expected or None)

    def _receipt_log(self, agent: dict, p: dict, _b: Mapping, _q: Mapping) -> dict:
        self.ws.authorize(agent, f"legge il log della prova {p['rid']}")
        for receipt in self.ws.receipts(p["id"]):
            if receipt["receipt_id"] == p["rid"]:
                raw = self.ws.blobs.get(receipt["log_sha"]).decode("utf-8", errors="replace")
                text = redact(redact_credentials(raw))
                return {"receipt_id": p["rid"], "log_sha": receipt["log_sha"], "text": text}
        raise LiveError("RECEIPT_MISMATCH", "Prova sconosciuta per questa transazione")

    # ---- eventi, differenze, conflitti, audit ----------------------------------
    def _events(self, agent: dict, p: dict, _b: Mapping, query: Mapping) -> dict:
        self.ws.authorize(agent, f"legge gli eventi di {p['id']}")
        try:
            after = int(query.get("after") or 0)
            limit = min(max(int(query.get("limit") or 500), 1), 500)
        except (TypeError, ValueError):
            raise BadRequest("«after» e «limit» devono essere numeri") from None
        return self.ws.events(p["id"], after=after, limit=limit)

    def _diff(self, agent: dict, p: dict, _b: Mapping, query: Mapping) -> dict:
        self.ws.authorize(agent, f"legge le differenze di {p['id']}")
        to_rev = str(query.get("to") or "") or self.ws.head(p["id"])
        from_rev = _text(query, "from")
        before, after = self.ws.manifest(p["id"], from_rev), self.ws.manifest(p["id"], to_rev)
        changes = []
        for path in sorted(set(before) | set(after)):
            old, new = before.get(path), after.get(path)
            if old == new:
                continue
            change: dict[str, Any] = {
                "path": path,
                "status": "added" if old is None else "deleted" if new is None else "modified",
                "from_sha256": (old or {}).get("sha256"),
                "to_sha256": (new or {}).get("sha256"),
            }
            change.update(self._text_diff(path, old, new))
            changes.append(change)
        return {"from": from_rev, "to": to_rev, "changes": changes}

    def _text_diff(self, path: str, old: Mapping | None, new: Mapping | None) -> dict:
        texts = []
        for entry in (old, new):
            data = self.ws.blobs.get(entry["sha256"]) if entry else b""
            if b"\x00" in data:
                return {"binary": True}
            try:
                texts.append(data.decode("utf-8").splitlines(keepends=True))
            except UnicodeDecodeError:
                return {"binary": True}
        lines = difflib.unified_diff(texts[0], texts[1], f"a/{path}", f"b/{path}")
        text = "".join(lines)
        return {"diff": text[:MAX_DIFF], "truncated": len(text) > MAX_DIFF}

    def _conflicts(self, agent: dict, _p: dict, _b: Mapping, query: Mapping) -> dict:
        project = _text(query, "project_id")
        self.ws.authorize(agent, f"legge i conflitti di {project}")
        return {"conflicts": self.ws.proposals(project, (CONFLICT, STALE))}

    def _resolve(self, agent: dict, p: dict, body: Mapping, _q: Mapping) -> dict:
        action = body.get("action")
        if action == "withdraw":
            return self.ws.cancel(agent, p["id"])
        if action == "retry":
            return self.ws.reconcile(agent, p["id"])
        raise BadRequest("«action» deve essere «withdraw» o «retry»")

    def _audit(self, agent: dict, _p: dict, _b: Mapping, query: Mapping) -> dict:
        project = _text(query, "project_id")
        self.ws.authorize(agent, f"legge il registro delle promozioni di {project}")
        return {"project_id": project, "promotions": self.ws.history(project)}

    # ---- fusione (SPEC 005 §3) -------------------------------------------------
    def _fusion_submit(self, agent: dict, p: dict, _b: Mapping, _q: Mapping) -> dict:
        if self.fusion is None:
            raise LiveError("NOT_FOUND", "Il gate di fusione non e' configurato")
        return self.fusion.submit(agent, p["id"])

    # ---- pianificazione (SPEC 002 §9) -----------------------------------------
    def _plan(self, agent: dict, _p: dict, body: Mapping, _q: Mapping) -> dict:
        mode = body.get("mode")
        if mode not in weave_assign.MODES:
            raise BadRequest("«mode» deve essere manual, auto o mixed")
        self.ws.authorize(agent, f"pianifica i compiti ({mode})")
        tasks = _build(weave_assign.TaskSpec, body.get("tasks"))
        agents = _build(weave_assign.AgentProfile, body.get("agents"))
        explicit = body.get("explicit") or {}
        if not isinstance(explicit, Mapping):
            raise BadRequest("«explicit» deve essere compito -> agente")
        rules = body.get("constraints") or {}
        if not isinstance(rules, Mapping):
            raise BadRequest("«constraints» non valido")
        built = _build(weave_assign.Constraints, [dict(rules)]) if rules else []
        plan = weave_assign.assign(
            mode,
            tasks,
            agents,
            built[0] if built else None,
            {str(k): str(v) for k, v in explicit.items()},
        )
        return asdict(plan)
