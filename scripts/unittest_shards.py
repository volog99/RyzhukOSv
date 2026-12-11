"""Esegue `unittest discover` diviso in piu' processi (shard), senza togliere nessun test.

Ogni processo figlio fa la stessa scoperta di `python -m unittest discover -s <start>`, divide i test in gruppi
(i test consecutivi della stessa classe, nell'ordine della scoperta) e prende i gruppi di indice k, k+N, k+2N...:
una classe resta intera nello stesso processo (setUpClass una volta sola) e ogni test va in un solo shard.
Un errore di import diventa un test `unittest.loader._FailedTest` che fallisce, come in `discover`.

Prima dei figli, un processo di conteggio fa la scoperta da solo: gli effetti dell'import dei moduli di test
(database creati o migrati, chiavi scritte, come `Store()` in `ryzhuk_os/server.py`) avvengono una volta, in serie,
e non in gara fra i figli; il suo totale e' il riferimento.
Se la cartella dei test sta nella radice del repository (`--root`, di serie quella di questo file), ogni processo
(conteggio e figli) lavora in una copia propria della radice, con `.git` ma senza `data/` e senza cache: i moduli di
`ryzhuk_os/` scrivono in `<radice>/data/` su percorsi fissi (database, registro, chiavi), e due processi non devono
mai scrivere negli stessi file. I vicini della radice (`../ryzhukai.net`) restano raggiungibili con un collegamento.
Il padre fa rosso (codice EXIT_IRREGULAR) se:
- un figlio non lascia il suo resoconto o esce con un codice diverso da 0 o 1 (processo morto o ucciso);
- un figlio supera il tempo massimo;
- il conteggio fallisce, o i figli non concordano fra loro o con il conteggio sul totale scoperto, o la somma dei
  test eseguiti non e' quel totale;
- non si scopre nessun test.
Altrimenti esce con 0 (tutto verde) o 1 (test falliti, che `scripts.test_baseline` confronta con la baseline).
L'uscita di ogni figlio si stampa intera, uno dopo l'altro, con le righe `FAIL:`/`ERROR:` di unittest.

Uso: python -m scripts.unittest_shards [--start tests] [--shards N] [--timeout S] [-W filtro]...
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Iterable, Iterator, Sequence, TypeVar

T = TypeVar("T")

EXIT_IRREGULAR = 3
SHARDS_ENV = "RZ_TEST_SHARDS"
MAX_DEFAULT_SHARDS = 8
ROOT = Path(__file__).resolve().parents[1]
# Cartelle della radice che non si copiano: dati locali (mai nel repository) e pacchetti installati.
_SKIP_AT_ROOT = frozenset({"data", ".venv", "venv", "node_modules"})
_SKIP_ANYWHERE = frozenset({"__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache"})
_WORKTREES = Path(".claude") / "worktrees"
DEFAULT_TIMEOUT = 1800.0


def default_shards() -> int:
    """`RZ_TEST_SHARDS` se e' un intero positivo, altrimenti i processori (fra 1 e MAX_DEFAULT_SHARDS)."""
    raw = os.environ.get(SHARDS_ENV, "").strip()
    try:
        value = int(raw) if raw else 0
    except ValueError:
        value = 0
    if value >= 1:
        return value
    return max(1, min(MAX_DEFAULT_SHARDS, os.cpu_count() or 1))


def iter_tests(suite: Iterable) -> Iterator[unittest.TestCase]:
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from iter_tests(item)
        else:
            yield item


def group_contiguous(tests: Iterable[unittest.TestCase]) -> list[list[unittest.TestCase]]:
    """Test consecutivi della stessa classe: l'ordine della scoperta resta quello di `discover`."""
    groups: list[list[unittest.TestCase]] = []
    previous: type | None = None
    for test in tests:
        if groups and type(test) is previous:
            groups[-1].append(test)
        else:
            groups.append([test])
        previous = type(test)
    return groups


def partition(groups: Sequence[Sequence[T]], shards: int) -> list[list[T]]:
    """Gruppo i allo shard i % shards: ogni elemento in un solo shard, ordine relativo invariato."""
    if shards < 1:
        raise ValueError("servono almeno 1 shard")
    buckets: list[list[T]] = [[] for _ in range(shards)]
    for index, group in enumerate(groups):
        buckets[index % shards].extend(group)
    return buckets


def copy_root(root: Path, dest: Path) -> Path:
    """Copia della radice per un processo: codice, test e `.git`, senza `data/`, cache e worktree."""
    root = root.resolve()

    def ignore(folder: str, names: list[str]) -> set[str]:
        here = Path(folder).resolve()
        skipped = {n for n in names if n in _SKIP_ANYWHERE}
        if here == root:
            skipped |= {n for n in names if n in _SKIP_AT_ROOT or n.endswith(".egg-info")}
        if here == root / _WORKTREES.parent:
            skipped |= {n for n in names if n == _WORKTREES.name}
        return skipped

    shutil.copytree(root, dest, symlinks=True, ignore=ignore)
    for near in root.parent.iterdir():
        link = dest.parent / near.name
        if near.name == root.name or link.exists():
            continue
        try:
            link.symlink_to(near, target_is_directory=near.is_dir())
        except OSError:  # Windows senza permesso per i collegamenti: i test sui vicini si saltano
            if near.name == "ryzhukai.net":
                _say(
                    "[shards] avviso: manca il permesso per il collegamento a ../ryzhukai.net, "
                    "i test che lo usano si salteranno"
                )
    return dest


