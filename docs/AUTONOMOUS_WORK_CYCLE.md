# Autonomous Work Cycle

Ryzhuk OS now has a bounded composition layer for the complete development loop.

```text
Work Order -> Scheduler -> Agent + Model + Tools -> Execution Result
                                      |
                         failure -> RetryPolicy -> bounded retry
                                      |
                                  completed
                                      |
                               Independent Review
                                 /           \
                            approved       rejected
                               |               |
                         terminal       Correction Work Order
```

## Review boundary

The execution engine remains responsible for execution. The autonomous cycle does not bypass it or mutate the scheduler directly.

A reviewer returns ReviewOutcome with approval state, findings when rejected, and an optional normalized score.

Rejected completed work is never reopened by mutating history. Instead, the cycle creates a new correction Work Order dependent on the reviewed artifact. This preserves provenance and makes every correction visible to the scheduler.

## Retry boundary

Provider/tool failures are classified by the existing RetryPolicy. Only conservatively retryable failures are retried, and each Work Order has a bounded attempt budget.

Authorization, validation, contradiction and unknown failures do not receive automatic retries.

## Safety

`require_review=True` is the default. If no reviewer is configured, the cycle stops safely after execution and emits `review_required` rather than silently accepting the work.

The cycle also has bounded correction and cycle budgets, preventing infinite self-repair loops.

## Current architecture

This is a composition layer rather than a second orchestration system. Existing Work Orders, Scheduler, ExecutionEngine, RetryPolicy, LongRunningRuntime and DynamicWorkflow remain authoritative.