# SPEC 010 — SpecDNA — Specifiche viventi e prove bidirezionali

**Codice:** `SPECDNA` · **Versione:** 0.3-draft · **Data:** 2026-11-06 · **Maturità:** prototipabile · **Priorità:** P1

> **Promessa verificabile:** Ogni requisito ha un DNA di verifiche e dipendenze: una modifica del codice può generare una richiesta di revisione della SPEC, mai alterarla di nascosto.

**Stato:** specifica di ricerca. Nessuna funzionalità di questa SPEC è dichiarata implementata in Ryzhuk OS. Originalità della combinazione proposta, non esclusività mondiale dimostrata.

## 1. Ricerca e novità circoscritta
Spec-driven development, tracciabilità e test eseguibili esistono (GitHub Spec Kit, property-based testing). Proponiamo un **circuito bidirezionale e causale** tra SPEC, runtime e codice: quando cambia un file, vengono raccolte evidenze dei requisiti intaccati e si apre una *proposta di modifica della specifica* con i test che la smentiscono o la sostengono. Non trasformare il comportamento casuale del codice in nuovo requisito approvato.

## 2. Unità atomica: Requirement DNA
```json
{
  "requirement_id":"BOOK-12","spec_rev":"sha256:...","owner":"owner",
  "statement":"Due richieste identiche non producono due prenotazioni",
  "constraints":["same customer","same idempotency key"],
  "oracles":["tests/test_booking.py::test_duplicate_request"],
  "linked_symbols":["booking.create_booking"],
  "evidence_ids":[],"state":"approved"
}
```
`state=proposed|approved|disputed|deprecated`; l'approvazione è un atto registrato, non un aggettivo scelto dall'LLM. Ogni cambiamento ha `source_ref`, `caused_by_tx`, `human_approval_ref?`.

## 3. Due correnti con autorità distinta
**SPEC → codice:** requisito approvato -> generator suggerisce proprietà/test -> verifica indipendente -> Director crea task -> Weave esegue modifiche.
**Codice → SPEC:** cambio comportamento rilevato da diff, test o trace -> `drift_case` -> comparazione con clausole approvate -> proposta di correggere codice, prova o SPEC -> owner decide. **Mai** modificare automaticamente una SPEC approvata in conseguenza di codice difforme.

## 4. Ruolo del rilevamento automatico
1. Parser localizza simboli cambiati e chiamanti, incertezza esplicita.
2. Traceability Engine ricostruisce requisiti e test associati.
3. Per un requisito senza prova emette `COVERAGE_GAP`; non inventa un test che passa.
4. Un elaboratore AI può proporre più interpretazioni dell'ambiguità; contraddizioni passano a DisputeLab 014.
5. TrustGate blocca promozione se requisito `critical` ha perdita di prova, oppure chiede waiver esplicito con motivazione, durata e scope.

## 5. API e eventi
`POST /specdna/requirements`, `POST /specdna/link`, `POST /specdna/drift/check`, `POST /specdna/drift/{id}/resolve`, `GET /specdna/coverage?spec_rev=...`.
Eventi: `requirement.approved`, `coverage.lost`, `drift.detected`, `spec.change_proposed`, `spec.change_approved`, `spec.change_rejected`.

## 6. Esempio concreto
Codex modifica `create_booking()` in modo da consentire doppie chiamate. Un nuovo test passa perché verifica soltanto il codice nuovo. SpecDNA rileva la contraddizione con `BOOK-12`; il sistema non aggiorna BOOK-12 per far coincidere la SPEC con il test. Apre ticket `SPEC_CONFLICT` e chiede correzione del codice o revisione esplicita del requisito.

## 7. Test di accettazione
`DNA-01` Per ogni requisito critico il pannello mostra quali test e quali simboli forniscono evidenza.
`DNA-02` Un agente non può approvare la propria modifica alla SPEC senza permesso.
`DNA-03` Un test verde ma non collegato a BOOK-12 non certifica BOOK-12.
`DNA-04` Modifica firma/simbolo invalida solo connessioni interessate, con fallback al file se dubbio.
`DNA-05` Modifica in conflitto conserva SPEC approvata e apre disputa tracciabile.
`DNA-06` Report coverage distinguibile tra `verified`, `partial`, `missing`, `stale`, `unknown`.
`DNA-07` Migrazione SPEC con approvazione ripianifica task dipendenti senza eliminarne storia.

## 8. Dipendenze e confini
Si appoggia a Synapse 007 (dipendenze), Weave 005 (patch e intent), TrustGate 006 (gate). Non sostituisce i framework di test, né rende formalmente corretto un requisito espresso solo in linguaggio naturale.

## Regole comuni, vincoli e confini
- Integrarsi con SPEC 001–007 tramite `project_id`, `task_id`, `spec_rev`, `head_rev`, `policy_rev`, hash dei payload e riferimento all'evidenza.
- Il sistema non può attribuire ai modelli accesso ai loro ragionamenti interni privati, né riprodurre uno stato computazionale che l'API non espone.
- Ogni nuova capacità parte con flag `disabled`; l'attivazione richiede policy proprietario e compatibilità con TrustGate.
- Nessun agente può promuovere il proprio risultato direttamente alla revisione canonica; l'eventuale modifica passa per Weave e gate indipendenti.
- Componenti con effetto esterno (spesa, deploy, messaggi, pubblicazione, credenziali, modifica del codice di Ryzhuk OS) rimangono soggetti ai permessi espliciti del proprietario.
- Dati non autorizzati o segreti non possono essere inoltrati a un modello cloud; controllo di scope prima del recupero dati e di ogni invocazione.
- MVP su singolo host con SQLite WAL + storage per hash; nessuna dipendenza obbligatoria da GitHub Actions o da nuovi servizi SaaS.