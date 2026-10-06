# RyzhukOS — Multi-Mode Runtime Architecture

RyzhukOS is designed to operate in multiple modes. Adding the Hetzner staging/production
layout does not remove the existing local-first or cloud-bridge architecture.

## Supported modes

| Mode | Primary target | Code changes | Code execution | Cloud adapters | Production deploy |
|---|---|---:|---:|---:|---:|
| `local_api` | local machine | yes | yes | no | never implicit |
| `staging` | Hetzner staging | yes | yes | optional | never implicit |
| `production` | Hetzner production | no | no | no | read-only |
| `hybrid` | local/staging + cloud | yes | yes | yes | never implicit |
| `cloud` | cloud workers | yes | yes | yes | never implicit |

The profile is selected with `RYZHUKOS_EXECUTION_MODE`. Default is `local_api`.

## Recommended RyzhukAI.net deployment

- **Hetzner STAGING**: RyzhukOS control/orchestration, API agents, workspace, builds,
  tests, review and release candidates.
- **Hetzner PRODUCTION**: finished RyzhukAI.net only. Agents have no direct mutation
  or execution rights there.
- **Cloudflare**: DNS, TLS/proxy and traffic routing.
- **API agents**: model execution through provider APIs; no GPU is required.
- **Existing Cloud Bridge**: remains available for future PostgreSQL, Redis, Vault,
  LiteLLM, workload identity and cloud queues. It is disabled by default.
- **Existing release gate**: production deployment remains an explicit, governed
  release action; it is never granted merely by selecting a runtime mode.

## Why this is additive

The new execution profile is a policy layer, not a replacement for existing modules.
It does not delete or bypass WorkOrders, Director, permissions, review, release gate,
audit, recovery, secure tool runtime, or the Cloud Bridge.

A future environment can therefore move from:

`local_api -> staging -> production`

or use:

`local_api -> hybrid/cloud`

without redesigning the core system.

## Security boundary

Production is deliberately read-only from the agent perspective. A production release
must pass the existing review/approval/release controls. Invalid runtime modes fail
closed.

## Cost

No new infrastructure is required by this architecture. The two existing Hetzner
servers and Cloudflare can be used as already owned infrastructure. The variable cost
is primarily AI API consumption. Cloud Bridge services remain optional future costs.

One-time software change: **€0**.
Additional monthly infrastructure: **€0**.
