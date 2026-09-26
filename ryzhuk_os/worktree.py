"""Worktree per task: un'area di lavoro isolata con confini di percorso.

La sezione 5.6 della specifica assegna a ogni esecuzione capacita' temporanee e
minime, con un worktree per task. Qui vive il recinto del filesystem: nessun
percorso puo' uscire dalla radice del worktree (nemmeno con `..` o un percorso
assoluto) e ogni capacita' — lettura, scrittura, esecuzione, rete — e'
dichiarata e verificata prima dell'uso.
"""

from __future__ import annotations

import os
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path


class PathEscapeError(ValueError):
    """Un percorso tenta di uscire dal worktree: viene rifiutato."""


def confined_path(root: Path, relative: str) -> Path:
    """Riduce un percorso dentro una radice, rifiutando `..`, assoluti e prefissi ambigui.

    Il confronto usa il suffisso `os.sep`, cosi' una radice `/proj` non accetta
    `/project` come se fosse al suo interno.
    """
    candidate = (root / relative).resolve()
    root_str = str(root)
    candidate_str = str(candidate)
    if candidate_str != root_str and not candidate_str.startswith(root_str + os.sep):
        raise PathEscapeError(relative)
    return candidate


@dataclass(frozen=True)
class Worktree:
    root: Path
    task_id: str
    allowed_capabilities: tuple[str, ...] = ("read", "write")
    network: bool = False

    @classmethod
    def create(
        cls,
        base: Path,
        task_id: str = "",
        allowed_capabilities: tuple[str, ...] = (),
        network: bool = False,
    ) -> "Worktree":
        task_id = task_id or uuid.uuid4().hex[:12]
        root = (base / task_id).resolve()
        root.mkdir(parents=True, exist_ok=True)
        capabilities = allowed_capabilities or ("read", "write")
        return cls(
            root=root,
            task_id=task_id,
            allowed_capabilities=tuple(capabilities),
            network=network,
        )

    def allow(self, capability: str) -> bool:
        if capability == "network":
            return self.network
        return capability in self.allowed_capabilities

    def require(self, capability: str) -> None:
        if not self.allow(capability):
            raise PermissionError("capability not allowed: " + capability)

    def resolve(self, relative: str) -> Path:
        """Riduce un percorso al worktree e rifiuta ogni tentativo di uscita."""
        return confined_path(self.root, relative)

    def write_text(self, relative: str, text: str) -> Path:
        self.require("write")
        path = self.resolve(relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def read_text(self, relative: str) -> str:
        self.require("read")
        return self.resolve(relative).read_text(encoding="utf-8")

    def exists(self, relative: str) -> bool:
        return self.resolve(relative).exists()

    def list(self, relative: str = "") -> list[str]:
        self.require("read")
        base = self.resolve(relative)
        if not base.is_dir():
            return []
        return sorted(path.name for path in base.iterdir())

    def destroy(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)
