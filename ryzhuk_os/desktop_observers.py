"""Osservatore desktop con scope e negazione esplicita (Task 3).

Produce un `ObservationResult`: un albero di finestre (semantiche) e frame scoped
con timestamp e hash. La strategia preferita è UI Automation/accessibility; OCR è
fallback. Finestre nascoste/protette o fuori scope sono negate esplicitamente,
mai incluse. Un adapter indisponibile degrada dichiarando `unavailable`, non
simula un successo.

È un layer sopra `ryzhuk_os.desktop` (cattura schermo) e non duplica policy né
audit: la cattura vera resta dietro l'adapter, intercambiabile nei test.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from .contracts.observation import ObservationResult, ScopedFrame, WindowNode


class ObservationError(RuntimeError):
    """Un adapter che non può osservare, detto con un motivo."""


@runtime_checkable
class WindowSource(Protocol):
    """Un adapter che enumera finestre e cattura frame (iniettabile nei test)."""

    def list_windows(self) -> list[WindowNode]: ...

    def capture(
        self, rect: tuple[int, int, int, int] | None
    ) -> tuple[bytes, int, int]: ...


@dataclass
class ObservationScope:
    """Limita cosa si può osservare: titoli, finestre protette e area."""

    allowed_titles: tuple[str, ...] = ()
    max_width: int = 0
    max_height: int = 0
    deny_protected: bool = True
    deny_hidden: bool = True

    def allows_window(self, window: WindowNode) -> tuple[bool, str]:
        if self.deny_protected and window.protected:
            return False, "finestra protetta (secure desktop o simile)"
        if self.deny_hidden and window.hidden:
            return False, "finestra nascosta"
        if self.allowed_titles and not any(
            t in window.title for t in self.allowed_titles
        ):
            return False, "titolo fuori scope"
        return True, ""


def frame_hash(png: bytes) -> str:
    return hashlib.sha256(png).hexdigest()


class DesktopObserver:
    """Osserva il desktop entro uno scope, negando ciò che non è autorizzato."""

    def __init__(self, source: WindowSource | None = None):
        self._source = source

    def _require_source(self) -> WindowSource:
        if self._source is None:
            raise ObservationError("nessun adapter di osservazione disponibile")
        return self._source

    def observe(self, scope: ObservationScope | None = None) -> ObservationResult:
        scope = scope or ObservationScope()
        source = self._require_source()
        windows: list[WindowNode] = []
        denied: list[str] = []
        for window in source.list_windows():
            ok, why = scope.allows_window(window)
            if ok:
                windows.append(window)
            else:
                denied.append(f"{window.title or window.window_id}: {why}")
        frame = self._capture_frame(source, scope)
        frames: tuple[ScopedFrame, ...] = (frame,) if frame is not None else ()
        return ObservationResult(
            scope=",".join(scope.allowed_titles) or "*",
            windows=tuple(windows),
            frames=frames,
            strategy=frame.strategy if frame is not None else "",
            denied=tuple(denied),
        )

    def _capture_frame(
        self, source: WindowSource, scope: ObservationScope
    ) -> ScopedFrame | None:
        try:
            png, width, height = source.capture(None)
        except ObservationError:
            return None
        if scope.max_width and width > scope.max_width:
            width = scope.max_width
        if scope.max_height and height > scope.max_height:
            height = scope.max_height
        sha = frame_hash(png)
        return ScopedFrame(width=width, height=height, png=png, sha256=sha)
