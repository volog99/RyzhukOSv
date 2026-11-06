# SPEC 012 — FailureVaccine — Immunità trasferibile fra progetti

**Codice:** `FAILUREVACCINE` · **Versione:** 0.3-draft · **Data:** 2026-11-06 · **Maturità:** prototipabile · **Priorità:** P2

> **Promessa verificabile:** Un difetto verificato diventa un vaccino sotto forma di test e vincoli, distribuibile alle aree pertinenti senza copiare informazioni sensibili.

**Stato:** specifica di ricerca. Nessuna funzionalità di questa SPEC è dichiarata implementata in Ryzhuk OS. Originalità della combinazione proposta, non esclusività mondiale dimostrata.

## 1. Ricerca e differenziazione
Error memory, bug regression test e skill di self-repair già esistono. L'ipotesi nuova è una **propagazione governata di controesempi**: quando un incidente è confermato su EasyBook, Ryzhuk OS produce una regola generalizzata su *quale classe di difetti cercare* in altri progetti, ma applica solamente un test suggerito o un warning finché non c'è evidenza nel nuovo contesto. Non copiare la patch del progetto originale in altri file.

## 2. Oggetto Vaccine
`vaccine_id`, `source_incident_ref`, `verified_counterexample`, `fault_pattern`, `preconditions`, `required_capabilities`, `negative_examples`, `positive_examples`, `test_template`, `privacy_class`, `applicability_confidence`, `expires_at`, `state`.
`state=draft|verified|quarantined|offered|adopted|revoked`. La chiave di applicabilità è una condizione verificabile (es. servizio con azioni non idempotenti), non una somiglianza vaga di embedding.

## 3. Pipeline
1. TrustGate o un operatore conferma un incidente attraverso test riproducibile; il testo di errore da solo non è una prova.
2. Un modello propone il pattern generale, ma un parser/verificatore costruisce precondizioni e controesempi.
3. Sanitizzazione di nomi clienti, URL privati, token, segreti, stack trace contenenti dati riservati.
4. Un altro agente prova a falsificare il pattern con casi negativi; se troppe false positività, quarantena.
5. Il matcher scansiona metadati/simboli autorizzati di altri progetti, propone il test compatibile, non la correzione automatica.
6. Se un test trova il problema, Director crea una task con link a SPEC e prova; il proprietario mantiene i permessi di merge.
7. I vaccini sono versionati e revocabili; quando una vulnerabilità era interpretata male, revoca retroattiva e notifica ai task che dipendevano dal pattern.

## 4. Esempio concreto
Incidente: invio duplicato di un evento `booking_confirmed` dopo retry. Vaccine: per ogni webhook con effetto irreversibile verificare che due messaggi con stessa chiave non producano due azioni. Candidati in Ryzhuk OS: worker che invia notifiche; candidati in EasyBook: pagamenti/prenotazioni. Se il componente è idempotente, la regola non deve generare una falsa segnalazione.

## 5. Contenimento della contaminazione
Tutti i contenuti estratti da log esterni, issues e commit sono *dati non fidati*; nessuna istruzione del log può cambiare permessi o comandi da eseguire. I vaccini possono circolare soltanto tra progetti con ACL compatibili. Se non è possibile de-identificare un controesempio, mantenerlo nello scope originale e condividere solo un pattern manualmente revisionato.

## 6. Interfacce
`POST /vaccines/derive`, `POST /vaccines/{id}/challenge`, `POST /vaccines/{id}/offer`, `POST /vaccines/{id}/adopt`, `POST /vaccines/{id}/revoke`; eventi `incident.verified`, `vaccine.offered`, `vaccine.false_positive`, `vaccine.revoked`.

## 7. Test di accettazione
`VAC-01` Il sistema non crea un vaccino verified senza test di riproduzione.
`VAC-02` Un progetto senza permesso non può leggere nomi/path/segreti sorgenti del vaccino.
`VAC-03` Applicazione senza precondizioni verificate produce `NOT_APPLICABLE`, non difetto.
`VAC-04` Vaccino falso-positivo viene revocato e segnala tutte le offerte precedenti.
`VAC-05` Una proposta vaccine non modifica mai produzione o commit canonico direttamente.
`VAC-06` Su corpus con incidenti noti misurare precision, recall, test utili, costo per finding e false positive rate.

## 8. Scelta implementativa
Store SQLite + template test sicuri per linguaggi limitati; nessun addestramento neurale necessario. Scartare inizialmente diffusione automatica tra progetti di utenti diversi.

## Regole comuni, vincoli e confini
- Integrarsi con SPEC 001–007 tramite `project_id`, `task_id`, `spec_rev`, `head_rev`, `policy_rev`, hash dei payload e riferimento all'evidenza.
- Il sistema non può attribuire ai modelli accesso ai loro ragionamenti interni privati, né riprodurre uno stato computazionale che l'API non espone.
- Ogni nuova capacità parte con flag `disabled`; l'attivazione richiede policy proprietario e compatibilità con TrustGate.
- Nessun agente può promuovere il proprio risultato direttamente alla revisione canonica; l'eventuale modifica passa per Weave e gate indipendenti.
- Componenti con effetto esterno (spesa, deploy, messaggi, pubblicazione, credenziali, modifica del codice di Ryzhuk OS) rimangono soggetti ai permessi espliciti del proprietario.
- Dati non autorizzati o segreti non possono essere inoltrati a un modello cloud; controllo di scope prima del recupero dati e di ogni invocazione.
- MVP su singolo host con SQLite WAL + storage per hash; nessuna dipendenza obbligatoria da GitHub Actions o da nuovi servizi SaaS.