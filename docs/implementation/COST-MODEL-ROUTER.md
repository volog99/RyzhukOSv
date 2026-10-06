# Punto 6 — Cost / Model Router

## Obiettivo

Collegare il lavoro multi-agente al catalogo modelli già esistente senza creare
un secondo catalogo, un secondo pricing system o un secondo budget engine.

Flusso:

User/Director
→ Work Order
→ CostModelRouter
→ Model Routing + Model Gateway
→ Cost Governor + Pricing
→ modello consentito
→ Agent

Se il Governor produce `ask` o `deny`, il router non forza una spesa.
Può pubblicare un `cost_warning` nell'Agent Message Bus.

## Responsabilità

- scegliere il candidato usando `model_routing.route()`;
- verificare il costo tramite `cost_governor.estimate()`;
- usare i fallback già presenti nel catalogo, senza inventare modelli;
- impedire escalation a pagamento senza autorizzazione;
- mantenere project/task/agent nel contesto della decisione;
- rendere la decisione auditabile tramite `ModelRouteDecision`;
- notificare l'agente quando serve attenzione sul costo.

## Cosa non fa

Non contiene prezzi, chiavi API, cataloghi duplicati o chiamate ai provider.
Non decide autonomamente di spendere oltre il budget.

## Regola operativa

1. seleziona il candidato;
2. stima prima dell'esecuzione;
3. se consentito, restituisce modello e costo stimato;
4. se serve approvazione, restituisce `ask` e invia `cost_warning`;
5. se rifiutato, prova solo candidati già compatibili; se nessuno è ammesso,
   restituisce `deny`.

## Stato

Punto 6 completato a livello di coordinamento del routing. L'integrazione con
la UI e con l'esecuzione effettiva dei provider resta nei punti successivi.

## Costi

- Una tantum infrastruttura: €0.
- Ricorrente infrastruttura: €0.
- Costo AI aggiuntivo: €0 nel componente; il router mira a ridurre spese
  evitando escalation e scegliendo fallback consentiti.
