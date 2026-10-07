"""Un catalogo curato di server MCP, pronti da aggiungere con un clic.

I connettori di Ryzhuk OS parlano MCP, ma chi li configura deve ancora sapere a
memoria un comando e scoprire da solo quali server valgono la pena. Qui sta la
parte noiosa gia' fatta: i server piu' utili, raggruppati, con il comando pronto
e le variabili d'ambiente che ciascuno vuole. La pagina li mostra e li aggiunge
con un pulsante; non c'e' niente da installare per il programma, solo quello che
il server stesso richiede (Node per `npx`, uv per `uvx`, o le chiavi dei servizi).

E' un elenco di dati. I comandi seguono la convenzione di
`server-add`: su Windows `npx` va avviato tramite `cmd /c`, e `connectors.py` lo
fa gia' da solo quando il comando comincia con `npx`.
"""

from __future__ import annotations

# Un segnaposto nel comando: la pagina chiede all'operatore cosa metterci.
ARG = "{arg}"

ENTRIES: list[dict] = [
    # -- Web
    {
        "key": "fetch",
        "name": "fetch",
        "description": "Apre una pagina web e ne restituisce il testo, gia' ripulito dal markup.",
        "category": "Web",
        "command": "npx -y @modelcontextprotocol/server-fetch",
        "env": {},
        "argLabel": "",
        "danger": 0,
        "note": "richiede Node.js",
    },
    {
        "key": "brave-search",
        "name": "brave-search",
        "description": "Cerca sul web con l'API di Brave. La chiave si chiede gratis su brave.com.",
        "category": "Web",
        "command": "npx -y @brave/brave-search-mcp-server",
        "env": {"BRAVE_API_KEY": "chiave API di Brave (api.search.brave.com)"},
        "argLabel": "",
        "danger": 1,
        "note": "richiede Node.js e una chiave",
    },
    {
        "key": "exa",
        "name": "exa",
        "description": "Ricerca e lettura web con l'API di Exa, pensata per gli agenti. A pagamento.",
        "category": "Web",
        "command": "npx -y exa-mcp-server",
        "env": {"EXA_API_KEY": "chiave API di Exa (exa.ai)"},
        "argLabel": "",
        "danger": 1,
        "note": "richiede Node.js e una chiave a pagamento",
    },
    # -- File e codice
    {
        "key": "filesystem",
        "name": "filesystem",
        "description": "Legge e scrive file dentro una cartella che scegli tu: la radice e' un recinto.",
        "category": "File",
        "command": "npx -y @modelcontextprotocol/server-filesystem " + ARG,
        "env": {},
        "argLabel": "cartella da dare in pasto",
        "danger": 1,
        "note": "richiede Node.js",
    },
    {
        "key": "git",
        "name": "git",
        "description": "Interroga e muove un repository git: stato, log, diff, rami.",
        "category": "Codice",
        "command": "uvx mcp-server-git --repository " + ARG,
        "env": {},
        "argLabel": "cartella del repository",
        "danger": 1,
        "note": "richiede uv (uvx)",
    },
    {
        "key": "github",
        "name": "github",
        "description": "Repository, issue, pull request e file: l'API di GitHub.",
        "category": "Codice",
        "command": "npx -y @modelcontextprotocol/server-github",
        "env": {
            "GITHUB_PERSONAL_ACCESS_TOKEN": "token GitHub (repo e read:user bastano)"
        },
        "argLabel": "",
        "danger": 1,
        "note": "richiede Node.js e un token",
    },
    # -- Memoria e ragionamento
    {
        "key": "memory",
        "name": "memory",
        "description": "Un archivio a grafo che il modello puo' scrivere e rileggere fra una sessione e l'altra.",
        "category": "Memoria",
        "command": "npx -y @modelcontextprotocol/server-memory",
        "env": {},
        "argLabel": "",
        "danger": 0,
        "note": "richiede Node.js",
    },
    {
        "key": "sequential-thinking",
        "name": "sequential-thinking",
        "description": "Ragionamento a passi espliciti, utile per i problemi difficili.",
        "category": "Ragionamento",
        "command": "npx -y @modelcontextprotocol/server-sequential-thinking",
        "env": {},
        "argLabel": "",
        "danger": 0,
        "note": "richiede Node.js",
    },
    {
        "key": "time",
        "name": "time",
        "description": "Ora, data e conversioni di fuso orario.",
        "category": "Utilita'",
        "command": "uvx mcp-server-time",
        "env": {},
        "argLabel": "",
        "danger": 0,
        "note": "richiede uv (uvx)",
    },
    # -- Database
    {
        "key": "sqlite",
        "name": "sqlite",
        "description": "Interroga un database SQLite locale con normali domande in linguaggio naturale.",
        "category": "Database",
        "command": "uvx mcp-server-sqlite --db-path " + ARG,
        "env": {},
        "argLabel": "percorso del file .db",
        "danger": 1,
        "note": "richiede uv (uvx)",
    },
    {
        "key": "postgres",
        "name": "postgres",
        "description": "Interroga un database PostgreSQL dato il suo indirizzo.",
        "category": "Database",
        "command": "npx -y @modelcontextprotocol/server-postgres " + ARG,
        "env": {},
        "argLabel": "stringa di connessione postgresql://...",
        "danger": 1,
        "note": "richiede Node.js",
    },
    # -- Browser e macchina
    {
        "key": "playwright",
        "name": "playwright",
        "description": "Controlla un browser vero: naviga, clicca, estrae il contenuto delle pagine.",
        "category": "Browser",
        "command": "npx -y @playwright/mcp@latest",
        "env": {},
        "argLabel": "",
        "danger": 2,
        "note": "richiede Node.js e i browser di Playwright",
    },
    {
        "key": "e2b",
        "name": "e2b",
        "description": "Esegue codice in una sandbox cloud: un interprete che non tocca la tua macchina.",
        "category": "Codice",
        "command": "npx -y @e2b/mcp-server",
        "env": {"E2B_API_KEY": "chiave API di E2B (e2b.dev)"},
        "argLabel": "",
        "danger": 2,
        "note": "richiede Node.js e una chiave",
    },
    # -- Comunicazione
    {
        "key": "slack",
        "name": "slack",
        "description": "Canali, messaggi e utenti Slack, se il server ha un token valido.",
        "category": "Comunicazione",
        "command": "npx -y @modelcontextprotocol/server-slack",
        "env": {
            "SLACK_BOT_TOKEN": "token bot dell'app Slack",
            "SLACK_TEAM_ID": "identificativo del workspace",
        },
        "argLabel": "",
        "danger": 1,
        "note": "richiede Node.js e i token Slack",
    },
    # -- Prova
    {
        "key": "everything",
        "name": "everything",
        "description": "Server di prova ufficiale: strumenti, risorse e prompt di esempio, per fare una prova.",
        "category": "Prova",
        "command": "npx -y @modelcontextprotocol/server-everything",
        "env": {},
        "argLabel": "",
        "danger": 0,
        "note": "richiede Node.js",
    },
    # -- Monitoraggio e documenti (server di riferimento non ancora in catalogo)
    {
        "key": "redis",
        "name": "redis",
        "description": "Interroga e muove un database Redis dato il suo indirizzo.",
        "category": "Database",
        "command": "npx -y @modelcontextprotocol/server-redis " + ARG,
        "env": {},
        "argLabel": "url di connessione redis://...",
        "danger": 1,
        "note": "richiede Node.js",
    },
    {
        "key": "sentry",
        "name": "sentry",
        "description": "Legge e analizza gli errori del tuo progetto su Sentry.io.",
        "category": "Monitoraggio",
        "command": "npx -y @modelcontextprotocol/server-sentry",
        "env": {"SENTRY_AUTH_TOKEN": "token di autenticazione Sentry"},
        "argLabel": "",
        "danger": 1,
        "note": "richiede Node.js e un token",
    },
    {
        "key": "google-maps",
        "name": "google-maps",
        "description": "Geocodifica, indicazioni e luoghi con l'API di Google Maps.",
        "category": "Web",
        "command": "npx -y @modelcontextprotocol/server-google-maps",
        "env": {"GOOGLE_MAPS_API_KEY": "chiave API di Google Maps"},
        "argLabel": "",
        "danger": 1,
        "note": "richiede Node.js e una chiave",
    },
    {
        "key": "notion",
        "name": "notion",
        "description": "Pagine, database e note di Notion: leggere, cercare e scrivere.",
        "category": "Documenti",
        "command": "npx -y @notionhq/notion-mcp-server",
        "env": {"NOTION_API_TOKEN": "token di integrazione Notion"},
        "argLabel": "",
        "danger": 1,
        "note": "richiede Node.js e un token",
    },
    {
        "key": "firecrawl",
        "name": "firecrawl",
        "description": "Scarica e converte pagine web in testo pulito o Markdown, anche con JavaScript.",
        "category": "Web",
        "command": "npx -y firecrawl-mcp",
        "env": {"FIRECRAWL_API_KEY": "chiave API di Firecrawl (firecrawl.dev)"},
        "argLabel": "",
        "danger": 1,
        "note": "richiede Node.js e una chiave",
    },
    {
        "key": "qdrant",
        "name": "qdrant",
        "description": "Interroga e popola un database vettoriale Qdrant: ricerca per significato.",
        "category": "Database",
        "command": "uvx mcp-server-qdrant",
        "env": {"QDRANT_URL": "indirizzo del server Qdrant"},
        "argLabel": "",
        "danger": 1,
        "note": "richiede uv (uvx) e un server Qdrant",
    },
    # -- Altre integrazioni (pacchetti verificati su npm il 21/09/2026)
    {
        "key": "gitlab",
        "name": "gitlab",
        "description": "Progetti, merge request, issue e pipeline: l'API di GitLab.",
        "category": "Codice",
        "command": "npx -y @modelcontextprotocol/server-gitlab",
        "env": {
            "GITLAB_PERSONAL_ACCESS_TOKEN": "token GitLab (scope read_api basta)",
            "GITLAB_API_URL": "indirizzo dell'istanza (solo se self-hosted)",
        },
        "argLabel": "",
        "danger": 1,
        "note": "richiede Node.js e un token",
    },
    {
        "key": "context7",
        "name": "context7",
        "description": "Documentazione di librerie aggiornata, pronta da citare nel codice.",
        "category": "Codice",
        "command": "npx -y @upstash/context7-mcp",
        "env": {"CONTEXT7_API_KEY": "chiave API (facoltativa: alza il limite)"},
        "argLabel": "",
        "danger": 0,
        "note": "richiede Node.js",
    },
    {
        "key": "atlassian",
        "name": "atlassian",
        "description": "Jira e Confluence: ticket, sprint, pagine e spazi.",
        "category": "Produttivita'",
        "command": "npx -y mcp-atlassian",
        "env": {
            "ATLASSIAN_INSTANCE_URL": "es. https://azienda.atlassian.net",
            "ATLASSIAN_API_TOKEN": "token API di Atlassian",
            "ATLASSIAN_EMAIL": "la mail dell'account",
        },
        "argLabel": "",
        "danger": 1,
        "note": "richiede Node.js e le credenziali Atlassian",
    },
    {
        "key": "tavily",
        "name": "tavily",
        "description": "Ricerca web pensata per gli agenti: risultati puliti e citabili.",
        "category": "Web",
        "command": "npx -y tavily-mcp",
        "env": {"TAVILY_API_KEY": "chiave API di Tavily (tavily.com)"},
        "argLabel": "",
        "danger": 1,
        "note": "richiede Node.js e una chiave",
    },
    {
        "key": "perplexity",
        "name": "perplexity",
        "description": "Ricerca, ragionamento e approfondimento con l'API Perplexity (Sonar).",
        "category": "Web",
        "command": "npx -y @perplexity-ai/mcp-server",
        "env": {"PERPLEXITY_API_KEY": "chiave API di Perplexity"},
        "argLabel": "",
        "danger": 1,
        "note": "richiede Node.js e una chiave",
    },
    {
        "key": "puppeteer",
        "name": "puppeteer",
        "description": "Controlla un browser vero via Puppeteer: naviga, clicca, estrae.",
        "category": "Browser",
        "command": "npx -y @modelcontextprotocol/server-puppeteer",
        "env": {},
        "argLabel": "",
        "danger": 2,
        "note": "richiede Node.js e i browser di Puppeteer",
    },
    {
        "key": "mysql",
        "name": "mysql",
        "description": "Interroga un database MySQL in sola lettura.",
        "category": "Database",
        "command": "npx -y mysql-mcp-server",
        "env": {
            "MYSQL_HOST": "indirizzo del server",
            "MYSQL_USER": "utente",
            "MYSQL_PASSWORD": "password",
            "MYSQL_DB": "database",
        },
        "argLabel": "",
        "danger": 1,
        "note": "richiede Node.js e le credenziali MySQL",
    },
    {
        "key": "google-drive",
        "name": "google-drive",
        "description": "Cerca e legge i file di Google Drive.",
        "category": "Documenti",
        "command": "npx -y @modelcontextprotocol/server-gdrive",
        "env": {
            "GOOGLE_DRIVE_CREDENTIALS": "percorso del file JSON del service account"
        },
        "argLabel": "",
        "danger": 1,
        "note": "richiede Node.js e un service account Google",
    },
]


def all_entries() -> list[dict]:
    """L'elenco cosi' com'e', pronto per la pagina: dati, non segreti."""
    return [dict(entry) for entry in ENTRIES]


def entry(key: str) -> dict | None:
    for row in ENTRIES:
        if row["key"] == key:
            return dict(row)
    return None


def names() -> set[str]:
    """I nomi predefiniti, per sapere cosa e' gia' stato configurato."""
    return {row["name"] for row in ENTRIES}
