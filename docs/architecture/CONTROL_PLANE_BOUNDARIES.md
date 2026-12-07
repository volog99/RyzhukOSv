# Control-plane boundaries

This phase defines the shared vocabulary for the autonomous agent architecture.
It does not replace the existing Work Order, Execution Plane, Workflow, Artifact or Vault implementations.

## Authority

- **Director**: expresses the user/project goal.
- **Task Manager**: creates, assigns and corrects Work Orders.
- **Agent Runtime**: executes a Work Order inside an isolated runtime.
- **Task Verifier**: independently validates one task result.
- **Integrator**: combines accepted task results; it cannot create or reopen tasks.
- **Project Verifier**: independently validates the integrated project.
- **Observer**: watches operational events and detects health/no-progress conditions.
- **Capability/Resource layer**: decides what an agent may use.
- **Secret Broker/Vault**: supplies access without exposing secret values to agents.

## Machine-to-machine rule

Agents do not coordinate by replaying chat transcripts. They exchange compact contracts, references and events. Large files, logs and outputs remain artifacts.

The canonical event vocabulary is `ryzhuk_os.contracts.control_plane.EventType`.

## Capability vs permission

A capability says **what** an agent may do (`ssh`, `git`, `database`, `browser`).
A grant binds it to **which resource**, **which task/agent**, **which action** and **until when**.

A grant is intentionally secretless. Secret values remain behind the Vault/Secret Broker and are never part of a model prompt, event, checkpoint or audit payload.

## Verification boundary

The intended path is:

`worker -> task verifier -> integrator -> project verifier`

A rejected result creates a `CorrectionRequest`; the Integrator does not reopen or assign work. The correction returns to the Task Manager as a new machine-readable request.

## Durable operation

Events and grants carry IDs/correlation references so operations can be traced, deduplicated and recovered. Existing WorkflowCheckpoint remains the durable resume mechanism; these contracts provide the missing cross-component vocabulary.

## Next implementation slices

1. connect `AgentEvent` to the existing observability/event infrastructure;
2. expose capability requests through the existing policy/gate path;
3. put the Vault behind a Secret Broker with task-scoped, expiring grants;
4. make Task Verifier and Project Verifier first-class runtime roles;
5. connect correction requests to the existing Work Order scheduler;
6. add the Control Tower view for agent/task/resource state.

No secret values belong in this repository.