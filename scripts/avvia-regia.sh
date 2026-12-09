#!/usr/bin/env bash
# Avvia una sessione di regia in background: brief + riga vuota + docs/ottimizzazione/regia.md (regole comuni).
# Uso: scripts/avvia-regia.sh [--dry-run] [--opus] <nome> <brief.md>   (-h per l'aiuto)
# Parte dal worktree principale; dopo il lancio verifica lo stato con `claude agents --json --all` (fino a ~10 s):
# se è failed o done esce con errore e stampa il `detail` di ~/.claude/jobs/<id>/state.json.
# Stampa solo l'id della sessione; con --dry-run stampa il testo e non lancia nulla.
# Senza server MCP (--strict-mcp-config con elenco vuoto: esclude anche quelli dei plugin, ~0,2 GB l'uno).
# Con il freno dei limiti attivo (NO_LANCI, STOP, FINE) esce con 3 senza lanciare.
# Modello Sonnet di default (la regia instrada e basta); --opus per Opus.
set -uo pipefail
uso="Uso: scripts/avvia-regia.sh [--dry-run] [--opus] <nome> <brief.md>  (regia in background con Sonnet, stampa l'id)"
dry=0; modello=sonnet
while :; do
  case "${1:-}" in
    --dry-run) dry=1; shift ;;
    --opus) modello=opus; shift ;;
    *) break ;;
  esac
done
case "${1:-}" in
  -h|--help) echo "$uso"; exit 0 ;;
esac
[ $# -eq 2 ] || { echo "$uso"; exit 2; }
nome="$1"; brief="$2"
[ -f "$brief" ] && brief="$(cd "$(dirname "$brief")" && pwd)/$(basename "$brief")"
regole="$(cd "$(dirname "$0")/.." && pwd)/docs/ottimizzazione/regia.md"
[ -f "$brief" ] || { echo "avvia-regia: il brief $brief non esiste" >&2; exit 1; }
[ -f "$regole" ] || { echo "avvia-regia: manca $regole" >&2; exit 1; }
righe=$(wc -l < "$brief" | tr -d ' ')
[ "$righe" -le 25 ] || echo "avvia-regia: il brief ha $righe righe (consigliate al massimo 25), avvio comunque" >&2
testo="$(cat "$brief")"$'\n\n'"$(cat "$regole")"
[ "$dry" -eq 1 ] && { printf '%s\n' "$testo"; exit 0; }
# freno dei limiti d'uso (capo 09/12/2026): con NO_LANCI, STOP o FINE non parte nessuna regia.
# Usa ~/.claude/tools/sessions/limiti.py se c'è; senza, avvisa e prosegue. Sblocco: LIMITI_OK="<ok del capo>".
lim="${RYZHUK_LIMITI_DIR:-$HOME/.claude/tools/sessions}"
if [ -z "${LIMITI_OK:-}" ] && [ -f "$lim/limiti.py" ]; then
  freno=$(timeout 20 python -I -c 'import sys,time;sys.path.insert(0,sys.argv[1]);import limiti as l
d=l.decisione(l.leggi(l.limiti_file()),time.time(),l.carica_config())
print("%s (%s)"%(d.get("reason"),d.get("why")) if d.get("blocked") else "")' "$lim" 2>/dev/null)
  [ -z "$freno" ] || { echo "avvia-regia: limite d'uso $freno: niente lanci; con l'ok del capo LIMITI_OK=\"<ok>\"" >&2; exit 3; }
elif [ -z "${LIMITI_OK:-}" ]; then
  echo "avvia-regia: limiti.py non trovato, freno dei limiti saltato" >&2
fi
# parte sempre dal worktree principale: due regie in un worktree secondario condividono la cartella
if comune=$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null) \
   && [ "$(git rev-parse --path-format=absolute --git-dir)" != "$comune" ]; then
  cd "$(dirname "$comune")" || { echo "avvia-regia: worktree principale non raggiungibile" >&2; exit 1; }
fi
out=$(claude --bg -n "$nome" --model "$modello" --permission-mode auto --strict-mcp-config --mcp-config '{"mcpServers":{}}' -- "$testo" 2>&1)
rc=$?
[ "$rc" -eq 0 ] || { echo "avvia-regia: avvio fallito: $out" >&2; exit "$rc"; }
# l'id corto di `claude --bg` è di 8 cifre esadecimali (come in `claude agents --json`)
id=$(printf '%s\n' "$out" | tr -c '0-9a-f' '\n' | grep -xE '[0-9a-f]{8}' | tail -n 1)
[ -n "$id" ] || { echo "avvia-regia: id della sessione non trovato in: $out" >&2; exit 1; }
# verifica dell'avvio: una sessione morta subito stampava comunque l'id
stato_di() { claude agents --json --all 2>/dev/null | awk -v id="$1" '
  /"id":/ { dentro = (index($0, "\"" id "\"") > 0) }
  dentro && /"state":/ { gsub(/.*"state": *"|".*/, ""); print; exit }'; }
for _ in $(seq 1 "${AVVIA_REGIA_TENTATIVI:-20}"); do
  stato=$(stato_di "$id")
  case "$stato" in
    failed|done)
      detail=$(grep -m1 '"detail"' "$HOME/.claude/jobs/$id/state.json" 2>/dev/null | sed -E 's/.*"detail": *"(.*)",?$/\1/')
      echo "avvia-regia: la sessione $id è terminata subito (stato: $stato)${detail:+: $detail}" >&2
      exit 1 ;;
    working) break ;;
  esac
  sleep 0.5
done
echo "$id"
