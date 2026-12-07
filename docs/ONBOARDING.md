# Primi passi con Ryzhuk OS

## 1. Aprire la plancia

Dalla cartella del progetto, usa Python 3.12 e avvia il server locale.

```sh
python -m pip install -e .
python -m ryzhuk_os.server
```

Apri `http://localhost:8801`. Su Windows puoi anche usare `Avvia.cmd` dopo aver installato le dipendenze. Per provare una conversazione, aggiungi un agente, scegli il servizio e il modello e invia un breve messaggio. Con Ollama serve il servizio avviato sul PC e almeno un modello installato.

## 2. Provider e chiavi

Puoi configurare le chiavi nella plancia. Il componente che controlla la configurazione dei servizi riconosce anche le variabili elencate qui sotto. La presenza di una chiave da sola non verifica una risposta del modello.

| Provider | Variabile | Note |
|---|---|---|
| OpenAI | `OPENAI_API_KEY` | endpoint OpenAI-compatibile |
| Anthropic | `ANTHROPIC_API_KEY` | ragionamento e review indipendente |
| Google | `GOOGLE_API_KEY` | volume e visione |
| DeepSeek | `DEEPSEEK_API_KEY` | backend ad alto volume |
| OpenRouter | `OPENROUTER_API_KEY` | pool gratuito `openrouter/free` e fallback |
| Mistral, Groq, xAI, Together, DeepInfra, Fireworks | variabile dedicata | capacita opzionali |
| Ollama | nessuna | locale, `http://127.0.0.1:11434` |

```bash
setx OPENAI_API_KEY "sk-..."   # Windows (persistente, fuori dal repo)
```

Verifica con la checklist:

```python
import os
from ryzhuk_os.model_gateway import Gateway
from ryzhuk_os.onboarding import report
check = report(Gateway(environ=dict(os.environ)))
print(check.ready, check.missing_keys)
```

I nomi concreti dei modelli restano sempre visibili (provider, nome commerciale,
model ID, snapshot, costo, motivo e fallback): la trasparenza della sezione 9.1
non ammette etichette come "premium" o "coding" da sole.

## 3. I quattro uffici

Ogni ufficio ha ruoli, prompt, tool, input/output e criteri di accettazione
propri, in `ryzhuk_os/offices.py`:

1. **Sviluppo Web** (`web`) — codice, build, test, performance e accessibilita.
2. **Design e Grafica** (`design`) — flussi, design system, asset, contrasto.
3. **Strategia Digitale** (`strategy`) — SEO, misurazione, crescita, privacy.
4. **Copywriting e Contenuti** (`content`) — testi, fonti, editing, fact checking.

Il Governor (sezione 6.6) non e un quinto ufficio: e una funzione trasversale che
genera Work Order per gli uffici. Gli specialisti si istanziano solo quando il
piano li richiede (`specialists_for`).

## 4. Esempio locale di scelta degli specialisti

```python
from ryzhuk_os.intake import intake_from_request
from ryzhuk_os.offices import specialists_for

order = intake_from_request({"id": "wo-1", "objective": "Pubblicare la landing"}).work_order
print(specialists_for(order))
```

## 5. Risoluzione dei problemi

| Sintomo | Causa | Rimedio |
|---|---|---|
| Nessun provider pronto | chiavi assenti | impostare la variabile o usare Ollama |
| Tool in quarantena | aggiornamento non verificato | verificare manifest, firma, licenza e test, poi `promote` |
| Rilascio bloccato | revisione o evidenze mancanti | `release_blockers(order)` elenca cosa manca |
| Task in `waiting_dependency` | dipendenze aperte | chiudere le dipendenze; `with_dependency_status` applica la transizione |
| Spesa rifiutata | budget esaurito | autorizzare un budget o usare un modello gratuito ammesso |

La funzione `ryzhuk_os.onboarding.diagnose` risponde ai casi noti; per gli altri
controlla il registro degli eventi (`ContractRepository.events`).

## 6. Formazione

- Lascia correre il gate completo prima di ogni modifica: `ruff`, `mypy`, test.
- Ogni consegna passa da revisione indipendente a rischio medio o superiore.
- Autore, verifier e Release Authority restano identita distinte.
- Le azioni sensibili (deploy, pagamento, dominio, cancellazione, privilegi)
  richiedono conferma umana esplicita.
