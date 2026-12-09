"""Il catalogo dei tool (§10) collegato allo stato autorevole.

Il Capability Registry sa cosa e' un manifest, quando un tool va in quarantena e
come si concede un lease; qui il catalogo diventa persistente (i manifest sono
contratti versionati) e osservabile: quali tool sono disponibili, quali in
quarantena e quali hanno il circuit breaker aperto.

I tool di base si seminano solo al primo avvio: senza quelli il pannello sarebbe
vuoto e non direbbe nulla di vero.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from ryzhuk_os.capability_registry import CapabilityRegistry, ToolClass, ToolManifest
from ryzhuk_os.contracts.common import ContractError, ContractValidationError, utc_now
from ryzhuk_os.contracts.tools import (
    TOOL_CLASSES,
    BreakerStateRecord,
    ToolManifestRecord,
)
from ryzhuk_os.contracts.work_order import RiskLevel

MANIFEST_TYPE = ToolManifestRecord.CONTRACT_TYPE
BREAKER_TYPE = BreakerStateRecord.CONTRACT_TYPE


def _record(
    name: str,
    version: str,
    capability: str,
    description: str,
    tool_class: str,
    risk_class: str,
    inputs: tuple[str, ...],
    outputs: tuple[str, ...],
    **overrides: Any,
) -> ToolManifestRecord:
    base: dict[str, Any] = {
        "name": name,
        "version": version,
        "author": "ryzhukos-core",
        "signature": "sha256:" + name,
        "inputs": inputs,
        "outputs": outputs,
        "required_capabilities": (capability,),
        "description": description,
        "tool_class": tool_class,
        "risk_class": risk_class,
        "license": "proprietary",
        "tests": ("tests/",),
    }
    base.update(overrides)
    return ToolManifestRecord(**base)


def builtin_records() -> tuple[ToolManifestRecord, ...]:
    """I tool che la piattaforma ha davvero, con classe e rischio dichiarati."""
    core = ToolClass.CORE_TRUSTED.value
    office = ToolClass.OFFICE_PACK.value
    project = ToolClass.PROJECT_PACK.value
    return (
        _record(
            "fs-read",
            "1.0.0",
            "coding-strong",
            "Legge un file dentro il progetto, senza uscire dalla cartella.",
            core,
            "low",
            ("path",),
            ("content",),
            filesystem=True,
        ),
        _record(
            "fs-write",
            "1.0.0",
            "coding-strong",
            "Scrive un file con anteprima, backup e possibilita' di annullare.",
            core,
            "medium",
            ("path", "content"),
            ("path", "backup"),
            filesystem=True,
            side_effects=("file scritto",),
            reversible=True,
        ),
        _record(
            "shell-run",
            "1.0.0",
            "coding-strong",
            "Esegue un comando di shell nella sandbox, con un tetto di tempo.",
            core,
            "high",
            ("command",),
            ("stdout", "exit_code"),
            filesystem=True,
            side_effects=("processo avviato",),
            timeout_seconds=60,
        ),
        _record(
            "git-branch",
            "1.0.0",
            "coding-strong",
            "Crea un branch dedicato: mai su main, master o production.",
            core,
            "medium",
            ("branch",),
            ("branch",),
            filesystem=True,
            side_effects=("branch creato",),
            reversible=True,
        ),
        _record(
            "code-search",
            "1.0.0",
            "coding-strong",
            "Cerca nel codice indicizzato del progetto.",
            core,
            "low",
            ("query",),
            ("matches",),
            filesystem=True,
        ),
        _record(
            "run-tests",
            "1.0.0",
            "coding-strong",
            "Esegue la suite di test del progetto e ne riporta l'esito.",
            core,
            "medium",
            ("target",),
            ("passed", "failed"),
            filesystem=True,
            timeout_seconds=300,
        ),
        _record(
            "http-fetch",
            "1.0.0",
            "research-grounded",
            "Scarica una risorsa pubblica: la rete resta consentita caso per caso.",
            office,
            "medium",
            ("url",),
            ("body",),
            network=True,
            side_effects=("richiesta di rete",),
        ),
        _record(
            "browser-check",
            "1.0.0",
            "vision-design",
            "Apre una pagina in un browser vero e ne misura prestazioni e accessibilita'.",
            office,
            "medium",
            ("url",),
            ("metrics", "screenshot"),
            network=True,
            timeout_seconds=120,
        ),
        _record(
            "model-call",
            "1.0.0",
            "balanced-general",
            "Chiama un provider AI con la chiave dell'utente e conta i token.",
            office,
            "medium",
            ("provider", "model", "prompt"),
            ("text", "tokens"),
            network=True,
            needs_secrets=True,
            side_effects=("costo del provider",),
        ),
        _record(
            "db-query",
            "1.0.0",
            "balanced-general",
            "Interroga il database di progetto in sola lettura.",
            project,
            "medium",
            ("sql",),
            ("rows",),
            filesystem=True,
        ),
    )


def _manifest_of(record: ToolManifestRecord) -> ToolManifest:
    return ToolManifest(
        name=record.name,
        version=record.version,
        author=record.author,
        signature=record.signature,
        inputs=tuple(record.inputs),
        outputs=tuple(record.outputs),
        required_capabilities=tuple(record.required_capabilities),
        network=record.network,
        filesystem=record.filesystem,
        needs_secrets=record.needs_secrets,
        side_effects=tuple(record.side_effects),
        reversible=record.reversible,
        timeout_seconds=record.timeout_seconds,
        rate_limit_per_minute=record.rate_limit_per_minute,
        license=record.license,
        tests=tuple(record.tests),
        risk_class=RiskLevel(record.risk_class),
        data_collected=tuple(record.data_collected),
        tool_class=ToolClass(record.tool_class),
    )


def manifest_record(payload: dict, created_at: str = "") -> ToolManifestRecord:
    """Il record di un manifest dal suo payload: nasce sempre in quarantena (§10)."""
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ContractValidationError("serve il nome del tool")
    record = ToolManifestRecord(
        name=name,
        version=str(payload.get("version") or "1.0.0"),
        author=str(payload.get("author") or "utente"),
        signature=str(payload.get("signature") or ("sha256:" + name)),
        inputs=tuple(payload.get("inputs") or ()),
        outputs=tuple(payload.get("outputs") or ()),
        required_capabilities=tuple(payload.get("requiredCapabilities") or ("balanced-general",)),
        network=bool(payload.get("network")),
        filesystem=bool(payload.get("filesystem")),
        needs_secrets=bool(payload.get("needsSecrets")),
        side_effects=tuple(payload.get("sideEffects") or ()),
        reversible=bool(payload.get("reversible")),
        timeout_seconds=int(payload.get("timeoutSeconds") or 30),
        rate_limit_per_minute=int(payload.get("rateLimitPerMinute") or 0),
        license=str(payload.get("license") or ""),
        tests=tuple(payload.get("tests") or ()),
        risk_class=str(payload.get("riskClass") or "low"),
        description=str(payload.get("description") or "").strip(),
        tool_class=ToolClass.QUARANTINE.value,
        created_at=created_at or utc_now(),
    )
    _manifest_of(record)  # valida capacita', timeout e campi obbligatori
    return record


class ToolCatalog:
    """Manifest persistiti, classi, quarantena e stato dei breaker.

    `seeds` sono manifest di programmi esterni (S05: Weave) che la piattaforma
    offre ma non firma: si scrivono al primo uso del catalogo, come i tool di
    base, ma in quarantena; una versione diversa da quella salvata torna in
    quarantena, la stessa versione non si tocca (vale la scelta del proprietario).
    Aprire l'archivio non scrive niente.
    """

    def __init__(
        self,
        contracts: Any,
        registry: CapabilityRegistry | None = None,
        seeds: tuple[ToolManifestRecord, ...] = (),
    ) -> None:
        self._contracts = contracts
        self.registry = registry or CapabilityRegistry()
        self._seeds = tuple(seeds)
        self._seeded = False
        # Il server serve le richieste in thread: chi legge durante la semina
        # aspetta, cosi' non vede una voce vecchia promossa al posto del seme.
        self._seed_lock = threading.Lock()
        self._restored: set[str] = set()

    def _seed_once(self) -> None:
        """Semina i tool di base che mancano, una volta sola per processo.

        La semina e' fatta solo quando e' riuscita tutta: un errore (per esempio
        l'archivio occupato) esce al chiamante e si riprova al prossimo uso.
        """
        if self._seeded:
            return
        with self._seed_lock:
            if self._seeded:
                return
            self._seed()
            self._seeded = True

    def _seed(self) -> None:
        present = {record.name for record in self._contracts.list(MANIFEST_TYPE)}
        for record in builtin_records():
            if record.name not in present:
                self._contracts.save(record)
        for seed in self._seeds:
            current = self._contracts.get(MANIFEST_TYPE, seed.name)
            if current is not None and current.version == seed.version:
                continue
            try:
                self._contracts.save(
                    replace(
                        seed,
                        tool_class=ToolClass.QUARANTINE.value,
                        created_at=current.created_at if current else seed.created_at,
                    ),
                    expected_revision=current.revision if current else 0,
                )
            except ContractError:
                # Un altro processo l'ha appena scritto: la sua voce vale quanto questa.
                continue

    def _sync(self) -> list[ToolManifestRecord]:
        """Legge i record e allinea il registro in memoria (idempotente)."""
        self._seed_once()
        records = self._contracts.list(MANIFEST_TYPE)
        known = {record.name for record in records}
        for record in records:
            try:
                current = self.registry.get(record.name)
            except ContractValidationError:
                self.registry.register(_manifest_of(record))
                continue
            if current.tool_class is not _manifest_of(record).tool_class:
                self.registry.register(_manifest_of(record))
        for name in list(self._registry_names() - known):
            self.registry.quarantine(name, "manifest rimosso dal catalogo")
        self._restore_breakers()
        return records

    def _restore_breakers(self) -> None:
        """Ripristina una volta per processo: dopo, il tempo scorre in memoria.

        Rileggere lo stato salvato a ogni giro ri-ancorerebbe il tempo che resta
        a «adesso», e un breaker aperto non scadrebbe mai: il tempo di recupero
        non passerebbe piu'.
        """
        for saved in self._contracts.list(BREAKER_TYPE):
            if saved.id in self._restored:
                continue
            self._restored.add(saved.id)
            self.registry.restore_breaker(saved.id, saved.state, saved.failures, saved.seconds_left)

    def _save_breaker(self, name: str) -> dict:
        """Scrive lo stato del breaker: cosi' un riavvio non lo azzera."""
        snapshot = self.registry.snapshot_breaker(name)
        current = self._contracts.get(BREAKER_TYPE, name)
        self._contracts.save(
            BreakerStateRecord(
                id=name,
                state=snapshot["state"],
                failures=snapshot["failures"],
                seconds_left=snapshot["secondsLeft"],
                updated_at=utc_now(),
            ),
            expected_revision=current.revision if current else 0,
        )
        return {
            "name": name,
            "breakerState": snapshot["state"],
            "breakerOpen": snapshot["state"] == "open",
            "failures": snapshot["failures"],
            "secondsLeft": snapshot["secondsLeft"],
        }

    def record_failure(self, name: str) -> dict:
        """Un fallimento vero di tool: lo conta e lo scrive su disco."""
        self._sync()
        self.registry.record_tool_failure(name)
        return self._save_breaker(name)

    def record_success(self, name: str) -> dict:
        """Un successo vero di tool: azzera i fallimenti e lo scrive su disco."""
        self._sync()
        self.registry.record_tool_success(name)
        return self._save_breaker(name)

    def call(self, name: str, fn: Callable[[], Any]) -> Any:
        """Esegue un tool dal suo breaker, e lo stato che ne esce resta scritto."""
        self._sync()
        self.registry.get(name)  # un tool sconosciuto non si esegue
        try:
            result = self.registry.call(name, fn)
        except Exception:
            self._save_breaker(name)
            raise
        self._save_breaker(name)
        return result

    def _registry_names(self) -> set[str]:
        return {manifest.name for manifest in self.registry.manifests()}

    def status(self) -> list[dict]:
        """Un colpo d'occhio per il pannello: manifest, classe e breaker."""
        rows: list[dict] = []
        for record in sorted(self._sync(), key=lambda item: item.name):
            manifest = _manifest_of(record)
            rows.append(
                {
                    "name": record.name,
                    "version": record.version,
                    "description": record.description,
                    "toolClass": record.tool_class,
                    "riskClass": record.risk_class,
                    "network": record.network,
                    "filesystem": record.filesystem,
                    "needsSecrets": record.needs_secrets,
                    "sideEffects": list(record.side_effects),
                    "reversible": record.reversible,
                    "timeoutSeconds": record.timeout_seconds,
                    "requiredCapabilities": list(record.required_capabilities),
                    "inputs": list(record.inputs),
                    "outputs": list(record.outputs),
                    "tests": list(record.tests),
                    "breakerState": self.registry.breaker_state(record.name),
                    "breakerOpen": self.registry.breaker_open(record.name),
                    "breakerFailures": self.registry.snapshot_breaker(record.name)["failures"],
                    "breakerSecondsLeft": self.registry.snapshot_breaker(record.name)[
                        "secondsLeft"
                    ],
                    "needsConsent": manifest.network
                    or manifest.needs_secrets
                    or bool(manifest.side_effects),
                }
            )
        return rows

    def register(self, payload: dict) -> ToolManifestRecord:
        """Registra o aggiorna un manifest: nasce in quarantena, come vuole la §10."""
        name = str(payload.get("name") or "").strip()
        if not name:
            raise ContractValidationError("serve il nome del tool")
        self._sync()
        current = self._contracts.get(MANIFEST_TYPE, name)
        record = manifest_record(payload, current.created_at if current else "")
        self._contracts.save(record, expected_revision=current.revision if current else 0)
        self.registry.register(_manifest_of(record))
        return self._saved(name)

    def set_class(self, name: str, tool_class: str, reason: str = "") -> ToolManifestRecord:
        """Promuove o mette in quarantena, e lo scrive nello stato autorevole."""
        self._sync()
        record = self._contracts.get(MANIFEST_TYPE, name)
        if record is None:
            raise ContractValidationError("tool sconosciuto: " + name)
        try:
            wanted = ToolClass(str(tool_class))
        except ValueError as error:
            raise ContractValidationError("classe sconosciuta: " + str(tool_class)) from error
        if wanted is ToolClass.QUARANTINE:
            self.registry.quarantine(name, reason or "messo in quarantena dalla plancia")
        else:
            self.registry.promote(name, wanted)
        self._contracts.save(
            replace(record, tool_class=wanted.value), expected_revision=record.revision
        )
        return self._saved(name)

    def reset_breaker(self, name: str) -> dict:
        """Azzera il breaker di un tool dopo un intervento esplicito, e lo scrive."""
        self._sync()
        if self._contracts.get(MANIFEST_TYPE, name) is None:
            raise ContractValidationError("tool sconosciuto: " + name)
        self.registry.reset_breaker(name)
        return self._save_breaker(name)

    def _saved(self, name: str) -> ToolManifestRecord:
        saved = self._contracts.get(MANIFEST_TYPE, name)
        if saved is None:
            raise ContractValidationError("manifest non salvato: " + name)
        return saved

    def summary(self) -> dict:
        rows = self.status()
        return {
            "total": len(rows),
            "available": sum(1 for row in rows if row["toolClass"] != ToolClass.QUARANTINE.value),
            "quarantined": sum(1 for row in rows if row["toolClass"] == ToolClass.QUARANTINE.value),
            "breakerOpen": sum(1 for row in rows if row["breakerOpen"]),
            "needsConsent": sum(1 for row in rows if row["needsConsent"]),
        }


def tool_classes() -> tuple[str, ...]:
    return TOOL_CLASSES
