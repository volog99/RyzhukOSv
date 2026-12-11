#!/usr/bin/env bash
# Commit + push con il trailer della sessione (RYZHUK_TRAILER o <git common dir>/ryzhukos-trailer, mai committato).
# Uso: scripts/commit.sh "messaggio" [percorsi...]   (senza percorsi: tutto il repository, .gitignore escluso)
#      NO_PUSH=1 scripts/commit.sh …                 (solo commit, quando la tappa non pubblica)
set -euo pipefail
cd "$(dirname "$0")/.."
msg=$1; shift
# un messaggio che inizia con "-" è quasi sempre un'opzione scambiata per messaggio (es. -h): niente commit
case $msg in -*|"") echo "commit.sh: messaggio mancante o che inizia con '-' ($msg); uso: scripts/commit.sh \"messaggio\" [percorsi...]" >&2; exit 2;; esac
paths=("$@"); [ ${#paths[@]} -eq 0 ] && paths=(.)  # tutto: .gitignore esclude data/, .env e i segreti
# cartella .git comune: in un worktree `.git` è un file e il trailer non si trovava (commit senza attribuzione)
trailer=${RYZHUK_TRAILER:-$(cat "$(git rev-parse --git-common-dir)/ryzhukos-trailer" 2>/dev/null || true)}
if [ -z "$trailer" ] && [ "${NO_TRAILER:-}" != 1 ]; then
  echo "commit.sh: manca il trailer: scrivilo in $(git rev-parse --git-common-dir)/ryzhukos-trailer" \
       "o in RYZHUK_TRAILER (NO_TRAILER=1 per un commit senza)" >&2
  exit 1
fi
git add -A "${paths[@]}" 2>/dev/null || true
# registro degli errori: una voce senza controllo si ferma qui, non nella CI
if [ -f scripts/controlla_errori.py ] && ! git diff --cached --quiet -- 'docs/ottimizzazione/errori*'; then
  if python3 -c '' 2>/dev/null; then py=(python3 -I); else py=(py -3 -I); fi
  "${py[@]}" scripts/controlla_errori.py || { echo "commit.sh: registro degli errori da sistemare" >&2; exit 1; }
fi
git commit -q -m "$msg" ${trailer:+-m "$trailer"}
branch=$(git branch --show-current)
# dopo un'unione con squash il branch remoto ha la storia vecchia: si unisce tenendo il nostro albero (niente force)
if [ "${NO_PUSH:-}" != 1 ] && git fetch -q origin "$branch" 2>/dev/null && ! git merge-base --is-ancestor "origin/$branch" HEAD; then
  git merge -q -s ours --no-edit "origin/$branch" -m "Storia remota del branch già unita in main"
fi
pushed=0
[ "${NO_PUSH:-}" = 1 ] || for i in 1 2 3 4; do git push -q origin "$branch" 2>/dev/null && { pushed=1; break; } || sleep $((2**i)); done
[ "${NO_PUSH:-}" = 1 ] || [ $pushed = 1 ] || echo "commit.sh: PUSH NON RIUSCITO su $branch (controlla con git status -sb)" >&2
git log --oneline -1
