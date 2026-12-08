# Quaderno delle idee e delle decisioni

Idee, decisioni del capo e domande aperte delle conversazioni di progettazione. Si legge prima di proporre. Ogni
voce ha la data; le decisioni che cambiano una regola vanno anche in `AGENTS.md`.

## Decisioni
- **08/12/2026 — Metodo di Carlo:** Ryzhuk OS adotta lo stesso flusso di lavoro dell'altro progetto del capo: sei
  fasi, sessione di regia con subagent nuovi in worktree, una PR per tappa, registro degli errori unico, hook
  pre-push, PC libero (le suite le esegue la CI). Le regole tecniche di `.clinerules/` restano valide.
- **08/12/2026 — Repo locale sempre allineato a GitHub** (regola non negoziabile in `AGENTS.md`): a fine di ogni
  lavoro `main` locale coincide con `origin/main`; restano solo i branch e i worktree dei lavori in corso.
  `scripts/stato-lavori.sh` lo mostra.
- **08/11/2026 — Prima il piano, poi il consenso** (dalla memoria del progetto): nessun lavoro parte senza un piano
  verificato e un sì esplicito del capo. Va conciliata con il flusso nuovo, dove il piano lo approva Carlo (domanda
  aperta 2).

## Domande aperte
1. **Obiettivo del progetto:** cosa deve fare Ryzhuk OS per il capo, e per guadagno o per uso personale. Da chiedere
   prima di aprire una richiesta nuova.
2. **Chi approva i piani:** il capo (decisione dell'08/11) o Carlo (flusso nuovo)? Finché il capo non sceglie vale la
   più prudente: il piano va al capo.
3. **Remoto `origin`:** nel checkout principale punta ancora al repository del vecchio account, non più attivo. Si
   ripunta con `git remote set-url origin "$(gh repo view --json url -q .url)"`, dopo l'ok del capo.
4. **`master` contro `main`:** il checkout principale sta su `master`, con commit non presenti su GitHub `main` e
   viceversa; ci sono altri branch locali e un worktree. Va deciso cosa unire e cosa archiviare, senza perdere
   lavoro.
5. **Prima CI:** non ha mai girato su questo repository. Da capire perché (Actions disattivate? workflow mai
   attivato?) e confermare gli 8 controlli `quality` attesi.
6. **Ruff:** 8 script esistenti non passano `ruff format --check` con il ruff recente e la versione non è fissata.
   Una decisione dell'08/11 diceva «versione ruff fissata in `[dev]`»: va applicata (fissare la versione e
   formattare in un commit a parte).
