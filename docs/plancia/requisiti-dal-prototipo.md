# Requisiti dal prototipo v7 della plancia

Il capo ha approvato il prototipo v7 il 10/12/2026 (`prototipo-v7.html`, dati finti), schede dell'Editor comprese
(Lavoro · Modifiche · Piano). Voto del critico: 8/10. Scelte del capo in `decisioni-capo.md`. Questo file elenca ciò
che la plancia vera (React, tappa S14b) deve rispettare. Il prototipo è solo un riferimento: l'autorità resta `gate.py`.

## 1. Regola delle approvazioni
- Un solo punto di decisione (`decide` nel prototipo) per ogni strada di approvazione.
- Controlli, in quest'ordine: **build rotta**, poi **tetto di spesa**, poi **rischio alto**. Il primo che scatta blocca
  e dice il motivo in italiano; niente parte.
- Il rischio alto si conferma **solo dal dettaglio della proposta**, con un dialogo di conferma. Mai da palette, tasto Y
  o «Approva tutte». Il dialogo dice che parte subito e non si annulla.
- Il tetto per turno chiede l'ok del capo sul singolo turno caro; il tetto mensile ferma la spesa.
- Tabella strade × controlli (esito atteso: bloccata, tranne la conferma dal dettaglio):

| Strada | Build rotta | Tetto superato | Rischio alto |
|---|---|---|---|
| Palette | bloccata | bloccata | bloccata (porta alla scheda) |
| Tasto Y | bloccata | bloccata | bloccata |
| «Approva tutte» | bloccata | bloccata | bloccata |
| Modulo «Modifica» | bloccata | bloccata | solo con conferma |
| Pulsante nel dettaglio | bloccata | bloccata | solo con conferma |

- Diventa test di contratto contro `gate.py` (le 5 strade × 3 casi, più un controllo positivo che approva davvero).
  Riferimento: `verifica_strade.py` del prototipo («15/15 bloccate»).

## 2. Difetti noti della v7 (ognuno è un requisito)
Fonte: critica 7 (1 MED, 3 LOW) più una sovrapposizione grafica.
1. **MED, Annulla dopo «Approva con le modifiche»:** l'Annulla deve ripristinare testo e hash originali della
   richiesta (e il registro deve restare coerente), non lasciare il testo dell'utente come se fosse dell'agente.
2. **LOW, soglia per turno negativa:** il campo accetta valori sotto zero e fa chiedere l'ok anche ai turni gratuiti.
   Requisito: validare `>= 0` con errore in linea; i turni a costo zero non chiedono mai l'ok.
3. **LOW, «Turno oltre soglia» a rischio basso:** viene approvato in blocco con le altre richieste. Requisito:
   escludere le richieste di spesa dall'approvazione di massa e dalla palette, oppure mostrare il totale in euro.
4. **LOW, tasto Y su un push a rischio alto già a fuoco:** il messaggio rimanda alla scheda dove l'utente già si
   trova. Requisito: Y su rischio alto apre lo stesso dialogo di conferma del pulsante.
5. **Grafica, Oggi a 400 px:** «Rischio basso» si sovrappone ad altri elementi. Requisito: nessuna sovrapposizione a
   400 px, verificata con uno screenshot di prova.
6. **Preesistente:** l'Annulla di un'approvazione di spesa non storna il costo e la riapprovazione lo addebita due
   volte. Requisito: l'Annulla storna la spesa, oppure le approvazioni di spesa non si annullano.
