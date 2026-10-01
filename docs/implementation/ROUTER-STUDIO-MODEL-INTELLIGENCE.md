# Router Studio, Model Intelligence e Fast Decision Router

Stato: specifica tecnica completa  
Data: 2026-10-01  
Repo: `RyzhukAI/RyzhukOS`  
Obiettivo: rendere Ryzhuk OS capace di usare assistente locale, provider API, modelli gratuiti e budget reali con routing intelligente, controllabile al 100% dalla UI.

## 1. Obiettivo

Ryzhuk OS deve poter decidere rapidamente quale modello usare per ogni task, senza riscrivere codice quando viene aggiunto un nuovo provider. Il sistema deve funzionare anche con budget molto basso o nullo, privilegiando locale e free tier, ma usando provider pagati quando il valore atteso giustifica il costo.

La funzione deve coprire quattro esigenze:

1. Gestire provider, chiavi API, modelli, budget, limiti, fallback e regole da una pagina UI unica.
2. Verificare una chiave API prima del salvataggio, mostrando validita, permessi/capacita e budget quando il provider lo consente.
3. Mantenere una conoscenza aggiornata dei modelli usando benchmark pubblici, dati provider, costi, prove locali e feedback utenti online.
4. Scegliere in modo veloce, spiegabile e controllabile il modello migliore per il task corrente o in coda.

Questa specifica definisce il sottosistema come componente interno di Ryzhuk OS. Le idee ispirate a router decisionali tipo Jev vanno implementate come livello strutturato interno, non come copia o dipendenza obbligatoria.

## 2. Principi non negoziabili

- Local-first: se un task puo essere risolto bene in locale, Ryzhuk OS deve preferire il locale.
- Budget-aware: ogni chiamata pagata deve avere stima costo, limite e motivo.
- Provider-agnostic: aggiungere provider o modelli non deve richiedere codice applicativo.
- No fake data: la UI non mostra budget, permessi, benchmark o costi inventati.
- Pre-save validation: una chiave API resta solo in memoria fino a conferma esplicita dell'utente.
- UI completa ma semplice: ogni controllo ha una descrizione breve accanto o sotto.
- Spiegabilita: ogni decisione del router deve essere rileggibile in un log chiaro.
- Degradazione elegante: se budget, rete o provider non sono disponibili, il sistema passa a locale/free/manuale.
- Sicurezza: nessuna chiave in log, telemetry, errori, screenshot o prompt inviati a modelli.

## 3. Glossario

| Termine | Significato |
| --- | --- |
| Provider | Servizio che espone modelli: OpenRouter, Anthropic, DeepSeek, OpenAI, Groq, Ollama, ecc. |
| Adapter | Configurazione o modulo che descrive come interrogare un provider. |
| Router | Motore che decide provider, modello, fallback e reviewer per un task. |
| Model profile | Scheda tecnica viva di un modello: costi, capacita, limiti, benchmark, reputazione, prove locali. |
| Budget profile | Regole di spesa per provider, modello, task, giorno e mese. |
| Intelligence snapshot | Versione temporale dei dati su modelli e benchmark usata dal router. |
| Evidence | Dato osservabile: benchmark, pricing, changelog, prova locale, recensione utenti, errore reale. |
| Strategy | Politica di routing: risparmio, qualita massima, bilanciato, locale, emergenza. |

## 4. Architettura

Il sottosistema e diviso in sei blocchi.

```mermaid
flowchart TD
    A[Router Studio UI] --> B[Provider Registry]
    A --> C[Budget Center]
    A --> D[Rule Builder]
    B --> E[API Key Inspector]
    F[Model Intelligence Center] --> G[Fast Decision Router]
    B --> G
    C --> G
    D --> G
    G --> H[Execution Layer]
```

### 4.1 Router Studio UI

Pagina principale di controllo. Deve permettere di creare, modificare, disabilitare e testare provider, chiavi, modelli, budget, regole, fallback e strategie.

### 4.2 Provider Registry

Registro dati-driven dei provider. Ogni provider e descritto da configurazione, schema auth, endpoint, capacita, limiti e metodi opzionali per budget/modelli.

### 4.3 API Key Inspector

Flusso sicuro di verifica pre-salvataggio. Controlla chiave, accesso, budget e limiti quando possibile.

### 4.4 Budget Center

Motore di controllo costi. Gestisce credito rilevato, budget manuale, limiti hard, riserve e priorita.

### 4.5 Model Intelligence Center

Sistema lento e profondo che raccoglie, valuta e aggiorna evidenze sui modelli.

### 4.6 Fast Decision Router

Sistema veloce che usa cache e profili gia elaborati per decidere in pochi millisecondi o pochi secondi.

## 5. Router Studio UI

Percorso consigliato: `Impostazioni > AI > Router Studio`.

La pagina deve essere un pannello operativo, non una landing page. Deve aprirsi direttamente sulla configurazione utile.

### 5.1 Layout

Sezioni principali:

