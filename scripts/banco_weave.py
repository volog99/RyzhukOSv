"""Banco di Weave contro worktree + git e contro un agente seriale (SPEC 002 §14, SPEC 003 §12).

Leggero per costruzione: un file Python di poche righe, N agenti finti che cambiano ciascuno la
propria funzione, un controllo da un comando (`python -c`), cartelle temporanee. Nessun modello,
nessuna rete, nessun token. Scrive `docs/benchmark/weave.md` con i numeri usciti, anche dove
Weave perde.

Uso: `python -m scripts.banco_weave [--agents 2,4,8] [--out percorso] [--no-git]`.
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ryzhuk_os.gate import Gate
from ryzhuk_os.store import Store
from ryzhuk_os.weave_live import CAPABILITY, LiveWorkspace
from ryzhuk_os.weave_live_fs import LiveError
from ryzhuk_os.weave_live_verify import GateCommand

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "benchmark" / "weave.md"
PY = sys.executable
CHECK = (PY, "-c", "print('ok')")  # lo stesso controllo in tutti i rami del banco
FILE = "m.py"


# --- Sorgente e modifiche -------------------------------------------------------------------


def source(n: int) -> str:
    """Un file con una funzione per agente, separate come vuole PEP 8."""
    return "\n\n".join(f"def f{i}():\n    return {i}\n" for i in range(n))


def edit(text: str, i: int, value: int | None = None) -> str:
    """L'agente `i` cambia solo la propria funzione."""
    new = 1000 + i if value is None else value
    return text.replace(f"def f{i}():\n    return {i}\n", f"def f{i}():\n    return {new}\n", 1)


def missing_edits(text: str, n: int) -> list[int]:
    return [i for i in range(n) if f"    return {1000 + i}\n" not in text]


def dir_bytes(path: Path) -> int:
    total = 0
    for folder, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += (Path(folder) / name).stat().st_size
            except OSError:
                continue
    return total


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


def _check(cwd: Path) -> bool:
    done = subprocess.run(CHECK, cwd=cwd, capture_output=True, timeout=60)
    return done.returncode == 0


# --- Weave (Live Workspace) -----------------------------------------------------------------


def _agent(name: str, *extra: str) -> dict:
    return {"id": name, "name": name, "params": {"permessi": {CAPABILITY: "on", **dict.fromkeys(extra, "on")}}}  # fmt: skip


class _Weave:
    def __init__(self, root: Path) -> None:
        root.mkdir(parents=True, exist_ok=True)
        self.root = root
        self.store = Store(root / "hub.sqlite3")
        self.ws = LiveWorkspace(
            root / "state",
            gate=Gate(self.store, lambda _event: None),
            gates={"ok": GateCommand("ok", CHECK)},
            approval_check=lambda _p, by: by == "capo",
        )
        self.boss = _agent("capo")
        self.checker = _agent("verificatore", "comandi")

    def close(self) -> None:
        self.ws.close()
        self.store.close()

    def propose(self, who: dict, head: str, text: str, key: str) -> str:
        out = self.ws.propose(
            who, "p", task_id="T", base_revision=head, intent="banco",
            writes={FILE: text.encode()}, idempotency_key=key, tests=["ok"],
        )  # fmt: skip
        return out["transaction_id"]

    def text(self) -> str:
        head = self.ws.head("p")
        entry = self.ws.manifest("p", head)[FILE]
        return self.ws.blobs.get(entry["sha256"]).decode()


