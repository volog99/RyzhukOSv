"""Esportazione e firma del bundle di divisione (RFC-010 SS4.2, T-030).

Compone un bundle `rz.integration.division_bundle` 1.0 da un ufficio o da un
agente, lo fa passare dal Gate a 5 condizioni e, solo se tutte passano, lo
firma con Ed25519 e lo registra nel contract_store. Nessun file esce se il
Gate rifiuta anche una sola condizione.

La canonicalizzazione (`compute_content_hash`) e la verifica della firma
devono restare identiche, byte per byte, a quelle del sito
(`apps/api/src/lib/division-bundle/{canonical,hash,verify-signature}.ts`):
si veda `tests/fixtures/division_bundle_site_cross_check.mjs`.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from ryzhuk_os import store as _store
from ryzhuk_os.contracts.common import ContractValidationError, canonical_json, utc_now
from ryzhuk_os.contracts.division_bundle import DivisionBundleRecord
from ryzhuk_os.contracts.work_order import Office
from ryzhuk_os.offices import profile_for
from ryzhuk_os.promotion import ApprovalToken

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = Path(__file__).resolve().parent / "schemas" / "division-bundle.schema.json"
DEFAULT_CEILINGS_PATH = ROOT / "data" / "pricing" / "unit_ceilings.json"
VAULT_PATH = ROOT / "data" / "division_bundle_vault.json"
GOLDEN_SCORE_THRESHOLD = 0.8
ROLES = ("pm", "generator", "critic")

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{16,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"(?i)api[_-]?key\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{16,}"),
    re.compile(r"(?i)password\s*[:=]\s*['\"]?\S{6,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9_\-.]{16,}"),
]


class GateError(ContractValidationError):
    """Il Gate ha rifiutato il bundle: nessun file prodotto (RFC-010 SS4.2)."""


@dataclass(frozen=True)
class GateReport:
    passed: bool
    checks: dict[str, dict]

    def reasons(self) -> list[str]:
        return [f"{name}: {c['detail']}" for name, c in self.checks.items() if not c["ok"]]


# ------------------------------------------------------------- composizione


def load_golden(path: str | Path) -> list[dict]:
    rows: list[dict] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def roles_from_office(
    office: Office,
    model_map: dict[str, dict[str, str]],
    temperatures: dict[str, float] | None = None,
) -> list[dict]:
    """Un blocco `roles[]` per pm/generator/critic dal prompt dell'ufficio.

    `model_map` = {"pm": {"simple": .., "medium": .., "complex": ..}, ...}.
    L'ufficio ha oggi un solo prompt (non uno per ruolo): serve da base per
    tutti e tre, col ruolo a distinguerli.
    """
    profile = profile_for(office)
    temperatures = temperatures or {"pm": 0.4, "generator": 0.2, "critic": 0.1}
    roles = []
    for role_name in ROLES:
        if role_name not in model_map:
            raise ContractValidationError("modello mancante per il ruolo: " + role_name)
        roles.append(
            {
                "role": role_name,
                "system_prompt": profile.prompt,
                "temperature": float(temperatures[role_name]),
                "model": dict(model_map[role_name]),
            }
        )
    return roles


def roles_from_agent(agent: dict, model_map: dict[str, dict[str, str]] | None = None) -> list[dict]:
    """Un blocco `roles[]` da un singolo agente (fallback quando non c'e' un ufficio).

    L'agente non distingue modelli per livello di complessita': in assenza di
    `model_map` esplicito, lo stesso `provider/model` copre `simple`,
    `medium` e `complex` per tutti e tre i ruoli - approssimazione dichiarata,
    non un dato misurato.
    """
    prompt = str(agent.get("role") or agent.get("system_prompt") or "").strip()
    if not prompt:
        raise ContractValidationError("l'agente non ha un prompt/ruolo da esportare")
    if model_map is None:
        model_ref = f"{agent.get('provider', '')}/{agent.get('model', '')}"
        levels = {"simple": model_ref, "medium": model_ref, "complex": model_ref}
        model_map = {role_name: levels for role_name in ROLES}
    return [
        {
            "role": role_name,
            "system_prompt": prompt,
            "temperature": float(agent.get("temperature", 0.3)),
            "model": dict(model_map[role_name]),
        }
        for role_name in ROLES
    ]


def compose_bundle(
    *,
    division: str,
    version: str,
    origin_id: str,
    os_version: str,
    os_commit: str,
    roles: list[dict],
    intake_instructions: str,
    golden_path: str | Path,
    evaluation: dict,
    costs: list[dict],
    migration_note: str | None = None,
    created_at: str | None = None,
) -> dict:
    """Compone il bundle SENZA hash/firma/approvazione: li aggiunge solo il Gate."""
    golden_rows = load_golden(golden_path)
    if not golden_rows:
        raise ContractValidationError("il file golden e' vuoto: " + str(golden_path))
    bundle: dict[str, Any] = {
        "bundle_id": f"{division}@{version}",
        "division": division,
        "version": version,
        "created_at": created_at or utc_now(),
        "source": {"os_version": os_version, "os_commit": os_commit, "origin_id": origin_id},
        "roles": roles,
        "intake": {"instructions": intake_instructions},
        "golden": golden_rows,
        "evaluation": evaluation,
        "costs": costs,
    }
    if migration_note:
        bundle["migration_note"] = migration_note
    return bundle


# ------------------------------------------------------------- hash e firma


def _normalize_numbers(value: Any) -> Any:
    """Un float senza parte frazionaria diventa int, come i numeri di JS.

    JavaScript ha un solo tipo numerico: `JSON.stringify(1.0)` scrive `1`,
    mai `1.0`. Senza questo passo un costo come `1.0` finirebbe nel JSON
    canonico come `"1.0"` lato Ryzhuk OS e come `"1"` lato sito, con due
    `content_hash` diversi per lo stesso bundle.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {key: _normalize_numbers(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize_numbers(item) for item in value]
    return value


def compute_content_hash(bundle: dict) -> str:
    """SHA-256 esadecimale del contenuto canonico, senza content_hash/signature.

    Deve restare identico, byte per byte, a `computeContentHash` del sito
    (`apps/api/src/lib/division-bundle/hash.ts`): stessa canonicalizzazione
    (chiavi ordinate ricorsivamente, JSON compatto senza spazi, UTF-8) —
    `canonical_json` di `ryzhuk_os.contracts.common` la produce identica una
    volta normalizzati i numeri interi rappresentati come float.
    """
    rest = {k: v for k, v in bundle.items() if k not in ("content_hash", "signature")}
    canonical = canonical_json(_normalize_numbers(rest))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def sign_content_hash(content_hash: str, private_key: Ed25519PrivateKey) -> str:
    """Firma Ed25519 pura sui byte UTF-8 dell'hash esadecimale, in base64.

    Simmetrico a `verifyContentHashSignature` del sito, che verifica con
    `edVerify(null, Buffer.from(contentHash, "utf-8"), publicKey, signature)`:
    Ed25519 firma il messaggio direttamente, senza pre-hash separato.
    """
    signature = private_key.sign(content_hash.encode("utf-8"))
    return base64.b64encode(signature).decode("ascii")


def verify_content_hash_signature(
    content_hash: str, signature_b64: str, public_key: Ed25519PublicKey
) -> bool:
    try:
        public_key.verify(base64.b64decode(signature_b64), content_hash.encode("utf-8"))
        return True
    except Exception:  # noqa: BLE001 - firma non valida in qualunque forma fallisca
        return False


# ------------------------------------------------------------- chiave nel vault


def ensure_keypair(
    vault_path: str | Path | None = None,
) -> tuple[Ed25519PrivateKey, Ed25519PublicKey]:
    """La coppia di chiavi del bundle: generata al primo uso, sigillata nel vault.

    La chiave privata non esce mai in chiaro dal processo salvo per firmare:
    sta sigillata con `ryzhuk_os.store.seal` (DPAPI di Windows se disponibile,
    altrimenti Fernet) nello stesso meccanismo con cui Ryzhuk OS protegge le
    altre credenziali. `ryzhuk-os bundle keygen` stampa solo la chiave
    pubblica.
    """
    path = Path(vault_path) if vault_path else VAULT_PATH
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        sealed = data.get("private_key_pem_sealed", "")
        pem = _store.unseal(sealed) if sealed else ""
        if not pem:
            raise ContractValidationError(
                "impossibile leggere la chiave privata del bundle dal vault: " + str(path)
            )
        loaded = serialization.load_pem_private_key(pem.encode("utf-8"), password=None)
        if not isinstance(loaded, Ed25519PrivateKey):
            raise ContractValidationError("la chiave nel vault del bundle non e' Ed25519")
        return loaded, loaded.public_key()
    private_key = Ed25519PrivateKey.generate()
    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"private_key_pem_sealed": _store.seal(pem)}, indent=2), encoding="utf-8"
    )
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return private_key, private_key.public_key()


