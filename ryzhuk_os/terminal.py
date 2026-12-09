"""Un terminale vero dentro la plancia.

Un agente che sa solo lanciare comandi one-shot non puo' restare su un server di
sviluppo, aprire un REPL, attaccarsi con `pdb` a un errore. Un terminale con uno
stato che sopravvive fra un comando e l'altro cambia la specie: `cd`, le variabili
d'ambiente, un virtualenv attivato restano al loro posto.

Il terminale vero e' un PTY: su Windows si usa `pywinpty` (ConPTY), altrove il
modulo `pty` della libreria standard. Dove non c'e' nessuno dei due si ripiega su
un processo con le pipe, che esegue i comandi e riporta l'output senza TTY: meno
interattivo, ma il lavoro sporco lo fa lo stesso.

La classe `Terminal` espone un flusso di byte in entrata e in uscita e un `run`
per chi vuole «un comando, e l'output che ha prodotto». E' il pezzo che poi
servira' sia al pannello (xterm.js) sia agli agenti.
"""

from __future__ import annotations

import os
import queue
import re
import shlex
import subprocess
import threading
import time

from . import enclosure

READ_CHUNK = 4096
SETTLE = 0.30  # secondi di silenzio prima di considerare finito un comando


class TerminalError(RuntimeError):
    """Qualcosa che chi usa il terminale deve leggere."""


def default_shell() -> list[str]:
    if os.name == "nt":
        return [os.environ.get("COMSPEC") or "cmd.exe"]
    return [os.environ.get("SHELL") or "/bin/bash"]


def split_command(command) -> list[str]:
    """Una riga di comando diventa una lista, con le regole della piattaforma."""
    if isinstance(command, (list, tuple)):
        return [str(part) for part in command]
    return shlex.split(command, posix=(os.name != "nt"))


# --------------------------------------------------------------- lato agente

TERMINAL_FENCE = re.compile(r"```(?:terminale|terminal)\s*\n(.*?)```", re.S)
MAX_PER_REPLY = 4

PROTOCOL = """Hai un terminale con stato, che sopravvive fra un comando e l'altro:
`cd`, le variabili d'ambiente e un virtualenv attivato restano al loro posto.
Per eseguire scrivi:

```terminale
cd progetto
pytest
```

Ogni riga e' un comando, eseguito nella stessa sessione, e l'output ti viene
riportato: leggilo prima di dire com'e' andata. Al massimo {max} comandi per
risposta."""


def parse(text: str) -> list[str]:
    """I comandi scritti in una risposta, nell'ordine in cui compaiono."""
    found = []
    for match in TERMINAL_FENCE.finditer(text or ""):
        for line in match.group(1).strip().splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                found.append(line)
    return found[:MAX_PER_REPLY]


# --------------------------------------------------------------------- backends


class _WinPty:
    def __init__(self, argv, cwd, cols, rows, env=None):
        from winpty import PtyProcess

        self.proc = PtyProcess.spawn(argv, cwd=cwd or None, env=env, dimensions=(rows, cols))

    def write(self, data: bytes) -> None:
        # pywinpty 3.x accetta solo str; 2.x accettava bytes: prima str, ripiego su bytes.
        # In ConPTY Invio e' CR: \r\n e \n isolato diventano \r, altrimenti la
        # riga non parte.
        data = data.replace(b"\r\n", b"\r").replace(b"\n", b"\r")
        try:
            self.proc.write(data.decode("utf-8", "replace"))
        except TypeError:
            self.proc.write(data)

    def read(self, size: int = READ_CHUNK) -> bytes:
        try:
            data = self.proc.read(size)
        except Exception:
            return b""
        if data is None:
            return b""
        if isinstance(data, str):
            return data.encode("utf-8", "replace")
        return data

    def resize(self, cols: int, rows: int) -> None:
        try:
            self.proc.setwinsize(rows, cols)
        except Exception:
            pass

    def alive(self) -> bool:
        try:
            return bool(self.proc.isalive())
        except Exception:
            return False

    def close(self) -> None:
        try:
            self.proc.terminate(force=True)
        except Exception:
            pass


class _PosixPty:
    def __init__(self, argv, cwd, cols, rows, env=None):
        import pty

        self.master, self.slave = pty.openpty()  # type: ignore[attr-defined, unused-ignore]
        self._set_winsize(cols, rows)
        self.proc = subprocess.Popen(
            argv,
            cwd=cwd or None,
            env=env,
            stdin=self.slave,
            stdout=self.slave,
            stderr=self.slave,
            preexec_fn=os.setsid,  # type: ignore[attr-defined, unused-ignore]
        )
        os.close(self.slave)

    def write(self, data: bytes) -> None:
        try:
            os.write(self.master, data)
        except OSError:
            pass

    def read(self, size: int = READ_CHUNK) -> bytes:
        try:
            return os.read(self.master, size)
        except OSError:
            return b""

    def _set_winsize(self, cols: int, rows: int) -> None:
        import fcntl
        import struct
        import termios

        try:
            fcntl.ioctl(  # type: ignore[attr-defined, unused-ignore]
                self.master,
                termios.TIOCSWINSZ,  # type: ignore[attr-defined, unused-ignore]
                struct.pack("HHHH", rows, cols, 0, 0),
            )
        except Exception:
            pass

    def resize(self, cols: int, rows: int) -> None:
        self._set_winsize(cols, rows)

    def alive(self) -> bool:
        return self.proc.poll() is None

    def close(self) -> None:
        try:
            self.proc.terminate()
        except Exception:
            pass
        try:
            os.close(self.master)
        except OSError:
            pass
        try:
            self.proc.wait(timeout=2)
        except Exception:
            pass


