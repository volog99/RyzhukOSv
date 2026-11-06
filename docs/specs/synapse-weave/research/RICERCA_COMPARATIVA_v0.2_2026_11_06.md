# Ricerca comparativa — Synapse + Weave / 6 novembre 2026

**Scopo:** distinguere elementi esistenti, componenti riusabili e lacune da affrontare nella progettazione. Fonti pubbliche verificabili in calce e nelle righe; non è una ricerca brevettuale e non dimostra l'originalità assoluta dell'architettura proposta.

## 1. Risultati più utili

| Soluzione | Che cosa è documentato | Perché non basta da sola | Decisione Ryzhuk |
|---|---|---|---|
| Claude Code Agent Teams | sessioni Claude con task condivisi, messaggi e team lead; funzione segnalata sperimentale; stesso file sconsigliato | non introduce un gate transazionale cross-provider che verifichi ogni composizione | integrare solo via adapter ufficialmente supportato; coordinamento autorevole in Weave |
| OpenAI Codex / worktrees | conversazioni e task paralleli su ambienti worktree separati; subagent con contesti distinti | i worktree evitano collisioni immediate di scrittura ma non decidono compatibilità semantica | usarli come viste isolate temporanee |
| Git worktree | più directory di lavoro collegate a un repository | non descrive requisiti e non prova correttezza del merge | base Git, non sostituto gateway |
| Automerge | CRDT: merge di documenti concorrenti, conflitti consultabili | la convergenza testuale non implica codice valido | utile per bozze SPEC / note, non per codice produttivo |
| Tree-sitter | parser incrementale e albero sintattico | AST da solo non verifica comportamento; supporto linguaggi non uniforme | fondamento per changed-symbol extraction |
| ast-grep | ricerca e riscrittura strutturale tramite AST | una codemod corretta non risolve tutte le dipendenze semantiche | studio e possibile integrazione selettiva |
| OpenHands / SDK | workspace per agenti, strumenti, sandbox Docker/Process/Remote; supporto vari modelli | sandbox isola esecuzione, non garantisce consenso del progetto | riuso idee per runtime; mai dare accesso diretto al canonical head |
| LangGraph | workflow a grafo con stato condiviso e reducer | stato grafo ≠ stato filesystem/versioni con gate di commit | riferimento per DAG del Director; core semplice inizialmente |
| Temporal | workflow persistenti, recupero da crash e attività | sistema più pesante per un MVP locale a bassa concorrenza | non dipendenza obbligatoria; rivalutare con benchmark |
| NATS JetStream | stream persistenti, at-least-once delivery, replay | necessita idempotenza consumer; non produce exactly-once end-to-end | opzionale per scalare multi-host; outbox locale prima |
| SQLite WAL | letture concorrenti + singola scrittura per DB, stesso host | non supporta writer DB sicuri su host multipli via filesystem di rete | per MVP singolo leader locale; remoti via API |
| Open Policy Agent | policy dichiarative esterne all'agente | motore da integrare e mantenere, non isola il codice da solo | valutare per TrustGate; regole statiche P0 |
| Docker rootless | daemon e container senza root per mitigare rischi | non è una sandbox assoluta; Docker socket host pericoloso | profilo minimo isolamento e test avversari |
| Sigstore/in-toto | attestazioni firmate su artefatti e provenienza | una firma attesta origine, non qualità intrinseca dei test | schema compatibile, senza obbligare tool esterno P0 |
| MCP | protocollo comune per tool e contesto | adattatore di tool non è stesso stato canonico né enforcement | esporre interfaccia opzionale per adapter, non centro logico |

## 2. Scelte tecniche ordinate per utilità

### Da utilizzare **subito** come principi
- Git worktree per ambienti isolati e sincronizzazione con Git per esportare revisioni approvate.
- SQLite WAL su un solo host con unico writer logico; content-addressed blobs, manifest e outbox.
- Contratti typed JSON per tasks, IBCT, gate receipts ed eventi.
- AST/CST per confronti strutturali in un linguaggio iniziale, con fallback seriale.
- Un workflow DAG minimale: stati persistenti, lease, heartbeat, retry, checkpoint.
- Test in sandbox effettivamente isolata, senza segreti reali; owner policy ed audit.

### Da studiare/integrare dopo il MVP
- Tree-sitter e ast-grep per lingue multiple, verificando portabilità e licenze delle versioni incluse.
- CRDT per bozze di SPEC editabili live; pubblicazione di SPEC resta congelata e versionata.
- OPA per policy più complesse e aggiornamenti verificabili.
- NATS/Temporal solo con evidence di bisogno multi-host/durability reale.
- Telemetria generativa compatibile con OpenTelemetry quando matura nel runtime scelto.

### Da mantenere esplicitamente sperimentale
- Modifica della **stessa funzione** da due agenti con composizione automatizzata e garanzia di corretta funzionalità.
- Cache neurale KV cross-provider, indisponibile sulle API proprietarie standard.
- Collaborazione carattere-per-carattere di agenti in shell senza wrapper/capability comune.
- Consenso semantico tra agenti che sostituisca prove o decisioni umane.

