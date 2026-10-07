"""L onboarding guidato: provider, chiavi, uffici e primi passi.

Costruisce una checklist concreta a partire dal gateway e dal catalogo uffici, e
valuta il grado di preparazione dell ambiente senza toccare la rete. Il sistema
parte anche senza chiavi: il gateway resta in sola lettura e un provider locale
come Ollama e sempre disponibile.
"""

from __future__ import annotations

from dataclasses import dataclass

from ryzhuk_os.model_gateway import Gateway
from ryzhuk_os.offices import OFFICE_PROFILES

TROUBLESHOOTING = {
    "provider-not-ready": (
        "Imposta la variabile d ambiente della chiave e riavvia, oppure usa Ollama in locale."
    ),
    "no-provider": (
        "Il gateway resta in sola lettura senza chiavi; i modelli locali restano disponibili."
    ),
    "quarantined-tool": (
        "Promuovi il tool solo dopo aver verificato manifest, firma, licenza e test minimi."
    ),
    "review-missing": (
        "A rischio medio o alto serve una revisione indipendente da un provider diverso dall autore."
    ),
    "budget-exhausted": (
        "Nessuna spesa silenziosa: autorizza un nuovo budget o usa un modello gratuito ammesso."
    ),
}


@dataclass(frozen=True)
class OnboardingStep:
    id: str
    title: str
    done: bool
    detail: str


@dataclass(frozen=True)
class OnboardingReport:
    ready: bool
    steps: tuple[OnboardingStep, ...]
    missing_keys: tuple[str, ...]


def steps_for(gateway: Gateway | None = None) -> tuple[OnboardingStep, ...]:
    gateway = gateway if gateway is not None else Gateway(environ={})
    steps: list[OnboardingStep] = []
    for provider in gateway.providers():
        if not provider.requires_key:
            continue
        configured = gateway.is_configured(provider.name)
        steps.append(
            OnboardingStep(
                id="provider-" + provider.name.lower(),
                title="Configura la chiave di " + provider.name,
                done=configured,
                detail=(
                    "chiave presente"
                    if configured
                    else "variabile " + provider.key_env + " mancante"
                ),
            )
        )
    ready = gateway.ready_providers()
    steps.append(
        OnboardingStep(
            id="providers-ready",
            title="Almeno un provider pronto",
            done=bool(ready),
            detail=(
                "provider pronti: " + ", ".join(ready)
                if ready
                else "nessun provider pronto"
            ),
        )
    )
    steps.append(
        OnboardingStep(
            id="offices",
            title="Catalogo dei quattro uffici",
            done=True,
            detail=str(len(OFFICE_PROFILES)) + " uffici pronti a ricevere missioni",
        )
    )
    return tuple(steps)


def report(gateway: Gateway | None = None) -> OnboardingReport:
    gateway = gateway if gateway is not None else Gateway(environ={})
    steps = steps_for(gateway)
    ready = bool(gateway.ready_providers())
    missing = tuple(
        spec.key_env
        for spec in gateway.providers()
        if spec.requires_key and not gateway.is_configured(spec.name)
    )
    return OnboardingReport(ready=ready, steps=steps, missing_keys=missing)


def diagnose(issue: str) -> str:
    return TROUBLESHOOTING.get(
        issue, "Problema non riconosciuto: controlla il registro degli eventi."
    )
