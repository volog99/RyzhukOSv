# RyzhukOS Incrementi 0–1 Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (- [ ]) syntax for tracking.

**Goal:** Rendere affidabile e riproducibile la base esistente di RyzhukOS e introdurre i contratti di dominio versionati che sosterranno workflow durevoli, uffici, Model Gateway, Governor e Control Center.

**Architecture:** L'Incremento 0 consolida il monolite Python senza riscriverlo: un quality gate multipiattaforma, lifecycle esplicito dello Store, CI riproducibile e baseline prestazionale. L'Incremento 1 aggiunge un package agenthub.contracts indipendente, un repository SQLite collegato allo Store esistente e un adapter che rappresenta le missioni attuali come WorkOrder senza cambiare le API pubbliche.

**Tech Stack:** Python 3.10+, dataclasses, enum, Decimal, SQLite, unittest, Ruff, mypy, GitHub Actions.

**Spec:** docs/superpowers/specs/2026-09-22-ryzhukos-premium-agent-platform-design.md

## Global Constraints

- Il primo ciclo implementa soltanto Incremento 0 e Incremento 1.
- Evoluzione modulare mediante adapter; nessuna riscrittura totale.
- Compatibilità con Python 3.10, CLI, server, desktop e API esistenti.
- Avvio valido senza chiavi API e provider abilitati solo dopo configurazione esplicita.
- Segreti assenti da repository, contratti, eventi, prompt, log ed export.
- Stato autorevole in SQLite e ledger, mai nella memoria del modello.
- Contratti immutabili, tipizzati, serializzabili in JSON e versionati con schema_version.
- Identificatori, timestamp, revisioni e correlation ID restano stabili nei round-trip.
- Modelli concreti sempre visibili; gli alias restano esclusivamente policy di routing.
- Nessun nuovo framework di workflow, broker, ORM, microservizio o dipendenza cloud.
- Ogni task usa TDD, termina con test completi del proprio ambito e produce un commit atomico.

## Review Focus

1. Database di versioni precedenti: l'apertura aggiunge le nuove tabelle senza perdere messaggi, agenti o impostazioni; coperto nella Task 9.
2. schema_version sconosciuta o payload malformato: la decodifica rifiuta il dato con ContractValidationError; coperto nelle Task 4 e 8.
3. Campi obbligatori vuoti, enum non ammessi e budget negativi: la costruzione fallisce nominando il campo; coperto nelle Task 4–7.
4. Scrittura concorrente con revision obsoleta: il repository solleva ContractConflict senza sovrascrivere; coperto nella Task 9.
5. Installazione senza credenziali o provider: import, test, quality gate e WorkOrder funzionano senza rete; coperto nelle Task 1, 8 e 10.

---

## File Structure

### Incremento 0

- Create: scripts/__init__.py — package degli strumenti di qualità.
- Create: scripts/quality_gate.py — ingresso locale/CI per lint, format, typecheck e test.
- Create: scripts/benchmark_baseline.py — misure Store e serializzazione in JSON.
- Create: tests/test_quality_gate.py — composizione e propagazione errori del gate.
- Create: tests/test_store_lifecycle.py — close, context manager e ResourceWarning.
- Create: tests/test_benchmark_baseline.py — schema e soglie della baseline.
- Create: .gitattributes — line ending coerenti.
- Create: CONTRIBUTING.md — setup, quality gate, TDD e commit.
- Create: .github/pull_request_template.md — prove, rischio, migrazione e rollback.
- Modify: agenthub/store.py — lifecycle della connessione SQLite.
- Modify: .github/workflows/tests.yml — quality gate su Python 3.10–3.13.
- Modify: pyproject.toml e README.md — configurazione e comandi verificati.

### Incremento 1

- Create: agenthub/contracts/__init__.py — API pubblica dei contratti.
- Create: agenthub/contracts/common.py — errori, versioni e validatori.
- Create: agenthub/contracts/work_order.py — WorkOrder, Budget ed enum.
- Create: agenthub/contracts/artifacts.py — Artifact ed Evidence.
- Create: agenthub/contracts/security.py — CapabilityLease e PolicyDecision.
- Create: agenthub/contracts/models.py — ModelDescriptor.
- Create: agenthub/contracts/events.py — EventEnvelope CloudEvents-compatible.
- Create: agenthub/contracts/codec.py — encode/decode con allowlist.
- Create: agenthub/contract_store.py — repository SQLite con optimistic concurrency.
- Create: agenthub/mission_contracts.py — adapter missione/WorkOrder.
- Create: tests/contracts/ e relativi test mirati.
- Modify: agenthub/store.py, agenthub/mission.py, agenthub/__init__.py, README.md e CHANGELOG.md.

---

### Task 1: Quality gate unico e riproducibile

**Files:**
- Create: scripts/__init__.py
- Create: scripts/quality_gate.py
- Create: tests/test_quality_gate.py
- Modify: pyproject.toml

**Interfaces:**
- Consumes: interprete Python e moduli dell'extra dev.
- Produces: build_checks(python: str) -> tuple[Check, ...], run_checks(checks, runner=subprocess.run) -> int e main(argv=None) -> int.

- [ ] **Step 1: Scrivere i test fallenti**

~~~python
import unittest
from unittest import mock

from scripts.quality_gate import Check, build_checks, run_checks


class TestQualityGate(unittest.TestCase):
    def test_build_checks_contains_every_required_gate_in_order(self):
        checks = build_checks("python")
        self.assertEqual([c.name for c in checks],
                         ["ruff", "format", "mypy", "unittest"])
        self.assertIn("error::ResourceWarning", checks[-1].argv)

    def test_first_failure_is_returned(self):
        runner = mock.Mock(side_effect=[
            mock.Mock(returncode=0),
            mock.Mock(returncode=7),
        ])
        checks = (
            Check("one", ("python", "-c", "pass")),
            Check("two", ("python", "-c", "raise SystemExit(7)")),
        )
        self.assertEqual(run_checks(checks, runner=runner), 7)
        self.assertEqual(runner.call_count, 2)

    def test_empty_gate_is_successful(self):
        self.assertEqual(run_checks((), runner=mock.Mock()), 0)
~~~

- [ ] **Step 2: Eseguire il test e verificare il fallimento**

~~~bash
python -m unittest tests.test_quality_gate -v
~~~

Expected: FAIL con ModuleNotFoundError per scripts.quality_gate.

- [ ] **Step 3: Implementare il gate**

~~~python
from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from typing import Callable, Sequence


