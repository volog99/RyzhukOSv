# Local Agent/World Simulation

The local simulation layer adds bounded state transitions to the local
simulation runtime. It is intentionally smaller than a full MiroFish/OASIS
replacement and establishes stable contracts for incremental migration.

## Flow

Document -> local knowledge extraction -> LocalKnowledgeMemory -> derived
SimulationDataset -> SimulationWorld -> agent observation -> explicit action
proposals -> bounded action policy -> state transition -> SimulationEventStore
-> SimulationEvidence -> Dynamic Workflow.

## Contracts

- Simulation input is the derived SimulationDataset.
- Source document bodies are excluded by default.
- Agents receive observations, not the repository or original documents.
- Agents can act only through an explicit allowlist of action types.
- The policy returns proposals; the simulator validates and applies them.
- Events have deterministic IDs and deterministic ordering.
- Events per round and total rounds are bounded.
- Evidence is descriptive and does not itself mutate the workflow graph.

## Why proposals are explicit

This follows the Ryzhuk OS control principle: an agent does not receive an
unbounded ability to invent operations. It proposes an action from a bounded
set supplied by the simulation. The runtime remains the authority that
accepts and applies the action.

## Current baseline

DeterministicActionPolicy implements only the minimal observe-style
transition. The world can carry mutable derived state and the event store
records every accepted/rejected proposal. More expressive actions can be
added as explicit policies with their own validation and tests.

## Next block

The next migration step is a local evidence-to-Dynamic-Workflow bridge,
followed by richer simulation semantics: agent beliefs, interactions,
competing actions, resource changes, and report aggregation. The external
MiroFish adapter remains available until local behavior is sufficiently
compatible.
