"""La qualita web end-to-end: un gate deterministico e motivato.

La sezione 15 elenca i controlli del gate: test, lint, scan di segreti e
dipendenze, accessibilita, Core Web Vitals, sicurezza, staging e prova di
rollback. Qui si valuta un insieme di evidenze e si produce un verdetto con ogni
singolo controllo spiegato, cosi una release non si promuove per caso.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ryzhuk_os.contracts.work_order import RiskLevel
from ryzhuk_os.security_controls import dlp

CWV_BUDGET = {"lcpMs": 2500.0, "inpMs": 200.0, "cls": 0.1}
ROLLBACK_REQUIRED_RISKS = (RiskLevel.HIGH, RiskLevel.CRITICAL)


@dataclass(frozen=True)
class QualityCheck:
    name: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class WebQualityReport:
    passed: bool
    checks: tuple[QualityCheck, ...]

    @property
    def failures(self) -> tuple[QualityCheck, ...]:
        return tuple(check for check in self.checks if not check.passed)


def _check_secrets(source_text: str, secrets: Mapping[str, str]) -> QualityCheck:
    reasons = dlp({"source": source_text}, secrets)
    return QualityCheck(
        "secrets", not reasons, " | ".join(reasons) or "nessun segreto rilevato"
    )


def _check_dependencies(
    dependencies: Sequence[str], allowed: Sequence[str]
) -> QualityCheck:
    unknown = [item for item in dependencies if item not in set(allowed)]
    return QualityCheck(
        "dependencies",
        not unknown,
        (
            "dipendenze non allowlistate: " + ", ".join(unknown)
            if unknown
            else "dipendenze note"
        ),
    )


def _check_accessibility(critical_violations: int) -> QualityCheck:
    return QualityCheck(
        "accessibility",
        critical_violations == 0,
        f"{critical_violations} violazioni critiche",
    )


def _check_performance(metrics: Mapping[str, float]) -> QualityCheck:
    missing = [key for key in CWV_BUDGET if key not in metrics]
    if missing:
        return QualityCheck(
            "performance", False, "dati mancanti: " + ", ".join(missing)
        )
    over = [
        f"{key}={metrics[key]}>{CWV_BUDGET[key]}"
        for key, limit in CWV_BUDGET.items()
        if metrics[key] > limit
    ]
    return QualityCheck(
        "performance",
        not over,
        (
            "fuori budget: " + ", ".join(over)
            if over
            else "entro il budget Core Web Vitals"
        ),
    )


def _check_security(critical_findings: Sequence[str]) -> QualityCheck:
    return QualityCheck(
        "security",
        not critical_findings,
        (
            "reperti critici: " + ", ".join(critical_findings)
            if critical_findings
            else "nessun reperto critico"
        ),
    )


def _check_staging(staging_ok: bool) -> QualityCheck:
    return QualityCheck(
        "staging",
        staging_ok,
        "staging verificato" if staging_ok else "staging non verificato",
    )


def _check_rollback(rehearsed: bool, risk: RiskLevel) -> QualityCheck:
    required = risk in ROLLBACK_REQUIRED_RISKS
    if required and not rehearsed:
        return QualityCheck(
            "rollback",
            False,
            "la release ad alto rischio richiede una prova di rollback",
        )
    if rehearsed:
        return QualityCheck("rollback", True, "prova di rollback eseguita")
    return QualityCheck("rollback", True, "non richiesta per questo livello di rischio")


def assess(
    *,
    source_text: str = "",
    secrets: Mapping[str, str] | None = None,
    dependencies: Sequence[str] = (),
    allowed_dependencies: Sequence[str] = (),
    critical_accessibility_violations: int = 0,
    metrics: Mapping[str, float] | None = None,
    critical_security_findings: Sequence[str] = (),
    staging_ok: bool = True,
    rollback_rehearsed: bool = False,
    risk: RiskLevel = RiskLevel.LOW,
) -> WebQualityReport:
    """Valuta tutte le evidenze e restituisce un verdetto spiegato controllo per controllo."""
    checks = (
        _check_secrets(source_text, secrets or {}),
        _check_dependencies(dependencies, allowed_dependencies),
        _check_accessibility(critical_accessibility_violations),
        _check_performance(metrics or {}),
        _check_security(critical_security_findings),
        _check_staging(staging_ok),
        _check_rollback(rollback_rehearsed, risk),
    )
    return WebQualityReport(passed=all(check.passed for check in checks), checks=checks)
