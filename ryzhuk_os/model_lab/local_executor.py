"""Executor locale reale del Model Lab (T-011b, RFC-002 §3.2).

Avvia `train_lora.py` come processo figlio sotto un compute lease governato
(`compute.control.ControlService`, riusato e non reimplementato): kill switch
globale, budget zero e scadenza massima. Il processo figlio scrive righe JSON
di avanzamento (passo, loss, VRAM) su stdout; questo modulo le raccoglie, le
registra e applica il kill switch entro pochi secondi lasciando un checkpoint
valido. `command_factory` e' iniettabile per i test (processo figlio simulato).
"""

from __future__ import annotations

import json
import queue
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

DEFAULT_KILL_GRACE_SECONDS = 5.0
DEFAULT_POLL_SECONDS = 0.1


class LocalGpuExecutionError(RuntimeError):
    """Il processo figlio ha fallito senza intervento del kill switch."""


def default_command(recipe_path: Path, output_dir: Path) -> list[str]:
    return [
        sys.executable,
        "-m",
        "ryzhuk_os.model_lab.train_lora",
        str(recipe_path),
        str(output_dir),
    ]


def _read_all(stream) -> list[str]:
    if stream is None:
        return []
    try:
        return stream.readlines()
    finally:
        try:
            stream.close()
        except Exception:  # noqa: BLE001 - la chiusura dello stream non deve propagare
            pass


def _reader_thread(stream, sink: "queue.Queue[str | None]") -> None:
    try:
        for line in iter(stream.readline, ""):
            if not line:
                break
            sink.put(line)
    finally:
        try:
            stream.close()
        except Exception:  # noqa: BLE001 - la chiusura dello stream non deve propagare
            pass
        sink.put(None)  # sentinella: stream terminato


@dataclass
class LocalGpuExecutor:
    """Orchestra un run di addestramento reale come processo figlio sorvegliato."""

    control_service: object | None = None
    command_factory: Callable[[Path, Path], list[str]] = field(default=default_command)
    kill_grace_seconds: float = DEFAULT_KILL_GRACE_SECONDS
    poll_seconds: float = DEFAULT_POLL_SECONDS

    def run(
        self,
        *,
        recipe_path: Path,
        output_dir: Path,
        lease_id: str = "",
        max_duration_seconds: float | None = None,
        on_progress: Callable[[dict], None] | None = None,
    ) -> dict:
        output_dir.mkdir(parents=True, exist_ok=True)
        argv = self.command_factory(recipe_path, output_dir)
        process = subprocess.Popen(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        out_q: "queue.Queue[str | None]" = queue.Queue()
        err_lines: list[str] = []
        out_thread = threading.Thread(
            target=_reader_thread, args=(process.stdout, out_q), daemon=True
        )
        out_thread.start()
        err_thread = threading.Thread(
            target=lambda: err_lines.extend(_read_all(process.stderr)), daemon=True
        )
        err_thread.start()

        progress: list[dict] = []
        started = time.time()
        stopped_reason = ""
        stream_done = False

        while True:
            if self._kill_switch_active():
                stopped_reason = "kill switch attivo"
                break
            if (
                max_duration_seconds is not None
                and (time.time() - started) > max_duration_seconds
            ):
                stopped_reason = "durata massima superata"
                break
            try:
                line = out_q.get(timeout=self.poll_seconds)
            except queue.Empty:
                line = ""
            if line is None:
                stream_done = True
            elif line:
                entry = _parse_progress_line(line)
                if entry is not None:
                    progress.append(entry)
                    if on_progress is not None:
                        on_progress(entry)
            if stream_done and process.poll() is not None:
                break

        if stopped_reason:
            self._terminate(process)
            checkpoint_valid = _checkpoint_valid(output_dir)
            return {
                "status": "cancelled",
                "reason": stopped_reason,
                "progress": progress,
                "checkpoint_valid": checkpoint_valid,
                "adapter_path": "",
                "final_loss": (
                    progress[-1]["loss"]
                    if progress and "loss" in progress[-1]
                    else None
                ),
                "vram_peak_gb": _max_vram(progress),
            }

        process.wait()
        # drena eventuali righe residue arrivate dopo l'uscita del processo
        while True:
            try:
                line = out_q.get_nowait()
            except queue.Empty:
                break
            if line:
                entry = _parse_progress_line(line)
                if entry is not None:
                    progress.append(entry)
                    if on_progress is not None:
                        on_progress(entry)

        if process.returncode != 0:
            detail = "".join(err_lines)[-2000:]
            return {
                "status": "failed",
                "reason": detail or f"exit code {process.returncode}",
                "progress": progress,
                "checkpoint_valid": _checkpoint_valid(output_dir),
                "adapter_path": "",
                "final_loss": (
                    progress[-1]["loss"]
                    if progress and "loss" in progress[-1]
                    else None
                ),
                "vram_peak_gb": _max_vram(progress),
            }

        completion = next(
            (
                entry
                for entry in reversed(progress)
                if entry.get("stage") == "completed"
            ),
            {},
        )
        return {
            "status": "completed",
            "reason": "",
            "progress": progress,
            "checkpoint_valid": _checkpoint_valid(output_dir),
            "adapter_path": completion.get("adapterPath", ""),
            "final_loss": completion.get("finalLoss", _last_loss(progress)),
            "vram_peak_gb": _max_vram(progress),
        }

    def _kill_switch_active(self) -> bool:
        control = self.control_service
        if control is None:
            return False
        checker = getattr(control, "automation_paused", None)
        if not callable(checker):
            return False
        try:
            return bool(checker())
        except (
            Exception
        ):  # noqa: BLE001 - un controllo rotto non deve bloccare la sorveglianza
            return False

    def _terminate(self, process: subprocess.Popen) -> None:
        if process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=self.kill_grace_seconds)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=self.kill_grace_seconds)


def _parse_progress_line(line: str) -> dict | None:
    line = line.strip()
    if not line:
        return None
    try:
        return json.loads(line)
    except json.JSONDecodeError:
        return None


def _last_loss(progress: list[dict]) -> float | None:
    for entry in reversed(progress):
        if "loss" in entry:
            return entry["loss"]
    return None


def _max_vram(progress: list[dict]) -> float | None:
    values = [entry["vramPeakGb"] for entry in progress if "vramPeakGb" in entry]
    return max(values) if values else None


def _checkpoint_valid(output_dir: Path) -> bool:
    state_path = output_dir / "checkpoint" / "state.json"
    if not state_path.exists():
        return False
    try:
        data = json.loads(state_path.read_text())
    except (json.JSONDecodeError, OSError):
        return False
    return bool(data.get("valid")) and isinstance(data.get("step"), int)