@dataclass(frozen=True)
class Check:
    name: str
    argv: tuple[str, ...]


def build_checks(python: str = sys.executable) -> tuple[Check, ...]:
    return (
        Check("ruff", (python, "-m", "ruff", "check", "agenthub", "scripts", "tests")),
        Check("format", (python, "-m", "ruff", "format", "--check",
                         "agenthub", "scripts", "tests")),
        Check("mypy", (python, "-m", "mypy", "agenthub", "scripts")),
        Check("unittest", (python, "-W", "error::ResourceWarning", "-m",
                           "unittest", "discover", "-s", "tests", "-v")),
    )


def run_checks(checks: Sequence[Check],
               runner: Callable = subprocess.run) -> int:
    for check in checks:
        print(f"[quality] {check.name}: {' '.join(check.argv)}", flush=True)
        result = runner(check.argv, check=False)
        if result.returncode:
            return int(result.returncode)
    return 0


def main(argv: list[str] | None = None) -> int:
    return run_checks(build_checks())


if __name__ == "__main__":
    raise SystemExit(main())
~~~

Create scripts/__init__.py:

~~~python
"""Repository-local development commands."""
~~~

- [ ] **Step 4: Configurare pyproject.toml**

Mantenere una sola tabella tool.mypy e portarla a:

~~~toml
[tool.ruff]
target-version = "py310"
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "SIM"]

[tool.mypy]
python_version = "3.10"
ignore_missing_imports = true
check_untyped_defs = true
warn_unused_ignores = true
exclude = ["agenthub/web", "brand"]
~~~

Portare l'extra dev a:

~~~toml
dev = [
    "pytest",
    "ruff",
    "mypy",
    "coverage",
    "tomli>=2; python_version < '3.11'",
]
~~~

- [ ] **Step 5: Verificare test e lint**

~~~bash
python -m unittest tests.test_quality_gate -v
python -m ruff check scripts tests/test_quality_gate.py
python -m ruff format --check scripts tests/test_quality_gate.py
~~~

Expected: 3 tests OK e due exit 0.

- [ ] **Step 6: Commit**

~~~bash
git add pyproject.toml scripts/__init__.py scripts/quality_gate.py tests/test_quality_gate.py
git commit -m "build: add reproducible quality gate"
~~~

---

### Task 2: Lifecycle esplicito dello Store

**Files:**
- Modify: agenthub/store.py
- Create: tests/test_store_lifecycle.py

**Interfaces:**
- Consumes: Store(path: Path).
- Produces: Store.close() idempotente, Store.closed: bool e context manager.

- [ ] **Step 1: Scrivere i test fallenti**

~~~python
import gc
import sqlite3
import tempfile
import unittest
import warnings
from pathlib import Path

from agenthub.store import Store


class TestStoreLifecycle(unittest.TestCase):
    def path(self) -> Path:
        return Path(tempfile.mkdtemp()) / "hub.sqlite3"

    def test_context_manager_closes_the_connection(self):
        with Store(self.path()) as store:
            self.assertFalse(store.closed)
            store.all_settings()
        self.assertTrue(store.closed)
        with self.assertRaises(sqlite3.ProgrammingError):
            store._db.execute("SELECT 1")

    def test_close_is_idempotent(self):
        store = Store(self.path())
        store.close()
        store.close()
        self.assertTrue(store.closed)

    def test_garbage_collection_does_not_emit_resource_warning(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ResourceWarning)
            store = Store(self.path())
            store.all_settings()
            del store
            gc.collect()
        leaked = [w for w in caught if issubclass(w.category, ResourceWarning)]
        self.assertEqual(leaked, [])
~~~

- [ ] **Step 2: Verificare il fallimento**

~~~bash
python -W error::ResourceWarning -m unittest tests.test_store_lifecycle -v
~~~

Expected: FAIL perché Store non espone closed e context manager.

- [ ] **Step 3: Implementare il lifecycle**

Impostare self._closed = False prima di sqlite3.connect, poi aggiungere:

~~~python
    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._db.close()
            self._closed = True

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass
~~~

- [ ] **Step 4: Eseguire lifecycle e suite warning-strict**

~~~bash
python -W error::ResourceWarning -m unittest tests.test_store_lifecycle -v
python -W error::ResourceWarning -m unittest discover -s tests -v
~~~

Expected: OK e nessun ResourceWarning. Qualunque handle concreto emerso va chiuso nel suo proprietario; è vietato filtrare il warning.

- [ ] **Step 5: Commit**

~~~bash
git add agenthub/store.py tests/test_store_lifecycle.py
git commit -m "fix: close Store resources deterministically"
~~~

---

### Task 3: CI, regole repository e baseline prestazionale

**Files:**
- Create: .gitattributes
- Create: CONTRIBUTING.md
- Create: .github/pull_request_template.md
- Create: scripts/benchmark_baseline.py
- Create: tests/test_benchmark_baseline.py
- Create: tests/test_repository_metadata.py
- Modify: .github/workflows/tests.yml
- Modify: README.md

**Interfaces:**
- Consumes: scripts.quality_gate e Store.
- Produces: measure(iterations: int, root: Path) -> dict e assert_thresholds(report: dict) -> None.

- [ ] **Step 1: Scrivere i test fallenti**

~~~python
import tempfile
import unittest
from pathlib import Path

from scripts.benchmark_baseline import assert_thresholds, measure


class TestBenchmarkBaseline(unittest.TestCase):
    def test_report_has_stable_schema(self):
        report = measure(5, Path(tempfile.mkdtemp()))
        self.assertEqual(report["schemaVersion"], "1.0")
        self.assertEqual(report["iterations"], 5)
        self.assertGreaterEqual(report["storeOpenP95Ms"], 0)
        self.assertGreaterEqual(report["messageRoundTripP95Ms"], 0)
        self.assertEqual(report["failures"], 0)

    def test_impossible_latency_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "storeOpenP95Ms"):
            assert_thresholds({
                "storeOpenP95Ms": 10_001,
                "messageRoundTripP95Ms": 1,
                "failures": 0,
            })
~~~

- [ ] **Step 2: Verificare il fallimento**

~~~bash
python -m unittest tests.test_benchmark_baseline -v
~~~

Expected: FAIL con ModuleNotFoundError.

- [ ] **Step 3: Implementare il benchmark**

~~~python
from __future__ import annotations

import argparse
import json
import platform
import tempfile
import time
from pathlib import Path

from agenthub.store import Store

