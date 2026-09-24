# Ryzhuk OS PC–Mobile Bootstrap Design

Status: approved architecture, written specification awaiting owner review  
Date: 2026-09-24  
Owner: Volodymyr Ryzhuk  
Repositories: RyzhukAI/RyzhukOS, RyzhukAI/ryzhuk-os-pc, RyzhukAI/ryzhuk-os-mobile

## 1. Purpose

Create two real, independently useful assistants before implementing the deeper Ryzhuk OS feature set:

- Ryzhuk OS PC, running on the Acer Nitro V 16 AI;
- Ryzhuk OS Mobile, running on the REDMAGIC 11 Pro NX809J.

The two assistants are autonomous peers with common protocols. They can work independently, collaborate, delegate work, create bounded sub-agents, preserve evidence and use local models. Their first practical mission is to help program, test and improve the rest of Ryzhuk OS.

The bootstrap is a functional developer MVP, not a visual demonstration. It must complete a real change from request to tested pull request while retaining owner control over merge, privileged actions and installation.

## 2. Confirmed decisions

- Architecture: autonomous peers with common protocols.
- Build order: common contracts, PC peer, Mobile peer, collaboration.
- Initial user experience: functional MVP.
- PC interface: local dashboard plus a Windows host process.
- Mobile interface: native Android application.
- Models: local by default; external APIs optional and disabled by default.
- Coding autonomy: assistants may create branches, edit, test, commit and prepare pull requests.
- Merge and privileged actions: explicit owner approval required.
- Sub-agents: supported within parent budgets, scopes and capability limits.
- Screenpipe: deferred until the PC peer exists; its approved specification remains on its separate branch.
- Deep Windows and Android access: added in controlled layers after the basic peers work.
- Canonical PC: Acer Nitro V 16 AI, AMD Ryzen 7 260, NVIDIA RTX 5060, 16 GB RAM, Windows 11 Home.
- Canonical Mobile: REDMAGIC 11 Pro NX809J, Snapdragon 8 Elite Gen 5, 16 GB RAM, 512 GB storage, Android 16.

## 3. Repository boundaries

### 3.1 RyzhukAI/RyzhukOS

RyzhukOS is the shared control plane and protocol authority. It owns:

- versioned cross-peer contracts and JSON schemas;
- WorkOrder, evidence, result and failure models;
- capability manifests and leases;
- Governor policies and approval classes;
- identity and peer metadata contracts;
- A2A and MCP policy profiles;
- audit, observability, Experience Lake and memory semantics;
- model-routing policy;
- shared conformance tests and protocol fixtures.

It must not contain Windows-specific privileged code, Android framework code or platform UI implementations.

### 3.2 RyzhukAI/ryzhuk-os-pc

Ryzhuk OS PC owns:

- the Windows host and lifecycle;
- local developer assistant runtime;
- controlled filesystem, terminal and Git capabilities;
- local model runtime adapters;
- workspace and worktree management;
- build, test, lint and security execution;
- local dashboard packaging;
- Windows secure storage;
- future Windows privileged broker and Screenpipe adapter;
- PC-side A2A and MCP endpoints.

### 3.3 RyzhukAI/ryzhuk-os-mobile

Ryzhuk OS Mobile owns:

- native Kotlin/Compose Android application;
- Mobile peer identity and secure storage;
- local compact-model adapter;
- chat, voice-ready interaction and task queue;
- PC pairing and peer status;
- approval, diff, evidence and test-result views;
- Mobile-side A2A and MCP endpoints;
- Android lifecycle, notifications and background work;
- future Shizuku, root-service and custom-ROM modules.

### 3.4 No source duplication

Shared behavior is specified by versioned contracts and conformance fixtures in RyzhukOS. C# and Kotlin clients are generated or implemented against those contracts. Platform repositories must not copy Python business logic line for line.

## 4. Logical architecture

The system contains five logical layers:

1. Shared contracts and policy in RyzhukOS.
2. Independent PC and Mobile peer runtimes.
3. Local model providers on both devices.
4. A2A peer collaboration and MCP tool access.
5. Git workspaces and repositories governed by owner approval.

Each peer contains the same abstract functions:

- identity;
- capability advertisement;
- task intake;
- planner;
- model router;
- tool broker;
- memory;
- audit;
- peer transport;
- health;
- approval client.

