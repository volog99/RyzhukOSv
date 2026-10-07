# Lead Agent Orchestration

Ryzhuk OS now has an explicit orchestration layer above the existing Mission, WorkOrder, AgentMessageBus, ContextBroker and Model Router.

## Operating rule

Agents do not share the user's conversation. They exchange only structured work orders, event/message references, context references and artifacts.

The operator addresses one Lead Agent. The Lead builds a task-specific team, activates only required roles, assigns work through the existing WorkOrder and Message Bus, retrieves context through the Context Broker, and exposes a read-only Control Tower snapshot.

## Components

- lead_agent.py: single entry point and mission state.
- team_builder.py: derives the minimum role set from objective/risk.
- agent_lifecycle.py: activate/pause/resume/block/disable without deleting history.
- context_policy.py: least-context grants; full transcripts are rejected.
- quality_cost_optimizer.py: quality is a hard floor; cost optimizes only among capable models.
- control_tower.py: stable UI-facing snapshot.
- existing agent_message_bus.py: remains the communication protocol.
- existing context_broker.py: remains the context retrieval mechanism.
- existing work_orders.py: remains the task contract.
- existing model_routing.py: remains the provider/model router.

## Quality/cost policy

The optimizer first removes every candidate below the required quality floor. Only then does it minimize cost/latency. If observed quality falls below the mission requirement, the caller must escalate instead of accepting a cheaper inadequate result.

## Validation

Run: python -m unittest tests.test_lead_agent_orchestration

Then run the normal repository gate: python -m scripts.quality_gate