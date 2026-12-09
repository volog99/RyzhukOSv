"""Ponte verso Weave v0.7.1, il programma esterno di Ataraxy-Labs (S05, modo P).

Weave (Rust, Apache-2.0) capisce i conflitti di un file a livello di entita'
(funzioni, classi). Il ponte lo chiama in sola lettura, sempre con `--json`:

- `summary <file>`: i conflitti del file;
- `explain <file> [--summary]`: la spiegazione dei conflitti;
- `check`: la verifica dopo un'unione (esce con 1 quando ha trovato qualcosa,
  ed e' una risposta, non un errore).

`land` e ogni comando che scrive restano fuori. L'ordine dei controlli e':
richiesta valida, strumento non in quarantena, permesso `weave` (con audit),
programma presente, versione giusta, breaker del catalogo. Ogni esito e' una
`BridgeResponse`: chi chiama non riceve mai un'eccezione del programma.

`weave_gateway.merge_disjoint` resta la riserva interna quando Weave manca.
"""

from __future__ import annotations

import os
import shutil
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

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
from .worktree import PathEscapeError, confined_path

WEAVE_BRIDGE = "weave"
WEAVE_TOOL = "weave"
WEAVE_PERMISSION = "weave"
WEAVE_VERSION = "0.7.1"
WEAVE_PROGRAM_ENV = "RYZHUK_WEAVE_BIN"
WEAVE_LABEL = "Weave"
# Weave stampa un avviso di deprecazione su stderr se non lo si spegne.
WEAVE_ENV = {"WEAVE_NO_DEPRECATION": "1"}

# Lo zip ufficiale della release v0.7.1 per Windows (THIRD_PARTY_NOTICES.md).
WEAVE_ZIP_SHA256 = "1a5bfb56b5e819fb249c9f81dba43c0bf99fafa89004d86c51a6fd610b7e4ab7"


@dataclass(frozen=True)
class _Command:
    positional: str  # nome dell'argomento obbligatorio, "" se non ce n'e'
    switches: tuple[str, ...]
    ok_exit_codes: tuple[int, ...]


COMMANDS: dict[str, _Command] = {
    "summary": _Command("file", (), (0,)),
    "explain": _Command("file", ("summary",), (0,)),
    "check": _Command("", (), (0, 1)),
}


class _BridgeFailure(Exception):
    """Porta la risposta non riuscita attraverso il breaker, che cosi' la conta."""

    def __init__(self, response: BridgeResponse) -> None:
        super().__init__(response.error.message if response.error else "")
        self.response = response


def find_weave() -> list[str] | None:
    """Il programma Weave: prima `RYZHUK_WEAVE_BIN`, poi `weave` nel PATH."""
    override = (os.environ.get(WEAVE_PROGRAM_ENV) or "").strip()
    if override:
        return [override]
    found = shutil.which("weave")
    return [found] if found else None


def weave_manifest() -> dict:
    """La voce `weave` del catalogo degli strumenti (nasce in quarantena)."""
    return {
        "name": WEAVE_TOOL,
        "version": WEAVE_VERSION,
        "author": "Ataraxy-Labs",
        "signature": "sha256:" + WEAVE_ZIP_SHA256,
        "inputs": ["command", "arguments"],
        "outputs": ["result"],
        "requiredCapabilities": ["coding-strong"],
        "network": False,
        "filesystem": True,
        "needsSecrets": False,
        "sideEffects": [],
        "reversible": True,
        "timeoutSeconds": 30,
        "license": "Apache-2.0",
        "tests": ["tests/contracts/test_bridge.py"],
        "riskClass": "low",
        "description": (
            "Weave, programma esterno: legge i conflitti di un file per funzioni e"
            " classi. Solo lettura, in locale, senza rete."
        ),
    }


def weave_record():
    """Il seme della voce `weave` per il catalogo degli strumenti.

    Il catalogo lo scrive al primo uso, non all'apertura dell'archivio: una voce
    gia' presente con la stessa versione non si tocca (la scelta del proprietario
    sopravvive al riavvio), una versione diversa torna in quarantena.
    """
    from .tool_catalog import manifest_record

    return manifest_record(weave_manifest())


def _arguments_problem(root: Path, spec: _Command, arguments) -> str:
    """Il motivo per cui gli argomenti non vanno, oppure "" se vanno."""
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return "gli argomenti di Weave sono un oggetto"
    allowed = set(spec.switches) | ({spec.positional} if spec.positional else set())
    extra = sorted(str(key) for key in arguments if key not in allowed)
    if extra:
        return "argomenti non previsti per Weave: " + ", ".join(extra)
    for switch in spec.switches:
        if switch in arguments and not isinstance(arguments[switch], bool):
            return f"l'opzione «{switch}» di Weave e' vero o falso"
    if not spec.positional:
        return ""
    target = arguments.get(spec.positional)
    if not isinstance(target, str) or not target.strip():
        return "serve il file da dare a Weave"
    if "\x00" in target:
        return "il nome del file non e' valido"
    if Path(target).is_absolute() or PureWindowsPath(target).anchor:
        return "il file va indicato dentro la cartella di lavoro, non con un percorso assoluto"
    try:
        confined_path(root, target)
    except (PathEscapeError, ValueError, OSError):
        return "il file e' fuori dalla cartella di lavoro"
    return ""


