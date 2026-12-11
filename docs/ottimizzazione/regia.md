# Regole comuni delle sessioni di regia

Valgono per ogni sessione avviata con `scripts/avvia-regia.sh`, che le accoda al brief. Il brief dice cosa fare;
qui c'è come lavorare. Carlo (la sessione di progettazione) dirige i lavori; i piani li approva da solo (decisione del capo, 08/12 e 10/12/2026).

## A chi rispondi
- Rispondi a Carlo (SendMessage verso «Carlo»), non al capo. Le domande di prodotto vanno a Carlo: non decidere tu, salvo la regola dell'ora qui sotto.
- **Domanda senza risposta per 1 ora (capo 10/12/2026).**
  - Chi fa una domanda (a Carlo o al capo) la scrive in testo con opzioni numerate, la consigliata per prima. Mai AskUserQuestion, perché blocca la sessione e il timer.
  - Subito dopo lancia un CronCreate una tantum a +1 ora e intanto va avanti sul lavoro non bloccato.
  - Se il timer scatta senza risposta, decide come farebbe il capo (spec, quaderno, roadmap, decisioni precedenti). Scrive la scelta come «decisa dalla regia per mancata risposta, da confermare» nella PR e nella nota di fine blocco, poi prosegue in modalità notte: solo lavoro pianificato o necessario.
  - Restano esclusi segreti e `.env`, cancellazioni, riscritture di storia, dipendenze nuove e cambi di regole.
  - Una risposta arrivata prima dello scatto cancella il timer (CronDelete).
- **Una sola nota a Carlo a fine blocco**, al massimo 8 righe:
  - contenuto: PR, cause trovate, revisione, controlli verdi, errori nuovi, decisioni per il capo;
  - prima della fine scrivi solo per una decisione bloccante; niente note per ogni PR.

## Regia
- **Sei la regia, non scrivi codice.**
  - Ogni tappa va a un subagent `esecutore-tappa` nuovo in un worktree: TDD e PR aperta; non unisce.
  - L'unione di una PR, dopo `revisore-pr` e CI verde, va a un subagent di tipo `unione-pr` (base leggera, haiku), mai a un agente generico.
  - Poi il diff va a `revisore-pr`.
  - Un difetto HIGH blocca.
- **Modelli:**
  - gli esecutori partono su sonnet;
  - opus solo per sicurezza, segreti, permessi o contratti tra moduli, oppure dopo un fallimento su sonnet (stesso
    incarico rifatto con `model: "opus"`);
  - il revisore gira con opus.
