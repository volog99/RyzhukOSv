"""La pipeline Artifact/Evidence: checksum, versioni e provenienza.

La sezione 11 chiede provenance e firma per le release; il contratto Artifact
della fase 6 conserva gia sha256, versione, autore, modello e catena di
provenienza. Qui si calcolano i checksum, si creano artefatti e prove collegate e
si verifica l integrita di un contenuto prima di fidarsene.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace

from ryzhuk_os.contracts.artifacts import (
    ApprovalState,
    Artifact,
    Evidence,
    EvidenceKind,
)
from ryzhuk_os.contracts.common import ContractValidationError, require_text


def checksum(content: str | bytes) -> str:
    data = content.encode("utf-8") if isinstance(content, str) else content
    return hashlib.sha256(data).hexdigest()


def verify(content: str | bytes, expected_sha256: str) -> bool:
    return checksum(content) == expected_sha256


def fingerprint(payload: dict) -> str:
    """Un checksum stabile e canonico, indipendente dall ordine delle chiavi."""
    return checksum(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    )


@dataclass(frozen=True)
class ProvenanceRecord:
    """Chi, con che cosa e da quali input ha prodotto un artefatto."""

    author_role: str
    work_order_id: str
    project_id: str
    model_provider: str = ""
    model_name: str = ""
    model_id: str = ""
    model_snapshot: str = ""
    inputs: tuple[str, ...] = ()
    tool_calls: tuple[str, ...] = ()
    environment: dict = field(default_factory=dict)

    def __post_init__(self):
        require_text("author_role", self.author_role)
        require_text("work_order_id", self.work_order_id)
        require_text("project_id", self.project_id)


class ArtifactPipeline:
    """Crea artefatti versionati con checksum e prove collegate."""

    def record(
        self,
        *,
        artifact_id: str,
        kind: str,
        uri: str,
        version: str,
        content: str | bytes,
        provenance: ProvenanceRecord,
        license: str = "",
        tests: tuple[str, ...] = (),
        previous: Artifact | None = None,
    ) -> Artifact:
        digest = checksum(content)
        chain: tuple[str, ...] = ()
        if previous is not None:
            if previous.sha256 == digest:
                raise ContractValidationError(
                    "an artifact must change content to start a new version"
                )
            chain = (previous.id, previous.sha256)
        return Artifact(
            id=artifact_id,
            project_id=provenance.project_id,
            work_order_id=provenance.work_order_id,
            kind=kind,
            uri=uri,
            sha256=digest,
            version=version,
            author_role=provenance.author_role,
            model_provider=provenance.model_provider,
            model_name=provenance.model_name,
            model_id=provenance.model_id,
            model_snapshot=provenance.model_snapshot,
            inputs=provenance.inputs,
            tool_calls=provenance.tool_calls,
            environment=provenance.environment,
            tests=tests,
            license=license,
            provenance=chain,
        )

    def evidence(
        self,
        *,
        evidence_id: str,
        artifact: Artifact,
        kind: EvidenceKind,
        uri: str,
        produced_by: str,
        summary: str,
        data: dict | None = None,
    ) -> Evidence:
        """Una prova collegata all artefatto e ancorata allo stesso checksum."""
        return Evidence(
            id=evidence_id,
            work_order_id=artifact.work_order_id,
            kind=kind,
            uri=uri,
            sha256=artifact.sha256,
            produced_by=produced_by,
            summary=summary,
            artifact_id=artifact.id,
            data=dict(data or {}),
        )

    def review(self, artifact: Artifact) -> Artifact:
        """Un artefatto diventa revisionato da chiunque, ma si approva dopo."""
        if artifact.approval_state is not ApprovalState.DRAFT:
            raise ContractValidationError("only a draft artifact can be reviewed")
        return replace(
            artifact,
            approval_state=ApprovalState.REVIEWED,
            revision=artifact.revision + 1,
        )

    def approve(self, artifact: Artifact) -> Artifact:
        if artifact.approval_state is not ApprovalState.REVIEWED:
            raise ContractValidationError("only a reviewed artifact can be approved")
        return replace(
            artifact,
            approval_state=ApprovalState.APPROVED,
            revision=artifact.revision + 1,
        )

    def reject(self, artifact: Artifact) -> Artifact:
        if artifact.approval_state is ApprovalState.APPROVED:
            raise ContractValidationError("an approved artifact cannot be rejected")
        return replace(
            artifact,
            approval_state=ApprovalState.REJECTED,
            revision=artifact.revision + 1,
        )

    @staticmethod
    def release_signature(artifact: Artifact) -> str:
        """La firma di release e il checksum dell artefatto, verificabile in ogni momento."""
        if artifact.approval_state is not ApprovalState.APPROVED:
            raise ContractValidationError(
                "only an approved artifact carries a release signature"
            )
        return artifact.sha256

    @staticmethod
    def tamper_free(content: str | bytes, artifact: Artifact) -> bool:
        return verify(content, artifact.sha256)
