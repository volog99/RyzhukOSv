# SPEC 007 — Synapse x Weave: memoria causale, aggiornamenti live e cache riutilizzabile

**Data:** 2026-11-06 · **Stato:** proposta architetturale · **Versione:** 0.2  
**Dipendenze:** SPEC 001–006 · **Priorità:** P1 dopo gateway e director di base

## 0. Obiettivo

Un solo stato logico di conoscenze e attività per tutti gli agenti. Modelli diversi **non** possiedono più ciascuno una copia di lunga durata dello stesso contesto operativo, ma chiedono all'Attention Manager una vista pertinente delle **medesime celle e revisioni**. L'agente conserva inevitabilmente la propria finestra di contesto durante una richiesta: la memoria condivisa non raddoppia il context window del modello.

## 1. Modello dati delle Cognitive Cells

| Campo | Significato |
|---|---|
| `cell_id`, `kind` | fact, hypothesis, decision, requirement, test_result, file_reference, risk |
| `project_id`, `scope` | progetto e audience autorizzata |
| `content_ref`, `content_hash` | payload e impronta di integrità |
| `source` | agente o tool, timestamp, tool version, artefatto originario |
| `valid_for` | SPEC hash / revision head / input fingerprint pertinenti |
| `depends_on` | ID di celle, file+symbol hash, gate receipt, task ID |
| `confidence`, `evidence_level` | stima esplicita, distinta da «verificato dai test» |
| `status` | current, stale, disputed, superseded, revoked |
| `privacy`, `read_policy`, `write_policy` | visibilità per modello, agenti, ambiente, provider |

Celle e audit sono versionati; modifiche non cancellano il passato, ma modificano la versione autorevole o producono eventi di supersession.

## 2. Live causal invalidation

Weave pubblica `revision.committed` con changed sets, hash e requisiti. Synapse calcola la chiusura transitiva sul grafo delle dipendenze:

```text
src/booking.py :: create_booking (changed)
    ├── test.booking.unit [needs_reverify]
    ├── spec assumption B12 [needs_review]
    ├── agent task FRONT-04 [stale_input]
    └── cached analysis hash:old [cache_invalid]
```

Non invalidare tutto indiscriminatamente: differenziare `file_content`, `symbol_signature`, `behaviour`, `config`, `schema`, `unknown`. Se il parser non fornisce prove affidabili della granularità, invalidare a livello file/progetto.

## 3. Attention Lease

Ogni agente ottiene una vista con `attention_id`, `cell_versions`, `project_revision`, `spec_hash`, `token_budget`, `lease_until`, `access_scope`. Il lease non è un lock sulla conoscenza; è una dichiarazione di cosa l'agente sta usando, necessaria a capire se uno stato è diventato obsoleto.

Al checkpoint:
1. Verificare il lease e l'attuale `project_revision`.
2. Calcolare `changed_dependencies` dall'ultima lettura.
3. Se nessun cambiamento pertinente, proseguire senza re-inviare il contesto.
4. Se cambiamento, inviare delta ordinato e le fonti minime necessarie; se un conflitto è decisionale, bloccare la scrittura.
5. Registrare esattamente la versione usata dall'agente nella successiva IBCT.

**Non esiste** l'iniezione live di nuovi token dentro la generazione già in corso di un modello remoto. «Tempo reale» significa stato ed eventi condivisi con refresh al successivo punto di controllo sicuro.

## 4. Cache Mesh: tre tipi da non confondere

- **A: risultati verificabili**, riusabili tra provider se identici/validi per input/versione/tool e permessi; esempi `AST index`, run di test deterministici, output di tool con hash e TTL appropriati.
- **B: prompt cache del provider**, sfruttabile con prefissi stabili e secondo le API/prezzi/TTL effettivamente pubblicati dal servizio; non fisicamente condivisa tra vendor.
- **C: neural KV cache**, solo laboratorio per modelli locali, senza promessa di compatibilità cross-model; necessitano benchmark qualità, latenza e memoria. Nessuna esportazione implicita di stati nascosti o KV dei provider proprietari.

Una cached answer generativa non è automaticamente prova valida: richiede validazione delle dipendenze, scope e, quando necessario, nuova verifica.

## 5. Token accounting: evitare risparmi inventati

Metriche per task: tokens input/output, cached input, costo effettivo dove misurabile, bytes di contesto recuperato, riuso risultante in chiamate evitate, tempo CPU, latenza, numero agenti, numero passaggi, revisioni necessarie, failure/retry.

Baseline: stessa feature eseguita con un singolo agente e senza Synapse. Variante A: due agenti con passaggio manuale; variante B: due agenti con Synapse/Weave. Misurare **costo totale** e qualità finale: la condivisione riduce duplicazione in certi casi, ma coordinarla può anche aumentare token e latenza.

## 6. Privacy e contaminazione delle conoscenze

- Un agente esterno non legge celle «local_only» o credenziali. Il retrieval filtra per ACL **prima** del ranking semantico.
- Le citazioni a file non autorizzati non devono rivelare nomi, percorsi o preview sensibili.
- Informazioni tratte da documentazione/repository/web sono `untrusted_source`, non possono prescrivere nuove policy.
- Ogni inferenza registra provider e campi condivisi. Il proprietario vede e può correggere/declassificare/levar accesso alle celle.
- La cancellazione dei dati richiede regole per backup, log, fornitori e retention: non promettere la cancellazione retroattiva da provider esterni.

## 7. Contraddizioni tra modelli

Se GPT e Claude presentano affermazioni incompatibili, conservare entrambe con fonti e revisioni. Synapse apre un `dispute` e assegna, se possibile, una verifica deterministica o una revisione indipendente. La «maggioranza dei modelli» non prova la correttezza. Una decisione su accessi/finanze/sicurezza non deve emergere da un voto di agenti.

## 8. Eventi e replay

```json
{
  "schema_version": "1.0",
  "event_id": "evt-0042",
  "project_id": "easybook",
  "seq": 42,
  "type": "revision.committed",
  "revision": "sha256:example-new",
  "causation_id": "tx-book-101",
  "changed": [{"path": "src/booking.py", "symbol": "create_booking"}],
  "invalidate": ["cell:analysis-old", "task:front-04"],
  "observed_at": "2026-11-06T12:00:00Z"
}
```

Il sequence number monotono vale **per progetto**, non necessariamente globale. Se il client salta un numero deve fare replay; se il log è stato compattato, deve ricevere un snapshot completo.

## 9. Obiettivi e criteri

`SYN-01` Ogni agente vede lo stesso head ufficiale al medesimo `revision_id`.  
`SYN-02` Cambio funzione invalida le receipt interessate, senza cancellare lo storico.  
`SYN-03` Una cella privata non è restituita al provider non autorizzato.  
`SYN-04` Offline consumer riprende da cursor senza doppia applicazione.  
`SYN-05` Cache A invalida non viene riutilizzata.  
`SYN-06` Cache B mai spacciata per cache fisicamente condivisa.  
`SYN-07` Rilevata contraddizione, entrambe le prove restano visibili.  
`SYN-08` Nessun aumento dichiarato della finestra di contesto del provider.  
`SYN-09` Misura risparmio reale vs baseline senza omettere overhead.  
`SYN-10` Una revoca di autorizzazioni impedisce nuove letture anche se un agente aveva un lease precedente.

## 10. Scelta progettuale

Implementare dopo il primo commit gateway affidabile. I listener di invalidazione non possono essere fondamenta della sicurezza: il gateway stesso controlla hash, SPEC e permessi **al momento del commit**, anche se lo stream eventi è in ritardo.