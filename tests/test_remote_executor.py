import unittest

from ryzhuk_os.contracts.model_management import RemoteComputeLease
from ryzhuk_os.remote_executor import (
    LeaseError,
    RemoteExecutor,
    checksum_bytes,
    lease_active,
    require_lease,
)

FUTURE = "2030-01-01T00:00:00Z"
NOW = "2029-01-01T00:00:00Z"
PAST = "2000-01-01T00:00:00Z"


def _lease(
    operations=("train",), allow_terminate=False, expires_at=FUTURE, budget="10"
):
    return RemoteComputeLease(
        id="l1",
        provider="runpod",
        instance="gpu-1",
        expires_at=expires_at,
        budget_usd=budget,
        operations=operations,
        allow_terminate=allow_terminate,
    )


class TestRemoteExecutor(unittest.TestCase):
    def test_an_expired_lease_is_not_active(self):
        self.assertFalse(lease_active(_lease(expires_at=PAST), NOW))

    def test_an_expired_lease_blocks_every_command(self):
        executor = RemoteExecutor(now=NOW)
        with self.assertRaises(LeaseError):
            executor.run(_lease(expires_at=PAST), "train")

    def test_a_non_allowlisted_operation_is_blocked(self):
        executor = RemoteExecutor(now=NOW)
        with self.assertRaises(LeaseError):
            executor.run(_lease(operations=("train",)), "download_model")

    def test_stop_and_terminate_are_distinct_permissions(self):
        executor = RemoteExecutor(now=NOW)
        lease = _lease(operations=("train", "stop"), allow_terminate=False)
        self.assertEqual(executor.stop(lease)["status"], "stopped")
        with self.assertRaises(LeaseError):
            executor.terminate(lease)

    def test_terminate_requires_an_explicit_capability(self):
        executor = RemoteExecutor(now=NOW)
        self.assertEqual(
            executor.terminate(_lease(allow_terminate=True))["status"], "terminated"
        )

    def test_the_cost_ceiling_is_enforced(self):
        executor = RemoteExecutor(now=NOW)
        lease = _lease(budget="10")
        executor.run(lease, "train", cost=8.0)
        with self.assertRaises(LeaseError):
            executor.run(lease, "train", cost=3.0)

    def test_download_is_verified_with_a_checksum(self):
        executor = RemoteExecutor(now=NOW)
        payload = b"checkpoint-bytes"
        lease = _lease(operations=("download",))
        executor.download(lease, checksum_bytes(payload), payload)

    def test_a_checksum_mismatch_is_blocked(self):
        executor = RemoteExecutor(now=NOW)
        lease = _lease(operations=("download",))
        with self.assertRaises(LeaseError):
            executor.download(lease, "deadbeef", b"checkpoint-bytes")

    def test_an_operation_without_a_lease_is_refused(self):
        from ryzhuk_os.contracts.common import ContractValidationError

        with self.assertRaises(ContractValidationError):
            require_lease(None)


if __name__ == "__main__":
    unittest.main()
