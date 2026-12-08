"""mypy con baseline esplicita: i file con errori noti sono elencati, datati e motivati.

Il gate fallisce se (1) compare un errore in un file fuori baseline, (2) un file
in baseline non ha piu' errori (va tolto), (3) una voce e' scaduta o malformata.
"""

from __future__ import annotations

import datetime as dt
import re
import subprocess
import sys
from pathlib import Path

BASELINE = Path(__file__).with_name("mypy_baseline.txt")
TARGETS = ("ryzhuk_os", "scripts")
ERROR_LINE = re.compile(r"^(?P<path>[^:\n]+\.pyi?):\d+(?::\d+)?: error: ")


def parse_baseline(text: str) -> dict[str, tuple[str, dt.date]]:
    entries: dict[str, tuple[str, dt.date]] = {}
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 3 or not all(parts):
            raise ValueError(f"baseline riga {number}: servono 'file | motivo | scadenza'")
        try:
            expires = dt.date.fromisoformat(parts[2])
        except ValueError as error:
            raise ValueError(f"baseline riga {number}: scadenza non valida") from error
        entries[parts[0].replace("\\", "/")] = (parts[1], expires)
    return entries


def error_files(output: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for line in output.splitlines():
        match = ERROR_LINE.match(line)
        if match:
            path = match.group("path").replace("\\", "/")
            counts[path] = counts.get(path, 0) + 1
    return counts


def evaluate(
    counts: dict[str, int], baseline: dict[str, tuple[str, dt.date]], today: dt.date
) -> list[str]:
    problems = []
    for path, (_, expires) in sorted(baseline.items()):
        if today > expires:
            problems.append(f"baseline scaduta il {expires}: {path} (ripararlo o rinnovare)")
        if path not in counts:
            problems.append(f"{path} non ha piu' errori mypy: toglierlo da mypy_baseline.txt")
    for path, count in sorted(counts.items()):
        if path not in baseline:
            problems.append(f"{count} errori mypy in {path}, file fuori baseline")
    return problems


def main() -> int:
    try:
        baseline = parse_baseline(BASELINE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"mypy_baseline: {error}", file=sys.stderr)
        return 2
    done = subprocess.run(
        [sys.executable, "-m", "mypy", *TARGETS],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    print(done.stdout, end="")
    print(done.stderr, end="", file=sys.stderr)
    if done.returncode not in (0, 1):
        print(f"mypy_baseline: mypy non e' riuscito a girare (codice {done.returncode})")
        return 2
    problems = evaluate(error_files(done.stdout), baseline, dt.date.today())
    for problem in problems:
        print(f"mypy_baseline: {problem}")
    if not problems:
        print(f"mypy_baseline: ok ({len(baseline)} file in baseline)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