def public_key_pem(public_key: Ed25519PublicKey) -> str:
    return public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")


# ------------------------------------------------------------- il Gate


def score_golden_case(answer: str, checks: list[list[str]]) -> float:
    """Gruppi soddisfatti / gruppi totali (stesso principio di `model_lab.eval_golden`)."""
    if not checks:
        return 1.0
    text = (answer or "").lower()
    hit = sum(1 for group in checks if any(str(alt).strip().lower() in text for alt in group))
    return hit / len(checks)


def _scan_value_for_secrets(value: Any, path: str, findings: list[str]) -> None:
    if isinstance(value, str):
        for pattern in SECRET_PATTERNS:
            if pattern.search(value):
                findings.append(f"{path}: corrisponde a {pattern.pattern}")
    elif isinstance(value, dict):
        for key, item in value.items():
            _scan_value_for_secrets(item, f"{path}.{key}", findings)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _scan_value_for_secrets(item, f"{path}[{index}]", findings)


def scan_for_secrets(bundle: dict) -> list[str]:
    """Segreti nel bundle (prompt, intake, golden): il Gate rifiuta se la lista non e' vuota."""
    findings: list[str] = []
    _scan_value_for_secrets(bundle, "bundle", findings)
    return findings


def load_unit_ceilings(path: str | Path | None = None) -> dict:
    ceilings_path = Path(path) if path else DEFAULT_CEILINGS_PATH
    if not ceilings_path.exists():
        raise ContractValidationError("tetti di costo per unita' mancanti: " + str(ceilings_path))
    data = json.loads(ceilings_path.read_text(encoding="utf-8"))
    return data.get("ceilings", {})


