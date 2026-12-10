# Provider AI e cloud gestiti dalla plancia — spec di design (10/12/2026)

Stato: **da approvare**. Fase 3 del flusso (solo documenti). Fonte del riuso: elenco «Riuso» di sezione 12 (da trasferire in `docs/riuso/provider-cloud.md` alla prima tappa). Codice letto a `main` = `648c14f`; ogni `file:riga` è stato cercato con grep su quel commit.

## 1. Scopo e scelte del capo

Richiesta del capo (10/12/2026): le cose elencate come «mancano» vanno ideate, progettate e non devono più mancare.
Qui entrano due vuoti: (A) aggiungere e gestire i provider AI dalla plancia, con ripiego e limiti; (B) avere un cloud
vero, macchine e account, gestito con le stesse regole degli ambienti locali.

| Scelta | Decisione (10/12/2026) |
|---|---|
| C1 | Cloud di entrambi i tipi: **1** macchine o container remoti gestiti come gli ambienti locali (B1) **e 2** account cloud completi con database, storage, DNS (B2). |
| C2 | **1**: tetto di spesa cloud **separato** dal tetto AI da 10 €/mese, a **0 €** finché il capo non lo alza dal pannello. |
| Regola | Ogni «manca» elencato diventa subito un progetto disegnato (quaderno, «Decisioni»). |

Fuori scopo: rivendere capacità, multi-utente, Kubernetes, un nostro scheduler di GPU (`compute/broker.py` basta).
Valore (uso personale): vale la pena solo se il tetto resta a 0 € quando non serve: nulla di questo spec spende senza
un gesto del capo.

## 2. Cosa esiste già e cosa manca (verificato su `main` 648c14f)

| Pezzo | Dove | Fa | Manca |
|---|---|---|---|
| Catalogo provider | `providers.py:59` `CATALOG` (anthropic, deepseek, openrouter, …, `custom` a `:81`), `:152` `LITELLM_PROVIDERS`, `:189` `provider_options` | elenco e instradamento | nessuna aggiunta dalla plancia, nessun prezzo/contesto, nessun ripiego |
| Chiavi dei provider | `providers.py:1348` `credential_for`; rotte `POST /api/credentials` (`server.py:937`) e `DELETE /api/credentials/<id>` (`:951`) | la chiave sta nel vault, l'agente la usa per id | vedi nota sotto |
| Rotte `/api/keys` | `server.py:1468-1492` | **token d'accesso alla plancia** (hash, scopes), non chiavi dei provider | niente: non si toccano per i provider |
| Errori e ripetizioni | `retry_policy.py:12` `FailureKind`, `:44` `classify_failure` (riconosce «rate limit», «429», «too many requests» → `RATE_LIMIT`), `:73` `decide_retry` | classifica e decide la ripetizione | nessun `QUOTA_EXHAUSTED`, nessun orario di ripristino, nessun cooldown per provider |
| Costi | `cost_governor.py:217` `monthly_cap_eur` (setting `governor.monthly_cap_eur`, default 10), `pricing.py`, `ledger.py` `write_cost` | tetto in euro dei provider a gettone | nessun consumo delle CLI ad abbonamento |
| Cloud | `compute/adapters/cloud_backends.py`: `CloudAdapter` (`:62`, con `quote_fn`, `provision_fn`, `destroy_fn`), `CloudQuote`, `IaCPlan` (`:115`, `approve()`/`apply()`) | adattatori iniettabili, `UNKNOWN` senza API | nessun backend reale; **nessuna rotta lo collega** (solo `tests/compute/test_remote_backends.py` lo usa) |
| Rotte compute | `server.py:795-889`: `/api/compute/inventory`, `profiles`, `control-state`, `kill-switch`, `kill-switch/release`, `recovery`, `watchdog`, `watchdog/tick`, `leases` (GET, POST) | inventario, interruttore generale, sorveglianza dei lease con budget | nessuna rotta per creare/avviare/spegnere/distruggere |
| Contratti compute | `contracts/compute.py`: `ComputeRequest`, `ComputeOffer`, `ComputeLease`, `LeaseState`, `BillingState`, `ApprovalReceipt` | stati e tipi dei lease | campi cloud (regione, immagine, tetto) |
| Sicurezza | `vault.py`, `local_vault/`, `store_secret_broker.py` (`issue`/`redeem`), `gate.py` `Gate`, `ledger.py` `Ledger`, `egress.py` `outbound` | segreti, approvazioni, registro, filtro in uscita | nessuna regola per il cloud |