def _program_identity(program: Sequence[str]) -> tuple:
    """La riga di comando e, per i file che nomina, dimensione e data di modifica.

    Un programma diverso, o lo stesso percorso sostituito da un aggiornamento,
    da' un'identita' diversa: la versione si riverifica.
    """
    parts: list[tuple] = []
    for argument in program:
        try:
            info = os.stat(argument)
        except (OSError, ValueError):
            parts.append((argument,))
            continue
        parts.append((argument, info.st_size, info.st_mtime_ns))
    return tuple(parts)


class WeaveBridge:
    """Il ponte: permessi e catalogo della plancia, Weave come programma esterno."""

    def __init__(
        self,
        gate,
        catalog,
        *,
        root: Path,
        program: Sequence[str] | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        self.gate = gate
        self.catalog = catalog
        self.root = Path(root).resolve()
        self._explicit_program = list(program) if program else None
        self.timeout_seconds = timeout_seconds
        self._verified: tuple | None = None  # il programma gia' verificato

    def program(self) -> list[str] | None:
        return self._explicit_program or find_weave()

    def installed(self) -> bool:
        return self.program() is not None

    def _quarantined(self) -> bool:
        row = next((row for row in self.catalog.status() if row["name"] == WEAVE_TOOL), None)
        return row is None or row["toolClass"] == "quarantine"

    def run(
        self,
        agent: dict,
        command: str,
        arguments: dict | None = None,
        request_id: str | None = None,
    ) -> BridgeResponse:
        request_id = request_id or uuid.uuid4().hex
        spec = COMMANDS.get(command)
        if spec is None:
            problem = "Weave accetta solo i comandi " + ", ".join(sorted(COMMANDS))
        else:
            problem = _arguments_problem(self.root, spec, arguments)
        if spec is None or problem:
            return BridgeResponse(
                request_id=request_id,
                bridge=WEAVE_BRIDGE,
                ok=False,
                error=BridgeError(INVALID_REQUEST, problem),
            )
        arguments = dict(arguments or {})
        request = BridgeRequest(
            request_id=request_id,
            bridge=WEAVE_BRIDGE,
            program_version=WEAVE_VERSION,
            command=command,
            arguments=arguments,
            timeout_seconds=self.timeout_seconds,
        )
        detail = (command + " " + str(arguments.get(spec.positional) or "")).strip()

        if self._quarantined():
            why = "Weave e' in quarantena nel catalogo degli strumenti"
            self.gate.store.note_action(WEAVE_PERMISSION, "rifiutato", agent, detail, why)
            return BridgeResponse.failure(
                request, DENIED, why + ": si promuove dal pannello Strumenti"
            )
        try:
            self.gate.check(agent, WEAVE_PERMISSION, detail)
        except Denied as denied:
            return BridgeResponse.failure(request, DENIED, str(denied))

        program = self.program()
        if program is None:
            return BridgeResponse.failure(
                request,
                NOT_INSTALLED,
                "Weave non e' installato: serve la versione "
                + WEAVE_VERSION
                + " nel PATH oppure in "
                + WEAVE_PROGRAM_ENV,
            )
        mismatch = self._version_problem(program)
        if mismatch is not None:
            return BridgeResponse.failure(request, *mismatch)

        argv = [*program, command, "--json"]
        argv += ["--" + switch for switch in spec.switches if arguments.get(switch) is True]
        if spec.positional:
            argv += ["--", arguments[spec.positional]]

        def call() -> BridgeResponse:
            response = bridge_process.run_program(
                argv,
                request,
                label=WEAVE_LABEL,
                cwd=self.root,
                ok_exit_codes=spec.ok_exit_codes,
                extra_env=WEAVE_ENV,
            )
            if not response.ok:
                raise _BridgeFailure(response)
            return response

        try:
            return self.catalog.call(WEAVE_TOOL, call)
        except _BridgeFailure as failure:
            return failure.response
        except CircuitOpenError:
            return BridgeResponse.failure(
                request,
                DENIED,
                "Weave e' sospeso dopo troppi errori: si riattiva dal pannello Strumenti",
            )

    def _version_problem(self, program: list[str]) -> tuple[str, str] | None:
        identity = _program_identity(program)
        if identity == self._verified:
            return None
        line = bridge_process.program_version(program, extra_env=WEAVE_ENV)
        if line is None:
            return (NOT_INSTALLED, "Weave non si avvia su questo PC: va reinstallato")
        found = line.split()[-1] if line.split() else ""
        if found != WEAVE_VERSION:
            return (
                VERSION_MISMATCH,
                f"Weave e' alla versione {found or 'sconosciuta'}, il ponte vuole la "
                + WEAVE_VERSION,
            )
        self._verified = identity
        return None
