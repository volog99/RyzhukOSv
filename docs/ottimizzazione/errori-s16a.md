# Errori della tappa S16a

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Il freno del recinto era un aggancio globale di modulo: con più `Hub` nello stesso processo l'ultimo installato frenava le corse degli altri (rosso in CI su `test_end_to_end_a_terminal_agent_answers_through_the_api`) | Medio | S16a | Lo stato legato a un'istanza si passa per contesto di thread (`enclosure.braking`), mai con un aggancio di modulo condiviso. Controllo: `tests/test_external_agent_env.py::test_il_lavoro_dell_hub_legge_il_suo_freno` |
| 2 | Il giro locale su Windows non copriva il comportamento della CI Linux: `os.path.isabs` su percorsi `C:\...`, `/bin/sh` che aggiunge `PWD` all'ambiente, `shutil.rmtree` che chiama `os.scandir` con un descrittore intero; tre rossi solo in CI | Medio | S16a | Il codice che simula un altro sistema usa `ntpath`/`posixpath` secondo il modo scelto, mai `os.path`; i falsi di `os.scandir` accettano un descrittore intero; i test sull'ambiente di un processo vero ammettono le variabili della shell |
| 3 | Il riconoscimento delle CLI apriva in parole ogni argomento con simboli di shell: `git commit -m "fix (codex)"` risultava una CLI esterna; e dopo un lanciatore il valore di un'opzione (`sudo -u u claude`) nascondeva la CLI | Banale | S16a | Si apre in parole solo il testo eseguito da una shell (`-c`, `/c`, `-Command`); dopo un'opzione di un lanciatore la parola seguente resta in posizione di comando; casi in `test_riconosce_le_cli_esterne` |
