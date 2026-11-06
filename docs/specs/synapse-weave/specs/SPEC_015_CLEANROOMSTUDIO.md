# SPEC 015 — CleanRoom Studio — Ricostruzione autonoma di comportamenti

**Codice:** `CLEANROOMSTUDIO` · **Versione:** 0.3-draft · **Data:** 2026-11-06 · **Maturità:** fattibilità subordinata a diritti/licenze · **Priorità:** P2

> **Promessa verificabile:** Osservare funzionalità autorizzate, ricavarne contratti e ricostruirle internamente senza dipendenze runtime non desiderate, documentando origine e limiti giuridici.

**Stato:** specifica di ricerca. Nessuna funzionalità di questa SPEC è dichiarata implementata in Ryzhuk OS. Originalità della combinazione proposta, non esclusività mondiale dimostrata.

## 1. Problema, anteriorità e avvertenza
Reverse engineering, test di conformità, clean-room implementation e strumenti di analisi API non sono nuovi. Il contributo proposto è **convertire in un flusso controllato**: analisi dei diritti -> osservazioni autorizzate -> esempi comportamentali -> SPEC → test oracolo -> implementazione autonoma in Weave -> verifica differenziale -> registro di provenienza. L'obiettivo «nessun connettore» indica assenza di dipendenze **runtime**; non comporta automaticamente assenza di obblighi di attribuzione/licenza o autorizzazione.
La Direttiva 2009/24/CE distingue osservazione/studio consentiti in certe condizioni e decompilazione per interoperabilità sottoposta a limiti specifici. Verifica caso per caso di licenza, contratto e diritti; questa SPEC non è un parere legale.

## 2. Gate 0: acquisizione e liceità
`target_id`, `source_type`, `source_uri`, `license_id`, `license_snapshot_hash`, `authorized_access_basis`, `source_files_accessible`, `decompilation_authorization`, `allowed_operations`, `risk_level`, `legal_review_state`.
`MUST`: bloccare acquisizione che richiede aggiramento di accessi o protezioni; niente credenziali di terzi, scraping in violazione di termini applicabili, estrazione di segreti o codice non autorizzato. La copia letterale di codice che si desidera evitare è indipendente dal fatto che la funzione sia tecnicamente ricostruibile.

## 3. Ruoli separati
- `Observer`: esegue un componente legittimamente accessibile su input sintetici e produce *soltanto comportamenti osservati, schemi, contratti, eccezioni, condizioni limite*.
- `SpecWriter`: trasforma osservazioni in SPEC/contract senza riprodurre codice sorgente proprietario.
- `Implementer`: vede esclusivamente SPEC e fixture ripulite; sviluppa codice originale, con provenienza e citazioni delle librerie che usa.
- `Verifier`: esegue tests sul comportamento autorizzato e sull'implementazione; riporta mismatch e limiti della copertura.
Questa separazione non è sempre un obbligo di legge, ma riduce rischio di contaminazione e rende l'origine verificabile.

## 4. Pipeline
`LEGAL_SCOPED -> OBSERVING -> CONTRACT_PROPOSED -> SPEC_APPROVED -> INDEPENDENT_BUILD -> DIFFERENTIAL_TEST -> REVIEW -> INTEGRATABLE|BLOCKED`.
Scelta dei probe: input validi, bordi, error handling, concorrenza, formati, idempotenza, interazioni con stato; ogni query registra input hash e output osservato. Per azioni che comportano effetti esterni o servizi terzi non eseguire prove senza autorizzazione e limite; preferire simulatore locale/mock.

## 5. Esempio: queue dispatcher
Studiare una libreria open source *per cui la licenza permette l'uso previsto* per capire le proprietà: deduplica job, retry, scadenza lease e recupero dopo crash. Observer genera tabella input/output e invarianti, SpecWriter definisce `JOB-01…JOB-08`; Implementer produce modulo nativo per Ryzhuk OS senza import a runtime della libreria d'origine. Verifier esegue suite differenziale e stress concorrenza. Se è stata riutilizzata espressione originale o codice, registrare e rispettare i corrispondenti obblighi di licenza; non mascherare la provenienza.

## 6. Componenti e API
`POST /cleanroom/sources` (metadata + autorizzazioni), `POST /cleanroom/probes` (sandbox), `POST /cleanroom/contracts`, `POST /cleanroom/build` (solo SPEC), `POST /cleanroom/verify`, `GET /cleanroom/report`.
Il report deve esplicitare `behavior_coverage`, `unknowns`, `dependency_inventory`, `license_review`, `runtime_dependency_free`, `code_provenance`. Se l'accesso all'implementazione/fixture non è lecito, `BLOCKED`.

## 7. Sicurezza e limitazioni
- Esecuzione componente osservato in sandbox senza privilegi, con rete disabilitata o allowlist autorizzata.
- Nessuna promessa di equivalenza completa da numero finito di esempi: il report qualifica il perimetro coperto.
- Se l'opera originale è copyleft, il solo riscrivere comportamenti non garantisce automaticamente l'assenza di obblighi; revisionare artefatti e licenze.
- Moduli soggetti a brevetti, marchi, segreti industriali o contratti possono richiedere analisi separata.

## 8. Test di accettazione
`CR-01` Fonte senza autorizzazione/condizioni chiare non viene eseguita.
`CR-02` Implementer non riceve codice sorgente marcato restricted.
`CR-03` Ogni probe ha input/output, digest, versione e ambiente registrati.
`CR-04` Il report conserva mismatch e casi non coperti; vietato dichiarare equivalenza totale.
`CR-05` Tutti gli import runtime e SBOM di implementazione sono elencati, con review licenze.
`CR-06` Una richiesta di aggirare protezioni o estrarre segreti è bloccata.
`CR-07` Una candidate patch non passa su main senza Weave/TrustGate.

## Regole comuni, vincoli e confini
- Integrarsi con SPEC 001–007 tramite `project_id`, `task_id`, `spec_rev`, `head_rev`, `policy_rev`, hash dei payload e riferimento all'evidenza.
- Il sistema non può attribuire ai modelli accesso ai loro ragionamenti interni privati, né riprodurre uno stato computazionale che l'API non espone.
- Ogni nuova capacità parte con flag `disabled`; l'attivazione richiede policy proprietario e compatibilità con TrustGate.
- Nessun agente può promuovere il proprio risultato direttamente alla revisione canonica; l'eventuale modifica passa per Weave e gate indipendenti.
- Componenti con effetto esterno (spesa, deploy, messaggi, pubblicazione, credenziali, modifica del codice di Ryzhuk OS) rimangono soggetti ai permessi espliciti del proprietario.
- Dati non autorizzati o segreti non possono essere inoltrati a un modello cloud; controllo di scope prima del recupero dati e di ogni invocazione.
- MVP su singolo host con SQLite WAL + storage per hash; nessuna dipendenza obbligatoria da GitHub Actions o da nuovi servizi SaaS.