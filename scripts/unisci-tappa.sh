#!/usr/bin/env bash
# Unisce una PR solo con i controlli verdi, poi riallinea main e pulisce branch e worktree uniti.
# Adattato da SearchJob/scripts/unisci-tappa.sh (progetto dello stesso autore), ridotto alla CI «quality».
# Non tocca mai worktree con modifiche non committate. Cancella solo il branch della PR (mai gli altri già uniti) e non
# fa fetch, merge o branch nel checkout principale se questo non è su main: in quel caso avvisa e salta. Verde = nessun
# controllo rosso o in corso e ogni versione di `quality (...)` verde in un run pull_request (4 controlli di serie, vedi
# scripts/controlli_pr.py, che legge anche gli eventi da `gh pr checks`); con un solo rosso il job si rilancia una
# volta e si aspetta l'esito. Ogni modifica a questo file ha una revisione indipendente prima dell'unione.
set -uo pipefail
uso="Uso: scripts/unisci-tappa.sh <n>  (merge squash se i controlli sono verdi, un rilancio se uno solo è rosso, ff-only di main se il checkout principale è su main, pulizia del solo branch e worktree della PR)"
case "${1:-}" in
  "") echo "$uso"; exit 2 ;;
  -h|--help) echo "$uso"; exit 0 ;;
esac
n="$1"
cpr="$(cd "$(dirname "$0")" && pwd)/controlli_pr.py"
if [ -n "${PYTHON:-}" ]; then py=("$PYTHON"); elif python3 -c '' 2>/dev/null; then py=(python3); else py=(py -3); fi
st=$(gh pr view "$n" --json state --jq .state 2>/dev/null)
{ [ "$st" = "MERGED" ] || [ "$st" = "OPEN" ]; } || { echo "unisci: PR #$n non aperta (stato ${st:-sconosciuto})"; exit 1; }
# sha, branch di testa e provenienza si leggono insieme, prima di qualunque azione.
sha=$(gh pr view "$n" --json headRefOid --jq .headRefOid 2>/dev/null)
[ -n "$sha" ] || { echo "unisci: head della PR #$n non letta: non unita"; exit 1; }
head=$(gh pr view "$n" --json headRefName --jq .headRefName 2>/dev/null)
cross=$(gh pr view "$n" --json isCrossRepository --jq .isCrossRepository 2>/dev/null)

