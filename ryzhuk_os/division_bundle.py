"""Esportazione e firma del bundle di divisione (RFC-010 SS4.2, T-030).

Compone un bundle `rz.integration.division_bundle` 1.0 da un ufficio o da un
agente, lo fa passare dal Gate a piu' condizioni e, solo se tutte passano, lo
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
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from ryzhuk_os import store as _store
from ryzhuk_os import vault_key
from ryzhuk_os.contracts.common import ContractValidationError, utc_now
from ryzhuk_os.contracts.division_bundle import DivisionBundleRecord
from ryzhuk_os.contracts.work_order import Office
from ryzhuk_os.offices import profile_for
from ryzhuk_os.promotion import ApprovalToken

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = (
    Path(__file__).resolve().parent / "schemas" / "division-bundle.schema.json"
)
DEFAULT_CEILINGS_PATH = ROOT / "data" / "pricing" / "unit_ceilings.json"
# Segnaposto versionato (DA VERIFICARE) usato solo se il proprietario non ha
# ancora scritto i suoi valori in data/ (cartella non versionata): cosi' una
# installazione nuova, la CI e i test hanno sempre gli stessi tetti espliciti.
PACKAGED_CEILINGS_PATH = (
    Path(__file__).resolve().parent / "schemas" / "unit_ceilings.default.json"
)
VAULT_PATH = ROOT / "data" / "division_bundle_vault.json"
GOLDEN_SCORE_THRESHOLD = 0.8
ROLES = ("pm", "generator", "critic")

# Limiti coerenti con lo schema del sito (RFC-010): il Gate li applica come
# regola di business, non come vincolo dello schema, cosi' lo schema JSON di
# Ryzhuk OS resta identico, byte per byte, a quello del sito (si veda il
# test incrociato su schema).
MAX_GOLDEN_CASES = 50
MAX_SYSTEM_PROMPT_CHARS = 20000
MAX_GOLDEN_INPUT_CHARS = 4000
MAX_INTAKE_CHARS = 20000

# Elenco condiviso dei pattern di segreti: se il repository del sito ha
# pubblicato `docs/contracts/data/secret-patterns.json`, e' quella la fonte;
# altrimenti si usa la copia locale con lo stesso contenuto.
SITE_ROOT = ROOT.parent / "www.Ryzhuk Ai.net" / "ryzhukai_github" / "ryzhukai.net"
SITE_SECRET_PATTERNS_PATH = (
    SITE_ROOT / "docs" / "contracts" / "data" / "secret-patterns.json"
)
LOCAL_SECRET_PATTERNS_PATH = (
    Path(__file__).resolve().parent / "schemas" / "secret-patterns.json"
)

# Token >= 32 caratteri: soglia di entropia (bit/carattere) sopra la quale un
# token alfanumerico opaco (non riconosciuto da un pattern noto) e' trattato
# come probabile segreto. ~4.3 bit/carattere e' tipico di chiavi hex/base64
# casuali; testo naturale resta ben sotto.
ENTROPY_MIN_LENGTH = 32
ENTROPY_THRESHOLD = 4.3
ENTROPY_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{%d,}" % ENTROPY_MIN_LENGTH)
BASE64_TOKEN_RE = re.compile(r"[A-Za-z0-9+/]{20,}={0,2}")


def _secret_patterns_path() -> Path:
    if SITE_SECRET_PATTERNS_PATH.exists():
        return SITE_SECRET_PATTERNS_PATH
    return LOCAL_SECRET_PATTERNS_PATH


def _load_secret_patterns(
    path: str | Path | None = None,
) -> list[tuple[str, re.Pattern]]:
    patterns_path = Path(path) if path else _secret_patterns_path()
    data = json.loads(patterns_path.read_text(encoding="utf-8"))
    entries = data.get("patterns", data) if isinstance(data, dict) else data
    compiled: list[tuple[str, re.Pattern]] = []
    for entry in entries:
        name = entry.get("name", entry.get("regex", "?"))
        flags = re.IGNORECASE if entry.get("ignore_case") else 0
        compiled.append((name, re.compile(entry["regex"], flags)))
    return compiled


SECRET_PATTERNS = _load_secret_patterns()


class GateError(ContractValidationError):
    """Il Gate ha rifiutato il bundle: nessun file prodotto (RFC-010 SS4.2)."""


@dataclass(frozen=True)
class GateReport:
    passed: bool
    checks: dict[str, dict]

    def reasons(self) -> list[str]:
        return [
            f"{name}: {c['detail']}"
            for name, c in self.checks.items()
            if c["ok"] is False
        ]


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


def roles_from_agent(
    agent: dict, model_map: dict[str, dict[str, str]] | None = None
) -> list[dict]:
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
        "source": {
            "os_version": os_version,
            "os_commit": os_commit,
            "origin_id": origin_id,
        },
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


_NUMBER_REPR_RE = re.compile(r"^(\d+)(?:\.(\d+))?(?:e([+-]?\d+))?$")


def _js_number_string(number: float) -> str:
    """Rappresentazione di un numero come farebbe `Number.prototype.toString`.

    Implementa l'algoritmo ECMA-262 (Number::toString, radix 10), lo stesso
    che usa `JSON.stringify` lato sito: notazione a virgola fissa per
    `-6 < n <= 21` (dove `n` e' la posizione del punto decimale rispetto alle
    cifre significative), notazione esponenziale altrimenti. Python usa lo
    stesso algoritmo "shortest round-trip" per le cifre (dtoa), quindi si
    parte da `repr()` per le cifre e si riformatta secondo le soglie di JS,
    che sono diverse da quelle di Python (es. `5e-05` in Python, `0.00005`
    in JS; `1e21` resta esponenziale in entrambi ma con soglia diversa).
    """
    if math.isnan(number):
        raise ValueError("NaN non e' un numero JSON valido")
    if math.isinf(number):
        raise ValueError("Infinity non e' un numero JSON valido")
    if number == 0:
        return "0"  # JSON.stringify(-0) === "0"
    sign = "-" if number < 0 else ""
    match = _NUMBER_REPR_RE.match(repr(abs(number)))
    if not match:  # pragma: no cover - repr() di un float e' sempre in questa forma
        raise ValueError(f"formato numerico inatteso: {number!r}")
    int_part, frac_part, exp_part = (
        match.group(1),
        match.group(2) or "",
        int(match.group(3) or 0),
    )
    combined = int_part + frac_part
    stripped = combined.lstrip("0")
    if not stripped:
        return "0"
    digits = stripped.rstrip("0") or "0"
    trailing_removed = len(stripped) - len(digits)
    k = len(digits)
    n = k + exp_part - len(frac_part) + trailing_removed
    if k <= n <= 21:
        body = digits + "0" * (n - k)
    elif 0 < n <= 21:
        body = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        body = "0." + "0" * (-n) + digits
    else:
        exponent = n - 1
        mantissa = digits[0] + ("." + digits[1:] if k > 1 else "")
        body = mantissa + "e" + ("+" if exponent >= 0 else "-") + str(abs(exponent))
    return sign + body


def _canonical_json_js(value: Any) -> str:
    """JSON canonico (chiavi ordinate, senza spazi) con numeri come JS.

    Deve restare identico, byte per byte, a `computeContentHash` del sito
    (`apps/api/src/lib/division-bundle/hash.ts`), che canonicalizza dopo
    aver fatto un giro per `JSON.parse`/`JSON.stringify`: ogni numero passa
    quindi da `Number.prototype.toString`, non dal formato con cui e' stato
    scritto nel sorgente. `_js_number_string` replica esattamente quello.
    """
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return _js_number_string(float(value))
    if isinstance(value, float):
        return _js_number_string(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, dict):
        items = sorted(value.items(), key=lambda kv: kv[0])
        body = ",".join(
            f"{json.dumps(str(key), ensure_ascii=False)}:{_canonical_json_js(item)}"
            for key, item in items
        )
        return "{" + body + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_canonical_json_js(item) for item in value) + "]"
    raise TypeError(f"tipo non serializzabile nel bundle: {type(value)!r}")


def compute_content_hash(bundle: dict) -> str:
    """SHA-256 esadecimale del contenuto canonico, senza content_hash/signature.

    Deve restare identico, byte per byte, a `computeContentHash` del sito:
    stessa canonicalizzazione (chiavi ordinate ricorsivamente, JSON compatto
    senza spazi, UTF-8) e stessa rappresentazione dei numeri di
    `Number.prototype.toString` (`_canonical_json_js`), non quella di
    `repr()`/`json.dumps` di Python.
    """
    rest = {k: v for k, v in bundle.items() if k not in ("content_hash", "signature")}
    canonical = _canonical_json_js(rest)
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
    sta sigillata con `ryzhuk_os.vault_key.seal` (DPAPI di Windows se
    disponibile - nessuna chiave persistita in quel caso - altrimenti la
    chiave di riserva dedicata del vault, che a differenza di quella
    condivisa di `ryzhuk_os.store` sta sempre FUORI da `data/`: ADR-095
    punto 3, T-010-OS). Un vault sigillato con il vecchio meccanismo
    condiviso (`ryzhuk_os.store`, chiave di riserva dentro `data/fernet.key`)
    viene letto lo stesso e risigillato col meccanismo nuovo, verificando la
    rilettura prima di scrivere - nessuna perdita di segreti. `ryzhuk-os
    bundle keygen` stampa solo la chiave pubblica.
    """
    path = Path(vault_path) if vault_path else VAULT_PATH
    # OS-1: tutta la sezione (lettura+migrazione, o generazione+scrittura) e'
    # sotto lo stesso lock multipiattaforma del vault_key, cosi' due
    # thread/processi che chiamano ensure_keypair per la prima volta insieme
    # non si corrompono a vicenda il file (43/200 vault illeggibili prima di
    # questa correzione, con 2 thread).
    with vault_key.locked(path):
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            sealed = data.get("private_key_pem_sealed", "")
            if not sealed:
                raise ContractValidationError(
                    "il vault del bundle non contiene una chiave sigillata: "
                    + str(path)
                )
            pem = _read_vault_pem(sealed, path)
            loaded = serialization.load_pem_private_key(
                pem.encode("utf-8"), password=None
            )
            if not isinstance(loaded, Ed25519PrivateKey):
                raise ContractValidationError(
                    "la chiave nel vault del bundle non e' Ed25519"
                )
            return loaded, loaded.public_key()
        private_key = Ed25519PrivateKey.generate()
        pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("utf-8")
        payload = json.dumps({"private_key_pem_sealed": vault_key.seal(pem)}, indent=2)
        vault_key.atomic_write_bytes(path, payload.encode("utf-8"))  # OS-2
        return private_key, private_key.public_key()