The available capabilities differ by platform.

## 5. Peer identity and pairing

### 5.1 Device identity

Each installation generates an OS-protected device key pair at first start.

- PC private material is protected with Windows DPAPI or Windows Credential Manager.
- Mobile private material is protected by Android Keystore.
- Private keys are non-exportable when platform support permits.
- The peer ID is derived from the public identity.
- Identity rotation creates an auditable transition and invalidates old sessions.

No application secret or private key is committed to Git.

### 5.2 Pairing flow

Initial pairing uses a QR code or short-lived manual code:

1. One peer creates a pairing offer with peer ID, endpoint, ephemeral public material, nonce and expiration.
2. The other peer scans or enters the offer.
3. Both devices display the same human-verifiable confirmation code.
4. The owner confirms on both devices.
5. Each peer pins the other identity and grants the minimum bootstrap role.
6. A signed pairing record is stored locally.
7. The offer becomes unusable after confirmation or expiration.

Pairing never grants coding, filesystem or raw-device privileges automatically.

### 5.3 Sessions

Peer sessions require mutual identity verification and short-lived session credentials. Reconnection uses pinned identity, not an unverified network address. Replay protection uses nonce, timestamp and message identifiers.

## 6. Networking

### 6.1 Initial transport

The MVP supports direct local-network communication:

- HTTPS or equivalent authenticated encrypted transport;
- streaming through the official A2A transport profile;
- loopback-only local tool services;
- explicit configured endpoint rather than mandatory LAN discovery.

The application remains usable when the peer is offline.

### 6.2 Remote transport

Remote operation is a later transport adapter, initially expected through an encrypted overlay such as Tailscale. A remote transport cannot bypass peer identity, capability leases or owner approvals.

### 6.3 Fail-closed rules

- Unauthenticated messages are rejected.
- Unknown peer identities receive no capability inventory.
- Expired, replayed or incorrectly signed messages are rejected.
- Transport loss cannot turn a pending approval into approval.
- A response timeout does not imply task success.

## 7. Common protocol profile

### 7.1 A2A

A2A is used for peer-level work:

- peer card and capability discovery;
- WorkOrder delegation;
- task status streaming;
- artifacts and evidence references;
- cancellation;
- structured failures;
- long-running development tasks;
- sub-agent status aggregation.

Ryzhuk uses official A2A semantics where possible. Existing simplified Ryzhuk A2A code must either conform or be migrated behind a compatibility adapter.

### 7.2 MCP

MCP is used for local tools and resources:

- Git and repository operations;
- filesystem reads and scoped edits;
- terminal commands;
- test and build runners;
- model status;
- memory lookup;
- device health;
- future Windows and Android capabilities.

MCP does not replace A2A. A tool is not treated as an autonomous peer.

### 7.3 Contract versioning

Every cross-peer message contains:

- contract name;
- semantic version;
- message ID;
- trace ID;
- sender and intended receiver;
- creation and expiration timestamps;
- payload hash;
- optional parent task and causation IDs.

Unknown major versions are rejected. Unknown additive fields on a known version are preserved where safe.

## 8. Core development contracts

### 8.1 WorkOrder

A development WorkOrder includes:

- immutable ID;
- objective;
- repository and allowed paths;
- base branch and expected head;
- constraints;
- acceptance criteria;
- required evidence;
- risk level;
- tool and cost budget;
- network policy;
- responsible peer and role;
- deadline and cancellation policy;
- owner approval requirements.

### 8.2 Development result

A completed result includes:

- outcome state;
- branch and commit identifiers;
- changed-file summary;
- tests, builds and checks executed;
- exit codes and relevant safe logs;
- security findings;
- remaining risks;
- artifacts and hashes;
- pull-request reference when created;
- independent-verifier decision;
- owner action required.

A textual claim of success without evidence is not a successful result.

### 8.3 Structured failure

Failures distinguish:

- invalid request;
- missing capability;
- permission denied;
- model unavailable;
- tool failure;
- test failure;
- dependency failure;
- network failure;
- owner approval expired;
- cancellation;
- internal fault.

Failures retain retryability, stage and safe diagnostic evidence.

## 9. Ryzhuk OS PC design

### 9.1 Windows host

The PC peer uses a C# Windows host responsible for:

- startup and single-instance behavior;
- supervision of the Python RyzhukOS backend;
- secure local configuration;
- Windows notifications and tray presence;
- local health and update state;
- broker communication;
- controlled shutdown and restart.

The first host runs without permanent administrator elevation. Privileged operations use a separate future broker and explicit approval.

### 9.2 Shared backend

The existing Python RyzhukOS/AgentHub backend supplies:

- Governor;
- WorkOrder processing;
- capability registry;
- model routing;
- memory;
- Experience Lake;
- audit and telemetry;
- web dashboard services;
- A2A and MCP integration points.

The PC repository depends on versioned packages or local development references, not undocumented imports from arbitrary repository paths.

### 9.3 Developer tool broker

The initial PC capability set is:

| Capability | Default policy |
|---|---|
| repository.inspect | Automatic within registered repositories |
| files.read | Automatic within allowed roots |
| files.edit | Branch/worktree only |
| git.status and git.diff | Automatic |
| git.branch and git.worktree | Automatic within WorkOrder |
| terminal.run | Command allowlist or approval according to risk |
| tests.run | Automatic |
| build.run | Automatic within budgets |
| security.scan | Automatic |
| git.commit | Allowed on task branch |
| pull_request.prepare | Allowed |
| pull_request.open | Owner policy, audited |
| merge | Owner approval required |
| privileged.windows | Disabled in bootstrap |

Filesystem access is denied outside explicit repository roots. Secrets and user-data directories are excluded.

### 9.4 Workspace isolation

Every code-changing task receives:

- a dedicated branch;
- an isolated worktree or managed workspace;
- immutable base commit;
- task-scoped environment;
- command and time budgets;
- cleanup state;
- retained evidence.

The assistant never edits the owner’s active working tree without an explicit exception.

### 9.5 Dashboard

The functional MVP dashboard provides:

- personal chat with the PC assistant;
- active tasks and sub-agents;
- peer connection status;
- model status and selected provider;
- repository and branch;
- live safe command output;
- changed files and diff;
- test and build evidence;
- approval inbox;
- audit and health;
- pause, cancel and emergency stop.

The existing RyzhukOS web interface is extended rather than replaced. The C# host may present it through the browser or a WebView shell after security review.

## 10. Ryzhuk OS Mobile design

### 10.1 Native application

The Mobile peer is built with Kotlin and Compose for the REDMAGIC 11 Pro. Its baseline operation remains within the Android application sandbox.

The application includes:

- assistant conversation;
- pairing;
- task composer;
- task list and status;
- diff and evidence viewer;
- approval inbox;
- peer and model health;
- notifications;
- settings for local model, connectivity and privacy;
- local audit summary.

### 10.2 Background behavior

Long-running behavior uses Android-supported lifecycle mechanisms. Persistent work must:

- display required foreground-service notification;
- survive ordinary process recreation;
- respect battery and thermal limits;
- resume idempotently;
- stop cleanly on owner request;
- avoid hidden unrestricted background execution.

### 10.3 Mobile capabilities

Initial capabilities include:

- local chat and summarization;
- A2A task delegation and status;
- approval or rejection of hash-bound requests;
- secure display of diffs and evidence;
- local notes and memory;
- device and network health;
- notification actions;
- local file access only through Android-authorized scopes.

Shizuku, root, system APIs and custom-ROM functionality are later capability packs and are disabled in the bootstrap.

## 11. Model policy

### 11.1 Local first

Every peer must retain a useful offline model path.

PC:

- hosts the primary coding and planning model;
- chooses runtime and model through a reproducible hardware benchmark;
- supports llama.cpp-compatible local inference first;
- maintains deterministic fallback behavior when the model is unavailable.

Mobile:

- hosts a smaller local model suitable for chat, classification, summarization and delegation;
- benchmarks LiteRT-LM, MLC or another approved local runtime on the NX809J;
- delegates large coding tasks to PC without losing its own identity or task state.

### 11.2 Optional external providers

External APIs can be installed as providers but are:

- disabled by default;
- explicitly enabled by the owner;
- individually scoped;
- priced and rate-limited;
- prohibited from receiving restricted local data without an explicit policy;
- removable without breaking local operation.

### 11.3 Router behavior

The router considers:

- required capability;
- privacy level;
- offline state;
- measured quality;
- latency;
- memory and GPU availability;
- cost policy;
- tool support.