LIMITS_MS = {"storeOpenP95Ms": 2_000.0, "messageRoundTripP95Ms": 500.0}


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(len(ordered) * 0.95) - 1))
    return round(ordered[index], 3)


def measure(iterations: int, root: Path) -> dict:
    opens, turns = [], []
    failures = 0
    for index in range(iterations):
        started = time.perf_counter()
        try:
            with Store(root / f"bench-{index}.sqlite3") as store:
                opens.append((time.perf_counter() - started) * 1_000)
                turn = time.perf_counter()
                store.add_message("agent:bench", "user", "Benchmark", "ping")
                if store.messages("agent:bench")[-1]["text"] != "ping":
                    failures += 1
                turns.append((time.perf_counter() - turn) * 1_000)
        except Exception:
            failures += 1
    return {
        "schemaVersion": "1.0",
        "python": platform.python_version(),
        "platform": platform.platform(),
        "iterations": iterations,
        "storeOpenP95Ms": _p95(opens),
        "messageRoundTripP95Ms": _p95(turns),
        "failures": failures,
    }


def assert_thresholds(report: dict) -> None:
    if report.get("failures"):
        raise RuntimeError(f"benchmark failures: {report['failures']}")
    for name, limit in LIMITS_MS.items():
        value = float(report[name])
        if value > limit:
            raise RuntimeError(f"{name}={value} exceeds {limit}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--iterations", type=int, default=25)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = measure(max(5, args.iterations),
                     Path(tempfile.mkdtemp(prefix="ryzhukos-benchmark-")))
    assert_thresholds(report)
    rendered = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
~~~

- [ ] **Step 4: Aggiungere .gitattributes**

~~~gitattributes
* text=auto
*.py text eol=lf
*.md text eol=lf
*.toml text eol=lf
*.yml text eol=lf
*.yaml text eol=lf
*.json text eol=lf
*.cmd text eol=crlf
*.bat text eol=crlf
*.png binary
*.jpg binary
*.ico binary
*.mp4 binary
~~~

- [ ] **Step 5: Sostituire il workflow CI**

~~~yaml
name: quality

on:
  push:
  pull_request:

permissions:
  contents: read

jobs:
  quality:
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        python-version: ["3.10", "3.11", "3.12", "3.13"]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}
          cache: pip
      - run: python -m pip install --upgrade pip
      - run: python -m pip install -e ".[dev]"
      - run: python -m scripts.quality_gate
      - run: python -m scripts.benchmark_baseline --iterations 10
~~~

- [ ] **Step 6: Documentare contribuzione e PR**

CONTRIBUTING.md impone branch dedicato, test rosso prima del codice, quality gate, benchmark, commit atomico, PR con rischio/migrazione/rollback e divieto di segreti o file data/. Il template PR contiene le relative checkbox.

README.md aggiunge:

~~~markdown
## Sviluppo e verifica

python -m pip install -e ".[dev]"
python -m scripts.quality_gate
python -m scripts.benchmark_baseline --output data/quality/baseline.json

Il quality gate non usa chiavi API né rete.
~~~

- [ ] **Step 7: Bloccare regressioni di licenza e metadati**

~~~python
# tests/test_repository_metadata.py
import unittest
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib


ROOT = Path(__file__).resolve().parents[1]


