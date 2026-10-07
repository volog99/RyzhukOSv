# Agent Skill Catalog and Dynamic Skill Loading

Ryzhuk OS treats capabilities, skills and tools as separate layers.

- Capability: what an agent can accomplish.
- Skill: the repeatable procedure/instructions used to accomplish it.
- Tool: the execution surface used by the skill.
- Work Order: the scope and acceptance contract.
- Lead Agent: decides which specialist and which skills are activated.

## Core rule: load skills on demand

Agents do not receive the whole catalog. The Lead selects a specialist from AgentSpec, then the execution layer resolves only the skills relevant to the current Work Order. This preserves the long-running/token-efficiency design.

The catalog in ryzhuk_os/skill_catalog.py is metadata and routing information. It deliberately does not vendor third-party skill code into Ryzhuk OS.

## Initial role map

| Agent | Primary skills | Tools |
|---|---|---|
| Prompt Architect | prompt-engineering, context-engineering, task-decomposition | Context Broker, Message Bus |
| Code Specialist | task-execution, code-standards, test-writing, debugging, git-workflow, Playwright E2E | repository, terminal, test runner, Playwright |
| Independent Reviewer | code-review, security-review, quality-gates, dependency-audit, accessibility-review | static analysis, security scanners |
| Research Specialist | deep-research, repository-research, source-validation | web/repository search |
| Architecture Specialist | application-architecture, API design, graph-engineering, dynamic-workflow | repository, architecture graph |

## Conditional specialist skills

**img2threejs** is activated only for image-to-3D/procedural Three.js work. The upstream project describes it as an Apache-2.0, quality-gated, token-efficient image-to-3D agent skill. citeturn0search1

**Playwright** is activated for browser automation, E2E, tracing, sessions, storage state, test generation and healing. The official Playwright skill documentation describes these as discoverable agent skills. citeturn0search8

**Impeccable** is activated for frontend/UI work. Its upstream project provides design commands, deterministic visual detectors and browser/live iteration; the upstream repository is Apache-2.0. citeturn0search5

## Additional catalog coverage

The research pass also identified reusable patterns for:

- code review and feedback;
- behavior-first testing;
- debugging/error recovery;
- dependency and supply-chain audits;
- security architecture and threat modeling;
- AI/ML engineering;
- application architecture;
- Git/versioning and CI/CD;
- accessibility;
- deep research and source validation.

The catalog records provenance rather than blindly copying these repositories. Third-party skill installation must pass license and security/prompt-injection checks before becoming executable project content.

## Skill selection algorithm

1. Match Work Order capabilities to skill capabilities.
2. Add role-mandated skills.
3. Add conditional skills whose trigger matches the Work Order.
4. Enforce permission/tool compatibility.
5. Load only the selected skill instructions.
6. Cache the resolved skill set by Work Order + skill versions.
7. Record skill provenance in mission telemetry.
8. Re-resolve only when the Work Order, skill version or relevant project state changes.

## Security boundary

A third-party SKILL.md is untrusted input until inspected. A skill must not silently:

- install arbitrary dependencies;
- access secrets outside its permission scope;
- alter repository policy;
- expand tool permissions;
- exfiltrate context;
- execute hidden persistence hooks.

For future installers, the required pipeline is:

discover -> license check -> source inspection -> prompt-injection check -> permission review -> sandbox test -> register version -> enable

## Future expansion

The registry is generic so more specialists can be added without changing the orchestration protocol: database, SRE, mobile, data science, FinOps, legal/compliance, accessibility, performance, observability and release engineering can all become conditional skills.