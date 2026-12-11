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
| tree-sitter (S09, parser dei livelli di struttura di `weave_fusion_symbols.py`) | MIT | https://github.com/tree-sitter/py-tree-sitter |
| tree-sitter-language-pack (S09, versione provata 1.29.0, `>=1.9,<2`) | MIT | https://github.com/Goldziher/tree-sitter-language-pack |

`tree-sitter-language-pack` scarica le grammatiche dalla rete alla prima richiesta. `weave_fusion_symbols.py` non
scarica mai: usa solo le grammatiche gia' nella cache locale (`get_language_cache_only`); senza grammatica il file
va in serie. Chi vuole JavaScript/TypeScript le prepara a mano con `tree_sitter_language_pack.download`.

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
| CodeMirror 6 con `@codemirror/merge` (elenco dei pacchetti in `codemirror/PROVENANCE.txt`) | 6.13.0 | MIT | https://github.com/codemirror/merge |

## Codice copiato e adattato / Adapted source code

File del progetto che portano in cima `# Adattato da <progetto>/<percorso>`.

| File di Ryzhuk OS | Origine | Commit | Licenza |
|---|---|---|---|
| `ryzhuk_os/approval_digest.py` (S19, impronta degli ok del capo) | microsoft/agent-governance-toolkit, `agent-governance-python/agent-mesh/src/agentmesh/governance/approval_protocol/digest.py` e `binding.py` | `2a3d252` | MIT (Copyright (c) Microsoft Corporation) |
| `ryzhuk_os/public_suffix.py` (MC1a, dominio registrabile per la mappa delle connessioni; insiemi al posto del trie) | john-kurkowski/tldextract, `tldextract/tldextract.py` (`_PublicSuffixListTLDExtractor`) | `bf7922f0e472e259ecc073e2395a41b26d34dc5d` | BSD-3-Clause (Copyright (c) 2013-2026, John Kurkowski) |

## File di dati / Data files

Copiati senza modifiche nel pacchetto.

| File di Ryzhuk OS | Origine | Versione | Licenza |
|---|---|---|---|
| `ryzhuk_os/data_files/public_suffix_list.dat` (MC1a; si legge solo la sezione ICANN) | Public Suffix List (Mozilla), https://publicsuffix.org/list/public_suffix_list.dat, scaricato l'11/12/2026 | `VERSION: 2026-12-08_20-45-04_UTC`, `COMMIT: 46320cb23b6d1c992705ca025e47ff1ec3e2e3a5`, sha256 `722081d75d499e0dda094d86342f7456bef8fac92585ce8c69d34d3ef39ca3fc` | MPL-2.0 |

## Programmi esterni / External programs

Programmi che Ryzhuk OS chiama da un ponte P (`ryzhuk_os/bridge_process.py`) se sono
installati sul PC. Non sono nel repository e non si distribuiscono con Ryzhuk OS: il
proprietario li installa dalla release ufficiale indicata. Senza il programma, il ponte
risponde «non installato».

| Programma | Versione | Licenza | Release letta | SHA256 dello zip Windows |
|---|---|---|---|---|
| Weave CLI (Ataraxy-Labs), ponte `ryzhuk_os/weave_bridge.py` (S05) | v0.7.1 (pubblicata il 02/11/2026, commit del tag `527ccb37a951bc114e6988318ad0774771c6d58f`) | Apache-2.0 (licenza del repository; il README dice «MIT OR Apache-2.0») | https://github.com/Ataraxy-Labs/weave/releases/download/v0.7.1/weave-cli-x86_64-pc-windows-msvc.zip | `1a5bfb56b5e819fb249c9f81dba43c0bf99fafa89004d86c51a6fd610b7e4ab7` (verificato il 09/12/2026: coincide con la riga di `checksums.txt` della release e con il digest `sha256:` dell'asset nell'API di GitHub, `gh api repos/Ataraxy-Labs/weave/releases/tags/v0.7.1`; lo zip non è nel repository) |
| ccusage (ryoppippi, https://github.com/ccusage/ccusage), pacchetto npm `@ccusage/ccusage-win32-x64`, ponte `ryzhuk_os/ccusage_bridge.py` (S17) | 20.1.2 (pubblicata il 25/11/2026) | MIT (`LICENSE` del pacchetto e del repository) | https://registry.npmjs.org/@ccusage/ccusage-win32-x64/-/ccusage-win32-x64-20.1.2.tgz | pacchetto `.tgz`: `d7212ff0ceee8fd068cfff29e1fa27c10b93e4d025c300c046420c8dcd7ec7a7`; `bin/ccusage.exe` dentro il pacchetto: `b7e9f8deb48bc5a42b1f50dbec1ae48ca58cba02cde719dd32e6996dbcb1f7af` (verificato l'11/12/2026: il `.tgz` coincide con `dist.integrity` sha512 del registro npm). Il ponte lo chiama con `--offline` e `CCUSAGE_TELEMETRY_DISABLED=1`: altrimenti ccusage manda un ping al giorno |
| Codex CLI (OpenAI, https://github.com/openai/codex), pacchetto npm `@openai/codex`, driver `ryzhuk_os/external_agent_driver.py` (S16b, S17) | da verificare (quella installata sul PC del capo; l'11/12/2026 l'ultima su npm è 0.177.1) | Apache-2.0 (campo `license` del registro npm, letto l'11/12/2026) | https://www.npmjs.com/package/@openai/codex | da verificare |
| Gemini CLI (Google, https://github.com/google-gemini/gemini-cli), pacchetto npm `@google/gemini-cli`, driver (S16b, S17) | da verificare (l'11/12/2026 l'ultima su npm è 0.73.0) | Apache-2.0 (campo `license` del registro npm, letto l'11/12/2026) | https://www.npmjs.com/package/@google/gemini-cli | da verificare |
| Copilot CLI (GitHub, https://github.com/github/copilot-cli), pacchetto npm `@github/copilot`, driver (S16b, S17) | da verificare (l'11/12/2026 l'ultima su npm è 1.0.124) | proprietaria, «GitHub Copilot CLI License» (`LICENSE.md` del pacchetto 1.0.124, letto l'11/12/2026): concede di installare ed eseguire; vieta di modificarla e di ridistribuirla da sola. L'uso dalla plancia è ammesso | https://www.npmjs.com/package/@github/copilot | da verificare |

## Codice copiato e adattato / Adapted source code

File del repository che partono da codice di terzi; in cima portano `# Adattato da <progetto>/<percorso>`.

| File di Ryzhuk OS | Origine | Licenza | Commit |
|---|---|---|---|
| `ryzhuk_os/external_agent_stream.py` (S16b, lettura dello stream-json di `claude -p`) | claude-agent-sdk-python, `src/claude_agent_sdk/_internal/message_parser.py` | MIT | `57b4e4bec917aa2f040e0c4d904b121759abe55e` |
| `ryzhuk_os/external_agent_driver.py` (S16b, avvio e arresto della CLI) | claude-agent-sdk-python, `src/claude_agent_sdk/_internal/transport/subprocess_cli.py` | MIT | `57b4e4bec917aa2f040e0c4d904b121759abe55e` |

Dell'originale non si portano il controllo di versione della CLI e la chiusura con SIGTERM all'uscita; i tipi di
messaggio sconosciuti vengono segnalati, non saltati in silenzio.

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
