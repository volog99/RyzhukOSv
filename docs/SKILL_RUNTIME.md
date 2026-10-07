# Skill, tool and model runtime

The runtime resolves three things for each Work Order:

1. **Skills**: selected by the role and bounded trigger matching.
2. **Tools**: selected by skill hints, then intersected with the tools explicitly
   granted to the AgentSpec.
3. **Model capability**: a skill may recommend a capability alias, but the
   existing model router still enforces provider readiness, cost, privacy,
   risk and budget policy.

A skill can therefore **never escalate permissions**. For example,
`playwright-e2e` can request the Playwright tool, but an agent without
`playwright` in its AgentSpec receives no browser tool.

Model aliases are recommendations, not provider selections. The Model Gateway
and `route()` remain authoritative for the final provider/model decision.

## Lifecycle

```text
Work Order
   |
   v
role skills + trigger matching
   |
   v
SkillRuntimeSelection
   |              |
   |              +--> tools = skill hints ∩ AgentSpec.tools
   |
   +--> model alias recommendation
                |
                v
         existing model router
                |
                v
       provider/model decision
```

This keeps skill activation cheap and deterministic while preserving the
central security/cost boundary.
