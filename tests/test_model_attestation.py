from types import SimpleNamespace
import pytest

from ryzhuk_os.model_attestation import attest_artifact
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.model_management import ModelArtifact

def artifact():
    return ModelArtifact(
        id="a1",
        hash="a" * 64,
        kind="lora",
        base_id="base",
        provenance=("base", "recipe", "dataset"),
    )

def test_attestation_accepts_local_artifact():
    result = attest_artifact(artifact())
    assert result.sha256 == "a" * 64
    assert result.execution == "local"

def test_remote_attestation_requires_lease():
    with pytest.raises(ContractValidationError):
        attest_artifact(artifact(), execution="remote")

def test_invalid_hash_is_rejected():
    bad = ModelArtifact(
        id="a2", hash="bad", kind="lora", provenance=("base",)
    )
    with pytest.raises(ContractValidationError):
        attest_artifact(bad)

def test_remote_attestation_records_lease():
    result = attest_artifact(artifact(), execution="remote", lease_id="lease-1")
    assert result.lease_id == "lease-1"
