#!/usr/bin/env bash
# Solo i test rossi di una CI, al massimo 40 righe: «test | file:riga | messaggio». Sostituisce la lettura di log e
# artefatti da centinaia di KB (errori di contesto della pulizia, 07/12/2026).
# Uso: scripts/rossi-ci.sh <numero PR | id del run | file di log | ->     («-» legge lo standard input)
# Un numero con 8 cifre o più è un run, altrimenti una PR (si leggono i run falliti della sua head).
set -uo pipefail
arg=${1:-}
case "$arg" in
  "") echo "Uso: scripts/rossi-ci.sh <PR | run | file di log | ->  (test rossi, al massimo 40 righe)"; exit 2 ;;
  -h|--help) echo "Uso: scripts/rossi-ci.sh <PR | run | file di log | ->  (test rossi, al massimo 40 righe)"; exit 0 ;;
esac

leggi() {
  if [ "$arg" = "-" ]; then cat
  elif [ -f "$arg" ]; then cat "$arg"
  elif [[ "$arg" =~ ^[0-9]{8,}$ ]]; then gh run view "$arg" --log-failed 2>&1
  elif [[ "$arg" =~ ^[0-9]+$ ]]; then
    sha=$(gh pr view "$arg" --json headRefOid -q .headRefOid) || exit 1
    for id in $(gh run list --commit "$sha" --json databaseId,conclusion -q '.[] | select(.conclusion=="failure") | .databaseId'); do
      gh run view "$id" --log-failed 2>&1
    done
  else echo "rossi-ci: argomento non valido: $arg" >&2; exit 2
  fi
}

# Si toglie il prefisso di GitHub («job<TAB>step<TAB>2026-..Z »), poi si riconoscono pytest, unittest («FAIL:»/«ERROR:»), ruff, mypy e i timeout di quality_gate.
leggi | sed -E 's/^[^\t]*\t[^\t]*\t//; s/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z //; s/\r$//' | awk '
  function tagli(s) { return length(s) > 160 ? substr(s, 1, 157) "..." : s }
  /^(FAIL|ERROR): / { n++; out[n] = tagli($0); next }
  /^[A-Za-z0-9_\/.-]+\.py:[0-9]+:[0-9]+: [A-Z]+[0-9]+ / { n++; out[n] = tagli($0); next }
  /^[A-Za-z0-9_\/.-]+\.py:[0-9]+: error: / { n++; out[n] = tagli($0); next }
  /^\[quality\] .*TIMEOUT/ { n++; out[n] = tagli($0); next }
  /^[A-Za-z0-9_\/.-]+\.py:[0-9]+: / { split($1, p, ":"); if (!(p[1] in riga)) riga[p[1]] = p[2] }
  /^FAILED / {
    t = $2; msg = ""; i = index($0, " - "); if (i > 0) msg = substr($0, i + 3)
    split(t, q, "::"); f = q[1]; r = (f in riga) ? f ":" riga[f] : f
    n++; out[n] = tagli(t " | " r " | " msg); next
  }
  /^ *[0-9]+\) .*\.(spec|test)\.[tj]sx?:[0-9]+/ {
    cur = $0; sub(/^ *[0-9]+\) /, "", cur); attesa = 1; next
  }
  attesa && /^ *(Error|TimeoutError|expect\()/ { m = $0; gsub(/^ +/, "", m); n++; out[n] = tagli(cur " | " m); attesa = 0 }
  END {
    if (n == 0) { print "Nessun test rosso riconosciuto nel log (guarda la coda: gh run view <run> --log-failed | tail -40)"; exit }
    for (k = 1; k <= n && k <= 40; k++) print out[k]
    if (n > 40) print "... altri " (n - 40) " test rossi"
  }'
