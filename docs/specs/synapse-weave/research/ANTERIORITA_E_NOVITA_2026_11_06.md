# Ricerca di anteriorità e combinazioni proposte — 2026-11-06

**Perimetro:** strumenti pubblici e documentazione ufficiale disponibile al 6 novembre 2026; verifica esplorativa, non ricerca brevettuale, non audit del codice di tutti i progetti, non garanzia di primato mondiale. **Nessuna SPEC è attestata come «mai esistita»**; individuiamo combinazioni *non riscontrate nei prodotti esaminati* e testiamo differenze operative.

## 1. Matrice dell'anteriorità

| Precedente esistente | Già presente e verificabile | Impatto sulle nuove SPEC | Fonte |
|---|---|---|---|
| OpenAI Symphony | Lavoro continuativo da board a coding agent | Director esiste già come categoria: non rivendicare orchestrazione automatica | https://openai.com/index/open-source-codex-orchestration-symphony/ |
| OpenAI Agents SDK/API | Handoff, tracing, agenti concorrenti in sandbox | Nessuna novità nel lanciare subagent; novità da testare nel CIR 008 | https://developers.openai.com/api/docs/guides/agents-api/multi-agent |
| Claude multiagent | Deleghe e workflow dinamici con contesti separati | Non rivendicare parallelismo come invenzione | https://platform.claude.com/docs/en/managed-agents/multiagent-orchestration |
| Letta | Memory blocks anche condivisi tra agenti | CIR 008 non è semplice memoria condivisa; serve compilazione verificabile con versioni/prove | https://docs.letta.com/v1-sdk/concepts/stateful-agents |
| GitHub Spec Kit | SPEC→plan→task→implement, processi estensibili | SpecDNA 010 deve aggiungere deriva *bidirezionale* controllata e grafi requisiti→prove→runtime | https://github.github.com/spec-kit/ |
| Temporal | Event history, recovery, replay deterministico dei workflow | FutureFork 009 non è un banale replay; testare ranking di alternative con stessa prova e costi | https://docs.temporal.io/workflows |
| StateFork | Branching di ambienti per agenti | Snapshot di ambienti già esistenti; valore del collegamento a SPEC, receipts e scelta finale | https://alex-xjk.github.io/post/statefork/ |
| Simulti | Simulazione task coding con rami paralleli | FutureFork non è primo framework di scenari alternativi | https://simulti.io/docs |
| counterfact-labs/counterfact | Diagnosi controfattuale multi-agente | DisputeLab 014 deve distinguersi su controversie *pre-commit* e test decisivo con policy | https://github.com/counterfact-labs/counterfact |
| Voyager e ASPIRE | Librerie skill apprese dal feedback | SkillFoundry 011 non è la prima self-skill; focus su promozione con permessi, prove e rollback | https://voyager.minedojo.org/ ; https://research.nvidia.com/labs/gear/aspire/ |
| OpenEvolve | Evoluzione automatica di codice multi-candidato | TrialMarket non è ricerca evolutiva; è allocazione economica e audit cross-provider | https://github.com/algorithmicsuperintelligence/openevolve |
| DSPy/MIPROv2 | Ricerca e ottimizzazione di prompt su metriche | TrialMarket 013 deve confrontare task e agenti, non solo prompt | https://dspy.ai/current/api/optimizers/MIPROv2/ |
| Hypothesis | Test property-based e stateful | Verification Compiler 016 genera piani guidati da trace e lacune della SPEC, non inventa property testing | https://hypothesis.readthedocs.io/en/latest/stateful.html |
| Lavori 2026 su test metamorfici multi-agente | Test da specifiche sono già studiati | La novità candidata è il legame con proof receipt e gate per singolo requisito | https://ieeexplore.ieee.org/abstract/document/11645237 |
| in-toto | Tracciabilità e attestazioni di supply chain | TrustGate 006 non rivendica attestazioni; Verification Compiler 016 usa evidenze in modo più granulare | https://in-toto.io/docs/ |
| OpenTelemetry GenAI | Tracing agent/model/tool | Non reinventare log telemetria; adattare semantica esistente | https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-agent-spans.md |
| Automerge CRDT | Merge concorrente di dati | Nessuna pretesa che coediting sia nuovo; integrità semantica da verificare | https://automerge.org/docs/ |
| Model Context Protocol | Scambio standard di tool/resources | Supporto via adapter, senza dipendenze protocollari nel core | https://modelcontextprotocol.io/specification/2026-07-28 |
| Agent2Agent | Scambio di task e artefatti tra agenti | CIR 008 mantiene identità e prove *interne*, A2A eventuale trasporto esterno | https://github.com/a2aproject/A2A |
| Direttiva UE 2009/24/CE | Regole di osservazione e decompilazione per interoperabilità | CleanRoom 015 deve adottare legal gate e licenze, non aggirarle | https://eur-lex.europa.eu/legal-content/IT/TXT/?uri=celex%3A32009L0024 |

