#!/usr/bin/env bash
# Struttura di un file (classi, funzioni, route) senza il corpo: prima di leggere, guarda qui.
# Uso: scripts/outline.sh <file> [altro file...]
for f in "$@"; do echo "== $f"; grep -nE "^ *(class |def |async def |@router\.|export (default )?(function|const|class)|function )" "$f"; done
