# Nuova plancia (grafica completa) — richiesta e scelte del capo (09/12/2026)

Richiesta (parole del capo): «voglio che progetto una grafica, layout, disposizione delle scritte, i spazi, animazioni,
testi, TUTTOOOOOO!!! Devi creare una plancia di controllo perfetta, spettacolare, semplice e intuitiva ma piena di
funzioni e che lascia senza fiato.»

Scelte (AskUserQuestion):
1. Stile: sala controllo scura (fondo ~#0B0F14, un accento ciano, pannelli in vetro, luci sugli agenti attivi).
2. Prima della spec: prototipo cliccabile (pagina vera, dati finti, animazioni) da provare e correggere.
3. Tempi: disegno ora; scheletro nuovo costruito in un blocco dedicato PRIMA di T10, così S15b e S22 lavorano sulla
   plancia nuova (oggi `web/index.html`, 12.507 righe in un file).
4. Tecnica: framework moderno (Svelte/React) — dipendenze nuove e build approvate dal capo con questa scelta.
   Costo detto da Carlo: dipendenze, fase di build, più manutenzione.

## Precisazioni del capo dopo il prototipo v2 (09/12/2026)
Parole del capo: «nel editor in live ci deve essere anche l'anteprima in tempo reale. Voglio più ordine e organizzazione,
deve essere tutto chiaro e non complesso nella comprensione e facile nel uso. Se serve guarda i migliori software come
sono strutturati e prendi spunto.»
- Editor live = codice + anteprima in tempo reale del risultato (app web in riquadro, per il resto output di avvio e test)
  + differenze da approvare. Assunto di Carlo: anteprima affiancata al codice come Bolt/Lovable/Replit, dimmi se no.
- Priorità nuova: ordine e comprensione immediata prima dell'effetto «wow». Struttura presa dai migliori prodotti (ricerca).

## Decisione di Carlo (09/12/2026, «dimmi se no»)
- Le regole d'ordine restano 11: la regola 11 (ogni azione si annulla in un clic, i piani si approvano prima) si aggiunge e la 7 resta.
- Editor live con lo schema di OpenHands e Devin: chat con i passi a sinistra, schede Codice | Anteprima | Terminale | Modifiche | Piano a destra.
- Per la versione vera si parte da OpenHands (MIT), che usa React 19, Tailwind 4, Monaco e xterm. Al posto di HeroUI, zustand e react-query si cerca un rimpiazzo, oppure si chiede l'ok del capo.
- `@codemirror/merge` 6.13.0 (MIT) è mantenuto e va nell'elenco delle dipendenze da far approvare al capo.

## Scostamento nel prototipo v6 (09/12/2026, da confermare)
- Le schede dell'Editor sono su un solo livello: «Lavoro · Modifiche · Piano». Il selettore «Codice | Diviso | Anteprima» e il Terminale stanno dentro «Lavoro», nella stessa barra. Lo schema scritto sopra ha invece cinque schede alla pari. Motivo: la critica 5 aveva trovato due file di schede, che confondono. Se il capo vuole le cinque schede, si torna allo schema originale.