| Sezione | Scopo | Descrizione breve in UI |
| --- | --- | --- |
| Panoramica | Stato globale routing, budget, provider attivi | `Vedi se Ryzhuk OS puo usare locale, free tier o API pagate.` |
| Provider | Aggiunta e gestione provider | `Collega servizi AI senza modificare codice.` |
| Chiavi API | Verifica, salvataggio e rotazione chiavi | `Controlla validita e accesso prima di salvare una chiave.` |
| Modelli | Catalogo modelli disponibili | `Abilita, disabilita e classifica i modelli usabili dal router.` |
| Budget | Limiti e strategia di spesa | `Decidi quanto Ryzhuk OS puo spendere e quando deve fermarsi.` |
| Strategie | Profili decisionali | `Scegli come bilanciare qualita, costo, velocita e privacy.` |
| Regole | Rule Builder no-code | `Crea regole chiare senza scrivere codice.` |
| Test Router | Simulatore decisioni | `Prova quale modello verrebbe scelto prima di eseguire davvero.` |
| Log Decisioni | Audit leggibile | `Capisci perche e stato scelto un provider o un modello.` |
| Ricerca Modelli | Stato aggiornamento intelligence | `Aggiorna benchmark, prezzi e reputazione dei modelli.` |

### 5.2 Panoramica

Mostrare card compatte:

- Stato assistente locale: attivo, non avviato, modello mancante, errore.
- Provider utilizzabili ora: numero attivi, numero senza credito, numero non verificati.
- Budget residuo stimato: separare automatico e manuale.
- Modalita attiva: `Risparmio`, `Bilanciata`, `Qualita massima`, `Locale`, `Emergenza`.
- Ultimo aggiornamento intelligence: data, fonti riuscite, fonti fallite.
- Ultima decisione router: task, modello scelto, costo stimato, motivo.

Ogni card deve avere un link diretto alla sezione di configurazione relativa.

## 6. Provider Registry

Il registry deve permettere provider predefiniti e provider custom.

### 6.1 Provider predefiniti

| Provider | Tipo | Budget rilevabile | Modelli rilevabili | Note |
| --- | --- | --- | --- | --- |
| OpenRouter | Aggregatore | Si, se endpoint key/limits disponibile | Si | Prioritario per free/low-budget. |
| Anthropic | Diretto | Non sempre via API pubblica | Si o configurato | Claude per analisi lunga/codice/scrittura. |
| DeepSeek | Diretto/OpenAI-compatible | Dipende da API/account | Si o configurato | Forte per costo basso e ragionamento/codice. |
| OpenAI | Diretto | Dipende da endpoint/account | Si | Utile per agentic tasks, tool use, multimodale. |
| Google Gemini | Diretto | Dipende da console/API | Si | Multimodale e contesto ampio. |
| Azure OpenAI | Enterprise | Di solito via Azure billing, non sempre API semplice | Deployment-specific | Richiede deployment name e resource. |
| Groq | Diretto | Dipende da account | Si | Velocita alta su modelli open. |
| Together AI | Diretto | Dipende da account | Si | Hosting open model economico. |
| Mistral | Diretto | Dipende da account | Si | Provider UE, buon rapporto costo/prestazioni. |
| Perplexity | Diretto | Dipende da account | Si | Ricerca web e risposte grounded. |
| SambaNova | Diretto | Dipende da account | Si | Inferenza veloce su modelli open. |
| Ollama | Locale | Non applicabile | Si | Zero costo API, dipende dalla macchina locale. |
| llama.cpp | Locale | Non applicabile | Manuale/scan | Zero costo API, modelli locali. |
| OpenAI-compatible custom | Generico | Solo se configurato | Si o manuale | Per provider futuri senza codice nuovo. |
| Manual-only provider | Generico | Manuale | Manuale | Ultima opzione se non ci sono endpoint standard. |

### 6.2 Configurazione provider

Ogni provider deve essere descritto da un documento configurabile.

```yaml
id: openrouter
name: OpenRouter
type: aggregator
enabled: true
base_url: https://openrouter.ai/api/v1
auth:
  type: bearer
  header: Authorization
  prefix: Bearer
capabilities:
  chat: true
  responses: false
  embeddings: false
  image_input: model_dependent
  tool_calling: model_dependent
  json_schema: model_dependent
discovery:
  models_endpoint: /models
  key_status_endpoint: /key
  generation_stats_endpoint: /generation?id={generation_id}
budget:
  auto_detect: true
  manual_budget_required_if_auto_missing: true
routing:
  default_enabled: true
  priority: 50
  allow_free_models: true
security:
  secret_storage: vault
  redact_headers: true
```

La UI deve esporre tutti i campi importanti senza far vedere JSON all'utente base. La modalita avanzata puo mostrare YAML/JSON con validazione schema.

### 6.3 Aggiunta provider futuro senza codice

Flusso UI:

1. `Aggiungi provider`.
2. Scegli template: `OpenAI-compatible`, `Anthropic-like`, `Local HTTP`, `Manuale`.
3. Inserisci base URL, metodo auth, endpoint modelli, endpoint chat, endpoint budget opzionale.
4. Premi `Test connessione`.
5. Se passa, scegli quali capacita dichiarare.
6. Salva provider.

Descrizione UI: `Usa questa procedura quando un nuovo servizio AI espone API compatibili o documentate. Ryzhuk OS lo potra usare senza aggiornare il codice.`

