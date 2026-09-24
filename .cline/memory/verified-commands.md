# Verified Commands

Registrare solo comandi eseguiti con risultato osservato.

| Scopo | Comando | Ambiente | Ultimo risultato | Data |
|---|---|---|---|---|
| Quality gate completo | `python -m scripts.quality_gate` | `.venv` Python 3.14.7 | EXIT 0 (ruff/format/mypy/unittest verdi) | 2026-09-23 |
| Baseline test | `python -m unittest discover -s tests` | `.venv` Python 3.14.7 | 1048 test OK (skipped=8) | 2026-09-23 |
| Benchmark store | `python -m scripts.benchmark_baseline --iterations 25` | `.venv` Python 3.14.7 | 0 failure; storeOpenP95=16.4ms, msgP95=0.34ms | 2026-09-23 |
| Lint | `python -m ruff check agenthub scripts tests` | `.venv` | All checks passed | 2026-09-23 |
| Formattazione | `python -m ruff format --check agenthub scripts tests` | `.venv` | 149 files already formatted | 2026-09-23 |
| Typecheck | `python -m mypy agenthub scripts` | `.venv` | Success (102 source files) | 2026-09-23 |

## Note

- Non memorizzare token, chiavi, password o URL firmati.
- Aggiornare se il comando cambia o smette di funzionare.
- pytest NON è installato nel venv: il runner ufficiale è `unittest`.
- Aggiornamento 2026-09-23: `pytest 9.1.1` installato nel venv (era una dipendenza dev dichiarata in `pyproject.toml`); il runner canonico del gate resta comunque `unittest`.