def run_weave(n: int, root: Path) -> dict:
    """N proposte dalla stessa testa; a ogni giro tutte si ricostruiscono, una sola vince il CAS."""
    bench = _Weave(root)
    try:
        start = time.perf_counter()
        base = source(n)
        head = bench.ws.create_project(bench.boss, "p", {FILE: base.encode()})
        agents = [_agent(f"a{i}") for i in range(n)]
        pending = {i: bench.propose(agents[i], head, edit(base, i), f"k{i}") for i in range(n)}
        verifications = head_moved = 0
        conflicted: set[int] = set()
        while pending:
            ready = []
            for i, tid in pending.items():
                if bench.ws.reconcile(agents[i], tid)["status"] != "CANDIDATE":
                    conflicted.add(i)
                    continue
                verifications += 1
                if bench.ws.verify(bench.checker, tid)["state"] == "VERIFIED":
                    bench.ws.approve(bench.boss, tid, "capo")
                    ready.append(i)
            pending = {i: pending[i] for i in ready}
            for i in ready:
                try:
                    bench.ws.promote(agents[i], pending[i])
                except LiveError as error:
                    if error.code != "HEAD_MOVED":
                        raise
                    head_moved += 1  # resta in attesa: al prossimo giro si ricostruisce
                    continue
                del pending[i]
        wall = _ms(start)
        final = bench.text()
        lost = [i for i in missing_edits(final, n) if i not in conflicted]
        return {
            "arm": "weave",
            "agents": n,
            "integrated": n - len(lost) - len(conflicted),
            "conflicts": len(conflicted),
            "lost_updates": len(lost),
            "verifications": verifications,
            "head_moved": head_moved,
            "stale_blocked": head_moved,  # ogni promozione su una verifica vecchia e' rifiutata
            "wall_ms": wall,
            "ms_per_change": round(wall / n, 1),
            "isolation_ms": 0.0,  # nessuna copia di lavoro: le viste esistono solo nei controlli
            "storage_bytes": dir_bytes(root / "state"),
        }
    finally:
        bench.close()


def run_collision_weave(root: Path) -> dict:
    """Due agenti cambiano la stessa funzione in modo diverso: il secondo deve fermarsi."""
    bench = _Weave(root)
    try:
        base = source(2)
        head = bench.ws.create_project(bench.boss, "p", {FILE: base.encode()})
        a, b = _agent("a0"), _agent("a1")
        first = bench.propose(a, head, edit(base, 0, 1000), "ka")
        second = bench.propose(b, head, edit(base, 0, 2000), "kb")
        bench.ws.reconcile(a, first)
        bench.ws.verify(bench.checker, first)
        bench.ws.approve(bench.boss, first, "capo")
        bench.ws.promote(a, first)
        status = bench.ws.reconcile(b, second)["status"]
        return {
            "detected": status == "CONFLICT",
            "lost_updates": 0 if "return 1000\n" in bench.text() else 1,
        }
    finally:
        bench.close()


# --- Worktree + git e agente seriale --------------------------------------------------------


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    config = ("-c", "user.name=banco", "-c", "user.email=banco@example.invalid",
              "-c", "core.autocrlf=false", "-c", f"core.hooksPath={cwd / '.no-hooks'}")  # fmt: skip
    return subprocess.run(
        ("git", *config, *args), cwd=cwd, capture_output=True, text=True, timeout=120
    )


def _repo(root: Path, text: str) -> Path:
    repo = root / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q")
    _git(repo, "checkout", "-q", "-b", "main")
    (repo / FILE).write_text(text, encoding="utf-8", newline="\n")
    _git(repo, "add", FILE)
    _git(repo, "commit", "-q", "-m", "base")
    return repo


def run_git(n: int, root: Path) -> dict:
    """Un worktree per agente, controllo nel worktree, merge finale uno alla volta su main."""
    start = time.perf_counter()
    base = source(n)
    repo = _repo(root, base)
    isolation = 0.0
    verifications = conflicts = 0
    for i in range(n):
        step = time.perf_counter()
        _git(repo, "worktree", "add", "-q", "-b", f"a{i}", str(root / f"wt{i}"))
        isolation += _ms(step)
        tree = root / f"wt{i}"
        (tree / FILE).write_text(edit(base, i), encoding="utf-8", newline="\n")
        verifications += _check(tree)
        _git(tree, "commit", "-q", "-am", f"agente {i}")
    merged = []
    for i in range(n):
        if _git(repo, "merge", "-q", "--no-edit", f"a{i}").returncode != 0:
            conflicts += 1
            _git(repo, "merge", "--abort")
            continue
        merged.append(i)
        verifications += _check(repo)  # il controllo sul risultato unito
    wall = _ms(start)
    lost = [i for i in missing_edits((repo / FILE).read_text(encoding="utf-8"), n) if i in merged]
    return {
        "arm": "worktree+git",
        "agents": n,
        "integrated": len(merged) - len(lost),
        "conflicts": conflicts,
        "lost_updates": len(lost),
        "verifications": verifications,
        "head_moved": 0,
        "stale_blocked": 0,  # git non lega il controllo alla revisione: nessun blocco
        "wall_ms": wall,
        "ms_per_change": round(wall / n, 1),
        "isolation_ms": round(isolation / n, 1),
        "storage_bytes": dir_bytes(root),
    }


