"""Opt-in smoke test with TWO genuine provider APIs and real local files.

No provider request occurs on --preflight or without --confirm-api-spend.
Run only from an isolated, disposable working tree. Do not use private files.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

SUPPORTED = {
    "OpenAI": "OPENAI_API_KEY",
    "Anthropic": "ANTHROPIC_API_KEY",
    "DeepSeek": "DEEPSEEK_API_KEY",
    "OpenRouter": "OPENROUTER_API_KEY",
}
BASE = "def alpha(amount):\n    return amount\n\ndef beta(amount):\n    return amount\n"
TARGETS = {"alpha": "amount * 1.22", "beta": "amount * 0.90"}
ALLOWED_AST = (
    ast.Module,
    ast.FunctionDef,
    ast.arguments,
    ast.arg,
    ast.Return,
    ast.BinOp,
    ast.Name,
    ast.Load,
    ast.Constant,
    ast.Mult,
    ast.Add,
    ast.Sub,
    ast.Div,
)


def parse_file_response(text: str, assigned: str) -> str:
    if text.startswith("```"):
        parts = text.strip().splitlines()
        text = "\n".join(parts[1:-1])
    data = json.loads(text)
    proposed = data["file"]
    if not isinstance(proposed, str) or len(proposed) > 6000:
        raise ValueError("invalid JSON file content")
    original_ast, new_ast = ast.parse(BASE), ast.parse(proposed)
    if any(not isinstance(node, ALLOWED_AST) for node in ast.walk(new_ast)):
        raise ValueError("unsupported AST node in provider reply")
    old_functions = {cast(Any, f).name: f for f in original_ast.body}
    new_functions = {cast(Any, f).name: f for f in new_ast.body}
    if new_functions.keys() != old_functions.keys():
        raise ValueError("provider changed public symbol list")
    for name in old_functions:
        if name != assigned and ast.dump(old_functions[name]) != ast.dump(new_functions[name]):
            raise ValueError("provider modified a function it was not assigned")
    if ast.dump(old_functions[assigned]) == ast.dump(new_functions[assigned]):
        raise ValueError("provider made no assigned change")
    expected = ast.parse(
        "def " + assigned + "(amount):\n    return " + TARGETS[assigned] + "\n"
    ).body[0]
    if ast.dump(new_functions[assigned]) != ast.dump(expected):
        raise ValueError("provider output does not implement the exact synthetic test requirement")
    return proposed


def main() -> int:
    parser = argparse.ArgumentParser(description="Ryzhuk Weave two-provider live smoke test")
    parser.add_argument("--provider-a", choices=SUPPORTED)
    parser.add_argument("--provider-b", choices=SUPPORTED)
    parser.add_argument("--model-a")
    parser.add_argument("--model-b")
    parser.add_argument(
        "--confirm-api-spend",
        action="store_true",
        help="explicitly permit two bounded, billable model calls",
    )
    parser.add_argument(
        "--preflight", action="store_true", help="no paid calls or project mutations"
    )
    args = parser.parse_args()
    available = {k: bool(os.environ.get(env)) for k, env in SUPPORTED.items()}
    print("Credentials configured (no values disclosed): " + json.dumps(available, sort_keys=True))
    if args.preflight:
        print("PREFLIGHT_ONLY: no real model requests or filesystem changes")
        return 0
    if not args.confirm_api_spend:
        parser.error("provide --confirm-api-spend to permit paid API calls")
    if not all((args.provider_a, args.provider_b, args.model_a, args.model_b)):
        parser.error("both providers and exact model IDs are required")
    if args.provider_a == args.provider_b:
        parser.error("two distinct providers are required")
    if not available[args.provider_a] or not available[args.provider_b]:
        print(
            "BLOCKED: missing provider API credential; ChatGPT/Claude subscriptions do not imply API access"
        )
        return 2

    from ryzhuk_os.agent_orchestrator import PromptPackage
    from ryzhuk_os.model_routing import RoutingDecision
    from ryzhuk_os.provider_executor import ProviderExecutor
    from ryzhuk_os.store import Store
    from ryzhuk_os.weave_gateway import FileProposal, WeaveGateway

    class BoundedSmokeExecutor(ProviderExecutor):
        def _api_key(self, provider):
            if provider == "Anthropic":
                key = self.environ.get("ANTHROPIC_API_KEY", "").strip()
                if not key:
                    raise RuntimeError("ANTHROPIC_API_KEY missing")
                return key
            return super()._api_key(provider)

        def _post(self, url, payload, headers):
            # The normal compatible-provider adapter currently does not set an
            # output-token cap. The smoke test must always have one.
            if url.endswith("/chat/completions"):
                payload = {**payload, "max_tokens": 384}
            return super()._post(url, payload, headers)

    # S02: le chiamate vere passano dalla porta dei costi e contano nel mese.
    executor = BoundedSmokeExecutor(max_tool_rounds=0, timeout_seconds=45.0, store=Store())

    def obtain(provider: str, model: str, fn: str):
        prompt = PromptPackage(
            prompt_id="weave-smoke-" + fn,
            agent_id="smoke-" + provider,
            work_order_id="SPEC-018-" + fn,
            system_prompt='You are a bounded coding assistant. Return ONLY valid JSON: {"file":"complete Python file"}. No markdown.',
            task_prompt=(
                "For the following synthetic file, modify ONLY function "
                + fn
                + " so it returns "
                + TARGETS[fn]
                + ". Preserve the other function exactly. "
                + "No imports, comments, calls, side effects, extra declarations, or tools.\n"
                + BASE
            ),
            context_refs=(),
            constraints=("no external IO",),
            acceptance_criteria=("only assigned function changes",),
            token_budget=384,
            estimated_input_tokens=170,
            cache_key="weave-smoke-" + fn,
        )
        route = RoutingDecision(
            chosen_id=model,
            provider=provider,
            commercial_name=model,
            cost_tier="unknown",
            free=False,
            diverse_provider=True,
            reason="explicit smoke selection",
            alternatives=(),
        )
        result = executor.execute(prompt=prompt, routing=route)
        file_content = parse_file_response(result.summary.strip(), fn)
        return provider, model, fn, file_content, result.token_spent

    # Both agents receive the identical original file; they never edit each other's workspace.
    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_a = pool.submit(obtain, args.provider_a, args.model_a, "alpha")
        fut_b = pool.submit(obtain, args.provider_b, args.model_b, "beta")
        results = [fut_a.result(), fut_b.result()]
    with TemporaryDirectory(prefix="weave-live-") as d:
        work = Path(d)
        (work / "mod.py").write_text(BASE, encoding="utf-8")
        gateway = WeaveGateway(work)
        receipts = []
        for provider, model, fn, content, token_spent in results:
            receipt = gateway.apply(
                FileProposal(
                    proposal_id="smoke-" + fn,
                    agent_id=provider + "/" + model,
                    work_order_id="SPEC-018",
                    path="mod.py",
                    base_text=BASE,
                    proposed_text=content,
                    requirement_refs=("SPEC-018-T18-01",),
                ),
                owner_approved=True,
            )
            receipts.append(
                {
                    "provider": provider,
                    "model": model,
                    "function": fn,
                    "tokens_reported": token_spent,
                    "status": receipt.status,
                }
            )
        final = (work / "mod.py").read_text()
        parse_final = ast.parse(final)
        # Deterministic syntax-and-structure proof; generated code is never executed.
        if set(cast(Any, f).name for f in parse_final.body) != {"alpha", "beta"}:
            raise AssertionError("unexpected symbols")
        expected_symbols = {"alpha": "amount * 1.22", "beta": "amount * 0.90"}
        for name, expr in expected_symbols.items():
            actual = next(f for f in parse_final.body if cast(Any, f).name == name)
            expected = ast.parse("def " + name + "(amount):\n    return " + expr + "\n").body[0]
            if ast.dump(actual) != ast.dump(expected):
                raise AssertionError("final function does not match specified behavior: " + name)
        if all(x["status"] == "applied" for x in receipts):
            print(
                "LIVE_PROVIDER_CONFORMANCE: PASS (two providers; same file; no lost update for test fixture)"
            )
        else:
            raise AssertionError("two modifications not applied")
        print(json.dumps(receipts, indent=2))
        print("Output AST: " + ast.dump(parse_final, include_attributes=False)[:450])
    return 0


if __name__ == "__main__":
    sys.exit(main())
