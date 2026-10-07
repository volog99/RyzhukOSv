# Real Agent Runtime

Ryzhuk OS now has a concrete provider executor. The orchestration stack can keep
its deterministic scheduler/lifecycle while the executor performs a real model
turn.

## Supported API families

The first adapter covers OpenAI-compatible HTTP APIs:

- OpenAI
- DeepSeek
- OpenRouter
- Mistral
- Groq
- xAI
- Together
- DeepInfra
- Fireworks
- Ollama

Anthropic uses its native Messages endpoint. Google remains explicit and
fail-closed until its native adapter is added; Ryzhuk OS never silently sends a
Google task to another provider.

## Configuration

Set only the provider keys you want to use:

```bash
export OPENAI_API_KEY="..."
# or
export ANTHROPIC_API_KEY="..."
export OPENROUTER_API_KEY="..."
```

The existing Gateway decides which configured provider/model is eligible. The
executor receives that RoutingDecision and does not override the routing policy.

## Wiring

```python
from ryzhuk_os.provider_executor import ProviderExecutor
from ryzhuk_os.execution_engine import ExecutionEngine

executor = ProviderExecutor()
engine = ExecutionEngine(
    lead=lead,
    work_orders=work_orders,
    runtime=runtime,
    executor=executor,
)
records = engine.run_once(mission_id="mission_001", project_id="my-project")
```

The returned records include provider, model ID and token usage. The long-running
runtime writes a compact checkpoint instead of replaying the conversation.

## Security boundary

The executor has no implicit access to repository, terminal, browser or other
tools. The Prompt Architect now places the agent's authorized tool set in the
prompt contract, and future tool runtimes must enforce the same allowlist at
execution time.

This is intentional: model capability and tool permission are separate layers.

## Current MVP boundary

This milestone makes **real model execution** possible. The next runtime block
is the bounded tool loop: provider tool calls -> authorized tool runtime ->
structured results -> retry/no-progress guard -> review -> correction.

Until that block is enabled, a model response alone cannot mutate the repository
or claim that an implementation was tested.
