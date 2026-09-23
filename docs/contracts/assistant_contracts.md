# Contratti dell'assistente vocale

Questo documento mappa gli schemi richiesti dalla specifica dell'assistente sui
contratti già esistenti in `agenthub/contracts/`. Le JSON Schema in `schemas/`
sono artefatti di documentazione/interoperabilità; **l'autorità di validazione
runtime resta nei dataclass Python** (`__post_init__` alza `ContractValidationError`).

## Mappa schema → contratto

| Schema assistente | Contratto esistente | File |
|---|---|---|
| `ActionPlan` | `WorkOrder` | `agenthub/contracts/work_order.py` |
| `ToolCall` | `ToolManifestRecord` | `agenthub/contracts/tools.py` |
| `ConfirmationRequest` | `ImprovementProposal` + `Gate.Request` | `agenthub/contracts/improvement.py`, `agenthub/gate.py` |
| `MissionState` | `WorkflowCheckpoint` + `WorkOrder.status` | `agenthub/contracts/workflow.py`, `agenthub/contracts/work_order.py` |
| `ProviderModelProfile` | `ModelDescriptor` + `CatalogEntry` | `agenthub/contracts/models.py`, `agenthub/catalog.py` |

## Chiavi di idempotenza

- `WorkOrder.correlation_id` — correla un piano e i suoi artefatti/eventi nella stessa catena.
- `EventEnvelope.correlation_id` / `causation_id` — tracciano causa ed effetto (`agenthub/contracts/events.py`).
- `idempotency_key` nel `WorkflowStore` (`agenthub/durable.py`) — dedup delle operazioni ripetute, così una ripresa dopo crash non ripete gli effetti collaterali.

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
