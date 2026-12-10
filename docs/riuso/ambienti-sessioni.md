# Riuso: ambienti di lavoro e sessioni degli agenti (2026-12-10)

Licenze lette dal campo `license.spdx_id` di `gh api repos/<r>` (GitHub la ricava dal file LICENSE); date = ultimo push.

## A. Cosa esiste già nel progetto (file:simbolo)

| Pezzo | Dove | Fa già | Manca |
|---|---|---|---|
| Recinto percorsi / worktree logico | `ryzhuk_os/worktree.py:Worktree`, `confined_path` | Cartella confinata per agente, capacità, read/write/list/destroy (98 righe) | NON è un `git worktree`: nessun branch, nessun collegamento a repo esistente, nessun elenco/stato |
| Recinto Docker | `ryzhuk_os/sandbox.py:wrap`, `available` | Comando in contenitore usa-e-getta (`python:3.12-slim`, rete `none`, cwd montata in /work), ripiego se Docker manca | Un solo profilo fisso; nessun contenitore persistente per ambiente, né immagine/mount/rete configurabili, né log del contenitore |
| Preparazione cwd/recinto per CLI | `ryzhuk_os/enclosure.py:prepare`, `choose_cwd`, `empty_workdir`, `is_claude_code` | Sceglie cwd e confinamento per l'agente | Solo Claude Code riconosciuto per nome; niente profili per Codex/Goose/Aider/OpenHands |
| Lancio CLI esterna | `ryzhuk_os/providers.py` ~r.949-969 (`enclosure.prepare`, `cwd=`) | Esegue una CLI di terzi come processo con cwd del worktree | Nessuna sessione lunga: parte, risponde, finisce; nessun protocollo strutturato (ACP) |
| Motori esterni (formato comune) | `docs/implementation/UNIFIED-OSS-ENGINE-BASE.md`, STATO-SVILUPPO r.40 | Formato richiesta/esito per OpenHands, MAF, CrewAI, Agent Zero, LangGraph | «Manca una consegna effettiva» (STATO): è solo contratto |
| Terminale agente interno | `ryzhuk_os/hub.py:Hub.run_terminal`, `_terminal_for` (r.956-1016), `_terminal_confined` | Un terminale con stato per agente, gate "terminale", dentro Docker se c'è | Niente vista dal vivo né gestione dalla plancia |
| Sessioni terminale persistenti | `ryzhuk_os/terminal_sessions.py:TerminalSessionManager`, `TerminalSession` (attach/detach con cursore, write, resize, cancel, transcript redatto) ; `server.py:302,624` | PTY/ConPTY vivi oltre il cambio pagina, profili PowerShell/CMD/Bash/SSH, riconnessione, `pywinpty` già extra `term` | Niente profili "agente di codice"; niente pausa/ripresa; nessun legame sessione-ambiente-costi |
| Lease/watchdog/recupero | `ryzhuk_os/compute/control.py:ControlService`, `lease_manager.py`, `watchdog.py`, `recovery.py`, `isolation.py:WorkspaceIsolation` | Macchina a stati dei lease (route_to), watchdog, recupero, isolamento workspace | Pensata per risorse di calcolo, non collegata alle sessioni agente |
| Spazio operativo per agente | `ryzhuk_os/agent_workspace.py:AgentWorkspace` | Inbox, bus messaggi, artefatti per agente | Non contiene ambiente/sessione |
| Progetti | spec `2026-12-09-progetti-design.md` (§2 area Progetti, §5 GitHub copie locali e branch, §7 codice non fidato, §10 mappa riuso, §11 tappe) | Elenco/Riprendi progetti, clone, branch propri, regole sicurezza | È spec: gestione ambienti/sessioni non c'è |
| Spec squadra | `2026-12-08-plancia-squadra-design.md` r.179, 265, 308, 356 | CLI vede solo il worktree dell'agente, osservatore diff a polling, worktree per agente (da fare) | Da costruire; è il punto naturale in cui innestare questa funzione |
| Spec ufficio §31 | `2026-09-23-...-design.md` r.400-406 | Centro attività (terminali, pausa, annulla, ripresa), «Environment Manager» (runtime, venv, servizi, porte) | Solo testo; §17/§18 (Home/GitHub Workspace) idem |
| Gitea locale | `docs/implementation/LOCAL-FORGE-GITEA-WORKSPACES.md` | Progetto futuro (Gitea in Docker + API) | Non implementato; non serve per ambienti, serve solo per un forge privato |

