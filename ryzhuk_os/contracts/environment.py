"""Contratto `Environment` (spec ambienti e sessioni, sezione 3).

Un ambiente di lavoro: cartella, worktree, recinto o contenitore, strumenti, nomi dei segreti
del broker (mai valori), rete e stato. La tabella degli stati e' qui; ogni passaggio fuori
tabella alza `InvalidTransition`. Il modulo non entra in `contracts/__init__.py`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, ClassVar

from .campi import (
    Contratto,
    InvalidTransition,
    check_transition,
    errore,
    imposta,
    intero,
    opzionale,
    scelta,
    testi,
    testo,
)
from .codec import register_contract

__all__ = [
    "ENV_TRANSITIONS",
    "SCHEMA_VERSION",
    "ContainerSpec",
    "EnvState",
    "Environment",
    "Isolation",
    "InvalidTransition",
    "Network",
    "check_transition",
]

SCHEMA_VERSION = 1

# Riferimento a un segreto: l'id della credenziale nel broker (`Store.add_credential`, `_id`:
# 12 esadecimali minuscoli). Formato ammesso, non lista nera: nessun valore di segreto noto
# ha questa forma, e i valori non passano mai di qui.
SECRET_REF = re.compile(r"[0-9a-f]{12}")
ENV_NAME = re.compile(r"^[A-Z_][A-Z0-9_]*$")


class Isolation(str, Enum):
    ENCLOSURE = "enclosure"
    CONTAINER = "container"


class Network(str, Enum):
    NONE = "none"
    ALLOWLIST = "allowlist"


class EnvState(str, Enum):
    CREATING = "creating"
    READY = "ready"
    IN_USE = "in_use"
    BROKEN = "broken"
    ARCHIVED = "archived"
    DELETED = "deleted"


ENV_TRANSITIONS: dict[EnvState, frozenset[EnvState]] = {
    EnvState.CREATING: frozenset({EnvState.READY, EnvState.BROKEN}),
    EnvState.READY: frozenset({EnvState.IN_USE, EnvState.BROKEN, EnvState.ARCHIVED}),
    EnvState.IN_USE: frozenset({EnvState.READY, EnvState.BROKEN}),
    EnvState.BROKEN: frozenset({EnvState.ARCHIVED}),
    EnvState.ARCHIVED: frozenset({EnvState.DELETED}),
    EnvState.DELETED: frozenset(),
}


def _secret_refs(valori: Any) -> tuple[str, ...]:
    nomi = testi("secretRefs", valori)
    # il controllo guarda il valore grezzo: `testi` toglie gli spazi, lo schema no
    for grezzo in valori or ():
        if not isinstance(grezzo, str) or not SECRET_REF.fullmatch(grezzo):
            raise errore(
                "secretRefs: servono solo id di segreti del broker (12 caratteri"
                " esadecimali), mai valori"
            )
    return nomi


@dataclass(frozen=True)
class ContainerSpec(Contratto):
    """Sottoinsieme del formato `devcontainer.json` (solo il formato, nessuna CLI)."""

    image: str
    mounts: tuple[str, ...] = ()
    container_env: tuple[str, ...] = ()
    forward_ports: tuple[int, ...] = ()
    post_create_command: str = ""

    def __post_init__(self) -> None:
        imposta(self, "image", testo("image", self.image))
        imposta(self, "mounts", testi("mounts", self.mounts))
        nomi = testi("containerEnv", self.container_env)
        for nome in nomi:
            if not ENV_NAME.match(nome):
                raise errore("containerEnv: servono solo nomi di variabili, mai valori")
        imposta(self, "container_env", nomi)
        porte = self.forward_ports
        if porte is None:
            porte = ()
        if isinstance(porte, (str, bytes)) or not isinstance(porte, (tuple, list)):
            raise errore("forwardPorts: serve un elenco")
        imposta(self, "forward_ports", tuple(intero("forwardPorts", p, 1, 65535) for p in porte))
        imposta(
            self,
            "post_create_command",
            opzionale("postCreateCommand", self.post_create_command),
        )


@dataclass(frozen=True)
class Environment(Contratto):
    CONTRACT_TYPE: ClassVar[str] = "environment"

    env_id: str
    name: str
    root: str
    project_id: str = ""
    worktree_path: str = ""
    branch: str = ""
    base_ref: str = ""
    isolation: Isolation = Isolation.CONTAINER
    container_spec: ContainerSpec | None = None
    tools: tuple[str, ...] = ()
    secret_refs: tuple[str, ...] = ()
    capabilities: tuple[str, ...] = ()
    network: Network = Network.NONE
    state: EnvState = EnvState.CREATING
    created_at: str = ""
    updated_at: str = ""
    fingerprint: str = ""
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        for nome in ("env_id", "name", "root"):
            imposta(self, nome, testo(nome, getattr(self, nome)))
        for nome in (
            "project_id",
            "worktree_path",
            "branch",
            "base_ref",
            "created_at",
            "updated_at",
            "fingerprint",
        ):
            imposta(self, nome, opzionale(nome, getattr(self, nome)))
        imposta(self, "isolation", scelta(Isolation, "isolation", self.isolation))
        imposta(self, "network", scelta(Network, "network", self.network))
        imposta(self, "state", scelta(EnvState, "state", self.state))
        spec = self.container_spec
        if isinstance(spec, dict):
            spec = ContainerSpec.from_dict(spec)
        if spec is not None and not isinstance(spec, ContainerSpec):
            raise errore("containerSpec: serve un oggetto o nulla")
        imposta(self, "container_spec", spec)
        imposta(self, "tools", testi("tools", self.tools))
        imposta(self, "capabilities", testi("capabilities", self.capabilities))
        imposta(self, "secret_refs", _secret_refs(self.secret_refs))


register_contract(Environment.CONTRACT_TYPE, str(SCHEMA_VERSION), Environment)
