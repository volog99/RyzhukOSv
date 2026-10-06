# Ryzhuk Local Forge con Gitea e Workspace AI

Stato: specifica tecnica completa  
Data: 2026-10-01  
Repo: `RyzhukAI/RyzhukOS`  
Collegato a:

- `docs/implementation/ROUTER-STUDIO-MODEL-INTELLIGENCE.md`
- `docs/implementation/DIVISION-AUTO-CONFIGURATOR.md`

## 1. Obiettivo

Ryzhuk OS deve avere un sistema locale tipo GitHub, ma privato e controllato dal PC dell'Owner. Questo sistema deve contenere i file reali dei prodotti, per esempio siti web, app, moduli, documenti tecnici, asset e build, mentre i workspace di Ryzhuk OS devono contenere contesto, task, decisioni, memoria, handoff e stato operativo.

La soluzione consigliata e usare Gitea locale come backend Git self-hosted, integrato in Ryzhuk OS tramite API, Git locale, Context Broker, Project Workspace, Division Workspace e Governor.

Il nome del modulo e:

`Ryzhuk Local Forge`

## 2. Perche Gitea

Gitea e un servizio Git self-hosted leggero che include hosting repository, code review, collaborazione, package registry e CI/CD. La documentazione ufficiale lo descrive come un servizio all-in-one simile a GitHub, Bitbucket e GitLab, con Git hosting, code review, team collaboration, package registry e CI/CD.

Fonti principali:

- Gitea overview: https://docs.gitea.com/
- Installazione Docker: https://docs.gitea.com/installation/install-with-docker/
- Gitea Actions: https://docs.gitea.com/usage/actions/overview/
- API Gitea: https://docs.gitea.com/api/1.24/
- Backup and restore: https://docs.gitea.com/administration/backup-and-restore/

Motivi della scelta:

- funziona in locale;
- e leggero;
- ha UI simile a GitHub;
- supporta repository, branch, commit, issue e pull request;
- ha API REST;
- supporta Actions con runner locale;
- supporta package registry;
- puo partire via Docker;
- puo usare SQLite per setup semplice;
- permette sync/mirror opzionale verso GitHub;
- riduce dipendenza da GitHub billing e cloud.

## 3. Principio fondamentale

Ryzhuk OS deve separare tre cose:

| Area | Contiene | Dove vive |
| --- | --- | --- |
| Prodotto | codice sito, app, asset, config, build | repository Gitea/Git |
| Lavoro | brief, task, decisioni, handoff, review, costi | Project Workspace |
| Metodo | ruoli, prompt, checklist, memoria divisione | Division Workspace |

Regola:

```text
Il repository contiene il prodotto.
Il workspace organizza il lavoro.
La divisione conserva il metodo.
Il Global Workspace conserva identita, regole e memoria generale.
```

## 4. Architettura generale

```mermaid
flowchart TD
    A[Central Front Agent] --> B[Project Workspace]
    B --> C[Ryzhuk Local Forge]
    C --> D[Gitea Local]
    D --> E[Git Repositories]
    B --> F[Division Workspaces]
    F --> G[Division Front Agents]
    B --> H[Project Context Broker]
    C --> I[Forge API Adapter]
    I --> D
```

Componenti:

| Componente | Responsabilita |
| --- | --- |
| Central Front Agent | Capisce se creare un nuovo progetto o aprire uno esistente. |
| Project Workspace | Tavolo comune del progetto multi-divisione. |
| Division Workspace | Luogo di lavoro permanente di una divisione. |
| Gitea Local | GitHub locale per repository, PR, issue, package, Actions. |
| Forge API Adapter | Adattatore Ryzhuk OS verso Gitea REST API e Git locale. |
| Context Broker | Recupera solo contesto utile da workspace/repo. |
| Governor | Controlla permessi, costi, merge, deploy, azioni rischiose. |
| Local Runner | Esegue test/build CI in locale. |

## 5. Tipi di workspace

### 5.1 Global Workspace

Permanente. Vale per tutto Ryzhuk OS.

Contiene:

```text
global-workspace/
  owner-rules.md
  brand-memory.md
  provider-budget.md
  model-strategy.md
  global-decisions.md
  active-projects.json
  forge-connections.json
```