## 7. API Key Inspector e Pre-Save Validation

Quando l'utente incolla una chiave che puo trasmettere dati, Ryzhuk OS deve verificare prima di salvarla.

### 7.1 Regole di sicurezza

- La chiave resta in memoria volatile fino a conferma.
- La chiave non viene scritta in DB, log, localStorage, telemetry o crash report durante la verifica.
- Tutti i log mostrano solo fingerprint: esempio `sk-...a93f` o hash breve.
- Le richieste di test devono essere read-only o a costo zero quando possibile.
- Se un provider richiede una chiamata pagata per verificare un modello, la UI deve chiedere conferma e mostrare costo stimato.
- Se budget o permessi non sono rilevabili via API, dirlo chiaramente.

### 7.2 Flusso UI

1. Utente seleziona provider.
2. Incolla chiave nel campo segreto.
3. Ryzhuk OS avvia verifica automatica con debounce breve.
4. UI mostra stati:
   - `Formato chiave riconosciuto`
   - `Connessione in corso`
   - `Chiave valida`
   - `Modelli accessibili trovati`
   - `Budget rilevato` oppure `Budget non rilevabile via API`
   - `Permessi/capacita rilevati` oppure `Permessi non esposti dal provider`
5. Utente sceglie nome chiave, budget manuale se serve, limiti e scope interno.
6. Solo dopo click `Salva chiave`, la chiave viene cifrata e persistita.

### 7.3 Risultato inspector

```json
{
  "provider_id": "openrouter",
  "status": "valid",
  "key_fingerprint": "or-...7ad2",
  "checked_at": "2026-10-01T00:00:00Z",
  "budget": {
    "source": "provider_api",
    "currency": "EUR",
    "remaining": 9.84,
    "limit": 10.00,
    "usage": 0.16,
    "confidence": 0.9
  },
  "permissions": {
    "models_list": true,
    "chat_completion": true,
    "streaming": true,
    "tool_calling": "model_dependent",
    "embeddings": false,
    "image_input": "model_dependent"
  },
  "limits": {
    "rpm": null,
    "tpm": null,
    "daily_free_requests": 50
  },
  "warnings": [
    "Alcuni limiti non sono esposti dal provider. Usa limiti manuali per sicurezza."
  ]
}
```

### 7.4 UI copy per campi chiave

| Campo | Descrizione breve |
| --- | --- |
| Nome chiave | `Etichetta locale per riconoscere questa chiave.` |
| Provider | `Servizio AI a cui appartiene la chiave.` |
| Chiave API | `Resta in memoria finche non premi Salva.` |
| Verifica automatica | `Controlla se la chiave funziona prima di salvarla.` |
| Budget manuale | `Usalo quando il provider non espone il credito via API.` |
| Limite giornaliero | `Blocca la spesa oltre questa soglia in un giorno.` |
| Limite mensile | `Blocca la spesa oltre questa soglia in un mese.` |
| Priorita interna | `Decide quanto Ryzhuk OS preferisce questa chiave rispetto ad altre.` |
| Modalita privacy | `Impedisce invii esterni per task sensibili.` |

## 8. Model Profile

Ogni modello deve avere una scheda normalizzata. Il router non deve ragionare su stringhe libere, ma su profili.

```json
{
  "model_id": "anthropic/claude-sonnet-4.5",
  "provider_id": "anthropic",
  "display_name": "Claude Sonnet 4.5",
  "enabled": true,
  "source": "provider_discovery",
  "context_window_tokens": 200000,
  "max_output_tokens": 64000,
  "modalities": ["text", "image_input"],
  "capabilities": {
    "coding": 0.92,
    "reasoning": 0.90,
    "long_context": 0.95,
    "creative_writing": 0.88,
    "tool_calling": 0.82,
    "vision": 0.72,
    "speed": 0.55,
    "cost_efficiency": 0.45,
    "italian": 0.82
  },
  "pricing": {
    "currency": "USD",
    "input_per_million_tokens": 3.0,
    "output_per_million_tokens": 15.0,
    "last_checked_at": "2026-10-01T00:00:00Z"
  },
  "quality": {
    "benchmarks_score": 0.86,
    "community_score": 0.79,
    "local_eval_score": 0.81,
    "confidence": 0.74
  },
  "routing": {
    "default_role": "senior_reasoner",
    "allowed_task_types": ["coding", "architecture", "long_analysis"],
    "blocked_task_types": ["bulk_low_value"],
    "requires_owner_approval_above_eur": 1.0
  }
}
```

### 8.1 Capacita standard

Le capacita devono essere estendibili da UI, ma il core deve partire da queste:

| Capacita | Significato |
| --- | --- |
| reasoning | Ragionamento multi-step, pianificazione, diagnosi. |
| coding | Scrittura, refactor, debug e review codice. |
| agentic | Capacita di usare tool, seguire loop e delegare. |
| long_context | Tenuta su documenti grandi e memoria di contesto. |
| speed | Velocita percepita e tokens/sec. |
| cost_efficiency | Qualita rispetto al costo. |
| creative_writing | Scrittura, tono, idee narrative. |
| summarization | Sintesi affidabile. |
| web_grounding | Uso o integrazione con informazioni web. |
| vision | Input immagini/screenshot. |
| audio | Input/output audio. |
| structured_output | JSON/schema affidabile. |
| privacy_fit | Adeguatezza per task sensibili/locali. |
| italian | Qualita in italiano. |

