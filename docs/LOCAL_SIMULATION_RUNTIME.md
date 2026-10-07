# Local Simulation Runtime

Ryzhuk OS now has a local simulation runtime contract that is independent of the external MiroFish HTTP service.

## Boundary

Document -> local Knowledge Memory -> derived SimulationDataset -> Local Simulation Runtime -> local Simulation Event Store.

The dataset is derived-only by default: source document bodies are not exported.

## Runtime

`LocalSimulationEngine` defines the execution contract. `DeterministicSimulationEngine` is the first local implementation and is intentionally simple: it proves durable simulation state and per-agent/per-round events without depending on an external simulator.

This is a runtime foundation, not yet a replacement for MiroFish's full OASIS/social simulation behavior.

## Safety

- maximum rounds are bounded;
- an empty agent set is rejected;
- events are stored locally;
- the runtime receives a `SimulationDataset`, not arbitrary repository context;
- source content remains excluded unless explicitly requested when building the dataset.

## Migration

The next implementation block is the **agent/world simulation layer**: local agent state, world state, event semantics, bounded scheduler, and report/evidence generation. Once those contracts cover the required MiroFish behavior, the external adapter can be retired for internal simulations.