## B. Fuori (online)

| Pezzo | Fonte | Licenza (verificata) | Attività | Uso | Cosa fa risparmiare | Adattamento | Rischi |
|---|---|---|---|---|---|---|---|
| ACP, specifica + schema | https://github.com/agentclientprotocol/agent-client-protocol | Apache-2.0 | push 2026-12-09, 4853 stelle | copia adattata dello schema / idea | Protocollo JSON-RPC su stdio per pilotare agenti di codice: sessioni, prompt, permessi, diff; evita un adattatore diverso per CLI | Client ACP minimo in Python che parla stdio con agenti ACP | Non tutte le CLI lo parlano nativamente |
| ACP SDK Python (client) | https://github.com/agentclientprotocol/python-sdk | Apache-2.0 | push 2026-12-10 | copia adattata (nuova dipendenza: ok del capo) | Client ACP già fatto per Python | Copiare solo il client stdio, o proporre dipendenza | Giovane (357 stelle); verificare compatibilità 3.10 |
| Adattatore ACP per Claude Code | https://github.com/agentclientprotocol/claude-agent-acp (ex zed-industries/claude-code-acp) | Apache-2.0 | push 2026-12-10 | programma esterno (Node) | Claude Code pilotabile come sessione ACP senza scrivere nulla | Lanciarlo come processo, con cwd = ambiente | Richiede Node; parte dal SDK Claude |
| Codex via ACP | https://github.com/zed-industries/codex-acp | NOASSERTION (nessuna licenza dichiarata), ARCHIVIATO | 2026-07 | solo idea | Mostra che Codex si pilota via ACP | Riferirsi invece a `openai/codex` (Apache-2.0, 2026-12-10), che ha modalità app-server | Archiviato, senza licenza: non copiare |
| Goose (ACP + CLI) | https://github.com/block/goose | Apache-2.0 | push 2026-12-09, 57k stelle | programma esterno | Agente già pronto, lo si lancia in sessione | Profilo "goose" in terminal_sessions | Dettagli ACP di Goose da verificare |
| OpenHands | https://github.com/All-Hands-AI/OpenHands | MIT | push 2026-12-10 | programma esterno (Docker) | Agente con ambiente a contenitore proprio | Consegna reale (manca oggi, STATO r.40) | Pesante; gestisce già i suoi contenitori |
| Aider | https://github.com/Aider-AI/aider | Apache-2.0 | push 2026-05-22 (fermo da ~7 mesi) | programma esterno (PTY) | Nessuno oltre il lancio | Profilo terminale | Poco attivo |
| agentapi (coder) | https://github.com/coder/agentapi | MIT | ARCHIVIATO (README: deprecato) | copia adattata solo dell'idea | Esempio di HTTP+SSE sopra un terminale per Claude/Goose/Aider/Codex: messages, status stabile/in corso, events | Riscrivere: stato "stabile/in corso" dall'analisi dello schermo | Archiviato; l'analisi dello schermo è fragile |
| Worktrunk | https://github.com/max-sixty/worktrunk | Apache-2.0 | push 2026-12-10, 13k stelle | programma esterno o idea | Gestione `git worktree` per agenti paralleli (crea, elenca, rimuove, hook) | Chiamare `git worktree` direttamente; copiare le regole di naming/cleanup | CLI Rust: dipendenza binaria |
| Superset | https://github.com/superset-sh/superset | MIT | push 2026-12-10, 17k | idea / copia adattata | Plancia desktop con più agenti, ognuno in worktree, terminali, diff | Modello UI e ciclo di vita ambiente | Stack Electron/TS: si prende solo il disegno |
| Emdash | https://github.com/generalaction/emdash | Apache-2.0 | push 2026-12-10 | idea | Plancia multi-agente con worktree per sessione | Ciclo di vita e stati | Stack TS |
| Vibe Kanban | https://github.com/BloopAI/vibe-kanban | Apache-2.0 | push 2026-12-05 | idea | Task → worktree → agente (Claude, Codex, ecc.) → diff/PR | Mappa da Work Order a worktree+sessione | Stack Rust/TS |
| Crystal | https://github.com/stravu/crystal | MIT | push 2026-02-26 (fermo) | idea | Sessioni Claude Code in worktree | Come sopra | Probabile successore Nimbalyst: poco attivo |
| claude-squad, Mux | https://github.com/smtg-ai/claude-squad ; https://github.com/coder/mux | AGPL-3.0 entrambi | attivi | (a) esterno oppure (b) idea; copia solo con ok capo | Gestione sessioni tmux+worktree | Niente copia | AGPL: ok solo per uso personale come da AGENTS.md |
| tmux | https://github.com/tmux/tmux | ISC | push 2026-12-10 | programma esterno | Sessioni persistenti: attach/detach, pausa | Solo su Linux/WSL; su Windows c'è già ConPTY (`terminal_sessions.py`) | Non nativo su Windows |
| Dev Containers (CLI) | https://github.com/devcontainers/cli | MIT (spec: CC-BY-4.0) | push 2026-12-10 | programma esterno / formato | `devcontainer.json` come descrizione dell'ambiente (immagine, mount, variabili, strumenti) e `devcontainer up` | Ambiente = `devcontainer.json` generato dalla plancia | Richiede Node e Docker |
| sandbox-runtime (Anthropic) | https://github.com/anthropic-experimental/sandbox-runtime | Apache-2.0 | push 2026-12-02 | programma esterno / idea | Recinto a livello di SO senza contenitore (fs+rete) | Alternativa a Docker | Supporto Windows da verificare (non verificato) |
| cmux (manaflow) | https://github.com/manaflow-ai/cmux | NOASSERTION (non verificata) | attivo | solo idea | — | — | Licenza non chiara: non copiare |