class TestRepositoryMetadata(unittest.TestCase):
    def test_license_files_and_private_classifier_are_declared(self):
        project = tomllib.loads(
            (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        )["project"]
        self.assertEqual(project["license"], "LicenseRef-AgentHub-Proprietary")
        self.assertEqual(
            project["license-files"],
            ["LICENSE", "THIRD_PARTY_NOTICES.md"],
        )
        self.assertIn("Private :: Do Not Upload", project["classifiers"])
        for name in project["license-files"]:
            self.assertGreater((ROOT / name).stat().st_size, 100)

    def test_creator_and_python_floor_are_stable(self):
        project = tomllib.loads(
            (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        )["project"]
        self.assertEqual(project["authors"], [{"name": "Volodymyr Ryzhuk"}])
        self.assertEqual(project["requires-python"], ">=3.10")
~~~

Questo test rende verificabile il requisito “licenza completata” senza cambiare i termini della licenza esistente.

- [ ] **Step 8: Eseguire gate e benchmark**

~~~bash
python -m unittest tests.test_benchmark_baseline -v
python -m unittest tests.test_repository_metadata -v
python -m scripts.quality_gate
python -m scripts.benchmark_baseline --iterations 25
~~~

Expected: exit 0 e failures uguale a 0.

- [ ] **Step 9: Commit**

~~~bash
git add .gitattributes .github/workflows/tests.yml .github/pull_request_template.md CONTRIBUTING.md README.md scripts/benchmark_baseline.py tests/test_benchmark_baseline.py tests/test_repository_metadata.py
git commit -m "ci: establish baseline quality and performance gates"
~~~

---

### Task 4: Fondamenta dei contratti e codec

**Files:**
- Create: agenthub/contracts/__init__.py
- Create: agenthub/contracts/common.py
- Create: agenthub/contracts/codec.py
- Create: tests/contracts/__init__.py
- Create: tests/contracts/test_common.py

**Interfaces:**
- Produces: ContractValidationError, UnknownContractType, UnsupportedSchemaVersion, ContractConflict, canonical_json, require_text, encode_contract e decode_contract.

- [ ] **Step 1: Scrivere i test fallenti**

~~~python
import unittest
from dataclasses import dataclass

from agenthub.contracts.common import ContractValidationError, canonical_json, require_text
from agenthub.contracts.codec import (
    UnknownContractType,
    UnsupportedSchemaVersion,
    decode_contract,
    encode_contract,
    register_contract,
)


class TestCommonContracts(unittest.TestCase):
    def test_canonical_json_is_stable(self):
        self.assertEqual(canonical_json({"b": 2, "a": [3, 1]}),
                         canonical_json({"a": [3, 1], "b": 2}))

    def test_required_text_names_the_field(self):
        with self.assertRaisesRegex(ContractValidationError, "objective"):
            require_text("objective", " ")

    def test_unknown_contract_type_is_rejected(self):
        with self.assertRaises(UnknownContractType):
            decode_contract({"contractType": "unknown",
                             "schemaVersion": "1.0", "data": {}})

    def test_unknown_version_is_rejected(self):
        @dataclass(frozen=True)
        class Sample:
            schema_version: str = "1.0"
            def to_dict(self):
                return {"schemaVersion": self.schema_version}
            @classmethod
            def from_dict(cls, data):
                return cls(schema_version=data["schemaVersion"])
        register_contract("sample-test", "1.0", Sample)
        encoded = encode_contract(Sample())
        encoded["schemaVersion"] = "9.0"
        with self.assertRaises(UnsupportedSchemaVersion):
            decode_contract(encoded)
~~~

- [ ] **Step 2: Verificare il fallimento**

~~~bash
python -m unittest tests.contracts.test_common -v
~~~

Expected: FAIL perché agenthub.contracts non esiste.

- [ ] **Step 3: Implementare common.py**

~~~python
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any


class ContractError(ValueError):
    pass


class ContractValidationError(ContractError):
    pass


class ContractConflict(ContractError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def require_text(name: str, value: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        raise ContractValidationError(f"{name} must not be empty")
    return cleaned


def json_value(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (tuple, list)):
        return [json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): json_value(item) for key, item in value.items()}
    return value


def canonical_json(value: Any) -> str:
    return json.dumps(json_value(value), ensure_ascii=False,
                      separators=(",", ":"), sort_keys=True)
~~~

- [ ] **Step 4: Implementare codec.py**

~~~python
from __future__ import annotations

from typing import Any

from .common import ContractError


class UnknownContractType(ContractError):
    pass


class UnsupportedSchemaVersion(ContractError):
    pass


_REGISTRY: dict[tuple[str, str], type] = {}


def register_contract(contract_type: str, version: str, cls: type) -> None:
    _REGISTRY[(contract_type, version)] = cls


def encode_contract(contract: Any) -> dict:
    version = getattr(contract, "schema_version", "")
    contract_type = getattr(contract, "CONTRACT_TYPE", "")
    if not contract_type:
        contract_type = next(
            (name for (name, item_version), cls in _REGISTRY.items()
             if cls is type(contract) and item_version == version), "")
    if (contract_type, version) not in _REGISTRY:
        raise UnknownContractType(contract_type or type(contract).__name__)
    return {"contractType": contract_type, "schemaVersion": version,
            "data": contract.to_dict()}


def decode_contract(payload: dict):
    contract_type = str(payload.get("contractType") or "")
    version = str(payload.get("schemaVersion") or "")
    if not any(name == contract_type for name, _ in _REGISTRY):
        raise UnknownContractType(contract_type)
    cls = _REGISTRY.get((contract_type, version))
    if cls is None:
        raise UnsupportedSchemaVersion(f"{contract_type}@{version}")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise ContractError("data must be an object")
    return cls.from_dict(data)
~~~

- [ ] **Step 5: Esportare API e verificare**

agenthub/contracts/__init__.py esporta errori e funzioni del codec. tests/contracts/__init__.py contiene una docstring.

~~~bash
python -m unittest tests.contracts.test_common -v
python -m mypy agenthub/contracts
~~~

Expected: 4 tests OK e mypy exit 0.

- [ ] **Step 6: Commit**

~~~bash
git add agenthub/contracts tests/contracts
git commit -m "feat: add versioned contract codec"
~~~

---

### Task 5: WorkOrder e Budget

**Files:**
- Create: agenthub/contracts/work_order.py
- Create: tests/contracts/test_work_order.py
- Modify: agenthub/contracts/__init__.py

**Interfaces:**
- Produces: Office, WorkOrderStatus, RiskLevel, DataClassification, Budget e WorkOrder.

- [ ] **Step 1: Scrivere i test fallenti**

~~~python
import unittest
from decimal import Decimal

from agenthub.contracts import decode_contract, encode_contract
from agenthub.contracts.common import ContractValidationError
from agenthub.contracts.work_order import (
    Budget, DataClassification, Office, RiskLevel, WorkOrder, WorkOrderStatus,
)


def order() -> WorkOrder:
    return WorkOrder(
        id="wo-001", project_id="project-001",
        requesting_office=Office.DIRECTION, owning_office=Office.WEB,
        responsible_role="Backend & Systems Engineer",
        objective="Definire il contratto",
        inputs={"source": "mission"}, constraints=("offline",),
        assumptions=("SQLite disponibile",),
        acceptance_criteria=("round-trip senza perdita",),
        required_evidence=("contract-test",), risk_level=RiskLevel.LOW,
        data_classification=DataClassification.INTERNAL,
        allowed_capabilities=("read_repository",),
        forbidden_capabilities=("production_deploy",),
        budget=Budget(max_usd=Decimal("1.50"), max_tokens=20_000),
    )


class TestWorkOrder(unittest.TestCase):
    def test_round_trip_preserves_every_field(self):
        original = order()
        restored = decode_contract(encode_contract(original))
        self.assertEqual(restored, original)
        self.assertEqual(restored.status, WorkOrderStatus.DRAFT)

    def test_empty_objective_is_rejected(self):
        values = order().to_dict()
        values["objective"] = " "
        with self.assertRaisesRegex(ContractValidationError, "objective"):
            WorkOrder.from_dict(values)

    def test_negative_budget_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "max_usd"):
            Budget(max_usd=Decimal("-0.01"))
~~~

- [ ] **Step 2: Verificare il fallimento**

~~~bash
python -m unittest tests.contracts.test_work_order -v
~~~

Expected: FAIL perché work_order non esiste.

- [ ] **Step 3: Implementare enum e Budget**

~~~python
class Office(str, Enum):
    DIRECTION = "direction"
    WEB = "web"
    DESIGN = "design"
    STRATEGY = "strategy"
    CONTENT = "content"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class DataClassification(str, Enum):
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"


@dataclass(frozen=True)
class Budget:
    max_usd: Decimal = Decimal("0")
    max_tokens: int = 0
    max_tool_calls: int = 0

    def __post_init__(self):
        if self.max_usd < 0:
            raise ContractValidationError("max_usd must be non-negative")
        if self.max_tokens < 0:
            raise ContractValidationError("max_tokens must be non-negative")
        if self.max_tool_calls < 0:
            raise ContractValidationError("max_tool_calls must be non-negative")
~~~

WorkOrderStatus contiene tutti gli stati normativi e alternativi della sezione 8 della specifica.

- [ ] **Step 4: Implementare WorkOrder immutabile**

~~~python
@dataclass(frozen=True)
class WorkOrder:
    id: str
    project_id: str
    requesting_office: Office
    owning_office: Office
    responsible_role: str
    objective: str
    acceptance_criteria: tuple[str, ...]
    required_evidence: tuple[str, ...]
    risk_level: RiskLevel
    data_classification: DataClassification
    inputs: dict = field(default_factory=dict)
    constraints: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    allowed_capabilities: tuple[str, ...] = ()
    forbidden_capabilities: tuple[str, ...] = ()
    budget: Budget = field(default_factory=Budget)
    deadline: str = ""
    dependencies: tuple[str, ...] = ()
    parent_id: str = ""
    status: WorkOrderStatus = WorkOrderStatus.DRAFT
    attempt: int = 0
    correlation_id: str = ""
    artifacts: tuple[str, ...] = ()
    reviews: tuple[str, ...] = ()
    approvals: tuple[str, ...] = ()
    revision: int = 0
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"
~~~

Dichiarare CONTRACT_TYPE = "work-order" come ClassVar. __post_init__ valida id, project_id, responsible_role, objective, acceptance_criteria, required_evidence, attempt e revision. to_dict usa camelCase; from_dict ricostruisce enum, tuple, Decimal e Budget. Non implementare la macchina a stati dell'Incremento 2.

- [ ] **Step 5: Registrare, esportare e verificare**

~~~python
register_contract(WorkOrder.CONTRACT_TYPE, "1.0", WorkOrder)
~~~

~~~bash
python -m unittest tests.contracts.test_work_order -v
python -m mypy agenthub/contracts
~~~

Expected: 3 tests OK e mypy exit 0.

- [ ] **Step 6: Commit**

~~~bash
git add agenthub/contracts/work_order.py agenthub/contracts/__init__.py tests/contracts/test_work_order.py
git commit -m "feat: add versioned WorkOrder contract"
~~~

---

### Task 6: Artifact ed Evidence

**Files:**
- Create: agenthub/contracts/artifacts.py
- Create: tests/contracts/test_artifacts.py
- Modify: agenthub/contracts/__init__.py

**Interfaces:**
- Consumes: common, codec e identificatori WorkOrder.
- Produces: EvidenceKind, ApprovalState, Artifact ed Evidence.

- [ ] **Step 1: Scrivere i test fallenti**

~~~python
import unittest

from agenthub.contracts import decode_contract, encode_contract
from agenthub.contracts.artifacts import (
    ApprovalState, Artifact, Evidence, EvidenceKind,
)
from agenthub.contracts.common import ContractValidationError

HASH = "a" * 64


class TestArtifacts(unittest.TestCase):
    def test_artifact_round_trip_keeps_model_and_provenance(self):
        artifact = Artifact(
            id="artifact-1", project_id="project-1", work_order_id="wo-1",
            kind="source-code", uri="repo://branch/path.py", sha256=HASH,
            version="1", author_role="Backend Engineer",
            model_provider="openai", model_name="GPT", model_id="gpt-id",
            prompt_version="web-backend@1", provenance=("work-order:wo-1",),
            approval_state=ApprovalState.DRAFT,
        )
        self.assertEqual(decode_contract(encode_contract(artifact)), artifact)

    def test_invalid_hash_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "sha256"):
            Evidence(
                id="e-1", work_order_id="wo-1", kind=EvidenceKind.TEST_RESULT,
                uri="memory://result", sha256="not-a-hash",
                produced_by="pytest", summary="passed",
            )
~~~

- [ ] **Step 2: Verificare il fallimento**

~~~bash
python -m unittest tests.contracts.test_artifacts -v
~~~

Expected: FAIL perché artifacts non esiste.

- [ ] **Step 3: Implementare i tipi**

EvidenceKind include test_result, static_analysis, screenshot, visual_diff, performance_trace, accessibility_report, source_citation, security_finding, review_decision e deployment_verification. ApprovalState include draft, reviewed, approved, rejected e superseded.

~~~python
@dataclass(frozen=True)
class Artifact:
    id: str
    project_id: str
    work_order_id: str
    kind: str
    uri: str
    sha256: str
    version: str
    author_role: str
    model_provider: str = ""
    model_name: str = ""
    model_id: str = ""
    model_snapshot: str = ""
    prompt_version: str = ""
    inputs: tuple[str, ...] = ()
    tool_calls: tuple[str, ...] = ()
    environment: dict = field(default_factory=dict)
    tests: tuple[str, ...] = ()
    license: str = ""
    provenance: tuple[str, ...] = ()
    approval_state: ApprovalState = ApprovalState.DRAFT
    revision: int = 0
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"


@dataclass(frozen=True)
class Evidence:
    id: str
    work_order_id: str
    kind: EvidenceKind
    uri: str
    sha256: str
    produced_by: str
    summary: str
    artifact_id: str = ""
    data: dict = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"
~~~

Entrambe definiscono CONTRACT_TYPE, validano gli ID, richiedono hash SHA-256 esadecimale di 64 caratteri e implementano to_dict/from_dict. Registrare artifact e evidence nel codec.

- [ ] **Step 4: Esportare e verificare**

~~~bash
python -m unittest tests.contracts.test_artifacts -v
python -m mypy agenthub/contracts
~~~

Expected: 2 tests OK e mypy exit 0.

- [ ] **Step 5: Commit**

~~~bash
git add agenthub/contracts/artifacts.py agenthub/contracts/__init__.py tests/contracts/test_artifacts.py
git commit -m "feat: add artifact and evidence contracts"
~~~

---

### Task 7: CapabilityLease e PolicyDecision

**Files:**
- Create: agenthub/contracts/security.py
- Create: tests/contracts/test_security.py
- Modify: agenthub/contracts/__init__.py

**Interfaces:**
- Produces: PolicyOutcome, CapabilityLease.allows(at: str, uses: int) -> bool e PolicyDecision.

- [ ] **Step 1: Scrivere i test fallenti**

~~~python
import unittest

from agenthub.contracts import decode_contract, encode_contract
from agenthub.contracts.security import (
    CapabilityLease, PolicyDecision, PolicyOutcome,
)


class TestSecurityContracts(unittest.TestCase):
    def test_expired_or_exhausted_lease_is_denied(self):
        lease = CapabilityLease(
            id="lease-1", subject="agent-1", project_id="project-1",
            work_order_id="wo-1", action="read", resource="repo:path",
            environment="sandbox", use_limit=2,
            issued_at="2026-09-22T10:00:00Z",
            expires_at="2026-09-22T11:00:00Z",
        )
        self.assertTrue(lease.allows("2026-09-22T10:30:00Z", uses=1))
        self.assertFalse(lease.allows("2026-09-22T10:30:00Z", uses=2))
        self.assertFalse(lease.allows("2026-09-22T11:00:01Z", uses=0))

    def test_policy_decision_round_trip_has_reason_and_obligations(self):
        decision = PolicyDecision(
            id="decision-1", subject="agent-1", action="write",
            resource="repo:path", context={"risk": "high"},
            policy_version="policy@1", outcome=PolicyOutcome.DENY,
            reason="missing independent review",
            obligations=("request-human-approval",), correlation_id="corr-1",
        )
        restored = decode_contract(encode_contract(decision))
        self.assertEqual(restored, decision)
        self.assertNotIn("secret", restored.to_dict())
~~~

- [ ] **Step 2: Verificare il fallimento**

~~~bash
python -m unittest tests.contracts.test_security -v
~~~

Expected: FAIL perché security non esiste.

- [ ] **Step 3: Implementare i contratti di sicurezza**

~~~python
class PolicyOutcome(str, Enum):
    ALLOW = "allow"
    DENY = "deny"


@dataclass(frozen=True)
class CapabilityLease:
    id: str
    subject: str
    project_id: str
    work_order_id: str
    action: str
    resource: str
    environment: str
    use_limit: int
    issued_at: str
    expires_at: str
    schema_version: str = "1.0"

    def allows(self, at: str, uses: int) -> bool:
        return 0 <= uses < self.use_limit and self.issued_at <= at < self.expires_at


@dataclass(frozen=True)
class PolicyDecision:
    id: str
    subject: str
    action: str
    resource: str
    context: dict
    policy_version: str
    outcome: PolicyOutcome
    reason: str
    obligations: tuple[str, ...]
    correlation_id: str
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"
~~~

Definire CONTRACT_TYPE, validare tutti i campi testuali, use_limit maggiore di zero e intervallo issued_at < expires_at. I contratti non hanno campi per segreti o token. Implementare to_dict/from_dict e registrazione.

- [ ] **Step 4: Verificare**

~~~bash
python -m unittest tests.contracts.test_security -v
python -m mypy agenthub/contracts
~~~

Expected: 2 tests OK e mypy exit 0.

- [ ] **Step 5: Commit**

~~~bash
git add agenthub/contracts/security.py agenthub/contracts/__init__.py tests/contracts/test_security.py
git commit -m "feat: add capability and policy contracts"
~~~

---

### Task 8: ModelDescriptor ed EventEnvelope

**Files:**
- Create: agenthub/contracts/models.py
- Create: agenthub/contracts/events.py
- Create: tests/contracts/test_models_events.py
- Modify: agenthub/contracts/__init__.py

**Interfaces:**
- Produces: ModelLifecycle, ModelDescriptor, EventEnvelope.new(...) e round-trip codec.

- [ ] **Step 1: Scrivere i test fallenti**

~~~python
import unittest

from agenthub.contracts import decode_contract, encode_contract
from agenthub.contracts.common import ContractValidationError
from agenthub.contracts.events import EventEnvelope
from agenthub.contracts.models import ModelDescriptor, ModelLifecycle


class TestModelsAndEvents(unittest.TestCase):
    def test_model_identity_and_snapshot_survive_round_trip(self):
        model = ModelDescriptor(
            id="openrouter:author/model", provider="openrouter",
            commercial_name="Author Model", model_id="author/model:free",
            snapshot="2026-09-22", modalities=("text",),
            capabilities=("structured-output",), context_window=128_000,
            pricing={"inputUsdPerMillion": "0", "outputUsdPerMillion": "0"},
            observed_at="2026-09-22T10:00:00Z", source="openrouter-models-api",
            lifecycle=ModelLifecycle.STABLE,
        )
        self.assertEqual(decode_contract(encode_contract(model)), model)

    def test_event_is_cloudevents_compatible(self):
        event = EventEnvelope.new(
            event_type="ryzhukos.work_order.created.v1",
            source="ryzhukos://agenthub",
            subject="work-order/wo-1",
            data={"workOrderId": "wo-1"},
            correlation_id="corr-1",
        )
        payload = event.to_dict()
        self.assertEqual(payload["specversion"], "1.0")
        self.assertEqual(decode_contract(encode_contract(event)), event)

    def test_event_without_type_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "event_type"):
            EventEnvelope.new("", "ryzhukos://agenthub", "subject", {}, "corr")
