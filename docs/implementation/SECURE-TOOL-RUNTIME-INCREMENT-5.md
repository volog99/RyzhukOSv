# Incremento 5 — Secure Tool Runtime

Completato il nucleo mancante sopra i componenti già presenti.

- **Registry/manifest:** `SecureToolRuntime` registra manifest tipizzati.
- **Quarantine:** ogni tool nasce quarantined; approvazione solo con provenance.
- **Capability lease:** lease temporanei, agent-scoped e limitati alle capability dichiarate.
- **Worktree:** verifica dei permessi read/write contro il worktree esistente.
- **Sandbox:** un tool non trusted richiede Docker strict; se Docker non è disponibile viene rifiutato, senza degrado silenzioso.
- **Provenance:** checksum e riferimenti di provenienza integrati con `provenance.py`.
- **Fail closed:** tool sconosciuto, non approvato, lease scaduto o capability non dichiarata vengono rifiutati.

Non è stato creato un secondo database, sistema di policy o sistema di sandbox: il runtime coordina i componenti già esistenti.

**Costi:** €0 infrastruttura una tantum / €0 mese infrastruttura. Eventuale Docker è runtime locale; costi cloud, se usati in futuro, separati.
