# Agent / World Simulation Layer

The local simulation migration now has a bounded world model above the runtime.

## Flow

Document -> Local Knowledge Memory -> derived SimulationDataset -> LocalSimulation -> SimulationWorld -> bounded observations -> explicit action proposals -> local events -> SimulationEvidence -> DynamicWorkflow

## Contracts

- `SimulationWorld`: mutable simulation state, project/graph identity and round.
- `SimulationAgentState`: bounded agent state, traits, beliefs/resources and last observation.
- `SimulationObservation`: only the current bounded world snapshot and evidence references.
- `SimulationActionProposal`: an explicit proposed action with type, target and parameters.
- `SimulationActionSelector`: policy boundary for proposing actions.
- `SimulationWorldEngine`: deterministic round scheduler and action application.
- `SimulationEvidence`: compact result consumed by workflow.
- `LocalSimulationWorkflowBridge`: converts evidence into CONTINUE or REVIEW signals.

## Safety boundaries

1. The simulation receives a derived `SimulationDataset`, not the source-document bodies by default.
2. Simulation agents have no repository, terminal, network, secret or provider tools.
3. Action types are explicitly allow-listed.
4. Agent count, rounds and events per round are bounded.
5. Agents are ordered deterministically by `agent_id`.
6. Simulation cannot directly mutate Dynamic Workflow; it emits evidence and the workflow layer decides what to do.
7. The architecture supports proposal-based decisions: an agent proposes an action and a bounded engine validates/applies it.
8. The external MiroFish adapter remains available as a compatibility boundary.

## Current scope

The deterministic engine is intentionally not a full OASIS/MiroFish replacement yet. It establishes the stable local contracts needed to add richer social/world semantics without reintroducing Zep Cloud or uncontrolled data/tool access.

## Next block

Add richer local world semantics: entity interactions, belief updates, resource changes, causal event links and report aggregation. Keep all of them behind the same bounded action/event contracts.
