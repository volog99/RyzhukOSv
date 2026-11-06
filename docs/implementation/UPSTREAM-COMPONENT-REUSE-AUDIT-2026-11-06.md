# Ryzhuk OS — GitHub component reuse audit (2026-11-06)

**Target:** private, personal-use Ryzhuk OS. **Status:** source-level due diligence; no runtime integration has been validated by this audit. Source repositories and licenses must be checked again at the exact pinned commit before copying code.

## Decision rules

1. Extend the existing Ryzhuk OS Python services rather than importing a second orchestration platform.
2. Preference order: use existing Ryzhuk OS code → extract a small isolated upstream module → use a pinned external library → build a constrained adapter → defer.
3. Preserve notices, copyright headers, license texts, third-party notices and any applicable attribution. Private use does not erase license obligations. Upstream README is not a substitute for license audit; check transitive dependencies.
4. Gate each import with tests, isolated worktree, reproducible pinned version, rollback, performance and security review.
5. API subscriptions/authentication are not assumed to be interchangeable with direct model APIs. No provider calls, hosted services, paid CI or account access without explicit authorization.

## Existing architecture verified in Ryzhuk OS

| Existing project code | Found capability | Avoid duplicating |
|---|---|---|
| `ryzhuk_os/lead_agent.py`, `team_builder.py` | coordinator and dynamic role planning | CrewAI / AutoGen / LangGraph multi-agent orchestrators |
| `ryzhuk_os/work_orders.py`, `agent_message_bus.py` | durable task assignment and messaging | external task queues |
| `ryzhuk_os/durable.py`, `durable_worker.py` | retries, heartbeat/recovery concepts | wholesale LangGraph workflows |
| `ryzhuk_os/providers.py`, `cloud_bridge.py` | Anthropic, OpenAI-compatible, Ollama, optional LiteLLM, terminal/browser providers | second model router |
| `ryzhuk_os/telemetry.py` | OTLP JSON export without SDK | wholesale OpenTelemetry |
| `ryzhuk_os/mcp_server.py`, `connectors.py` | MCP-like JSON-RPC client and server | duplicate server; check modern MCP protocol compliance instead |
| `ryzhuk_os/memory_fabric.py`, `memory_index.py` | scoped memory and indexing | direct Mem0 memory replacement |
| `ryzhuk_os/sandbox.py`, `secure_tool_runtime.py` | optional Docker isolation and tool governance | entire E2B stack |
| `ryzhuk_os/observability_fabric.py`, `agent_observability.py` | event and correlation model | full Langfuse services |

**Security finding to handle before external untrusted code is enabled:** `sandbox.wrap(parts, cwd, strict=False)` falls back to non-Docker execution when Docker is unavailable. Integration of third-party executors must use strict isolation or an equally reviewed sandbox, with a fail-closed check; do not treat the fallback as equivalent containment. The current Docker mount is writable by default, so test filesystem boundaries and use an isolated worktree.

## Source-level shortlist — 18 repositories

Priority meanings: P0 first, P1 subsequent, P2 conditional, HOLD avoid until justified.

