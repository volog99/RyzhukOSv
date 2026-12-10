# Processo di lavoro: qualità, velocità, token

Regole operative per ogni richiesta e ogni tappa. Il metodo è portato da un altro progetto dello stesso autore,
dove è nato da centinaia di errori registrati. Qui è adattato alla CI di Ryzhuk OS, che è un solo workflow
`quality` su Python 3.10–3.13. Le regole tecniche di `.clinerules/` restano valide (vedi `AGENTS.md`).

## 0. Le sei fasi
Ogni richiesta nuova passa da queste fasi, in quest'ordine. Idea e spec finiscono con un ok esplicito del capo;
il piano lo approva Carlo, da solo (decisione del capo, 08/12 e 10/12/2026). Dall'esecuzione si procede da soli fino alla fine, fermandosi solo per un blocco vero.

1. **Sviluppo dell'idea**
   - skill `superpowers:brainstorming`;
   - esplorazione mirata del codice (`grep`, `scripts/outline.sh`);
   - domande di chiarimento con opzioni e una consigliata, una alla volta;
   - uscita: scelte del capo scritte in `docs/idee/quaderno.md`, nessun codice.
2. **Ricerca del materiale di riuso**
   - cosa: file, codice, funzioni, prompt, template, dati, test, progetti interi da cui partire;
   - dove, in ordine:
     1. il progetto stesso: `grep` e `docs/STATO-SVILUPPO.md`, dove molti pezzi esistono già;
     2. le specifiche in `docs/specs/` e `docs/superpowers/specs/`;
     3. online, senza limiti di fonte.
   - **licenze:** per ogni pezzo si annota la licenza. Ryzhuk OS è proprietario: si copia solo codice permissivo,
     annotato in `THIRD_PARTY_NOTICES.md`; GPL, AGPL o «nessuna licenza» solo con un ok del capo;
   - **nessuna dipendenza nuova senza ok:** il materiale si copia e si adatta nel modulo giusto, con
     `# Adattato da <progetto>/<percorso>`;
   - per ogni pezzo: cosa fa risparmiare, quanto va adattato, rischi;
   - uscita: elenco dei pezzi scelti, che lo spec e il piano citano. L'agente `ricercatore-riuso` scrive la tabella.
3. **Spec** (`docs/superpowers/specs/<data>-<nome>-design.md`)
   - contenuto: obiettivo, scelte del capo, comportamento, dati, permessi e audit, casi limite (valore vuoto
     sempre), errori;
   - una funzione per il proprietario ha backend, persistenza, permesso, audit, controllo nell'interfaccia, stati di
     errore, test e documentazione (`.clinerules/00-ryzhukos-core.md`);
   - se riusa un filtro esistente (es. `redact`), prima elenca i pattern che quel filtro tocca e l'effetto sui dati
     legittimi (lezione PG0b);
   - controllo con `docs/ottimizzazione/checklist-spec.md`;
   - massimo 2 giri: il primo critico legge tutta la spec con la checklist, il secondo solo il delta; un terzo giro
     solo per un HIGH nuovo;
   - uscita: ok del capo.
4. **Piano di sviluppo** (`docs/superpowers/plans/<data>-<nome>.md` + registro `-avanzamento.md`)
   - skill `superpowers:writing-plans`;
   - tappe piccole, una PR ciascuna, con le voci verificabili e i pezzi di riuso da portare;
   - per ogni tappa: file toccati, test da scrivere, rischi, stima;
   - uscita: ok di Carlo.
5. **Esecuzione del piano** — per ogni tappa:
   1. un subagent `esecutore-tappa` nuovo in un worktree, da `main` aggiornato;
   2. per ogni voce: test rosso, poi correzione minima, test verde e lint (`&&`), con i tetti della sezione 1;
   3. commit con `scripts/commit.sh`; push a fine giro; PR in italiano;
   4. la regia aspetta la CI e lancia `revisore-pr` sul diff;
   5. errori nuovi in `docs/ottimizzazione/errori-<tappa>.md` (o nella descrizione della PR), mai in `errori.md`;
   6. unione squash con `scripts/unisci-tappa.sh <n>`, registro aggiornato;
      (la fa un agente di tipo `unione-pr`)
   7. procedura ripetuta → script o skill, subito.
6. **Progetto finito**
   - CI verde su `main`; prova reale della plancia sui flussi nuovi;
   - documenti aggiornati: spec con lo stato, `docs/roadmap.md`, `docs/architettura.md`, `docs/STATO-SVILUPPO.md`
     se cambia ciò che si può fare;
   - retrospettiva con numeri e regole nuove in `AGENTS.md` o nelle skill;
   - registro chiuso, branch puliti, nessuna PR aperta; riepilogo al capo in poche righe;
   - la PR di chiusura del blocco riunisce:
     - gli errori, con `scripts/riunisci_errori.py`;
     - le righe di registro e roadmap scritte nelle descrizioni delle PR.

