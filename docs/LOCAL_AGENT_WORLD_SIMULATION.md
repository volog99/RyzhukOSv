# Local Agent/World Simulation

Ryzhuk OS now has a bounded local simulation layer between the derived
`SimulationDataset` and workflow evidence.

## Flow

`LocalKnowledgeMemory -> SimulationDataset -> SimulationWorld -> Agent observations -> bounded action proposals -> SimulationPolicy -> EventStore`

## Boundaries

- The runtime consumes only the derived `SimulationDataset`.
- Source document bodies remain excluded by default.
- Agents receive structured observations, not repository, terminal, network,
  secret, or shared-conversation access.
- Agents propose actions; `SimulationPolicy` decides which action types are allowed.
- Only registered action types can mutate the simulation world.
- Round execution is bounded to 1..1000.
- Events are persisted locally with deterministic sequence order.
- Simulation evidence remains descriptive; it cannot directly mutate the workflow graph.

## Current baseline

`DeterministicSimulationEngine` maintains structured agent state and world
state, records observations, selects from explicitly supplied action proposals,
and applies only allowlisted state transitions.

This is intentionally **not** presented as full MiroFish/OASIS behavioral parity.
It is the stable local foundation for incremental migration.

## Control principle

The simulation follows the Ryzhuk OS rule that an agent should not receive an
unbounded ability to invent operations. The agent supplies proposals from a
bounded action vocabulary; the runtime policy validates and applies them.

## Next block

Add local evidence/report aggregation and a local simulation-to-Dynamic-Workflow
bridge. After that, richer interactions, beliefs, resources, and scenario
semantics can be introduced as explicit, tested policies. The external MiroFish
adapter remains available until local behavior is sufficiently compatible.
