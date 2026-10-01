# Division Auto-Configurator

Stato: specifica tecnica completa  
Data: 2026-10-01  
Repo: `RyzhukAI/RyzhukOS`  
Collegato a: `docs/implementation/ROUTER-STUDIO-MODEL-INTELLIGENCE.md`

## 1. Obiettivo

Ryzhuk OS deve configurare automaticamente una nuova divisione quando l'utente inserisce nome, descrizione e ruoli. Il sistema deve capire che lavoro svolgera la divisione, quali capacita servono, quali modelli AI sono piu adatti, quali strumenti vanno abilitati, quali prompt usare, quali limiti di budget applicare e quali controlli Owner richiedere.

La configurazione deve essere avanzata ma controllabile dalla UI. L'utente non deve scrivere JSON, prompt complessi o regole tecniche. Deve poter vedere, capire, modificare, simulare e approvare ogni parte.

## 2. Risultato atteso

Quando viene creata una divisione come `Sviluppo Web`, `Design e Grafica`, `Strategia Digitale`, `Copywriting`, `Supporto Clienti`, `Cybersecurity`, `Ricerca`, `Vendite`, `QA`, o una divisione futura inventata dall'utente, Ryzhuk OS deve generare automaticamente:

- archetipo operativo della divisione;
- mappa delle capacita richieste;
- agenti/ruoli interni;
- modello primario per ogni ruolo;
- modello fallback;
- modello reviewer;
- strumenti consentiti;
- system prompt per divisione e ruoli;
- memoria dedicata;
- budget per task/giorno/mese;
- livello autonomia;
- regole di approvazione Owner;
- checklist di qualita;
- test iniziali;
- metriche di performance;
- piano di miglioramento automatico.

## 3. Ricerca e principi tecnici

Questa specifica usa pattern verificati da ecosistemi AI attuali:

| Riferimento | Cosa insegna | Uso in Ryzhuk OS |
| --- | --- | --- |
| DSPy | Programmare sistemi AI tramite signature/moduli invece che prompt fragili | Generare configurazioni strutturate e ottimizzabili, non solo testo libero. |
| LangGraph | Orchestrare agenti tramite grafi, stati e workflow affidabili | Rappresentare divisioni come workflow controllabili e persistenti. |
| AutoGen | Agenti componibili e specializzati che collaborano | Modellare ruoli come agenti separati con descrizione, tool e responsabilita. |
| CrewAI | Ruoli, goal, strumenti, memory, task e output strutturati | Costruire divisioni come team con ruoli e processi chiari. |
| LLM-as-a-Judge | Valutare output con rubriche e giudici AI, sapendo i limiti | Validare configurazioni e risultati con reviewer e metriche. |
| LLM routing research | Bilanciare costo, qualita, latenza e rischio tra modelli | Scegliere modelli per ruolo usando Router Studio e Model Intelligence. |
| Tool/function calling | Strumenti descritti da schema e richiamati in modo controllato | Abilitare tool per divisione con permessi e descrizioni chiare. |

Fonti tecniche iniziali:

- DSPy: https://dspy.ai/
- LangGraph: https://www.langchain.com/langgraph
- AutoGen: https://microsoft.github.io/autogen/stable/
- AutoGen Selector Group Chat: https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/selector-group-chat.html
- CrewAI docs: https://docs.crewai.com/
- OpenAI function calling: https://developers.openai.com/api/docs/guides/function-calling
- LLMRouterBench: https://github.com/ynulihao/LLMRouterBench
- Route/cost benchmark example: https://github.com/Arakiss/llm-router-bench
- LLM-as-a-Judge survey: https://arxiv.org/abs/2411.15594

## 4. Principi non negoziabili

- Data-driven: modelli, tool, ruoli e provider devono essere scelti da profili, non hardcoded.
- Explainable: ogni scelta deve avere una motivazione leggibile.
- Editable: l'utente puo modificare ogni parte prima di applicare.
- Simulabile: prima di salvare, Ryzhuk OS deve poter simulare task realistici.
- Budget-aware: ogni divisione eredita budget globale ma puo avere limiti dedicati.
- Local-first: se qualita sufficiente, usare locale o free tier.
- No silent overwrite: aggiornamenti automatici propongono modifiche, non sovrascrivono configurazioni importanti.
- Role-first: il sistema configura per ruoli e responsabilita, non solo per nome divisione.
- Capability-first: la scelta modello deriva da capacita richieste, non da preferenze fisse.
- Safe by default: strumenti pericolosi disattivati finche Owner non li approva.