def run_serial(n: int, root: Path) -> dict:
    """Un solo agente fa le N modifiche in fila, con un controllo e un commit ciascuna."""
    start = time.perf_counter()
    text = source(n)
    repo = _repo(root, text)
    verifications = 0
    for i in range(n):
        text = edit(text, i)
        (repo / FILE).write_text(text, encoding="utf-8", newline="\n")
        verifications += _check(repo)
        _git(repo, "commit", "-q", "-am", f"modifica {i}")
    wall = _ms(start)
    lost = missing_edits((repo / FILE).read_text(encoding="utf-8"), n)
    return {
        "arm": "seriale",
        "agents": n,
        "integrated": n - len(lost),
        "conflicts": 0,
        "lost_updates": len(lost),
        "verifications": verifications,
        "head_moved": 0,
        "stale_blocked": 0,
        "wall_ms": wall,
        "ms_per_change": round(wall / n, 1),
        "isolation_ms": 0.0,
        "storage_bytes": dir_bytes(root),
    }


def run_collision_git(root: Path) -> dict:
    base = source(2)
    repo = _repo(root, base)
    for name, value in (("a", 1000), ("b", 2000)):
        _git(repo, "checkout", "-q", "-b", name, "main")
        (repo / FILE).write_text(edit(base, 0, value), encoding="utf-8", newline="\n")
        _git(repo, "commit", "-q", "-am", name)
    _git(repo, "checkout", "-q", "main")
    _git(repo, "merge", "-q", "--no-edit", "a")
    clash = _git(repo, "merge", "-q", "--no-edit", "b").returncode != 0
    if clash:
        _git(repo, "merge", "--abort")
    return {"detected": clash, "lost_updates": 0}


# --- Rapporto -------------------------------------------------------------------------------


