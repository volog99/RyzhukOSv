import os
import unittest

from ryzhuk_os.remote_adapters import (
    RemoteAdapterError,
    RunPodAdapter,
    RunPodConfig,
    SSHConfig,
    SSHRemoteAdapter,
)


class RemoteAdapterTests(unittest.TestCase):
    def test_ssh_requires_host_identity_and_known_hosts(self):
        with self.assertRaises(RemoteAdapterError):
            SSHRemoteAdapter(SSHConfig(host="", user="", known_hosts=""))

    def test_runpod_requires_endpoint_and_token(self):
        old = os.environ.get("RUNPOD_API_KEY")
        try:
            os.environ.pop("RUNPOD_API_KEY", None)
            with self.assertRaises(RemoteAdapterError):
                RunPodAdapter(RunPodConfig(endpoint="https://example.invalid/graphql"))
        finally:
            if old is not None:
                os.environ["RUNPOD_API_KEY"] = old


if __name__ == "__main__":
    unittest.main()
