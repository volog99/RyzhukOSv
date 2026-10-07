# Ryzhuk-native MiroFish architecture

## Objective

Ryzhuk OS owns the document, provenance, knowledge-graph and memory boundary.
The simulation layer consumes a controlled dataset instead of owning the
source-document lifecycle.

Current MiroFish main uses Zep Cloud as its official graph/memory backend.
Ryzhuk therefore must not pass private source documents through the existing
external HTTP adapter by default.

## Target flow

Document -> Ryzhuk ingestion -> local knowledge/memory -> simulation dataset
-> simulation engine -> evidence/report -> Dynamic Workflow.

## Data boundary

The default simulation dataset contains derived entities, relations and source
hashes/references. Original document bodies are excluded. Source inclusion is
an explicit opt-in and must later be protected by the central data-policy gate.

## Migration stages

1. Local graph/provenance store.
2. Local ontology/entity/relation extraction.
3. Replace Zep-backed graph operations in the internal simulation implementation.
4. Move simulation agent memory/events into Ryzhuk memory and event infrastructure.
5. Remove the external MiroFish service dependency for internal simulations.
6. Keep the existing HTTP adapter only as an optional compatibility boundary.

## Licensing and provenance

MiroFish is AGPL-3.0. Direct reuse of its implementation retains applicable
license obligations. Contributor authorization can add rights only where the
contributors actually control the relevant copyright. Before importing code,
Ryzhuk should maintain a provenance manifest and review every dependency.

## Security invariant

No agent, skill or workflow may silently expand a simulation dataset from
derived-only to source-content export. The default is local and derived-only.