def _read_vault_pem(sealed: str, path: Path) -> str:
    """La chiave privata sigillata, col meccanismo nuovo o - se il vault e'
    ancora nel vecchio formato - risigillandola dopo averla recuperata da
    quello vecchio (ADR-095 punto 3: migrazione automatica al primo avvio,
    nessuna perdita di segreti)."""
    try:
        return vault_key.unseal(sealed)
    except vault_key.VaultKeyError as error:
        if not sealed.startswith("fernet:"):
            # Formato riconosciuto (dpapi:/fernet: del meccanismo nuovo) ma
            # non decifrabile (DPAPI di un altro utente, dato corrotto): mai
            # un vault vuoto silenzioso, l'errore resta esplicito.
            raise ContractValidationError(
                "impossibile leggere la chiave privata del bundle dal vault: "
                + str(error)
            ) from error
        # Vecchio formato: sigillato con la chiave di riserva CONDIVISA di
        # ryzhuk_os.store (che, senza DPAPI, vive in data/fernet.key - accanto
        # a questo stesso vault: e' esattamente il difetto di ADR-095 punto 3).
        # `store.py` resta fuori perimetro: lo si usa solo qui, in lettura,
        # per recuperare un vault gia' esistente - non lo si tocca ne' si
        # cancella nulla che appartenga ad altri segreti.
        pem = _store.unseal(sealed)
        if not pem:
            raise ContractValidationError(
                "impossibile leggere la chiave privata del bundle dal vault (ne' col "
                "meccanismo nuovo ne' con quello legacy): " + str(path)
            ) from None
        _reseal_vault(path, pem)
        return pem


