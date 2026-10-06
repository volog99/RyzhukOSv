# Incremento 4 — Model Gateway

**Stato: completato e consolidato.**

Il gateway esistente copre già catalogo tipizzato, provider multipli, alias di capability,
routing, budget, fallback, circuit breaker, lifecycle, trasparenza, modelli gratuiti e
policy ZDR.

## Estensione completata

È stato aggiunto `Gateway.sync_openrouter_catalog()`:
- riceve il payload del catalogo OpenRouter dal layer di connessione/account;
- supporta allowlist esplicita;
- aggiorna dinamicamente i modelli OpenRouter senza modificare il catalogo degli altri provider;
- riconosce automaticamente i modelli a prezzo zero come `:free`;
- assegna capability conservative ai modelli nuovi;
- conserva capability e metadati già noti;
- non effettua chiamate di rete direttamente e non legge/esporta segreti.

Sono stati aggiunti test per sincronizzazione, allowlist e protezione dal passaggio
silenzioso da free a paid.

## Policy già presenti e verificate nel codice

- `FREE_ONLY` / `SPECIFIC_FREE`;
- `openrouter/free` limitato al low-risk quando richiesto;
- nessun fallback a pagamento senza policy/budget;
- ZDR fail-closed;
- preview solo con opt-in;
- modelli deprecated/unknown esclusi;
- provider indisponibili esclusi dal routing;
- circuit breaker rispettato;
- model ID e motivazione della scelta esposti nella scheda di trasparenza.

## Costi

- Implementazione una tantum: **€0 infrastruttura**.
- Costo mensile aggiuntivo: **€0 infrastruttura**.
- Costi AI/provider: variabili secondo il modello scelto.

