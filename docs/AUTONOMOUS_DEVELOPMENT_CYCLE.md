# Ciclo di sviluppo autonomo

> **Superato (potatura del 09/12/2026):** il modulo descritto qui è stato cancellato; il documento resta come storia.

## Implementazione conservata dopo l’integrazione del backup

Il percorso attuale è `AutonomousWorkCycle` in `ryzhuk_os/autonomous_cycle.py`, con `CyclePolicy`, `CycleEvent` e `ReviewOutcome`. Coordina `ExecutionEngine` e il motore degli ordini esistente. Una revisione rifiutata può generare un ordine di correzione dipendente dal risultato completato; un revisore assente blocca l’accettazione quando la policy lo richiede.

La variante storica `AutonomousDevelopmentLoop` del ramo `feat/autonomous-development-cycle` non viene riattivata: sostituirebbe un’interfaccia attuale già usata e coperta dai test. La versione originale resta nella cronologia di main.

## Tentativi successivi e dipendenze

`ExecutionEngine` riavvia lo stesso ordine per gli errori transitori entro `ExecutionPolicy.max_retries`, con controlli per evitare di ripetere errori identici.

`DynamicWorkflow` può invece creare un nuovo ordine di retry: ha il lavoro fallito come padre, ma non come dipendenza. Una dipendenza fallita impedirebbe al nuovo ordine di partire. Questa correzione proviene dal ramo storico ed è stata integrata.

## Limiti verificati

I test locali verificano numero massimo di tentativi, revisione e correzione, ordinamento delle dipendenze, checkpoint e limiti del ciclo con esecutori simulati. Non costituiscono una prova di sviluppo autonomo end-to-end con provider o strumenti reali.
