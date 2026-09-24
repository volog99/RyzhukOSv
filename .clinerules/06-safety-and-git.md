# Sicurezza, filesystem e Git

1. Esegui `git status` prima delle modifiche e preserva lavoro non tuo.
2. Non usare comandi distruttivi, reset forzati o cancellazioni ampie.
3. Non fare push, merge, deploy, pubblicazione, acquisti o comunicazioni esterne senza autorizzazione esplicita.
4. Non inserire segreti in codice, log, prompt, fixture, commit o Memory Bank.
5. Usa Secret Store o variabili già previste dal progetto; non estrarre credenziali per riutilizzarle altrove.
6. Per modifiche materiali crea checkpoint o commit atomici quando autorizzato.
7. Ogni commit deve corrispondere a un task verificato e avere un messaggio descrittivo.
8. Controlla `git diff --check`, file accidentali, binari, dipendenze e configurazioni generate prima del commit.
9. Chiedi autorizzazione per ampliare permessi, accedere a percorsi fuori scope o compiere azioni irreversibili.
