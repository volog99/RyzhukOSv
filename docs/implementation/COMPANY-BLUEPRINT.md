# Incremento 3 — Company Blueprint

> **Superato (potatura del 09/12/2026):** il modulo descritto qui è stato cancellato; il documento resta come storia.

## Stato

**Completato.**

Il repository ora contiene un blueprint canonico tipizzato in `ryzhuk_os/company_blueprint.py`.

## Struttura

- Direzione;
- Sviluppo Web;
- Design e Grafica;
- Strategia Digitale;
- Copywriting e Contenuti.

Sono definiti **48 Role Template** complessivi, derivati dalla specifica architetturale.

## Regole

Il blueprint:
- non crea agenti permanenti;
- non contiene API key, token o segreti;
- non abilita automaticamente capability pericolose;
- usa le capability già centralizzate in `permissions.py`;
- mantiene una versione del prompt/template del ruolo;
- può essere esportato verso Control Center/API tramite snapshot deterministico;
- valida ruoli e capability prima dell'uso.

La Gestione Progetti resta funzione trasversale della Direzione e non diventa un sesto ufficio.

## Test

Aggiunto `tests/test_company_blueprint.py` per struttura, unicità, capability e assenza di segreti.

## Costi

- Implementazione una tantum: **€0 infrastruttura**.
- Costo mensile aggiuntivo: **€0 infrastruttura**.
- Costi AI: variabili solo quando un ruolo viene effettivamente istanziato/eseguito tramite il router esistente.
