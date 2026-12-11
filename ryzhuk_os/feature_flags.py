"""Feature flag: capacita' che si accendono e spengono senza riscrivere il codice.

Un flag e' una manopola con un default: il proprietario la accende o la spegne
senza toccare il codice, e puo' sempre tornare al default (rollback). Un flag
sconosciuto vale spento (fail-closed), cosi' una versione nuova che nomina un
flag che una vecchia non conosce non si rompe: la compatibilita' in avanti e'
un default, non un errore.

I flag del Pacchetto 2 nascono tutti spenti: la modalita' predefinita resta
«Autonomo sorvegliato» e tocca al proprietario accendere cio' che vuole.
"""

from __future__ import annotations

# Nome -> default. I flag nuovi si aggiungono qui senza migrare nulla.
DEFAULTS: dict[str, bool] = {
    "hierarchical_memory": False,
    "advanced_governor": False,
    "office_architect": False,
    "prompt_studio": False,
    "skill_studio": False,
    "composition_studio": False,
    "autonomous_creation": False,
    "creative_studio": False,
    "self_improvement": False,
    # Motore del progetto (spec 2026-12-10): nucleo; ogni plugin del motore ha il suo flag qui sotto.
    "motore_progetto": False,
}

_PREFIX = "flag."


def known(name: str) -> bool:
    """Il flag esiste in questa versione del programma."""
    return name in DEFAULTS


def enabled(store, name: str) -> bool:
    """Il valore effettivo: l'override del proprietario, oppure il default."""
    if not known(name):
        return False
    override = store.setting(_PREFIX + name)
    return bool(override) if override is not None else DEFAULTS[name]


def set_flag(store, name: str, value: bool) -> bool:
    """Accende o spegne un flag noto. Ritorna il valore effettivo."""
    if not known(name):
        raise KeyError("flag sconosciuto: " + name)
    store.set_setting(_PREFIX + name, bool(value))
    return bool(value)


def reset(store, name: str) -> bool:
    """Torna al default (rollback): toglie l'override, qualunque esso sia."""
    if not known(name):
        raise KeyError("flag sconosciuto: " + name)
    store.delete_setting(_PREFIX + name)
    return DEFAULTS[name]


def all_flags(store) -> dict:
    """Tutti i flag noti: stato effettivo, default e se qualcuno li ha toccati."""
    return {
        name: {
            "enabled": enabled(store, name),
            "default": default,
            "overridden": store.setting(_PREFIX + name) is not None,
        }
        for name, default in DEFAULTS.items()
    }