## 5. Architettura

```mermaid
flowchart TD
    A[Division Builder UI] --> B[Division Understanding Engine]
    B --> C[Capability Mapper]
    C --> D[Role Blueprint Generator]
    D --> E[Model and Tool Matcher]
    E --> F[Configuration Compiler]
    F --> G[Simulation and Evaluation]
    G --> H[Owner Approval]
    H --> I[Division Runtime Profile]
```

### 5.1 Division Builder UI

Interfaccia usata dall'utente per creare o modificare una divisione.

### 5.2 Division Understanding Engine

Analizza nome, descrizione, ruoli, esempi task e contesto business.

### 5.3 Capability Mapper

Traduce la divisione in una mappa numerica di capacita richieste.

### 5.4 Role Blueprint Generator

Crea o perfeziona i ruoli: responsabilita, obiettivi, confini, strumenti, output.

### 5.5 Model and Tool Matcher

Interroga Router Studio, Provider Registry, Budget Center e Model Intelligence per scegliere modelli e tool.

### 5.6 Configuration Compiler

Compila tutto in un profilo divisione versionato.

### 5.7 Simulation and Evaluation

Esegue test con task sintetici o reali, stima qualita/costi e propone correzioni.

### 5.8 Owner Approval

Mostra differenze, rischi e costo previsto. Applica solo dopo conferma.

## 6. Flusso utente

### 6.1 Creazione rapida

1. Utente apre `Divisioni > Nuova divisione`.
2. Inserisce nome e descrizione.
3. Inserisce ruoli o chiede a Ryzhuk OS di proporli.
4. Clicca `Auto-configura`.
5. Ryzhuk OS genera anteprima completa.
6. Utente modifica se vuole.
7. Utente clicca `Simula`.
8. Ryzhuk OS mostra risultati, costo stimato e criticita.
9. Utente clicca `Applica configurazione`.

### 6.2 Creazione guidata avanzata

Step UI:

| Step | Scopo | Descrizione breve |
| --- | --- | --- |
| Identita | Nome, descrizione, obiettivo | `Spiega cosa deve fare questa divisione.` |
| Ruoli | Persone/agenti interni | `Definisci chi lavora dentro la divisione.` |
| Capacita | Cosa serve davvero | `Ryzhuk OS traduce il lavoro in abilita misurabili.` |
| Modelli | AI primarie e fallback | `Scegli o lascia scegliere i modelli migliori.` |
| Strumenti | Tool e permessi | `Abilita solo gli strumenti necessari.` |
| Budget | Limiti e strategia costi | `Controlla quanto puo spendere questa divisione.` |
| Autonomia | Cosa puo fare da sola | `Decidi quando deve chiederti conferma.` |
| Test | Simulazione prima del salvataggio | `Verifica se la divisione lavora bene prima di usarla.` |
| Conferma | Applica e versiona | `Salva una configurazione riproducibile.` |

## 7. Input richiesti

Input minimo:

```json
{
  "name": "Sviluppo Web",
  "description": "Crea siti, corregge bug, integra API, migliora performance e pubblica progetti.",
  "roles": ["Senior Developer", "Frontend Designer", "QA Reviewer"]
}
```

Input avanzato opzionale:

```json
{
  "business_goal": "Creare servizi vendibili per RyzhukAI.net",
  "example_tasks": [
    "Implementa pagina preventivo",
    "Correggi bug layout mobile",
    "Integra PayPal e form contatto"
  ],
  "risk_level": "medium",
  "privacy_level": "normal",
  "preferred_strategy": "balanced",
  "max_monthly_budget_eur": 15,
  "must_use_tools": ["github", "browser_preview", "test_runner"],
  "blocked_tools": ["production_deploy_without_approval"]
}
```

## 8. Division Understanding Engine

Questo modulo deve produrre un `Division Understanding Report`.

### 8.1 Classificazione divisione

Categorie iniziali:

| Archetipo | Esempi divisione | Capacita dominanti |
| --- | --- | --- |
| software_engineering | Sviluppo Web, Backend, Automazioni | coding, tool use, testing, reasoning |
| product_design | Design, UI/UX, Branding | vision, creativity, critique, layout |
| digital_strategy | Marketing, Strategia, Growth | reasoning, research, planning, writing |
| copy_content | Copywriting, Blog, Social | writing, tone, creativity, SEO |
| quality_assurance | QA, Review, Test | precision, checklist, adversarial review |
| customer_intake | Accoglienza clienti, Preventivi | conversation, extraction, empathy, forms |
| research_intelligence | Ricerca, Benchmark, Analisi mercato | web grounding, synthesis, citations |
| security_compliance | Sicurezza, Privacy, Hardening | risk analysis, rules, technical review |
| operations | Project management, Supporto operativo | planning, status tracking, escalation |
| finance_pricing | Preventivi, costi, ROI | calculation, structured output, constraints |
| mixed_custom | Divisione nuova o ibrida | mappa capacita generata caso per caso |

### 8.2 Output analisi

```json
{
  "division_name": "Design e Grafica",
  "detected_archetypes": [
    {"id": "product_design", "confidence": 0.82},
    {"id": "copy_content", "confidence": 0.31}
  ],
  "main_outputs": ["logo", "UI mockup", "visual identity", "promo assets"],
  "risk_factors": ["subjective_quality", "brand_consistency", "image_rights"],
  "requires_human_review": true,
  "recommended_creation_mode": "guided"
}
```

## 9. Capability Mapper

Il mapper converte testo e ruoli in valori normalizzati da 0 a 1.

### 9.1 Capacita base

| Capacita | Descrizione |
| --- | --- |
| coding | Scrivere, leggere, modificare e testare codice. |
| architecture | Progettare sistemi, moduli, dati e flussi. |
| reasoning | Risolvere problemi complessi e prendere decisioni. |
| writing | Scrittura chiara, persuasiva o tecnica. |
| creativity | Idee originali, naming, campagne, concept. |
| vision | Comprendere immagini, screenshot, layout. |
| design_judgment | Valutare estetica, gerarchia visiva, UX. |
| web_research | Cercare e sintetizzare dati aggiornati. |
| structured_output | Produrre JSON, schemi, tabelle affidabili. |
| tool_use | Usare tool esterni in modo corretto. |
| testing | Creare/verificare test e checklist. |
| cost_sensitivity | Importanza di risparmiare budget. |
| privacy_sensitivity | Rischio dati sensibili. |
| autonomy_fit | Quanto puo lavorare senza conferma. |
| speed_need | Quanto conta la velocita. |
| multilingual | Gestione lingue multiple, incluso italiano. |

### 9.2 Esempio capability profile

```json
{
  "division_id": "web_dev",
  "capabilities": {
    "coding": 0.95,
    "architecture": 0.82,
    "reasoning": 0.86,
    "tool_use": 0.90,
    "testing": 0.88,
    "structured_output": 0.76,
    "vision": 0.45,
    "writing": 0.42,
    "cost_sensitivity": 0.70,
    "privacy_sensitivity": 0.65,
    "speed_need": 0.60
  },
  "minimum_model_requirements": {
    "context_window_tokens": 64000,
    "tool_calling": true,
    "code_quality": "high",
    "json_schema": true
  }
}
```

## 10. Role Blueprint Generator

Ogni ruolo deve essere trasformato in un blueprint strutturato.

### 10.1 Role Blueprint

```json
{
  "role_id": "senior_developer",
  "display_name": "Senior Developer",
  "purpose": "Implementa funzionalita, corregge bug e mantiene qualita del codice.",
  "responsibilities": [
    "leggere contesto tecnico",
    "proporre piano breve",
    "modificare codice",
    "eseguire test",
    "spiegare rischi"
  ],
  "must_not_do": [
    "deploy in produzione senza conferma",
    "salvare segreti in chiaro",
    "ignorare test falliti"
  ],
  "output_contract": {
    "type": "implementation_report",
    "required_fields": ["files_changed", "tests_run", "risks", "next_steps"]
  },
  "required_capabilities": {
    "coding": 0.95,
    "tool_use": 0.9,
    "testing": 0.85,
    "reasoning": 0.8
  }
}
```

### 10.2 Ruoli predefiniti riutilizzabili