## 2. Nove ipotesi progettuali originali

| SPEC | Ipotesi differenziante *da verificare* | Rischio principale | Prova per decidere se vale la pena |
|---|---|---|---|
| 008 ThoughtBridge | Schema epistemico + compiler multifornitore + delta causale + ACL che conserva gli stessi riferimenti | perdita di contesto critico | benchmark 2 modelli vs cronologia intera, qualità e token |
| 009 FutureFork | alternative su head/SPEC congelata + receipt uniforme + scelta per qualità/costo/rischio | simulazione non fedele | 10 regressioni note con vincitori spiegabili e nessun side effect |
| 010 SpecDNA | drift semantico bidirezionale codice↔SPEC, ma SPEC approvata intoccabile senza owner | oracoli incompleti | trovare regressione che test generati dal codice non trovano |
| 011 SkillFoundry | scoperte da trace + skill con autorizzazione legata a hash + holdout + rollback | escalation/self-modifica | 1 skill semplice generata, testata e revocata |
| 012 FailureVaccine | controesempi verificati → test adattati con precondizioni, tra progetti autorizzati | false positività/leak | 3 difetti trasferiti e casi non applicabili rispettati |
| 013 TrialMarket | comprare prove marginali con ledger, stop loss e baseline, non opinioni | overhead maggiore del risparmio | costo totale più basso a pari qualità su prove ripetute |
| 014 DisputeLab | dibattito → ipotesi falsificabili → test discriminante minimo → esito inconclusivo onesto | test non decisivo | disputa reale chiusa da test riproducibile, non da voto |
| 015 CleanRoom Studio | comportamento autorizzato → SPEC/fixture ripulite → implementazione indipendente → report legale | licenze e compatibilità incompleta | porting interno su progetto open source lecito con provenienza |
| 016 Verification Compiler | costruire il *piano di prova mancante* da requisito/rischio/trace prima del gate | falsi oracoli e costo | rilevare difetto ignorato dalla suite baseline con prova spiegata |

## 3. Cosa non consideriamo originale
- Memoria condivisa tra agenti; Git worktree; file edit in parallelo; CRDT; snapshot/replay; tracing; agenti che programmano; SPEC-driven; self-repair; generazione automatica di test; reverse engineering; agent debate; evoluzione di prompt; provenance attestata.
- Nessuna delle nove SPEC garantisce la primogenitura di una **combinazione**: per dimostrarla servirebbero ricerche accademiche, commerciali e brevettuali più ampie, con review indipendente.
- Nuovo nome ≠ nuova invenzione. Una SPEC viene mantenuta se supera un **benchmark oggettivo** contro le alternative esistenti e se i costi di manutenzione sono giustificati.

## 4. Osservazioni 2026 che cambiano il piano
- I benchmark pubblici di coding agent sono soggetti a contaminazione e problemi delle suite; usare casi interni e holdout, non un numero di leaderboard come prova. https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/ ; https://openai.com/index/separating-signal-from-noise-coding-evaluations/
- Non ogni test approvato prova un sistema; property-based/metamorphic testing può trovare controesempi, ma la validità dell'oracolo è separata dall'esito. https://hypothesis.readthedocs.io/en/latest/stateful.html
- Non trasferire prompt KV e ragionamenti privati tra provider: il progetto usa artefatti esterni, hash e receipt, non stati interni proprietari.
- La norma UE 2009/24/CE non dà un permesso generale per clonare software. https://eur-lex.europa.eu/legal-content/IT/TXT/?uri=celex%3A32009L0024

## 5. Metodo di confronto da ripetere
1. Definire per ogni SPEC il comportamento misurabile e una baseline realistica.
2. Esaminare annualmente sistemi analoghi, inclusi nuovi prodotti commerciali che non pubblicano il codice.
3. Aggiungere evidenza: screenshot non bastano; servono docs, issue, demo riproducibili, note di rilascio.
4. Se un prodotto già soddisfa integralmente il protocollo proposto, sospendere sviluppo interno e valutare costo/dipendenze/licenza.
5. Tracciare matrice `antecedent_claim`, `source_url`, `date_checked`, `novelty_claim`, `falsification_probe`, `status`.