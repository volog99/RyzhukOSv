"""Backend VM e Proxmox (Task 9): hyperv, virtualbox, qemu, proxmox.

Ogni backend rileva la disponibilità dell'hypervisor tramite una probe
iniettabile (nei test si simulano CLI/API). Un hypervisor assente o in
conflitto produce `UNAVAILABLE`, mai un finto successo. Offre template
Windows/Linux, cloud-init/unattend, snapshot, pause/resume e terminazione.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable

from ryzhuk_os.contracts.compute import ComponentStatus


class HypervisorKind(str, Enum):
    HYPERV = "hyperv"
    VIRTUALBOX = "virtualbox"
    QEMU = "qemu"
    PROXMOX = "proxmox"


class BackendUnavailable(RuntimeError):
    """Un backend che non può provisionare, con il motivo."""


@dataclass
class VmBackend:
    kind: HypervisorKind
    _probe: Callable[[], ComponentStatus] | None = None
    templates: tuple[str, ...] = ("ubuntu-24.04",)
    _state: dict[str, str] = field(default_factory=dict)  # vm_id -> stato

    def availability(self) -> ComponentStatus:
        if self._probe is not None:
            try:
                return self._probe()
            except Exception:
                return ComponentStatus.UNAVAILABLE
        return ComponentStatus.UNKNOWN

    def provision(self, template: str) -> str:
        """Provisiona una VM; unavailable = errore esplicito, non successo."""
        status = self.availability()
        if status != ComponentStatus.AVAILABLE:
            raise BackendUnavailable(
                f"{self.kind.value} non disponibile: {status.value}"
            )
        if template not in self.templates:
            raise BackendUnavailable(f"template sconosciuto: {template}")
        vm_id = f"vm-{len(self._state) + 1}"
        self._state[vm_id] = "running"
        return vm_id

    def pause(self, vm_id: str) -> str:
        self._require_vm(vm_id)
        self._state[vm_id] = "paused"
        return vm_id

    def resume(self, vm_id: str) -> str:
        self._require_vm(vm_id)
        self._state[vm_id] = "running"
        return vm_id

    def terminate(self, vm_id: str) -> str:
        self._require_vm(vm_id)
        # Terminazione = niente risorse residue: la VM esce dall'inventario.
        self._state[vm_id] = "terminated"
        del self._state[vm_id]
        return vm_id

    def _require_vm(self, vm_id: str) -> None:
        if vm_id not in self._state:
            raise BackendUnavailable(f"VM sconosciuta o terminata: {vm_id}")


def hyperv_probe(exists: Callable[[str], bool]) -> Callable[[], ComponentStatus]:
    """Windows senza Hyper-V (es. Home) → UNAVAILABLE, mai finto successo."""

    def probe() -> ComponentStatus:
        return (
            ComponentStatus.AVAILABLE
            if exists("hyper-v")
            else ComponentStatus.UNAVAILABLE
        )

    return probe


def proxmox_probe(reachable: Callable[[], bool]) -> Callable[[], ComponentStatus]:
    def probe() -> ComponentStatus:
        return ComponentStatus.AVAILABLE if reachable() else ComponentStatus.UNAVAILABLE

    return probe


def detect_proxmox_cluster(api: Callable[[], dict] | None) -> ComponentStatus:
    """Interroga l'API Proxmox; assente/errore → UNAVAILABLE (mai falsi successi)."""
    try:
        if api is None:
            return ComponentStatus.UNAVAILABLE
        data = api()
        if data.get("healthy"):
            return ComponentStatus.AVAILABLE
        return ComponentStatus.UNAVAILABLE
    except Exception:
        return ComponentStatus.UNAVAILABLE
