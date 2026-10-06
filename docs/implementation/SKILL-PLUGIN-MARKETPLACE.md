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


## Verifica automatica e aggiornamenti

Prima di ogni installazione il server esegue un **preflight reale** sul pacchetto approvato:

1. sorgente HTTPS;
2. host pubblico e non locale;
3. download entro il limite;
4. SHA-256 identico al manifest;
5. contenuto UTF-8 valido;
6. struttura `SKILL.md` valida;
7. licenza dichiarata.

Il preflight non sostituisce l'approvazione del proprietario: la verifica tecnica deve passare **e** il package deve essere stato approvato esplicitamente.

Una nuova versione passa tramite `POST /api/marketplace/update` e viene riportata automaticamente in **quarantena**, azzerando approvazione e verifiche della versione precedente.

Endpoint aggiunti:

- `POST /api/marketplace/preflight`
- `POST /api/marketplace/update`



## Discovery online

Il Marketplace ora dispone di discovery **metadata-only** verso due sorgenti:

- **Official MCP Registry**: API read-only v0.1, con ricerca e versioni latest.
- **GitHub**: ricerca pubblica dei repository, usata per individuare candidati MCP/skill.

Endpoint:

- `GET /api/marketplace/discover-online?source=mcp-registry&search=...`
- `GET /api/marketplace/discover-online?source=github&search=...`
- `GET /api/marketplace/check-updates`

La discovery non installa nulla. I risultati GitHub/MCP sono candidati e restano non installabili automaticamente perché normalmente non contengono un artefatto `SKILL.md` verificabile con checksum. L'installazione continua a richiedere un manifest completo, checksum, preflight e approvazione esplicita.

La sincronizzazione è deliberatamente on-demand: evita costi infrastrutturali ricorrenti e non introduce un processo in background che possa modificare il sistema senza controllo.

