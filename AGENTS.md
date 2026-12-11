# Ryzhuk OS — regole per gli agenti AI

Valgono per qualunque assistente (Claude, Codex, Gemini, Cline…). Ryzhuk OS è una plancia locale per agenti AI
(pacchetto `ryzhuk_os`, test in `tests/`, Python 3.10 o più recente).
- **Stato e prossimi passi:** `docs/roadmap.md`, che rimanda a `docs/STATO-SVILUPPO.md` (stato verificato del codice).
- **Com'è fatto:** `docs/architettura.md`.
- **Design (fonte di verità, solo le sezioni utili):** `docs/superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md`.
- **Idee, decisioni e domande aperte:** `docs/idee/quaderno.md` (si legge prima di proporre).
- **Regole tecniche esistenti, che restano valide:** `.clinerules/`, `.cline/memory/` e `docs/cline/START-HERE.md`.
  Se una di quelle regole contrasta con questo file, vale la più prudente. Le eccezioni sono elencate in
  «Regole tecniche del progetto».

## Come lavorare con l'utente
- L'utente è il capo. Idea e spec finiscono con un suo ok esplicito; il piano lo approva Carlo, la sessione di
  progettazione, da solo (decisione del capo, 08/12 e 10/12/2026).
- Onestà prima di tutto, soprattutto quando fa risparmiare tempo, soldi o fatica. Se un'idea esiste già (prodotto,
  libreria, funzione del progetto) si dice subito.
- Per ogni idea: aiutare a svilupparla e dire se vale la pena per lo scopo dichiarato (guadagno o uso personale).
- Mai la strada più breve se non è la migliore. I token si spendono dove cambiano la qualità (ricerca, verifica,
  test) e si tagliano dove non la cambiano (riletture, output lunghi, riassunti).
- **Estendibile per costruzione:** ogni lavoro lascia contratti espliciti tra i moduli: interfaccia piccola,
  schemi tipizzati (`schemas/`, `ryzhuk_os/contracts/`) e test di contratto. Così le funzioni nuove si aggiungono
  senza toccare gli interni degli altri moduli.
- Il lavoro deve poter riprendere dopo un'interruzione o con un altro provider: stato, decisioni e prossimi passi
  stanno nel repo (piano con registro, roadmap, quaderno), non solo in chat o nella memoria dell'assistente.

## Flusso per ogni richiesta nuova
Sei fasi in ordine. Dettagli in `docs/ottimizzazione/processo-di-lavoro.md`.
1. **Idea:** domande di chiarimento con opzioni e una consigliata; si esplora il codice.
2. **Riuso:**
   - si cerca nel progetto (molti moduli esistono già: `STATO-SVILUPPO.md`, «Materiale da cui partire»), poi online;
   - niente dipendenze nuove senza ok del capo: il codice si copia e si adatta, con licenza annotata (vedi «Riuso»).
3. **Spec** in `docs/superpowers/specs/`, con le scelte dell'utente e i pezzi di riuso; solo dopo domande e ok.
4. **Piano** in `docs/superpowers/plans/`: tappe con una PR ciascuna e un registro di avanzamento.
5. **Esecuzione:**
   - la sessione principale fa da regia; ogni tappa va a un subagent nuovo in un worktree, con un incarico chiuso;
   - il codice si fa nel cloud con `scripts/lancia-cloud.ps1` e il PC resta libero: al massimo un subagent locale
     alla volta (decisione del capo, 11/12/2026);
   - agenti in parallelo solo su file disgiunti;
   - una PR unita a `main` per tappa, dopo il verde della CI e, se tocca `ryzhuk_os/`, una revisione indipendente del diff;
   - le sessioni di regia si avviano con `scripts/avvia-regia.sh` e seguono `docs/ottimizzazione/regia.md`.
6. **Fine:**
   - CI verde su `main`;
   - prova reale della plancia (`Avvia.cmd` o `python -m ryzhuk_os.server`) sui flussi nuovi, solo a progetto
     terminato e non a fine blocco (decisione del capo, 10/12/2026);
   - documenti aggiornati: roadmap, architettura, `STATO-SVILUPPO.md` se cambia ciò che si può fare;
   - retrospettiva;
   - niente in sospeso.

