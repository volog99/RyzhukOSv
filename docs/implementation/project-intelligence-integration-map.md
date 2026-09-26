# Project Intelligence Fabric — mappa di integrazione

| Responsabilità | Componente esistente | Estensione Pacchetto 7 |
|---|---|---|
| Autorizzazioni | `ryzhuk_os/capability_registry.py`, Gate dell'`Hub` | capability Project Intelligence, senza broker duplicato |
| Audit/eventi | `Store.ledger`, `ryzhuk_os/events.py` | eventi PI redatti e collegati a evidenze |
| Evidenze | `ryzhuk_os/artifact_store.py` | riferimenti PI content-addressed |
| Privacy | `ryzhuk_os/guardrails.py`, `ryzhuk_os/files.py` | scanner fail-closed ed esclusioni prima della lettura |
| Grafo | `ryzhuk_os/knowledge_graph.py` | catalogo per repository separato dal grafo di sistema |
| Frontend | `ryzhuk_os/surfaces.py`, `ryzhuk_os/web/index.html` | Project Brain come superficie additiva |

Il dominio è in `ryzhuk_os/project_intelligence/`. Le integrazioni cloud, LSP,
SCIP, vettori e runtime restano capability opzionali: una loro assenza viene
esposta come `unavailable` e non produce claim verificati.
