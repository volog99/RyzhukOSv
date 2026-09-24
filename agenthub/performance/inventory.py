"""Inventario hardware/runtime (Task 5).

Raccoglie CPU, RAM, GPU/VRAM, dischi, driver, OS, termiche (quando leggibili) e
runtime AI. Un sensore mancante produce `unknown` (None), mai zero: confondere
"non ho letto" con "è a zero" corrompe ogni benchmark successivo.

Usa solo moduli della libreria standard più reader opzionali iniettati (GPU via
`torch`/`nvidia-smi` se presenti). Nessun dato inventato.
"""

from __future__ import annotations

import os
import platform
import shutil
import sys
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class HardwareInventory:
    os: str = "unknown"
    os_version: str = "unknown"
    cpu_model: str = "unknown"
    cpu_cores: int | None = None
    ram_gb: int | None = None
    gpu_model: str = "unknown"
    vram_gb: int | None = None
    disks_gb: dict[str, int] = field(default_factory=dict)
    thermals_c: float | None = None
    ai_runtimes: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "os": self.os,
            "osVersion": self.os_version,
            "cpuModel": self.cpu_model,
            "cpuCores": self.cpu_cores,
            "ramGb": self.ram_gb,
            "gpuModel": self.gpu_model,
            "vramGb": self.vram_gb,
            "disksGb": self.disks_gb,
            "thermalsC": self.thermals_c,
            "aiRuntimes": list(self.ai_runtimes),
        }


def _total_ram_gb() -> int | None:
    try:
        if sys.platform.startswith("win"):
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_uint32),
                    ("dwMemoryLoad", ctypes.c_uint32),
                    ("ullTotalPhys", ctypes.c_uint64),
                    ("ullAvailPhys", ctypes.c_uint64),
                    ("ullTotalPageFile", ctypes.c_uint64),
                    ("ullAvailPageFile", ctypes.c_uint64),
                    ("ullTotalVirtual", ctypes.c_uint64),
                    ("ullAvailVirtual", ctypes.c_uint64),
                    ("ullAvailExtendedVirtual", ctypes.c_uint64),
                ]

            status = MEMORYSTATUSEX()
            status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            return int(status.ullTotalPhys // (1024**3))
        # POSIX: lettura da /proc/meminfo
        with open("/proc/meminfo", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    return kb // (1024**2)
    except Exception:
        return None
    return None


def _disk_usage_gb() -> dict[str, int]:
    out: dict[str, int] = {}
    try:
        if sys.platform.startswith("win"):
            drives = [
                f"{letter}:\\"
                for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                if os.path.exists(f"{letter}:\\")
            ]
        else:
            drives = ["/"]
        for drive in drives:
            try:
                usage = shutil.disk_usage(drive)
                out[drive] = usage.total // (1024**3)
            except OSError:
                continue
    except Exception:
        pass
    return out


def collect_inventory(
    gpu_reader: Callable[[], tuple[str, int | None]] | None = None,
    thermal_reader: Callable[[], float | None] | None = None,
    runtime_reader: Callable[[], tuple[str, ...]] | None = None,
) -> HardwareInventory:
    cpu_model = platform.processor() or "unknown"
    cores = os.cpu_count()

    gpu_model = "unknown"
    vram = None
    reader = gpu_reader or _default_gpu_reader
    try:
        gpu_model, vram = reader()
    except Exception:
        gpu_model, vram = "unknown", None

    thermal: float | None = None
    if thermal_reader is not None:
        try:
            thermal = thermal_reader()
        except Exception:
            thermal = None

    runtimes: tuple[str, ...] = ()
    if runtime_reader is not None:
        try:
            runtimes = runtime_reader()
        except Exception:
            runtimes = ()

    return HardwareInventory(
        os=os.name or "unknown",
        os_version=platform.platform() or "unknown",
        cpu_model=cpu_model,
        cpu_cores=cores,
        ram_gb=_total_ram_gb(),
        gpu_model=gpu_model,
        vram_gb=vram,
        disks_gb=_disk_usage_gb(),
        thermals_c=thermal,
        ai_runtimes=runtimes,
    )


def _default_gpu_reader() -> tuple[str, int | None]:
    """GPU via torch se disponibile; altrimenti unknown."""
    try:
        import torch

        if torch.cuda.is_available():
            name = torch.cuda.get_device_name(0)
            props = torch.cuda.get_device_properties(0)
            vram = int(props.total_memory // (1024**3)) if props.total_memory else None
            return name, vram
    except Exception:
        pass
    return "unknown", None
