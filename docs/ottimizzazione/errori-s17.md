# Errori della tappa S17

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Il piano dava per scontato che ccusage fosse un contatore utile a Codex, Gemini e Copilot in modo chiave API: la 20.1.2 li copre, ma legge i registri a corsa finita e, di base, manda un ping di telemetria al giorno | Medio | S17 (ricerca) | Prima di dichiarare un programma esterno «contatore» o «senza rete» lo si prova a costo zero (`--version`, `--help`, un rapporto vuoto con `HOME` finta) e lo si annota; il ponte ccusage passa sempre `--offline` e `CCUSAGE_TELEMETRY_DISABLED=1` (test `test_telemetry_is_off_and_no_secret_reaches_the_program`) |
| 2 | In un contenitore nuovo i test non partono (`httpx` mancante): l'ambiente del progetto non era installato | Banale | S17 (avvio) | All'avvio in un contenitore nuovo: `pip install -e ".[dev]"` prima del primo test |