| Repository / upstream file examined | Potential useful feature | Integration strategy | Priority / reason | License / status |
|---|---|---|---|---|
| [OpenHands/software-agent-sdk](https://github.com/OpenHands/software-agent-sdk) — `openhands-tools/openhands/tools/file_editor/editor.py`, `utils/diff.py`, `terminal/impl.py`, `openhands-tools/pyproject.toml` | robust file editing, structured diffs, terminal lifecycle | **Extract carefully**: build adapter on existing tool gateway; try a tiny diff/file editing utility first; terminal executor depends on libtmux and other SDK internals | **P0**: directly reduces coding-agent tool work | MIT; latest tools package requires Python >=3.12 vs Ryzhuk OS >=3.10, and multiple dependencies; do NOT paste terminal impl into current runtime |
| [microsoft/project-telescope](https://github.com/microsoft/project-telescope) — `src/collectors/claude-code-jsonl/src/{parser,scanner,mapper}.rs` | read Claude Code JSONL incrementally with byte offsets, transform to telemetry | **Port compact reader** to Python with sanitized metadata; file-offset persistence; no log content sent externally | **P0**: verify whether CLI agents are working without polling complete transcript | MIT; **archived** experimental Rust repo; borrow approach, do not make runtime dependent on its service |
| [browser-use/browser-use](https://github.com/browser-use/browser-use) — `browser_use/browser/watchdogs/{security,crash}_watchdog.py` | domain allowlists, navigation blocking, tab crash/timeout detection | **Adapt small checks** to existing Playwright provider; implement URL policy pre-navigation and on redirects | **P0**: functional safety/reliability without new browser stack | MIT; browser-use as a whole brings large dependency graph, CDP, event bus; avoid whole import |
| [modelcontextprotocol/python-sdk](https://github.com/modelcontextprotocol/python-sdk) — `pyproject.toml`, `README.md` | spec-compliant transport, schema validation, interoperability | **Compatibility test + optional pinned SDK** rather than rewrite current MCP | **P1**: current custom server describes 2026-07-28 and one-shot HTTP; verify compatibility against official SDK | MIT; SDK >= Python 3.11; needs a compatible runtime/profile |
| [open-telemetry/opentelemetry-python-contrib](https://github.com/open-telemetry/opentelemetry-python-contrib) — `LICENSE` | spans for external libs | **Optional targeted instrumentation**, not global rewrite | **P1** if existing OTLP JSON exporter lacks required events | Apache-2.0; no need to deploy observability infrastructure |
| [langchain-ai/langgraph](https://github.com/langchain-ai/langgraph) — `libs/langgraph/langgraph/pregel/_loop.py`, `libs/checkpoint/langgraph/checkpoint/base/__init__.py` | checkpoints, interrupts, task replay, robust state transition | **Compare invariants and port isolated ideas/tests** rather than replace durable engine | **P1** only after current crash/restart acceptance is measured | MIT; graph loop has extensive langchain_core/checkpoint dependencies |
| [microsoft/agent-lightning](https://github.com/microsoft/agent-lightning) — `pyproject.toml`, `README.md` | real-agent rollout telemetry, evaluator/trainer | **Reuse evaluation/rollout patterns** later; no training service in v1 | **P2**: expensive experiments would distract from usable orchestration | MIT; >= Python 3.12; model training may require GPU/cloud |
| [pydantic/pydantic-ai](https://github.com/pydantic/pydantic-ai) — `pydantic_ai_slim/pydantic_ai/toolsets/function.py` | typed toolset validation and structured outputs | **Borrow schema-validation conventions** or use small dependency if objectively better than current contract validation | **P1** after work-order gates | MIT; importing function.py alone is not feasible without surrounding framework |
| [BerriAI/litellm](https://github.com/BerriAI/litellm) — root `LICENSE` | common LLM provider API | **Keep existing optional integration**, pin/test provider support | **P1** validation only; current `providers.py` already supports LiteLLM | mixed licenses: standard non-enterprise portions MIT; enterprise has separate terms |
| [mem0ai/mem0](https://github.com/mem0ai/mem0) — `mem0/memory/main.py`, `pyproject.toml` | memory deduplication/retrieval | **Evaluate a dedup/relevance algorithm**, avoid duplicate memory store | **P2**; `main.py` heavily coupled and large | Apache-2.0; optional embeddings/vector backends have costs |
| [qdrant/qdrant-client](https://github.com/qdrant/qdrant-client) — `pyproject.toml` | local/remote vector search | **Optional adapter**, never mandatory service | **P2** only if current search benchmarks justify | Apache-2.0; Python >=3.10; memory/index features already exist |
| [langfuse/langfuse](https://github.com/langfuse/langfuse) — `LICENSE` | observability UI, cost traces, evaluation | **Use existing OTLP export**, no copy of web UI/server | **HOLD** because large TypeScript deployment; mixed MIT/non-MIT enterprise paths | root non-enterprise MIT-like; `ee/` and specific paths separately licensed |
| [microsoft/autogen](https://github.com/microsoft/autogen) — `LICENSE` | agent conversation patterns | **Ideas only**; no second team orchestration | **HOLD** because current Lead Agent/MessageBus is canonical | GitHub root LICENSE currently CC-BY-4.0; audit code/third-party subtrees separately before copying |
| [crewAIInc/crewAI](https://github.com/crewAIInc/crewAI) | team templates and delegation | **Compare test patterns only** | **HOLD**: duplicate of Ryzhuk OS mission planner | MIT per repository metadata; code-level assessment still needed |
| [e2b-dev/e2b](https://github.com/e2b-dev/e2b) | remote isolated execution | **Benchmark as optional provider**, not embedded | **P2**: recurring hosted sandbox charges and external processing possible | Apache-2.0 per repository metadata; not necessary for local MVP |
| [openai/codex](https://github.com/openai/codex) | coding-agent CLI, session lifecycle | **Integrate via documented CLI + permission-gated process adapter**, not by copying Rust engine | **P0** if user authorizes real account session tests; subscription limits remain separate | Apache-2.0 per repository metadata |
| [anthropics/claude-code](https://github.com/anthropics/claude-code) | CLI sessions and structured outputs | **CLI/telemetry adapter only**; do not assume entire repo is permissively licensed or full source is available | **P1** only after permission to re-enable Claude; prior disable instruction still applies | no root LICENSE retrieved; do not copy code without file-specific permission |
| [microsoft/playwright-python](https://github.com/microsoft/playwright-python) | browser automation | **Keep existing optional Playwright dependency**, add reliability and policy checks | **P1** validation only; do not build redundant automation engine | verify license at selected pinned commit |

## Exact source files for first integration spikes

1. **Claude session reader (read-only, no secrets):**
   - Telescope `src/collectors/claude-code-jsonl/src/scanner.rs` reads `~/.claude/projects/*/` JSONL with per-file byte offsets.
   - `parser.rs` uses typed event envelopes; `mapper.rs` maps into canonical event types.
   - New Ryzhuk OS adapter should emit *only safe metadata* (timestamp, session/task ID, event type, tool name, status, token counters when provided). Redact arguments, prompts, file contents, secrets, user messages. Persist offsets per source. Ensure log rotation/truncation and partial lines cannot duplicate events.
   - **No Claude process launched**, collector reads local logs only after permission and explicit local configuration.
2. **Browser navigation security:** browser-use `browser_use/browser/watchdogs/security_watchdog.py` intercepts navigation and redirects; `crash_watchdog.py` monitors crashes/requests. Add to existing Playwright provider: validated domain allowlist, block private/loopback/metadata network targets unless explicitly approved, redirects checked on every hop, bounded timeout and isolated profile. Check actual user requirements for localhost before restricting local development.
3. **File editor utilities:** OpenHands `openhands-tools/openhands/tools/file_editor/utils/diff.py` provides structured groups; `editor.py` handles multiple edit cases. Adapt minimal deterministic edit/diff utility in current code. Require workspace-root confinement, file locks, optimistic SHA check, atomic write, patch preview, undo; never expose unrestricted terminal exec through editor.
4. **MCP compliance:** compare `ryzhuk_os/mcp_server.py` and `connectors.py` against official SDK initialization / tool call / errors and transports; add protocol smoke tests before replacing anything.

## Acceptance gates for every actual integration

- Record exact upstream URL + git SHA, license and NOTICE, imported files and SHA, source-to-target mapping, known transitive dependencies.
- Tests: expected path, permission denied, cancellation, timeout, duplicates/restarts, missing dependencies and fail-closed security.
- Compare baseline and modified runtime on CPU/RAM/startup/import time, token usage and recurring cloud/API spend.
- Zero unapproved credential transmission, remote cloud use, paid API access or change to production.
- PR stays draft until project quality gate passes and end-to-end functionality is demonstrated.

## Ordered work items

**RZ-REUSE-01 (P0):** implement and test isolated incremental JSONL metadata collector inspired by Telescope. Never run Claude, only read configured logs in read-only mode. Ship a rollback flag.

**RZ-REUSE-02 (P0):** implement browser navigation allowlist/redirect precheck tests inspired by browser-use; preserve local-dev UX via explicit opt-in localhost.

**RZ-REUSE-03 (P0):** build deterministic file editor/diff adapter derived from OpenHands patterns; test path traversal/symlinks/concurrent edits and rollback.

**RZ-REUSE-04 (P1):** official MCP SDK interoperability suite against existing Ryzhuk OS server; only replace code proven incompatible.

**RZ-REUSE-05 (P1):** evaluate real Codex CLI session adapter with controlled local smoke and cost/permissions reporting; do not activate Claude unless newly approved.

**RZ-REUSE-06 (P1):** enforce strict sandbox for third-party or untrusted executors; require isolated worktree, proper network/filesystem gating.

**RZ-REUSE-07 (P2):** evaluate Mem0/Qdrant/Agent Lightning on measured retrieval and evaluation problems, not speculation.

**No code from third-party projects was copied in this audit.** The first implementation PR should be narrow, separately testable, and reversible.
