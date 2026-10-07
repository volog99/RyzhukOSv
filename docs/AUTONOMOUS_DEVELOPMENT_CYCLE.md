# Autonomous Development Cycle

Ryzhuk OS now has a bounded orchestration loop for real development missions.

## Cycle

```text
Work Order
   |
   v
Scheduler
   |
   v
Specialist Agent
   |
   v
Tool / Provider execution
   |
   v
ExecutionRecord
   +--> completed + quality sufficient -> next frontier
   +--> completed + quality low ------> REVIEW Work Order
   +--> retryable failure ------------> RETRY Work Order
   +--> non-retryable failure --------> terminal / operator attention
```

The loop is bounded by `max_cycles` and `max_retries_per_work_order`.

## Retry invariant

A retry is a new Work Order with the failed Work Order as its parent, but it does not depend on the failed Work Order. A failed dependency would make the retry unrunnable forever.

The failed source remains in the graph and audit history.

## Review invariant

A quality-gated review is a normal dependent Work Order. It can only start after the produced work has completed, preserving artifact provenance and scheduler ordering.

## Decision boundary

Agents do not directly mutate the graph. `AutonomousDevelopmentLoop` emits `WorkflowSignal` objects and `DynamicWorkflow` applies the validated changes.

## Safety limits

- bounded execution cycles;
- bounded retries;
- explicit quality threshold;
- existing scheduler concurrency limit;
- existing model/tool authorization;
- existing checkpoints and Work Order audit trail.

This is the first usable autonomous development control loop. It can now sit above the existing real provider executor and terminal tool loop.