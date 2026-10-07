# Long-running agent execution

Ryzhuk OS must treat a multi-hour agent task as a durable workflow, not as a
single conversation.

## Core principle

The model context is **working memory**, not persistent memory.

Persistent state lives outside the model context:

- mission contract;
- Work Order;
- dependency state;
- durable facts with provenance;
- artifact references;
- targeted context references;
- completed actions;
- next actions;
- blockers;
- review results;
- token/cost counters;
- checkpoint hash.

The next model call receives only a compact resume packet plus the exact context
it needs.

## Hour-long / multi-hour loop

```
Work Order
   |
   v
small context -> prompt -> model
   |                 |
   |                 v
   |             result/artifact
   |                 |
   +---- checkpoint <-+
             |
       continue / pause
             |
       compact resume
             |
       next model call
```

## Context preservation

Never preserve context by repeatedly appending the previous transcript.

Instead:

1. Extract durable facts.
2. Store them with source references and optional expiry.
3. Store completed work as artifact references.
4. Store only the next actions and blockers.
5. Create a checkpoint.
6. Discard the old working transcript.
7. Rehydrate only the relevant artifacts/context at resume.

This keeps token use roughly proportional to the **current task**, rather than
to the total duration of the mission.

## Checkpoint policy

Checkpoint on:

- regular step intervals;
- handoff;
- blocked state;
- review request/result;
- completion;
- model/provider switch;
- significant artifact creation.

The checkpoint itself is bounded. Large outputs never belong inside it.

## Failure recovery

A worker can fail or be restarted after any checkpoint. The Lead resumes from
the latest durable state and verifies referenced artifacts before continuing.

No retry should replay the complete prior conversation.

## Token controls

For every model call:

- hard input/context cap;
- hard output cap;
- compact resume packet;
- targeted Context Broker retrieval;
- cache/reuse lookup first;
- cheapest acceptable model first;
- escalation only on insufficient confidence/quality;
- no-progress detection before retry;
- cumulative mission budget and per-Work-Order budget.

## Memory tiers

### L0 — Working context
Ephemeral model input for the current call.

### L1 — Task memory
Current checkpoint, facts, next actions and artifacts for one Work Order.

### L2 — Mission memory
Stable decisions and outputs shared across the mission.

### L3 — Project memory
Long-lived architecture, conventions and validated reusable knowledge.

An agent should normally receive L0 + a small L1 slice. L2/L3 are retrieved by
reference only when relevant.

## Preventing context drift

Every resume must validate:

- Work Order objective;
- current artifact version;
- checkpoint sequence/hash;
- permissions;
- acceptance criteria.

If any changed, the Lead must re-plan the affected portion rather than blindly
continuing stale reasoning.

## Long-running supervision

The Control Tower should show:

- elapsed mission time;
- active agents;
- checkpoint age;
- current Work Order;
- last meaningful progress;
- token spend rate;
- cache/reuse rate;
- blocked time;
- retries;
- model escalation;
- artifacts produced.

An agent that has no meaningful progress for a configurable interval becomes
eligible for intervention rather than consuming tokens indefinitely.

## Important distinction

The system should not try to make one AI remember everything for hours.
It should make the **organization remember the work**, while each model call is
small, focused and replaceable.

That is the architecture that allows agents to work for hours without
conversation growth becoming the dominant token cost.
