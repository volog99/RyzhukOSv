# Ryzhuk Weave — prova locale e percorso al test con due provider reali

Stato: **prototipo sperimentale**, non abilitato nel runtime di produzione. Le SPEC 002/003/005/018/019 restano normative per la versione finale. La prova è separata da `PatchEngine`, `ContractRepository`, `AgentMessageBus` e `Owner Gate` ufficiali; prima di qualsiasi attivazione reale, integrare questi contratti senza creare una seconda fonte autorevole.

## Verifiche effettuate in ambiente isolato (2026-11-06)
- `PYTHONPATH=. pytest -q tests/test_weave_gateway.py`: 10 test superati; 100 interleaving di due agenti **deterministici**, due processi Python indipendenti, revisione concorrente dello stesso file, rifiuto delle modifiche sovrapposte, blocco senza approvazione, symlink/path traversal, riapplicazione idempotente.
- `python docs/specs/synapse-weave/contracts/validate_contracts.py`: 9 schemi, 9 esempi positivi, 15 casi negativi verificati. Sono **solo test documentali**.
- `python scripts/weave_real_provider_smoke.py --preflight`: eseguito; nessuna credenziale provider configurata nell'ambiente di esecuzione. Non sono state effettuate chiamate AI billabili.

## Come effettuare il test API live dal PC di sviluppo
Il comando deve essere eseguito dall'origine del repository installato, con accesso al codice Python. Usare modelli API realmente disponibili nel proprio account e **due provider distinti**, per esempio `OpenAI` e `Anthropic`. Gli abbonamenti web ChatGPT e Claude non sono automaticamente credenziali API.

1. Configurare nelle variabili d'ambiente `OPENAI_API_KEY` e `ANTHROPIC_API_KEY` (o le chiavi degli altri provider supportati), senza inserirle nei file del repository e senza pubblicarle.
2. Eseguire `python scripts/weave_real_provider_smoke.py --preflight` per controllare solo la configurazione.
3. Eseguire, consapevoli di eventuali costi API, `python scripts/weave_real_provider_smoke.py --provider-a OpenAI --model-a MODELLO_DISPONIBILE_A --provider-b Anthropic --model-b MODELLO_DISPONIBILE_B --confirm-api-spend`.
4. Il test invia a ogni modello **solo un esempio sintetico** di due funzioni, non carica il repository o dati personali; limita le risposte e rifiuta import, codici imprevisti, modifiche fuori perimetro. I modelli rispondono con una proposta di file; il gateway unisce le modifiche su un vero file temporaneo. Il risultato generato è analizzato con AST, **non viene eseguito**.

Il comando genera un unico report testuale privo di segreti, mostra provider/modelli e token dichiarati e restituisce codice di uscita non zero in caso di errore. Non garantisce un tetto monetario esatto: interrompere se i costi API non sono approvati. L'uso su dati reali, deploy e modifica di `main` richiedono i gate esistenti.

## Limiti di sicurezza e affidabilità della prova
- Le due chiamate live sono due esecuzioni effettive di provider diversi **solo se le API rispondono**. Questo test non crea autonomamente agenti residenti né valida la governance del runtime completo.
- Il lock su file protegge gli scrittori cooperanti, **non** scrittori esterni che ignorano il lock, editor simultanei o un filesystem di rete con lock non affidabili.
- La fusione è testuale su righe: modifiche apparentemente disgiunte possono essere semanticamente incompatibili. Per la versione finale serve verifica indipendente dei requisiti, suite completa, review, replay e recovery del commit.
- Il crash test simula l'interruzione prima della promozione e ripresa su nuova istanza; non dimostra fault injection durante `os.replace` o recupero di eventi già inviati.
- L'esecuzione di test su repository completo o provider reali **non** è avvenuta nell'ambiente corrente. Le prove locali eseguono un pacchetto estratto, con il medesimo codice della proposta.
- Gli eventi di integrazione sono restituiti come `IntegrationReceipt`, ma non ancora persistiti nell'EventEnvelope esistente.

## Percorso per il prossimo incremento
Integrare `WeaveGateway` come adapter governato tramite WorkOrder, ContractRepository, ArtifactStore, AgentMessageBus e Gate ufficiali. Aggiungere test dopo crash durante la promozione, lease/fencing, dati multi-tenant, 100 interleaving ripetibili e prova finale con due provider live. Non usare GitHub Actions.