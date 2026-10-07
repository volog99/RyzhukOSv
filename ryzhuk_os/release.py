"""L hardening e il rilascio: una checklist che lega insieme tutti i gate.

Prima di una release si controllano i fatti, non le promesse: gate di qualita
verde, nessun errore aperto, nessun kill switch attivo, nessun segreto nel
payload e una versione coerente. Solo allora la release e pronta.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from ryzhuk_os.guardrails import leaked_secrets
from ryzhuk_os.security_controls import KillSwitch
from ryzhuk_os.web_quality import WebQualityReport

_VERSION = re.compile(r"^\d+\.\d+\.\d+")


@dataclass(frozen=True)
class ReleaseCheck:
    name: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class ReleaseDecision:
    ready: bool
    checks: tuple[ReleaseCheck, ...]

    @property
    def blockers(self) -> tuple[ReleaseCheck, ...]:
        return tuple(check for check in self.checks if not check.passed)


def release_ready(
    *,
    quality: WebQualityReport,
    failures: tuple[str, ...] = (),
    kill_switch: KillSwitch | None = None,
    payload: object = None,
    secrets: Mapping[str, str] | None = None,
    version: str = "",
) -> ReleaseDecision:
    active_switches = kill_switch.active() if kill_switch is not None else ()
    leaked = leaked_secrets(payload if payload is not None else {}, secrets or {})
    checks = (
        ReleaseCheck(
            "quality-gate",
            quality.passed,
            (
                "gate verde"
                if quality.passed
                else "gate con " + str(len(quality.failures)) + " controlli falliti"
            ),
        ),
        ReleaseCheck(
            "no-failures",
            not failures,
            (
                "nessun errore aperto"
                if not failures
                else "errori aperti: " + ", ".join(failures)
            ),
        ),
        ReleaseCheck(
            "kill-switch",
            not active_switches,
            (
                "kill switch liberi"
                if not active_switches
                else "kill switch attivi: " + str(active_switches)
            ),
        ),
        ReleaseCheck(
            "no-secrets",
            not leaked,
            (
                "nessun segreto nel payload"
                if not leaked
                else "segreti nel payload: " + ", ".join(leaked)
            ),
        ),
        ReleaseCheck(
            "version",
            bool(_VERSION.match(version.strip())),
            (
                "versione " + version
                if _VERSION.match(version.strip())
                else "versione non valida"
            ),
        ),
    )
    return ReleaseDecision(ready=all(check.passed for check in checks), checks=checks)
