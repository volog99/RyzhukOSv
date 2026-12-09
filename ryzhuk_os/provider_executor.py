"""Provider-backed execution for real Ryzhuk OS agents.

This module is deliberately small and dependency-free: it uses urllib for
OpenAI-compatible APIs and Anthropic's Messages API. Provider credentials are
read only from the environment. Tool execution is not implicit: the executor
only sends the authorized tool names as capability metadata until a dedicated
tool runtime is attached.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, replace
from typing import Mapping

from . import cost_governor
from .agent_orchestrator import PromptPackage
from .execution_engine import AgentExecutionResult
from .model_routing import RoutingDecision
from .terminal import Terminal
from .terminal import parse as parse_terminal_commands


class ProviderExecutionError(RuntimeError):
    """A provider request failed or returned an unusable response."""


@dataclass(frozen=True)
class ProviderResponse:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    actual_model_id: str = ""


_OPENAI_ENV = {
    "OpenAI": "OPENAI_API_KEY",
    "Anthropic": "ANTHROPIC_API_KEY",
    "DeepSeek": "DEEPSEEK_API_KEY",
    "OpenRouter": "OPENROUTER_API_KEY",
    "Mistral": "MISTRAL_API_KEY",
    "Groq": "GROQ_API_KEY",
    "xAI": "XAI_API_KEY",
    "Together": "TOGETHER_API_KEY",
    "DeepInfra": "DEEPINFRA_API_KEY",
    "Fireworks": "FIREWORKS_API_KEY",
    "Ollama": "",
}

_ENDPOINTS = {
    "OpenAI": "https://api.openai.com/v1",
    "DeepSeek": "https://api.deepseek.com/v1",
    "OpenRouter": "https://openrouter.ai/api/v1",
    "Mistral": "https://api.mistral.ai/v1",
    "Groq": "https://api.groq.com/openai/v1",
    "xAI": "https://api.x.ai/v1",
    "Together": "https://api.together.xyz/v1",
    "DeepInfra": "https://api.deepinfra.com/v1/openai",
    "Fireworks": "https://api.fireworks.ai/inference/v1",
    "Ollama": "http://127.0.0.1:11434/v1",
}


class ProviderExecutor:
    """Executes one bounded model turn through the selected provider.

    The surrounding ExecutionEngine remains responsible for scheduling,
    lifecycle, checkpoints and policy. This class is intentionally stateless.
    """

    def __init__(
        self,
        *,
        environ: Mapping[str, str] | None = None,
        timeout_seconds: float = 120.0,
        endpoints: Mapping[str, str] | None = None,
        max_tool_rounds: int = 3,
        tool_timeout_seconds: float = 30.0,
        store=None,
    ) -> None:
        # S02: senza archivio solo i servizi gratuiti (Ollama locale) partono;
        # ogni chiamata a pagamento passa dalla porta dei costi dell'archivio.
        self.store = store
        self.environ = dict(environ if environ is not None else os.environ)
        if max_tool_rounds < 0:
            raise ValueError("max_tool_rounds cannot be negative")
        self.timeout_seconds = timeout_seconds
        self.max_tool_rounds = max_tool_rounds
        self.tool_timeout_seconds = tool_timeout_seconds
        self.endpoints = dict(_ENDPOINTS)
        if endpoints:
            self.endpoints.update(endpoints)

    def execute(self, *, prompt: PromptPackage, routing: RoutingDecision) -> AgentExecutionResult:
        response = self._request(prompt, routing)
        total = response.input_tokens + response.output_tokens
        tool_rounds = 0
        if self._terminal_authorized(prompt):
            while tool_rounds < self.max_tool_rounds:
                commands = parse_terminal_commands(response.text)
                if not commands:
                    break
                feedback = self._run_terminal(commands)
                tool_rounds += 1
                follow_up = replace(
                    prompt,
                    task_prompt=(
                        prompt.task_prompt
                        + "\n\nTOOL RESULTS (round "
                        + str(tool_rounds)
                        + "):\n"
                        + feedback
                        + "\nContinue the assigned work. Use another terminal round only "
                        "if it is necessary; otherwise return the final result."
                    ),
                )
                response = self._request(follow_up, routing)
                total += response.input_tokens + response.output_tokens
        return AgentExecutionResult(
            summary=response.text.strip() or "Provider returned an empty response.",
            token_spent=total,
            provider=routing.provider,
            model_id=response.actual_model_id or routing.chosen_id,
        )

    @staticmethod
    def _terminal_authorized(prompt: PromptPackage) -> bool:
        import re

        match = re.search(
            r"AUTHORIZED TOOLS:\n(.*?)(?:\nACCEPTANCE:|\nCONSTRAINTS:)",
            prompt.task_prompt,
            re.S,
        )
        return bool(match and "- terminal" in match.group(1))

    def _run_terminal(self, commands: list[str]) -> str:
        terminal = Terminal(cwd=self.environ.get("RYZHUK_AGENT_WORKDIR") or None)
        try:
            outputs = []
            for command in commands:
                result = terminal.run(command, timeout=self.tool_timeout_seconds)
                outputs.append("$ " + command + "\n" + result["output"][-8000:])
            return "\n\n".join(outputs)
        finally:
            terminal.close()

    def _request(self, prompt: PromptPackage, routing: RoutingDecision) -> ProviderResponse:
        provider = routing.provider
        if provider == "Google":
            raise ProviderExecutionError(
                "Google is catalogued but its native API adapter is not enabled yet"
            )
        if provider != "Anthropic" and provider not in self.endpoints:
            raise ProviderExecutionError("unsupported provider: " + provider)
        call = self._anthropic if provider == "Anthropic" else self._openai_compatible
        self._api_key(provider)  # una chiave mancante si dice prima di riservare
        gate = self._cost_request(prompt, routing)
        if gate is not None and self.store is None:
            raise ProviderExecutionError(
                "chiamata a pagamento senza archivio: senza la porta dei costi non parte"
            )
        try:
            with cost_governor.Metered(self.store, gate, purpose="esecutore") as meter:
                response = call(prompt, routing)
                meter.usage = {
                    "tokensIn": response.input_tokens,
                    "tokensOut": response.output_tokens,
                }
        except cost_governor.CostDenied as denied:
            raise ProviderExecutionError(str(denied)) from denied
        return response

    def _cost_request(
        self, prompt: PromptPackage, routing: RoutingDecision
    ) -> cost_governor.GovernorRequest | None:
        """La domanda per la porta dei costi (S02); None per un servizio gratuito."""
        provider = routing.provider.strip().lower()
        base_url = "" if routing.provider == "Anthropic" else self.endpoints[routing.provider]
        if cost_governor.is_free(provider, routing.chosen_id, base_url):
            return None
        text = len(prompt.system_prompt) + len(prompt.task_prompt)
        return cost_governor.GovernorRequest(
            provider=provider,
            model=routing.chosen_id,
            estimated_tokens_in=max(int(prompt.estimated_input_tokens or 0), text // 3, 1),
            estimated_tokens_out=max(256, min(int(prompt.token_budget or 0), 8192)),
            base_url=base_url,
        )

    def _api_key(self, provider: str) -> str:
        env_name = _OPENAI_ENV.get(provider, "")
        if not env_name:
            return ""
        key = self.environ.get(env_name, "").strip()
        if not key:
            raise ProviderExecutionError(f"{provider} is selected but {env_name} is not configured")
        return key

    def _post(self, url: str, payload: dict, headers: dict[str, str]) -> dict:
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json", **headers},
            method="POST",
        )
        try:
            with urllib.request.urlopen(  # noqa: S310
                request, timeout=self.timeout_seconds
            ) as response:
                raw = response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")[:4000]
            raise ProviderExecutionError(f"provider HTTP {error.code}: {detail}") from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise ProviderExecutionError("provider connection failed: " + str(error)) from error
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as error:
            raise ProviderExecutionError("provider returned invalid JSON") from error
        if not isinstance(data, dict):
            raise ProviderExecutionError("provider response must be a JSON object")
        return data

    def _openai_compatible(
        self, prompt: PromptPackage, routing: RoutingDecision
    ) -> ProviderResponse:
        endpoint = self.endpoints[routing.provider].rstrip("/") + "/chat/completions"
        headers = {}
        key = self._api_key(routing.provider)
        if key:
            headers["Authorization"] = "Bearer " + key
        payload = {
            "model": routing.chosen_id,
            "messages": [
                {"role": "system", "content": prompt.system_prompt},
                {"role": "user", "content": prompt.task_prompt},
            ],
            "temperature": 0.2,
        }
        data = self._post(endpoint, payload, headers)
        try:
            choice = data["choices"][0]
            message = choice["message"]
            text = message.get("content") or ""
        except (KeyError, IndexError, TypeError) as error:
            raise ProviderExecutionError("invalid chat completion response") from error
        usage = data.get("usage") or {}
        return ProviderResponse(
            text=str(text),
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
            actual_model_id=str(data.get("model") or routing.chosen_id),
        )

    def _anthropic(self, prompt: PromptPackage, routing: RoutingDecision) -> ProviderResponse:
        endpoint = "https://api.anthropic.com/v1/messages"
        key = self._api_key("Anthropic")
        payload = {
            "model": routing.chosen_id,
            "max_tokens": max(256, min(prompt.token_budget, 8192)),
            "system": prompt.system_prompt,
            "messages": [{"role": "user", "content": prompt.task_prompt}],
        }
        data = self._post(
            endpoint,
            payload,
            {"x-api-key": key, "anthropic-version": "2023-06-01"},
        )
        try:
            blocks = data["content"]
            text = "\n".join(
                str(block.get("text", ""))
                for block in blocks
                if isinstance(block, dict) and block.get("type") == "text"
            )
            usage = data.get("usage") or {}
        except (KeyError, TypeError) as error:
            raise ProviderExecutionError("invalid Anthropic response") from error
        return ProviderResponse(
            text=text,
            input_tokens=int(usage.get("input_tokens") or 0),
            output_tokens=int(usage.get("output_tokens") or 0),
            actual_model_id=str(data.get("model") or routing.chosen_id),
        )


__all__ = ["ProviderExecutionError", "ProviderExecutor", "ProviderResponse"]
