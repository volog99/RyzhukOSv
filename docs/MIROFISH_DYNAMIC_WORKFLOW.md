# MiroFish Dynamic Workflow

The MiroFish integration now has a bounded bridge into Dynamic Workflow.

## Control boundary

```text
Lead / Specialist
       |
       v
 MiroFishWorkflowBridge
       |
       +--> create simulation
       +--> start simulation
       +--> bounded status polling
       +--> generate report
       |
       v
 SimulationEvidence
       |
       v
 Lead / policy evaluation
       |
       v
 WorkflowSignal
       |
       v
 DynamicWorkflow
       |
       v
 Work Orders -> Scheduler
```

MiroFish is evidence generation only. It cannot create, delete or mutate Ryzhuk OS graph nodes directly.

## Bounded operation

`MiroFishWorkflowPolicy` limits simulation rounds, status polling attempts, polling delay, and the minimum confidence required to continue.

If the polling budget is exhausted, the bridge fails closed instead of waiting forever.

## Evidence-driven branching

`apply_evidence()` converts evaluated evidence into a `WorkflowSignal`.

- confidence >= threshold -> `CONTINUE`;
- confidence < threshold -> `REVIEW` with explicitly supplied follow-up objectives.

The follow-up objectives become normal Work Orders through `DynamicWorkflow`. They inherit the source Work Order dependency and remain visible to the scheduler and audit trail.

The bridge does not invent objectives from raw simulation text. A Lead or specialist must explicitly provide the objectives to pursue.

## Example policy

A Research Specialist can request: run the simulation, inspect the report, and if confidence is insufficient request a second scenario, compare alternatives, or validate the strongest assumption.

Dynamic Workflow then creates bounded review Work Orders. The final product decision remains outside MiroFish.

## AGPL boundary

Ryzhuk OS continues to use MiroFish through the external HTTP adapter. No MiroFish source is vendored into this repository.