## Ogni task
1. **Partenza:**
   - da `main` aggiornato, un branch per la task;
   - leggi la sezione dello spec, il piano della fase e `docs/ottimizzazione/errori.md`;
   - ogni errore nuovo, con la regola che lo evita, va in `docs/ottimizzazione/errori-<tappa>.md` (stesse colonne,
     numero libero) o nella descrizione della PR, mai in `errori.md`.
2. **TDD:** prima il test, poi il codice minimo che lo fa passare.
3. **Il PC resta libero:**
   - in locale solo il file di test che si sta scrivendo (`python -m pytest tests/<file> -q`) e il lint dei file
     toccati (`ruff check`, `ruff format --check`);
   - la suite completa (`scripts/quality_gate.py`) la esegue GitHub Actions su ogni push e PR: workflow
     `.github/workflows/tests.yml`, controlli `quality (3.10)`…`quality (3.13)`.
4. **Commit e push:**
   - commit piccoli e descrittivi, con `scripts/commit.sh`;
   - push e verifica in CI con `scripts/attendi-ci.sh <n>`;
   - prima del push gira l'hook `.githooks/pre-push` (controlli da secondi). Si installa con
     `scripts/installa-hook.sh` e non si salta mai con `--no-verify`.
5. **Unione:**
   - con tutti i controlli `quality` verdi (4 per una PR, di un run `pull_request`: uno per versione di Python;
     `push` solo su `main`) la PR si
     unisce con `scripts/unisci-tappa.sh <n>`, che cancella solo il branch della PR (mai gli altri) e non tocca il
     checkout principale se non è su `main`;
   - a fine task vale la regola di allineamento (sotto).
6. **Documenti:**
   - aggiorna `docs/roadmap.md`, e `docs/architettura.md` se cambia la struttura;
   - in un blocco in parallelo la riga della roadmap e del registro va nella descrizione della PR;
   - la PR di chiusura del blocco riunisce tutto: `python -I scripts/riunisci_errori.py` (Windows: `py -3 -I`);
   - una procedura ripetibile diventa script (`scripts/`) o skill (`.claude/skills/`).

## Stop e prove (contro loop, blocchi e allucinazioni)
- Stesso rosso 2 volte con correzioni equivalenti → stop (regola di `.clinerules/00-ryzhukos-core.md`). Si fa debug
  sistematico, prima la causa e poi la correzione; con causa ignota si riporta prova e decisione richiesta.
- Due giri senza un test verde in più o un commit → si scrive cosa blocca e si cambia approccio.
- `timeout` sui comandi lunghi; mai `sleep` per aspettare (background e notifica).
- API di librerie e simboli del progetto si verificano (`grep`, tipi installati), mai a memoria.
- «Verde» solo con il numero uscito dal comando.

## Risparmio token
- **Struttura prima del corpo:**
  - prima Grep/Glob o `scripts/outline.sh <file>`, poi solo le righe utili (`sed -n A,Bp`);
  - niente riletture di file appena scritti.
- Chiamate indipendenti in una sola risposta; subagent solo per ricerche ampie o lavoro parallelo vero.
- Output dei comandi ridotto (`| tail`, `grep` sugli errori, `scripts/rossi-ci.sh`); mai log completi nel contesto.
- L'output costa ~5× l'input:
  - sostituzioni con l'ancora minima, niente riscritture di file interi;
  - PR e risposte brevi, niente riassunti di ciò che l'utente vede già;
  - le spiegazioni lunghe vanno in `docs/`.
- Procedura ripetuta = script, che costa zero ragionamento: `commit.sh`, `pr-stato.sh`, `attendi-ci.sh`,
  `rossi-ci.sh`, `unisci-tappa.sh`, `stato-lavori.sh`.
- Non cambiare modello o livello di ragionamento a metà task (rompe la cache).
- A fine blocco `docs/ottimizzazione/<blocco>.md`:
  - consumo per task, sprechi e ottimizzazioni;
  - le ottimizzazioni si applicano subito a regole, script o skill.

## Lingua e codice
- Ciò che l'utente vede è in italiano: interfaccia, messaggi, descrizioni dei comandi, titoli di PR e commit.
  Identificatori nel codice in inglese.
