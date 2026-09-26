# Regole di esecuzione — Pacchetto 6

- Un task e un gate alla volta; TDD obbligatorio.
- Riutilizzare servizi esistenti; nessun secondo motore di policy, audit, segreti o approvazioni.
- Capability minime, tipizzate, revocabili e con scadenza.
- Input umano prevale sempre sull'automazione.
- UAC, secure desktop, MFA e CAPTCHA richiedono intervento umano.
- Segreti restano nel broker; mai nei prompt, log o transcript.
- Ogni tuning ha baseline, misura successiva e rollback.
- Ogni risorsa fatturabile ha budget, scadenza e watchdog remoto.
- `stop`, `suspend`, `terminate` e `billing confirmed` restano distinti.
- Funzione backend stabile significa anche controllo frontend, stati di errore e audit.
- Non falsificare test, provider, benchmark, costi o completamento.
- Due tentativi diagnostici basati su evidenze; poi registrare il blocco con causa precisa.
