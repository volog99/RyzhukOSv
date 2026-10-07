# MiroFish Tool

Ryzhuk OS integrates [MiroFish](https://github.com/xion516/MiroFish) as an
external scenario-simulation capability.

MiroFish is an AGPL-3.0 multi-agent simulation engine. Ryzhuk OS therefore uses
an API adapter rather than copying or embedding MiroFish source code.

## Configuration

```bash
export MIROFISH_BASE_URL="http://127.0.0.1:5001"
export MIROFISH_API_KEY="..."                 # optional for local deployments
export RYZHUK_MIROFISH_MAX_ROUNDS="40"       # hard upper bound
```

The research specialist is the first role authorized to request the
`mirofish` tool. The MiroFish skill itself never grants permissions; the
agent's explicit tool allowlist remains authoritative.

## Operations

The adapter currently exposes:

- create a simulation
- start a simulation
- read simulation status
- list simulations
- generate a report

Simulation rounds are bounded before the request reaches MiroFish.

## Intended use

MiroFish is useful for structured "what-if" analysis, scenario rehearsal,
multi-agent social dynamics and alternative trajectory exploration. Results are
evidence for the Lead Agent, not autonomous product decisions.

A typical Ryzhuk OS workflow is:

```text
Lead
  -> Research Specialist
      -> MiroFish
          -> scenario simulation
          -> simulation state
          -> report
      -> structured result/artifact
  -> Lead evaluates evidence
  -> Dynamic Workflow decides next Work Order
```

The adapter does not share the global conversation with MiroFish and does not
give MiroFish access to Ryzhuk OS repository, terminal, secrets or unrelated
agent context.
