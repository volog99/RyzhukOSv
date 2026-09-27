# Componenti di terzi / Third-party components

Ryzhuk OS e' distribuito con una licenza proprietaria (vedi `LICENSE`). Usa i
componenti elencati qui sotto, ognuno regolato dalla propria licenza, che per
quel componente prevale sulla licenza di Ryzhuk OS. Tutte le licenze elencate
consentono l'uso in un programma proprietario, a condizione di riportarne gli
avvisi.

Ryzhuk OS is distributed under a proprietary license (see `LICENSE`). It uses
the components listed below, each governed by its own license, which prevails
over the Ryzhuk OS license for that component.

Licenze verificate sui metadati dei pacchetti installati il 21/09/2026.

## Dipendenze obbligatorie e loro dipendenze / Required dependencies

| Componente | Licenza | Sorgente |
|---|---|---|
| tiktoken | MIT | https://github.com/openai/tiktoken |
| regex | Apache-2.0 AND CNRI-Python | https://github.com/mrabarnett/mrab-regex |
| requests | Apache-2.0 | https://github.com/psf/requests |
| urllib3 | MIT | https://github.com/urllib3/urllib3 |
| charset-normalizer | MIT | https://github.com/jawah/charset_normalizer |
| idna | BSD-3-Clause | https://github.com/kjd/idna |
| certifi | MPL-2.0 | https://github.com/certifi/python-certifi |
| httpx | BSD-3-Clause | https://github.com/encode/httpx |
| httpcore | BSD-3-Clause | https://github.com/encode/httpcore |
| h11 | MIT | https://github.com/python-hyper/h11 |
| anyio | MIT | https://github.com/agronholm/anyio |
| exceptiongroup (solo Python < 3.11) | MIT | https://github.com/agronholm/exceptiongroup |
| typing-extensions (solo Python < 3.13) | PSF-2.0 | https://github.com/python/typing_extensions |
| cryptography | Apache-2.0 OR BSD-3-Clause | https://github.com/pyca/cryptography |
| cffi | MIT | https://github.com/python-cffi/cffi |
| pycparser | BSD-3-Clause | https://github.com/eliben/pycparser |

`certifi` e' sotto MPL-2.0: si usa senza modificarlo. Se un giorno lo si
modificasse, i file modificati andrebbero resi disponibili con la stessa
licenza.

## Dipendenze facoltative / Optional dependencies

Installate solo da chi le richiede (`pip install -e '.[browser]'`,
`'.[llm]'`). Non fanno parte della distribuzione di base.

| Componente | Licenza | Sorgente |
|---|---|---|
| playwright | Apache-2.0 | https://github.com/microsoft/playwright-python |
| litellm | MIT | https://github.com/BerriAI/litellm |

## Componenti frontend vendorizzati (JS) / Vendored frontend components

Vendorizzati sotto `ryzhuk_os/web/vendor/` (nessuna build: SPA a file unico),
provenienza e sha256 nel `PROVENANCE.txt` di ciascuna cartella.

| Componente | Versione | Licenza | Sorgente |
|---|---|---|---|
| cytoscape.js | 3.34.3 | MIT | https://github.com/cytoscape/cytoscape.js |

## Testi integrali / Full license texts

Le licenze MIT, BSD e Apache chiedono che il testo integrale accompagni ogni
copia distribuita. Quando si prepara il pacchetto di installazione, il file
`THIRD_PARTY_LICENSES.txt` va generato dalle versioni esatte incluse, in un
ambiente virtuale pulito dove sono installate solo le dipendenze di Ryzhuk OS
(altrimenti finiscono nell'elenco anche gli strumenti di sviluppo):

```
pip install pip-licenses
pip-licenses --with-license-file --no-license-path --format=plain-vertical ^
    --output-file THIRD_PARTY_LICENSES.txt
```

e distribuito insieme a questo file.