## 9. Budget Center

Il Budget Center deve essere una funzione di prodotto, non solo un contatore.

### 9.1 Tipi di budget

| Tipo | Esempio | Regola |
| --- | --- | --- |
| Provider budget | 10 EUR Claude API | Limite massimo spendibile su provider. |
| Key budget | 5 EUR su una chiave specifica | Utile per chiavi condivise o test. |
| Daily budget | 1 EUR/giorno | Previene consumo accidentale. |
| Monthly budget | 50 EUR/mese | Pianificazione principale. |
| Task budget | 0.20 EUR per singolo task | Impedisce task troppo costosi. |
| Reserve budget | 2 EUR riservati emergenze | Non usabile per task normali. |
| Free quota | richieste free OpenRouter | Usata prima se qualita sufficiente. |
| Local budget | costo 0 API, consumo macchina | Non blocca per credito, ma puo avere limiti performance. |

### 9.2 Strategie di spesa

| Strategia | Comportamento |
| --- | --- |
| Locale prima | Usa locale sempre, API solo se qualita stimata insufficiente. |
| Risparmio | Usa free tier e modelli economici, upgrade solo per task critici. |
| Bilanciata | Ottimizza valore: qualita, costo, tempo e affidabilita. |
| Qualita massima | Usa i migliori modelli entro limite per task. |
| Emergenza budget | Blocca paid API, usa locale/free, chiede conferma per eccezioni. |
| Ricerca profonda | Consente modelli forti e web research, con limite e conferma. |

### 9.3 Regole hard

- Se credito rilevato <= soglia minima, provider passa in `low_credit`.
- Se budget manuale residuo <= 0, provider passa in `blocked_by_budget`.
- Se costo stimato task supera limite task, router deve chiedere conferma o usare alternativa.
- Se task e sensibile e strategia privacy richiede locale, API esterne sono escluse.
- Se un provider fallisce N volte, entra in cooldown.

### 9.4 Ledger costi

Ogni chiamata deve generare un record:

```json
{
  "id": "cost_01",
  "started_at": "2026-10-01T00:00:00Z",
  "task_id": "task_123",
  "provider_id": "openrouter",
  "model_id": "deepseek/deepseek-chat",
  "estimated_cost_eur": 0.004,
  "actual_cost_eur": 0.0037,
  "input_tokens": 2200,
  "output_tokens": 900,
  "budget_bucket": "monthly_openrouter",
  "source": "provider_generation_stats",
  "status": "confirmed"
}
```

Se il costo reale non e disponibile, usare `estimated` e segnalarlo in UI.

## 10. Model Intelligence Center

Questo sottosistema aggiorna i profili modello con ricerche approfondite periodiche.

### 10.1 Fonti

| Fonte | Uso | Peso iniziale |
| --- | --- | --- |
| Dati provider ufficiali | Modelli, prezzi, context, modalita | Alto |
| Artificial Analysis | Prezzo, velocita, latenza, intelligence comparata | Alto |
| Chatbot Arena/LMSYS | Preferenze utenti aggregate | Medio-alto |
| SWE-bench | Capacita agentica su issue reali | Alto per coding |
| LiveCodeBench | Coding aggiornato e anti-contaminazione | Alto per coding |
| Aider leaderboard | Capacita coding in workflow pratici | Medio-alto |
| Inspect AI/eval locali | Prove riproducibili interne | Alto se ben definite |
| Changelog provider | Cambi modello/prezzi/deprecazioni | Alto |
| Feedback utenti online | Segnali qualitativi e problemi ricorrenti | Medio/basso, richiede conferma |
| Log locali Ryzhuk OS | Successi, errori, costi, latenza reale | Alto per ambiente utente |

### 10.2 Pipeline intelligence

1. Scheduler avvia aggiornamento secondo frequenza configurata.
2. Collector scaricano dati pubblici/provider.
3. Normalizer converte ogni fonte in evidence comune.
4. Scorer assegna peso, recency, affidabilita e rilevanza.
5. Conflict resolver gestisce contraddizioni tra fonti.
6. Profile builder aggiorna model profile e capability scores.
7. Snapshot viene firmato/versionato.
8. Router usa solo snapshot approvato o stabile.

### 10.3 Frequenze consigliate

| Dato | Frequenza | Note |
| --- | --- | --- |
| Prezzi provider | Ogni 24 ore | Bloccare se endpoint fallisce e mantenere ultimo dato marcato stale. |
| Lista modelli | Ogni 12 ore | Aggiornare anche al salvataggio chiave. |
| Benchmark pubblici | Ogni 7 giorni | Evitare rumore e scraping aggressivo. |
| Feedback utenti web | Ogni 7-14 giorni | Richiede sintesi e scoring prudente. |
| Log locali | Continuo | Calcolo aggregato giornaliero. |
| Eval locali | Manuale o settimanale | Usare dataset piccolo e ripetibile. |

