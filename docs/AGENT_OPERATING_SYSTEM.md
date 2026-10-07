# Agent Operating System — orchestration strategy

## Objective

Ryzhuk OS uses a single Lead/Supervisor as the mission owner and activates only the
specialists needed for the current work. Agents never need the whole conversation.
They exchange structured work orders, message envelopes, context references and
artifacts.

## Roles

- **Lead Agent** — decomposes the mission, selects the smallest useful team,
  assigns work, resolves dependencies and owns the final decision.
- **Prompt Architect** — a dedicated specialist for advanced agent prompts. It
  converts each Work Order into a compact prompt contract containing objective,
  scope, acceptance criteria, constraints, targeted context and output format.
  It removes filler and avoids instructions that do not change the result.
- **Code Specialist** — implementation and tests.
- **Architecture Specialist** — boundaries, interfaces and design.
- **Research Specialist** — targeted repository/domain research.
- **Independent Reviewer** — quality/security review, preferably through a
  different model provider from the author.

The Prompt Architect is a real orchestration role, not a shared prompt template:
its output can be cached and reused when the work order and referenced context
have not changed.

## Token-efficiency rules

1. **Reference, don't replay.** Send artifact/context IDs instead of copying large
   documents into every message.
2. **Focused retrieval first.** Context Broker starts with a small budget and
   escalates only when confidence is insufficient.
3. **Progressive disclosure.** Agents receive objective -> relevant symbols/files
   -> exact ranges -> broader context only when needed.
4. **Bounded prompts.** Every work order has a context budget; each agent also has
   a preferred and hard maximum.
5. **Deduplicate.** Prompt packages and context answers have deterministic cache
   keys. Identical requests should reuse prior results.
6. **No-repeat recovery.** A failed attempt is inspected for reusable evidence
   before a new model call.
7. **Parallelize only independent work.** Dependency edges force sequential
   execution; independent work can run concurrently.
8. **Escalate models, not context blindly.** Use the cheapest model satisfying
   the capability/risk policy; escalate model quality before dumping the entire
   repository into context.
9. **Compact handoffs.** Handoffs contain a short summary, refs, requested action
   and a token cap. Full outputs live as artifacts.
10. **Inactive means dormant.** An agent without an assigned Work Order performs
    no polling/model calls.

## Prompt engineering strategy

The Prompt Architect constructs prompts in this order:

1. Identity and authority boundary.
2. Exact Work Order objective.
3. Work kind.
4. Acceptance criteria.
5. Hard constraints and permissions.
6. Targeted context and references.
7. Output contract.
8. Stop condition / escalation rule.

Avoid role-play prose, repeated project history, generic motivational text and
duplicated policy. Those consume tokens without increasing correctness.

For coding tasks, require evidence such as changed paths, tests/checks run,
known risks and unresolved blockers. For review tasks, require findings grouped
by severity and exact references. For research tasks, require source references
and confidence.

## Communication protocol

Use AgentMessage for operational communication. Preferred sequence:

Lead -> task_assignment -> Specialist -> artifact_created/handoff -> Reviewer -> review_result -> Lead

A context request follows:

Specialist -> context_request -> Context Broker -> context_answer

The answer contains only the minimum useful slice plus references.

Do not use the message bus as a file transport. Store large material as
artifacts and reference it.

## Quality and cost loop

For each work order:

plan -> route model -> retrieve context -> prompt -> execute -> validate -> review -> accept/revise

Routing should respect risk, privacy, budget, provider diversity and model
capability. A reviewer should be independent for high-impact work.

When a result is incomplete:

- **ACCEPT** if it satisfies quality and verification thresholds.
- **REUSE** if useful evidence exists; continue only missing parts.
- **REGENERATE** if no useful evidence remains.
- **REJECT** contradictory or expired evidence.

## Anti-waste protections

- no shared transcript between agents;
- no automatic full-repository context;
- no duplicate specialist when an existing agent already covers the capability;
- no repeated research if the artifact is still valid;
- no retry without a changed strategy after a no-progress result;
- no premium model for work that a lower-cost model can safely complete;
- no independent review using the same provider when diversity is required.

## Supervisor telemetry

Every mission should expose:

- active/dormant agents;
- Work Order state and dependency graph;
- model/provider chosen and why;
- estimated/actual tokens and cost;
- context tokens vs useful output;
- cache/reuse hit rate;
- retry/no-progress count;
- review findings;
- artifacts and provenance;
- elapsed time;
- blockers and escalation reason.

Telemetry is for supervision and optimization; it must not become extra prompt
context unless an agent explicitly needs it.

## Self-development mode

Ryzhuk OS can use this organization to develop itself. The Lead receives a
mission such as "complete orchestration", decomposes it into isolated Work
Orders, activates only the required specialists, routes models according to
capability/cost policy, reviews changes, and integrates accepted artifacts.

Repository writes should remain isolated through the existing worktree/branch
and permission mechanisms. The Lead must never silently grant a specialist
broader permissions than its Work Order requires.

## Next layers

The current core provides the orchestration policy and prompt architecture.
Next implementation layers should add:

1. persistent mission/control-tower state;
2. model execution adapters behind the existing gateway;
3. artifact registry and provenance;
4. dependency-aware scheduler;
5. automatic reviewer routing;
6. token/cost telemetry and optimization feedback;
7. a CLI/service entry point for launching self-development missions;
8. end-to-end integration tests against an in-memory ContractRepository.
