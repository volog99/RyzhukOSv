# Scenario integrato — una nuova funzionalità EasyBook sviluppata da agenti Ryzhuk OS

**Obiettivo:** implementare prenotazioni idempotenti con notifica finale, senza doppie prenotazioni e senza cambi non autorizzati in produzione.

1. Il proprietario inserisce: «Le prenotazioni doppie non devono duplicarsi; voglio Claude per SPEC e Codex per codice, il resto automatico». Director 004 registra selezione manuale e default auto.
2. **SpecDNA 010** genera `BOOK-12` con proprietà e oracolo indipendente; owner approva SPEC.
3. **ThoughtBridge 008** confeziona il contratto in CIR con evidenze e vista coerente per Claude/Codex. Nessun modello vede segreti.
4. Claude e Codex propongono due architetture. **DisputeLab 014** converte il disaccordo su lock intra-process vs DB unique constraint in test con 2 processi.
5. **TrialMarket 013** limita la spesa ai due esperimenti utili, senza avviare 5 agenti superflui.
6. **FutureFork 009** esegue le alternative a parità di input, rete disattivata e database effimero. Non invia email reali.
7. **Verification Compiler 016** costruisce test concorrenti, restart, DST e regressioni da `BOOK-12`; runner indipendente conserva receipt.
8. **Weave 003–005** integra l'alternativa con evidenza e head corretta; TrustGate 006 applica i gate. Se la head è cambiata, nuova verifica.
9. Un test trova un vecchio doppio invio di evento. **FailureVaccine 012** propone un test di idempotenza per il dispatcher notifiche anche in Ryzhuk OS, senza copiare dati clienti.
10. Dopo molte task simili, **SkillFoundry 011** propone tool interno `generate_idempotency_suite` con prove e quota. Owner abilita dopo test in sandbox.
11. In futuro **CleanRoom Studio 015** può studiare una coda OSS *autorizzata* e descrivere comportamenti utili per una implementazione indipendente, registrando licenze, senza una dipendenza di runtime dal progetto osservato.

**Punti di blocco obbligatori:** SPEC approvata, spesa entro budget, autorizzazione codice auto-generato, assenza credenziali su cloud non autorizzato, nessun side effect su real system, test invalidati dalla head modificata, licensing gate.

**Prove misurabili:** hash SPEC e code head; input/output test; idempotenza eventi; cost ledger; risultato controfattuale con warning; prompt delta senza privacy leak; decision history owner.