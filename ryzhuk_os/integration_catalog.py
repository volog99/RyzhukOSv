"""Catalogo unificato di connettori, plugin e librerie di skill.

Il catalogo non installa né abilita automaticamente codice di terze parti.
Discovery, verifica licenza, security scan, quarantena e lease restano obbligatori.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class IntegrationLevel(IntEnum):
    BASE = 1
    STANDARD = 2
    ADVANCED = 3
    PRIVILEGED = 4


@dataclass(frozen=True)
class IntegrationDefinition:
    id: str
    name: str
    category: str
    level: IntegrationLevel
    transport: str
    auth: str
    description: str
    tags: tuple[str, ...] = ()


INTEGRATIONS: tuple[IntegrationDefinition, ...] = (
    IntegrationDefinition(
        "filesystem",
        "Filesystem",
        "connector",
        IntegrationLevel.BASE,
        "stdio",
        "local",
        "Workspace files",
        ("files",),
    ),
    IntegrationDefinition(
        "shell",
        "Shell",
        "connector",
        IntegrationLevel.BASE,
        "local",
        "lease",
        "Sandboxed commands",
        ("execution",),
    ),
    IntegrationDefinition(
        "http",
        "HTTP APIs",
        "connector",
        IntegrationLevel.BASE,
        "http",
        "token/oauth",
        "Generic HTTP APIs",
        ("api",),
    ),
    IntegrationDefinition(
        "git",
        "Git",
        "connector",
        IntegrationLevel.STANDARD,
        "local",
        "local",
        "Version control",
        ("code",),
    ),
    IntegrationDefinition(
        "github",
        "GitHub",
        "connector",
        IntegrationLevel.STANDARD,
        "mcp/api",
        "oauth/token",
        "Repos, issues, PRs and actions",
        ("code", "devops"),
    ),
    IntegrationDefinition(
        "gitlab",
        "GitLab",
        "connector",
        IntegrationLevel.STANDARD,
        "mcp/api",
        "oauth/token",
        "Repos and CI/CD",
        ("code", "devops"),
    ),
    IntegrationDefinition(
        "slack",
        "Slack",
        "connector",
        IntegrationLevel.STANDARD,
        "mcp/api",
        "oauth",
        "Messages and workspace",
        ("communication",),
    ),
    IntegrationDefinition(
        "discord",
        "Discord",
        "connector",
        IntegrationLevel.STANDARD,
        "mcp/api",
        "oauth/bot",
        "Servers and messages",
        ("communication",),
    ),
    IntegrationDefinition(
        "gmail",
        "Gmail",
        "connector",
        IntegrationLevel.STANDARD,
        "mcp/api",
        "oauth",
        "Email",
        ("email",),
    ),
    IntegrationDefinition(
        "calendar",
        "Calendar",
        "connector",
        IntegrationLevel.STANDARD,
        "mcp/api",
        "oauth",
        "Calendar and scheduling",
        ("calendar",),
    ),
    IntegrationDefinition(
        "drive",
        "Cloud Drive",
        "connector",
        IntegrationLevel.STANDARD,
        "mcp/api",
        "oauth",
        "Cloud files",
        ("files",),
    ),
    IntegrationDefinition(
        "notion",
        "Notion",
        "connector",
        IntegrationLevel.STANDARD,
        "mcp/api",
        "oauth/token",
        "Knowledge workspace",
        ("knowledge",),
    ),
    IntegrationDefinition(
        "linear",
        "Linear",
        "connector",
        IntegrationLevel.STANDARD,
        "mcp/api",
        "oauth/token",
        "Project management",
        ("project",),
    ),
    IntegrationDefinition(
        "jira",
        "Jira",
        "connector",
        IntegrationLevel.STANDARD,
        "mcp/api",
        "oauth/token",
        "Project management",
        ("project",),
    ),
    IntegrationDefinition(
        "browser",
        "Browser automation",
        "plugin",
        IntegrationLevel.ADVANCED,
        "MCP/local",
        "session",
        "Web navigation and testing",
        ("browser", "testing"),
    ),
    IntegrationDefinition(
        "databases",
        "SQL databases",
        "connector",
        IntegrationLevel.ADVANCED,
        "driver/MCP",
        "secret",
        "Scoped database operations",
        ("database",),
    ),
    IntegrationDefinition(
        "docker",
        "Docker",
        "connector",
        IntegrationLevel.ADVANCED,
        "local/API",
        "lease",
        "Container builds and lifecycle",
        ("infrastructure",),
    ),
    IntegrationDefinition(
        "kubernetes",
        "Kubernetes",
        "connector",
        IntegrationLevel.ADVANCED,
        "stdio/http",
        "identity",
        "Cluster operations",
        ("infrastructure",),
    ),
    IntegrationDefinition(
        "cloudflare",
        "Cloudflare",
        "connector",
        IntegrationLevel.ADVANCED,
        "API",
        "API token",
        "DNS, zones and edge",
        ("infrastructure", "dns"),
    ),
    IntegrationDefinition(
        "hetzner",
        "Hetzner",
        "connector",
        IntegrationLevel.ADVANCED,
        "API",
        "API token",
        "Servers and infrastructure",
        ("infrastructure",),
    ),
    IntegrationDefinition(
        "remote-runtime",
        "Remote runtime",
        "plugin",
        IntegrationLevel.PRIVILEGED,
        "SSH/API",
        "workload identity",
        "Remote worker execution",
        ("execution", "cloud"),
    ),
)


@dataclass(frozen=True)
class OnlineSkillLibrary:
    id: str
    name: str
    url: str
    kind: str
    trust: str
    license_rule: str


ONLINE_SKILL_LIBRARIES: tuple[OnlineSkillLibrary, ...] = (
    OnlineSkillLibrary(
        "mcp-registry",
        "Official MCP Registry",
        "https://registry.modelcontextprotocol.io/",
        "MCP servers",
        "discovery source; each package is independently reviewed",
        "verify upstream license before use",
    ),
    OnlineSkillLibrary(
        "mcp-servers",
        "MCP reference servers",
        "https://github.com/modelcontextprotocol/servers",
        "MCP implementations",
        "reference source, not blanket production trust",
        "honour repository/per-server license notices",
    ),
    OnlineSkillLibrary(
        "github",
        "GitHub repositories",
        "https://github.com/",
        "skills, plugins and MCP",
        "untrusted until scan and review",
        "accept only compatible licenses",
    ),
)


def integrations(
    level: IntegrationLevel | None = None,
) -> tuple[IntegrationDefinition, ...]:
    if level is None:
        return INTEGRATIONS
    return tuple(item for item in INTEGRATIONS if item.level <= level)


def find_integration(integration_id: str) -> IntegrationDefinition | None:
    wanted = integration_id.strip().lower()
    return next((item for item in INTEGRATIONS if item.id == wanted), None)


def online_skill_libraries() -> tuple[OnlineSkillLibrary, ...]:
    return ONLINE_SKILL_LIBRARIES