## 3. Innovazione proposta, senza affermare unicità assoluta

L'elemento progettuale distintivo non è «più agenti nello stesso repo», pratica già disponibile. È la combinazione di:

1. **IBCT**: ogni modifica contiene un'intenzione e i requisiti SPEC che intende soddisfare.
2. **Unico head logico** con promozione CAS, senza scritture dirette dei worker.
3. **Semantic Fusion**: riconciliazione per livello struttura + dipendenze + invarianti + gate.
4. **Synapse Causal Attention**: quando cambia codice o SPEC, invalidazione dei risultati degli altri agenti e della cache, con refresh al checkpoint.
5. **Evidence-based workflow**: task complete soltanto dopo artefatti e receipt legate alla revisione esatta.
6. **Selettore controllato dall'utente** con policy di rischio/spesa e scelta automatica solo entro limiti.

Può diventare una combinazione originale utile, ma non è una rivendicazione di prior art o un fatto dimostrato che «non esista nulla di simile».

## 4. Note sul codice esterno, riuso e licenze

La scelta tra **dipendenza**, **vendoring di parti**, **reimplementazione della funzione** e **semplice studio** deve essere fatta caso per caso. La licenza non decade perché Ryzhuk OS è privato, non venduto o non distribuito. Anche reverse engineering e copia di codice devono rispettare copyright e licenze; clonare una funzionalità non autorizza copiare materiale protetto senza condizioni.

Licenze dei repository verificate in questa ricerca (controllare la versione/commit reale prima dell'integrazione):
- Tree-sitter MIT: https://github.com/tree-sitter/tree-sitter
- ast-grep MIT: https://github.com/ast-grep/ast-grep
- Automerge MIT: https://github.com/automerge/automerge/blob/main/LICENSE
- OpenHands MIT per repo principale indicato: https://github.com/OpenHands/openhands
- Open Policy Agent Apache-2.0: https://github.com/open-policy-agent/opa
- NATS Server Apache-2.0: https://github.com/nats-io/nats-server
- Temporal Server MIT: https://github.com/temporalio/temporal/blob/main/LICENSE
- Model Context Protocol: transizione di licenze per contributi tra MIT e Apache-2.0, docs separati; verificare **file e commit**: https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/LICENSE

Non viene incluso codice terzo nel pacchetto di specifiche. I nomi di tool sono riferimenti per implementazione futura.

## 5. Fonti primarie e consultabili

### Agenti e orchestrazione
- Claude Code Agent Teams (documentazione ufficiale): https://code.claude.com/docs/en/agent-teams
- Codex Worktrees (documentazione): https://learn.chatgpt.com/docs/environments/git-worktrees
- OpenAI multi-agent (API): https://developers.openai.com/api/docs/guides/agents-api/multi-agent
- OpenAI Agents runtime overview: https://developers.openai.com/api/docs/guides/agents
- OpenHands SDK / architettura: https://github.com/OpenHands/openhands
- OpenHands Sandbox Overview: https://docs.openhands.dev/openhands/usage/sandboxes/overview
- LangGraph Graph API: https://langchain-ai.github.io/langgraph/how-tos/multi-agent-network/
- Temporal workflow execution: https://docs.temporal.io/workflow-execution

### File, merge, concorrenza
- Git worktree: https://git-scm.com/docs/git-worktree
- Automerge conflicts: https://automerge.org/docs/reference/documents/conflicts/
- Tree-sitter: https://tree-sitter.github.io/
- ast-grep: https://github.com/ast-grep/ast-grep
- SQLite WAL: https://www.sqlite.org/wal.html
- NATS JetStream: https://docs.nats.io/concepts/jetstream

### Sicurezza e attestazione
- Open Policy Agent docs: https://www.openpolicyagent.org/docs
- Docker rootless: https://docs.docker.com/engine/security/rootless/
- Docker security surface: https://docs.docker.com/engine/security/
- Sigstore attestations: https://docs.sigstore.dev/cosign/verifying/attestation/
- MCP spec: https://github.com/modelcontextprotocol/modelcontextprotocol
- OpenTelemetry GenAI attributes: https://opentelemetry.io/docs/specs/semconv/registry/attributes/gen-ai/

## 6. Ipotesi aperte da verificare in test e benchmark

- Capacità esatte e disponibilità di accesso programmatico dei provider per il proprio account/licenza.
- Quanti conflitti «stesso simbolo» sono automaticamente risolvibili senza regressioni? (Non noto.)
- L'overhead di più agenti riduce o aumenta il costo totale nel tipo di task desiderato? (Non noto.)
- Quale modello sia migliore per SPEC, patch, review e gate nei repository reali? (Dipende da benchmark.)
- Quale sandbox implementare su PC Windows/Ubuntu e VPS senza compromettere sicurezza/costi?
- Quali API e formati file usano i repository correnti Ryzhuk OS e RyzhukAssistant? Richiede audit concreto del codice prima di implementazione.

**Conclusione:** la prossima tappa non è aggiungere altri agenti a caso: è verificare un ciclo end-to-end *spec → patch concorrenti → fusion → gate → commit → cache invalidation* su un repository piccolo, con due adapter reali e log completi.