# Regole di esecuzione, qualità e consumo token

## 1. Unità di lavoro

- Un task alla volta.
- Un obiettivo verificabile per task.
- Patch piccole e coerenti.
- Nessuna riscrittura ampia se l'architettura esistente può essere estesa.
- Ogni task deve lasciare il progetto avviabile e testabile.

## 2. Uso efficiente del contesto

- Cercare prima con indice, nomi simbolici e ricerca testuale.
- Leggere solo i file necessari e porzioni pertinenti.
- Non reinviare specifiche complete già presenti nel repository.
- Non ristampare file interi dopo una modifica: mostrare diff e riepilogo.
- Riutilizzare il ledger per stato, decisioni e comandi verificati.
- Riassumere gli output molto lunghi conservando comando, exit code ed errori rilevanti.
- Evitare analisi ripetute se nulla è cambiato.

## 3. TDD e verifica

Per ogni comportamento nuovo o corretto:

1. aggiungere un test che fallisce per la ragione prevista;
2. eseguire il test e registrare il fallimento;
3. implementare il minimo necessario;
4. eseguire il test mirato;
5. eseguire la suite pertinente;
6. eseguire lint, typecheck e build previsti dallo stack;
7. verificare il flusso frontend se esiste interazione utente.

Non modificare i test per nascondere un errore dell'implementazione.

## 4. Frontend obbligatorio

Ogni nuova capacità deve avere almeno uno tra:

- controllo visuale;
- form;
- menu;
- stato consultabile;
- comando vocale documentato.

Una funzione backend non è completa finché l'utente non può utilizzarla e comprenderne lo stato.

## 5. Sicurezza operativa

- Non inserire chiavi API nel codice.
- Non stampare segreti.
- Non eseguire cancellazioni distruttive.
- Non fare push, merge, deploy o acquisti senza permesso esplicito.
- Conservare modifiche preesistenti dell'utente.
- Usare sandbox, dry-run e checkpoint quando disponibili.
- Validare rigorosamente output strutturati e tool call.

## 6. Gestione errori

- Massimo due tentativi di correzione basati su evidenze per lo stesso errore.
- Dopo il secondo fallimento, diagnosticare la causa e registrare il blocco.
- Non ripetere automaticamente lo stesso comando invariato.
- Un task fallito blocca soltanto i task dipendenti.
- Non dichiarare successo con test saltati o non eseguiti.

## 7. Modelli e provider

- Usare interfacce comuni per DeepSeek, OpenRouter e provider futuri.
- Registrare modello, provider, latenza, token, costo stimato e risultato quando disponibili.
- Mantenere fallback ordinati e configurabili.
- Non assumere che tutti i modelli supportino strumenti o JSON strutturato.
- Filtrare i modelli per capacità necessarie prima dell'invio.

## 8. Memoria

- Controllare ACL prima del recupero e prima della scrittura.
- Salvare provenienza, ambito, affidabilità e versione.
- Non inviare al provider memoria non pertinente.
- Non salvare audio grezzo per default.
- Rendere disponibili modifica, esportazione e cancellazione dal frontend.

## 9. Fine task

Un task è completo soltanto se:

- requisiti coperti;
- test pertinenti verdi;
- nessuna regressione nota introdotta;
- frontend aggiornato quando necessario;
- documentazione aggiornata;
- ledger aggiornato;
- diff revisionato;
- rollback o checkpoint disponibile per modifiche materiali.
