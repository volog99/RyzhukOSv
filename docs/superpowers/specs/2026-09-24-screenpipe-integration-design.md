# Screenpipe Integration Design

Status: approved architecture, written specification awaiting owner review  
Date: 2026-09-24  
Repositories: RyzhukAI/RyzhukOS and RyzhukAI/ryzhuk-os-pc  
Target platform: Acer Nitro V 16 AI, Windows 11 Home  
Related device: REDMAGIC 11 Pro NX809J through mediated A2A access

## 1. Purpose

Integrate Screenpipe as the local perception-history subsystem of Ryzhuk OS PC. Screenpipe captures screen and audio, performs OCR and transcription, and remains the owner of its raw capture database and media lifecycle. Ryzhuk OS consumes only authorized results through stable APIs, applies its own privacy and governance rules, records provenance in the Experience Lake, and exposes filtered context to assistants and to Ryzhuk OS Mobile.

The integration must remain local-first, continue operating when the Internet is unavailable, and never make Ryzhuk OS dependent on the internal schema of the Screenpipe database.

## 2. Confirmed decisions

- Integration mode: gradual hybrid.
- Initial deployment: Screenpipe runs as a separate local process.
- Future deployment: an authorized fork may be maintained in a separate RyzhukAI/screenpipe repository.
- Default capture: screen and audio.
- Keyboard and input-event capture: excluded.
- Raw Screenpipe media retention: seven days.
- Derived OCR and transcript retention in Ryzhuk OS: ninety days.
- Explicitly promoted memories: permanent until revoked.
- Mobile access: mediated by the PC peer through A2A.
- Raw media access and export: owner approval required.
- Screenpipe database: accessed only through supported local APIs, never read directly.
- Commercial integration: authorized by the owner’s agreement with the Screenpipe collaborators. Sensitive contractual material is not committed.

## 3. System boundaries

### 3.1 Screenpipe

Screenpipe is responsible for:

- Windows screen and audio capture;
- OCR and audio transcription;
- its internal database, indexes and raw media;
- capture-side application, window and URL exclusions;
- its health endpoint and authenticated local API;
- deletion of old raw data through its retention facilities.

Screenpipe is not responsible for Ryzhuk identities, agent permissions, capability leases, A2A authorization, training eligibility, permanent memories or Ryzhuk audit policy.

### 3.2 Ryzhuk OS PC

Ryzhuk OS PC owns the Windows-specific adapter. The first implementation is a .NET/C# service or supervised process containing:

- Screenpipe API client;
- credential retrieval from Windows Credential Manager or DPAPI-protected storage;
- health supervision and compatibility detection;
- incremental cursor and retry state;
- mapping from Screenpipe records to Ryzhuk capture requests;
- local privacy pre-filter;
- rate limiting and backpressure response;
- Screenpipe retention configuration;
- a degraded mode when Screenpipe is unavailable.

The adapter does not persist raw audio, raw images or a copy of the Screenpipe database.

### 3.3 Ryzhuk OS core

Ryzhuk OS owns:

- typed ingestion contracts;
- source authentication and authorization;
- RedactionGateway;
- EventBuffer and dead-letter processing;
- encrypted and crash-safe Event Vault;
- Experience Store;
- lineage and revocation propagation;
- hierarchical-memory promotion;
- capability registration, leases and audit;
- MCP tools and A2A mediation;
- Data & Learning Center status and controls.

## 4. Runtime architecture

The runtime flow is:

1. Screenpipe captures locally.
2. The PC adapter queries only new OCR and transcript results using a durable cursor and a small overlap window.
3. The adapter applies capture-scope filters and constructs a typed ScreenpipeCaptureRequest.
4. Ryzhuk OS authenticates the adapter and validates the request.
5. RedactionGateway removes or blocks sensitive content before durable persistence.
6. EventBuffer accepts, deduplicates, dead-letters or applies backpressure.
7. Event Vault durably records the metadata event and integrity chain.
8. Experience Store persists the allowed derived text with retention and provenance.
9. Lineage links the Experience Record to the source event and Screenpipe source reference.
10. Assistants search the derived context through leased capabilities.
11. Mobile requests context over A2A; the PC returns only policy-filtered results.
12. Permanent memory is created only through an explicit promotion operation.

## 5. Contracts

### 5.1 ScreenpipeCaptureRequest

