#!/usr/bin/env python3
"""Segnala le sessioni di Claude Code del repo ferme da più di N minuti (default 60).

Legge `claude agents --json --all`, tiene le sessioni con `cwd` nel repo (worktree compresi) e `state` diverso da
`done` o `stopped`, e prende l'ultima attività dal tempo di modifica di
`~/.claude/projects/*/<sessionId>.jsonl`. Esce con 1 se trova almeno una regia ferma, altrimenti 0.
Solo libreria standard, Python 3.10.
"""

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

STATI_FINALI = ("done", "stopped")


def _norm(path: str) -> str:
    return path.replace("\\", "/").rstrip("/").lower()


def sessioni_nel_repo(agenti, repo: str):
    """Sessioni del repo (o di un suo worktree) ancora vive."""
    radice = _norm(repo)
    trovate = []
    for a in agenti if isinstance(agenti, list) else []:
        if not isinstance(a, dict):
            continue
        cwd = _norm(str(a.get("cwd") or ""))
        if not cwd or not (cwd == radice or cwd.startswith(radice + "/")):
            continue
        if a.get("state") in STATI_FINALI or not a.get("sessionId"):
            continue
        trovate.append(a)
    return trovate


def ultima_attivita(session_id: str, progetti: Path):
    """Tempo di modifica più recente del file di sessione e dei suoi subagent, o None se non si trova."""
    tempi = []
    try:
        for f in progetti.glob(f"*/{session_id}.jsonl"):
            tempi.append(f.stat().st_mtime)
            for sub in (f.parent / session_id).glob("**/*.jsonl"):
                tempi.append(sub.stat().st_mtime)
    except OSError:
        return None
    return max(tempi) if tempi else None


def regie_ferme(agenti, repo: str, progetti: Path, ora: float, minuti: int = 60):
    """Righe «REGIA FERMA» per le sessioni ferme da più di `minuti`."""
    righe = []
    for a in sessioni_nel_repo(agenti, repo):
        ultima = ultima_attivita(str(a["sessionId"]), progetti)
        if ultima is None:
            continue
        ferma = int((ora - ultima) // 60)
        if ferma > minuti:
            nome = a.get("name") or "senza nome"
            righe.append(
                f"REGIA FERMA: {nome} ({a.get('id', '?')}) stato {a.get('state', '?')}, ferma da {ferma} min"
            )
    return righe


def _radice_repo() -> str:
    """Radice del repo principale (anche se lanciato da un worktree)."""
    qui = Path(__file__).resolve().parent.parent
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=qui,
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.strip()
        if out:
            return str(Path(out).parent)
    except (OSError, subprocess.SubprocessError):
        pass
    return str(qui)


def _leggi_agenti():
    done = subprocess.run(
        [shutil.which("claude") or "claude", "agents", "--json", "--all"],
        capture_output=True,
        text=True,
        timeout=30,
        encoding="utf-8",
    )
    return json.loads(done.stdout)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--minuti", type=int, default=60, help="soglia di inattività (default 60)")
    ap.add_argument(
        "--repo", default=None, help="radice del repo (default: quella di questo checkout)"
    )
    args = ap.parse_args(argv)
    try:
        agenti = _leggi_agenti()
    except (OSError, ValueError, subprocess.SubprocessError):
        print(
            "regie_ferme: elenco delle sessioni non disponibile (claude agents), controllo saltato"
        )
        return 0
    progetti = Path.home() / ".claude" / "projects"
    righe = regie_ferme(agenti, args.repo or _radice_repo(), progetti, time.time(), args.minuti)
    for r in righe:
        print(r)
    return 1 if righe else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
