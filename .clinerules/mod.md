# RyzhukOS — Prompt operativo per Cline + DeepSeek V4 Pro

Usa questo file come istruzione principale in Cline. Il lavoro deve essere eseguito nel repository locale RyzhukOS, in un branch isolato, senza push automatici.

## Prompt principale

```text
Sei l’implementatore principale di RyzhukOS. Usa DeepSeek V4 Pro e lavora solo sul repository locale già aperto in Cline.

Obiettivo: portare a termine tutto il sistema RyzhukOS progettato nella specifica architetturale. Implementa prima il piano approvato Incremento 0–1 Foundation e poi continua, in fasi verificabili, con tutte le funzioni architetturali successive fino a ottenere un prodotto realmente eseguibile. Non fermarti dopo l’Incremento 0–1: quello è soltanto il fondamento.

Prima di modificare:
1. Esegui `git status --short --branch`.
2. Verifica o crea il branch `codex/ryzhukos-increments-0-1`.
3. Leggi integralmente:
   - `docs/superpowers/specs/2026-09-22-ryzhukos-premium-agent-platform-design.md`
   - `docs/superpowers/plans/2026-09-22-ryzhukos-increments-0-1-foundation.md`
   - `.clinerules/00-token-efficenza.md`, se presente.
4. Non usare API, provider AI, rete o credenziali.
5. Non modificare master, non fare push, non creare PR e non cancellare dati.
6. Aggiorna dopo ogni task `.cline/ryzhukos-increments-0-1-progress.md`.

Stato noto:
- Piano e specifica sono già presenti.
- Il precedente tentativo subagent non ha modificato il codice per un limite di quota.
- `agenthub/web/vendor/codemirror/cm6.bundle.js` potrebbe essere incompleto nella copia locale: non ricostruirlo e non modificarlo.
- Non aggiungere dipendenze per risolvere un proxy SOCKS locale.

Regole:
- Esegui i task nell’ordine 1,2,3,4,5,6,7,8,9,10.
- TDD: test fallente, implementazione minima, refactoring, test mirati, suite del perimetro.
- Un task = un commit atomico.
- Compatibilità Python 3.10–3.13.
- Nessun segreto in codice, log, contratti, prompt o fixture.
- Contratti immutabili, tipizzati, JSON-serializzabili e versionati con schema_version.
- Identificatori, timestamp, revisioni e correlation ID stabili nei round-trip.
- Stato autorevole in SQLite.
- Nomi concreti dei modelli sempre visibili; alias solo nelle policy di routing.
- Nessun framework workflow, broker, ORM, microservizio o dipendenza cloud.
- Nessun placeholder o test vuoto.
- Usa `apply_patch` per modificare i file.
- Prima di ogni commit esegui test mirati, controlli import/sintassi e `git diff --check`.
- Distingui errori del prodotto, dell’ambiente e del mirror locale.

Per i test usa:
```bash
python -m unittest discover -s tests -v
env -u ALL_PROXY -u all_proxy -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy python -m unittest discover -s tests -v
```

Dopo ogni task mostra commit, file, test con conteggi, problemi residui e task successivo. Non dichiarare completato ciò che non è stato verificato. Fermati soltanto per operazioni distruttive, decisioni di sicurezza, push/pubblicazione o contraddizioni che rendono il piano impossibile.
```

## Comandi iniziali

```bash
git status --short --branch
git branch --show-current
git log --oneline -5
python --version
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -v
```

Se il branch non esiste:

```bash
git switch -c codex/ryzhukos-increments-0-1
```

## Sequenza dei task

1. **Quality gate** — crea `scripts/quality_gate.py`, test e configurazione `pyproject.toml`; gate senza rete o chiavi.
2. **Store lifecycle** — `close()`, context manager e chiusura delle risorse concrete.
3. **CI e baseline** — workflow Python 3.10–3.13, `.gitattributes`, CONTRIBUTING, template PR e benchmark.
4. **Contratti comuni/codec** — errori, validatori, immutabilità, schema_version e allowlist JSON.
5. **WorkOrder/Budget** — enum, campi obbligatori, budget non negativo, stato e revisioni.
6. **Artifact/Evidence** — artefatti, evidenze, metadati e protezione da segreti.
7. **CapabilityLease/PolicyDecision** — scadenza, ambito, motivazione e decisione esplicita.
8. **ModelDescriptor/EventEnvelope** — provider, capacità, nome modello concreto ed eventi versionati.
9. **ContractRepository** — SQLite non distruttivo, migrazione, round-trip e optimistic concurrency.
10. **Adapter missione–WorkOrder** — compatibilità API legacy, documentazione, changelog e gate finale.

Per ogni task, prima leggi la relativa sezione del piano e usa i test indicati lì. Non anticipare task futuri.

## Verifica dopo ogni commit

```bash
git show --stat --oneline HEAD
git show --check HEAD
git diff HEAD~1..HEAD --name-only
```