def peak_ram_mb() -> float | None:
    """Picco di memoria del processo del banco (i sottoprocessi non sono contati)."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                    (name, ctypes.c_size_t)
                    for name in ("peak", "now", "a", "b", "c", "d", "e", "f")
                ]

            info = Counters()
            info.cb = ctypes.sizeof(info)
            process = ctypes.windll.kernel32.GetCurrentProcess()
            if not ctypes.windll.psapi.GetProcessMemoryInfo(process, ctypes.byref(info), info.cb):
                return None
            return round(info.peak / 2**20, 1)
        import resource

        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    except (OSError, AttributeError, ImportError):
        return None


COLUMNS = (
    ("arm", "ramo"),
    ("agents", "agenti"),
    ("integrated", "integrate"),
    ("conflicts", "conflitti"),
    ("lost_updates", "perse"),
    ("verifications", "controlli"),
    ("head_moved", "HEAD_MOVED"),
    ("wall_ms", "tempo ms"),
    ("ms_per_change", "ms per modifica"),
    ("isolation_ms", "isolamento ms per agente"),
    ("storage_bytes", "spazio byte"),
)


def _table(rows: list[dict]) -> list[str]:
    lines = ["| " + " | ".join(label for _, label in COLUMNS) + " |"]
    lines.append("|" + "---|" * len(COLUMNS))
    for row in rows:
        lines.append("| " + " | ".join(str(row.get(key, "-")) for key, _ in COLUMNS) + " |")
    return lines


def _by(rows: list[dict], arm: str) -> dict[int, dict]:
    return {row["agents"]: row for row in rows if row.get("arm") == arm}


def _comparisons(rows: list[dict]) -> list[str]:
    weave, git, serial = _by(rows, "weave"), _by(rows, "worktree+git"), _by(rows, "seriale")
    out = []
    for n, w in sorted(weave.items()):
        parts = [f"- {n} agenti: Weave {w['wall_ms']} ms"]
        for label, other in (("worktree + git", git.get(n)), ("seriale", serial.get(n))):
            if other and other["wall_ms"]:
                ratio = round(w["wall_ms"] / other["wall_ms"], 2)
                parts.append(f"{label} {other['wall_ms']} ms (Weave x{ratio})")
        extra = w["verifications"] - n
        parts.append(f"controlli in piu' per la contesa: {extra} su {w['verifications']}")
        out.append(", ".join(parts) + ".")
    return out or ["- nessun dato"]


def render(results: dict) -> str:
    rows = results.get("agents") or []
    collision = results.get("collision") or {}
    machine = results.get("machine") or {}
    weave = _by(rows, "weave")
    lines = [
        "# Banco di Weave",
        "",
        "Generato da `python -m scripts.banco_weave` (tappa S10b). Numeri di una sola corsa su",
        f"questo PC ({machine.get('system', '-')}, Python {machine.get('python', '-')}, "
        f"git {machine.get('git', '-')}); picco RAM del processo del banco: "
        f"{machine.get('peak_ram_mb', '-')} MB (sottoprocessi esclusi).",
        "",
        "Scenario: un file `m.py` con una funzione per agente; ogni agente cambia solo la sua.",
        "Tutti partono dalla stessa revisione. Ogni ramo usa lo stesso controllo (`python -c`).",
        "- **weave**: proposte nel Live Workspace; a ogni giro tutte si ricostruiscono sulla testa,",
        "  si verificano e si approvano, poi una sola vince il CAS e le altre ricevono HEAD_MOVED.",
        "- **worktree+git**: un worktree per agente con controllo e commit, poi merge su `main` uno",
        "  alla volta con un controllo sul risultato.",
        "- **seriale**: un solo agente fa le modifiche in fila, controllo e commit per ciascuna.",
        "",
        "## Misure",
        "",
        *_table(rows),
        "",
        *_comparisons(rows),
        "",
        "## Metriche (SPEC 002 §14)",
        "",
        "| Metrica | Esito | Fonte |",
        "|---|---|---|",
        f"| Lost updates | {sum(r.get('lost_updates', 0) for r in weave.values())} in Weave | banco |",
        f"| Same-file non-overlap | {_share(weave)} integrate in Weave | banco |",
        f"| Same-symbol collision | Weave: {_flag(collision.get('weave'))}; git: "
        f"{_flag(collision.get('git'))} | banco |",
        f"| Stale test rejection | {sum(r.get('stale_blocked', 0) for r in weave.values())} "
        "promozioni su verifiche vecchie, tutte bloccate | banco |",
        "| Crash recovery | casi campionati | `tests/test_weave_live_crash.py` |",
        "| Evidence linking | prove legate a candidato e testa | `tests/test_weave_live.py` |",
        "| Manual agent override | scelta del proprietario conservata | "
        "`tests/test_weave_api.py`, `tests/test_weave_assign.py` |",
        "| Cost visibility | 0 token: agenti finti, nessun modello | banco |",
        "",
        "## Domande da misurare (SPEC 003 §12)",
        "",
        "- Candidate ricostruite dopo HEAD_MOVED: "
        + (", ".join(f"{n} agenti {r['head_moved']}" for n, r in sorted(weave.items())) or "-")
        + ". Con contesa piena crescono come n(n-1)/2.",
        "- Tempo medio di promozione: "
        + (
            ", ".join(f"{n} agenti {r['ms_per_change']} ms" for n, r in sorted(weave.items()))
            or "-"
        )
        + ".",
        "- Collisioni sullo stesso simbolo rese compatibili dalla mediazione: non misurato qui"
        " (la fusione di S10a si collega dopo #80).",
        "- Spazio storico (blob, ricevute, log, database): colonna «spazio byte» del ramo weave.",
        "- Costo di isolamento: worktree git = colonna «isolamento ms per agente»; Weave non crea",
        "  copie di lavoro, le viste temporanee esistono solo durante i controlli.",
        "",
        "## Dove Weave perde",
        "",
        "- Ogni promozione persa rifà ricostruzione, controlli e approvazione: con contesa piena i",
        "  controlli sono n(n+1)/2 contro 2n di worktree + git. Sui controlli lenti pesa molto.",
        "- Ogni modifica passa da permessi, registro, blob e transazioni SQLite: su modifiche",
        "  piccole il ramo seriale e git possono essere piu' veloci (vedi rapporti sopra).",
        "- Spazio: database SQLite in WAL, blob di ogni candidata e log delle prove occupano",
        "  piu' di un repository git con gli stessi file (colonna «spazio byte»); `gc` toglie",
        "  solo i blob non referenziati.",
        "",
        "## Cosa non e' misurato",
        "",
        "- Token in/out e tempo di revisione umana: agenti finti, approvazione automatica.",
        "- CPU e RAM dei sottoprocessi (git, controlli); isolamento sui VPS.",
        "- Regressioni semantiche: il controllo e' un comando che passa sempre.",
        "- Confronto non alla pari sui tempi: Weave gira nel processo del banco, i rami git",
        "  pagano l'avvio di un processo `git` a ogni comando; parte del vantaggio viene da li'.",
        "- Banco ridotto apposta (file piccolo, 2-4-8 agenti) per non pesare sul PC.",
        *[f"- {note}" for note in results.get("notes") or []],
        "",
    ]
    return "\n".join(lines)


def _share(rows: dict[int, dict]) -> str:
    total = sum(n for n in rows)
    done = sum(r.get("integrated", 0) for r in rows.values())
    return f"{done}/{total}" if total else "-"


def _flag(row: dict | None) -> str:
    if not row:
        return "non misurato"
    return "rilevata" if row.get("detected") else "NON rilevata"


def _git_version() -> str:
    if shutil.which("git") is None:
        return "assente"
    done = subprocess.run(("git", "--version"), capture_output=True, text=True, timeout=30)
    return done.stdout.strip().replace("git version ", "") or "-"


def collect(counts: list[int], use_git: bool) -> dict:
    rows: list[dict] = []
    collision: dict = {}
    notes: list[str] = []
    with tempfile.TemporaryDirectory(prefix="banco-weave-") as tmp:
        root = Path(tmp)
        for n in counts:
            rows.append(run_weave(n, root / f"weave{n}"))
            if use_git:
                rows.append(run_git(n, root / f"git{n}"))
                rows.append(run_serial(n, root / f"serial{n}"))
        collision["weave"] = run_collision_weave(root / "collision-weave")
        if use_git:
            collision["git"] = run_collision_git(root / "collision-git")
        else:
            notes.append("Rami git esclusi in questa corsa (`--no-git`).")
    machine = {
        "system": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "git": _git_version() if use_git else "escluso",
        "peak_ram_mb": peak_ram_mb(),
    }
    return {"agents": rows, "collision": collision, "notes": notes, "machine": machine}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Banco di Weave contro worktree + git.")
    parser.add_argument("--agents", default="2,4,8", help="numeri di agenti, separati da virgola")
    parser.add_argument("--out", default=str(OUT), help="file del rapporto")
    parser.add_argument("--no-git", action="store_true", help="salta i rami git")
    args = parser.parse_args(argv)
    counts = [int(part) for part in args.agents.split(",") if part.strip()]
    if not counts or min(counts) < 1:
        parser.error("serve almeno un numero di agenti maggiore di zero")
    use_git = not args.no_git and shutil.which("git") is not None
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(collect(counts, use_git)), encoding="utf-8", newline="\n")
    print(f"Rapporto scritto in {out}")  # unica riga per chi lancia il banco a mano
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