### 10.4 Scoring evidenze

Ogni evidence deve avere:

```json
{
  "source_id": "swe_bench",
  "source_type": "benchmark",
  "model_id": "provider/model",
  "capability": "coding",
  "score": 0.81,
  "confidence": 0.86,
  "weight": 0.9,
  "observed_at": "2026-10-01T00:00:00Z",
  "url": "https://www.swebench.com/",
  "notes": "Risultato usato solo per coding agentic, non per scrittura creativa."
}
```

Regola: un singolo post online non deve cambiare drasticamente un profilo. Il feedback utenti serve a rilevare problemi o confermare trend, non a sostituire benchmark e prove locali.

### 10.5 Pannello Ricerca Modelli

Controlli UI:

| Controllo | Descrizione breve |
| --- | --- |
| Aggiorna ora | `Scarica nuovi dati su prezzi, benchmark e modelli.` |
| Frequenza aggiornamento | `Decide ogni quanto Ryzhuk OS riconferma i dati.` |
| Fonti abilitate | `Scegli quali fonti possono influenzare il router.` |
| Peso fonte | `Quanto fidarsi di questa fonte nelle decisioni.` |
| Solo fonti ufficiali | `Usa solo provider e benchmark ufficiali o curati.` |
| Usa feedback utenti | `Integra segnali online, sempre con peso prudente.` |
| Ultimo snapshot stabile | `Versione dei dati usata dal router in produzione.` |
| Approva snapshot | `Rende attiva una nuova versione dopo controllo.` |

## 11. Fast Decision Router

Il router veloce non deve navigare il web durante ogni richiesta. Deve usare lo snapshot gia preparato dal Model Intelligence Center.

### 11.1 Input decisionale

```json
{
  "task_id": "task_123",
  "task_text": "Analizza questo bug e proponi una patch",
  "attachments": [{"type": "code", "tokens": 12000}],
  "constraints": {
    "max_cost_eur": 0.20,
    "max_latency_ms": 15000,
    "privacy": "normal",
    "requires_local": false,
    "requires_web": false,
    "requires_tools": true
  },
  "user_strategy": "balanced",
  "queue_priority": "normal"
}
```

### 11.2 Decisione strutturata

```json
{
  "decision_id": "route_456",
  "selected_provider": "openrouter",
  "selected_model": "deepseek/deepseek-chat",
  "strategy": "balanced",
  "estimated_cost_eur": 0.012,
  "confidence": 0.78,
  "reason_codes": [
    "coding_task",
    "budget_low",
    "good_cost_efficiency",
    "provider_has_remaining_budget"
  ],
  "fallbacks": [
    {"provider": "ollama", "model": "qwen2.5-coder", "reason": "zero_cost_local"},
    {"provider": "anthropic", "model": "claude-sonnet", "reason": "quality_upgrade_if_first_attempt_fails"}
  ],
  "approval_required": false,
  "reviewer_model": {
    "provider": "ollama",
    "model": "local-small-reviewer",
    "reason": "cheap_sanity_check"
  }
}
```

### 11.3 Fasi del router

1. Classifica task: coding, ricerca, scrittura, debug, pianificazione, UI, multimodale, batch, sensitive.
2. Calcola vincoli: budget, privacy, latenza, contesto, strumenti necessari.
3. Filtra modelli non adatti: disabilitati, senza budget, senza capacita, in cooldown.
4. Genera candidati: provider/modello/strategia/fallback.
5. Scora candidati: qualita prevista, costo, velocita, rischio, affidabilita locale.
6. Applica regole utente: blocchi, preferenze, approvazioni.
7. Produce decisione strutturata.
8. Salva log decisione.
9. Dopo esecuzione aggiorna risultati, costi e performance.

### 11.4 Formula di scoring

La formula deve essere configurabile, ma partire da:

```text
score =
  quality_weight * expected_quality
+ cost_weight * cost_efficiency
+ speed_weight * expected_speed
+ reliability_weight * provider_health
+ privacy_weight * privacy_fit
- risk_weight * estimated_risk
```

I pesi cambiano con la strategia:

| Strategia | Qualita | Costo | Velocita | Privacy | Rischio |
| --- | ---: | ---: | ---: | ---: | ---: |
| Risparmio | 0.25 | 0.40 | 0.15 | 0.10 | 0.10 |
| Bilanciata | 0.35 | 0.25 | 0.15 | 0.10 | 0.15 |
| Qualita massima | 0.55 | 0.10 | 0.10 | 0.10 | 0.15 |
| Locale prima | 0.25 | 0.20 | 0.10 | 0.35 | 0.10 |
| Emergenza budget | 0.20 | 0.55 | 0.10 | 0.10 | 0.05 |

## 12. Rule Builder no-code

Ryzhuk OS deve permettere regole avanzate senza codice.

### 12.1 Struttura regola

Formato UI: `SE [condizioni] ALLORA [azioni] ALTRIMENTI [fallback]`.

Esempi:

- SE `task type = coding` AND `budget OpenRouter > 1 EUR` ALLORA `preferisci DeepSeek via OpenRouter`.
- SE `privacy = alta` ALLORA `usa solo modelli locali`.
- SE `costo stimato > 0.50 EUR` ALLORA `chiedi conferma Owner`.
- SE `provider fallisce 3 volte in 10 minuti` ALLORA `cooldown 30 minuti`.
- SE `task richiede immagine` ALLORA `filtra modelli senza vision`.

### 12.2 Controlli UI

| Controllo | Descrizione breve |
| --- | --- |
| Nome regola | `Nome leggibile nel log decisioni.` |
| Attiva | `Abilita o disabilita senza cancellare.` |
| Priorita | `Regole con priorita piu alta vengono applicate prima.` |
| Condizioni | `Quando questa regola deve scattare.` |
| Azioni | `Cosa deve cambiare nella scelta del router.` |
| Fallback | `Cosa fare se l'azione non e possibile.` |
| Simula | `Prova la regola su task finti o reali senza spendere.` |
| Ultime attivazioni | `Mostra quando la regola ha influenzato una decisione.` |

## 13. Data model

Database consigliato: SQLite locale, con migrazione versionata.

### 13.1 Tabelle principali

```sql
CREATE TABLE ai_providers (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  type TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  base_url TEXT,
  config_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE ai_provider_keys (
  id TEXT PRIMARY KEY,
  provider_id TEXT NOT NULL,
  display_name TEXT NOT NULL,
  secret_ref TEXT NOT NULL,
  key_fingerprint TEXT NOT NULL,
  status TEXT NOT NULL,
  last_checked_at TEXT,
  inspector_result_json TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  FOREIGN KEY(provider_id) REFERENCES ai_providers(id)
);

CREATE TABLE ai_models (
  id TEXT PRIMARY KEY,
  provider_id TEXT NOT NULL,
  display_name TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  profile_json TEXT NOT NULL,
  last_seen_at TEXT,
  updated_at TEXT NOT NULL,
  FOREIGN KEY(provider_id) REFERENCES ai_providers(id)
);

CREATE TABLE ai_budgets (
  id TEXT PRIMARY KEY,
  scope_type TEXT NOT NULL,
  scope_id TEXT NOT NULL,
  currency TEXT NOT NULL,
  monthly_limit REAL,
  daily_limit REAL,
  task_limit REAL,
  reserve_amount REAL DEFAULT 0,
  manual_remaining REAL,
  auto_remaining REAL,
  source TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE ai_model_evidence (
  id TEXT PRIMARY KEY,
  model_id TEXT NOT NULL,
  source_id TEXT NOT NULL,
  source_type TEXT NOT NULL,
  capability TEXT NOT NULL,
  score REAL NOT NULL,
  confidence REAL NOT NULL,
  weight REAL NOT NULL,
  observed_at TEXT NOT NULL,
  evidence_json TEXT NOT NULL
);

CREATE TABLE ai_intelligence_snapshots (
  id TEXT PRIMARY KEY,
  status TEXT NOT NULL,
  created_at TEXT NOT NULL,
  activated_at TEXT,
  summary_json TEXT NOT NULL,
  checksum TEXT NOT NULL
);

CREATE TABLE ai_router_rules (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  priority INTEGER NOT NULL DEFAULT 100,
  rule_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE ai_routing_decisions (
  id TEXT PRIMARY KEY,
  task_id TEXT,
  selected_provider_id TEXT,
  selected_model_id TEXT,
  strategy TEXT NOT NULL,
  estimated_cost REAL,
  actual_cost REAL,
  confidence REAL,
  decision_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);
```

### 13.2 Secret storage

`secret_ref` non contiene la chiave. Deve puntare a vault locale o secret store OS. Se il vault non e disponibile, usare cifratura locale con chiave protetta e mostrare avviso.

## 14. API backend

Endpoint interni suggeriti:

| Metodo | Path | Scopo |
| --- | --- | --- |
| GET | `/api/ai/providers` | Lista provider e stato. |
| POST | `/api/ai/providers` | Crea provider da template/config. |
| PATCH | `/api/ai/providers/:id` | Aggiorna provider. |
| POST | `/api/ai/providers/:id/test` | Test connessione provider. |
| POST | `/api/ai/keys/inspect` | Verifica chiave in memoria, senza salvarla. |
| POST | `/api/ai/keys` | Salva chiave dopo conferma. |
| POST | `/api/ai/keys/:id/recheck` | Ricontrolla chiave gia salvata. |
| GET | `/api/ai/models` | Lista modelli normalizzati. |
| PATCH | `/api/ai/models/:id` | Abilita/disabilita e modifica profilo manuale. |
| GET | `/api/ai/budgets` | Stato budget. |
| PATCH | `/api/ai/budgets/:id` | Aggiorna limiti. |
| POST | `/api/ai/intelligence/refresh` | Avvia ricerca/aggiornamento dati. |
| GET | `/api/ai/intelligence/snapshots` | Lista snapshot. |
| POST | `/api/ai/intelligence/snapshots/:id/activate` | Attiva snapshot stabile. |
| POST | `/api/ai/router/simulate` | Simula decisione senza eseguire task. |
| POST | `/api/ai/router/decide` | Decisione reale per execution layer. |
| GET | `/api/ai/router/decisions` | Log decisioni. |
| POST | `/api/ai/rules` | Crea regola. |
| PATCH | `/api/ai/rules/:id` | Aggiorna regola. |