## 1. Stop e tetti (contro loop e blocchi)
- **Regola dei 2 tentativi** (`.clinerules/00-ryzhukos-core.md`):
  - lo stesso rosso dopo due correzioni equivalenti → stop e skill `superpowers:systematic-debugging` (riprodurre,
    isolare, ipotesi scritta);
  - con la causa ancora ignota si riportano prova e decisione richiesta.
- **Nessun progresso = stop:** due giri consecutivi senza un test in più verde o un commit → si scrive in una riga
  cosa blocca e si cambia approccio (o si chiede al capo se la scelta è sua).
- **Tempo massimo per comando:** `timeout` esplicito sui comandi lunghi. Un comando che supera il tetto si indaga,
  non si rilancia uguale.
- **Mai `sleep` per aspettare:** i comandi lunghi vanno in background e si aspetta la notifica.
- **Un errore che torna** (stesso messaggio due volte nella stessa tappa) si scrive subito in `errori-<tappa>.md`.
- **Niente conflitti fra PR parallele:** ogni tappa scrive solo file suoi; i documenti comuni (roadmap, registro,
  `errori.md`) li aggiorna la PR di chiusura.

## 2. Prove, non memoria (contro le allucinazioni)
- **API esterne:** prima di usare una funzione di una libreria si controlla la versione installata, non si va a
  memoria.
- **Simboli del progetto:** prima di chiamare una funzione interna, `grep -n "def nome"`; mai nomi di file, route o
  campi dedotti. Le route e i tipi del server sono nel registro dei contratti (`scripts/verify_contract_registry.py`).
- **«Fatto» solo con l'output:** ogni affermazione di verde riporta il numero dal comando (`N passed`).
- **Rapporto contro diff:** la regia confronta le voci dichiarate con `git diff --stat origin/main..HEAD`; una voce
  senza file toccati né test è «non fatta».
- **Test che non si piegano:** vietato modificare un'asserzione per far passare un test senza scriverne il motivo
  nel commit.

## 3. Token
- **Briefing a cascata:** a inizio tappa si leggono, in quest'ordine:
  1. la sezione del piano;
  2. le voci dell'incarico;
  3. le ultime 15 righe di `errori.md`.

  Il resto si legge solo se serve, sempre con `grep` prima.
- **Output a dieta:** ogni comando con output lungo finisce con `| tail -n 20` o un `grep` sugli errori; nei test
  `-q`.
- **Test mirati durante il lavoro:** solo il file di test toccato; la suite la esegue la CI.
- **Niente rielaborazioni:** non si rilegge un file appena scritto; risposta finale di tappa ≤ 5 righe.
- **Contesto stabile:** stesso modello e stesso livello di ragionamento per tutta la tappa (cache).
- **Revisioni:** bloccano solo HIGH e MED. I LOW vanno in una lista nella descrizione della PR e si sistemano nella
  tappa successiva sugli stessi file, senza un giro in più.
- **Revisore per rischio:** Sonnet per tappe di soli documenti o di sola interfaccia; Opus per sicurezza, segreti,
  permessi, gate, contratti e controllo delle unioni.
- **Misura:** la regia annota in `docs/ottimizzazione/<blocco>.md` token e durata di ogni subagent, dalla notifica
  di fine (`subagent_tokens`, `duration_ms`), così ogni ottimizzazione si misura.

## 4. Velocità
- **Chiamate indipendenti insieme** in un solo messaggio.
- **Regia e subagent nuovi:**
  - la sessione principale non legge log né file interi;
  - ogni tappa va a un subagent nuovo in worktree, mai a un agente riusato;
  - l'incarico dice obiettivo, sezioni di spec e piano, file vietati, nome del file `errori-<tappa>.md`;
  - le regole fisse stanno in `.claude/agents/`.
- **Parallelismo:** le tappe senza file in comune partono insieme, fino a 3 esecutori.
- **Piano in anticipo:** mentre il capo valuta una spec, si scrive già il piano della spec precedente approvata.
- **Verifiche in CI, PC libero:** in locale solo il test TDD e il lint.
- **Revisione in parallelo alla CI:** la revisione indipendente parte appena la PR è aperta.
- **Unione senza riallineare:** una PR senza conflitti con tutti i controlli verdi si unisce subito, senza
  aggiornarla a `main`.
- **Niente bozze di PR nel repo** (`pr.md`, `pr-<tappa>.md`): il testo va nella descrizione della PR
  (`gh pr create --body-file -`); `scripts/controlla_radice.py` nel pre-push e il `.gitignore` lo impediscono.
- **Procedura alla seconda ripetizione = script** (`scripts/`), alla terza = skill.

## 5. Qualità
- Ordine fisso per voce: test rosso → correzione minima → test verde → lint, con `&&`.
- Prima della PR, `git diff origin/main..HEAD | grep -nE "print\(|TODO|breakpoint\(|pdb"` va controllato: ogni
  riga trovata si toglie o si giustifica.
- Valore vuoto sempre testato; compatibilità con Python 3.10 (niente sintassi più nuova).
