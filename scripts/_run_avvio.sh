#!/usr/bin/env bash
# Da includere con `source` (attendi-ci.sh, pr-stato.sh): vede i run del workflow «quality» falliti all'avvio.
# Durante un guasto di GitHub un run chiude con `startup_failure` e 0 lavori:
# i controlli della PR restano vuoti o in attesa e chi li guarda aspetta per sempre.
# Codici d'uscita comuni: 0 verde, 1 rosso o in corso, 3 run fallito all'avvio (rilancia), 4 nessun run dopo
# MINUTI_SENZA_RUN minuti (rilancia la CI).
EXIT_AVVIO=3
EXIT_SENZA_RUN=4
MINUTI_SENZA_RUN=20

# run_avvio_fallito <sha>: se l'ultimo run di «quality» sul commit è fallito all'avvio stampa l'avviso e torna 0.
run_avvio_fallito() {
  local riga id concl stato njobs
  riga=$(gh run list --workflow quality --commit "$1" --limit 1 --json databaseId,conclusion,status \
    -q '.[0] | "\(.databaseId)|\(.conclusion)|\(.status)"' 2>/dev/null || true)
  [ -n "$riga" ] || return 1
  IFS="|" read -r id concl stato <<<"$riga"
  if [ "$concl" = "startup_failure" ]; then
    echo "Run fallito all'avvio: rilancia con gh run rerun $id"
    return 0
  fi
  if [ "$stato" = "completed" ]; then
    njobs=$(gh run view "$id" --json jobs -q '.jobs | length' 2>/dev/null || echo "")
    if [ "$njobs" = "0" ]; then
      echo "Run fallito all'avvio: rilancia con gh run rerun $id"
      return 0
    fi
  fi
  return 1
}