def _reseal_vault(path: Path, pem: str) -> None:
    """Riscrive il vault con la chiave sigillata dal meccanismo nuovo, SOLO
    dopo aver verificato che la rilettura torni la stessa chiave: se la
    verifica fallisse, il file esistente non viene toccato. Chiamata solo da
    dentro il lock che `ensure_keypair` gia' tiene su `path` (OS-1): non ne
    acquisisce uno proprio, per non tentare di riacquisire lo stesso lock."""
    new_sealed = vault_key.seal(pem)
    if vault_key.unseal(new_sealed) != pem:
        raise ContractValidationError(
            "migrazione del vault del bundle non verificata: nessuna modifica scritta, "
            "vault esistente lasciato intatto"
        )
    payload = json.dumps({"private_key_pem_sealed": new_sealed}, indent=2)
    vault_key.atomic_write_bytes(path, payload.encode("utf-8"))  # OS-2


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
    hit = sum(
        1 for group in checks if any(str(alt).strip().lower() in text for alt in group)
    )
    return hit / len(checks)


def _shannon_entropy(text: str) -> float:
    if not text:
        return 0.0
    length = len(text)
    counts = Counter(text)
    return -sum((n / length) * math.log2(n / length) for n in counts.values())


def _try_base64_decode(token: str) -> str | None:
    """Il testo decodificato di `token` se e' base64 valido e leggibile, altrimenti None."""
    padded = token + "=" * (-len(token) % 4)
    try:
        raw = base64.b64decode(padded, validate=True)
    except Exception:  # noqa: BLE001 - non era base64 valido
        return None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return text if text.isprintable() else None


