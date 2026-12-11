"""Ponte verso ccusage 20.1.2, il programma esterno che legge l'uso delle CLI (S17, modo P).

ccusage (MIT, pacchetto `@ccusage/ccusage-win32-x64`) legge i registri che Claude Code,
Codex, Gemini CLI e Copilot CLI lasciano sul PC e ne fa un rapporto in JSON. Il ponte chiede
solo rapporti, sempre con `--json --offline` e con la telemetria spenta:

- `daily`, `monthly`, `session`, per tutte le CLI o per una (`agent`), da una data (`since`).

ccusage conta a posteriori, dai registri: non e' un contatore in tempo reale e non ferma
una CLI a meta' corsa (vedi la regola del contatore in `external_agent_driver.py`).

L'ordine dei controlli e' quello di `weave_bridge.py`: richiesta valida, strumento non in
quarantena, permesso `ccusage` (con audit), programma presente, versione giusta, breaker del
catalogo. Ogni esito e' una `BridgeResponse`.
"""

from __future__ import annotations

import os
import re
import shutil
import uuid
from collections.abc import Sequence

from . import bridge_process
from .contracts.bridge import (
    DENIED,
    INVALID_REQUEST,
    NOT_INSTALLED,
    VERSION_MISMATCH,
    BridgeError,
    BridgeRequest,
    BridgeResponse,
)
from .gate import Denied
from .resilience import CircuitOpenError

CCUSAGE_BRIDGE = "ccusage"
CCUSAGE_TOOL = "ccusage"
CCUSAGE_PERMISSION = "ccusage"
CCUSAGE_VERSION = "20.1.2"
CCUSAGE_PROGRAM_ENV = "RYZHUK_CCUSAGE_BIN"
CCUSAGE_LABEL = "ccusage"
# ccusage manda un ping al giorno se non lo si spegne; i colori sporcano il JSON.
CCUSAGE_ENV = {"CCUSAGE_TELEMETRY_DISABLED": "1", "NO_COLOR": "1"}
# SHA256 di `bin/ccusage.exe` nel pacchetto npm 20.1.2 (THIRD_PARTY_NOTICES.md).
CCUSAGE_EXE_SHA256 = "b7e9f8deb48bc5a42b1f50dbec1ae48ca58cba02cde719dd32e6996dbcb1f7af"

REPORTS = ("daily", "monthly", "session")
AGENTS = ("claude", "codex", "gemini", "copilot")
_DATE = re.compile(r"\d{8}")


class _BridgeFailure(Exception):
    """Porta la risposta non riuscita attraverso il breaker, che cosi' la conta."""

    def __init__(self, response: BridgeResponse) -> None:
        super().__init__(response.error.message if response.error else "")
        self.response = response


def find_ccusage() -> list[str] | None:
    """Il programma: prima `RYZHUK_CCUSAGE_BIN`, poi `ccusage` nel PATH."""
    override = (os.environ.get(CCUSAGE_PROGRAM_ENV) or "").strip()
    if override:
        return [override]
    found = shutil.which("ccusage")
    return [found] if found else None


def ccusage_manifest() -> dict:
    """La voce `ccusage` del catalogo degli strumenti (nasce in quarantena)."""
    return {
        "name": CCUSAGE_TOOL,
        "version": CCUSAGE_VERSION,
        "author": "ryoppippi",
        "signature": "sha256:" + CCUSAGE_EXE_SHA256,
        "inputs": ["command", "arguments"],
        "outputs": ["result"],
        "requiredCapabilities": [],
        "network": False,
        "filesystem": True,
        "needsSecrets": False,
        "sideEffects": [],
        "reversible": True,
        "timeoutSeconds": 30,
        "license": "MIT",
        "tests": ["tests/test_ccusage_bridge.py"],
        "riskClass": "low",
        "description": (
            "ccusage, programma esterno: legge i registri delle CLI sul PC e dice token e"
            " costi per giorno, mese o sessione. Solo lettura, senza rete."
        ),
    }


def ccusage_record():
    """Il seme della voce `ccusage` per il catalogo (si scrive al primo uso)."""
    from .tool_catalog import manifest_record

    return manifest_record(ccusage_manifest())


def _arguments_problem(arguments) -> str:
    """Il motivo per cui gli argomenti non vanno, oppure "" se vanno."""
    if not isinstance(arguments, dict):
        return "gli argomenti di ccusage sono un oggetto"
    extra = sorted(str(key) for key in arguments if key not in ("agent", "since"))
    if extra:
        return "argomenti non previsti per ccusage: " + ", ".join(extra)
    agent = arguments.get("agent")
    if agent is not None and agent not in AGENTS:
        return "ccusage conosce solo le CLI " + ", ".join(AGENTS)
    since = arguments.get("since")
    if since is not None and not (isinstance(since, str) and _DATE.fullmatch(since)):
        return "la data di partenza di ccusage si scrive AAAAMMGG"
    return ""