### 5.2 Division Workspace

Permanente. Uno per ogni divisione.

Contiene:

```text
divisions/sviluppo-web/
  division-profile.json
  roles/
  prompts/
  tools/
  checklists/
  memory/
  tasks/
  decisions.md
  artifacts/
  forge-policies.json
```

### 5.3 Project Workspace

Creato per ogni progetto reale.

Contiene:

```text
projects/ryzhukai-net-v1/
  project.workspace/
    brief.md
    project-state.json
    shared-context.md
    tasks/
    handoffs/
    decisions.md
    reviews/
    outputs/
    cost-log.json
    linked-repositories.json
    context-index.json
```

### 5.4 Product Repository

Contiene i file veri del prodotto.

Esempio sito:

```text
forge/repositories/ryzhukai-net/
  .git/
  package.json
  src/
  public/
  components/
  styles/
  README.md
```

Oppure via Gitea:

```text
http://localhost:3000/RyzhukAI/ryzhukai-net
```

## 6. Regola nuova o progetto esistente

Quando l'utente parla con la plancia centrale:

1. Il Central Front Agent classifica la richiesta.
2. Cerca un Project Workspace compatibile.
3. Se non esiste, propone o crea un nuovo workspace.
4. Se esiste, collega la conversazione al workspace esistente.
5. Se serve prodotto software, crea o collega un repository Gitea.
6. Se il progetto coinvolge piu divisioni, usa Project Workspace come tavolo comune.
7. Le divisioni lavorano nei propri workspace e pubblicano handoff/output nel Project Workspace.

Decisione strutturata:

```json
{
  "intent": "create_website",
  "project_status": "new",
  "project_workspace_action": "create",
  "repository_action": "create_gitea_repo",
  "repo_template": "nextjs_site",
  "linked_divisions": ["strategy", "copywriting", "design", "web_dev"],
  "requires_owner_confirmation": true
}
```

Per progetto esistente:

```json
{
  "intent": "modify_existing_project",
  "project_status": "existing",
  "matched_project_id": "ryzhukai-net-v1",
  "project_workspace_action": "connect",
  "repository_action": "use_existing_repo",
  "target_repository": "RyzhukAI/ryzhukai-net",
  "route_to": "web_dev.front_agent"
}
```

## 7. Quando creare un repository

Creare repo Gitea quando il progetto produce un prodotto versionabile:

| Tipo progetto | Repo? | Note |
| --- | --- | --- |
| sito web | Si | Codice, asset, config, build. |
| app desktop/mobile | Si | Sorgente e release. |
| modulo Ryzhuk OS | Si | Branch e review obbligatori. |
| design puro | Forse | Repo se ci sono asset/versioni importanti. |
| campagna copy | Forse | Repo o workspace file-only. |
| strategia/ricerca | No di default | Workspace basta, salvo documenti versionati. |
| automazione/script | Si | Codice e test. |
| cliente complesso | Si | Repo per deliverable tecnici. |

Regola UI: `Crea repository prodotto` deve avere descrizione: `Usalo quando il lavoro produce codice, asset o file che devono avere versioni, branch e rollback.`

## 8. Organizzazione Gitea consigliata

### 8.1 Utenti/organizzazioni

Creare una organizzazione locale:

```text
RyzhukAI
```

Repository:

```text
RyzhukAI/ryzhuk-os
RyzhukAI/ryzhukai-net
RyzhukAI/client-demo-site
RyzhukAI/automation-scripts
RyzhukAI/design-assets
```

Utenti tecnici interni opzionali:

| Utente | Uso |
| --- | --- |
| owner | Account umano Owner. |
| ryzhuk-os-bot | Automazioni sicure di Ryzhuk OS. |
| division-web-bot | Commit generati dalla divisione sviluppo web. |
| division-design-bot | Commit asset/design se necessario. |
| reviewer-bot | Commenti review automatici. |

Per fase iniziale si puo usare un solo bot `ryzhuk-os-bot`, con permessi limitati e Owner approval per merge.

### 8.2 Repo naming

Regole:

- lowercase;
- kebab-case;
- nome corto ma chiaro;
- prefisso cliente solo se serve.

Esempi:

```text
ryzhukai-net
founder-program-page
client-mario-rossi-site
dry-run-web-template
ryzhuk-os-modules
```

## 9. Branch, task e pull request

Ogni task modificativa deve avere branch dedicato.

Formato branch:

```text
task/<project>-<id>-<short-title>
fix/<project>-<id>-<short-title>
docs/<project>-<id>-<short-title>
experiment/<project>-<id>-<short-title>
```

Esempio:

```text
task/ryzhukai-014-donation-hero
```

Flusso:

1. Task nasce nel Project Workspace.
2. Ryzhuk OS crea issue Gitea o collega issue esistente.
3. Crea branch da `main` o `master`.
4. Divisione lavora sul branch.
5. Esegue test locali.
6. Crea pull request in Gitea.
7. Reviewer AI commenta.
8. Governor controlla rischi.
9. Owner approva merge.
10. Merge e aggiornamento Project Workspace.

## 10. Issue e task mapping

Gitea Issue e Ryzhuk Task devono essere collegati, ma non duplicare tutto.

```json
{
  "task_id": "WEB-014",
  "project_id": "ryzhukai-net-v1",
  "gitea": {
    "repo": "RyzhukAI/ryzhukai-net",
    "issue_number": 14,
    "branch": "task/ryzhukai-014-donation-hero",
    "pull_request": 7
  },
  "workspace_refs": [
    "projects/ryzhukai-net-v1/project.workspace/brief.md",
    "projects/ryzhukai-net-v1/project.workspace/decisions.md#DEC-03"
  ]
}
```

## 11. Context Broker e risparmio token

Il Context Broker deve poter leggere:

- Project Workspace;
- Division Workspace;
- Global Workspace;
- repo Git/Gitea;
- issue/PR/commenti;
- commit diff;
- test output.

Ma deve restituire solo contesto minimo.

Esempio richiesta:

```json
{
  "from": "web_dev.frontend_role",
  "task_id": "WEB-014",
  "need": "file e decisioni rilevanti per modificare hero pagina donazioni",
  "max_tokens": 1200,
  "allowed_sources": ["project_workspace", "repo", "division_memory"]
}
```

Risposta:

```json
{
  "summary": "La hero deve essere emozionale, premium, con CTA PayPal/IBAN e tono founder program.",
  "repo_files": [
    "src/pages/DonationPage.tsx",
    "src/styles/donation.css"
  ],
  "workspace_refs": [
    "brief.md#goal",
    "decisions.md#DEC-03"
  ],
  "warnings": ["Non modificare pagina pricing in questo task."]
}
```

## 12. Gitea API Adapter

Ryzhuk OS deve integrare Gitea tramite un adapter interno.

Funzioni minime:

| Funzione | Azione Gitea/Git |
| --- | --- |
| create_repo | Crea repository in org. |
| link_repo | Collega repository a Project Workspace. |
| create_issue | Crea issue da task. |
| update_issue | Aggiorna stato/label. |
| create_branch | Crea branch task. |
| commit_changes | Commit locale o via Git. |
| open_pr | Apri pull request. |
| comment_pr | Aggiungi commenti review. |
| list_diff | Recupera diff. |
| merge_pr | Merge solo con conferma Owner. |
| run_workflow | Avvia/legge Gitea Actions se configurato. |
| read_artifacts | Legge artifact build/test. |
| mirror_to_github | Sync opzionale verso GitHub. |

Gitea API ufficiale espone endpoint per organizzazioni, repository, package, runner, secrets, variabili, webhook, issue, pull request e altro. Ryzhuk OS deve usare token locali con scope minimo.

## 13. Installazione locale consigliata

### 13.1 Fase 1: Gitea Docker + SQLite

Per fase iniziale, usare Docker Compose con SQLite.

Motivo:

- semplice;
- leggero;
- adatto a uso personale/local-first;
- backup facile della cartella dati;
- meno servizi da mantenere.

Porte consigliate:

```text
HTTP:  localhost:3000
SSH:   localhost:222
```

Directory consigliata su Windows:

```text
C:/RyzhukAI/local-forge/gitea/
C:/RyzhukAI/local-forge/repos/
C:/RyzhukAI/workspaces/
```

### 13.2 Fase 2: PostgreSQL opzionale

