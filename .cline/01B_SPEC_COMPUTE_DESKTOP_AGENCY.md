# Ryzhuk OS — Compute & Desktop Agency Fabric

## Scopo

Fornire all'assistente capacità controllate equivalenti a quelle del proprietario sul computer e su ambienti di calcolo locali o remoti: terminali persistenti, osservazione e controllo desktop, ottimizzazione del sistema, creazione di VM e lease cloud. Ogni azione passa dal medesimo motore di policy, approvazione, audit e arresto d'emergenza di Ryzhuk OS.

## Invarianti

- Il modello non riceve password, token o privilegi grezzi: riceve capability limitate, revocabili e tracciate.
- UAC, secure desktop, MFA, CAPTCHA e protezioni del sistema non vengono aggirati.
- L'input umano interrompe o prende priorità sull'automazione desktop.
- Azioni irreversibili, modifica sicurezza, installazioni di sistema, spese e accesso a dati sensibili richiedono la policy o la conferma del proprietario.
- Ogni modifica prestazionale ha baseline, misura successiva e rollback verificabile.
- `stop`, `suspend`, `terminate` e fine fatturazione sono stati distinti.
- Il kill switch revoca lease, ferma automazioni e impedisce nuove azioni privilegiate.

## Desktop Agency

Il Session Manager offre terminali persistenti PowerShell, CMD, Bash, WSL e SSH, con resize, reconnection, transcript redatto, exit code e controllo processi. Il Desktop Observer acquisisce schermo e metadati delle finestre entro scope autorizzati. La strategia di interazione usa, nell'ordine: API dell'applicazione, Windows UI Automation/accessibility, selettori semantici, OCR/visione e coordinate come ultima risorsa.

Ogni comando o gesto è un `DesktopAction` con intento, target, precondizioni, rischio, idempotency key, timeout, prova prima/dopo e compensazione. Un arbiter rileva mouse/tastiera umani, pausa immediatamente l'agente e rende visibile chi detiene il controllo. Clipboard, upload, download e file picker sono capability separate.

## Adaptive Performance Governor

Raccoglie inventario di CPU, RAM, GPU/VRAM, storage, driver, firmware esposto, sistema operativo, runtime AI e carico. Propone profili `Quiet`, `Balanced`, `Coding`, `Inference`, `Training` e `Maximum`, mostrando impatto, durata e reversibilità.

Ogni tuning è una transazione: snapshot configurazione, benchmark ripetibile, applicazione, monitoraggio termico/stabilità, benchmark successivo, confronto e rollback automatico in caso di regressione o instabilità. Modifiche BIOS, overclock, undervolt e disattivazione delle protezioni restano fuori dall'automazione ordinaria.

## Compute Broker

Un contratto provider-neutral riceve `ComputeRequest`: scopo, OS, CPU, RAM, GPU/VRAM, disco, rete, dati, modelli, durata, costo massimo, regione, rischio e policy finale. Produce offerte confrontabili e una `ComputeLease` vincolata a provider, risorsa, budget, scadenza e operazioni consentite.

Backend: host locale, Windows Sandbox, WSL2, Docker/Dev Container, Hyper-V, VirtualBox, QEMU, Proxmox, SSH generico, AWS, Azure, GCP, provider GPU e Terraform/OpenTofu. Gli adapter mancanti o non disponibili degradano esplicitamente; non simulano provisioning riusciti.

Stati: `draft`, `quoted`, `approved`, `provisioning`, `bootstrapping`, `ready`, `leased`, `running`, `checkpointing`, `suspended`, `archived`, `terminated`, `failed`, `termination_unconfirmed`.

## Ryzhuk Agent Daemon

Un daemon minimale, autenticato e versionato viene installato nella VM autorizzata. Espone heartbeat, inventario, esecuzione task, log redatti, trasferimento artefatti con checksum, checkpoint e arresto. Usa credenziali temporanee e non eredita automaticamente memoria, segreti o accesso completo al PC.

## Isolamento, costi e recovery

Ogni agente ottiene workspace, identità, limiti e lock distinti. Il broker evita collisioni tra agenti e associa processi, VM e costi alla missione. Watchdog locale e remoto applicano budget, idle timeout e scadenza. Snapshot e checkpoint precedono operazioni distruttive; terminazione e assenza di risorse residue vengono verificate dal provider.

## Frontend

Il `Compute & Desktop Control Center` espone: sessioni terminale ancorabili e persistenti, live desktop, coda azioni, richieste di conferma, controllo umano, kill switch, inventario e profili prestazioni, benchmark prima/dopo, catalogo ambienti, comparatore offerte, creazione VM guidata, lease attive, costi, daemon, snapshot, recovery e audit. Ogni funzione stabile dispone di stato vuoto, loading, errore, offline e permesso mancante.

## Accettazione

- Terminali persistono a cambio pagina e riconnessione senza perdere stato.
- Automazione desktop usa target semantici quando disponibili e cede sempre all'input umano.
- Nessuna protezione del sistema viene aggirata.
- Un profilo prestazioni regredisce e viene ripristinato automaticamente in un test controllato.
- Almeno un backend locale e un backend remoto sono dimostrati end-to-end; gli altri hanno contract test.
- Disconnessione locale non lascia una risorsa cloud senza watchdog.
- Cartelle montate rispettano radici autorizzate e negano escape tramite symlink.
- Tutte le capacità principali sono utilizzabili dal frontend e completamente auditabili.
