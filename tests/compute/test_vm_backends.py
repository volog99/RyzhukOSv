"""Backend VM e Proxmox (Task 9).

Include il Review Focus test 4: `test_unavailable_backend_is_explicit`.
"""

from __future__ import annotations

import unittest

from ryzhuk_os.compute.adapters.vm_backends import (
    BackendUnavailable,
    HypervisorKind,
    VmBackend,
    detect_proxmox_cluster,
    hyperv_probe,
    proxmox_probe,
)
from ryzhuk_os.contracts.compute import ComponentStatus


class TestUnavailableBackendIsExplicit(unittest.TestCase):
    def test_unavailable_backend_is_explicit(self):
        # Hydpervisor assente (es. Windows Home senza Hyper-V) → UNAVAILABLE.
        backend = VmBackend(
            HypervisorKind.HYPERV, _probe=hyperv_probe(exists=lambda c: False)
        )
        self.assertEqual(backend.availability(), ComponentStatus.UNAVAILABLE)
        with self.assertRaises(BackendUnavailable):
            backend.provision("ubuntu-24.04")  # mai un finto successo

    def test_available_backend_provisions(self):
        backend = VmBackend(
            HypervisorKind.HYPERV, _probe=hyperv_probe(exists=lambda c: c == "hyper-v")
        )
        vm_id = backend.provision("ubuntu-24.04")
        self.assertEqual(vm_id, "vm-1")

    def test_unknown_template_rejected(self):
        backend = VmBackend(
            HypervisorKind.QEMU,
            _probe=lambda: ComponentStatus.AVAILABLE,
        )
        with self.assertRaises(BackendUnavailable):
            backend.provision("windows-95")


class TestProxmox(unittest.TestCase):
    def test_unreachable_proxmox_is_unavailable(self):
        backend = VmBackend(
            HypervisorKind.PROXMOX, _probe=proxmox_probe(reachable=lambda: False)
        )
        self.assertEqual(backend.availability(), ComponentStatus.UNAVAILABLE)

    def test_proxmox_cluster_healthy(self):
        self.assertEqual(
            detect_proxmox_cluster(lambda: {"healthy": True}), ComponentStatus.AVAILABLE
        )

    def test_proxmox_api_error_is_unavailable(self):
        def boom():
            raise OSError("rete assente")

        self.assertEqual(detect_proxmox_cluster(boom), ComponentStatus.UNAVAILABLE)


class TestLifecycle(unittest.TestCase):
    def test_pause_resume_terminate(self):
        backend = VmBackend(
            HypervisorKind.QEMU, _probe=lambda: ComponentStatus.AVAILABLE
        )
        vm_id = backend.provision("ubuntu-24.04")
        self.assertEqual(backend.pause(vm_id), vm_id)
        self.assertEqual(backend.resume(vm_id), vm_id)
        self.assertEqual(backend.terminate(vm_id), vm_id)
        with self.assertRaises(BackendUnavailable):
            backend.pause(vm_id)  # terminata: non più gestibile


if __name__ == "__main__":
    unittest.main()
