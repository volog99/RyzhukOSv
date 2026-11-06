# SPEC 008 — ThoughtBridge — Linguaggio cognitivo intermedio

**Codice:** `THOUGHTBRIDGE_CIR` · **Versione:** 0.3-draft · **Data:** 2026-11-06 · **Maturità:** prototipabile · **Priorità:** P1, dopo Synapse 007

> **Promessa verificabile:** Uno stesso contributo verificabile rimane riutilizzabile da modelli diversi senza scambiare cronologie integrali o simulare la loro chain-of-thought.

**Stato:** specifica di ricerca. Nessuna funzionalità di questa SPEC è dichiarata implementata in Ryzhuk OS. Originalità della combinazione proposta, non esclusività mondiale dimostrata.

## 1. Problema e differenza rispetto al già esistente
Letta condivide memory blocks; A2A scambia task e artefatti; i modelli possono ricevere JSON strutturato. Nessuno di questi fatti, da solo, è nuovo. La **proposta originale** è una rappresentazione intermedia comune, versionata e causale, *compilata per ogni modello*: contiene solo informazioni autorizzate, distinzione evidenza/ipotesi e dichiarazioni di cosa è cambiato dall'ultimo checkpoint. Diversamente da un riassunto, deve poter essere validata da software che non usa LLM.

## 2. Oggetti del Cognitive Intermediate Representation (CIR)
Ogni contributo ha `artifact_id`, `schema_version`, `project_id`, `task_id`, `origin`, `kind`, `statement`, `evidence_refs`, `depends_on`, `scope`, `status`, `confidence_band`, `valid_for`, `created_at`.
`kind`: `fact|hypothesis|decision|constraint|question|experiment|result|counterexample`.
`status`: `proposed|verified|disputed|stale|superseded|rejected`; `verified` soltanto dopo verificatore indipendente con receipt. La confidence numerica dichiarata dal modello non attribuisce evidenza.

## 3. Pipeline originale
1. L'agente produce JSON CIR da una **risposta esterna** o da artefatti verificati, non da pensieri nascosti.
2. Il validatore rifiuta payload senza provenienza, ACL, ref coerenti o che contengano materiale non destinato alla condivisione.
3. Il resolver ordina nodi per dipendenza, rileva cicli, versioni obsolete e affermazioni incompatibili.
4. Il `ContextCompiler` costruisce una **vista** per ogni modello: stesso insieme di `artifact_id`, sintassi/prefisso/token budget personalizzati, mai una seconda verità.
5. Il `DeltaBroker` invia al prossimo *checkpoint* solo nodi nuovi/modificati; registrazione dei byte, token e omissioni.
6. Ogni eventuale riscrittura in linguaggio naturale conserva ID, link alle prove e livello di certezza. Se non entra nel budget, la vista riporta esplicitamente `partial=true`, senza nascondere vincoli critici.

## 4. Algoritmo MVP (senza modelli per la selezione primaria)
`eligible = acl_filter(CIR, caller) ∩ reachable(task.dependencies)`; priorità deterministica: vincoli di sicurezza > prerequisiti > dispute > fatti recenti > altre informazioni. Il compilatore minimizza token solo dopo aver preservato tutti i vincoli obbligatori. Se l'insieme obbligatorio non entra nel budget, restituisce `CONTEXT_BUDGET_BLOCKED` invece di troncare in silenzio.

## 5. API e protocollo
```text
POST /cir/artifacts            -> artifact_id + revision
POST /cir/verify/{artifact_id} -> evidence_receipt | disputed
POST /cir/views               -> {agent_id, task_id, token_limit, delta_since}
GET  /cir/views/{view_id}     -> rendered_payload + artifact_ids + proof_hashes
POST /cir/ack                 -> checkpoint_id (non significa che il modello abbia letto durante una generazione)
```
Esempio: Claude propone `hypothesis: create_booking non è idempotente`; il tester registra una prova; Codex riceve `fact` con receipt + riferimento alle linee e può intervenire senza ri-analizzare tutto il progetto.

## 6. Misure e scenari d'errore
- Metriche: token input totali, percentuale ref persi in compilazione, numero fatti stale esposti, tempo di onboarding nuovo modello, risultati riutilizzati con receipt.
- Privacy: filtri ACL su dati e sugli identificatori; il compilatore non deve rivelare titoli o nomi file di scope vietati.
- Se il tokenizzatore reale non è disponibile, il budget è prudenziale e marcato `estimate`; vietato dichiarare riduzioni certe.
- Permessi diversi producono viste diverse dello stesso artefatto, senza rivelare l'esistenza di elementi privati.

## 7. Criteri di accettazione
`CIR-01` Due provider ricevono lo stesso `artifact_id`, `statement_hash` e differenti formati di vista senza divergenti stati ufficiali.
`CIR-02` Modifica di una fonte rende `stale` le viste dipendenti al checkpoint successivo.
`CIR-03` Rifiutare un artefatto marcato verified privo di receipt valida.
`CIR-04` Accesso a dato vietato non produce né testo né metadati rivelatori.
`CIR-05` Budget inferiore ai vincoli indispensabili blocca il dispatch.
`CIR-06` 30 task campione: confronto con passaggio del testo completo, stessa riuscita o spiegazione del fallimento; registrare costi realmente osservabili.

## 8. Relazioni con le SPEC precedenti
Synapse 007 mantiene le celle autorevoli; CIR è **il linguaggio di scambio e di compilazione** delle celle. Director 004 sceglie il destinatario, TrustGate 006 applica ACL, Weave 003/005 aggiunge ricevute di codice. Non creare due database canonici.

## Regole comuni, vincoli e confini
- Integrarsi con SPEC 001–007 tramite `project_id`, `task_id`, `spec_rev`, `head_rev`, `policy_rev`, hash dei payload e riferimento all'evidenza.
- Il sistema non può attribuire ai modelli accesso ai loro ragionamenti interni privati, né riprodurre uno stato computazionale che l'API non espone.
- Ogni nuova capacità parte con flag `disabled`; l'attivazione richiede policy proprietario e compatibilità con TrustGate.
- Nessun agente può promuovere il proprio risultato direttamente alla revisione canonica; l'eventuale modifica passa per Weave e gate indipendenti.
- Componenti con effetto esterno (spesa, deploy, messaggi, pubblicazione, credenziali, modifica del codice di Ryzhuk OS) rimangono soggetti ai permessi espliciti del proprietario.
- Dati non autorizzati o segreti non possono essere inoltrati a un modello cloud; controllo di scope prima del recupero dati e di ogni invocazione.
- MVP su singolo host con SQLite WAL + storage per hash; nessuna dipendenza obbligatoria da GitHub Actions o da nuovi servizi SaaS.