~~~

- [ ] **Step 2: Verificare il fallimento**

~~~bash
python -m unittest tests.contracts.test_models_events -v
~~~

Expected: FAIL perché models ed events non esistono.

- [ ] **Step 3: Implementare ModelDescriptor**

~~~python
class ModelLifecycle(str, Enum):
    STABLE = "stable"
    PREVIEW = "preview"
    DEPRECATED = "deprecated"
    UNKNOWN = "unknown"
    QUARANTINED = "quarantined"


@dataclass(frozen=True)
class ModelDescriptor:
    id: str
    provider: str
    commercial_name: str
    model_id: str
    snapshot: str
    modalities: tuple[str, ...]
    capabilities: tuple[str, ...]
    context_window: int
    pricing: dict
    observed_at: str
    source: str
    lifecycle: ModelLifecycle
    region: str = ""
    data_policy: dict = field(default_factory=dict)
    schema_version: str = "1.0"
~~~

Validare identità, provider, model_id, context_window non negativo, observed_at e source. Registrare model-descriptor.

- [ ] **Step 4: Implementare EventEnvelope**

~~~python
@dataclass(frozen=True)
class EventEnvelope:
    id: str
    event_type: str
    source: str
    subject: str
    time: str
    data: dict
    correlation_id: str
    causation_id: str = ""
    dataschema: str = ""
    specversion: str = "1.0"
    schema_version: str = "1.0"

    @classmethod
    def new(cls, event_type: str, source: str, subject: str,
            data: dict, correlation_id: str, causation_id: str = ""):
        return cls(
            id=uuid.uuid4().hex,
            event_type=require_text("event_type", event_type),
            source=require_text("source", source),
            subject=require_text("subject", subject),
            time=utc_now(),
            data=dict(data),
            correlation_id=require_text("correlation_id", correlation_id),
            causation_id=causation_id,
        )
