"""Blocco dell'avvio: dice se il processo che ha preso una voce della coda e' ancora vivo (MZ4d).

Chi prende una voce scrive accanto ad essa il proprio id di avvio e tiene, finche' il suo
archivio resta aperto, un blocco del sistema operativo su `<base>.avvii/<id>.lock`
(`msvcrt.locking` su Windows, `fcntl.flock` altrove: stesso modo di `vault_key.locked`). Il
sistema operativo libera il blocco quando il processo muore, anche di colpo: se il blocco e'
libero, la voce e' di un processo che non c'e' piu'. Il blocco vale fra processi e fra due
archivi dello stesso processo (ogni `open()` ha il suo).
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

if sys.platform == "win32":
    import msvcrt

    def _prova(fd: int) -> bool:
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def _libera(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _prova(fd: int) -> bool:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True

    def _libera(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


class BloccoAvvio:
    """L'id di avvio di questo archivio e il suo blocco, preso alla prima voce presa."""

    def __init__(self, cartella: Path | None) -> None:
        self.id = uuid.uuid4().hex
        self._cartella = cartella
        self._fd: int | None = None

    def _file(self, avvio: str) -> Path | None:
        if self._cartella is None or not avvio or not avvio.isalnum():
            return None
        return self._cartella / (avvio + ".lock")

    def tieni(self) -> bool:
        """Prende il blocco di questo avvio (una volta sola); vero se l'id vale come prova.

        Senza cartella (archivio in memoria) l'id vale solo dentro questo processo. Se il
        blocco non si prende, falso: chi scrive la voce non mette l'id, e la voce si giudica
        dal battito come prima, invece di sembrare morta.
        """
        file = self._file(self.id)
        if file is None or self._fd is not None:
            return True
        try:
            file.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(file), os.O_CREAT | os.O_RDWR, 0o600)
        except OSError:
            return False
        if not _prova(fd):
            os.close(fd)
            return False
        self._fd = fd
        return True

    def vivo(self, avvio: str) -> bool | None:
        """Vero se l'avvio tiene ancora il blocco, falso se e' morto, None se non si sa."""
        if avvio == self.id:
            return True
        file = self._file(avvio)
        if file is None:
            return None
        if not file.exists():
            return False
        try:
            fd = os.open(str(file), os.O_RDWR)
        except OSError:
            return None if file.exists() else False
        try:
            if not _prova(fd):
                return True
            _libera(fd)
        finally:
            os.close(fd)
        try:
            file.unlink()  # il processo e' morto senza pulire: si toglie il file rimasto
        except OSError:
            pass
        return False

    def chiudi(self) -> None:
        """Libera il blocco e toglie il file; ripetibile."""
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            _libera(fd)
        except OSError:
            pass
        finally:
            os.close(fd)
        file = self._file(self.id)
        if file is not None:
            try:
                file.unlink()
            except OSError:
                pass


def cartella_per(percorso_base: str) -> Path | None:
    """La cartella dei blocchi accanto all'archivio; None per un archivio in memoria."""
    if not percorso_base:
        return None
    base = Path(percorso_base)
    return base.with_name(base.name + ".avvii")


__all__ = ["BloccoAvvio", "cartella_per"]
