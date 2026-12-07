# Base unificata per 5 motori OSS (fase 1)

**Stato:** contratti Python + test unitari committati. **Nessun motore esterno installato, avviato o realmente integrato.** Nessun test eseguito in questo passaggio. Nessuna GitHub Action avviata volontariamente.

## Architettura

Ryzhuk OS resta proprietario di WorkOrder, Lead Agent, message bus, autorizzazioni, audit, limiti economici e segreti. `external_engines.py` definisce richiesta/risultato standard, registro di adapter e controllo esplicito prima di ogni esecuzione.

| Motore | Compito previsto | Prima integrazione reale |
| --- | --- | --- |
| OpenHands | modifica codice, test, workspace | adapter con sandbox e diff approvabile |
| Microsoft Agent Framework | handoff tra agenti | traduttore eventi WorkOrder ↔ workflow |
| CrewAI | ruoli e squadre | delega subordinata al Lead Agent |
| Agent Zero | browser e terminale interattivi | esecuzione isolata e gate capability |
| LangGraph | checkpoint e workflow persistenti | mapping di stato senza doppio scheduler |

## Reverse engineering lecito e controllato

1. Leggere sorgenti pubblici, test, documentazione e licenze; fissare repository, commit e file precisi.
2. Tracciare API, stato, errori, dipendenze, sicurezza e limiti con esperimenti locali riproducibili.
3. Preferire adapter e reimplementazioni indipendenti di comportamenti documentati; copiare sorgenti soltanto dopo verifica della licenza e degli avvisi.
4. Non aggirare DRM, autenticazione, accessi, servizi a pagamento o restrizioni tecniche. Il carattere privato di Ryzhuk OS non annulla gli obblighi delle licenze.
5. Confrontare implementazione e costi misurati contro le funzioni già presenti: evitare di duplicare orchestratore, terminale, browser o storage.

## Controlli ancora necessari

- Collegare un vero adapter per volta ai contratti esistenti, non introdurre import opzionali nel core.
- L'authorization callback deve delegare ai gate reali di Ryzhuk OS; l'attuale registry è una base tecnica, **non un sistema di sicurezza completo**.
- Il controllo del costo **dopo** l'esecuzione non impedisce una spesa: i futuri adapter devono imporre limiti **prima e durante** l'esecuzione.
- Aggiungere timeout, cancellazione, idempotenza, audit e redazione di segreti, test su Windows/Linux e recovery.
- Eseguire i test in locale o sui server autorizzati: `python -m unittest tests.test_external_engines`; poi quality gate in ambiente Python 3.10–3.13.
- Non usare GitHub Actions: se il repository le avvia automaticamente sulle PR, disabilitare i trigger nella configurazione del repository con un intervento separato e verificato, prima di ulteriori push.

**Nessuna PR deve essere unita senza prove dei test e revisione di sicurezza.**