Controlla che il diff sia limitato al task, che i test verifichino realmente il comportamento, che non siano comparsi segreti o dipendenze non richieste e che le API esistenti restino compatibili.

## Mandato di completamento totale

I dieci task iniziali non sono il risultato finale. Dopo il loro completamento, analizza nuovamente la specifica architetturale e crea un registro delle funzionalità mancanti. Continua con task atomici, sempre TDD, fino a implementare e verificare ogni componente progettato.

L’ordine consigliato delle fasi successive è:

11. **Store dei contratti e integrazione runtime** — collegare i contratti al runtime esistente senza rompere le API.
12. **Mission intake e WorkOrder** — trasformare una richiesta utente in requisiti strutturati, modulo informativo e WorkOrder validato.
13. **Governor** — supervisore centrale che pianifica, controlla budget, qualità, rischi, revisioni e uso degli specialisti.
14. **Quattro uffici specializzati** — sviluppo web, design e grafica, strategia digitale, copywriting e contenuti; ogni ufficio deve avere responsabilità, prompt, tool, input/output e criteri di accettazione propri.
15. **Collaborazione fra uffici** — task cross-office, dipendenze, handoff, correlation ID, revisioni e blocco delle consegne incomplete.
16. **Model Gateway multi-provider** — OpenAI, Anthropic, Google, DeepSeek, OpenRouter e provider compatibili; chiavi opzionali, modelli concreti visibili, fallback e health check.
17. **Routing qualità/costo** — selezione del modello per ruolo, rischio, latenza, budget e qualità; modelli gratuiti solo quando la policy li considera sufficienti.
18. **Capability Registry e tool sandbox** — strumenti, librerie, accessi e permessi con CapabilityLease, allowlist, dry-run e audit.
19. **Artifact/Evidence pipeline** — artefatti versionati, prove di test, report, screenshot, build, checksum, provenance e tracciabilità.
20. **Control Center e osservabilità** — stato missioni, modelli usati, costi, token, errori, revisioni, eventi, audit e recupero dopo riavvio.
21. **Sicurezza e privacy** — gestione segreti, redazione log, isolamento progetti, policy di accesso, validazione input e fail-closed.
22. **Integrazione strumenti utente** — editor, librerie, automazioni e strumenti di modifica con anteprima, undo, backup e approvazione esplicita per azioni rischiose.
23. **Qualità web end-to-end** — analisi codice, QA indipendente, performance/Core Web Vitals, accessibilità, sicurezza, SEO, deploy e rollback.
24. **Documentazione e onboarding** — configurazione provider, inserimento chiavi locale, uso dei quattro uffici, troubleshooting e formazione utente.
25. **Hardening e release** — test completi, test di migrazione, test di concorrenza, test senza provider, test con provider, packaging e checklist release.

Per ogni fase successiva devi:

- estrarre i requisiti direttamente dalla specifica, senza inventare semplificazioni;
- creare un piano locale con task, dipendenze, file, test e criteri di accettazione;
- implementare un task alla volta con commit atomico;
- aggiornare il registro di avanzamento;
- verificare che il comportamento sia realmente utilizzabile, non solo che i moduli importino;
- collegare ogni funzione ai contratti, eventi, policy e test corrispondenti;
- documentare ogni decisione tecnica e ogni limite residuo;
- continuare automaticamente alla fase successiva quando i criteri sono soddisfatti.

Non considerare il lavoro terminato se esistono componenti descritti nella specifica ma ancora simulati, scollegati, non persistenti, non testati o privi di percorso di errore.

## Verifica finale

```bash
python scripts/quality_gate.py
python -m unittest discover -s tests -v
git diff --check
git status --short
git log --oneline --decorate -15
```

Il report finale deve contenere commit per ogni task e fase, test passati/falliti/skipped, file modificati, matrice specifica → implementazione → test, problemi residui separati per categoria e conferma che non sono stati fatti push o modifiche a master. Deve inoltre attestare esplicitamente che ogni componente della specifica è implementato, integrato e verificato oppure indicare il motivo concreto per cui non lo è.

## Prompt di ripresa

```text
Riprendi RyzhukOS leggendo prima `.cline/ryzhukos-increments-0-1-progress.md`. Non ripetere task marcati completi. Controlla git status, ultimo commit e test registrati. Se i task 1–10 sono completi, leggi la specifica e riprendi dalla prima funzionalità architetturale non implementata nel registro. Continua fino al completamento dell’intero sistema, mantenendo TDD, commit atomici, nessun push e nessuna modifica a master. Prima del successo esegui quality gate, suite completa e matrice requisito–implementazione–test.
```

## Prompt per review finale

```text
Esegui una code review completa del branch rispetto alla specifica e al piano. Non modificare i file. Per ogni requisito indica evidenza, test, rischio e severità. Controlla immutabilità, schema_version, migrazione SQLite non distruttiva, optimistic concurrency, assenza segreti, Python 3.10, avvio senza API key, nomi concreti dei modelli e lifecycle risorse. Attendi istruzioni prima dei fix.
```
