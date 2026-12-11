# Contraddizioni tra spec e codice: decide il capo (11/12/2026)

Tutte e cinque le proposte consigliate sono **approvate dal capo l'11/12/2026**. Punti 1 e 2 (mappa): PR #86.
Punti 3, 4 e 5 (chat): applicati alla spec della chat e al piano; le tappe che bloccavano sono sbloccate.

1. **Webhook degli eventi (B7).** Spec mappa §3 e §11 (MC3b): B7 è un nodo.
   Codice: `events.py` non esiste; uscita «TOLTA (G1)» (`2026-12-09-progetti-uscite.md:89`).
   Consigliata: togliere B7 dalla spec (il piano fa già così). Bloccate: MC0, MC3b, MC4 (in catena anche MC1a, MC1b, MC2).
2. **Permesso `mappa_lettura`.** Spec mappa §6: «nessun nuovo permesso» e «capacità nuova `mappa_lettura`, ON».
   Codice: la capacità non c'è, va creata in `permissions.py`.
   Consigliata: tenerla (ON, con `is_admin`) e scrivere «nessun permesso che chieda ok». Bloccate: MC5, MC6a, MC6b.
3. **Terminali.** Spec chat §2 e §5: `TerminalSessionManager` terrebbe i terminali degli agenti.
   Codice: lì ci sono quelli del capo (`server.py:309`); quelli degli agenti nascono in `hub.py:1018`.
   Consigliata: sola lettura su entrambi, con un metodo pubblico piccolo sull'Hub. Bloccate: QC3, QC4b, QC5, QC6.
4. **Strumenti con Anthropic.** Spec chat §6: elenco di strumenti, senza dire come il modello li chiama.
   Codice: `anthropic` non è in `TOOLS_CAPABLE_PROVIDERS` (`providers.py:1178`).
   Consigliata: blocco di testo letto da `tools.parse_calls` per tutti i provider. Bloccate: QC4b, QC5, QC6.
5. **«Salva nel quaderno».** Spec chat §8 e criterio 19: scrive in `docs/idee/quaderno.md`.
   Codice: file tracciato da git, ogni salvataggio sporca il checkout principale.
   Consigliata: scrivere sotto `data/` e portare nel quaderno con una PR. Bloccate: QC6.
