# Efficienza Token — regole sempre attive

Obiettivo: **zero spreco di token, senza mai abbassare la qualità**. La qualità non è negoziabile: task completi, corretti, verificati. L'efficienza si ottiene eliminando il superfluo, non il necessario.

## Contesto e lettura dei file
- Raccogli **tutto** il contesto necessario in **una sola tornata** di tool call parallele (non una per volta).
- Leggi i file con **range di righe** (`start_line`/`end_line`) quando serve solo una porzione, non l'intero file se è grande.
- Prima di leggere file interi, usa `search_codebase` con **pattern specifici** per individuare i punti esatti.
- **Non rileggere** file o porzioni già presenti nel contesto della conversazione.
- Usa pattern di ricerca **stretti e univoci**, mai parole generiche.

## Ricerca
- Impara durante le tue sessioni a sprecare meno token senza abbassare la qualità e segnati qui dentro le regole nuove.
- Pattern mirati; se i risultati superano il limite, **restringi** il pattern (non allargarlo).
- Non cercare dentro `node_modules`, `.git`, `dist`, `build`, `.next`, `.render` (salvo esplicita necessità).

## Comandi shell
- Comandi **mirati e filtrati** (`-Filter`, `Select-Object`, `grep`); evita `-Recurse` su tutto il repo se non indispensabile.
- Filtra subito l'output che serve invece di scaricare output enormi.

## Pianificazione
- Mostra un **piano breve e concreto** prima di agire (poche righe), non un saggio.
- Identifica in anticipo letture/ricerche/comandi **indipendenti** e raggruppali nella stessa risposta.

## Modifiche (editor)
- Usa `old_text` **brevi e univoci**; modifica solo le porzioni necessarie, non riscrivere interi file.
- Dividi le modifiche grandi in **più edit piccoli** (chunk).
- Crea/modifica **più file indipendenti nella stessa risposta**.

## Risposte
- **Conciso e diretto**: niente riempitivi, niente ripetizioni, niente riassunti ridondanti del codice già mostrato.
- Rispondi **nella lingua dell'utente**.
- Spiega **solo** ciò che aggiunge valore; non ripetere il piano a ogni passo.
- Non annunciare "ora uso un tool": **usalo e basta**.

## Qualità (mai sacrificata)
- Completa **sempre** il task: niente placeholder, TODO, omissioni o codice finto.
- Rispetta le convenzioni esistenti del codebase (vedi `01-progetto.md`).
- Alla fine **verifica sempre**: rileggi le parti modificate e, quando possibile, esegui test/typecheck/lint/build.
- Se manca un'informazione decisiva, fai **UNA sola domanda mirata** invece di fare assunzioni o tentativi multipli.

## Mai
- Mai più chiamate quando una sola basta.
- Mai esplorare dipendenze o artefatti di build senza necessità.
- Mai sacrificare correttezza/completezza per risparmiare token: taglia il superfluo, non la sostanza.
