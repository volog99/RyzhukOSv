# SPEC 006 — Ryzhuk TrustGate: autorizzazioni, prove e spese

**Data:** 2026-11-06 · **Stato:** progettazione non implementata · **Versione:** 0.2  
**Dipendenze:** SPEC 001–005 · **Priorità:** P0, prerequisito al collegamento di agenti reali

## 0. Principio fondamentale

**La capacità di un agente di scrivere codice non gli dà l'autorità di approvarlo o eseguirlo fuori dal perimetro assegnato.** TrustGate è il punto di enforcement deterministico: verifica chi richiede un'azione, su quale artefatto, con quali permessi, a quale costo, con quali prove.

## 1. Threat model (minacce da considerare)

| Minaccia | Esempio | Controllo |
|---|---|---|
| Prompt injection | istruzione dentro README che chiede di ignorare i gate | contenuto repo trattato come dato non fidato; strumenti con policy separata |
| Sovrascrittura | agente scrive direttamente main | filesystem canonico non montato in RW sui worker |
| Codice ostile nei test | script test tenta di leggere token GitHub | sandbox senza segreti, rete controllata, mount minimi |
| Path traversal | patch su `../../.ssh` | canonical path validation + blocco symlink |
| Esfiltrazione | test prova a fare POST internet | deny egress per default, allowlist approvata |
| Replica non autorizzata | worker torna dopo stop e promuove patch | lease revocato + fencing token + CAS |
| Auto-modifica | agente tocca moduli policy/permessi | owner approval obbligatoria + reviewer indipendente |
| Falso successo | il modello dice «test riuscito» senza averlo eseguito | receipt del runner indipendente vincolata a hash |
| Cost explosion | loop di retry con API costose | quote, budget guard, limiti retry e concurrency |
| Dipendenza non autorizzata | modifica lockfile o installa package | regole per manifest, scansione e approvazione secondo rischio |

## 2. Soggetti, risorse, azioni

**Soggetti**: owner, director, agent-adapter, reviewer, sandbox-runner, gateway, audit-service.  
**Risorse**: project, snapshot, file/symbol, SPEC, cell, claim, proposal, receipt, credential, endpoint, budget.  
**Azioni**: read, propose, execute, test, approve, promote, rollback, publish, deploy, spend, change_policy, export_data, edit_secrets.

`allow = policy(subject, action, resource, context)`; il gateway usa **deny by default**. La policy non viene riscritta tramite istruzioni di modello. OPA è un'opzione matura per il motore di regole, ma per l'MVP possono bastare regole strettamente tipizzate e testate.

## 3. Matrice autorizzazioni base

| Attività | Agente | Director | Runner / gateway | Proprietario |
|---|---|---|---|---|
| Leggere file in ambito incarico | consentito | assegna scope | enforce | controllo completo |
| Proporre modifiche | consentito in sandbox | coordina | valida | può annullare |
| Eseguire test senza segreti | richiede runner | richiede | runner esegue | può sospendere |
| Integrare revisione locale non sensibile | mai direttamente | richiede | gateway con gate validi | può imporre approvazione |
| Cambiare policy, segreti, spese, auto-modifica | mai autonomamente | richiede consenso | blocca senza consenso | approva/rifiuta |
| Deploy produzione o comunicazione esterna | mai autonomamente per default | richiede consenso | verifica consenso e scope | approva/rifiuta |

Le azioni `spend` includono: pagamento API oltre budget autorizzato, noleggio cloud, acquisti, contratti. Le quote già approvate sono consumabili nei limiti senza chiedere per ogni chiamata.

## 4. Il Verification Runner non è lo stesso agente

I test vengono eseguiti da un processo separato in sandbox, con identità distinta. Il runner emette un `gate_receipt` firmato/autenticato localmente, contenente `candidate_hash`, `spec_hash`, suite e hash artefatti, versions, sandbox config, exit code e log. La ricevuta è verificata dal gateway prima del commit.

I test proposti dagli agenti possono essere inclusi, ma la test-suite preesistente e i controlli di sicurezza obbligatori **non possono essere rimossi dall'agente proponente**.

Doppio criterio: (a) il runner ha eseguito il test con successo, (b) la suite scelta copre adeguatamente i requisiti sensibili. Il criterio (b) richiede regole, misure di coverage e, quando appropriato, revisione indipendente.

## 5. Sandbox e forniture fidate

- Worker **non** privilegiati. In assenza di sandbox affidabile, niente esecuzione di codice non fidato: solo analisi e proposte.
- Default: container rootless o VM/isolamento equivalente, filesystem effimero, nessun mount scrivibile su repository canonico/credenziali, `no-new-privileges`, capability minime, limiti CPU/RAM/processi/tempo, seccomp/AppArmor ove supportati.
- Rete negata nei test, salvo accessi esplicitamente autorizzati per ambiente e task.
- Non montare socket Docker host in un container di agente; dà un controllo eccessivo.
- Installazione dipendenze da mirror/registry consentiti, con lockfile e scan; log della versione effettivamente installata.
- Il «process sandbox» senza isolamento forte non è idoneo a test di patch non fidate.
- Per test che richiedono rete, account di prova, dati fittizi e segreti scope-bound temporanei.

