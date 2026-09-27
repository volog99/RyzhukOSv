# Contratti dell'assistente vocale

Questo documento mappa gli schemi richiesti dalla specifica dell'assistente sui
contratti già esistenti in `ryzhuk_os/contracts/`. Le JSON Schema in `schemas/`
sono artefatti di documentazione/interoperabilità; **l'autorità di validazione
runtime resta nei dataclass Python** (`__post_init__` alza `ContractValidationError`).

## Mappa schema → contratto

| Schema assistente | Contratto esistente | File |
|---|---|---|
| `ActionPlan` | `WorkOrder` | `ryzhuk_os/contracts/work_order.py` |
| `ToolCall` | `ToolManifestRecord` | `ryzhuk_os/contracts/tools.py` |
| `ConfirmationRequest` | `ImprovementProposal` + `Gate.Request` | `ryzhuk_os/contracts/improvement.py`, `ryzhuk_os/gate.py` |
| `MissionState` | `WorkflowCheckpoint` + `WorkOrder.status` | `ryzhuk_os/contracts/workflow.py`, `ryzhuk_os/contracts/work_order.py` |
| `ProviderModelProfile` | `ModelDescriptor` + `CatalogEntry` | `ryzhuk_os/contracts/models.py`, `ryzhuk_os/catalog.py` |

Nota di lettura (T-004, 2026-09-27): l'incarico T-004 cita `docs/contracts/registry.md`
come registro dei contratti. Quel file non esiste in questo repository: il registro
autorevole per Ryzhuk OS e' `.cline/memory/contract-registry.md`, che elenca le 36
entry di `register_contract` con `Contract ID` nel formato `rz.data.<tipo>` /
`rz.event.<tipo>`. Il registro dell'ecosistema (`docs/contracts/registry.md` del
repository `ryzhukai.net`) resta la vista cross-repository e cita gia' alcuni tipi di
Ryzhuk OS.

## Chiavi di idempotenza

- `WorkOrder.correlation_id` — correla un piano e i suoi artefatti/eventi nella stessa catena.
- `EventEnvelope.correlation_id` / `causation_id` — tracciano causa ed effetto (`ryzhuk_os/contracts/events.py`).
- `idempotency_key` nel `WorkflowStore` (`ryzhuk_os/durable.py`) — dedup delle operazioni ripetute, così una ripresa dopo crash non ripete gli effetti collaterali.

## Categorie di errore

| Categoria | Tipo | Significato |
|---|---|---|
| Validazione | `ContractValidationError` | payload mancante di campi o fuori schema |
| Conflitto | `ContractConflict`, `Conflict` | scrittura ottimistica su revisione divergente |
| Provider | `ProviderError(retryable=True/False)` | indisponibilità/errore del modello → fallback |
| Autorizzazione | `AccessDenied` | ACL negato (memoria/capability) |
| Broker | `gates.Denied` | azione rifiutata dal Capability Broker |

## Vincoli applicati

- Un `ActionPlan` deve avere `id`, `objective`, `owningOffice`, `responsibleRole`,
  `acceptanceCriteria` e `riskLevel` non vuoti/validi.
- Un `ToolCall` deve avere `name`, `inputs` e `outputs`; `toolClass` e `riskClass`
  devono appartenere agli enum noti.
- Le azioni irreversibili (`reversible=false`) e quelle che richiedono segreti
  (`needsSecrets=true`) passano dal Capability Broker e chiedono conferma.
