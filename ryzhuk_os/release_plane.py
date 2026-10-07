"""Release plane composing quality, provenance, approval and environment gates."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass(frozen=True)
class ReleaseRequest:
    artifact_id: str
    version: str
    target: str = "staging"
    checksum: str = ""
    evidence: tuple[str, ...] = ()
    sbom_ref: str = ""
    rollback_ref: str = ""
    approval: bool = False
    deployment_lease: str = ""

    def validate(self):
        if not self.artifact_id.strip() or not self.version.strip():
            raise ValueError("artifact_id/version required")
        if self.target not in {"staging", "production"}:
            raise ValueError("invalid release target")
        if self.target == "production" and not self.approval:
            raise ValueError("owner approval required for production")
        if not self.evidence:
            raise ValueError("release evidence required")
        if not self.rollback_ref:
            raise ValueError("rollback reference required")
        if self.target == "production" and not self.deployment_lease:
            raise ValueError("deployment lease required")


@dataclass
class ReleaseRecord:
    release_id: str
    request: ReleaseRequest
    status: str = "candidate"
    blockers: list[str] = field(default_factory=list)

    def to_dict(self):
        return {
            "releaseId": self.release_id,
            "request": self.request.__dict__,
            "status": self.status,
            "blockers": list(self.blockers),
        }


class ReleasePlane:
    def __init__(
        self,
        *,
        verify_artifact: Callable[[str, str], bool] | None = None,
        verify_environment: Callable[[str], bool] | None = None,
        audit: Callable[[dict[str, Any]], None] | None = None,
    ):
        self.verify_artifact = verify_artifact or (lambda a, c: bool(a and c))
        self.verify_environment = verify_environment or (lambda _: True)
        self.audit = audit
        self.records = {}

    def candidate(self, request: ReleaseRequest) -> ReleaseRecord:
        request.validate()
        r = ReleaseRecord(
            "rel_"
            + hashlib.sha256(
                (request.artifact_id + request.version).encode()
            ).hexdigest()[:16],
            request,
        )
        if not self.verify_artifact(request.artifact_id, request.checksum):
            r.blockers.append("artifact verification failed")
        if not self.verify_environment(request.target):
            r.blockers.append("environment gate failed")
        if not request.sbom_ref:
            r.blockers.append("SBOM evidence missing")
        if r.blockers:
            r.status = "blocked"
        self.records[r.release_id] = r
        self._emit(r)
        return r

    def promote(self, release_id: str) -> ReleaseRecord:
        r = self.records[release_id]
        if r.blockers:
            raise ValueError("release blocked: " + ", ".join(r.blockers))
        r.status = "released"
        self._emit(r)
        return r

    def _emit(self, r):
        if self.audit:
            self.audit({"event": "release." + r.status, "release": r.to_dict()})
