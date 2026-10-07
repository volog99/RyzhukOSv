"""Integrazione con gli strumenti dell utente: editor con anteprima, backup, undo e approvazione.

Il mandato chiede editor, librerie e automazioni con anteprima, undo, backup e
approvazione esplicita per le azioni rischiose. L editor lavora dentro la radice
del progetto, salva sempre una copia di backup e registra ogni modifica per
poterla annullare; cancellazioni ed esecuzioni vogliono un consenso esplicito.
"""

from __future__ import annotations

from pathlib import Path

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.worktree import confined_path

RISKY_OPERATIONS = ("delete-file", "execute-command", "install-package")


def is_risky(operation: str) -> bool:
    return operation in RISKY_OPERATIONS


class EditEngine:
    """Un editor confinato al progetto, con anteprima, backup, undo e approvazioni."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._undo: list[tuple[Path, str]] = []

    def _resolve(self, path: str | Path) -> Path:
        try:
            return confined_path(self.root, str(path))
        except ValueError as error:
            raise ContractValidationError(
                "edits are confined to the project root"
            ) from error

    def read(self, path: str | Path) -> str:
        target = self._resolve(path)
        return target.read_text(encoding="utf-8") if target.exists() else ""

    def preview_edit(self, path: str | Path, old_text: str, new_text: str) -> str:
        """Il contenuto che risulterebbe, senza scrivere nulla."""
        current = self.read(path)
        if old_text not in current:
            raise ContractValidationError("the target text is missing from the file")
        return current.replace(old_text, new_text, 1)

    def apply_edit(self, path: str | Path, old_text: str, new_text: str) -> str:
        """Applica con backup e undo: restituisce il contenuto scritto."""
        target = self._resolve(path)
        current = self.read(path)
        if old_text not in current:
            raise ContractValidationError("the target text is missing from the file")
        after = current.replace(old_text, new_text, 1)
        if target.exists():
            backup = target.with_suffix(target.suffix + ".bak")
            backup.write_text(current, encoding="utf-8")
        target.write_text(after, encoding="utf-8")
        self._undo.append((target, current))
        return after

    def undo(self) -> tuple[str, ...]:
        """Annulla l ultima modifica, ripristinando il contenuto precedente."""
        if not self._undo:
            return ()
        target, previous = self._undo.pop()
        target.write_text(previous, encoding="utf-8")
        return (str(target),)

    def delete_file(self, path: str | Path, *, approved: bool = False) -> None:
        if not approved:
            raise ContractValidationError("delete-file requires explicit approval")
        target = self._resolve(path)
        if target.exists():
            target.unlink()

    def execute(self, command: str, *, approved: bool = False) -> str:
        """Le esecuzioni sono rischiose: si registrano solo dopo l approvazione."""
        if not approved:
            raise ContractValidationError("execute-command requires explicit approval")
        if not command.strip():
            raise ContractValidationError("a command must not be empty")
        return command