Passare a PostgreSQL solo se:

- tanti repo;
- molte Actions;
- molti log;
- multiutente reale;
- uso continuativo pesante.

### 13.3 Fase 3: accesso LAN opzionale

Solo dopo hardening:

- bind IP controllato;
- HTTPS o rete privata;
- token separati;
- backup automatici;
- firewall;
- MFA account Owner;
- disabilitare registrazione libera.

## 14. Gitea Actions e runner locale

Gitea Actions e disponibile come CI/CD integrato e usa runner separati. La documentazione ufficiale nota che i job vengono delegati a runner e raccomanda di usare solo runner fidati.

Ryzhuk OS deve usarlo cosi:

| Modalita | Descrizione |
| --- | --- |
| Off | Default iniziale se non configurato. |
| Local safe runner | Runner locale solo per repo fidati. |
| Manual trigger | Workflow avviato solo da Owner o Governor. |
| Task branch CI | Test automatici sui branch task. |
| Pre-merge gate | Merge bloccato se test falliscono. |

Regole sicurezza:

- Non eseguire workflow da repo non fidati.
- Non dare segreti globali ai runner.
- Runner separato per esperimenti rischiosi.
- Output log indicizzati ma non inviati interamente ai modelli.
- Governor deve poter bloccare workflow sospetti.

## 15. Package Registry e artifact

Gitea supporta package registry per molti ecosistemi, inclusi npm, PyPI, Maven, NuGet, container e generic packages.

Uso in Ryzhuk OS:

| Uso | Esempio |
| --- | --- |
| Build website | Salva artifact build preview. |
| Pacchetti interni | Component library Ryzhuk UI. |
| ZIP consegna | Package generic per deliverable. |
| Container | Immagini Docker locali per servizi. |
| Release | Versioni scaricabili dei moduli Ryzhuk OS. |

Per fase iniziale: usare artifact Gitea Actions e generic packages solo quando servono; non complicare subito.

## 16. UI in Ryzhuk OS

Pagina: `Strumenti > Local Forge`

### 16.1 Panoramica

Card:

| Card | Descrizione UI |
| --- | --- |
| Stato Gitea | `Mostra se il GitHub locale e acceso e raggiungibile.` |
| Repository | `Progetti versionati disponibili in locale.` |
| Pull Request | `Modifiche in attesa di revisione o merge.` |
| Issue/Task | `Lavori collegati ai repository.` |
| Runner | `Test e build eseguiti in locale.` |
| Backup | `Ultimo salvataggio della forge locale.` |
| Sync GitHub | `Sincronizzazione esterna opzionale.` |

### 16.2 Repository detail

Deve mostrare:

- file browser;
- branch;
- ultimi commit;
- diff recenti;
- issue collegate;
- PR aperte;
- test/build status;
- link Project Workspace;
- link Divisioni coinvolte;
- pulsanti: `Apri in Gitea`, `Apri cartella locale`, `Crea branch task`, `Apri PR`, `Esegui test`, `Backup repo`.

### 16.3 Project Workspace detail

Deve mostrare:

- brief;
- divisioni coinvolte;
- repository collegati;
- task board;
- handoff;
- decisioni;
- output;
- costi;
- attivita Git recenti.

## 17. Permessi e governance

### 17.1 Regole default

| Azione | Default |
| --- | --- |
| leggere repo | consentito ai ruoli autorizzati |
| creare branch | consentito al Director/ruoli dev |
| modificare file | solo branch task |
| commit | consentito con autore bot/ruolo |
| aprire PR | consentito |
| merge PR | Owner confirmation |
| push GitHub esterno | Owner confirmation |
| cancellare repo | Owner-only |
| eseguire workflow | Owner/Governor policy |
| gestire secrets | Owner-only |

### 17.2 Owner Gate

Chiedere conferma per:

- merge su main/master;
- push verso GitHub pubblico/privato;
- cancellazione repo/branch importante;
- modifiche a secrets;
- deploy;
- workflow con comandi rischiosi;
- accesso LAN o remoto;
- cambio permessi bot.

## 18. Backup, restore e resilienza

Gitea deve avere backup automatico.

Strategia:

| Frequenza | Azione |
| --- | --- |
| Ogni commit importante | Git salva storico repo. |
| Giornaliero | Backup Gitea data + workspace DB. |
| Settimanale | Archivio compresso con checksum. |
| Prima di migrazioni | Snapshot manuale obbligatorio. |
| Prima di update Gitea | Backup e verifica restore. |

Backup deve includere:

- cartella Gitea `/data`;
- repository Git;
- database Gitea;
- Project Workspace;
- Division Workspace;
- config Ryzhuk Local Forge;
- mapping repo-workspace;
- secrets esclusi o cifrati separatamente.

UI deve mostrare:

`Ultimo backup riuscito`, `Prossimo backup`, `Verifica restore`, `Apri cartella backup`.

## 19. Sync con GitHub vero

GitHub cloud resta opzionale.

Modalita:

| Modalita | Descrizione |
| --- | --- |
| Local only | Nessun dato esce dal PC. |
| Manual push | Owner decide quando inviare. |
| Mirror read-only | Copia da GitHub a Gitea. |
| Mirror push | Sync verso GitHub dopo conferma. |
| Release sync | Solo release/tag ufficiali. |

Regole:

- Mai push automatico senza policy esplicita.
- Mostrare diff e destinazione prima di sync.
- Bloccare secrets nel pre-push check.
- Annotare nel Project Workspace ogni sync esterno.

## 20. Integrazione con modelli AI

I modelli non devono ricevere tutto il repo.

Devono ricevere:

- task capsule;
- file rilevanti;
- diff mirati;
- decisioni rilevanti;
- test output sintetizzato;
- contesto massimo definito da Token Budget Guard.

Flusso AI:

1. Ruolo chiede contesto al Context Broker.
2. Broker interroga workspace e repo index.
3. Broker restituisce file/range/riassunto.
4. Ruolo modifica su branch task.
5. Forge Adapter registra diff.
6. Reviewer legge solo diff + requisiti + test.
7. Governor decide se serve Owner.

## 21. Indice codice e ricerca

Ryzhuk Local Forge deve indicizzare repo senza inviare tutto ai modelli.

Indice:

| Indice | Uso |
| --- | --- |
| file tree | trovare file candidati |
| symbol index | funzioni, componenti, classi |
| route index | pagine e endpoint |
| dependency index | package e import |
| recent changes | cosa e cambiato di recente |
| embedding index | recupero semantico locale |
| ownership index | divisione/ruolo responsabile |
| risk index | file sensibili, auth, pagamento, deploy |

Per siti web, indicizzare anche:

- pagine;
- componenti;
- stili;
- asset;
- API routes;
- env vars richieste;
- build output;
- screenshot preview se disponibili.

## 22. Stati errore

| Stato | UI |
| --- | --- |
| Gitea spento | `Avvia Local Forge` |
| Docker non disponibile | `Installa o configura Docker` |
| repo non collegato | `Collega repository al progetto` |
| branch sporco | mostra diff e scelta: commit/stash/annulla |
| test falliti | blocca merge e mostra log sintetico |
| token Gitea invalido | richiedi nuova connessione locale |
| backup fallito | avviso rosso e retry |
| sync GitHub fallito | non bloccare locale, mostra errore |
| conflitto merge | crea task risoluzione conflitto |

## 23. Data model Ryzhuk OS

```sql
CREATE TABLE forge_instances (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  type TEXT NOT NULL,
  base_url TEXT NOT NULL,
  status TEXT NOT NULL,
  config_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE forge_repositories (
  id TEXT PRIMARY KEY,
  forge_instance_id TEXT NOT NULL,
  owner TEXT NOT NULL,
  name TEXT NOT NULL,
  local_path TEXT,
  clone_url_http TEXT,
  clone_url_ssh TEXT,
  default_branch TEXT,
  status TEXT NOT NULL,
  repo_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE project_repository_links (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,
  repository_id TEXT NOT NULL,
  purpose TEXT NOT NULL,
  access_policy_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE forge_tasks (
  id TEXT PRIMARY KEY,
  project_task_id TEXT NOT NULL,
  repository_id TEXT NOT NULL,
  issue_number INTEGER,
  branch_name TEXT,
  pull_request_number INTEGER,
  status TEXT NOT NULL,
  mapping_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE forge_activity_events (
  id TEXT PRIMARY KEY,
  repository_id TEXT NOT NULL,
  project_id TEXT,
  event_type TEXT NOT NULL,
  event_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);
```