class _Pipe:
    """Processo con le pipe: niente TTY, ma i comandi girano lo stesso."""

    def __init__(self, argv, cwd, env=None):
        self.proc = subprocess.Popen(
            argv,
            cwd=cwd or None,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
        )

    def write(self, data: bytes) -> None:
        stdin = self.proc.stdin
        if stdin is None:
            return
        try:
            stdin.write(data)
            stdin.flush()
        except (OSError, ValueError):
            pass

    def read(self, size: int = READ_CHUNK) -> bytes:
        stdout = self.proc.stdout
        if stdout is None:
            return b""
        try:
            return os.read(stdout.fileno(), size)
        except OSError:
            return b""

    def resize(self, cols: int, rows: int) -> None:
        pass

    def alive(self) -> bool:
        return self.proc.poll() is None

    def close(self) -> None:
        try:
            self.proc.terminate()
        except Exception:
            pass
        for stream in (self.proc.stdin, self.proc.stdout):
            try:
                if stream:
                    stream.close()
            except Exception:
                pass
        try:
            self.proc.wait(timeout=2)
        except Exception:
            pass


def _start_backend(argv, cwd, cols, rows):
    """Prova il PTY vero, poi la pipe: l'importante e' avere un processo.

    PG0a: ogni shell ha `NoDefaultCurrentDirectoryInExePath=1`, cosi' cmd non
    lancia un `git.bat` scritto da un modello nella cartella di lavoro.
    """
    env = enclosure.host_env()
    if os.name == "nt":
        try:
            return _WinPty(argv, cwd, cols, rows, env)
        except Exception:
            pass
    else:
        try:
            return _PosixPty(argv, cwd, cols, rows, env)
        except Exception:
            pass
    try:
        return _Pipe(argv, cwd, env)
    except Exception:
        return None


# -------------------------------------------------------------------- terminal


class Terminal:
    """Un processo con un terminale, leggibile e scrivibile da un filo qualunque.

    Un filo di pompaggio legge l'uscita e la mette in una coda; chiunque puo'
    scrivere in ingresso e svuotare la coda senza mai bloccarsi. Quando il
    processo muore, `alive()` diventa falso e la coda si esaurisce.
    """

    def __init__(self, command=None, cwd=None, cols: int = 80, rows: int = 24):
        self.argv = split_command(command) if command else default_shell()
        self.cwd = cwd
        self.cols = cols
        self.rows = rows
        self._chunks: queue.Queue = queue.Queue()
        self._exited = threading.Event()
        self.backend = _start_backend(self.argv, self.cwd, cols, rows)
        if self.backend is None:
            raise TerminalError("nessun terminale disponibile su questa macchina")
        threading.Thread(target=self._pump, daemon=True).start()

    @property
    def kind(self) -> str:
        return type(self.backend).__name__

    def _pump(self) -> None:
        while not self._exited.is_set():
            data = self.backend.read(READ_CHUNK)
            if data:
                self._chunks.put(data)
            elif not self.backend.alive():
                break
            else:
                time.sleep(0.02)
        self._exited.set()

    def write(self, data) -> None:
        if isinstance(data, str):
            data = data.encode("utf-8", "replace")
        self.backend.write(data)

    def read_available(self) -> bytes:
        out = bytearray()
        while True:
            try:
                out += self._chunks.get_nowait()
            except queue.Empty:
                break
        return bytes(out)

    def resize(self, cols: int, rows: int) -> None:
        self.cols, self.rows = cols, rows
        self.backend.resize(cols, rows)

    def alive(self) -> bool:
        return not self._exited.is_set()

    def close(self) -> None:
        self._exited.set()
        self.backend.close()

    def run(self, command: str, timeout: float = 20.0, settle: float = SETTLE) -> dict:
        """Un comando, e l'output che ha prodotto: stato condiviso, come una shell.

        L'output e' quello vero del terminale, echi e prompt compresi. Il comando
        si considera finito dopo `settle` secondi di silenzio o alla scadenza.
        """
        if not self.alive():
            return {"output": "", "code": None, "closed": True}
        self.write(command.rstrip("\n") + "\n")
        collected = bytearray()
        deadline = time.time() + timeout
        idle_since = time.time()
        while time.time() < deadline:
            chunk = self.read_available()
            if chunk:
                collected += chunk
                idle_since = time.time()
            elif time.time() - idle_since >= settle:
                break
            if not self.alive():
                break
            time.sleep(0.03)
        collected += self.read_available()
        return {
            "output": collected.decode("utf-8", "replace"),
            "code": None,
            "closed": not self.alive(),
        }