## Verdetto

L'idea esiste in forma di prodotti (Superset, Emdash, Vibe Kanban, claude-squad, Mux, Crystal), ma tutti sono app TS/Rust/Go per macOS-Linux, non plance Python integrate con permessi, vault e registro: non si adottano, si imita il disegno (ambiente = worktree git + contenitore + sessione). Dal progetto si tiene `terminal_sessions.py` (PTY persistente, riconnessione) come base del terminale dal vivo, `sandbox.py` come recinto e `worktree.py` come recinto dei percorsi; si scrive la parte centrale: un modulo `Environment` (worktree git reale, contenitore persistente, segreti dal vault, permessi dal gate) e un `AgentSession` (stato, costi, pausa/ripresa, stop, delete) col contratto in `contracts/`.
Consigli: (1) piloti esterni via ACP: client minimo dallo schema Apache-2.0 + adattatore `claude-agent-acp` come processo, il resto (Goose, Codex, OpenHands, Aider) come profili terminale PTY; (2) worktree: `git worktree` diretto, con le regole di Worktrunk/Vibe Kanban come idea; (3) ambiente descritto in formato devcontainer.json (solo formato, senza la CLI) sopra `sandbox.py`.
Pausa vera: per i processi non esiste in ConPTY; va con sospensione dei processi (psutil, già nel progetto? da verificare) o con `docker pause`; ACP offre solo annulla.