## 24. API Ryzhuk OS

| Metodo | Path | Scopo |
| --- | --- | --- |
| GET | `/api/forge/status` | Stato Gitea/local forge. |
| POST | `/api/forge/start` | Avvia forge se gestita da Ryzhuk OS. |
| POST | `/api/forge/connect` | Collega istanza Gitea esistente. |
| GET | `/api/forge/repos` | Lista repository. |
| POST | `/api/forge/repos` | Crea repo. |
| POST | `/api/projects/:id/link-repo` | Collega repo a Project Workspace. |
| POST | `/api/forge/tasks/:taskId/branch` | Crea branch task. |
| POST | `/api/forge/tasks/:taskId/pr` | Apri PR. |
| GET | `/api/forge/repos/:id/diff` | Diff mirato. |
| POST | `/api/forge/pr/:id/review` | Avvia review AI. |
| POST | `/api/forge/pr/:id/merge` | Merge con Owner Gate. |
| POST | `/api/forge/repos/:id/test` | Esegui test locale/workflow. |
| POST | `/api/forge/backup` | Backup manuale. |
| POST | `/api/forge/sync/github` | Sync esterno con conferma. |

## 25. Implementazione a fasi

### T-FORGE-01 - Local Forge core

- Configurazione Gitea locale.
- Stato connessione.
- Token locale sicuro.
- Lista repository.

### T-FORGE-02 - Project Workspace link

- Mapping Project Workspace -> repo.
- `linked-repositories.json`.
- UI collegamenti.

### T-FORGE-03 - Repo creation flow

- Crea repo da template.
- Collega divisioni.
- Crea README iniziale.
- Crea branch default.

### T-FORGE-04 - Task branch workflow

- Issue Gitea da task.
- Branch task.
- Commit e diff.
- PR automatica draft.

### T-FORGE-05 - AI review e Governor gate

- Reviewer legge diff e requisiti.
- Governor blocca merge rischiosi.
- Owner approva.

### T-FORGE-06 - Context Broker repo index

- File tree.
- Symbol index.
- Embedding locale.
- Diff summarizer.

### T-FORGE-07 - Local runner

- Test/build locali.
- Log sintetizzati.
- Pre-merge gate.

### T-FORGE-08 - Backup e restore

- Backup automatici.
- Checksum.
- Restore test.
- UI backup.

### T-FORGE-09 - GitHub sync opzionale

- Mirror/push manuale.
- Secret scan.
- Sync log.

## 26. Acceptance criteria

La funzione e pronta quando:

- Ryzhuk OS puo creare un progetto e un repo Gitea locale collegati.
- Un progetto esistente viene riconosciuto e riaperto senza duplicare workspace.
- Ogni repo e collegabile a uno o piu Project Workspace.
- Ogni task modificativa lavora su branch dedicato.
- Le AI ricevono solo task capsule, file mirati e diff, non tutto il repo.
- Il Context Broker puo rispondere usando workspace + repo index.
- Le PR richiedono review e Owner Gate prima del merge.
- I test locali possono essere lanciati da UI.
- Backup locale e visibile e verificabile.
- Sync GitHub e opzionale e sempre confermato.
- Gitea spento o non disponibile non distrugge i workspace: blocca solo funzioni forge.

## 27. Decisione consigliata

Per Ryzhuk OS conviene questa scelta:

1. Usare Gitea locale come GitHub locale.
2. Tenere codice/prodotto nei repository Gitea.
3. Tenere contesto/lavoro nei Project Workspace.
4. Tenere metodo/ruoli nei Division Workspace.
5. Collegare tutto con Forge API Adapter e Context Broker.
6. Usare branch e PR per ogni modifica AI.
7. Usare Owner Gate per merge, deploy e sync esterni.
8. Partire con Docker + SQLite, poi valutare PostgreSQL solo se serve.

Questa architettura permette a Ryzhuk OS di lavorare in locale, risparmiare token, mantenere storico e rollback, e restare indipendente da GitHub cloud finche l'Owner non decide di sincronizzare.
