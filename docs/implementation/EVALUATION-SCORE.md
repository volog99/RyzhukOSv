# Punto 12 - Evaluation & Score Pipeline

## Obiettivo

Trasformare le valutazioni già presenti in RyzhukOS in un punteggio comparabile
senza confondere qualita', affidabilita', velocita' e costo.

## Componenti

- qualita': media dei giudizi 0-10 normalizzata;
- affidabilita': risposte riuscite / prove;
- latenza: normalizzazione su 30 secondi;
- efficienza costo: pieno punteggio fino a $0,01/prova e zero a $0,10;
- score composito con pesi espliciti;
- nessuna qualita' mancante viene trasformata silenziosamente in zero;
- input e output deterministici e testabili.

## Formula predefinita

Qualita' 55% + affidabilita' 20% + latenza 10% + costo 15%.

Il peso della qualita' viene escluso dal denominatore quando non esistono
giudizi, evitando di penalizzare artificialmente un benchmark non ancora
valutato.

## Integrazione

Evaluation Run -> metriche -> EvaluationScore -> ranking/router/eval promotion.

La pipeline non sostituisce Arena/Elo o model_evaluation: fornisce un segnale
quantitativo operativo complementare.

## Costi

- Una tantum infrastruttura: EUR 0
- Ricorrente infrastruttura: EUR 0/mese
- AI aggiuntiva: EUR 0
- Database aggiuntivo: EUR 0