~~~

to_dict usa i nomi CloudEvents specversion, type, source, subject, id, time, dataschema e data, più correlationId, causationId e schemaVersion. Registrare domain-event.

- [ ] **Step 5: Verificare senza provider o rete**

~~~bash
env -u OPENAI_API_KEY -u ANTHROPIC_API_KEY -u OPENROUTER_API_KEY python -m unittest tests.contracts.test_models_events -v
python -m mypy agenthub/contracts
~~~

Su Windows eseguire lo stesso test da una shell senza tali variabili. Expected: 3 tests OK e nessuna chiamata di rete.

- [ ] **Step 6: Commit**

~~~bash
git add agenthub/contracts/models.py agenthub/contracts/events.py agenthub/contracts/__init__.py tests/contracts/test_models_events.py
git commit -m "feat: add model and event contracts"
~~~

---

### Task 9: ContractRepository SQLite e migrazione non distruttiva

**Files:**
- Create: agenthub/contract_store.py
- Create: tests/contracts/test_contract_store.py
- Modify: agenthub/store.py

**Interfaces:**
- Consumes: encode_contract, decode_contract, EventEnvelope e connessione/lock dello Store.
- Produces: ContractRepository.save(contract, expected_revision=None) -> int, get(contract_type, contract_id), list(contract_type, project_id="", status=""), append_event(event) e events(correlation_id="").