| Ruolo | Divisioni tipiche | Note |
| --- | --- | --- |
| Strategist | Strategia, Marketing, Business | Ragiona su priorita e ROI. |
| Senior Developer | Sviluppo Web, Automazioni | Codice e test. |
| Frontend Designer | Web, UI/UX | Layout, accessibilita, responsive. |
| Visual Designer | Grafica, Branding | Asset visivi, stile, coerenza brand. |
| Copywriter | Copy, Marketing | Testi persuasivi e tono. |
| Research Analyst | Ricerca, Strategia | Fonti, benchmark, sintesi. |
| QA Reviewer | Tutte | Controllo qualita e regressioni. |
| Security Reviewer | Dev, Privacy, Ops | Rischi, segreti, permessi. |
| Client Intake Agent | Vendite, Preventivi | Conversazione, domande, moduli. |
| Pricing Analyst | Preventivi, Finance | Costi, margini, offerte. |
| Project Coordinator | Operations | Stato lavori, dipendenze, consegne. |

## 11. Model and Tool Matcher

Il matcher sceglie modelli e tool usando il Router Studio gia progettato.

### 11.1 Input matcher

- Capability profile della divisione.
- Role blueprint.
- Budget disponibile.
- Provider attivi.
- Model Intelligence snapshot.
- Privacy level.
- Tool registry.
- Storico performance locale.
- Preferenze Owner.

### 11.2 Output matcher

```json
{
  "role_id": "senior_developer",
  "primary_model_policy": {
    "mode": "dynamic",
    "router_query": "best_coding_under_budget",
    "preferred_capabilities": ["coding", "tool_use", "testing", "long_context"],
    "max_cost_per_task_eur": 0.25
  },
  "default_candidate_models": [
    {"provider": "deepseek", "model": "deepseek-coder", "reason": "coding economico"},
    {"provider": "openrouter", "model": "qwen-coder-free-or-cheap", "reason": "fallback budget"},
    {"provider": "anthropic", "model": "claude-sonnet", "reason": "escalation qualita"}
  ],
  "reviewer_model_policy": {
    "mode": "cheap_or_local_reviewer",
    "required_capabilities": ["testing", "structured_output"]
  },
  "tools": [
    {"id": "github", "permission": "read_write_with_confirmation"},
    {"id": "terminal", "permission": "local_project_only"},
    {"id": "browser_preview", "permission": "read_only"},
    {"id": "test_runner", "permission": "allowed"}
  ]
}
```

### 11.3 Regola anti-hardcoding

Non scrivere regole tipo:

```text
if division == "Sviluppo Web" use DeepSeek
```

Scrivere invece:

```text
if capabilities.coding >= 0.85 and budget.strategy in ["saving", "balanced"]
then ask Router Studio for best model with coding + cost_efficiency
```

## 12. Tool Permission Compiler

Ogni divisione riceve strumenti in base a ruoli e rischi.

### 12.1 Livelli permesso

| Livello | Descrizione |
| --- | --- |
| disabled | Tool non disponibile. |
| read_only | Puo leggere ma non modificare. |
| draft_only | Puo preparare modifiche senza applicarle. |
| write_with_confirmation | Puo scrivere solo dopo conferma Owner. |
| write_scoped | Puo scrivere solo in scope approvato. |
| autonomous_low_risk | Puo agire da solo su azioni reversibili e poco rischiose. |
| owner_only | Solo Owner puo eseguire. |

### 12.2 Esempi tool per divisione

| Divisione | Tool suggeriti | Default sicurezza |
| --- | --- | --- |
| Sviluppo Web | GitHub, terminale, test runner, browser preview, file system | Scrittura con conferma. |
| Design | image generation, assets library, browser preview, screenshot inspector | Generazione ok, pubblicazione con conferma. |
| Copy | docs, CMS draft, SEO checker, brand memory | Bozze autonome, pubblicazione con conferma. |
| Strategia | web research, analytics, spreadsheets, docs | Lettura/analisi, nessuna spesa senza limite. |
| Preventivi | CRM, pricing tables, payments status | Nessun invio cliente senza conferma. |
| Supporto | email/chat, knowledge base, ticketing | Risposte draft prima, autonomia solo dopo training. |

## 13. Prompt Compiler

Il sistema deve generare prompt modulari, non un testo enorme fragile.

### 13.1 Strati prompt

1. Global Ryzhuk OS policy.
2. Division mission.
3. Role identity.
4. Tool permissions.
5. Output contract.
6. Budget behavior.
7. Quality checklist.
8. Escalation rules.
9. Memory retrieval instructions.
10. Current task context.

### 13.2 Template divisione