A versioned request contains two sections: event and content.

The event section maps to the existing ExperienceEvent contract:

| Field | Rule |
|---|---|
| eventId | Deterministic SHA-256 derived from event type, source timestamp and content hash |
| timestamp | Original Screenpipe timestamp in normalized UTC ISO-8601 form |
| traceId | Stable ingestion-batch or mission trace |
| eventType | screenpipe.ocr or screenpipe.audio.transcript |
| source | screenpipe |
| inputRefs | Optional query or cursor references |
| outputRefs | Tokenized Screenpipe source references, never unrestricted filesystem paths |
| memoryRefs | Empty until promotion |
| toolRefs | Screenpipe adapter and API operation identifiers |
| sensitivity | sensitive by default; restricted for protected applications or ambiguous content |
| provenance | Screenpipe version, adapter version and source record identifier |
| quality | OCR or transcription confidence and completeness when available |
| verification | Source-observed, not semantically verified |
| trainingEligibility | excluded by default |
| retention | P90D for derived content |
| contentHash | SHA-256 of the normalized derived content before transport |
| schemaVersion | Starts at 1.0 |

The content section contains only the fields required for filtering and retrieval:

- text;
- content type;
- application name;
- window name;
- optional redacted browser origin;
- Screenpipe source identifier;
- monitor or audio-device class when needed;
- capture start and end timestamps;
- quality metadata;
- a tokenized media reference when available.

The request never contains API keys, unrestricted local file paths, raw keyboard events or raw audio bytes.

### 5.2 Validation rules

The core rejects or dead-letters:

- unknown schema versions;
- missing event ID, timestamp, trace ID, type or content hash;
- unsupported event types;
- source values other than screenpipe on the Screenpipe endpoint;
- hashes that do not match normalized content;
- timestamps outside the configured clock-drift window;
- payloads above the configured size limit;
- raw media bytes;
- duplicate IDs with different content;
- requests without an active source credential and capability lease.

An exact duplicate is idempotently acknowledged.

## 6. Core API

### 6.1 Ingestion

POST /api/data/screenpipe/capture

The route accepts ScreenpipeCaptureRequest, validates it and executes the full collector pipeline. It does not call DataCenter.capture with an unchecked dictionary.

Responses distinguish:

- accepted and durably persisted;
- duplicate and already acknowledged;
- redacted to metadata-only;
- dead-lettered;
- backpressure with retry guidance;
- rejected as unauthorized or invalid.

### 6.2 State

GET /api/integrations/screenpipe/state

The response includes:

- configured, connected, degraded or incompatible state;
- last successful health check;
- last ingested timestamp and source ID;
- queue depth and dead-letter count;
- latest error category without secrets;
- Screenpipe and adapter versions;
- raw and derived retention policies;
- active privacy-profile revision.

### 6.3 Search

POST /api/integrations/screenpipe/search

This route is used internally by leased tools. It searches only authorized derived records by time, application, window, content type and text query. It never reveals unrestricted Screenpipe paths or raw media.

### 6.4 Promotion

POST /api/integrations/screenpipe/promote

Promotion creates a hierarchical-memory record from selected, redacted context. The operation records actor, source events, scope, reason and retention. Promotion does not modify the original evidence.

## 7. Privacy and security

### 7.1 Defense in depth

Privacy is enforced twice:

1. Screenpipe capture exclusions prevent sensitive surfaces from being recorded.
2. Ryzhuk RedactionGateway prevents prohibited content from entering durable Ryzhuk stores.

A capture-side configuration error must not bypass the Ryzhuk gateway.

### 7.2 Default exclusions

The default profile excludes:

- password managers;
- authentication and recovery-code windows;
- banking, payment and identity-verification surfaces;
- private/incognito browser windows when identifiable;
- credential, secret and key-management tools;
- applications and sites explicitly denied by the owner;
- the Ryzhuk secret-management interface;
- keyboard and input-event data.

The owner can extend the exclusion lists. Removing a protected default is a controlled change requiring explicit approval.

### 7.3 Secrets

Screenpipe and Ryzhuk API credentials:

- are never committed;
- are never returned through MCP or A2A;
- are never included in traces or dead-letter payloads;
- are loaded from Windows-protected storage;
- can be rotated without reindexing stored experience.

### 7.4 Local binding

