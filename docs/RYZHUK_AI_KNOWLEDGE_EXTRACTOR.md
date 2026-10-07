# Ryzhuk-native AI Knowledge Extractor

The `ModelKnowledgeExtractor` is the first model-backed stage of the local knowledge pipeline.

## Flow

Document -> bounded source slice -> Model Gateway routing -> structured JSON -> schema validation -> entity/relation validation -> LocalKnowledgeMemory.

## Privacy boundary

- The extractor sends only the selected source content and its source reference.
- It does not attach the shared conversation or unrelated Context Broker data.
- It authorizes no tools.
- Source content remains in the local ingestion/memory boundary.
- Derived graph data is rejected if a relation references an entity that was not declared by the model.

## Routing

The extractor uses the existing `Gateway` and `route()` implementation. The default alias is `balanced-general`; cost and free-model policy remain configurable. No second provider abstraction is introduced.

## Structured output

The model must return JSON containing `entities`, `relations`, and `facts`. Output is size-limited and validated through Ryzhuk OS structured-output validation before persistence.

## Next block

The next migration step is to make the local graph/memory API compatible with the simulation engine, then replace the remaining external MiroFish/Zep runtime boundary. This extractor does not by itself claim that the simulation engine is already fully internal.