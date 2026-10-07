"""Contratti dati della RYZHUK Code Memory (T-009, RFC-006).

`CodePiece` rispecchia `docs/templates/code-memory-piece-template.yml` del
sito e il Code Piece Record di PRECISION_ENGINEERING.md SS4.35.5.
`CodePieceUsage` rispecchia `docs/templates/code-memory-usage-template.md`
(SS4.35.9). Entrambi rifiutano dati personali o credenziali in ogni campo
testuale (requisito 2 di RFC-006): la scheda descrive e referenzia codice,
non lo contiene con segreti dentro (valutazione tecnica, non legale: SS4.31.0).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now

TYPES = (
    "snippet",
    "function",
    "component",
    "module",
    "adapter",
    "schema",
    "test",
    "prompt",
    "task_contract",
    "workflow",
    "feature_blueprint",
    "error_fix",
    "model_eval",
    "configuration",
    "training_candidate",
    "file_template",
    "full_feature",
    "client_library",
    "client_feature_pack",
    "project_starter",
)
ASSET_LEVELS = ("A0", "A1", "A2", "A3", "A4", "A5", "A6")
STATUSES = ("draft", "sandboxed", "tested", "approved", "deprecated", "rejected")
SOURCE_MODES = (
    "ryzhuk_generated",
    "owner_created",
    "owner_provided",
    "adapted_from_research",
    "extracted_from_project",
)
REUSE_LEVELS = ("R0", "R1", "R2", "R3", "R4", "R5")
TEST_STATUSES = ("not_tested", "passing", "failing", "partial")
VISIBILITIES = ("owner_private", "ryzhuk_internal", "customer_safe")
PROJECT_SCOPES = ("ryzhuk_os", "ryzhuk_assistant", "ryzhukai_net", "shared")

# Transizioni ammesse (PRECISION_ENGINEERING.md SS4.35.6): solo `approved` (o
# `tested` col Behavior Profile) si integra stabilmente; `rejected` e
# `deprecated` sono capolinea salvo revisione esplicita del proprietario.
ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("sandboxed", "rejected"),
    "sandboxed": ("tested", "draft", "rejected"),
    "tested": ("approved", "sandboxed", "deprecated", "rejected"),
    "approved": ("deprecated",),
    "deprecated": ("rejected",),
    "rejected": (),
}

# Pattern tecnici di dati sensibili o credenziali: rifiuto sulla forma, non sul
# contenuto autorizzato dal proprietario.
_EMAIL = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9_.-]+")
_PHONE = re.compile(r"(?<!\w)(?:\+?\d[\d .-]{7,}\d)(?!\w)")
_SECRET_KEYS = re.compile(
    r"\b(sk-[a-zA-Z0-9]{16,}|AKIA[0-9A-Z]{16}|ghp_[a-zA-Z0-9]{20,}"
    r"|xox[baprs]-[a-zA-Z0-9-]{10,}|AIza[0-9A-Za-z_-]{20,})\b"
)
_GENERIC_SECRET_ASSIGN = re.compile(
    r"(?i)\b(api[_-]?key|secret|password|token|bearer)\b\s*[:=]\s*['\"]?[A-Za-z0-9_\-/+=]{8,}"
)

SENSITIVE_PATTERNS = (_EMAIL, _PHONE, _SECRET_KEYS, _GENERIC_SECRET_ASSIGN)


def find_sensitive(text: str) -> str:
    """Il primo pattern sensibile trovato nel testo, o stringa vuota."""
    for pattern in SENSITIVE_PATTERNS:
        match = pattern.search(text or "")
        if match:
            return match.group(0)
    return ""


def _choice(name: str, value: str, allowed: tuple[str, ...]) -> str:
    if value not in allowed:
        raise ContractValidationError(f"{name} sconosciuto: {
                value!r} (ammessi: {allowed})")
    return value


def _sensitive_text_fields(record) -> tuple[str, ...]:
    return (
        "name",
        "when_to_use",
        "when_not_to_use",
        "adaptation_notes",
        "last_sandbox_result",
        "client_import_instructions",
        "token_saving_estimate",
    )


@dataclass(frozen=True)
class CodePiece:
    """Scheda di un pezzo di Code Memory (`rz.data.code_piece` 1.0)."""

    piece_id: str
    name: str
    type: str
    asset_level: str = "A1"
    status: str = "draft"
    language: str = ""
    framework: str = ""
    runtime: str = ""
    project_scope: str = "shared"
    contract_ids: tuple[str, ...] = ()
    capability_ids: tuple[str, ...] = ()
    search_keys: tuple[str, ...] = ()
    facet_tags: tuple[str, ...] = ()
    domain_tags: tuple[str, ...] = ()
    customer_use_case_tags: tuple[str, ...] = ()
    source_mode: str = "ryzhuk_generated"
    owner_authorized: bool = True
    reuse_level: str = "R2"
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    dependencies: tuple[str, ...] = ()
    required_env: tuple[str, ...] = ()
    files: tuple[str, ...] = ()
    entrypoints: tuple[str, ...] = ()
    tests: tuple[str, ...] = ()
    test_status: str = "not_tested"
    last_sandbox_result: str = ""
    usage_count: int = 0
    success_count: int = 0
    known_failures: tuple[str, ...] = ()
    adaptation_notes: str = ""
    when_to_use: str = ""
    when_not_to_use: str = ""
    quality_score: int = 0
    token_saving_estimate: str = ""
    visibility: str = "owner_private"
    sensitive: bool = False
    client_export_allowed: bool = False
    client_import_instructions: str = ""
    stable_api: bool = False
    copy_paste_ready: bool = False
    training_candidate: bool = False
    training_approved: bool = False
    last_reviewed: str = ""

    CONTRACT_TYPE: ClassVar[str] = "code-piece"
    ID_PATTERN: ClassVar[re.Pattern] = re.compile(
        r"^rzcm\.[a-z0-9_]+\.[a-z0-9_]+\.[a-z0-9_]+\.v[0-9]+(\.variant\.[a-z0-9_]+)?$"
    )

    def __post_init__(self) -> None:
        require_text("piece_id", self.piece_id)
        require_text("name", self.name)
        if not self.ID_PATTERN.match(self.piece_id):
            raise ContractValidationError(
                "piece_id fuori formato rzcm.<area>.<type>.<name>.v<major>: "
                + self.piece_id
            )
        _choice("type", self.type, TYPES)
        _choice("asset_level", self.asset_level, ASSET_LEVELS)
        _choice("status", self.status, STATUSES)
        _choice("project_scope", self.project_scope, PROJECT_SCOPES)
        _choice("source_mode", self.source_mode, SOURCE_MODES)
        _choice("reuse_level", self.reuse_level, REUSE_LEVELS)
        _choice("test_status", self.test_status, TEST_STATUSES)
        _choice("visibility", self.visibility, VISIBILITIES)
        if self.client_export_allowed and self.visibility == "owner_private":
            raise ContractValidationError(
                "client_export_allowed non puo' stare con visibility owner_private"
            )
        for field_name in _sensitive_text_fields(self):
            hit = find_sensitive(str(getattr(self, field_name)))
            if hit:
                raise ContractValidationError(
                    f"dato sensibile nel campo {field_name}: {hit[:4]}***"
                )
        for values, field_name in (
            (self.search_keys, "search_keys"),
            (self.facet_tags, "facet_tags"),
            (self.domain_tags, "domain_tags"),
            (self.files, "files"),
            (self.known_failures, "known_failures"),
        ):
            for value in values:
                hit = find_sensitive(str(value))
                if hit:
                    raise ContractValidationError(
                        f"dato sensibile nel campo {field_name}: {hit[:4]}***"
                    )

    def to_dict(self) -> dict:
        return {
            "pieceId": self.piece_id,
            "name": self.name,
            "type": self.type,
            "assetLevel": self.asset_level,
            "status": self.status,
            "language": self.language,
            "framework": self.framework,
            "runtime": self.runtime,
            "projectScope": self.project_scope,
            "contractIds": list(self.contract_ids),
            "capabilityIds": list(self.capability_ids),
            "searchKeys": list(self.search_keys),
            "facetTags": list(self.facet_tags),
            "domainTags": list(self.domain_tags),
            "customerUseCaseTags": list(self.customer_use_case_tags),
            "sourceMode": self.source_mode,
            "ownerAuthorized": self.owner_authorized,
            "reuseLevel": self.reuse_level,
            "inputs": list(self.inputs),
            "outputs": list(self.outputs),
            "dependencies": list(self.dependencies),
            "requiredEnv": list(self.required_env),
            "files": list(self.files),
            "entrypoints": list(self.entrypoints),
            "tests": list(self.tests),
            "testStatus": self.test_status,
            "lastSandboxResult": self.last_sandbox_result,
            "usageCount": self.usage_count,
            "successCount": self.success_count,
            "knownFailures": list(self.known_failures),
            "adaptationNotes": self.adaptation_notes,
            "whenToUse": self.when_to_use,
            "whenNotToUse": self.when_not_to_use,
            "qualityScore": self.quality_score,
            "tokenSavingEstimate": self.token_saving_estimate,
            "visibility": self.visibility,
            "sensitive": self.sensitive,
            "clientExportAllowed": self.client_export_allowed,
            "clientImportInstructions": self.client_import_instructions,
            "stableApi": self.stable_api,
            "copyPasteReady": self.copy_paste_ready,
            "trainingCandidate": self.training_candidate,
            "trainingApproved": self.training_approved,
            "lastReviewed": self.last_reviewed,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CodePiece":
        def _list(key: str) -> tuple[str, ...]:
            return tuple(str(v) for v in (data.get(key) or []))

        return cls(
            piece_id=str(data.get("pieceId", "")),
            name=str(data.get("name", "")),
            type=str(data.get("type", "")),
            asset_level=str(data.get("assetLevel", "A1")),
            status=str(data.get("status", "draft")),
            language=str(data.get("language", "")),
            framework=str(data.get("framework", "")),
            runtime=str(data.get("runtime", "")),
            project_scope=str(data.get("projectScope", "shared")),
            contract_ids=_list("contractIds"),
            capability_ids=_list("capabilityIds"),
            search_keys=_list("searchKeys"),
            facet_tags=_list("facetTags"),
            domain_tags=_list("domainTags"),
            customer_use_case_tags=_list("customerUseCaseTags"),
            source_mode=str(data.get("sourceMode", "ryzhuk_generated")),
            owner_authorized=bool(data.get("ownerAuthorized", True)),
            reuse_level=str(data.get("reuseLevel", "R2")),
            inputs=_list("inputs"),
            outputs=_list("outputs"),
            dependencies=_list("dependencies"),
            required_env=_list("requiredEnv"),
            files=_list("files"),
            entrypoints=_list("entrypoints"),
            tests=_list("tests"),
            test_status=str(data.get("testStatus", "not_tested")),
            last_sandbox_result=str(data.get("lastSandboxResult", "")),
            usage_count=int(data.get("usageCount", 0)),
            success_count=int(data.get("successCount", 0)),
            known_failures=_list("knownFailures"),
            adaptation_notes=str(data.get("adaptationNotes", "")),
            when_to_use=str(data.get("whenToUse", "")),
            when_not_to_use=str(data.get("whenNotToUse", "")),
            quality_score=int(data.get("qualityScore", 0)),
            token_saving_estimate=str(data.get("tokenSavingEstimate", "")),
            visibility=str(data.get("visibility", "owner_private")),
            sensitive=bool(data.get("sensitive", False)),
            client_export_allowed=bool(data.get("clientExportAllowed", False)),
            client_import_instructions=str(data.get("clientImportInstructions", "")),
            stable_api=bool(data.get("stableApi", False)),
            copy_paste_ready=bool(data.get("copyPasteReady", False)),
            training_candidate=bool(data.get("trainingCandidate", False)),
            training_approved=bool(data.get("trainingApproved", False)),
            last_reviewed=str(data.get("lastReviewed", "")),
        )

    def can_transition_to(self, new_status: str) -> bool:
        return new_status in ALLOWED_TRANSITIONS.get(self.status, ())


@dataclass(frozen=True)
class CodePieceUsage:
    """Registrazione d'uso di un pezzo (`rz.data.code_piece_usage` 1.0)."""

    piece_id: str
    task_id: str
    used_by_model: str
    used_in_files: tuple[str, ...] = ()
    result: str = ""
    tests: str = ""
    bugs: str = ""
    adaptations: str = ""
    token_saving_estimate: str = ""
    reuse_again: str = "yes"
    notes: str = ""
    recorded_at: str = ""

    CONTRACT_TYPE: ClassVar[str] = "code-piece-usage"
    REUSE_AGAIN_VALUES: ClassVar[tuple[str, ...]] = ("yes", "no", "with caution")

    def __post_init__(self) -> None:
        require_text("piece_id", self.piece_id)
        _choice("reuse_again", self.reuse_again, self.REUSE_AGAIN_VALUES)
        for field_name in ("result", "bugs", "adaptations", "notes"):
            hit = find_sensitive(str(getattr(self, field_name)))
            if hit:
                raise ContractValidationError(
                    f"dato sensibile nel campo {field_name}: {hit[:4]}***"
                )
        if not self.recorded_at:
            object.__setattr__(self, "recorded_at", utc_now())

    def to_dict(self) -> dict:
        return {
            "pieceId": self.piece_id,
            "taskId": self.task_id,
            "usedByModel": self.used_by_model,
            "usedInFiles": list(self.used_in_files),
            "result": self.result,
            "tests": self.tests,
            "bugs": self.bugs,
            "adaptations": self.adaptations,
            "tokenSavingEstimate": self.token_saving_estimate,
            "reuseAgain": self.reuse_again,
            "notes": self.notes,
            "recordedAt": self.recorded_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CodePieceUsage":
        return cls(
            piece_id=str(data.get("pieceId", "")),
            task_id=str(data.get("taskId", "")),
            used_by_model=str(data.get("usedByModel", "")),
            used_in_files=tuple(str(v) for v in (data.get("usedInFiles") or [])),
            result=str(data.get("result", "")),
            tests=str(data.get("tests", "")),
            bugs=str(data.get("bugs", "")),
            adaptations=str(data.get("adaptations", "")),
            token_saving_estimate=str(data.get("tokenSavingEstimate", "")),
            reuse_again=str(data.get("reuseAgain", "yes")),
            notes=str(data.get("notes", "")),
            recorded_at=str(data.get("recordedAt", "")),
        )


register_contract(CodePiece.CONTRACT_TYPE, "1.0", CodePiece)
register_contract(CodePieceUsage.CONTRACT_TYPE, "1.0", CodePieceUsage)