Screenpipe and the Ryzhuk ingestion surface bind to loopback by default. LAN discovery and remote API exposure remain disabled. Mobile communicates with the authenticated PC peer, not with Screenpipe.

### 7.5 Raw media

Raw media remains inside Screenpipe and expires after seven days. Export requires a high-risk, owner-approved capability lease bound to:

- requesting identity;
- exact time range;
- declared purpose;
- output destination;
- expiration;
- one-use or bounded-use limit.

## 8. Retention, revocation and lineage

- Raw Screenpipe media: seven days.
- Derived OCR and transcripts: ninety days.
- Permanent promoted memories: retained until owner revocation.
- Metadata-only integrity and lineage records: retained according to the Ryzhuk audit policy without original content.
- Revoking a Screenpipe source marks or removes derived Experience Records and invalidates future dataset exports.
- Existing datasets and artifacts receive a revocation-impact report.
- Revocation does not silently rewrite the integrity chain; it adds an auditable revocation event.
- Expired or revoked records are excluded from model training and evaluation material.

## 9. Capabilities and autonomy

| Capability | Risk | Default |
|---|---|---|
| screenpipe.health | Low | Automatic |
| screenpipe.search_context | Low | Lease required, filtered and bounded |
| screenpipe.recent_activity | Low | Lease required, filtered and bounded |
| screenpipe.promote_memory | Medium | Reversible, audited and scope-bound |
| screenpipe.export_media | High | Explicit owner approval |
| screenpipe.change_retention | High | Explicit owner approval |
| screenpipe.change_privacy_rules | High | Explicit owner approval |
| screenpipe.enable_raw_access | Critical | Disabled unless explicitly authorized |

Every capability is registered with a ToolManifest including version, author, license, inputs, outputs, data collected, network and filesystem effects, tests and risk class.

## 10. Mobile mediation

Ryzhuk OS Mobile never receives the Screenpipe API key and never connects to port 3030.

The Mobile peer submits an A2A request containing identity, purpose, time scope and desired context type. The PC peer:

1. authenticates the peer;
2. resolves its capability lease;
3. queries allowed derived context;
4. applies final redaction;
5. returns text, timestamps and safe provenance;
6. requests owner approval before returning raw media or an export.

A denied or expired lease returns a structured refusal without disclosing whether restricted content exists.

## 11. Reliability and degraded operation

### 11.1 Cursor and idempotency

The adapter persists a cursor consisting of timestamp, Screenpipe source ID and content hash. On restart it queries a bounded overlap window. Deterministic event IDs make repeated records idempotent.

### 11.2 Backpressure

When EventBuffer reaches capacity:

- core returns a retryable backpressure response;
- adapter pauses ingestion with capped exponential backoff;
- Screenpipe continues capturing independently;
- adapter resumes from the durable cursor;
- no acknowledged cursor advances before durable vault persistence.

### 11.3 Dead letter

Invalid records enter a bounded dead-letter store containing safe metadata and a redacted diagnostic. Full sensitive payloads are not retained merely because validation failed.

### 11.4 Screenpipe unavailable

Ryzhuk OS PC remains operational. The integration reports degraded state, opens its circuit breaker after the configured threshold and periodically probes health. It does not repeatedly restart Screenpipe without limits.

### 11.5 Version incompatibility

The adapter records a tested Screenpipe API range. An incompatible version disables ingestion, preserves the cursor and reports the required action. It never guesses changed response shapes.

## 12. Required core corrections

Before Screenpipe events are accepted, the implementation must:

1. replace unchecked dictionary capture for this source with typed validation;
2. route ingestion through RedactionGateway;
3. connect EventBuffer and dead-letter handling;
4. configure DataCenter with a persistent encrypted Event Vault;
5. add the screenpipe collector kind;
6. add Screenpipe-specific ToolManifests and capability leases;
7. propagate revocation through Screenpipe-derived lineage.

Existing generic routes remain backward-compatible unless separately migrated and tested.

## 13. Repository layout

### RyzhukAI/RyzhukOS

Planned logical additions or extensions:

- versioned Screenpipe capture contract;
- validated Screenpipe ingestion service;
- Data Center integration;
- collector type and redaction path;
- capability manifests;
- MCP tools;
- A2A mediation hooks;
- API routes and state reporting;
- unit, contract, integration and security tests;
- documentation and third-party notices.