- [ ] **Step 1: Scrivere i test fallenti**

~~~python
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from agenthub.contracts.common import ContractConflict
from agenthub.contracts.work_order import (
    DataClassification, Office, RiskLevel, WorkOrder,
)
from agenthub.store import Store


def new_order() -> WorkOrder:
    return WorkOrder(
        id="wo-store-1", project_id="project-1",
        requesting_office=Office.DIRECTION, owning_office=Office.WEB,
        responsible_role="Engineer", objective="Persist contract",
        acceptance_criteria=("loads",), required_evidence=("test",),
        risk_level=RiskLevel.LOW,
        data_classification=DataClassification.INTERNAL,
    )


class TestContractStore(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "hub.sqlite3"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)

    def test_save_get_and_list_round_trip(self):
        revision = self.store.contracts.save(new_order())
        self.assertEqual(revision, 1)
        restored = self.store.contracts.get("work-order", "wo-store-1")
        self.assertEqual(restored.revision, 1)
        self.assertEqual(
            [item.id for item in self.store.contracts.list(
                "work-order", project_id="project-1")],
            ["wo-store-1"],
        )

    def test_stale_revision_cannot_overwrite(self):
        self.store.contracts.save(new_order())
        current = self.store.contracts.get("work-order", "wo-store-1")
        changed = replace(current, objective="new objective")
        self.assertEqual(self.store.contracts.save(changed, expected_revision=1), 2)
        with self.assertRaises(ContractConflict):
            self.store.contracts.save(changed, expected_revision=1)

    def test_old_database_is_extended_without_losing_messages(self):
        self.store.add_message("agent:1", "user", "Io", "resta")
        self.store.close()
        old = sqlite3.connect(self.path)
        old.execute("DROP TABLE contract_records")
        old.execute("DROP TABLE domain_events")
        old.commit()
        old.close()
        reopened = Store(self.path)
        self.addCleanup(reopened.close)
        reopened.contracts.save(new_order())
        self.assertEqual(reopened.messages("agent:1")[0]["text"], "resta")
~~~

- [ ] **Step 2: Verificare il fallimento**

~~~bash
python -m unittest tests.contracts.test_contract_store -v
~~~

Expected: FAIL perché Store non espone contracts.

- [ ] **Step 3: Implementare schema e repository**

ContractRepository.__init__ crea in transazione:

~~~sql
CREATE TABLE IF NOT EXISTS contract_records (
    contract_type TEXT NOT NULL,
    contract_id TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    project_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (contract_type, contract_id)
);
CREATE INDEX IF NOT EXISTS idx_contract_project
    ON contract_records (contract_type, project_id, status);