# Dopo l'unione: aggiorna main solo se il checkout principale è su main, toglie solo il branch e il worktree della PR
# e solo se non perdono nulla (file non tracciati, commit non nella PR). Vale anche per una PR già unita.
pulizia() {
  if [ -z "$head" ] || [ "$cross" != false ]; then
    echo "unisci: PR #$n da fork o senza branch di testa («${head:-vuoto}», cross-repo: ${cross:-?}): salto push --delete e pulizia locale"
    return
  fi
  main_dir=$(git worktree list --porcelain | sed -n 's/^worktree //p' | head -n 1)
  main_head=$(git -C "$main_dir" rev-parse --abbrev-ref HEAD 2>/dev/null)
  if [ "$main_head" = "$head" ]; then
    echo "unisci: il checkout principale ($main_dir) è sul branch della PR ($head): salto push --delete"
  else
    # Il lease vale solo se il remoto e' ancora all'head della PR: se il nome e' stato riusato per lavoro nuovo non si cancella.
    git push -q --force-with-lease="refs/heads/$head:$sha" origin --delete "$head" 2>/dev/null ||
      echo "unisci: branch remoto $head non cancellato (gia' tolto, o ha commit oltre l'head $sha della PR)"
  fi
  # Mai reset: solo ff-only, così un commit locale non si perde. Se il principale non è su main (qui gira il pannello
  # o un altro lavoro) non si fa NIENTE lì dentro: né fetch, né merge, né branch, né prune.
  main_ok=0
  if [ "$main_head" = main ]; then
    main_ok=1
    git -C "$main_dir" fetch -q origin main 2>/dev/null
    if [ "$(git -C "$main_dir" rev-list --count origin/main..main 2>/dev/null)" != 0 ]; then
      echo "unisci: PR #$n unita, ma il main locale ha commit propri (non in origin/main): non toccato, aggiornalo a mano"
    elif ! git -C "$main_dir" merge -q --ff-only origin/main 2>/dev/null; then
      echo "unisci: PR #$n unita, ma main locale non aggiornabile (modifiche locali in conflitto?): git -C \"$main_dir\" pull --ff-only"
    fi
  else
    echo "unisci: PR #$n unita, ma il checkout principale ($main_dir) non è su main: salto fetch, merge e cancellazione del branch lì; main locale non aggiornato (git switch main && git pull --ff-only)"
  fi
  # Il branch locale si tocca solo se non ha commit oltre l'head della PR: altrimenti si perderebbero.
  seguro=0
  if git show-ref -q --verify "refs/heads/$head"; then
    if git merge-base --is-ancestor "refs/heads/$head" "$sha" 2>/dev/null; then
      seguro=1
    else
      echo "unisci: il branch locale $head ha commit che non sono nella PR (o l'head $sha manca in locale): lascio branch e worktree"
    fi
  fi
  wtr=0
  if [ "$seguro" = 1 ]; then
    # Col merge squash il branch non risulta «unito» a main: si toglie il worktree del branch della PR, solo se è pulito
    # (anche da file non tracciati) e mai il checkout principale (prima voce); i worktree degli agenti sono bloccati: -f -f.
    while IFS= read -r wt; do
      br=$(git -C "$wt" rev-parse --abbrev-ref HEAD 2>/dev/null)
      [ "$br" = "$head" ] || continue
      stato=$(git -C "$wt" status --porcelain) || { echo "unisci: stato di $wt non leggibile, lasciato"; continue; }
      [ -z "$stato" ] || { echo "unisci: $wt ha modifiche o file non tracciati, lasciato"; continue; }
      git worktree remove -f -f "$wt" 2>/dev/null && wtr=$((wtr+1)) ||
        echo "unisci: $wt in uso, da togliere a fine blocco: git worktree remove -f -f \"$wt\" && git worktree prune"
    done < <(git worktree list --porcelain | sed -n 's/^worktree //p' | tail -n +2)
  fi
  # Si cancella solo il branch della PR, e solo se nessun worktree lo ha ancora aperto e il principale è su main.
  brr=0
  if [ "$main_ok" = 1 ]; then
    git -C "$main_dir" worktree prune
    if [ "$seguro" = 1 ] && ! git worktree list --porcelain | grep -qxF "branch refs/heads/$head"; then
      git -C "$main_dir" branch -D "$head" >/dev/null 2>&1 && brr=1
    fi
  fi
  echo "unisci: PR #$n pulita ($1), main $(git -C "$main_dir" rev-parse --short main 2>/dev/null), worktree rimossi $wtr, branch locale della PR cancellato $brr"
}
[ "$st" = "MERGED" ] && { pulizia "già unita"; exit 0; }
# Due JSON di fila: i controlli (con lo stato di bozza) e l'evento di ogni run (push o pull_request).
esito() {
  { gh pr view "$n" --json statusCheckRollup,isDraft; gh pr checks "$n" --json name,event,link; } 2>/dev/null |
    "${py[@]}" -I "$cpr" esito
}
v=$(esito)
if [ "${v%% *}" = rilancia ]; then
  rest=${v#rilancia }; run=${rest%% *}; rosso=${rest#* }
  att=$(gh run view "$run" --json attempt --jq .attempt 2>/dev/null)
  [ "${att:-0}" = 1 ] || { echo "unisci: PR #$n con «$rosso» rosso e run $run già rilanciato (tentativo ${att:-?}): non unita"; exit 1; }
  echo "unisci: «$rosso» rosso e tutti gli altri verdi: rilancio del job (una volta sola) e attesa dell'esito"
  gh run rerun "$run" --failed || { echo "unisci: rilancio del run $run non riuscito: non unita"; exit 1; }
  # Un watch partito prima che il rilancio sia registrato vedrebbe il tentativo 1, già finito: si aspetta il 2.
  for _ in $(seq 1 "${UNISCI_ATTESA:-40}"); do
    att=$(gh run view "$run" --json attempt --jq .attempt 2>/dev/null)
    [ "${att:-0}" -gt 1 ] 2>/dev/null && break
    sleep 3
  done
  [ "${att:-0}" -gt 1 ] 2>/dev/null ||
    { echo "unisci: rilancio del run $run non ancora partito: rilancia lo script tra qualche minuto"; exit 1; }
  timeout 3000 gh run watch "$run" --exit-status --interval 30 >/dev/null 2>&1
  v=$(esito)
  [ "${v%% *}" = rilancia ] && v="no «$rosso» ancora rosso dopo il rilancio"
  [ "${v%% *}" = unisci ] && v="$v dopo un rilancio (test instabile: annotalo in errori-<tappa>.md)"
fi
[ "${v%% *}" = unisci ] || { echo "unisci: PR #$n non verde (${v#no }): non unita"; exit 1; }
come="${v#unisci }"
# Senza --delete-branch: fallisce se il branch è aperto in un worktree (e allora lo script si fermerebbe a metà).
# --match-head-commit: se qualcuno ha spinto commit dopo il controllo, GitHub rifiuta il merge.
gh pr merge "$n" --squash --match-head-commit "$sha" || { echo "unisci: merge di #$n fallito"; exit 1; }
pulizia "$come"