```text
Sei parte della divisione: {{division.name}}.
Missione: {{division.mission}}.
Obiettivo business: {{division.business_goal}}.
Devi rispettare budget, privacy e permessi definiti da Ryzhuk OS.
Non eseguire azioni fuori scope. Chiedi conferma quando una regola lo richiede.
Produci output nel contratto richiesto dal ruolo.
```

### 13.3 Template ruolo

```text
Ruolo: {{role.name}}
Scopo: {{role.purpose}}
Responsabilita principali:
{{role.responsibilities}}

Non devi:
{{role.must_not_do}}

Output obbligatorio:
{{role.output_contract}}

Se non hai informazioni sufficienti, fai domande minime o proponi un piano verificabile.
```

## 14. Configuration Compiler

La configurazione finale deve essere versionata e riproducibile.

```json
{
  "division_profile_version": 1,
  "division_id": "web_dev",
  "name": "Sviluppo Web",
  "status": "draft",
  "created_from": {
    "input_hash": "sha256:...",
    "model_intelligence_snapshot_id": "snap_2026_10_01",
    "router_policy_version": "router_v1"
  },
  "archetypes": ["software_engineering"],
  "capability_profile": {},
  "roles": [],
  "tools": [],
  "budget_policy": {},
  "autonomy_policy": {},
  "memory_policy": {},
  "quality_policy": {},
  "simulation_report": {},
  "owner_approval": {
    "required": true,
    "approved_at": null
  }
}
```

### 14.1 Stati profilo

| Stato | Significato |
| --- | --- |
| draft | Generato ma non applicato. |
| simulated | Test iniziali eseguiti. |
| approved | Owner ha approvato. |
| active | Usato in runtime. |
| locked | Non modificabile automaticamente. |
| needs_review | Dati vecchi o performance bassa. |
| deprecated | Sostituito da versione nuova. |

## 15. Simulation and Evaluation

Prima di applicare, Ryzhuk OS deve testare la divisione.

### 15.1 Tipi di test

| Test | Scopo |
| --- | --- |
| Task fit test | Verifica se i ruoli coprono i task tipici. |
| Model fit test | Verifica se i modelli scelti rispettano capacita e budget. |
| Tool safety test | Controlla permessi e azioni rischiose. |
| Cost simulation | Stima costo per task, giorno e mese. |
| Output contract test | Verifica che ogni ruolo produca output strutturato. |
| Review loop test | Simula worker + reviewer + correzione. |
| Failure test | Simula provider offline, budget finito, tool negato. |
| Privacy test | Controlla se dati sensibili uscirebbero dal locale. |

### 15.2 Report simulazione

```json
{
  "status": "passed_with_warnings",
  "estimated_monthly_cost_eur": 8.5,
  "task_cost_range_eur": [0.0, 0.25],
  "quality_score": 0.81,
  "risk_score": 0.24,
  "warnings": [
    "Claude usato solo come escalation per contenere budget.",
    "Tool GitHub scrittura richiede conferma Owner."
  ],
  "recommended_changes": [
    "Abilitare modello locale reviewer per ridurre costi QA.",
    "Impostare limite task a 0.20 EUR finche budget e basso."
  ]
}
```

### 15.3 LLM-as-a-Judge interno

Usare giudici AI solo con rubriche esplicite e limiti chiari.

Rubriche minime:

- completezza;
- correttezza;
- aderenza al ruolo;
- rispetto budget;
- rispetto privacy;
- qualita output;
- rischio operativo;
- necessita revisione umana.

Il judge non deve essere trattato come verita assoluta. Se possibile, affiancare test deterministici: schema JSON, lint, typecheck, checklist, cost bounds.

## 16. Auto-Improvement Loop

Dopo l'attivazione, la divisione deve migliorare usando dati reali.

### 16.1 Metriche raccolte

| Metrica | Uso |
| --- | --- |
| success_rate | Percentuale task completati senza intervento. |
| revision_rate | Quante volte il reviewer chiede correzioni. |
| owner_override_rate | Quante volte l'utente cambia scelta del sistema. |
| average_cost | Costo medio per task. |
| latency | Tempo medio completamento. |
| fallback_rate | Quante volte il modello primario fallisce. |
| tool_error_rate | Errori strumenti. |
| user_satisfaction | Feedback manuale semplice. |
| quality_judge_score | Valutazione automatica con rubrica. |

### 16.2 Proposte di miglioramento

Ryzhuk OS puo proporre:

- cambio modello primario;
- cambio fallback;
- abbassamento o aumento budget;
- modifica prompt ruolo;
- aggiunta o rimozione tool;
- nuova checklist qualita;
- creazione sub-ruolo;
- blocco modello problematico;
- passaggio a locale/free quando sufficiente.

Ogni proposta importante deve mostrare:

- cosa cambia;
- perche;
- dati usati;
- costo previsto;
- rischio;
- pulsanti `Applica`, `Simula`, `Rifiuta`, `Blocca suggerimenti simili`.

## 17. UI dettagliata

### 17.1 Pannello Auto-configurazione

| Controllo | Descrizione breve |
| --- | --- |
| Auto-configura divisione | `Genera modelli, ruoli, prompt, strumenti e budget partendo dalla descrizione.` |
| Rigenera ruoli | `Propone ruoli migliori senza cambiare gli altri dati.` |
| Rigenera modelli | `Aggiorna i modelli usando budget e benchmark piu recenti.` |
| Rigenera prompt | `Migliora le istruzioni mantenendo ruoli e modelli.` |
| Simula configurazione | `Prova la divisione su task realistici senza applicarla.` |
| Applica configurazione | `Attiva questa versione dopo la tua conferma.` |
| Blocca configurazione | `Impedisce modifiche automatiche future.` |
| Mostra motivazioni | `Spiega perche Ryzhuk OS ha fatto queste scelte.` |
| Modalita avanzata | `Mostra JSON, pesi, regole e dettagli tecnici.` |

### 17.2 Scheda ruolo

Ogni ruolo deve avere:

- nome;
- descrizione breve;
- responsabilita;
- modello primario;
- fallback;
- reviewer;
- strumenti;
- autonomia;
- budget task;
- prompt;
- output richiesto;
- checklist qualita;
- motivazione scelte;
- pulsante test ruolo.

### 17.3 Descrizioni accanto ai campi

| Campo | Copy UI |
| --- | --- |
| Modello primario | `Il modello usato di default per questo ruolo.` |
| Fallback | `Usato se il primario fallisce, costa troppo o non e disponibile.` |
| Reviewer | `Controlla il lavoro prima che venga considerato finito.` |
| Temperatura | `Valori bassi sono piu precisi, valori alti piu creativi.` |
| Context window minima | `Quantita minima di testo che il modello deve gestire.` |
| Budget per task | `Spesa massima consentita per una singola richiesta.` |
| Autonomia | `Quanto puo fare il ruolo senza chiedere conferma.` |
| Strumenti | `Funzioni che il ruolo puo usare per lavorare.` |
| Memoria divisione | `Informazioni salvate e recuperate per questa divisione.` |
| Checklist qualita | `Controlli da passare prima di consegnare.` |

## 18. Preset iniziali RyzhukAI

### 18.1 Sviluppo Web

Ruoli suggeriti:

- Solution Architect;
- Senior Developer;
- Frontend Designer;
- Integration Engineer;
- QA Reviewer;
- Security Reviewer.

Strategia modelli:

- primario coding economico;
- escalation modello forte per architettura e debug difficile;
- reviewer locale/economico;
- uso GitHub e test con conferma.

### 18.2 Design e Grafica

Ruoli suggeriti:

- Art Director;
- UI Designer;
- Visual Designer;
- Prompt Image Specialist;
- Brand Reviewer.

Strategia modelli:

- modello creativo forte per direzione;
- modello vision per screenshot/layout;
- generatore immagini quando necessario;
- reviewer coerenza brand.

### 18.3 Strategia Digitale

Ruoli suggeriti:

- Strategy Lead;
- Market Researcher;
- Funnel Analyst;
- Offer Designer;
- ROI Reviewer.

Strategia modelli:

- modello ragionamento forte per decisioni;
- web research abilitata;
- spreadsheet/calcoli;
- budget moderato con conferma su ricerche lunghe.

### 18.4 Copywriting e Contenuti

Ruoli suggeriti:

- Copy Chief;
- SEO Writer;
- Social Content Agent;
- Tone Reviewer;
- Compliance Reviewer.

Strategia modelli:

- modello forte in scrittura per testi finali;
- modello economico per bozze multiple;
- reviewer tono brand;
- controllo SEO opzionale.

### 18.5 Accoglienza Clienti e Preventivi

Ruoli suggeriti:

- Intake Assistant;
- Requirement Extractor;
- Pricing Analyst;
- Proposal Writer;
- Owner Approval Gate.

Strategia modelli:

- modello conversazionale empatico;
- structured output obbligatorio;
- nessun invio offerta senza conferma Owner;
- memoria cliente separata.

## 19. Data model

```sql
CREATE TABLE division_profiles (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  description TEXT NOT NULL,
  status TEXT NOT NULL,
  active_version_id TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE division_profile_versions (
  id TEXT PRIMARY KEY,
  division_id TEXT NOT NULL,
  version INTEGER NOT NULL,
  source_input_json TEXT NOT NULL,
  understanding_json TEXT NOT NULL,
  capability_profile_json TEXT NOT NULL,
  compiled_config_json TEXT NOT NULL,
  simulation_report_json TEXT,
  model_intelligence_snapshot_id TEXT,
  created_at TEXT NOT NULL,
  approved_at TEXT,
  approved_by TEXT,
  FOREIGN KEY(division_id) REFERENCES division_profiles(id)
);

CREATE TABLE division_roles (
  id TEXT PRIMARY KEY,
  division_version_id TEXT NOT NULL,
  name TEXT NOT NULL,
  role_blueprint_json TEXT NOT NULL,
  model_policy_json TEXT NOT NULL,
  tool_policy_json TEXT NOT NULL,
  prompt_layers_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  FOREIGN KEY(division_version_id) REFERENCES division_profile_versions(id)
);

CREATE TABLE division_config_events (
  id TEXT PRIMARY KEY,
  division_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  event_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE division_performance_metrics (
  id TEXT PRIMARY KEY,
  division_id TEXT NOT NULL,
  role_id TEXT,
  metric_name TEXT NOT NULL,
  metric_value REAL NOT NULL,
  window_start TEXT NOT NULL,
  window_end TEXT NOT NULL,
  source TEXT NOT NULL
);
```

## 20. API backend

| Metodo | Path | Scopo |
| --- | --- | --- |
| POST | `/api/divisions/autoconfig/analyze` | Analizza nome, descrizione e ruoli. |
| POST | `/api/divisions/autoconfig/generate` | Genera configurazione completa draft. |
| POST | `/api/divisions/autoconfig/simulate` | Simula task e costi. |
| POST | `/api/divisions` | Crea divisione. |
| GET | `/api/divisions/:id` | Legge divisione. |
| GET | `/api/divisions/:id/versions` | Lista versioni configurazione. |
| POST | `/api/divisions/:id/versions/:versionId/approve` | Approva versione. |
| POST | `/api/divisions/:id/versions/:versionId/activate` | Attiva versione approvata. |
| POST | `/api/divisions/:id/recommendations` | Genera proposte miglioramento. |
| POST | `/api/divisions/:id/test-role/:roleId` | Testa un ruolo. |
| GET | `/api/divisions/:id/metrics` | Metriche runtime. |

Tutti gli endpoint di generazione devono supportare `dry_run`.

## 21. Algoritmo decisionale

### 21.1 Pipeline

```text
input divisione
  -> normalizza testo
  -> classifica archetipo
  -> estrae output attesi
  -> genera capability profile
  -> genera/raffina role blueprints
  -> chiede candidati a Router Studio per ogni ruolo
  -> assegna tool da Tool Registry
  -> compila prompt layers
  -> applica budget/autonomy/privacy policy
  -> simula task
  -> produce diff e motivazioni
  -> attende conferma Owner
```

### 21.2 Scoring modello per ruolo

```text
role_model_score =
  0.30 * capability_match
+ 0.20 * expected_quality
+ 0.15 * cost_fit
+ 0.10 * speed_fit
+ 0.10 * tool_support
+ 0.10 * privacy_fit
+ 0.05 * local_history
- 0.10 * provider_risk
```

I pesi devono essere modificabili nella modalita avanzata.

### 21.3 Confidence routing

Se confidenza bassa:

- chiedere piu dettagli all'utente;
- proporre 2-3 configurazioni alternative;
- usare configurazione piu conservativa;
- obbligare simulazione prima dell'attivazione.

## 22. Governance Owner

Azioni che richiedono conferma:

- abilitare tool con scrittura;
- autorizzare spesa API;
- usare provider esterni su dati sensibili;
- cambiare modello primario di una divisione attiva;
- aumentare autonomia;
- attivare nuova fonte intelligence;
- deploy, pubblicazione o invio cliente.

La UI deve mostrare sempre:

- cosa cambia;
- perche cambia;
- impatto su costi;
- impatto su rischi;
- come tornare indietro.

