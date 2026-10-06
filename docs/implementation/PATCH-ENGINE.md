# Punto 10 - Patch Engine

## Obiettivo
Applicare modifiche AI in modo controllato, invece di permettere agli agenti
di riscrivere arbitrariamente i file.

## Implementato
- validazione dei path;
- write scope per task;
- dry-run;
- conteggio insert/delete;
- applicazione locale di unified diff;
- blocco del path traversal;
- risultato strutturato.

## Flusso
Agent -> patch_proposal -> PatchEngine -> dry-run -> policy -> apply -> event/review

Il motore resta locale e non introduce database o servizio esterno.

## Costi
- Una tantum infrastruttura: EUR 0
- Ricorrente infrastruttura: EUR 0/mese
- AI aggiuntiva: EUR 0
- Servizi esterni: EUR 0
