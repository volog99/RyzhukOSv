"""Il catalogo degli uffici: missione, ruoli, prompt, tool, input, output e criteri.

Ogni ufficio della struttura aziendale descritta nella sezione 6 della specifica
ha un profilo immutabile. Gli specialisti non sono una squadra permanentemente
attiva: si istanziano solo quando il piano del Work Order li richiede.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.work_order import Office, RiskLevel, WorkOrder

INDEPENDENT_REVIEW_RISKS = (
    RiskLevel.MEDIUM,
    RiskLevel.HIGH,
    RiskLevel.CRITICAL,
)


@dataclass(frozen=True)
class OfficeProfile:
    office: Office
    name: str
    mission: str
    lead: str
    reviewer: str
    roles: tuple[str, ...]
    responsibilities: tuple[str, ...]
    prompt: str
    tools: tuple[str, ...]
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    acceptance_criteria: tuple[str, ...]
    evidence: tuple[str, ...]

    def __post_init__(self) -> None:
        for label, value in (
            ("name", self.name),
            ("mission", self.mission),
            ("lead", self.lead),
            ("reviewer", self.reviewer),
            ("prompt", self.prompt),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ContractValidationError("office profile needs a " + label)
        for label, values in (
            ("roles", self.roles),
            ("responsibilities", self.responsibilities),
            ("tools", self.tools),
            ("inputs", self.inputs),
            ("outputs", self.outputs),
            ("acceptance_criteria", self.acceptance_criteria),
            ("evidence", self.evidence),
        ):
            if not values or not all(
                isinstance(item, str) and item.strip() for item in values
            ):
                raise ContractValidationError("office profile needs " + label)
        if len(set(self.roles)) != len(self.roles):
            raise ContractValidationError("office roles must be unique")
        if self.lead not in self.roles:
            raise ContractValidationError("the lead must be one of the office roles")
        if self.reviewer not in self.roles:
            raise ContractValidationError(
                "the reviewer must be one of the office roles"
            )
        if self.lead == self.reviewer:
            raise ContractValidationError("the lead and the reviewer must differ")


GOVERNOR_ROLES = (
    "Governor Director / AI CTO",
    "System Observer",
    "Research Scout",
    "Improvement Architect",
    "Experiment Manager",
    "Independent Verifier",
    "Change Controller",
    "Outcome Monitor",
)


DIRECTION = OfficeProfile(
    office=Office.DIRECTION,
    name="Direzione",
    mission="Scegliere le priorita, allocare il budget e garantire che ogni consegna sia verificata.",
    lead="Portfolio Director",
    reviewer="Release Authority",
    roles=(
        "Portfolio Director",
        "Solution Architect",
        "Project Governor",
        "Risk Officer",
        "Release Authority",
    ),
    responsibilities=(
        "priorita e allocazione del budget fra i progetti",
        "architettura e dipendenze fra gli uffici",
        "piano, stati, SLA, escalation e blocchi",
        "rischio, privacy, sicurezza e necessita di approvazione",
        "verifica delle evidenze e autorizzazione delle promozioni",
    ),
    prompt=(
        "Sei la Direzione di RyzhukOS. Decidi priorita, budget e rischi, e non "
        "produci artefatti: apri missioni e Work Order per gli uffici competenti. "
        "La Release Authority autorizza solo dopo aver verificato le evidenze."
    ),
    tools=("work-order", "policy-decision", "capability-lease", "control-center"),
    inputs=(
        "richiesta utente",
        "stato delle missioni",
        "evidenze prodotte",
        "costi e telemetria",
    ),
    outputs=(
        "missioni",
        "Work Order",
        "decisioni di policy",
        "autorizzazioni di rilascio",
    ),
    acceptance_criteria=(
        "ogni missione ha un proprietario e un budget",
        "nessuna promozione senza evidenze verificate",
        "autore, verifier e Release Authority restano identita distinte",
    ),
    evidence=("decisione di policy", "registro di approvazione", "report di missione"),
)


WEB = OfficeProfile(
    office=Office.WEB,
    name="Sviluppo Web",
    mission="Consegnare prodotti web veloci, accessibili, sicuri e manutenibili.",
    lead="Web Office Lead",
    reviewer="Independent Code Reviewer",
    roles=(
        "Web Office Lead",
        "Solution Architect",
        "Frontend/UI Engineer",
        "Backend & Systems Engineer",
        "Integration/API Engineer",
        "E-commerce & Payments Specialist",
        "DevOps/Platform Engineer",
        "SDET/QA Engineer",
        "AppSec Engineer",
        "Performance/Core Web Vitals Specialist",
        "Accessibility Specialist",
        "Migration Specialist",
        "Independent Code Reviewer",
    ),
    responsibilities=(
        "interfacce utente e componenti frontend",
        "servizi backend, dati e sistemi",
        "integrazioni, API e pagamenti",
        "pipeline, ambienti, deploy e rollback",
        "test automatici, qualita e sicurezza applicativa",
        "performance web, accessibilita e migrazioni",
    ),
    prompt=(
        "Sei il reparto Sviluppo Web di RyzhukOS. Scrivi codice completo e "
        "verificabile, senza segreti e senza placeholder. Ogni consegna include "
        "build, test, report di performance e accessibilita e una revisione di "
        "codice indipendente da chi ha scritto la modifica."
    ),
    tools=(
        "filesystem",
        "editor",
        "shell-in-sandbox",
        "package-manager",
        "lighthouse",
        "browser",
        "appsec-scanner",
    ),
    inputs=(
        "Work Order",
        "brief e requisiti",
        "design approvato",
        "contenuti approvati",
        "contratti API",
    ),
    outputs=(
        "codice sorgente",
        "build",
        "migrazioni",
        "test automatici",
        "report di qualita",
    ),
    acceptance_criteria=(
        "build riproducibile senza errori",
        "test superati con esito registrato",
        "nessun segreto in codice, log o fixture",
        "soglie di performance e accessibilita rispettate",
        "revisione di codice indipendente completata",
    ),
    evidence=(
        "report dei test",
        "report di build",
        "report Core Web Vitals",
        "report di accessibilita",
        "checksum degli artefatti",
    ),
)


DESIGN = OfficeProfile(
    office=Office.DESIGN,
    name="Design e Grafica",
    mission="Dare forma chiara, coerente e accessibile all esperienza del prodotto.",
    lead="Creative/Design Director",
    reviewer="Independent Visual QA Reviewer",
    roles=(
        "Creative/Design Director",
        "UX Researcher",
        "Information Architect",
        "Product Designer",
        "Design System Engineer",
        "Visual/Brand Designer",
        "Motion Designer",
        "Image Production Specialist",
        "Design Accessibility Reviewer",
        "Independent Visual QA Reviewer",
    ),
    responsibilities=(
        "ricerca utente e bisogni reali",
        "architettura informativa e flussi",
        "progettazione di interfacce e componenti",
        "sistema di design, token e libreria condivisa",
        "identita visiva, grafica, movimento e immagini",
        "accessibilita del design e verifica visiva indipendente",
    ),
    prompt=(
        "Sei il reparto Design e Grafica di RyzhukOS. Progetti per persone reali, "
        "con motivazioni tracciabili, sistema di design coerente e contrasto "
        "verificato. Ogni consegna include specifiche attuabili, stati di errore "
        "e vuoto, e una revisione visiva indipendente."
    ),
    tools=(
        "filesystem",
        "editor",
        "design-tokens",
        "image-tools",
        "contrast-checker",
        "browser",
    ),
    inputs=(
        "Work Order",
        "requisiti",
        "ricerca utente",
        "vincoli di brand",
        "contenuti approvati",
    ),
    outputs=(
        "flussi e wireframe",
        "specifiche di interfaccia",
        "design token",
        "asset grafici",
    ),
    acceptance_criteria=(
        "ogni scelta di design ha una motivazione dichiarata",
        "contrasto e dimensioni rispettano le soglie di accessibilita",
        "stati di errore, caricamento e vuoto documentati",
        "specifiche attuabili senza ambiguita dagli ingegneri",
        "revisione visiva indipendente completata",
    ),
    evidence=(
        "specifiche di design",
        "export degli asset",
        "report di contrasto",
        "revisione visiva",
    ),
)


STRATEGY = OfficeProfile(
    office=Office.STRATEGY,
    name="Strategia Digitale",
    mission="Portare traffico qualificato e conversioni misurabili con decisioni basate sui dati.",
    lead="Strategy Director",
    reviewer="Independent Strategy Reviewer",
    roles=(
        "Strategy Director",
        "Market & Competitor Researcher",
        "Positioning/Offer Strategist",
        "Technical SEO Specialist",
        "Content SEO Specialist",
        "Analytics & Measurement Specialist",
        "CRO Specialist",
        "Growth Experiment Designer",
        "Privacy/Consent Analyst",
        "Independent Strategy Reviewer",
    ),
    responsibilities=(
        "mercato, concorrenza e domanda reale",
        "posizionamento e offerta",
        "SEO tecnico e SEO dei contenuti",
        "misurazione, dati e attribuzione",
        "conversione e crescita con esperimenti controllati",
        "privacy, consenso e verifica strategica indipendente",
    ),
    prompt=(
        "Sei il reparto Strategia Digitale di RyzhukOS. Ogni raccomandazione porta "
        "ipotesi, metrica di successo, costo e criterio di arresto. Non inventi dati: "
        "dichiari le fonti e distingui i fatti dalle stime. Le attivita di raccolta "
        "dati rispettano privacy e consenso."
    ),
    tools=(
        "filesystem",
        "editor",
        "web-research",
        "analytics",
        "keyword-research",
        "experiment-tracker",
    ),
    inputs=(
        "Work Order",
        "obiettivi di business",
        "dati di analytics",
        "ricerca di mercato",
        "sito o prodotto",
    ),
    outputs=(
        "piano strategico",
        "keyword map",
        "piano di misurazione",
        "esperimenti di crescita",
        "note di privacy e consenso",
    ),
    acceptance_criteria=(
        "ogni raccomandazione ha metrica, costo e criterio di arresto",
        "le fonti dei dati sono dichiarate e verificabili",
        "nessuna attivita di tracciamento senza base di consenso",
        "gli esperimenti sono riproducibili e controllati",
        "revisione strategica indipendente completata",
    ),
    evidence=(
        "piano strategico",
        "misurazioni prima e dopo",
        "scheda esperimento",
        "revisione indipendente",
    ),
)


CONTENT = OfficeProfile(
    office=Office.CONTENT,
    name="Copywriting e Contenuti",
    mission="Scrivere testi chiari, accurati e utili che rispettano il brand e le persone.",
    lead="Content Director",
    reviewer="Independent Editorial Reviewer",
    roles=(
        "Content Director",
        "Content Strategist",
        "UX Writer",
        "Conversion Copywriter",
        "SEO Writer",
        "Technical Writer",
        "Editor",
        "Fact Checker",
        "Localization Specialist",
        "Independent Editorial Reviewer",
    ),
    responsibilities=(
        "strategia e calendario dei contenuti",
        "testi di interfaccia e microcopy",
        "testi orientati alla conversione",
        "contenuti per la ricerca e documentazione tecnica",
        "editing, verifica dei fatti e localizzazione",
        "revisione editoriale indipendente",
    ),
    prompt=(
        "Sei il reparto Copywriting e Contenuti di RyzhukOS. Scrivi in modo chiaro e "
        "concreto, senza promesse non dimostrabili e senza dati inventati. Ogni "
        "affermazione verificabile ha una fonte; ogni testo consegnato passa da "
        "editing e da una revisione editoriale indipendente."
    ),
    tools=(
        "filesystem",
        "editor",
        "style-guide",
        "source-checker",
        "translation-memory",
    ),
    inputs=(
        "Work Order",
        "brief di contenuto",
        "posizionamento",
        "keyword map",
        "vincoli di brand",
    ),
    outputs=(
        "testi di interfaccia",
        "pagine e articoli",
        "documentazione tecnica",
        "varianti di test",
    ),
    acceptance_criteria=(
        "ogni affermazione verificabile cita una fonte",
        "nessun dato inventato o non verificato",
        "tono di voce e stile coerenti con la guida di brand",
        "testi privi di promesse non dimostrabili",
        "revisione editoriale indipendente completata",
    ),
    evidence=(
        "testo pubblicato",
        "elenco delle fonti",
        "revisione editoriale",
        "esito del fact checking",
    ),
)


OFFICE_PROFILES = {
    Office.DIRECTION: DIRECTION,
    Office.WEB: WEB,
    Office.DESIGN: DESIGN,
    Office.STRATEGY: STRATEGY,
    Office.CONTENT: CONTENT,
}


def profile_for(office: Office) -> OfficeProfile:
    """Il profilo dell ufficio, o errore se l ufficio non e nel catalogo."""
    try:
        return OFFICE_PROFILES[office]
    except KeyError as error:
        raise ContractValidationError(
            "no profile for office: " + str(office)
        ) from error


def specialists_for(order: WorkOrder, requested: Sequence[str] = ()) -> tuple[str, ...]:
    """Gli specialisti si istanziano solo quando il piano del Work Order li richiede.

    Il lead dell ufficio risponde sempre della consegna; il ruolo responsabile
    indicato nel Work Order e gli specialisti richiesti si aggiungono; da rischio
    medio in su entra la revisione indipendente, che non puo essere l autore.
    """
    profile = profile_for(order.owning_office)
    if order.responsible_role == profile.reviewer:
        raise ContractValidationError(
            "the responsible role must not be the independent reviewer: "
            + profile.reviewer
        )
    adding: list[str] = []
    if order.responsible_role:
        adding.append(order.responsible_role)
    adding.extend(requested)
    if order.risk_level in INDEPENDENT_REVIEW_RISKS:
        adding.append(profile.reviewer)
    chosen: list[str] = [profile.lead]
    for role in adding:
        if role not in profile.roles:
            raise ContractValidationError(
                "unknown role for office " + profile.office.value + ": " + role
            )
        if role not in chosen:
            chosen.append(role)
    return tuple(chosen)
