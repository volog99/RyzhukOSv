"""Credential mapping regression for Anthropic provider.

No API request or billable operation is performed by these tests.
"""

import pytest

from ryzhuk_os.provider_executor import ProviderExecutionError, ProviderExecutor


def test_anthropic_key_resolves_from_correct_environment_variable():
    executor = ProviderExecutor(environ={"ANTHROPIC_API_KEY": "synthetic-test-key"})
    assert executor._api_key("Anthropic") == "synthetic-test-key"


def test_anthropic_missing_key_fails_closed():
    executor = ProviderExecutor(environ={})
    with pytest.raises(ProviderExecutionError, match="ANTHROPIC_API_KEY"):
        executor._api_key("Anthropic")
