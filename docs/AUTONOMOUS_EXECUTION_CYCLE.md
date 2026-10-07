# Autonomous Execution Cycle

Ryzhuk OS now supports a bounded end-to-end execution cycle.

```text
Work Order
   |
   v
Scheduler -> Agent activation -> Prompt/Context -> Model/Tools
   |                                      |
   |                                      v
   |                               Execution Result
   |                                      |
   +----------------------+---------------+
                          |
                 success / quality
                          |
                 +--------+--------+
                 |                 |
              complete          review
                 |                 |
                 |            new Work Order
                 |                 |
                 +--------<--------+
                          |
                      Scheduler

provider/tool failure -> RetryPolicy -> bounded retry -> fail/record
```

## Retry semantics

`ExecutionPolicy.max_retries` bounds automatic retries. Retryable failures are classified by the existing `RetryPolicy`; authorization, validation, contradiction and unknown failures fail closed.

Before retry, the order is transitioned from `failed` back to `ready` and re-assigned to the same specialist, preserving the original Work Order identity and audit chain.

Repeated identical failure fingerprints are not retried indefinitely.

## Review semantics

When a workflow is attached and the execution result falls below `min_quality`, the completed Work Order produces a bounded `REVIEW` signal. `DynamicWorkflow` creates a normal review Work Order that depends on the completed source.

The review is therefore visible to the same Scheduler, Context Broker and audit trail as every other unit of work.

## Long-running missions

`run_until_idle()` repeatedly drains the scheduler frontier so dynamic follow-up Work Orders can be executed without replaying the conversation. The cycle count is bounded to prevent an accidental infinite workflow.

## Failure boundary

If the retry budget is exhausted, the engine records a terminal failure result instead of silently looping. The caller can inspect the Work Order and durable checkpoint and decide whether to replan.