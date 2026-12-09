"""Canali e post di bacheca, con la regola di visibilita' nel prompt (S12).

Spec «Plancia della squadra», sez. 4 (tabella privacy per canale) e sez. 9.
«Vede» = il testo entra nel contesto (prompt) di quell'agente. Il capo umano
vede tutto nella plancia (eventi solo al suo browser), non in un prompt: per lui
`visible_to` risponde no. La regola e' deny-by-default: un canale, un ruolo o
un valore che non e' previsto qui non vede niente.

Solo `context_builder.board_block` chiama `visible_to` per costruire un prompt
(`tests/test_architecture_context.py`). Non si esporta da `contracts/__init__.py`.
"""

# Idea da camel-ai/camel/camel/societies/workforce/task_channel.py (Apache-2.0, c52c11c):
# post con autore e destinatario su un canale, letti solo da chi e' indicato.
# Idea da mcp_agent_mail (564ec94, licenza non dichiarata: solo l'idea, nessuna copia):
# la visibilita' decisa per destinatario, non per chi interroga.

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError

# L'autore dei post scritti dal capo umano. Non e' un agente: non riceve prompt.
OWNER_ID = "owner"

EMPTY_TEXT = "un post di bacheca ha bisogno di un testo"
NO_AUTHOR = "un post di bacheca ha bisogno di un autore"
NO_SQUAD = "un post di bacheca appartiene a una squadra"
UNKNOWN_CHANNEL = "canale di bacheca sconosciuto"
UNKNOWN_KIND = "tipo di post sconosciuto: stato, domanda, risultato o decisione"
COMMON_NEEDS_KIND = "un post della bacheca comune ha un tipo: stato, domanda, risultato o decisione"
NEEDS_AGENT = "questo canale nomina l'agente a cui appartiene la bacheca o l'incarico"
OWNER_BOARD_AUTHOR = "nella bacheca privata verso il capo scrivono solo l'agente e il capo"
UNKNOWN_STATE = "stato del post sconosciuto: aperto, fissato o archiviato"
ONLY_COMMON_MODERATED = "si moderano solo i post della bacheca comune"
ONLY_LEAD_MODERATES = "la bacheca comune la moderano il capo-squadra e il capo"


class Channel(str, Enum):
    CHAT = "chat"
    PRIVATE_TO_OWNER = "private_to_owner"
    PRIVATE_TO_LEAD = "private_to_lead"
    COMMON = "common"
    ASSIGNMENT = "assignment"
    HANDOFF = "handoff"


class PostKind(str, Enum):
    STATO = "stato"
    DOMANDA = "domanda"
    RISULTATO = "risultato"
    DECISIONE = "decisione"


class PostState(str, Enum):
    OPEN = "open"
    PINNED = "pinned"
    ARCHIVED = "archived"


# Canali che nominano l'agente a cui appartengono (bacheca privata, incarico, destinatario).
_NEEDS_AGENT = {
    Channel.PRIVATE_TO_OWNER,
    Channel.PRIVATE_TO_LEAD,
    Channel.ASSIGNMENT,
    Channel.HANDOFF,
}


def _enum(kind, value, message):
    if isinstance(value, kind):
        return value
    try:
        return kind(str(value or ""))
    except ValueError:
        raise ContractValidationError(message) from None


def _clean(value) -> str:
    return str(value or "").strip()


