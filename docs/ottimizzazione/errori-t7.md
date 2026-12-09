# Errori del turno T7 (bozza per tappa)

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 58 | Primo disegno della fusione: i simboli toccati dedotti dalla posizione dei blocchi di righe. Un decoratore inserito sopra `class C:` cadeva fuori dal simbolo e la modifica sembrava «senza simbolo», quindi fondibile | Medio | S09 | I simboli toccati si ricavano confrontando il testo proprio di ogni simbolo (decoratori inclusi, figli esclusi) tra base e proposta, mai dalla posizione. Test `test_classe_intera_contro_suo_metodo_e_overlap` |
| 59 | `tree_sitter_language_pack.get_parser` scarica la grammatica dalla rete alla prima richiesta: una fusione avrebbe avuto rete nascosta e nei test CI (senza rete) sarebbe fallita | Medio | S09 | Una libreria con fetch implicito si usa solo con la variante «cache only» (`get_language_cache_only`); grammatica assente = file senza parser = seriale. Test `test_javascript_senza_grammatica_in_cache_va_in_serie` |