# Allineamento col sito (S-1 della sua revisione indipendente,
# apps/api/src/lib/division-bundle/secret-scanner.ts, `normalizeForScan`):
# caratteri invisibili (categoria Unicode Cf: zero-width space U+200B, word
# joiner U+2060, soft hyphen U+00AD, ...) e trattini Unicode che non sono il
# trattino ASCII (usati per spezzare un pattern noto, es. "sk‑" con U+2011)
# vengono normalizzati PRIMA di ogni controllo: NFKC, rimozione Cf, trattini
# U+2010-2015/U+2212/U+FE63/U+FF0D mappati su '-' ASCII. Deve restare
# identico, carattere per carattere, alla stessa funzione del sito.
_UNICODE_DASH_RE = re.compile("[‐-―−﹣－]")


def _normalize_for_scan(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text)
    normalized = "".join(ch for ch in normalized if unicodedata.category(ch) != "Cf")
    return _UNICODE_DASH_RE.sub("-", normalized)


def _scan_text_for_secrets(text: str, path: str, findings: list[str]) -> None:
    """Pattern noti sul testo cosi' com'e' (dopo `_normalize_for_scan`), poi
    sulla stessa stringa senza newline (un segreto spezzato su due righe
    combacia solo cosi'), poi entropia e base64 decodificato per i token
    opachi >= `ENTROPY_MIN_LENGTH` caratteri.
    """
    text = _normalize_for_scan(text)
    for name, pattern in SECRET_PATTERNS:
        if pattern.search(text):
            findings.append(f"{path}: corrisponde a {name}")

    joined = re.sub(r"\s+", "", text)
    if joined != text:
        for name, pattern in SECRET_PATTERNS:
            if pattern.search(joined) and not pattern.search(text):
                findings.append(
                    f"{path}: corrisponde a {name} (segreto spezzato su piu' righe)"
                )

    for token in dict.fromkeys(ENTROPY_TOKEN_RE.findall(text)):
        has_letter = any(c.isalpha() for c in token)
        has_digit = any(c.isdigit() for c in token)
        if has_letter and has_digit:
            entropy = _shannon_entropy(token)
            if entropy >= ENTROPY_THRESHOLD:
                findings.append(
                    f"{path}: token ad alta entropia ({entropy:.2f} bit/carattere su "
                    f"{len(token)} caratteri)"
                )

    for token in dict.fromkeys(BASE64_TOKEN_RE.findall(text)):
        decoded = _try_base64_decode(token)
        if decoded is None:
            continue
        for name, pattern in SECRET_PATTERNS:
            if pattern.search(decoded):
                findings.append(
                    f"{path}: segreto in base64 (corrisponde a {name} decodificato)"
                )


