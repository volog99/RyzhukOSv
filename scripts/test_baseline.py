"""Esegue unittest o pytest con una baseline esplicita dei test noti rossi.

Ogni test rosso accettato sta in `scripts/tests_baseline.txt` con piattaforma,
motivo, tappa che lo ripara e scadenza. Il controllo fallisce se:
- un test fallisce e non e' in baseline (rosso nuovo);
- un test in baseline (valido su questa piattaforma) non fallisce piu': va tolto;
- una voce e' scaduta o malformata;
- il comando esce con errore ma non si riconosce nessun test fallito.
Niente skip e niente xfail: i test restano in gara e restano rossi in chiaro.
"""

from __future__ import annotations

import datetime as dt
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

BASELINE = Path(__file__).with_name("tests_baseline.txt")
PLATFORMS = ("all", "windows", "linux")
UNITTEST_LINE = re.compile(r"^(?:FAIL|ERROR): (\S+) \(([^)\s]+)\)")
PYTEST_LINE = re.compile(r"^(?:FAILED|ERROR) (\S+?)(?: - .*)?$")


@dataclass(frozen=True)
class Entry:
    kind: str
    test_id: str
    platform: str
    reason: str
    stage: str
    expires: dt.date


def current_platform() -> str:
    return "windows" if sys.platform == "win32" else "linux"


def parse_baseline(text: str) -> list[Entry]:
    entries = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 6 or not all(parts):
            raise ValueError(
                f"baseline riga {number}: servono 'tipo | test | piattaforma | motivo | tappa | scadenza'"
            )
        kind, test_id, platform, reason, stage, expires = parts
        if kind not in ("unittest", "pytest") or platform not in PLATFORMS:
            raise ValueError(f"baseline riga {number}: tipo o piattaforma non validi")
        try:
            date = dt.date.fromisoformat(expires)
        except ValueError as error:
            raise ValueError(f"baseline riga {number}: scadenza non valida") from error
        entries.append(Entry(kind, test_id, platform, reason, stage, date))
    return entries


def failed_tests(kind: str, output: str) -> set[str]:
    found = set()
    for line in output.splitlines():
        if kind == "unittest":
            match = UNITTEST_LINE.match(line)
            if match:
                name, dotted = match.groups()
                if not dotted.endswith("." + name):
                    dotted = f"{dotted}.{name}"
                found.add(dotted)
        else:
            match = PYTEST_LINE.match(line)
            if match:
                found.add(match.group(1).replace("\\", "/"))
    return found


def evaluate(
    kind: str, failed: set[str], entries: list[Entry], platform: str, today: dt.date
) -> list[str]:
    mine = [e for e in entries if e.kind == kind]
    problems = [
        f"baseline scaduta il {e.expires}: {e.test_id} (tappa: {e.stage})"
        for e in mine
        if today > e.expires
    ]
    active = {e.test_id for e in mine if e.platform in ("all", platform)}
    for test_id in sorted(failed - active):
        problems.append(f"test rosso nuovo (fuori baseline): {test_id}")
    for test_id in sorted(active - failed):
        problems.append(f"{test_id} non fallisce piu': toglierlo da tests_baseline.txt")
    return problems


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 4 or args[0] != "--kind" or args[2] != "--":
        print("uso: test_baseline --kind unittest|pytest -- COMANDO...", file=sys.stderr)
        return 2
    kind, command = args[1], args[3:]
    try:
        entries = parse_baseline(BASELINE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"test_baseline: {error}", file=sys.stderr)
        return 2
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert process.stdout is not None
    lines = []
    for line in process.stdout:
        print(line, end="", flush=True)
        lines.append(line)
    code = process.wait()
    failed = failed_tests(kind, "".join(lines))
    problems = evaluate(kind, failed, entries, current_platform(), dt.date.today())
    if code not in (0, 1) or (code == 1 and not failed):
        problems.append(f"il comando e' uscito con codice {code} senza test fallito riconosciuto")
    for problem in problems:
        print(f"test_baseline[{kind}]: {problem}")
    if not problems:
        known = sum(1 for e in entries if e.kind == kind)
        print(f"test_baseline[{kind}]: ok ({len(failed)} rossi noti su {known} in baseline)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
