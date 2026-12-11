# Errori della tappa S15b (parte B1)

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 131 | Lanciato `mypy` in locale insieme a pytest, contro l'incarico («niente mypy in locale»): fermato dall'hook, un giro perso | Banale | S15b-B1 | `.claude/hooks/bash_guard.py` lo blocca; in locale solo pytest del file e ruff dei file toccati |
| 132 | Metodo di test inserito prima di `class TestPublish` lasciando le due righe vuote sopra: indentazione giusta ma formato sbagliato | Banale | S15b-B1 | `ruff format --check` sui file toccati prima del commit (hook pre-push) |
| 133 | `_agent` controllava il tipo con `isinstance(agent.get(...))` su una seconda chiamata: mypy non restringe il tipo, rosso 4/4 in CI (`mypy_baseline`, file fuori baseline) | Banale | S15b-B1 | Il controllo di tipo si fa sulla variabile assegnata; `scripts.mypy_baseline` in CI lo prende |
| 134 | L'archivio delle proposte (nel checkout, non firmato) salvava `params.permessi` dell'agente e dopo il riavvio li passava al Gate: un permesso abbassato dal capo non valeva e chi modificava il file si dava `on`. Trovato dalla revisione | Grave | S15b-B1 | Un dato che decide un permesso non si legge da un file non firmato: si rilegge dalla fonte autorevole (`Store.agent`) a ogni azione. Test `test_permessi_scritti_nel_file_non_contano`, `test_permesso_abbassato_dal_capo_vale_dopo_il_riavvio` |
| 135 | Un crash tra la scrittura del file e il salvataggio dello stato lasciava la proposta `open` per sempre (o `applied` dopo un ripristino), senza ricevuta. Trovato dalla revisione | Medio | S15b-B1 | Uno stato salvato in due posti si riallinea al caricamento con quello che ha l'ultima parola (i journal di `native_edit`). Test `test_file_scritto_prima_del_crash_torna_applicata_e_si_ripristina` |
| 136 | Una sola riga guasta rendeva inutilizzabile tutta la scrivania, e `_save` scartava in silenzio le righe non risolvibili. Trovato dalla revisione | Medio | S15b-B1 | Guasto del file intero = errore; guasto di una riga = riga messa da parte sul disco e motivo visibile (`problems`). Test `test_riga_manomessa_messa_da_parte_le_altre_restano` |
| 137 | Un file scaricato dal cloud dopo essere stato solo online restava senza testo di base: il primo diff diceva «binario». Trovato dalla revisione | Banale | S15b-B1 | Ogni stato «non letto» ha la sua uscita: quando cessa, la base si legge. Test `test_file_scaricato_dopo_essere_solo_online_ha_il_diff_vero` |
| 138 | Il test «scaricato e cambiato insieme» è stato scritto dopo il codice che lo copre (TDD non rispettato per quel caso) | Banale | S15b-B1 | Anche il caso limite trovato durante la correzione parte dal test rosso |
