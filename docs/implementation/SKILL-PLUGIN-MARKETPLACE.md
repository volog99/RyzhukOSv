# Skill & Plugin Marketplace Manager

RyzhukOS can discover reusable skills, MCP servers and plugins from online sources, but third-party code is never trusted merely because it was discovered.

Lifecycle:

discover → quarantine → verify license/security → approve → install → test/use → update → quarantine again → disable/remove

Every package has a manifest containing source, version, checksum, license, dependencies, capabilities and permissions.

## Security rules

- Discovery never installs code.
- Missing or incompatible license blocks installation.
- Failed security verification blocks installation.
- Every update returns the package to quarantine.
- Explicit approval is required before installation.
- Installed packages can be disabled and removed.
- Audit history is retained by the manager.
- Credentials are never stored in package manifests.

## Integration with existing RyzhukOS

This manager complements, rather than replaces, the existing MCP client, capability registry and quarantine/lease model, secure tool runtime, permissions and Governor, audit ledger, review/release gates, and local skill loader.

The next integration step is to connect the manager to the existing server/UI so an operator can search, inspect, approve and manage packages without bypassing governance.

## Cost

Software: €0. No new infrastructure is required by this manager.
