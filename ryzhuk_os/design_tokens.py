"""I design token: lo stile visivo della piattaforma, riusabile e verificato.

Un preset di token raggruppa colori, font, spaziature e raggio degli angoli:
lo Creative Studio li elenca, li valida e li riusa come punto di partenza
per le varianti. Un token non valido non entra in produzione.
"""

from __future__ import annotations

import copy
import re

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

REQUIRED_COLORS = ("primary", "background", "text")

# nome -> preset
PRESETS: dict[str, dict] = {
    "chiaro": {
        "name": "Chiaro",
        "colors": {"primary": "#2563eb", "background": "#ffffff", "text": "#111827"},
        "font": "sans-serif",
        "spacing": 8,
        "radius": 6,
    },
    "scuro": {
        "name": "Scuro",
        "colors": {"primary": "#60a5fa", "background": "#0b1220", "text": "#f3f4f6"},
        "font": "sans-serif",
        "spacing": 8,
        "radius": 6,
    },
    "brand": {
        "name": "Brand Ryzhuk",
        "colors": {"primary": "#7c3aed", "background": "#faf5ff", "text": "#1e1b4b"},
        "font": "sans-serif",
        "spacing": 10,
        "radius": 10,
    },
}


def validate_tokens(tokens: dict) -> tuple[str, ...]:
    """I problemi di un preset: vuoto significa pronto per l'uso."""
    problems: list[str] = []
    if not (tokens.get("name") or "").strip():
        problems.append("manca name")
    colors = tokens.get("colors") or {}
    if not isinstance(colors, dict):
        problems.append("colors deve essere un oggetto")
        return tuple(problems)
    for key in REQUIRED_COLORS:
        value = colors.get(key) or ""
        if not _HEX.match(str(value)):
            problems.append(f"il colore {key} deve essere esadecimale (#rrggbb)")
    if not (tokens.get("font") or "").strip():
        problems.append("manca font")
    spacing = tokens.get("spacing")
    if not isinstance(spacing, int) or spacing <= 0:
        problems.append("spacing deve essere un intero positivo")
    radius = tokens.get("radius", 0)
    if not isinstance(radius, int) or radius < 0:
        problems.append("radius deve essere un intero non negativo")
    return tuple(problems)


def list_presets() -> list[dict]:
    """I preset pronti, già validati."""
    return [copy.deepcopy(preset) for preset in PRESETS.values()]


def get_preset(name: str) -> dict | None:
    """Il preset per nome, o None se non esiste. Una copia: chi lo riceve non tocca il catalogo."""
    preset = PRESETS.get(name)
    return copy.deepcopy(preset) if preset else None
