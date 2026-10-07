from ryzhuk_os.agent_orchestrator import PromptPackage
from ryzhuk_os.model_routing import RoutingDecision
from ryzhuk_os.provider_executor import ProviderExecutor, ProviderExecutionError


def package() -> PromptPackage:
    return PromptPackage(
        prompt_id="p1",
        agent_id="code-specialist",
        work_order_id="wo1",
        system_prompt="system",
        task_prompt="do the task",
        context_refs=(),
        constraints=(),
        acceptance_criteria=("tests pass",),
        token_budget=1000,
        estimated_input_tokens=10,
        cache_key="k",
    )


def routing(provider: str = "OpenAI") -> RoutingDecision:
    return RoutingDecision(
        chosen_id="test-model",
        provider=provider,
        commercial_name="Test Model",
        cost_tier="standard",
        free=False,
        diverse_provider=False,
        reason="test",
        alternatives=(),
    )


def test_openai_compatible_executor_parses_usage_and_model():
    executor = ProviderExecutor(environ={"OPENAI_API_KEY": "secret"})

    def fake_post(url, payload, headers):
        assert url.endswith("/chat/completions")
        assert payload["model"] == "test-model"
        assert headers["Authorization"] == "Bearer secret"
        return {
            "model": "test-model-snapshot",
            "choices": [{"message": {"content": "implemented"}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 8},
        }

    executor._post = fake_post
    result = executor.execute(prompt=package(), routing=routing())
    assert result.summary == "implemented"
    assert result.token_spent == 20
    assert result.provider == "OpenAI"
    assert result.model_id == "test-model-snapshot"


def test_anthropic_executor_parses_message_usage():
    executor = ProviderExecutor(environ={"ANTHROPIC_API_KEY": "secret"})

    def fake_post(url, payload, headers):
        assert url.endswith("/messages")
        assert headers["x-api-key"] == "secret"
        return {
            "model": "claude-test",
            "content": [{"type": "text", "text": "reviewed"}],
            "usage": {"input_tokens": 15, "output_tokens": 5},
        }

    executor._post = fake_post
    result = executor.execute(prompt=package(), routing=routing("Anthropic"))
    assert result.summary == "reviewed"
    assert result.token_spent == 20
    assert result.model_id == "claude-test"


def test_missing_key_fails_explicitly():
    executor = ProviderExecutor(environ={})
    try:
        executor.execute(prompt=package(), routing=routing())
    except ProviderExecutionError as error:
        assert "OPENAI_API_KEY" in str(error)
    else:
        raise AssertionError("missing API key must fail")


def test_google_is_explicitly_not_silently_degraded():
    executor = ProviderExecutor(environ={"GOOGLE_API_KEY": "secret"})
    try:
        executor.execute(prompt=package(), routing=routing("Google"))
    except ProviderExecutionError as error:
        assert "native API adapter" in str(error)
    else:
        raise AssertionError("Google adapter must not silently fall back")


def test_authorized_terminal_loop_is_bounded_and_feeds_results():
    executor = ProviderExecutor(
        environ={"OPENAI_API_KEY": "secret"}, max_tool_rounds=2
    )
    calls = []

    def fake_post(url, payload, headers):
        calls.append(payload["messages"][-1]["content"])
        if len(calls) == 1:
            text = ("I need to inspect the project.\\n\\n" + "```"
                    + "terminal\\npytest -q\\n" + "```")
        else:
            text = "Tests inspected successfully; final result is ready."
        return {
            "model": "test-model",
            "choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }

    executor._post = fake_post
    executor._run_terminal = lambda commands: "$ pytest -q\\n2 passed"
    from dataclasses import replace
    p = replace(
        package(),
        task_prompt=(
            "do the task\\nAUTHORIZED TOOLS:\\n- terminal\\n"
            "ACCEPTANCE:\\n- tests pass\\nCONSTRAINTS:\\n- bounded"
        ),
    )
    result = executor.execute(prompt=p, routing=routing())
    assert "final result" in result.summary
    assert result.token_spent == 30
    assert len(calls) == 2
    assert "TOOL RESULTS" in calls[1]