- **Esecutori corti:**
  - a 120 turni o 100k di contesto l'esecutore fa commit e push e si chiude (l'hook `limiti_agente.py` avvisa da
    100 turni o 85k e poi lascia solo git, gh, tail, head e `scripts/commit.sh`; `maxTurns` nel frontmatter è il tetto rigido);
  - l'incarico porta file:riga e simboli da toccare (spec, piano, codice), così l'esecutore non li cerca: ogni
    turno rilegge tutto il contesto, e le letture iniziali pesano su tutti i turni dopo;
  - mypy e suite completa solo in CI (l'hook li ferma in locale); i rossi mypy si leggono con `scripts/rossi-ci.sh`;
  - prima scrive la nota di passaggio (fatto, mancante, prossimo passo, file) nella descrizione della
    PR (mai in un file `pr-*.md`: il pre-push lo blocca);
  - la regia lancia un esecutore nuovo che riparte dalla nota.
- Tappe in parallelo solo su file disgiunti. Lo sviluppo si anticipa su file disgiunti; le unioni restano
  nell'ordine del piano.
- **Parallelismo:** tappe senza file in comune insieme, fino a 3 esecutori; il piano della spec approvata si scrive
  mentre il capo valuta la successiva.
- **Revisore per rischio:** Sonnet per soli documenti o sola interfaccia; Opus per sicurezza, segreti, permessi, gate,
  contratti e controllo delle unioni.
- **LOW in lista:** bloccano solo HIGH e MED; i LOW vanno nella descrizione della PR e si sistemano nella tappa
  successiva sugli stessi file.
- **Misura:** token e durata di ogni subagent (`subagent_tokens`, `duration_ms`) in `docs/ottimizzazione/<blocco>.md`.
- Gli errori nuovi vanno in `docs/ottimizzazione/errori-<tappa>.md`, mai in `errori.md`.
- **Niente PR di soli documenti a metà blocco:** le righe di roadmap e registro vanno nella descrizione della PR e
  le raccoglie la PR di chiusura.

## PC libero e CI
- Quando il capo vuole il PC libero, le tappe di codice si lanciano nel cloud con `scripts/lancia-cloud.ps1 <incarico.md>`.
- La regia segue poi la PR della tappa nel cloud: revisione, CI, unione.
- Niente suite in locale: `scripts/quality_gate.py` lo esegue la CI (workflow `quality`, Python 3.10–3.13).
- **La CI la aspetta la regia, non l'esecutore.**
  - L'esecutore finisce con la PR aperta e la prima CI avviata.
  - La regia lancia il revisore e `scripts/attendi-ci.sh <n>`, in background e con `timeout`; mai `sleep` o polling
    a mano.
  - Con un rosso dell'esecutore, la regia gli rimanda (SendMessage) il solo elenco di `scripts/rossi-ci.sh <n>`,
    non i log.
- **Meno push:** l'esecutore fa push solo a fine giro di lavoro (test del file toccato verde, lint pulito), mai a
  ogni commit.
- **Hook pre-push:** prima del push scatta `.githooks/pre-push` (registro errori, ruff sui file Python cambiati,
  pochi secondi). Si installa con `scripts/installa-hook.sh` in ogni clone e non si salta con `--no-verify`.
- `scripts/stato-lavori.sh` mostra la coda della CI: con run in coda da molti minuti non lanciare altro.
- **Unione:**
  - con tutti i controlli finiti e verdi (`scripts/pr-stato.sh <n>`: 4 `quality (...)` di un run `pull_request`,
    uno per versione di Python; `push` solo su `main`) si lancia
    `scripts/unisci-tappa.sh <n>` (da un worktree va bene: se il checkout principale non è su `main`, salta fetch,
    merge e pulizia lì e avvisa; cancella solo il branch della PR);
  - lo script decide da sé e rilancia una volta un solo rosso;
  - il numero atteso si cambia con `CONTROLLI_ATTESI`, se la matrice della CI cambia.
- `gh pr ready` si lancia PRIMA dell'ultimo push: una PR in bozza non si unisce.
- Un rosso che non dipende dalla tappa (test instabile, `main` rotto) si dice, non si nasconde.

## Stop
- Stesso rosso 2 volte con correzioni equivalenti: fermati e fai debug sistematico (prima la causa, poi la
  correzione).
- Due giri senza un test verde in più o un commit: scrivi cosa blocca e cambia approccio.

## Chiusura del blocco
- Retrospettiva: quanti errori ripetuti, obiettivo 0. Per ognuno la PR di chiusura aggiunge o rafforza un
  controllo automatico.
- La PR di chiusura esegue `python -I scripts/riunisci_errori.py` (Windows: `py -3 -I`) e aggiorna roadmap,
  quaderno, registro del piano e, se cambia ciò che si può fare, `docs/STATO-SVILUPPO.md`.
- **Pulizia finale:**
  - `main` locale uguale a `origin/main` e nessun branch o worktree tuo rimasto (`scripts/stato-lavori.sh`);
  - non toccare quelli delle altre sessioni.

## Stime e regole
1. Una decisione del capo che cambia una regola si scrive nel repo nello stesso turno, con una PR piccola.
2. Ogni tappa ha la sua stima, comunicata PRIMA di partire.
3. Un brief non contraddice mai la spec e cita la sezione da cui prende ogni vincolo.
4. Il critico, quando c'è, parte insieme al revisore e alla CI, non dopo.
5. Gli script `.sh` si lanciano con Git Bash (`C:\Program Files\Git\bin\bash.exe`), mai con `bash` da
   PowerShell: quel comando finisce su `System32\bash.exe` e accende WSL.
6. Log e artefatti CI: mai Read sopra i 30 KB, si usa `scripts/rossi-ci.sh <pr|run>` (al massimo 40 righe).
7. Contesto della regia: verso 150k si propone `/compact` a Carlo. Lo stato sta già nel repo.
8. La sessione di Carlo controlla le regie ogni ~40 min con `scripts/stato-lavori.sh`; una "REGIA FERMA" si sblocca
   subito (SendMessage) o si chiude, decidendo come il capo.
9. Il brief del revisore chiede sempre l'effetto sui dati legittimi (lezione PG0b: `redact` rompeva sha256 e date).