def _scan_value_for_secrets(value: Any, path: str, findings: list[str]) -> None:
    if isinstance(value, str):
        _scan_text_for_secrets(value, path, findings)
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


def check_limits(bundle: dict) -> list[str]:
    """Limiti coerenti con lo schema del sito (RFC-010): il Gate li applica qui,
    non nello schema JSON, che deve restare identico a quello del sito."""
    problems: list[str] = []
    golden = bundle.get("golden") or []
    if len(golden) > MAX_GOLDEN_CASES:
        problems.append(f"golden: {
                len(golden)} casi supera il massimo di {MAX_GOLDEN_CASES}")
    for role in bundle.get("roles") or []:
        prompt = role.get("system_prompt") or ""
        if len(prompt) > MAX_SYSTEM_PROMPT_CHARS:
            problems.append(
                f"roles[{
                    role.get('role')}].system_prompt: {
                    len(prompt)} caratteri supera "
                f"il massimo di {MAX_SYSTEM_PROMPT_CHARS}"
            )
    for index, case in enumerate(golden):
        input_text = case.get("input") or ""
        if len(input_text) > MAX_GOLDEN_INPUT_CHARS:
            problems.append(
                f"golden[{index}].input: {
                    len(input_text)} caratteri supera il massimo di "
                f"{MAX_GOLDEN_INPUT_CHARS}"
            )
    intake_text = (bundle.get("intake") or {}).get("instructions") or ""
    if len(intake_text) > MAX_INTAKE_CHARS:
        problems.append(
            f"intake.instructions: {
                len(intake_text)} caratteri supera il massimo di " f"{MAX_INTAKE_CHARS}"
        )
    return problems


