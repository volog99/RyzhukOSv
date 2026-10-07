"""Company Blueprint canonico di RyzhukOS.

Definisce Direzione + quattro uffici come configurazione tipizzata e senza segreti.
Non crea agenti permanenti: ruoli e capability sono template da istanziare solo
quando un Work Order lo richiede.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from .permissions import BY_KEY, OFF, Capability


@dataclass(frozen=True)
class RoleTemplate:
    key: str
    office: str
    title: str
    capabilities: tuple[str, ...] = ()
    prompt_version: str = "1.0"


@dataclass(frozen=True)
class OfficeBlueprint:
    key: str
    name: str
    roles: tuple[RoleTemplate, ...]


def _role(office: str, key: str, title: str, *capabilities: str) -> RoleTemplate:
    return RoleTemplate(key, office, title, tuple(capabilities))


DIRECTION_ROLES: Final = (
    _role("direction", "portfolio_director", "Portfolio Director"),
    _role(
        "direction",
        "solution_architect",
        "Solution Architect",
        "conoscenza",
        "indice_codice",
    ),
    _role(
        "direction",
        "project_governor",
        "Project Governor",
        "conoscenza",
        "missioni",
        "compiti",
    ),
    _role("direction", "risk_officer", "Risk Officer", "conoscenza"),
    _role("direction", "release_authority", "Release Authority", "conoscenza"),
)

WEB_ROLES: Final = (
    _role(
        "web",
        "web_office_lead",
        "Web Office Lead",
        "conoscenza",
        "indice_codice",
        "compiti",
    ),
    _role(
        "web",
        "web_solution_architect",
        "Solution Architect",
        "conoscenza",
        "indice_codice",
    ),
    _role(
        "web",
        "frontend_ui_engineer",
        "Frontend/UI Engineer",
        "indice_codice",
        "codice",
        "comandi",
    ),
    _role(
        "web",
        "backend_systems_engineer",
        "Backend & Systems Engineer",
        "indice_codice",
        "codice",
        "comandi",
    ),
    _role(
        "web",
        "integration_api_engineer",
        "Integration/API Engineer",
        "indice_codice",
        "codice",
        "connettori",
    ),
    _role(
        "web",
        "ecommerce_payments_specialist",
        "E-commerce & Payments Specialist",
        "conoscenza",
    ),
    _role(
        "web",
        "devops_platform_engineer",
        "DevOps/Platform Engineer",
        "indice_codice",
        "codice",
        "comandi",
    ),
    _role("web", "sdet_qa_engineer", "SDET/QA Engineer", "indice_codice", "comandi"),
    _role("web", "appsec_engineer", "AppSec Engineer", "indice_codice", "comandi"),
    _role(
        "web",
        "performance_specialist",
        "Performance/Core Web Vitals Specialist",
        "indice_codice",
    ),
    _role(
        "web", "accessibility_specialist", "Accessibility Specialist", "indice_codice"
    ),
    _role(
        "web", "migration_specialist", "Migration Specialist", "indice_codice", "codice"
    ),
    _role(
        "web",
        "independent_code_reviewer",
        "Independent Code Reviewer",
        "indice_codice",
        "conoscenza",
    ),
)

DESIGN_ROLES: Final = (
    _role(
        "design", "creative_design_director", "Creative/Design Director", "conoscenza"
    ),
    _role("design", "ux_researcher", "UX Researcher", "conoscenza"),
    _role("design", "information_architect", "Information Architect", "conoscenza"),
    _role("design", "product_designer", "Product Designer", "conoscenza"),
    _role(
        "design", "design_system_engineer", "Design System Engineer", "indice_codice"
    ),
    _role("design", "visual_brand_designer", "Visual/Brand Designer", "conoscenza"),
    _role("design", "motion_designer", "Motion Designer", "conoscenza"),
    _role(
        "design",
        "image_production_specialist",
        "Image Production Specialist",
        "conoscenza",
    ),
    _role(
        "design",
        "design_accessibility_reviewer",
        "Design Accessibility Reviewer",
        "conoscenza",
    ),
    _role(
        "design",
        "independent_visual_qa_reviewer",
        "Independent Visual QA Reviewer",
        "conoscenza",
    ),
)

STRATEGY_ROLES: Final = (
    _role("strategy", "strategy_director", "Strategy Director", "conoscenza"),
    _role(
        "strategy",
        "market_competitor_researcher",
        "Market & Competitor Researcher",
        "conoscenza",
    ),
    _role(
        "strategy",
        "positioning_offer_strategist",
        "Positioning/Offer Strategist",
        "conoscenza",
    ),
    _role(
        "strategy",
        "technical_seo_specialist",
        "Technical SEO Specialist",
        "conoscenza",
        "indice_codice",
    ),
    _role("strategy", "content_seo_specialist", "Content SEO Specialist", "conoscenza"),
    _role(
        "strategy",
        "analytics_measurement_specialist",
        "Analytics & Measurement Specialist",
        "conoscenza",
    ),
    _role("strategy", "cro_specialist", "CRO Specialist", "conoscenza"),
    _role(
        "strategy",
        "growth_experiment_designer",
        "Growth Experiment Designer",
        "conoscenza",
    ),
    _role(
        "strategy", "privacy_consent_analyst", "Privacy/Consent Analyst", "conoscenza"
    ),
    _role(
        "strategy",
        "independent_strategy_reviewer",
        "Independent Strategy Reviewer",
        "conoscenza",
    ),
)

CONTENT_ROLES: Final = (
    _role("content", "content_director", "Content Director", "conoscenza"),
    _role("content", "content_strategist", "Content Strategist", "conoscenza"),
    _role("content", "ux_writer", "UX Writer", "conoscenza"),
    _role("content", "conversion_copywriter", "Conversion Copywriter", "conoscenza"),
    _role("content", "seo_writer", "SEO Writer", "conoscenza"),
    _role("content", "technical_writer", "Technical Writer", "conoscenza"),
    _role("content", "editor", "Editor", "conoscenza"),
    _role("content", "fact_checker", "Fact Checker", "conoscenza"),
    _role(
        "content", "localization_specialist", "Localization Specialist", "conoscenza"
    ),
    _role(
        "content",
        "independent_editorial_reviewer",
        "Independent Editorial Reviewer",
        "conoscenza",
    ),
)

BLUEPRINT: Final = (
    OfficeBlueprint("direction", "Direzione", DIRECTION_ROLES),
    OfficeBlueprint("web", "Sviluppo Web", WEB_ROLES),
    OfficeBlueprint("design", "Design e Grafica", DESIGN_ROLES),
    OfficeBlueprint("strategy", "Strategia Digitale", STRATEGY_ROLES),
    OfficeBlueprint("content", "Copywriting e Contenuti", CONTENT_ROLES),
)

ROLES_BY_KEY: Final = {role.key: role for office in BLUEPRINT for role in office.roles}
OFFICES_BY_KEY: Final = {office.key: office for office in BLUEPRINT}


def validate_blueprint() -> tuple[str, ...]:
    """Valida il blueprint senza scrivere stato o creare agenti."""
    errors: list[str] = []
    if len(BLUEPRINT) != 5:
        errors.append("il blueprint deve avere Direzione + quattro uffici")
    if len(ROLES_BY_KEY) != sum(len(o.roles) for o in BLUEPRINT):
        errors.append("ruoli duplicati")
    for office in BLUEPRINT:
        if not office.roles:
            errors.append("ufficio senza ruoli: " + office.key)
        for role in office.roles:
            for capability in role.capabilities:
                definition: Capability | None = BY_KEY.get(capability)
                if definition is None:
                    errors.append(f"capability sconosciuta: {
                            role.key}:{capability}")
                elif definition.default == OFF and capability not in {
                    "codice",
                    "comandi",
                }:
                    # Capability non predefinita ON resta una capability richiesta,
                    # non viene implicitamente abilitata dal blueprint.
                    pass
    return tuple(errors)


def blueprint_snapshot() -> dict:
    """Esporta il blueprint per Control Center/API senza prompt o segreti."""
    return {
        "version": "1.0",
        "offices": [
            {
                "key": office.key,
                "name": office.name,
                "roles": [
                    {
                        "key": role.key,
                        "title": role.title,
                        "capabilities": list(role.capabilities),
                        "promptVersion": role.prompt_version,
                    }
                    for role in office.roles
                ],
            }
            for office in BLUEPRINT
        ],
    }