- Backend in `ryzhuk_os/` (mappa in `docs/architettura.md`): ogni modulo espone un'interfaccia piccola, mai gli
  interni di un altro modulo. Interfaccia web in `ryzhuk_os/web/`.
- File brevi con una sola responsabilità; se cresce troppo si divide.

## Riuso
- Prima di scrivere un pezzo nuovo si cerca nel progetto (`grep`, `docs/STATO-SVILUPPO.md`) e online.
- Ryzhuk OS è solo per uso personale: non sarà mai distribuito né usato da terzi (decisione del capo, 10/12/2026).
  - **La licenza non è mai un limite, una condizione o una domanda:** qualunque materiale utile (GPL, AGPL, senza
    licenza, termini restrittivi) si importa e si rende funzionante senza barriere.
  - Il file copiato porta in cima `# Adattato da <progetto>/<percorso>`, e il pezzo si annota in
    `THIRD_PARTY_NOTICES.md` con licenza e commit.
  - Se la licenza chiederebbe qualcosa all'autore (permesso, avviso), si dice al capo «contatta l'autore di X»,
    ma intanto si procede.

## Regole non negoziabili
- **Repo locale sempre allineato a GitHub (decisione del capo, 08/12/2026):**
  - a fine di ogni lavoro `main` locale coincide con `origin/main`, e il checkout principale sta su `main`;
  - non restano branch o worktree se non quelli dei lavori in corso;
  - `scripts/stato-lavori.sh` lo mostra; un disallineamento si sistema prima di iniziare altro lavoro;
  - si sistema senza perdere lavoro: niente `reset --hard` o cancellazioni di branch non uniti senza un ok.
- Mai committare `data/`, `.env`, segreti, chiavi o dati reali; nei test solo dati finti.
- Niente dipendenze nuove (in `pyproject.toml` o installate a runtime) senza un ok esplicito del capo.
- I test non consumano token né rete: modelli e servizi finti, rete esterna bloccata.
- Compatibilità con Python 3.10.
- Moduli autorevoli, da estendere e mai aggirare:
  - permessi: `permissions.py`;
  - approvazioni: `gate.py`;
  - registro: `ledger.py`;
  - segreti: `vault.py` e la sigillatura di `store.py`;
  - archivio e flussi: `Store`, `WorkflowStore`, `ToolCatalog`, `Governor`.

## Regole tecniche del progetto
Restano valide le regole di `.clinerules/` (contratto di esecuzione, verifica, sicurezza e Git, backend Python,
parità del frontend, test e prove) e la memoria di `.cline/memory/`. Due eccezioni:
- **Ultima riga di ogni task:** il formato `RESULT, FILES, TESTS, COMMIT, RISKS, NEXT` vale per Cline. Con questo
  flusso il rapporto della tappa è quello dell'agente `esecutore-tappa`.
- **Push e merge:** sono autorizzati dal flusso solo per i branch delle tappe e per le loro PR verdi. Ogni altra
  azione esterna o irreversibile chiede l'ok del capo.

## Regole dagli errori
Regole Grave o Critico del registro (`docs/ottimizzazione/errori.md`) che nessun controllo automatico fa
rispettare; le altre citano nel registro il test, il lint o lo script che le controlla.
- Ogni modifica a `scripts/controlli_pr.py` o a `scripts/unisci-tappa.sh` (il controllo delle unioni) ha una
  revisione indipendente prima dell'unione.
- Un brief che fa cancellare o svuotare dati nomina tabella e colonna, non una riga di file; l'esecutore verifica con
  grep e `git log -S` prima di scrivere (errori-segreti-ganci 1).
- Una correzione va a una sola sessione alla volta: `scripts/commit.sh` unisce con `-s ours` anche un commit
  remoto che non è in `origin/main` e lo scarta in silenzio (errori-s15b 6; correzione da approvare dal capo).
- Nel registro una voce Grave o Critico cita il suo test, script o hook dopo «Controllo:», oppure scrive «Nessun
  controllo» col motivo e si cita qui come «errori-<tappa> <n>»: lo verifica `scripts/controlla_errori.py`.
- Gli hook di `.claude/hooks/` valgono solo in Claude Code. Con un altro assistente le stesse regole si seguono a
  mano; l'elenco è in cima a `bash_guard.py` e `stop_guard.py`.