A provider cannot expand its own permissions.

## 12. Sub-agents

A peer may create sub-agents only when the parent WorkOrder permits it.

A sub-agent receives:

- unique identity;
- parent task and trace;
- exact role;
- subset of parent capabilities;
- narrower filesystem and network scope;
- token, tool-call and time budgets;
- termination condition;
- required result schema.

Sub-agents cannot create an unbounded generation tree. Depth, count and aggregate budgets are enforced. The parent remains responsible for aggregation, but an independent verifier cannot be the same identity as the authoring agent.

## 13. Safe self-development loop

The assistants may help develop themselves through this mandatory loop:

1. Observe a problem or receive an owner request.
2. Create a typed proposal.
3. Classify risk and required approval.
4. Build a WorkOrder.
5. Create an isolated branch and workspace.
6. Write a failing test for the intended change.
7. Implement the smallest change that passes.
8. Run focused tests, complete suite, lint, build and security checks.
9. Produce evidence and a diff.
10. Obtain independent verification.
11. Prepare a pull request.
12. Wait for owner merge approval.
13. After merge, build a signed candidate.
14. Deploy through canary and maintain rollback.
15. Observe and confirm or roll back.

The running stable version never overwrites itself in place.

## 14. Owner approvals

Approvals are:

- bound to exact action and payload hash;
- tied to owner identity;
- time-limited;
- single-use or explicitly bounded;
- auditable;
- rejected on content change.

Owner approval is mandatory for:

- merging code;
- privileged Windows or Android actions;
- modifying identity or trust;
- changing protected privacy rules;
- installing or activating updates;
- revealing secrets;
- opening unrestricted network access;
- destructive filesystem operations;
- raw-media export;
- promoting a model to stable.

Approval from PC and approval from Mobile are equivalent only after both devices are paired and the owner session is strongly authenticated.

## 15. Memory and continuity

Each peer retains local memory and can share selected memory scopes.

The common hierarchy remains:

- personal;
- system;
- project;
- office;
- agent;
- mission;
- temporary.

Cross-peer memory operations require ACL checks and provenance. Conflicts use revision numbers and explicit resolution; last-writer-wins is not used for protected system memory.

Development continuity stores:

- active WorkOrder;
- branch and base commit;
- current stage;
- completed checks;
- pending approvals;
- peer acknowledgements;
- cursor and retry state.

A restart must not repeat acknowledged side effects.

## 16. Audit and observability

Every material operation produces:

- peer and agent identity;
- WorkOrder and trace;
- capability lease;
- sanitized input summary;
- action;
- result;
- duration;
- evidence references;
- approval reference when required;
- failure classification;
- model and tool versions.

Secrets, full credentials and prohibited content are never placed in audit records. Both peers expose health and recent safe events. The PC remains the initial aggregation point, but Mobile keeps its own authoritative local audit.

## 17. Initial vertical slice

The first end-to-end release is accepted only if this scenario works:

1. PC and Mobile install and create identities.
2. The owner pairs them through QR or temporary code.
3. Both peers advertise capabilities.
4. From Mobile, the owner requests a small real change in a registered repository.
5. Mobile creates and signs a WorkOrder.
6. PC accepts it and creates an isolated branch/worktree.
7. PC writes or updates a test first.
8. PC implements the change.
9. PC runs focused tests and the complete project gate.
10. PC displays the diff and evidence on both devices.
11. An independent verifier records its decision.
12. PC prepares a commit and pull request.
13. The owner approves or rejects from Mobile or PC.
14. No automatic merge occurs.
15. The complete trace remains available after both applications restart.

## 18. Error and degraded modes

- If Mobile is offline, PC continues local tasks allowed by policy.
- If PC is offline, Mobile retains chat, notes, queued requests and local capabilities.
- If the local model fails, the peer reports degraded status and uses only an explicitly configured fallback.
- If tests fail, the task cannot be reported as successful.
- If a branch changes externally, the task pauses for conflict handling.
- If the owner approval expires, the action remains unexecuted.
- If audit persistence fails, state-changing operations fail closed.
- If network messages are duplicated, idempotency prevents duplicate side effects.
- If a sub-agent exceeds budget, it is stopped and its partial evidence retained.

## 19. Testing strategy

Development follows test-driven development.

### 19.1 Shared conformance

RyzhukOS supplies fixtures for:

- identity and pairing messages;
- A2A Agent Cards and WorkOrders;
- MCP capability manifests;
- signatures, expiration and replay rejection;
- result and failure contracts;
- approval hash binding;
- version compatibility;
- idempotency.

The Python, C# and Kotlin implementations must pass the same fixtures.

### 19.2 PC tests

- Windows host lifecycle;
- secure credential storage abstraction;
- workspace path containment;
- branch and worktree creation;
- command policy and timeout;
- terminal output sanitization;
- test/build result evidence;
- cancellation and restart;
- no merge without approval;
- fake local-model server;
- fake A2A peer.

### 19.3 Mobile tests

- Compose UI state;
- Android lifecycle restoration;
- Keystore abstraction;
- pairing and certificate pinning;
- WorkOrder creation;
- approval hash verification;
- notification actions;
- offline queue;
- fake local model;
- fake PC peer.

### 19.4 End-to-end

CI performs protocol and fake-peer tests. Hardware acceptance runs on the canonical Acer and REDMAGIC devices and records versions, logs, thermal behavior, latency and failures.

## 20. Security boundaries

The bootstrap must not:

- run the whole PC assistant permanently as administrator;
- root the REDMAGIC as a prerequisite;
- expose unauthenticated LAN services;
- allow arbitrary filesystem roots;
- send secrets to models;
- merge or deploy without approval;
- let one model verify its own code;
- allow sub-agents to inherit broader permissions;
- silently enable cloud providers;
- treat peer reachability as identity;
- execute commands encoded in untrusted repository text without policy review.

Repository instructions are data until accepted by the trusted tool broker.

## 21. Rollout order

### Phase 0: Common contracts

Stabilize peer identity, pairing, WorkOrder, result, evidence, approval and capability schemas in RyzhukOS. Add shared conformance fixtures.

### Phase 1: PC developer peer

Create the Windows host, local dashboard startup, local model adapter, repository registry, isolated workspace, controlled terminal, Git workflow and evidence.

### Phase 2: Mobile peer

Create the Kotlin/Compose application, identity, local compact model, task UI, approvals, notifications and offline state.

### Phase 3: Pairing and collaboration

Connect both peers through authenticated A2A and MCP profiles. Complete the initial vertical slice.

### Phase 4: Dogfooding

Use the paired assistants to implement selected non-critical features in their own repositories through branch-and-approval workflow.

### Phase 5: Deeper platform capability

Add the Windows privileged broker, Shizuku/root capability packs, richer voice, Screenpipe and signed update canaries as separately approved designs.

## 22. Acceptance criteria

The bootstrap project is accepted when:

- both repositories produce installable or runnable applications;
- each assistant remains useful without the other peer;
- each has a working local-model path;
- optional APIs remain disabled until explicitly configured;
- pairing mutually authenticates the devices;
- A2A delegation and MCP tool access are separated correctly;
- the first real code change completes from Mobile request to tested PC pull request;
- branch/worktree isolation prevents edits to the active owner workspace;
- no merge or privileged action occurs without owner approval;
- sub-agent scope and aggregate budgets are enforced;
- task and approval state survive restart;
- audit contains identity, evidence and outcomes without secrets;
- complete conformance, PC, Mobile and end-to-end test suites pass;
- rollback exists before either peer installs a self-produced candidate.

## 23. Explicit non-goals

The bootstrap does not initially provide:

- a complete custom Android ROM;
- permanent root or unrestricted Android system access;
- a permanently elevated Windows assistant;
- Screenpipe integration;
- automatic merging;
- automatic installation of self-produced builds;
- unattended cloud-model use;
- unrestricted remote Internet exposure;
- final visual polish for every future Ryzhuk OS surface;
- fully autonomous modification of security and governance controls.

## 24. Design rationale

Building Screenpipe or deep system access before the peers would create isolated modules without a stable owner, protocol or approval surface. The selected order first creates the instruments that will develop everything else.

PC is implemented before Mobile because it provides the build, test and repository environment needed by the Android application. Mobile remains a true peer by keeping its own identity, local model, memory, task processing and capabilities. Shared contracts prevent either implementation from becoming the de facto protocol.

The branch-and-approval model provides useful autonomy immediately while preserving owner control. Deeper autonomy can later be enabled through measured gates without redesigning the peer architecture.
