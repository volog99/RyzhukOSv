"""L'Experience Lake: eventi append-only e record normalizzati.

Tre livelli: Event Vault (append-only), Experience Store (normalizzato con
stati, quarantena e retention) e Training Data Factory (Task 5). I segreti e i
dati non autorizzati finiscono in quarantena, non nei dataset. La revoca
esclude un record per sempre. I record scaduti non entrano nel training.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from agenthub.contracts.common import ContractValidationError, require_text, utc_now

STATES = (
    "captured",
    "normalized",
    "quarantined",
    "verified",
    "training_eligible",
    "approved",
    "used",
    "revoked",
)

SECRET_MARKERS = ("sk-", "api_key", "password", "token=", "bearer ")


def contains_secret(text: str) -> bool:
    lowered = (text or "").lower()
    return any(marker in lowered for marker in SECRET_MARKERS)


@dataclass(frozen=True)
class ExperienceRecord:
    id: str
    category: str
    text: str = ""
    scope: str = ""
    model: str = ""
    provenance: tuple[str, ...] = ()
    state: str = "captured"
    created_at: str = field(default_factory=utc_now)
    expires_at: str = ""
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("category", self.category)
        if self.state not in STATES:
            raise ContractValidationError("unknown state: " + self.state)


class ExperienceStore:
    def __init__(self) -> None:
        self._records: dict[str, ExperienceRecord] = {}

    def capture(self, record: ExperienceRecord) -> ExperienceRecord:
        """Acquisisce un record. Append-only: un id duplicato è rifiutato."""
        if record.id in self._records:
            raise ContractValidationError("duplicate record id: " + record.id)
        self._records[record.id] = record
        return record

    def normalize(self, record_id: str) -> ExperienceRecord:
        """Normalizza; un record con segreti finisce in quarantena."""
        record = self._require(record_id)
        if record.state != "captured":
            raise ContractValidationError("only a captured record can be normalized")
        if contains_secret(record.text):
            return self._set(record_id, replace(record, state="quarantined"))
        return self._set(record_id, replace(record, state="normalized"))

    def verify(self, record_id: str) -> ExperienceRecord:
        record = self._require(record_id)
        if record.state != "normalized":
            raise ContractValidationError("only a normalized record can be verified")
        return self._set(record_id, replace(record, state="verified"))

    def mark_training_eligible(self, record_id: str) -> ExperienceRecord:
        record = self._require(record_id)
        if record.state != "verified":
            raise ContractValidationError("only a verified record can be training eligible")
        return self._set(record_id, replace(record, state="training_eligible"))

    def revoke(self, record_id: str) -> ExperienceRecord:
        record = self._require(record_id)
        return self._set(record_id, replace(record, state="revoked"))

    def eligible_records(self, category: str = "") -> tuple[ExperienceRecord, ...]:
        """I record utilizzabili per il training: training_eligible, non revocati, non scaduti."""
        out = []
        for record in self._records.values():
            if record.state != "training_eligible":
                continue
            if category and record.category != category:
                continue
            if record.expires_at and record.expires_at <= utc_now():
                continue
            out.append(record)
        return tuple(out)

    def records(self) -> tuple[ExperienceRecord, ...]:
        return tuple(self._records.values())

    def _require(self, record_id: str) -> ExperienceRecord:
        record = self._records.get(record_id)
        if record is None:
            raise KeyError(record_id)
        return record

    def _set(self, record_id: str, record: ExperienceRecord) -> ExperienceRecord:
        self._records[record_id] = record
        return record
