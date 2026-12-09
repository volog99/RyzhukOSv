"""Regole per creare o modificare una squadra (S03).

Il contratto `Squad` legge ogni riga salvata; il listino dei servizi si controlla
qui, solo quando una squadra nasce o cambia. Chi crea o modifica una squadra
passa da `check_offered_models` prima di salvarla.
"""

from __future__ import annotations

from .contracts.common import ContractValidationError
from .contracts.squad import Squad, SquadMember
from .providers import CATALOG, LITELLM_PROVIDERS


def check_member_model(member: SquadMember) -> None:
    """Servizio noto e, se il servizio ha un listino, modello del listino."""
    if member.provider not in CATALOG and member.provider not in LITELLM_PROVIDERS:
        raise ContractValidationError("servizio fuori catalogo: " + member.provider)
    # Listino vuoto o assente (ollama, custom, servizi litellm come azure):
    # i modelli li decide la macchina o il servizio.
    offered = CATALOG.get(member.provider) or ()
    if offered and member.model not in offered:
        raise ContractValidationError(
            "modello fuori catalogo per " + member.provider + ": " + member.model
        )


def check_offered_models(squad: Squad) -> Squad:
    """Controlla ogni membro e restituisce la squadra, pronta da salvare."""
    for member in squad.members:
        check_member_model(member)
    return squad