def validate_schema(bundle: dict, schema_path: str | Path | None = None) -> str:
    """Schema valido tramite `jsonschema` (dipendenza gia' presente in Ryzhuk OS)."""
    import jsonschema

    path = Path(schema_path) if schema_path else SCHEMA_PATH
    schema = json.loads(path.read_text(encoding="utf-8"))
    try:
        jsonschema.validate(bundle, schema)
    except jsonschema.ValidationError as error:
        return "schema non valido: " + error.message
    return ""


def run_gate(
    bundle: dict,
    *,
    approval_token: ApprovalToken,
    now: str,
    unit_ceilings: dict | None = None,
    schema_path: str | Path | None = None,
    golden_threshold: float = GOLDEN_SCORE_THRESHOLD,
) -> GateReport:
    """Le 5 condizioni del Gate (RFC-010 SS4.2). Nessun bundle esce se una fallisce."""
    checks: dict[str, dict] = {}

    # Prima della firma il bundle non ha ancora content_hash/signature/approved_*
    # (li aggiunge solo il Gate una volta passato): per controllare comunque la
    # forma dello schema si completano con segnaposto dal formato giusto - la
    # firma vera viene rivalidata a parte da `export_bundle` dopo averla apposta.
    to_validate = dict(bundle)
    to_validate.setdefault("content_hash", compute_content_hash(bundle))
    to_validate.setdefault("signature", base64.b64encode(b"\x00" * 64).decode("ascii"))
    to_validate.setdefault("approved_by", "pending")
    to_validate.setdefault("approved_at", now)
    schema_error = validate_schema(to_validate, schema_path)
    checks["schema"] = {"ok": not schema_error, "detail": schema_error or "schema valido"}

    mean_score = float((bundle.get("evaluation") or {}).get("mean_score", 0.0))
    score_ok = mean_score >= golden_threshold
    checks["golden"] = {
        "ok": score_ok,
        "detail": (
            f"punteggio {mean_score:.4f} >= soglia {golden_threshold}"
            if score_ok
            else f"punteggio {mean_score:.4f} sotto la soglia {golden_threshold}"
        ),
    }

    ceilings = unit_ceilings if unit_ceilings is not None else load_unit_ceilings()
    cost_problems: list[str] = []
    for entry in bundle.get("costs", []):
        driver = entry.get("driver")
        ceiling = (ceilings.get(driver) or {}).get("p90_max")
        if ceiling is None:
            cost_problems.append(f"nessun tetto configurato per il driver '{driver}'")
            continue
        if float(entry.get("p90", 0.0)) > float(ceiling):
            cost_problems.append(f"driver '{driver}': p90 {entry['p90']} supera il tetto {ceiling}")
    checks["costs"] = {
        "ok": not cost_problems,
        "detail": "; ".join(cost_problems)
        if cost_problems
        else "tutti i driver entro il tetto p90",
    }

    secrets = scan_for_secrets(bundle)
    checks["secrets"] = {
        "ok": not secrets,
        "detail": "; ".join(secrets) if secrets else "nessun segreto rilevato",
    }

    content_hash = compute_content_hash(bundle)
    token_ok = approval_token.is_valid(content_hash, now)
    checks["approval"] = {
        "ok": token_ok,
        "detail": (
            "token valido per questo hash"
            if token_ok
            else "token di approvazione assente, scaduto o legato a un altro hash"
        ),
    }

    return GateReport(passed=all(c["ok"] for c in checks.values()), checks=checks)