def _place(root: Path | None, start: str, folder: Path, name: str) -> tuple[Path | None, str]:
    """Cartella di lavoro e cartella dei test di un processo: una copia della radice, se i test ci stanno dentro."""
    if root is None:
        return None, start
    try:
        rel = Path(start).resolve().relative_to(root.resolve())
    except ValueError:
        return None, start
    copy = copy_root(root, folder / name / root.resolve().name)
    return copy, str(copy / rel)


class _TrackingResult(unittest.TextTestResult):
    """Come TextTestResult, ma ricorda gli id dei test avviati."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.started: set[str] = set()

    def startTest(self, test: unittest.TestCase) -> None:
        self.started.add(test.id())
        super().startTest(test)


def _setup_parents(result: unittest.TestResult) -> set[str]:
    """Classi e moduli la cui preparazione (setUpClass, setUpModule) e' fallita o e' stata saltata."""
    found: set[str] = set()
    entries = [*result.errors, *result.failures, *result.skipped]
    for test, _ in entries:
        if isinstance(test, unittest.TestCase):
            continue  # un test vero; le preparazioni sono `_ErrorHolder` con «setUpClass (modulo.Classe)»
        text = str(test)
        if text.endswith(")") and " (" in text:
            found.add(text[text.index(" (") + 2 : -1])
    return found


def accounted(tests: Sequence[unittest.TestCase], result: unittest.TestResult) -> int:
    """Test gestiti: avviati, o mai avviati perche' la loro classe o il loro modulo non si e' preparato."""
    started = getattr(result, "started", None)
    if not isinstance(started, set):
        return result.testsRun
    parents = _setup_parents(result)
    total = 0
    for test in tests:
        kind = type(test)
        if test.id() in started or f"{kind.__module__}.{kind.__qualname__}" in parents:
            total += 1
        elif kind.__module__ in parents:
            total += 1
    return total


def run_worker(start: str, index: int, shards: int, report: Path) -> int:
    suite = unittest.TestLoader().discover(start)
    discovered = suite.countTestCases()
    mine = partition(group_contiguous(iter_tests(suite)), shards)[index]
    print(f"[shard {index + 1}/{shards}] {len(mine)} test su {discovered} scoperti", flush=True)
    runner = unittest.TextTestRunner(verbosity=2, resultclass=_TrackingResult)
    result = runner.run(unittest.TestSuite(mine))
    ran = accounted(mine, result)
    report.write_text(
        json.dumps({"discovered": discovered, "assigned": len(mine), "ran": ran}),
        encoding="utf-8",
    )
    return 0 if result.wasSuccessful() else 1


def run_count(start: str, report: Path) -> int:
    discovered = unittest.TestLoader().discover(start).countTestCases()
    report.write_text(json.dumps({"discovered": discovered}), encoding="utf-8")
    return 0


def verify(
    reports: Sequence[dict | None], codes: Sequence[int | None], expected: int | None = None
) -> list[str]:
    """Problemi che rendono la divisione non affidabile (lista vuota = shard regolari)."""
    if not reports:
        return ["nessuno shard eseguito"]
    problems = []
    for number, (report, code) in enumerate(zip(reports, codes), 1):
        if code is None:
            problems.append(f"shard {number}: interrotto dopo il tempo massimo")
        elif code not in (0, 1):
            problems.append(f"shard {number}: processo uscito con codice {code} (morto o ucciso)")
        if report is None:
            problems.append(
                f"shard {number}: nessun resoconto (processo finito prima della fine dei test)"
            )
        elif report["ran"] != report["assigned"]:
            problems.append(
                f"shard {number}: eseguiti {report['ran']} su {report['assigned']} assegnati"
            )
    done = [r for r in reports if r is not None]
    totals = {r["discovered"] for r in done}
    if expected is not None and totals - {expected}:
        problems.append(
            f"shard con un totale scoperto diverso dal conteggio in serie ({expected}): {sorted(totals)}"
        )
    if len(totals) > 1:
        problems.append(f"shard in disaccordo sul totale scoperto: {sorted(totals)}")
    if len(done) == len(reports) and len(totals) == 1:
        total = totals.pop()
        ran = sum(r["ran"] for r in done)
        if total == 0:
            problems.append("nessun test scoperto")
        elif ran != total:
            problems.append(f"eseguiti {ran} test, ma la scoperta ne conta {total}")
    return problems


def _say(text: str) -> None:
    sys.stdout.flush()
    sys.stdout.buffer.write((text + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()


def _popen_kwargs() -> dict:
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _read_report(path: Path) -> dict | None:
    data = _read_json(path)
    keys = ("discovered", "assigned", "ran")
    if not isinstance(data, dict) or not all(isinstance(data.get(k), int) for k in keys):
        return None
    return data


def _command(flags: Sequence[str]) -> list[str]:
    # Per percorso e non con `-m`: nella copia della radice il figlio rimette in testa a sys.path la sua cartella di
    # lavoro, come fa `python -m`, e importa `ryzhuk_os` e i test della copia.
    return [sys.executable, *flags, str(Path(__file__).resolve())]


def _count(
    start: str, flags: Sequence[str], report: Path, timeout: float, cwd: Path | None
) -> int | None:
    """Totale della scoperta fatta da un processo solo, prima dei figli (None se non riesce)."""
    argv = [*_command(flags), "--count", "--start", start]
    try:
        done = subprocess.run(
            [*argv, "--report", str(report)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            cwd=cwd,
            **_popen_kwargs(),
        )
    except subprocess.TimeoutExpired:
        return None
    data = _read_json(report)
    value = data.get("discovered") if data is not None else None
    if done.returncode != 0 or not isinstance(value, int):
        sys.stdout.flush()
        sys.stdout.buffer.write(done.stdout or b"")
        return None
    return value


def run_parent(
    start: str, shards: int, warnings: Sequence[str], timeout: float, root: Path | None = ROOT
) -> int:
    from scripts.quality_gate import kill_process_tree

    flags = [arg for spec in warnings for arg in ("-W", spec)]
    began = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="rz-shards-", ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        cwd, where = _place(root, start, folder, "conteggio")
        expected = _count(where, flags, folder / "count.json", timeout, cwd)
        if expected is None:
            _say("[shards] conteggio dei test non riuscito: si ferma prima degli shard")
            return EXIT_IRREGULAR
        processes = []
        logs = []
        for index in range(shards):
            log = (folder / f"shard-{index}.log").open("wb")
            logs.append(log)
            cwd, where = _place(root, start, folder, f"shard-{index}")
            argv = [
                *_command(flags),
                "--worker",
                str(index),
                "--shards",
                str(shards),
                "--start",
                where,
                "--report",
                str(folder / f"shard-{index}.json"),
            ]
            processes.append(
                subprocess.Popen(
                    argv, stdout=log, stderr=subprocess.STDOUT, cwd=cwd, **_popen_kwargs()
                )
            )
        deadline = began + timeout
        codes: list[int | None] = []
        for process in processes:
            try:
                codes.append(process.wait(timeout=max(0.0, deadline - time.monotonic())))
            except subprocess.TimeoutExpired:
                kill_process_tree(process)
                codes.append(None)
        for log in logs:
            log.close()
        reports = []
        for index in range(shards):
            sys.stdout.flush()
            sys.stdout.buffer.write((folder / f"shard-{index}.log").read_bytes())
            _say(f"[shards] shard {index + 1}/{shards}: uscita {codes[index]}")
            reports.append(_read_report(folder / f"shard-{index}.json"))
    problems = verify(reports, codes, expected)
    for problem in problems:
        _say(f"[shards] {problem}")
    if problems:
        return EXIT_IRREGULAR
    total = reports[0]["discovered"] if reports[0] else 0
    elapsed = time.monotonic() - began
    _say(
        f"[shards] eseguiti {total} test su {total} scoperti in {shards} processi ({elapsed:.1f} s)"
    )
    return 1 if 1 in codes else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="unittest_shards")
    parser.add_argument("--start", default="tests")
    parser.add_argument("--shards", type=int, default=None)
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument("-W", dest="warnings", action="append", default=[])
    parser.add_argument("--worker", type=int, default=None)
    parser.add_argument("--report", default=None)
    parser.add_argument("--count", action="store_true")
    parser.add_argument("--root", default=str(ROOT))
    args = parser.parse_args(argv)
    shards = default_shards() if args.shards is None else args.shards
    if shards < 1:
        _say("[shards] servono almeno 1 shard")
        return 2
    if args.count or args.worker is not None:
        # Lanciato per percorso: come `python -m`, in testa a sys.path va la cartella di lavoro (la copia).
        if sys.path and Path(sys.path[0] or ".").resolve() == Path(__file__).resolve().parent:
            sys.path[0] = os.getcwd()
    if args.count:
        if args.report is None:
            _say("[shards] conteggio senza --report")
            return 2
        return run_count(args.start, Path(args.report))
    if args.worker is not None:
        if args.report is None or not 0 <= args.worker < shards:
            _say("[shards] worker senza --report o con indice fuori dagli shard")
            return 2
        return run_worker(args.start, args.worker, shards, Path(args.report))
    return run_parent(args.start, shards, args.warnings, args.timeout, Path(args.root))


if __name__ == "__main__":
    raise SystemExit(main())
