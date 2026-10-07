# Scheduler and Execution Engine

The scheduler is the dependency-aware control loop above durable Work Orders.

## Execution lifecycle

`runnable -> lease -> start -> prompt/context -> model route -> execute -> checkpoint -> complete/block/fail`

The scheduler never decides model quality. The Model Router remains the policy
authority for provider/model selection. AgentExecutor is the adapter boundary:
offline tests can use a fake executor, while production adapters can call a
configured provider through the existing Model Gateway.

## Guarantees
- dependency edges are checked before execution;
- active work orders are leased once;
- concurrency is bounded;
- agents remain dormant outside their assigned order;
- execution state is checkpointed without transcript replay;
- artifact references, not large outputs, enter mission state;
- routing records provider/model choice and alternatives.