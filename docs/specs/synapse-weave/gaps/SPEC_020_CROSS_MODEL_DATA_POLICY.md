# SPEC 020 — Cross-Model Data Egress, Revocation & Taint Policy
**Stato:** DRAFT · **Versione:** 0.1 · **Priorità:** P0 · **Tipo:** policy comune sopra Security/Vault/Sandbox/RCF esistenti.

## Problema
Condivisione fra agenti + cache può trasformare dati di task privati in contesto per provider non autorizzati. La presenza di ACL individuali non basta se una sintesi o un artefatto derivato perde la propria classificazione.

## Principio
`deny by default`. Ogni nodo CIR, risultato RCF, patch, log, esperimento e cache entry eredita etichette di provenienza e limiti di egress dalle proprie dipendenze; nessun LLM può declassificarle da solo.

## Contratti
`DataLabel{classification,tenant_id,project_id,owner_id,source_ids,allowed_provider_ids,purpose,retention_until,revocation_epoch}`
`EgressDecision{object_digest,recipient_model,tool,policy_version,allow,redactions,reason,receipt_id}`.
Classi configurabili: `public/internal/confidential/secret` con ordenamento conservativo; segreti mai nei prompt esterni o nelle chiavi cache.
`TaintJoin`: un output che deriva da due input acquisisce la restrizione più severa salvo declassificazione approvata tramite owner gate e prova di sanitizzazione.

## Pipeline
1. Ingress da file, tool, browser e repo: classificazione + origine.
2. Broker costruisce viste autorizzate; anteprima del destinatario e budget visibili in UI.
3. Prima di inviare a modello/provider, tool o websocket: policy decision `allow/deny/redact`.
4. RCF key include scope e policy epoch, evita existence oracle fra progetti.
5. Revoca dati o permesso incrementa epoch, invalida cache/indici/viste e impedisce nuovi accessi. Eventuali dati già inviati a provider non possono essere richiamati: UI deve dichiarare il limite.
6. Prompt injection in materiale letto è trattato come dati non affidabili; nessuna istruzione può elevare tool/lease.
7. Receipt esplicita dove è stato trasmesso il dato, con minimizzazione del log.

## Test
T20-01 segreto in tool result non inviato a provider esterno; T20-02 cross-project cache hit negato; T20-03 derivazione confidenziale conserva taint; T20-04 revoca blocca cache hit e handoff; T20-05 prompt injection non modifica policy; T20-06 cache key non rivela esistenza di documenti privati; T20-07 log audit non contiene plaintext segreti.
**Gate:** nessuna fuga nei fixture red-team; esercizi reali solo con dati sintetici.
