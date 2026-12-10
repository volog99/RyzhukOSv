#!/usr/bin/env bash
# Stato dei lavori in al massimo 10 righe (più le righe «REGIA FERMA»), senza scrivere nulla (solo `git fetch -q`): PR aperte con i controlli,
# («ferma da Nd» se aperta da più di 1 giorno), worktree e branch oltre a main, main rispetto a origin/main, errori dei registri.
# Uso: scripts/stato-lavori.sh   (-h per l'aiuto)
set -uo pipefail
export LC_ALL=C.UTF-8  # titoli accorciati per caratteri, non per byte
case "${1:-}" in
  -h|--help) echo "Uso: scripts/stato-lavori.sh  (PR, worktree, branch, main e errori in al massimo 10 righe)"; exit 0 ;;
esac
root=$(git rev-parse --show-toplevel 2>/dev/null) || { echo "stato-lavori: non è un repository git"; exit 1; }
cd "$(git -C "$root" worktree list --porcelain | sed -n '1s/^worktree //p')" || exit 1

# PR: stessa classificazione dei controlli di scripts/pr-stato.sh, con una sola chiamata a gh per tutte
if prs=$(gh pr list --state open --limit 50 --json number,title,createdAt,statusCheckRollup --jq '.[] |
    [.statusCheckRollup[]? | if .status == null then (if .state == "SUCCESS" then "ok" elif (.state == "PENDING" or .state == "EXPECTED") then "att" else "ko" end)
      elif .status != "COMPLETED" then "att"
      elif (.conclusion == "SUCCESS" or .conclusion == "SKIPPED" or .conclusion == "NEUTRAL") then "ok" else "ko" end] as $c
    | "\(.number)\t\(.title)\t\($c|map(select(.=="ok"))|length)\t\($c|map(select(.=="ko"))|length)\t\($c|map(select(.=="att"))|length)\t\((now - (.createdAt|fromdateiso8601)) / 86400 | floor)"' 2>/dev/null); then
  n=$(printf '%s' "$prs" | grep -c . || true)
  echo "PR aperte: $n"
  shown=$n; [ "$n" -gt 5 ] && shown=3
  i=0
  while IFS=$'\t' read -r num title ok ko att days; do
    [ -n "$num" ] || continue
    i=$((i+1)); [ "$i" -le "$shown" ] || break
    [ "${#title}" -le 40 ] || title="${title:0:39}…"
    ferma=""; [ "${days:-0}" -ge 1 ] 2>/dev/null && ferma=", ferma da ${days}g"
    echo "  #$num $title: verdi $ok, rossi $ko, in corso $att$ferma"
  done <<< "$prs"
  [ "$n" -gt "$shown" ] && echo "  … altre $((n-shown))"
else
  echo "PR aperte: ? (gh non risponde)"
fi

# Coda della CI: una coda lunga non vista blocca le PR. Ogni stato dà «quanti» e «minuti del più vecchio».
coda() { gh run list --status "$1" --limit 100 --json createdAt --jq '[.[] | (now - (.createdAt|fromdateiso8601)) / 60 | floor] | "\(length) \(max // 0)"' 2>/dev/null; }
if inco=$(coda queued) && inc=$(coda in_progress); then
  read -r nq mq <<< "$inco"; read -r np _ <<< "$inc"
  if [ "${nq:-0}" -eq 0 ] && [ "${np:-0}" -eq 0 ]; then echo "Coda CI: vuota"
  else echo "Coda CI: ${nq:-0} in coda, ${np:-0} in corso; il più vecchio in coda attende ${mq:-0} min"; fi
else
  echo "Coda CI: ? (gh non risponde)"
fi

wts=$(git worktree list --porcelain | sed -n 's/^worktree //p' | tail -n +2 | sed 's#.*/##' | tr '\n' ' ')
nw=$(printf '%s' "$wts" | wc -w | tr -d ' ')
# Giunzioni e collegamenti simbolici (punti di rianalisi) nei worktree: rimuovendo il worktree la cancellazione può
# seguirli e svuotare la cartella principale. Git Bash vede le giunzioni come collegamenti (-type l).
links=""
while IFS= read -r wt; do
  [ -n "$wt" ] || continue
  while IFS= read -r l; do
    [ -n "$l" ] && links="$links ${wt##*/}/${l#"$wt"/}"
  done < <(find "$wt" -maxdepth 4 \( -type l -print \) -o \( \( -name node_modules -o -name .venv -o -name .git \) -prune \) 2>/dev/null | head -5)
done < <(git worktree list --porcelain | sed -n 's/^worktree //p' | tail -n +2)
echo "Worktree oltre al principale: $nw${wts:+ (${wts% })}${links:+; collegamenti da togliere prima di rimuoverli:$links}"
brs=$(git for-each-ref --format='%(refname:short)' refs/heads | grep -vx main | tr '\n' ' ')
nb=$(printf '%s' "$brs" | wc -w | tr -d ' ')
echo "Branch locali oltre a main: $nb${brs:+ (${brs% })}"

# Regola non negoziabile (AGENTS.md): a fine lavoro main locale = origin/main e il checkout principale sta su main.
cur=$(git rev-parse --abbrev-ref HEAD 2>/dev/null)
nota=""; [ "$cur" = main ] || nota="; checkout principale su «$cur», non su main"
if ! git show-ref -q --verify refs/heads/main; then
  echo "main: manca il branch locale main$nota"
elif git fetch -q origin 2>/dev/null && ab=$(git rev-list --left-right --count main...origin/main 2>/dev/null); then
  read -r ahead behind <<< "$ab"
  if [ "$ahead" -eq 0 ] && [ "$behind" -eq 0 ]; then echo "main: allineato a origin/main$nota"
  else echo "main: NON allineato, $ahead avanti e $behind indietro rispetto a origin/main$nota"; fi
else
  echo "main: confronto con origin/main non riuscito (origin raggiungibile? git remote -v)$nota"
fi

# Voci dei registri: righe che iniziano con «| <numero o codice> |»; «miei» = della progettazione (Carlo)
voci=$(cat docs/ottimizzazione/errori*.md 2>/dev/null | grep -E '^\| *[A-Za-z0-9][A-Za-z0-9.-]* *\|')
t=$(printf '%s' "$voci" | grep -c . || true)
m=$(printf '%s' "$voci" | grep -c 'Progettazione (Carlo)' || true)
echo "Errori: $t totali ($m miei)"

# Regie ferme da più di un'ora (non fa fallire lo script)
if python3 -c '' 2>/dev/null; then py=(python3 -I); else py=(py -3 -I); fi
timeout 60 "${py[@]}" scripts/regie_ferme.py 2>&1 || true
