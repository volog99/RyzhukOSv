# Ryzhuk OS

Ryzhuk OS è una plancia locale per dare un incarico a una squadra di assistenti AI. Puoi creare agenti, farli discutere in una stanza, assegnare lavori e seguire messaggi, file e costi. Per ottenere risposte da un modello occorre collegarne uno.

**Da dove riprendere.** Il coordinamento degli incarichi e la modifica controllata dei file sono già provati in locale. Il prossimo traguardo è far partire una piccola missione dalla plancia, interromperla e ritrovare il risultato corretto dopo il riavvio. [Stato delle funzioni e piano di ripresa](docs/STATO-SVILUPPO.md)

## Primo avvio

Dalla cartella del progetto, preferibilmente con Python 3.12:

```sh
python -m pip install -e .
python -m ryzhuk_os.server
```

Apri `http://localhost:8801`. Su Windows, dopo l’installazione, puoi usare `Avvia.cmd`: apre la plancia solo dopo che il server ha preso la porta. Se l’avvio fallisce, la finestra resta aperta per leggere l’errore. La plancia salva conversazioni e impostazioni nella cartella locale `data/`. Il codice di accesso per i programmi che comunicano con la plancia è in `data/token.txt`.

## Dove trovare le cose

| Cerco | Dove andare |
|---|---|
| Come collegare il primo agente | [Primi passi](docs/ONBOARDING.md) |
| Come usare stanze, missioni, modelli e file | [Manuale delle funzioni](docs/MANUALE.md) |
| Cosa funziona, cosa manca e cosa provare | [Resoconto di sviluppo](docs/STATO-SVILUPPO.md) |
| Un documento, un progetto futuro o una prova passata | [Indice della documentazione](docs/README.md) |
| Come contribuire e controllare una modifica | [Guida allo sviluppo](CONTRIBUTING.md) |
| Il programma, la plancia e le verifiche | [Programma](ryzhuk_os/), [interfaccia](ryzhuk_os/web/), [test](tests/), [comandi di verifica](scripts/) |
| Grafica, loghi e proposte originali | [Materiali del marchio](brand/) |
