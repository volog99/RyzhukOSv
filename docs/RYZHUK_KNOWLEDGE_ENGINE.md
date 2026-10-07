# Ryzhuk Knowledge Engine

The Knowledge Engine owns ingestion, provenance, extraction and local graph persistence. It replaces the graph/memory boundary that would otherwise be delegated to Zep Cloud.

## Pipeline

Document -> parser -> normalized text -> extraction model -> validated entities/relations/facts -> LocalKnowledgeMemory.

The extraction interface is model-agnostic. The baseline implementation is deterministic and performs no network calls. A future LLM extractor must return the same structured contract and remain subject to Ryzhuk permissions, token/cost policy and provenance rules.

## Security

Source bodies stay local. The simulation exporter defaults to derived-only data. The Knowledge Engine never calls Zep and never grants agents new tools.