Tutti gli endpoint che possono causare spesa devono accettare `dry_run` e restituire stima costo quando possibile.

## 15. Execution Layer

Il router non deve eseguire direttamente task complessi. Deve restituire una decisione al livello di esecuzione, che poi:

1. Prepara prompt e contesto.
2. Applica redaction se necessario.
3. Esegue provider/model scelto.
4. Applica fallback su errori classificati.
5. Registra costo e latenza.
6. Aggiorna metriche locali.
7. Restituisce output all'assistente.

### 15.1 Errori provider standard

| Errore | Azione |
| --- | --- |
| invalid_key | Disabilita chiave e chiedi riconfigurazione. |
| insufficient_quota | Blocca provider per budget e prova fallback. |
| rate_limited | Cooldown e retry con backoff o altro provider. |
| model_not_found | Disabilita modello e aggiorna registry. |
| context_too_large | Prova modello long-context o compressione. |
| safety_block | Mostra motivo generico e richiedi conferma/alternativa. |
| network_error | Retry breve, poi fallback locale/free. |

## 16. UI states e copy obbligatori

Ogni sezione deve gestire stati:

| Stato | UI richiesta |
| --- | --- |
| Loading | Skeleton o spinner con testo chiaro. |
| Empty | Spiegazione breve e CTA primaria. |
| Error | Messaggio leggibile, codice tecnico espandibile. |
| Offline | Mostrare cosa funziona in locale. |
| No permission | Spiegare permesso mancante e azione richiesta. |
| Stale data | Mostrare data ultimo aggiornamento e pulsante refresh. |
| Disabled | Dire se disabilitato da utente, budget o errore. |
| Partial support | Elencare funzioni supportate e non supportate. |

Esempi copy:

- `Budget non rilevabile`: `Questo provider non espone il credito via API. Imposta un budget manuale per evitare spese impreviste.`
- `Chiave valida`: `La chiave risponde correttamente. Puoi salvarla o limitare il suo uso prima.`
- `Modello disabilitato`: `Ryzhuk OS non usera questo modello finche resta disattivato.`
- `Decisione router`: `Scelto perche offre il miglior rapporto qualita/costo con il budget attuale.`
- `Dati obsoleti`: `I dati sono piu vecchi della frequenza scelta. Puoi aggiornarli ora.`

## 17. Sicurezza, privacy e governance

### 17.1 Chiavi API

- Mai inviare una chiave a un modello AI.
- Mai mostrare chiave completa dopo salvataggio.
- Rotazione supportata: aggiungi nuova, testa, sposta traffico, revoca vecchia.
- Export configurazione deve escludere segreti.
- Backup deve cifrare i segreti o salvarli separatamente.

### 17.2 Dati task

Ogni task deve avere privacy level:

| Livello | Regola |
| --- | --- |
| public | Puo usare provider esterni se budget ok. |
| normal | Puo usare provider esterni con redaction standard. |
| sensitive | Preferisce locale, richiede provider consentiti. |
| private | Solo locale salvo conferma Owner esplicita. |

### 17.3 Approvazioni Owner

Chiedere conferma quando:

- Costo stimato supera limite task.
- Provider non verificato verrebbe usato.
- Task private vorrebbe uscire dal locale.
- Un aggiornamento intelligence vuole attivare fonte non fidata.
- Una regola nuova puo generare spesa automatica.

## 18. Test e gate locali

GitHub Actions puo non essere disponibile per billing. I gate devono funzionare localmente.

### 18.1 Test minimi

- Unit test provider registry.
- Unit test API key inspector con mock provider.
- Unit test budget rules.
- Unit test model scoring.
- Unit test router decision snapshots.
- Integration test OpenAI-compatible mock server.
- UI test Router Studio: empty/loading/error/success.
- Security test: nessuna chiave in log, DB plaintext o response non autorizzata.

### 18.2 Fixture provider mock

Creare provider finti:

| Mock | Scopo |
| --- | --- |
| valid_with_budget | Chiave valida e budget rilevabile. |
| valid_no_budget | Chiave valida, budget non esposto. |
| invalid_key | 401/403. |
| rate_limited | 429. |
| model_list_changed | Modello rimosso o aggiunto. |
| paid_validation_required | Verifica richiede chiamata pagata. |

### 18.3 Comandi gate

I comandi reali vanno allineati allo stack del repo. Target consigliati:

```bash
npm run lint
npm run typecheck
npm run test
npm run test:e2e -- router-studio
```

Se il repo usa altro tooling, documentare equivalenti in `docs/runbooks/`.

## 19. Task di implementazione

### T-ROUTER-STUDIO-01 - Provider Registry

Deliverable:

- Schema provider data-driven.
- Provider predefiniti base.
- Validazione config.
- UI lista provider.
- CRUD provider custom.

Acceptance:

- Si puo aggiungere un provider OpenAI-compatible senza codice.
- Provider disabilitato non entra nei candidati router.
- Config errata produce errore chiaro in UI.

### T-ROUTER-STUDIO-02 - API Key Inspector

