"""La shell adattiva: profilo layout, densità e navigazione con deep link.

Le modalità operative sono viste sullo stesso stato condiviso, non data store
separati. Un layout corrotto o un monitor mancante vengono normalizzati a un
profilo valido. La navigazione ha back/forward e breadcrumb.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

from ryzhuk_os.contracts.codec import register_contract
from ryzhuk_os.contracts.common import ContractValidationError, require_text

MODES = (
    "focus",
    "builder",
    "mission",
    "office",
    "observatory",
    "forensic",
    "lab",
    "simulation",
    "emergency",
)
DENSITIES = ("comfortable", "compact", "technical")
DETAILS = ("simple", "advanced", "technical", "forensic")


@dataclass(frozen=True)
class LayoutProfile:
    id: str
    mode: str = "focus"
    density: str = "comfortable"
    detail: str = "simple"
    active_view: str = "home"
    panel_sizes: dict = field(default_factory=dict)
    monitors: tuple[str, ...] = ()
    schema_version: str = "1.0"
    CONTRACT_TYPE: ClassVar[str] = "layout-profile"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        if self.mode not in MODES:
            raise ContractValidationError("unknown mode: " + self.mode)
        if self.density not in DENSITIES:
            raise ContractValidationError("unknown density: " + self.density)
        if self.detail not in DETAILS:
            raise ContractValidationError("unknown detail level: " + self.detail)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "mode": self.mode,
            "density": self.density,
            "detail": self.detail,
            "activeView": self.active_view,
            "panelSizes": self.panel_sizes,
            "monitors": list(self.monitors),
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "LayoutProfile":
        return cls(
            id=str(data.get("id", "")),
            mode=str(data.get("mode", "focus")),
            density=str(data.get("density", "comfortable")),
            detail=str(data.get("detail", "simple")),
            active_view=str(data.get("activeView", "home")),
            panel_sizes=dict(data.get("panelSizes", {})),
            monitors=tuple(data.get("monitors", ())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(LayoutProfile.CONTRACT_TYPE, "1.0", LayoutProfile)


def density_for(width: int) -> str:
    """Finestre piccole passano automaticamente a una densità compatta."""
    if width < 720:
        return "compact"
    if width < 1280:
        return "comfortable"
    return "technical"


def normalize_layout(
    data: dict, available_monitors: tuple[str, ...], profile_id: str = "default"
) -> LayoutProfile:
    """Carica un profilo corrotto (dict) e lo riporta a un contratto valido."""
    raw_mode = data.get("mode")
    mode = raw_mode if isinstance(raw_mode, str) and raw_mode in MODES else "focus"
    raw_density = data.get("density")
    density = (
        raw_density
        if isinstance(raw_density, str) and raw_density in DENSITIES
        else "comfortable"
    )
    raw_detail = data.get("detail")
    detail = (
        raw_detail
        if isinstance(raw_detail, str) and raw_detail in DETAILS
        else "simple"
    )
    monitors = tuple(m for m in data.get("monitors", ()) if m in available_monitors)
    if not monitors and available_monitors:
        monitors = (available_monitors[0],)
    return LayoutProfile(
        id=profile_id,
        mode=mode,
        density=density,
        detail=detail,
        active_view=str(data.get("activeView", "home")),
        panel_sizes=dict(data.get("panelSizes", {})),
        monitors=monitors,
    )


def resolve_route(route: str) -> tuple[str, str]:
    """Da un deep link '#/sezione/pagina' a (sezione, pagina), con fallback home."""
    path = (route or "").strip().lstrip("#/")
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 2:
        return parts[0], parts[1]
    if len(parts) == 1:
        return parts[0], ""
    return "home", "oggi"


class NavigationState:
    """Navigazione con breadcrumb, back e forward."""

    def __init__(self) -> None:
        self._history: list[str] = []
        self._index = -1
        self._breadcrumbs: list[str] = []

    def go(self, section: str, page: str = "") -> str:
        key = section + "/" + page if page else section
        self._history = self._history[: self._index + 1]
        self._history.append(key)
        self._index = len(self._history) - 1
        self._breadcrumbs = self._breadcrumbs + [key]
        return key

    def back(self) -> str | None:
        if self._index > 0:
            self._index -= 1
            return self._history[self._index]
        return None

    def forward(self) -> str | None:
        if self._index < len(self._history) - 1:
            self._index += 1
            return self._history[self._index]
        return None

    def current(self) -> str | None:
        return self._history[self._index] if self._index >= 0 else None

    def breadcrumbs(self) -> tuple[str, ...]:
        return tuple(self._breadcrumbs)