### RyzhukAI/ryzhuk-os-pc

Planned .NET solution boundaries:

- Ryzhuk.Os.Pc.Screenpipe: API client and DTO mapping;
- Ryzhuk.Os.Pc.Privacy: pre-filter and protected defaults;
- Ryzhuk.Os.Pc.Ingestion: cursor, batching, retry and backpressure;
- Ryzhuk.Os.Pc.Host: Windows lifecycle and health supervision;
- matching unit, contract and integration test projects.

### Future RyzhukAI/screenpipe

If deeper modification becomes necessary, the commercial-authorized fork is kept separate and synchronized with upstream. Ryzhuk OS continues to depend on the stable adapter contract rather than fork internals.

## 14. Testing strategy

Development follows test-driven development.

Core contract tests cover:

- valid OCR and transcript requests;
- missing and malformed fields;
- unsupported versions and event types;
- hash mismatch;
- duplicate ID with matching and conflicting content;
- restricted and metadata-only records;
- training exclusion defaults.

Privacy tests cover:

- secrets and tokens;
- protected application and window rules;
- oversized content;
- raw-media rejection;
- dead-letter redaction;
- no credentials in logs, traces or responses.

Reliability tests cover:

- restart and cursor overlap;
- backpressure without cursor loss;
- duplicate retries;
- Screenpipe timeout and recovery;
- circuit-breaker transitions;
- vault crash recovery and wrong-key failure;
- incompatible Screenpipe versions.

End-to-end tests use a fake Screenpipe HTTP server and a temporary encrypted vault. They do not require actual screen recording in CI.

A Windows hardware acceptance test verifies the real Screenpipe service, permissions, OCR, transcription, retention and restart behavior on the Acer Nitro V 16 AI.

A2A tests verify that Mobile receives filtered context, cannot access the local Screenpipe API and cannot obtain raw media without approval.

## 15. Rollout

### Phase 0: Core hardening

Implement typed ingestion, redaction, buffer, persistent encrypted vault, capabilities and tests.

### Phase 1: Read-only PC adapter

Implement health and on-demand search against a fake server, then the local Screenpipe API. No background ingestion until contract tests pass.

### Phase 2: Incremental ingestion

Enable cursor-based OCR and transcript ingestion with retention and degraded mode.

### Phase 3: Assistant access

Expose leased MCP tools, promotion to memory and mediated A2A queries.

### Phase 4: User controls

Add integration status, exclusions, queue health, storage, retention and explicit raw-export approval to the Ryzhuk control surface.

### Phase 5: Optional fork

Evaluate an authorized Screenpipe fork only when an adapter limitation has a measured impact and cannot be solved upstream.

## 16. Acceptance criteria

The integration is accepted when:

- Screenpipe can be absent without stopping Ryzhuk OS PC;
- no direct Screenpipe database access exists;
- OCR and transcripts ingest idempotently with verified hashes;
- secrets and protected content do not enter durable Ryzhuk stores;
- the vault is encrypted, persistent and crash-safe;
- backpressure never advances the durable cursor prematurely;
- raw media expires after seven days;
- derived text expires after ninety days unless promoted;
- training eligibility is excluded by default;
- revocation propagates to derived records and dataset eligibility;
- Mobile can retrieve filtered text through A2A but cannot access Screenpipe directly;
- raw export and privacy changes require owner approval;
- all focused tests and the complete repository suite pass;
- documentation and commercial attribution requirements are recorded without exposing confidential contract details.

## 17. Explicit non-goals

The first integration does not:

- vendor the Screenpipe source tree into RyzhukOS or ryzhuk-os-pc;
- replace Screenpipe’s database;
- capture keyboard input;
- expose Screenpipe on the LAN;
- send raw recordings to Mobile automatically;
- train models directly on captured data;
- bypass operating-system permissions;
- hide root, capture or security state from the owner;
- treat OCR or transcription as verified truth.

## 18. Design rationale

The selected hybrid approach gives immediate value while preserving replaceability. Screenpipe remains independently updateable; Ryzhuk owns policy, identity, learning eligibility and cross-device collaboration. Typed contracts and provenance prevent the perception subsystem from becoming an ungoverned data pipe. The separate future-fork boundary preserves commercial-license clarity and avoids coupling the PC peer to a large upstream Rust codebase before such coupling is justified.