Deliverable:

- Endpoint inspect senza persistenza.
- Redazione segreti.
- Test valid/invalid/no-budget.
- UI pre-save.

Acceptance:

- Una chiave incollata non appare in DB/log prima del salvataggio.
- La UI distingue chiave invalida, budget non rilevabile e provider offline.
- Salvataggio richiede conferma utente.

### T-ROUTER-STUDIO-03 - Budget Center

Deliverable:

- Tabelle budget e ledger costi.
- Limiti giornalieri/mensili/task.
- Budget manuale e rilevato.
- UI budget per provider/key/model.

Acceptance:

- Il router blocca provider senza budget.
- Il ledger mostra stimato vs reale.
- Strategia emergenza budget forza locale/free salvo conferma.

### T-ROUTER-STUDIO-04 - Model Registry e Profiles

Deliverable:

- Modelli normalizzati.
- Capacita standard.
- Override manuali UI.
- Import da provider discovery.

Acceptance:

- Si puo disabilitare un modello dalla UI.
- Ogni modello ha capacita, costi e fonte dato.
- Dati mancanti sono mostrati come mancanti, non inventati.

### T-ROUTER-STUDIO-05 - Model Intelligence Center

Deliverable:

- Collector fonti.
- Evidence store.
- Snapshot versionati.
- Scoring e conflitti.
- UI refresh/snapshot/fonti.

Acceptance:

- Il router usa solo snapshot stabile.
- Fonte fallita non rompe sistema.
- Feedback utenti ha peso prudente e tracciabile.

### T-ROUTER-STUDIO-06 - Fast Decision Router

Deliverable:

- Classificazione task.
- Candidate filtering.
- Scoring configurabile.
- Decision JSON.
- Fallback e reviewer.
- Log decisioni.

Acceptance:

- Simulatore mostra provider/modello/costo/motivi.
- Decisione rispetta budget e privacy.
- Fallback locale/free disponibile in low budget.

### T-ROUTER-STUDIO-07 - Rule Builder

Deliverable:

- UI no-code SE/ALLORA.
- Validazione regole.
- Priorita e attivazione.
- Simulazione regole.

Acceptance:

- Utente crea una regola senza scrivere JSON.
- Regola mostra ultime attivazioni.
- Regola per costo alto richiede conferma Owner.

### T-ROUTER-STUDIO-08 - Local Assistant Integration

Deliverable:

- Collegamento assistente locale al router.
- Fallback locale se API non configurata.
- Messaggi chiari quando manca chiave.
- Modalita offline.

Acceptance:

- Click sull'assistente non mostra solo errore generico di chiave mancante.
- Se non ci sono API, propone modelli locali/free configurabili.
- Se budget esiste, usa strategia scelta.

## 20. Criteri di accettazione globali

La funzione e pronta quando:

- L'utente puo configurare provider, chiavi, budget, modelli e regole solo dalla UI.
- Una nuova chiave viene verificata prima di essere salvata.
- Budget e permessi sono mostrati se rilevabili, altrimenti la UI dice esattamente cosa non e rilevabile.
- Il router sceglie provider e modello con motivazioni leggibili.
- Il sistema funziona anche senza soldi usando locale/free.
- La ricerca intelligence aggiorna dati reali e conserva storico/snapshot.
- Nessuna aggiunta provider futura richiede modifiche al core, se il provider rientra nei template supportati.
- Tutti i controlli hanno descrizione breve visibile.
- Tutte le azioni costose o rischiose richiedono conferma quando superano limiti.
- I test locali coprono routing, budget, provider mock e sicurezza segreti.

## 21. Prima configurazione consigliata per budget basso

Con budget iniziale circa 10 EUR Claude API, 10 EUR OpenRouter e 3-4 EUR DeepSeek:

1. Strategia globale: `Risparmio`.
2. Locale: abilitato come prima scelta per task semplici, bozze, sintesi leggere e test.
3. OpenRouter: usare free models quando punteggio sufficiente; limite task basso.
4. DeepSeek: preferito per coding economico se budget disponibile.
5. Claude: riservato a architettura, debug difficile, scrittura importante, review critica.
6. Conferma Owner: obbligatoria sopra 0.20 EUR per task finche budget e basso.
7. Reserve budget: almeno 2 EUR su Claude/OpenRouter per emergenze.

Questa configurazione non deve essere hardcoded: deve essere un preset modificabile in Router Studio.

## 22. Note implementative finali

- Il router deve essere deterministico a parita di input, snapshot e regole.
- Ogni decisione deve poter essere riprodotta usando `decision_json` e snapshot id.
- Il sistema deve distinguere tra `provider non configurato`, `chiave invalida`, `budget finito`, `modello non disponibile`, `rete assente` e `policy privacy`.
- Le API esterne usate per intelligence devono rispettare rate limit e robots policy quando applicabile.
- Le fonti web non ufficiali devono essere citate internamente come evidence, con data e confidenza.
- Gli override manuali dell'utente hanno priorita sulle stime automatiche, ma devono essere visibili nel log decisionale.
- Il design deve rimanere compatibile con futuri provider, futuri benchmark e futuri modelli locali.