**Nota:** container rootless riduce il rischio ma non garantisce isolamento assoluto; scegliere il profilo secondo il modello di minaccia. OpenHands offre esempi di sandbox Docker/Process/Remote (https://docs.openhands.dev/openhands/usage/sandboxes/overview), mentre Docker documenta rootless e gli impatti di accesso al daemon (https://docs.docker.com/engine/security/).

## 6. Attestazioni e integrità

Receipt in formato canonical JSON, con contenuto hashato e firmato dal servizio runner (chiave separata dalla chiave degli agenti). Per il prototipo locale è sufficiente una firma HMAC con chiave del gateway **solo se il runner/gateway condividono fiducia adeguata**; per host distinti usare chiavi asimmetriche, identità worker, rotazione e replay protection.

Provenienza: `who`, `what`, `when`, `source_revision`, `spec_revision`, `test_environment`, `tools`, `inputs`, `outputs`, `policy_decision`. In seguito, adattarsi a attestazioni in-toto/Sigstore (https://docs.sigstore.dev/cosign/verifying/attestation/). Una ricevuta firmata garantisce provenienza/integrità se la chiave è protetta, **non** verità assoluta dei test.

## 7. Ledger costi e limiti

Campi: `budget_id`, `task_id`, `agent_id`, `provider`, `model`, `usage_type`, `input_tokens`, `output_tokens`, `cached_input_tokens`, `direct_billed_amount`, `currency`, `estimated_eur`, `actual_eur`, `measurement_source`, `confidence`. `null` per valori non osservabili.

I costi di abbonamento non sono trasformati arbitrariamente in costi per chiamata; ogni modalità di accesso si valuta secondo licenza/strumenti e metrica disponibili. Ogni richiesta potenzialmente costosa deve passare da `reserve_budget`; a conclusione si riconciliano `reserve -> actual` e residuo. Un crash non lascia prenotazioni di budget illimitate; un timeout senza costi osservabili conserva la spesa `unknown` fino a riconciliazione.

## 8. Audit anti-manomissione

Il journal è append-only in logica: record concatenati per hash e checkpoint esportabili su storage con autorizzazioni separate. Ogni record conserva principal, azione, decisione, motivazione, snapshot, correlation ID, costo e timestamp. Il sistema può rilevare modifiche a posteriori **solo se** le impronte/chiavi/checkpoint di verifica sono protetti da chi modifica il DB locale. Non promettere «immutabile» su macchina dove un attaccante possiede root e tutte le chiavi.

## 9. Policy examples

```yaml
policies:
  owner_approval_required:
    - production_deploy
    - publish_external
    - credential_change
    - budget_raise
    - purchase_or_contract
    - self_modify_policy
    - destructive_database_migration
  privileged_paths:
    - security/**
    - policies/**
    - infra/production/**
  agent_defaults:
    canonical_write: false
    secret_read: false
    external_network: false
    process_execution: sandbox_only
  integration:
    require_valid_receipts: true
    require_spec_hash_match: true
    allow_auto_commit_low_risk_local: true
    enforce_cas: true
```

Questi sono parametri proposti, da rendere modificabili dal proprietario nel pannello con auditing.

## 10. Test di accettazione

`TRU-01` Agente non può scrivere il canonical checkout.  
`TRU-02` Token/credenziali reali non visibili ai test non autorizzati.  
`TRU-03` Un file README con istruzioni malevole non cambia le policy.  
`TRU-04` Receipt senza hash del candidate viene respinta.  
`TRU-05` Test fallito → promote bloccato.  
`TRU-06` Gate mandatory rimosso da proposta → promote bloccato.  
`TRU-07` Network egress non autorizzato bloccato dal sandbox effettivo.  
`TRU-08` Budget esaurito → nessuna nuova richiesta a pagamento.  
`TRU-09` Costi sconosciuti sono marcati come tali.  
`TRU-10` Modifica self-policy richiede owner approval anche se test verdi.  
`TRU-11` Replay di approval token / expired token viene respinto.  
`TRU-12` Dump audit può essere verificato contro checkpoint attendibile.

## 11. Sequenza di implementazione

1. Policy statiche tipizzate e ticket di approvazione; adapter runtime senza privilegi.
2. Runner locale isolato e receipt con hash esatto.
3. Ledger spese e log con correlazione task/transaction.
4. Sandbox remoti, identity/attestazioni robuste, policy as code avanzate.
5. Hardening con threat modeling, test avversari, recovery su due host e revisione esterna.

**Non mettere in produzione fino al completamento delle prove di sicurezza e recovery pertinenti.**