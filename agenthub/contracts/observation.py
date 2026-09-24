"""Contratto di osservazione desktop (Task 3).

Un'osservazione produce un albero di finestre e controlli semantici più uno o
più frame scoped, ognuno con timestamp e hash. La strategia preferita è UI
Automation/accessibility; OCR è fallback e le coordinate l'ultima risorsa.
Finestre nascoste, protette o fuori scope vengono negate in modo esplicito.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, utc_now


class ObservationStrategy(str):
    UIA = "uia"
    ACCESSIBILITY = "accessibility"
    OCR = "ocr"
    SCREEN = "screen"


STRATEGY_PRIORITY = (
    ObservationStrategy.UIA,
    ObservationStrategy.ACCESSIBILITY,
    ObservationStrategy.OCR,
    ObservationStrategy.SCREEN,
)


@dataclass(frozen=True)
class WindowNode:
    title: str
    window_id: str = ""
    pid: int = 0
    minimized: bool = False
    hidden: bool = False
    protected: bool = False
    rect: tuple[int, int, int, int] = (0, 0, 0, 0)  # x, y, w, h
    children: tuple["WindowNode", ...] = ()
    controls: tuple[dict, ...] = ()


@dataclass(frozen=True)
class ScopedFrame:
    """Una cattura entro uno scope autorizzato, con prova (hash + tempo)."""

    width: int
    height: int
    png: bytes
    timestamp: str = field(default_factory=utc_now)
    sha256: str = ""
    strategy: str = ObservationStrategy.SCREEN

    def __post_init__(self):
        if self.width <= 0 or self.height <= 0:
            raise ContractValidationError("frame dimensions must be positive")


@dataclass(frozen=True)
class ObservationResult:
    scope: str
    windows: tuple[WindowNode, ...]
    frames: tuple[ScopedFrame, ...]
    strategy: str = ObservationStrategy.UIA
    observed_at: str = field(default_factory=utc_now)
    denied: tuple[str, ...] = ()
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "desktop-observation"

    def to_dict(self) -> dict:
        return {
            "scope": self.scope,
            "windows": [_window_to_dict(w) for w in self.windows],
            "frames": [
                {
                    "width": f.width,
                    "height": f.height,
                    "png": _b64(f.png),
                    "timestamp": f.timestamp,
                    "sha256": f.sha256,
                    "strategy": f.strategy,
                }
                for f in self.frames
            ],
            "strategy": self.strategy,
            "observedAt": self.observed_at,
            "denied": list(self.denied),
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ObservationResult":
        return cls(
            scope=str(data.get("scope", "")),
            windows=tuple(_window_from_dict(w) for w in data.get("windows", ())),
            frames=tuple(
                ScopedFrame(
                    width=int(f.get("width", 0)),
                    height=int(f.get("height", 0)),
                    png=_unb64(str(f.get("png", ""))),
                    timestamp=str(f.get("timestamp", "")),
                    sha256=str(f.get("sha256", "")),
                    strategy=str(f.get("strategy", ObservationStrategy.SCREEN)),
                )
                for f in data.get("frames", ())
            ),
            strategy=str(data.get("strategy", ObservationStrategy.UIA)),
            observed_at=str(data.get("observedAt", utc_now())),
            denied=tuple(data.get("denied", ())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


def _window_to_dict(window: WindowNode) -> dict:
    return {
        "title": window.title,
        "windowId": window.window_id,
        "pid": window.pid,
        "minimized": window.minimized,
        "hidden": window.hidden,
        "protected": window.protected,
        "rect": list(window.rect),
        "children": [_window_to_dict(c) for c in window.children],
        "controls": list(window.controls),
    }


def _window_from_dict(data: dict) -> WindowNode:
    raw_rect = data.get("rect", (0, 0, 0, 0))
    if isinstance(raw_rect, (list, tuple)) and len(raw_rect) == 4:
        rect: tuple[int, int, int, int] = (
            int(raw_rect[0]),
            int(raw_rect[1]),
            int(raw_rect[2]),
            int(raw_rect[3]),
        )
    else:
        rect = (0, 0, 0, 0)
    return WindowNode(
        title=str(data.get("title", "")),
        window_id=str(data.get("windowId", "")),
        pid=int(data.get("pid", 0)),
        minimized=bool(data.get("minimized", False)),
        hidden=bool(data.get("hidden", False)),
        protected=bool(data.get("protected", False)),
        rect=rect,
        children=tuple(_window_from_dict(c) for c in data.get("children", ())),
        controls=tuple(data.get("controls", ())),
    )


def _b64(raw: bytes) -> str:
    import base64

    return base64.b64encode(raw).decode("ascii")


def _unb64(encoded: str) -> bytes:
    import base64

    try:
        return base64.b64decode(encoded)
    except Exception:
        return b""


register_contract(ObservationResult.CONTRACT_TYPE, "1.0", ObservationResult)
