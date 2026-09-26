# Project Intelligence Fabric — mappa di integrazione

| Responsabilità | Componente esistente | Estensione Pacchetto 7 |
|---|---|---|
| Autorizzazioni | `agenthub/capability_registry.py`, Gate dell'`Hub` | capability Project Intelligence, senza broker duplicato |
| Audit/eventi | `Store.ledger`, `agenthub/events.py` | eventi PI redatti e collegati a evidenze |
| Evidenze | `agenthub/artifact_store.py` | riferimenti PI content-addressed |
| Privacy | `agenthub/guardrails.py`, `agenthub/files.py` | scanner fail-closed ed esclusioni prima della lettura |
| Grafo | `agenthub/knowledge_graph.py` | catalogo per repository separato dal grafo di sistema |
| Frontend | `agenthub/surfaces.py`, `agenthub/web/index.html` | Project Brain come superficie additiva |

Il dominio è in `agenthub/project_intelligence/`. Le integrazioni cloud, LSP,
SCIP, vettori e runtime restano capability opzionali: una loro assenza viene
esposta come `unavailable` e non produce claim verificati.