CREATE TABLE IF NOT EXISTS domain_events (
    id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    subject TEXT NOT NULL,
    correlation_id TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_correlation
    ON domain_events (correlation_id, occurred_at);
~~~

save opera sotto il lock condiviso. Per un nuovo record assegna revision 1. Per un record esistente confronta expected_revision con la revision corrente, assegna current + 1 e aggiorna payload/revision atomici. Usa dataclasses.replace(contract, revision=next_revision, updated_at=utc_now()) quando i campi esistono. Un conflitto solleva ContractConflict prima dell'UPDATE.

- [ ] **Step 4: Collegare il repository allo Store**

Importare ContractRepository e, dopo memory/knowledge/ledger in Store.__init__, aggiungere:

~~~python
self.contracts = ContractRepository(self._db, self._lock)
~~~

Il repository usa la stessa connessione, lo stesso lock e la stessa transazione SQLite; non apre un secondo database.

- [ ] **Step 5: Verificare migrazione e concorrenza**

~~~bash
python -m unittest tests.contracts.test_contract_store -v
python -W error::ResourceWarning -m unittest discover -s tests -v
~~~

Expected: 3 test repository OK e intera suite OK.

- [ ] **Step 6: Commit**

~~~bash
git add agenthub/contract_store.py agenthub/store.py tests/contracts/test_contract_store.py
git commit -m "feat: persist versioned contracts in SQLite"
~~~

---

### Task 10: Adapter missione–WorkOrder, documentazione e gate finale

**Files:**
- Create: agenthub/mission_contracts.py
- Create: tests/contracts/test_mission_adapter.py
- Modify: agenthub/mission.py
- Modify: agenthub/__init__.py
- Modify: pyproject.toml
- Modify: README.md
- Modify: CHANGELOG.md

**Interfaces:**
- Consumes: Mission, Limits, Store.contracts e WorkOrder.
- Produces: work_order_for_mission(mission_id, boss, objective, limits, project_id="local") -> WorkOrder e update_from_mission_result(repository, work_order_id, result, error="") -> int.

- [ ] **Step 1: Scrivere i test fallenti dell'adapter**

~~~python
import tempfile
import unittest
from pathlib import Path

from agenthub.mission import Limits
from agenthub.mission_contracts import (
    update_from_mission_result,
    work_order_for_mission,
)
from agenthub.store import Store
from agenthub.contracts.work_order import WorkOrderStatus


class TestMissionAdapter(unittest.TestCase):
    def setUp(self):
        self.store = Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")
        self.addCleanup(self.store.close)

    def test_mission_becomes_a_draft_work_order_without_secrets(self):
        order = work_order_for_mission(
            "mission-1", {"id": "boss-1", "name": "Capo"},
            "Analizza il progetto", Limits(max_rounds=3),
        )
        self.assertEqual(order.id, "mission-1")
        self.assertEqual(order.status, WorkOrderStatus.DRAFT)
        self.assertNotIn("credential", str(order.to_dict()).lower())

    def test_waiting_result_maps_to_waiting_input(self):
        order = work_order_for_mission(
            "mission-2", {"id": "boss-1", "name": "Capo"},
            "Raccogli dati", Limits(),
        )
        self.store.contracts.save(order)
        revision = update_from_mission_result(
            self.store.contracts, order.id,
            {"missionId": "mission-2", "why": "in attesa", "waiting": "chiave"},
        )
        restored = self.store.contracts.get("work-order", order.id)
        self.assertEqual(revision, 2)
        self.assertEqual(restored.status, WorkOrderStatus.WAITING_INPUT)

    def test_error_maps_to_failed_without_hiding_reason(self):
        order = work_order_for_mission(
            "mission-3", {"id": "boss-1", "name": "Capo"},
            "Esegui", Limits(),
        )
        self.store.contracts.save(order)
        update_from_mission_result(
            self.store.contracts, order.id, {}, error="provider unavailable",
        )
        restored = self.store.contracts.get("work-order", order.id)
        self.assertEqual(restored.status, WorkOrderStatus.FAILED)
        self.assertIn("provider unavailable", restored.reviews)
~~~

- [ ] **Step 2: Verificare il fallimento**

~~~bash
python -m unittest tests.contracts.test_mission_adapter -v
~~~

Expected: FAIL perché mission_contracts non esiste.

- [ ] **Step 3: Implementare l'adapter puro**

~~~python
def work_order_for_mission(
    mission_id: str,
    boss: dict,
    objective: str,
    limits,
    project_id: str = "local",
) -> WorkOrder:
    return WorkOrder(
        id=mission_id,
        project_id=project_id,
        requesting_office=Office.DIRECTION,
        owning_office=Office.DIRECTION,
        responsible_role=str(boss.get("role") or "Project Governor"),
        objective=objective,
        inputs={
            "missionId": mission_id,
            "bossId": str(boss.get("id") or ""),
            "bossName": str(boss.get("name") or ""),
            "limits": limits.as_dict(),
        },
        acceptance_criteria=("mission reaches a terminal or waiting state",),
        required_evidence=("mission thread",),
        risk_level=RiskLevel.LOW,
        data_classification=DataClassification.INTERNAL,
        correlation_id=mission_id,
    )
~~~

update_from_mission_result legge la versione corrente, usa dataclasses.replace e assegna WAITING_INPUT se waiting è valorizzato, FAILED se error è valorizzato, CLOSED negli altri risultati terminali. Salva con expected_revision uguale alla revision corrente e aggiunge la motivazione a reviews.

- [ ] **Step 4: Collegare Mission senza rompere l'API**

Mission.__init__ accetta work_order_id: str = "". Mission.run conserva result, chiama update_from_mission_result dopo _run e registra FAILED nell'except prima di rilanciare. start crea Mission, costruisce e salva il WorkOrder prima di avviare il thread, assegna mission.work_order_id e aggiunge workOrderId alla risposta lasciando invariati missionId, thread e limits. resume riusa lo stesso id.

Aggiungere un test di integrazione che patcha threading.Thread.start, chiama mission.start e verifica che la risposta contenga le tre chiavi storiche più workOrderId e che Store.contracts.get recuperi il WorkOrder.

- [ ] **Step 5: Aggiornare versione e documentazione**

Portare project.version in pyproject.toml e agenthub.__version__ a 1.15.0.

README.md documenta:

- contratti disponibili e schema 1.0;
- tabella contract_records nello stesso SQLite;
- compatibilità delle missioni esistenti;
- assenza di chiavi nei contratti;
- comando del quality gate.

CHANGELOG.md aggiunge una sezione 1.15.0 con Incremento 0, Incremento 1, migrazione automatica non distruttiva e rollback: tornare alla versione precedente lascia le nuove tabelle inutilizzate, senza rimuoverle.

- [ ] **Step 6: Eseguire test mirati**

~~~bash
python -m unittest tests.contracts.test_mission_adapter -v
python -m unittest discover -s tests/contracts -v
~~~

Expected: tutti OK.

- [ ] **Step 7: Eseguire la verifica completa**

~~~bash
python -m scripts.quality_gate
python -m scripts.benchmark_baseline --iterations 25
python -m pip install -e .
python -c "import agenthub; from agenthub.store import Store; print(agenthub.__version__)"
git diff --check
~~~

Expected:

- quality gate exit 0;
- benchmark failures uguale a 0 e soglie rispettate;
- installazione editable exit 0;
- stampa 1.15.0 senza chiavi configurate;
- git diff --check senza output.

- [ ] **Step 8: Verificare il rollback dati**

Creare un database temporaneo con Store 1.15.0, salvare un WorkOrder, chiudere lo Store, aprire lo stesso file con una copia del codice precedente in un worktree separato e verificare che agenti, messaggi e impostazioni restino leggibili. La versione precedente può ignorare contract_records e domain_events; non deve cancellarle.

- [ ] **Step 9: Commit**

~~~bash
git add agenthub/mission_contracts.py agenthub/mission.py agenthub/__init__.py pyproject.toml README.md CHANGELOG.md tests/contracts/test_mission_adapter.py
git commit -m "feat: bridge missions to WorkOrder contracts"
~~~

---

## Final Review Gate

- [ ] Tutti i dieci task hanno un commit atomico.
- [ ] python -m scripts.quality_gate termina con exit 0.
- [ ] python -m scripts.benchmark_baseline --iterations 25 registra failures uguale a 0.
- [ ] I test dei contratti passano senza rete e senza API key.
- [ ] Un database precedente viene migrato senza perdita.
- [ ] Un conflitto di revision viene rifiutato.
- [ ] Un schema sconosciuto viene rifiutato.
- [ ] Nessun segreto appare in payload, log o fixture.
- [ ] Le API storiche di mission.start e mission.resume mantengono i campi esistenti.
- [ ] Il diff finale contiene soltanto Incremento 0 e Incremento 1.
- [ ] Un reviewer indipendente controlla l'intero branch rispetto alla specifica.

## Out of Scope for This Plan

Durable Workflow, Company Blueprint, Model Gateway completo, OpenRouter catalog sync, Secure Tool Runtime, Control Center, Governor, dogfooding di ryzhukai.net e Cloud Bridge restano negli incrementi successivi. I contratti introdotti qui sono le fondamenta per tali lavori, non una loro implementazione parziale.