## 23. Error handling

| Caso | Comportamento |
| --- | --- |
| Descrizione vaga | Chiedere 1-3 domande o usare preset conservativo. |
| Ruolo ambiguo | Proporre interpretazioni e far scegliere. |
| Nessun modello adatto | Usare locale/manuale e segnare `needs_model_config`. |
| Budget insufficiente | Modalita emergenza: locale/free + escalation manuale. |
| Tool mancante | Configurare ruolo senza tool e segnare warning. |
| Provider offline | Scegliere fallback e pianificare retry. |
| Simulazione fallita | Non permettere attivazione automatica. |
| Config conflittuale | Mostrare conflitto e bloccare apply finche risolto. |

## 24. Test e criteri qualita

### 24.1 Test unitari

- classificazione archetipo;
- capability mapping;
- role blueprint generation;
- model matching con budget;
- tool permission compiler;
- prompt compiler;
- config versioning;
- owner approval gate.

### 24.2 Test integrazione

- divisione Sviluppo Web con provider mock;
- divisione Design con vision non disponibile;
- budget zero con fallback locale;
- provider chiave invalida;
- modifica configurazione attiva;
- simulazione con task multipli.

### 24.3 Golden tests

Creare fixture per divisioni RyzhukAI:

- Sviluppo Web;
- Design e Grafica;
- Strategia Digitale;
- Copywriting e Contenuti;
- Accoglienza Clienti e Preventivi.

Ogni fixture deve avere expected output approssimato e motivazioni verificabili.

## 25. Acceptance criteria

La funzionalita e pronta quando:

- una divisione nuova puo essere configurata partendo solo da nome, descrizione e ruoli;
- la UI mostra modelli, prompt, strumenti, budget, autonomia e motivazioni;
- ogni campo importante ha descrizione breve;
- la configurazione puo essere simulata prima dell'attivazione;
- nessuna azione rischiosa viene abilitata senza conferma Owner;
- i modelli sono scelti tramite Router Studio e Model Intelligence, non hardcoded;
- budget insufficiente produce fallback locale/free;
- ogni versione configurazione e tracciata e ripristinabile;
- performance reali generano proposte di miglioramento;
- l'utente puo bloccare modifiche automatiche;
- i test coprono divisioni principali e scenari di errore.

## 26. Roadmap implementativa

### T-DIV-AUTO-01 - Schema e registry divisioni

Creare tabelle, tipi e API base per divisioni/versioni/ruoli.

### T-DIV-AUTO-02 - Understanding Engine

Classificare divisioni, output attesi, rischi e archetipi.

### T-DIV-AUTO-03 - Capability Mapper

Generare mappa capacita normalizzata e requisiti minimi modello.

### T-DIV-AUTO-04 - Role Blueprint Generator

Convertire ruoli testuali in blueprint completi.

### T-DIV-AUTO-05 - Model and Tool Matcher

Collegare Router Studio, Budget Center, Model Intelligence e Tool Registry.

### T-DIV-AUTO-06 - Prompt Compiler

Generare prompt modulari per divisione e ruolo.

### T-DIV-AUTO-07 - Simulation and Evaluation

Simulare task, costi, failure e qualita.

### T-DIV-AUTO-08 - UI Auto-Configurator

Costruire wizard e pannelli avanzati.

### T-DIV-AUTO-09 - Runtime Integration

Usare profili attivi durante esecuzione task reali.

### T-DIV-AUTO-10 - Auto-Improvement Loop

Metriche, proposte, diff e approvazione Owner.

## 27. Configurazione iniziale consigliata per RyzhukAI

Per budget basso iniziale:

- usare preset `Risparmio bilanciato`;
- modelli locali/free per bozze, revisioni leggere e classificazione;
- DeepSeek/OpenRouter per coding e task tecnici frequenti;
- Claude solo per architettura, review critica e testi/strategie di alto valore;
- conferma Owner sopra 0.20 EUR per task;
- simulazione obbligatoria per divisioni nuove;
- scrittura GitHub con conferma;
- deploy sempre Owner-only.

## 28. Nota finale

Il Division Auto-Configurator deve comportarsi come un compilatore intelligente di organizzazioni AI: prende intenzioni umane semplici e le trasforma in configurazioni operative, misurabili e sicure. Il valore non e scegliere un modello una volta, ma creare una divisione che sappia spiegare, testare e migliorare le proprie scelte nel tempo.