@dataclass(frozen=True)
class BoardPost:
    """Un messaggio su un canale della squadra.

    `agent_id` e' l'agente a cui appartiene la bacheca privata, l'assegnatario
    dell'incarico o il destinatario del passaggio di consegne; vuoto per chat e
    bacheca comune. `kind` e' obbligatorio solo nella bacheca comune.
    """

    channel: Channel
    author_id: str
    squad_id: str
    text: str
    agent_id: str = ""
    kind: str = ""
    state: PostState = PostState.OPEN
    event_id: str = ""
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "board-post"

    def __post_init__(self):
        object.__setattr__(self, "channel", _enum(Channel, self.channel, UNKNOWN_CHANNEL))
        object.__setattr__(self, "state", _enum(PostState, self.state, UNKNOWN_STATE))
        kind = self.kind.value if isinstance(self.kind, PostKind) else _clean(self.kind)
        object.__setattr__(self, "kind", kind)
        for name in ("author_id", "squad_id", "agent_id", "event_id"):
            object.__setattr__(self, name, _clean(getattr(self, name)))
        if not self.author_id:
            raise ContractValidationError(NO_AUTHOR)
        if not self.squad_id:
            raise ContractValidationError(NO_SQUAD)
        if not (self.text or "").strip():
            raise ContractValidationError(EMPTY_TEXT)
        if kind:
            _enum(PostKind, kind, UNKNOWN_KIND)
        elif self.channel is Channel.COMMON:
            raise ContractValidationError(COMMON_NEEDS_KIND)
        if self.channel in _NEEDS_AGENT and not self.agent_id:
            raise ContractValidationError(NEEDS_AGENT)
        if self.channel is Channel.PRIVATE_TO_OWNER and self.author_id not in (
            self.agent_id,
            OWNER_ID,
        ):
            raise ContractValidationError(OWNER_BOARD_AUTHOR)

    def to_dict(self) -> dict:
        return {
            "channel": self.channel.value,
            "authorId": self.author_id,
            "squadId": self.squad_id,
            "agentId": self.agent_id,
            "kind": self.kind,
            "text": self.text,
            "state": self.state.value,
            "eventId": self.event_id,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BoardPost":
        data = data if isinstance(data, dict) else {}
        return cls(
            channel=_enum(Channel, data.get("channel"), UNKNOWN_CHANNEL),
            author_id=str(data.get("authorId") or ""),
            squad_id=str(data.get("squadId") or ""),
            agent_id=str(data.get("agentId") or ""),
            kind=str(data.get("kind") or ""),
            text=str(data.get("text") or ""),
            state=_enum(PostState, data.get("state") or "open", UNKNOWN_STATE),
            event_id=str(data.get("eventId") or ""),
            schema_version=str(data.get("schemaVersion") or "1.0"),
        )


def visible_to(post, agent_id: str, lead_id: str, *, squad_id: str) -> bool:
    """Vero se il testo di `post` puo' entrare nel prompt dell'agente `agent_id`.

    `squad_id` e `lead_id` sono la squadra dell'agente che legge e il suo
    capo-squadra. Tutto cio' che non e' previsto dalla tabella privacy e' no.
    """
    if not isinstance(post, BoardPost):
        return False
    reader, lead, squad = _clean(agent_id), _clean(lead_id), _clean(squad_id)
    if not reader or reader == OWNER_ID or not squad or post.squad_id != squad:
        return False
    is_lead = bool(lead) and reader == lead
    channel = post.channel
    if channel is Channel.CHAT:
        return is_lead
    if channel is Channel.PRIVATE_TO_OWNER:
        return reader == post.agent_id
    if channel is Channel.PRIVATE_TO_LEAD:
        # Scrivono solo l'agente, il suo capo-squadra e il capo: un altro autore non vede nessuno.
        if not lead or post.author_id not in (post.agent_id, lead, OWNER_ID):
            return False
        return reader == post.agent_id or is_lead
    if channel is Channel.COMMON:
        return True
    if channel is Channel.ASSIGNMENT:
        return reader == post.agent_id or is_lead
    if channel is Channel.HANDOFF:
        return reader in (post.agent_id, post.author_id) or is_lead
    return False


def moderate(post: BoardPost, actor_id: str, lead_id: str, state: PostState) -> BoardPost:
    """Il capo-squadra (o il capo) fissa, archivia o riapre un post della bacheca comune."""
    if post.channel is not Channel.COMMON:
        raise ContractValidationError(ONLY_COMMON_MODERATED)
    actor, lead = _clean(actor_id), _clean(lead_id)
    if not actor or not (actor == OWNER_ID or (lead and actor == lead)):
        raise ContractValidationError(ONLY_LEAD_MODERATES)
    return replace(post, state=_enum(PostState, state, UNKNOWN_STATE))


register_contract(BoardPost.CONTRACT_TYPE, "1.0", BoardPost)