def _program_identity(program: Sequence[str]) -> tuple:
    """Riga di comando con dimensione e data dei file: un programma cambiato si riverifica."""
    parts: list[tuple] = []
    for argument in program:
        try:
            info = os.stat(argument)
        except (OSError, ValueError):
            parts.append((argument,))
            continue
        parts.append((argument, info.st_size, info.st_mtime_ns))
    return tuple(parts)


class CcusageBridge:
    """Il ponte: permessi e catalogo della plancia, ccusage come programma esterno."""

    def __init__(
        self,
        gate,
        catalog,
        *,
        program: Sequence[str] | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        self.gate = gate
        self.catalog = catalog
        self._explicit_program = list(program) if program else None
        self.timeout_seconds = timeout_seconds
        self._verified: tuple | None = None

    def program(self) -> list[str] | None:
        return self._explicit_program or find_ccusage()

    def _quarantined(self) -> bool:
        row = next((r for r in self.catalog.status() if r["name"] == CCUSAGE_TOOL), None)
        return row is None or row["toolClass"] == "quarantine"

    def run(
        self,
        agent: dict,
        command: str,
        arguments: dict | None = None,
        request_id: str | None = None,
    ) -> BridgeResponse:
        request_id = request_id or uuid.uuid4().hex
        arguments = {} if arguments is None else arguments
        if command not in REPORTS:
            problem = "ccusage accetta solo i rapporti " + ", ".join(REPORTS)
        else:
            problem = _arguments_problem(arguments)
        if problem:
            return BridgeResponse(
                request_id=request_id,
                bridge=CCUSAGE_BRIDGE,
                ok=False,
                error=BridgeError(INVALID_REQUEST, problem),
            )
        request = BridgeRequest(
            request_id=request_id,
            bridge=CCUSAGE_BRIDGE,
            program_version=CCUSAGE_VERSION,
            command=command,
            arguments=arguments,
            timeout_seconds=self.timeout_seconds,
        )
        detail = " ".join(
            str(part) for part in (arguments.get("agent"), command, arguments.get("since")) if part
        )

        if self._quarantined():
            why = "ccusage e' in quarantena nel catalogo degli strumenti"
            self.gate.store.note_action(CCUSAGE_PERMISSION, "rifiutato", agent, detail, why)
            return BridgeResponse.failure(
                request, DENIED, why + ": si promuove dal pannello Strumenti"
            )
        try:
            self.gate.check(agent, CCUSAGE_PERMISSION, detail)
        except Denied as denied:
            return BridgeResponse.failure(request, DENIED, str(denied))

        program = self.program()
        if program is None:
            return BridgeResponse.failure(
                request,
                NOT_INSTALLED,
                f"ccusage non e' installato: serve la versione {CCUSAGE_VERSION} nel PATH "
                f"oppure in {CCUSAGE_PROGRAM_ENV}",
            )
        mismatch = self._version_problem(program)
        if mismatch is not None:
            return BridgeResponse.failure(request, *mismatch)

        argv = [*program]
        if arguments.get("agent"):
            argv.append(arguments["agent"])
        argv += [command, "--json", "--offline"]
        if arguments.get("since"):
            argv += ["--since", arguments["since"]]

        def call() -> BridgeResponse:
            response = bridge_process.run_program(
                argv, request, label=CCUSAGE_LABEL, extra_env=CCUSAGE_ENV
            )
            if not response.ok:
                raise _BridgeFailure(response)
            return response

        try:
            return self.catalog.call(CCUSAGE_TOOL, call)
        except _BridgeFailure as failure:
            return failure.response
        except CircuitOpenError:
            return BridgeResponse.failure(
                request,
                DENIED,
                "ccusage e' sospeso dopo troppi errori: si riattiva dal pannello Strumenti",
            )

    def _version_problem(self, program: list[str]) -> tuple[str, str] | None:
        identity = _program_identity(program)
        if identity == self._verified:
            return None
        line = bridge_process.program_version(program, extra_env=CCUSAGE_ENV)
        if line is None:
            return (NOT_INSTALLED, "ccusage non si avvia su questo PC: va reinstallato")
        found = line.split()[-1] if line.split() else ""
        if found != CCUSAGE_VERSION:
            return (
                VERSION_MISMATCH,
                f"ccusage e' alla versione {found or 'sconosciuta'}, il ponte vuole la "
                + CCUSAGE_VERSION,
            )
        self._verified = identity
        return None