Nota: la brief citava `/api/keys` come chiavi dei provider. Non lo sono: la rotta giusta è `/api/credentials`. Questo
spec estende quella, non `/api/keys`.

## 3. Parte A — provider AI gestiti dalla plancia

### 3.1 Aggiunta e gestione

Modulo nuovo `ryzhuk_os/provider_registry.py` (l'elenco dei provider oggi è codice; diventa anche dato dell'utente).
- **Voce di provider** (`provider-entry`): `id`, `etichetta`, `tipo` (`catalogo` | `litellm` | `custom`), `baseUrl`
  (solo `custom`, con `https://` obbligatorio fuori da `localhost`), `credenziale` (id del vault, mai il valore),
  `modelli` (elenco, con `prezzo_in`, `prezzo_out`, `contesto`, `fonte`), `abilitato`, `ordine_ripiego`.
- Le voci predefinite vengono da `CATALOG` e `LITELLM_PROVIDERS`; quelle aggiunte dal capo stanno nello `Store`
  (tabella `provider_entries`, migrazione con `PRAGMA user_version`, come nel motore sez. 2.5). Una voce `custom` copre
  anche OpenRouter e qualunque servizio compatibile OpenAI senza codice (zero righe in `providers.py`).
- **Rotte** (sottili, ricavano l'attore e chiamano il servizio): `GET /api/providers`, `POST /api/providers`,
  `PATCH /api/providers/<id>`, `DELETE /api/providers/<id>`, `POST /api/providers/<id>/test` (riusa `providers.probe`,
  `:1362`). Le chiavi si inseriscono con `POST /api/credentials` esistente; la voce le collega per id.
- **Test di collegamento:** la `probe` parte solo su richiesta e passa da `egress.outbound`; l'esito va nel ledger senza
  il corpo della risposta.
- Cancellare una voce con agenti che la usano è vietato (elenco degli agenti nella risposta 409).

### 3.2 Catena di ripiego con cooldown (ripiego e L1)

Modulo `ryzhuk_os/provider_fallback.py` (nostro, ispirato al router LiteLLM e al formato `strategy: fallback` di
Portkey; solo idea e riscrittura piccola).
- `retry_policy.FailureKind` guadagna `QUOTA_EXHAUSTED`, distinto da `RATE_LIMIT`; `classify_failure` lo riconosce da
  un elenco di testi per provider e per CLI, **verificato sulle CLI installate** (mai a memoria) e tenuto in
  `ryzhuk_os/provider_quota.py`. Il messaggio di ripristino («resets 15:00», «retry after 30s», intestazione
  `Retry-After`) viene letto in `riprendi_dopo`; se non c'è: attesa crescente 5, 15, 60 minuti.
- Catena: elenco ordinato di coppie provider-modello approvato dal capo (setting `provider.catena_ripiego`, **fonte unica**: il
  motore, L1, la legge da qui e non ha una chiave propria). Su `RATE_LIMIT` o `QUOTA_EXHAUSTED` la voce va in **cooldown**
  fino a `riprendi_dopo` e la chiamata passa alla successiva; a cooldown scaduto la voce torna in testa, senza
  attendere un riavvio.
- Una coppia senza il consenso della decisione A10 (coppia agente-provider) non entra mai in catena; il codice e i
  segreti verso un provider nuovo seguono il consenso del motore (criterio 35).
- Catena vuota o tutta in cooldown: una sola `Domanda` al capo (nessuna ripetizione a raffica) e la chiamata fallisce
  con l'orario di ripresa più vicino.
- `hub.py` (ripetizioni degli agenti `api`, ~`:1197`) e `providers.run` (`:1183`) chiamano la catena; nessuna altra
  strada verso i provider.

### 3.3 Quote, limiti, prezzi, contesto

- **Prezzi e contesto:** il file `model_prices_and_context_window.json` di LiteLLM (MIT) si copia come dato in
  `ryzhuk_os/data/model_prices.json` con riga di provenienza e `THIRD_PARTY_NOTICES.md`; mai la cartella `enterprise/`.
  L'aggiornamento è un comando manuale (`scripts/aggiorna_prezzi.py`, esce con diff, non scrive da solo). Il capo può
  correggere un prezzo a mano dalla plancia (`fonte: "capo"` vince sempre).
- **Limiti per provider:** `limite_richieste_min`, `limite_gettoni_min`, `tetto_mensile_eur` per provider (campi della
  voce). Il tetto mensile totale resta `governor.monthly_cap_eur`; quelli per provider sono sotto-tetti.
- **Consumo delle CLI ad abbonamento** (Claude Code, Codex, Gemini CLI): `ryzhuk_os/usage_limits.py` legge i log
  locali (idea di ccusage e di Claude-Code-Usage-Monitor, riscritta in Python, nessun programma esterno obbligatorio;
  `ccusage --json` resta un'opzione di sola lettura) e calcola consumo per finestra di 5 ore e per settimana, con
  previsione di esaurimento. Il percorso dei log è letto in sola lettura, mai inviato fuori. Alimenta la plancia e il
  segnale preventivo di L1: a 90 % di una finestra la catena passa alla coppia successiva **prima** dell'errore.
- Costo in euro: i provider a gettone passano da `cost_governor.estimate` e `Ledger.write_cost`; l'abbonamento scrive
  nel ledger una riga a costo 0 con le unità di consumo, così R4 (ambienti-sessioni) non vede euro falsi.

### 3.4 Plancia

Pagina «Provider»: elenco con stato (ok, cooldown fino alle …, senza chiave), aggiungi/modifica/prova/disabilita,
ordine della catena con trascinamento, prezzi e contesto per modello, consumo delle CLI con barra per finestra, ultimi
errori. Nessuna chiave si mostra: solo l'ultimo gruppo di 4 caratteri.

## 4. Parte B1 — macchine e container remoti, gestiti come gli ambienti locali

Un **ambiente remoto** è un lease di `compute` con un adattatore cloud: stesse rotte, stessi stati, stesso gate degli
ambienti locali dello spec Ambienti-sessioni. Non si crea nessuna strada parallela.

### 4.1 Backend reali (adattatori in `compute/adapters/cloud/`, collegati a `cloud_backends.py`)

Nessuna dipendenza nuova: adattatori REST propri con `httpx` (già in `pyproject.toml:21`), ogni chiamata attraverso `egress.outbound`, dentro funzioni iniettabili che si passano a `CloudAdapter` (`compute/adapters/cloud_backends.py:62`: quote/provision/destroy). Apache Libcloud (trunk 590aaf2b, Apache-2.0) non ha driver per Hetzner, RunPod né Vast: non è dipendenza e non si crea `vendor/libcloud`.
- **`hetzner`** (primo cloud reale, tappa PC5): crea/elimina server, listino tipi e prezzi, chiave SSH, firewall; schema del driver DigitalOcean di Libcloud come modello e parti utili di hcloud-python (chiamate server, modelli dati) copiate se adatte. Token API nel vault.
- **`gpu_generic`**: due sottobackend, `runpod` (create/terminate pod) e `vast` (search offers / create instance),
  parti utili (chiamate pod/istanza, modelli dati) copiate da runpod-python e vast-python se adatte.
- `sandbox_saas` (E2B, chiave API), dopo il primo giro.
- Ogni backend è un file in `compute/adapters/cloud/` (`hetzner.py`, `runpod.py`, `vast.py`) con le tre funzioni (`quote_fn`, `provision_fn`,
  `destroy_fn`) più `start_fn`/`stop_fn` dove il servizio le ha; `CloudAdapter` guadagna `start`/`stop` opzionali
  (metodo mancante → `CloudProviderError`, come oggi per `provision`).
- Senza credenziali: `availability()` resta `UNKNOWN`; mai un successo simulato.

### 4.2 Rotte (estensione di `/api/compute/*`)

Rotte nuove, sottili, sulle stesse regole delle esistenti (kill-switch, watchdog, `permissions.authorize`):
`GET /api/compute/cloud/offers` (preventivi, nessuna spesa), `POST /api/compute/cloud/machines` (crea: richiede
l'approvazione, 4.3), `POST .../machines/<id>/start`, `.../stop`, `DELETE .../machines/<id>` (distrugge e verifica con
`destroy()` che le risorse siano sparite), `GET /api/compute/cloud/machines`. Ogni macchina creata è iscritta al
watchdog esistente (`POST /api/compute/leases`, `server.py:889`) con `hourlyUsd` e `budgetUsd`: quando il budget finisce
il watchdog la ferma, e il kill-switch (`server.py:829`) blocca le creazioni e **spegne** (stop, dati conservati) tutte le macchine cloud: la distruzione non è mai automatica, resta una proposta con ok del capo (R6, `Gate`).

### 4.3 Costi, tetto e approvazione

- **Controllo preventivo e prenotazione (B1).** Prima di `provision`: `ore_max × costo_orario` (in euro, vedi cambio sotto) deve essere ≤ residuo del tetto cloud **meno le prenotazioni aperte**. Controllo e prenotazione sono un'unica operazione atomica nello `Store` (tabella `cloud_reservations`): due creazioni approvate in parallelo non superano insieme il tetto. La prenotazione si rilascia a fine macchina (stop, distruzione, scadenza) sostituita dal costo reale; se `provision` fallisce si rilascia subito.
- **Cambio.** Il watchdog e `ComputeOffer` lavorano in USD (`contracts/compute.py:167` `max_cost_usd`, `:236` `estimated_total_usd`), il tetto in EUR: setting `cloud.cambio_usd_eur`, scelto dal capo, applicato con arrotondamento per eccesso (si sovrastima); senza cambio impostato le creazioni rispondono 403.
- Ogni creazione produce un preventivo (`ComputeOffer.estimated_total_usd`) mostrato al capo; la `ApprovalReceipt` lega
  approvazione, importo massimo e orario di scadenza. Senza ricevuta valida `provision` non parte.
- Le macchine con costo orario hanno **durata massima obbligatoria** (default 4 ore, configurabile per richiesta, mai senza limite) e spegnimento automatico.
- Il costo realmente speso si legge dal servizio (fatturazione del provider) e si scrive nel ledger; se la lettura
  fallisce si conta il costo massimo (si sovrastima, non si sottostima).
- **Distruggi**: le macchine sono tutte etichettate (`ryzhuk=<id>`); `POST /api/compute/cloud/sweep` elenca le risorse con
  l'etichetta che non hanno un lease (orfani) e le **propone** al capo: la cancellazione resta sua, come R6.

### 4.4 Come lavora l'agente su una macchina remota

La sessione (spec Ambienti-sessioni) si collega via SSH con la chiave del vault; il codice esce solo dopo il consenso
della coppia agente-provider-macchina e dopo `egress.outbound`; i segreti seguono AS3 (file temporaneo per sessione).
Il lavoro finito torna in git sul branch della tappa; la macchina si distrugge alla chiusura dell'ambiente.

## 5. Parte B2 — account cloud completi con OpenTofu

- Il capo collega un account (AWS, Azure, GCP, Cloudflare, Hetzner…) con credenziali nel vault, con **permessi minimi**
  e, dove il cloud lo permette, un ruolo dedicato a Ryzhuk (mai la chiave radice: la plancia lo avvisa).
- **OpenTofu come processo esterno** (`tofu`), mai importato: `ryzhuk_os/iac_runner.py` lancia `tofu init/plan/apply/
  destroy` con `subprocess` (come `run_text_program` del motore), in una cartella `data/iac/<progetto>/`, con
  l'ambiente ridotto a quello necessario e le credenziali passate come variabili d'ambiente del solo processo.
- `plan` produce un `IaCPlan` (`plan_json` da `tofu show -json`, conteggio risorse, **stima del costo mensile**).
  `IaCPlan` (`cloud_backends.py:115`) guadagna `plan_hash` (sha256 di `plan_json`); `approve(receipt)` (oggi `:122`, senza attore né gate) richiede una ricevuta del `Gate` legata all'hash; `apply` ricalcola l'hash e rifiuta un piano modificato dopo l'approvazione. Oggi è già vero solo che `apply` rifiuta un piano non revisionato (`:129`).
- Cancellazioni (`destroy`, risorse da eliminare nel piano) e modifiche a DNS, IAM e database di produzione sono
  **sempre** ok esplicito del capo, mai automatici; i piani che creano costo oltre il tetto (sezione 6) non partono.
- Lo stato (`terraform.tfstate`) è un segreto, mai nel repository né nel ledger. `tofu` lo deve leggere in chiaro durante il run, quindi: cifratura nativa dello stato di OpenTofu (≥ 1.7, chiave data dal broker con scadenza) oppure cartella temporanea cancellata a fine run; a riposo non resta nessun `*.tfstate` in chiaro sul disco.
- Moduli HCL: un modulo per scopo (database, bucket, DNS, rete) in `docs/` o `data/iac/modelli/`, scritti da noi o
  copiati dal registro di OpenTofu con la provenienza annotata.
- SkyPilot e dstack: solo programmi esterni opzionali, non in questo spec (decisione del capo se servono).

## 6. Tetto di spesa cloud separato

- Setting `cloud.monthly_cap_eur`, **default 0** (scelta C2). Funzione `cost_governor.cloud_monthly_cap_eur(store)` (converte con `cloud.cambio_usd_eur`),
  gemella di `monthly_cap_eur` (`cost_governor.py:217`) ma **senza** il default 10: vuoto, illeggibile o negativo = 0.
- Il tetto AI da 10 €/mese e quello cloud **non si sommano e non si prendono in prestito**: uno speso non libera
  l'altro. `Ledger.spent_since` (`ledger.py:214`, oggi senza categoria) **guadagna** un filtro per categoria `cloud`.
- Con tetto 0 le rotte che creano risorse rispondono 403 con il motivo «tetto cloud a 0 €: alzalo dal pannello»;
  preventivi e letture restano permessi (non costano).
- Il capo lo alza dal pannello «Cloud» (campo in euro, scritto con `permissions.setting` e registrato nel ledger con
  vecchio e nuovo valore). Solo il capo: la regia e il gestore **non** possono alzarlo.
- Avviso all'80 %; al 100 % il gestore mette in pausa le sessioni sulle macchine remote e **spegne** le macchine
  (le distrugge solo su ok del capo se hanno dati non salvati). Le spese ricorrenti (storage, IP, database) contano
  nel tetto per il loro costo mensile intero, il primo giorno.
- Un piano IaC la cui stima supera il residuo del mese (meno le prenotazioni aperte) non passa all'approvazione.
- **Kill-switch e tetto: stop, non distruzione.** Oltre il tetto, o col kill-switch, le macchine si fermano (stop) con i dati conservati e le creazioni sono bloccate. La distruzione passa sempre dal `Gate` con l'ok del capo.

## 7. Contratti

In `ryzhuk_os/contracts/` (i test di contratto esistenti li registrano; `scripts/verify_contract_registry.py`):
- `cloud.py`: `CloudMachineRequest` (provider, tipo, regione, immagine, ore_max, etichette), `CloudMachine` (id, stato
  come `LeaseState`, costo_orario, costo_speso, scadenza), `CloudCap` (tetto, speso, residuo, mese).
- `provider_entry.py`: `ProviderEntry`, `ProviderModel` (prezzi, contesto, fonte), `FallbackChain`, `Cooldown`
  (provider, fino_a, motivo).
- `iac.py`: `IaCPlanRecord` (hash, risorse, costo_mensile_stimato, approvato_da, stato).
- Gli schemi JSON stanno in `schemas/contracts/`; tutti i campi in snake_case come gli eventi della squadra; versione nel
  nome. Gli eventi SSE sono `provider-state` e `cloud-state`.

## 8. Sicurezza

- **Segreti:** token cloud e chiavi provider solo nel vault (`vault.py`, `local_vault/`, `store_secret_broker`);
  mai nei log, nei prompt, nel ledger né nella risposta delle rotte. I processi esterni (`tofu`) ricevono il segreto
  da `StoreSecretBroker.issue` con scadenza corta e `revoke` a fine uso.
- **Approvazioni:** creare, avviare, distruggere e applicare passano da `Gate` (`gate.py`) con la ricevuta; le
  capacità nuove in `permissions.py` (`cloud_lettura`, `cloud_scrittura`, `cloud_cancella`, `provider_gestione`); il
  livello predefinito è «chiedi» e la cancellazione è solo del capo.
- **Registro:** ogni azione è una riga firmata nel ledger (`Ledger.write`) con attore, risorsa, costo stimato e
  esito; mai i segreti.
- **Uscite:** ogni chiamata ai servizi cloud e ai provider passa da `egress.py` (nuova funzione `egress.host_ammesso(url)` e setting `cloud.host_ammessi`, tappa PC0: `api.hetzner.cloud`,
  `api.runpod.io`, `console.vast.ai`, il `baseUrl` del `custom`, i registri di OpenTofu); host non in elenco = rifiuto.
  Il payload verso un provider passa da `egress.outbound` (`egress.py:559`).
- **Kill-switch:** il kill-switch esistente (`/api/compute/kill-switch`) blocca le creazioni cloud e spegne le macchine (stop); nessun destroy senza ok del capo.
- **Provenienza:** codice copiato da `libcloud/utils/retry.py` (adattato), dal driver DigitalOcean di Libcloud (schema), da hcloud-python, runpod-python, vast-python, LiteLLM (dati): l'esecutore verifica commit e percorso, intestazione `# Adattato da <progetto>/<percorso>` e voce in `THIRD_PARTY_NOTICES.md`. La licenza non è mai un limite (AGENTS.md, «Riuso»).

### 8b. Privacy: dato, percorsi, controllo

Per ogni uscita nuova: cosa esce, cosa non esce mai. Redazione sempre via `egress.outbound` (`egress.py:559`); i segreti e `data/` non escono mai.

| Dato | Percorso nel codice | Cosa esce / non esce | Controllo e test-esca |
|---|---|---|---|
| Chiave del provider AI | `POST /api/credentials` (`server.py:937`) → vault → `credential_for` (`providers.py:1348`) | esce solo come intestazione verso l'host del provider; mai in ledger, log, prompt, risposte | `egress.outbound` redige; test con chiave-esca |
| Token cloud | vault → `StoreSecretBroker.issue` / `revoke` (`store_secret_broker.py:46`/`:95`) → env del solo processo `tofu` o intestazione REST | esce solo verso host ammessi; mai in `data/iac`, log, ledger | scadenza corta, `revoke` a fine uso; test con token-esca |
| tfstate | `data/iac/<progetto>/` | non esce mai (né repository, né ledger, né provider) | cifratura nativa o cartella temporanea (sez. 5); test: nessun `*.tfstate` in chiaro |
| Log locali delle CLI | `usage_limits.py` (3.3: contengono prompt e codice) | nel ledger e nell'SSE solo conteggi e finestre; mai testo dei prompt né del codice; il percorso non esce | test con log-esca: il testo non compare nelle uscite |
| Payload di `probe` | `providers.py:1362` → `egress.outbound` (`egress.py:559`) | esce un messaggio di prova minimo; il corpo della risposta non va nel ledger | test: payload senza `data/` né segreti |
| Uscite cloud (REST, SSH, registri OpenTofu) | `egress.host_ammesso` | codice solo dopo il consenso della coppia agente-provider-macchina; `data/` e segreti mai | host fuori elenco rifiutato; test-esca su `data/` |

## 9. Test e prove senza rete

Nessun test chiama la rete né spende. Trasporti finti iniettati nelle funzioni: un trasporto `httpx` finto che risponde da
fixture (create, delete, listino, 429, «usage limit reached, resets 15:00», fatturazione), un `tofu` finto (script che
stampa un piano JSON), un orologio finto, il vault in memoria. Un solo test marcato `manuale` e fuori dalla CI può
provare un server vero da 0,01 € con il tetto alzato a mano: lo lancia il capo, mai la CI. Test in `tests/compute/` e
`tests/test_provider_*.py`.

## 10. Criteri di accettazione (offline)

1. Una voce `custom` con `baseUrl` e chiave aggiunta da `POST /api/providers` risponde alla `probe` finta e compare
   in `GET /api/providers` senza mostrare la chiave.
2. Una voce con `baseUrl` `http://` non locale è rifiutata.
3. Cancellare un provider usato da un agente dà 409 con l'elenco degli agenti.
4. Un agente finto stampa «usage limit reached, resets 15:00»: `classify_failure` dà `QUOTA_EXHAUSTED` e
   `riprendi_dopo` = 15:00; con l'orologio finto la chiamata continua sulla coppia successiva entro un ciclo e alle
   15:00 la prima torna in testa.
5. Senza catena: una sola domanda al capo e nessuna pausa/ripresa a raffica (L1).
6. Una coppia senza consenso A10 non entra mai in catena.
7. Un 429 con `Retry-After: 30` mette la voce in cooldown 30 s e non conta come `QUOTA_EXHAUSTED`.
8. `usage_limits` su un log finto calcola la finestra di 5 ore; a 90 % la catena passa avanti prima dell'errore.
9. Un prezzo corretto a mano (`fonte: "capo"`) non viene sovrascritto da `aggiorna_prezzi.py`.
10. Con tetto cloud 0 (default) `POST /api/compute/cloud/machines` risponde 403; un preventivo `GET .../offers` funziona.
11. Con il tetto a 5 € e un preventivo da 2 €, `provision_fn` finta riceve una chiamata; senza `ApprovalReceipt` valida
    non ne riceve nessuna.
11d. Tetto per provider: vedi decisione 5d (sezione 13), con test.
11b. Tetto 5 €, preventivo 6 € → 403 e `provision_fn` mai chiamata; due richieste da 3 € in parallelo → una sola passa; la prenotazione si rilascia a fine macchina e se `provision` fallisce.
11c. Con un cambio finto (`cloud.cambio_usd_eur`) il preventivo in USD è convertito e arrotondato per eccesso; senza cambio → 403.
12. Il tetto cloud e il tetto AI sono indipendenti: spendere tutto l'uno non cambia il residuo dell'altro.
13. Regia e gestore non possono alzare il tetto cloud (rifiuto in `permissions`); il capo sì, con riga nel ledger.
14. A durata massima la macchina finta viene spenta; al 100 % del tetto il gestore la spegne e mette in pausa la
    sessione; il kill-switch spegne tutto e blocca le creazioni; nessun destroy senza ok del capo.
15. `destroy_fn` che lascia una risorsa residua fa restituire `False` e il lease non va in `destroyed`.
16. Un orfano con etichetta `ryzhuk` senza lease compare in una proposta e non viene cancellato senza ok.
17. Un `IaCPlan` non approvato non fa partire `tofu apply` (finto); un piano modificato dopo l'approvazione è rifiutato
    (hash diverso); un piano con cancellazioni chiede sempre l'ok; dopo il run nessun `*.tfstate` in chiaro sul disco.
18. Un piano con stima oltre il residuo del tetto non arriva all'approvazione.
19. Nessun segreto compare in ledger, log, risposte delle rotte, prompt (test con segreto-esca).
20. Un host fuori elenco è rifiutato da `egress.host_ammesso`; i test non aprono nessun socket (fixture `no_socket` in `tests/conftest.py`, PC0).
22. Privacy: per ogni riga della tabella di sezione 8b un test con dato-esca verifica che non compaia dove non deve.
21. Un `CloudAdapter` senza credenziali resta `UNKNOWN` e non simula successi.

## 11. Tappe proposte (una PR ciascuna, in ordine)

| Tappa | Contenuto | Dipende da | Modello / rischio |
|---|---|---|---|
| PC0 | Contratti `cloud`, `provider_entry`, `iac`, schemi, registro, capacità in `permissions.py`, setting `cloud.monthly_cap_eur` (default 0), `cloud.cambio_usd_eur`, `cloud.host_ammessi`, `cloud_monthly_cap_eur`, `egress.host_ammesso`, fixture `no_socket` | spec approvata | Opus / medio (contratti) |
| PC1 | `provider_registry.py`, tabella `provider_entries`, rotte `/api/providers`, prezzi come dato con provenienza | PC0 | Sonnet / medio |
| PC2 | `provider_quota.py`, `QUOTA_EXHAUSTED` in `retry_policy.py`, `provider_fallback.py` (catena e cooldown), uso in `hub.py` e `providers.run` | PC1 | Opus / alto (instradamento) |
| PC3 | `usage_limits.py` (consumo delle CLI, finestre, previsione), righe a costo 0 nel ledger | PC2 | Sonnet / medio |
| PC4 | Pagina «Provider» della plancia | PC1-PC3, S15b | Sonnet / medio (file caldi) |
| PC5 | `CloudAdapter` con `start`/`stop`, adattatore `cloud/hetzner.py` (primo cloud reale) con `retry.py` adattato e trasporto finto, rotte `/api/compute/cloud/*`, ricevuta, durata massima, etichette | PC0, AS1 | Opus / alto (spesa) |
| PC6 | Tetto cloud separato e tetto per provider (`cloud_reservations` per provider): filtro del ledger, avviso 80 %, spegnimento al 100 %, pannello «Cloud» | PC5 | Opus / alto (spesa) |
| PC7 | Adattatori `cloud/runpod.py` poi `cloud/vast.py` (ordine Hetzner, RunPod, Vast) | PC5 | Sonnet / medio |
| PC8 | `iac_runner.py` con `tofu` finto, piano con costo stimato, `approve` legato all'hash, moduli base | PC6 | Opus / alto (cancellazioni, segreti) |
| PC9 | Sessioni su macchine remote (SSH, consenso, ritorno in git), orfani come proposta | PC5, AS4b, AS7 | Opus / alto |
| PC10 | Prova manuale reale da 0,01 € con tetto alzato dal capo, documenti e retrospettiva | PC9 | Sonnet / basso |

Ogni tappa porta il suo test e aggiorna `docs/roadmap.md`. PC2, PC5, PC6, PC8 e PC9 toccano instradamento, spesa,
cancellazioni o segreti: revisione indipendente del diff. Le tappe PC4 e PC6 toccano `server.py`/`index.html` (file
caldi): in serie con le altre.

## 12. Riuso (provenienza)

Nessuna dipendenza nuova: REST con `httpx` o un programma esterno. Fonti, da annotare in `THIRD_PARTY_NOTICES.md`
alla tappa che le copia: Apache Libcloud (Apache-2.0, `libcloud/utils/retry.py` e schema del driver DigitalOcean; nessun
driver Hetzner/RunPod/Vast), hcloud-python (MIT, Hetzner), runpod-python (MIT), vast-python (MIT), LiteLLM (MIT, file prezzi
come dato, router come idea), Portkey (MIT, solo formato di configurazione come idea), ccusage e
Claude-Code-Usage-Monitor (MIT, calcolo delle finestre come idea), OpenTofu (MPL-2.0, programma esterno), E2B
(Apache-2.0, interfaccia), SkyPilot e dstack (Apache/MPL, solo programmi esterni opzionali). Scartati: Daytona
(archiviato), DevPod (poco mantenuto), Modal (chiuso), Coder (troppo grosso). Libcloud non è dipendenza né vendor.

## 13. Decisioni del capo (10/12/2026)

- **5a.** Hetzner è il primo cloud reale (tappa PC5, primo adattatore).
- **5b.** Durata massima predefinita di una macchina: 4 ore, configurabile per richiesta, mai senza limite.
- **5c.** Ordine: Hetzner, poi RunPod, poi Vast (tappe PC5, PC7 e catena di ripiego nello stesso ordine).
- **5d.** Un tetto di spesa per provider oltre al totale mensile cloud, che resta a 0 € finché il capo non lo alza.
  Chiavi: `cloud.monthly_cap_eur` (totale) e `cloud.provider_cap_eur.<hetzner|runpod|vast>` (default 0). Il controllo
  preventivo (4.3) richiede `ore_max × costo_orario` ≤ residuo del totale **e** ≤ residuo del provider, meno le prenotazioni
  aperte di entrambi; la prenotazione in `cloud_reservations` ha la colonna `provider` ed è atomica come sopra.
  Criterio di accettazione 11d, con test: totale 10 €, Hetzner 3 €, preventivo 4 € su Hetzner → 403 e `provision_fn`
  mai chiamata; lo stesso preventivo su RunPod (tetto 5 €) passa; prenotazioni di due provider non si sommano nel tetto dell'altro.
- **5e.** La funzione sta dentro Ryzhuk OS copiando i moduli, senza dipendenze nuove. Adattatori REST propri in
  `ryzhuk_os/compute/adapters/cloud/` con `httpx` e `egress.outbound`, collegati a `CloudAdapter`
  (`compute/adapters/cloud_backends.py`). Si copiano `libcloud/utils/retry.py` (adattato) e lo schema del driver
  DigitalOcean (modello per Hetzner), più le parti utili dei client ufficiali se la tappa le trova adatte; verifica di
  commit e percorso, intestazione `# Adattato da`, riga in `THIRD_PARTY_NOTICES.md`. La licenza non è mai una condizione.

## 14. Domande ancora aperte

1. Distruzione automatica con dati non salvati (proposta: no, solo spegnimento).
2. Quali account della parte B2 per primi (proposta: Cloudflare per DNS e Hetzner per la rete, poi AWS se serve).