def load_unit_ceilings(path: str | Path | None = None) -> dict:
    if path:
        ceilings_path = Path(path)
    elif DEFAULT_CEILINGS_PATH.exists():
        ceilings_path = DEFAULT_CEILINGS_PATH
    else:
        ceilings_path = PACKAGED_CEILINGS_PATH
    if not ceilings_path.exists():
        raise ContractValidationError(
            "tetti di costo per unita' mancanti: " + str(ceilings_path)
        )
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
    approval_token: ApprovalToken | None,
    now: str,
    unit_ceilings: dict | None = None,
    schema_path: str | Path | None = None,
    golden_threshold: float = GOLDEN_SCORE_THRESHOLD,
) -> GateReport:
    """Le condizioni del Gate (RFC-010 SS4.2): schema, punteggio, costi, segreti,
    limiti e token di approvazione. Nessun bundle esce se una fallisce.

    `approval_token=None` (anteprima, T-BUNDLE-UI-OS): la condizione
    "approval" non viene valutata contro un token - non ce n'e' ancora uno -
    e resta marcata `ok: None` ("in attesa") invece di `False`. `passed`
    conta come riuscite tutte le condizioni tranne quelle esplicitamente
    `False`, cosi' un'anteprima con tutto il resto a posto risulta passata
    pur senza approvazione; l'esportazione vera passa sempre un token, quindi
    per lei il comportamento resta quello di prima (booleano, mai None)."""
    checks: dict[str, dict] = {}

    # Prima della firma il bundle non ha ancora content_hash/signature/approved_*
    # (li aggiunge solo il Gate una volta passato): per controllare comunque la
    # forma dello schema si completano con segnaposto dal formato giusto - la
    # firma vera viene rivalidata a parte da `export_bundle` dopo averla
    # apposta.
    to_validate = dict(bundle)
    to_validate.setdefault("content_hash", compute_content_hash(bundle))
    to_validate.setdefault("signature", base64.b64encode(b"\x00" * 64).decode("ascii"))
    to_validate.setdefault("approved_by", "pending")
    to_validate.setdefault("approved_at", now)
    schema_error = validate_schema(to_validate, schema_path)
    checks["schema"] = {
        "ok": not schema_error,
        "detail": schema_error or "schema valido",
    }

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
            cost_problems.append(f"driver '{driver}': p90 {
                    entry['p90']} supera il tetto {ceiling}")
    checks["costs"] = {
        "ok": not cost_problems,
        "detail": (
            "; ".join(cost_problems)
            if cost_problems
            else "tutti i driver entro il tetto p90"
        ),
    }

    secrets = scan_for_secrets(bundle)
    checks["secrets"] = {
        "ok": not secrets,
        "detail": "; ".join(secrets) if secrets else "nessun segreto rilevato",
    }

    limit_problems = check_limits(bundle)
    checks["limits"] = {
        "ok": not limit_problems,
        "detail": (
            "; ".join(limit_problems)
            if limit_problems
            else "entro i limiti dello schema"
        ),
    }

    content_hash = compute_content_hash(bundle)
    if approval_token is None:
        checks["approval"] = {
            "ok": None,
            "detail": "approvazione: in attesa (anteprima, nessun token ancora)",
        }
    else:
        # OS-5: la scadenza del token si confronta con l'OROLOGIO REALE, non con
        # `now` (che chi chiama controlla - datare `now` nel passato/futuro non
        # deve mai far sembrare valido un token scaduto o non ancora tale).
        # `now` resta solo per le date DEL CONTENUTO (created_at/approved_at).
        token_ok = approval_token.is_valid(content_hash, utc_now())
        checks["approval"] = {
            "ok": token_ok,
            "detail": (
                "token valido per questo hash"
                if token_ok
                else "token di approvazione assente, scaduto o legato a un altro hash"
            ),
        }

    return GateReport(
        passed=all(c["ok"] is not False for c in checks.values()), checks=checks
    )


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
    if approval_token is None:
        raise GateError(
            "Gate rifiutato: approvazione del proprietario assente o non valida"
        )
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
    # Difesa in profondita': `passed` ammette `ok: None` (anteprima senza
    # token); l'esportazione firma solo con un'approvazione valida ESPLICITA.
    if report.checks.get("approval", {}).get("ok") is not True:
        raise GateError(
            "Gate rifiutato: approvazione del proprietario assente o non valida"
        )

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
    # Stessa canonicalizzazione usata per l'hash: il file scritto e' cosi'
    # gia' nella forma canonica, coerente con quanto il sito ricalcolera'.
    # Scrittura atomica (OS-2/OS-6): temporaneo univoco, fsync, poi
    # `os.replace` - un errore a meta' non lascia mai un file troncato.
    vault_key.atomic_write_bytes(out, _canonical_json_js(bundle).encode("utf-8"))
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