# ------------------------------------------------------------- export end-to-end


def export_bundle(
    *,
    division: str,
    version: str,
    origin_id: str,
    os_version: str,
    os_commit: str,
    roles: list[dict],
    intake_instructions: str,
    golden_path: str | Path,
    evaluation: dict,
    costs: list[dict],
    approval_token: ApprovalToken,
    out_path: str | Path,
    migration_note: str | None = None,
    unit_ceilings: dict | None = None,
    schema_path: str | Path | None = None,
    vault_path: str | Path | None = None,
    now: str | None = None,
    created_at: str | None = None,
) -> tuple[dict, GateReport]:
    """Compone, passa dal Gate, firma e scrive il bundle.

    Solleva `GateError` (nessun file prodotto) se una sola condizione del
    Gate fallisce. Il bundle risultante e' deterministico: stesso input,
    stesso `content_hash`, perche' `created_at`/`approved_at` sono passati
    esplicitamente da chi chiama (o congelati su `now`) invece di leggere
    l'orologio due volte.
    """
    now = now or utc_now()
    created_at = created_at or now
    bundle = compose_bundle(
        division=division,
        version=version,
        origin_id=origin_id,
        os_version=os_version,
        os_commit=os_commit,
        roles=roles,
        intake_instructions=intake_instructions,
        golden_path=golden_path,
        evaluation=evaluation,
        costs=costs,
        migration_note=migration_note,
        created_at=created_at,
    )
    # approved_by/approved_at entrano nel bundle PRIMA di calcolare content_hash:
    # `computeContentHash` del sito toglie solo content_hash e signature, quindi
    # approved_by/approved_at fanno parte del contenuto firmato - se li si
    # aggiungesse dopo l'hash, la riverifica del sito (che li legge dal file
    # finale) ricalcolerebbe un hash diverso da quello firmato.
    bundle["approved_by"] = approval_token.id
    bundle["approved_at"] = now
    report = run_gate(
        bundle,
        approval_token=approval_token,
        now=now,
        unit_ceilings=unit_ceilings,
        schema_path=schema_path,
    )
    if not report.passed:
        raise GateError("Gate rifiutato: " + "; ".join(report.reasons()))

    content_hash = compute_content_hash(bundle)
    private_key, _public_key = ensure_keypair(vault_path)
    signature = sign_content_hash(content_hash, private_key)
    bundle["content_hash"] = content_hash
    bundle["signature"] = signature

    # Il bundle firmato deve restare valido per lo schema: se aggiungere
    # content_hash/signature/approved_* lo rompesse, e' il Gate a dirlo.
    schema_error = validate_schema(bundle, schema_path)
    if schema_error:
        raise GateError("Gate rifiutato dopo la firma: " + schema_error)

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(canonical_json(bundle), encoding="utf-8")
    return bundle, report


def register_bundle(bundle: dict, repo, *, expected_revision: int | None = None) -> int:
    """Registra il bundle firmato nel contract_store (`ContractRepository.save`)."""
    record = DivisionBundleRecord(
        id=bundle["bundle_id"],
        division=bundle["division"],
        version=bundle["version"],
        payload=bundle,
    )
    return repo.save(record, expected_revision=expected_revision)
