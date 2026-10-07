"""Profilo del proprietario per il Local Setter (T-011a, requisito 3).

Il profilo e' `data/behavior/owner_default.json`: se manca, si copia da una
fonte esterna (il documento gia' scritto dal proprietario in
`ryzhukai.net/docs/behavior-profiles/owner_default.json`) e si valida contro
`schemas/behavior-profile.schema.json`. Nessun default viene inventato qui:
un profilo del proprietario non ancora scritto resta un errore esplicito, non
un valore a caso (regola 4 del contratto operativo).

Non si usa `jsonschema` (nessuna nuova dipendenza di runtime): il validatore
qui legge lo schema JSON e ne applica il sottoinsieme che il profilo usa
davvero (`required`, `enum`, `type`, `minimum`).
"""

from __future__ import annotations

import json
from pathlib import Path

SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent / "schemas" / "behavior-profile.schema.json"
)
DEFAULT_DEST_PATH = Path("data/behavior/owner_default.json")

_TYPE_MAP: dict[str, type | tuple[type, ...]] = {
    "string": str,
    "boolean": bool,
    "integer": int,
    "number": (int, float),
}


class ProfileValidationError(RuntimeError):
    """Il profilo manca, non si legge o non rispetta lo schema."""


def _load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def validate_profile(data: dict, schema: dict | None = None) -> list[str]:
    """Gli errori del profilo rispetto allo schema, vuoto se e' valido."""
    schema = schema if schema is not None else _load_schema()
    errors: list[str] = []
    for field in schema.get("required", []):
        if field not in data:
            errors.append(f"campo obbligatorio mancante: {field}")
    for field, spec in (schema.get("properties") or {}).items():
        if field not in data:
            continue
        value = data[field]
        enum = spec.get("enum")
        if enum is not None and value not in enum:
            errors.append(f"{field}: valore {
                    value!r} non ammesso (atteso uno tra {enum})")
        expected_type = _TYPE_MAP.get(spec.get("type", ""))
        if expected_type is not None:
            # bool e' una sottoclasse di int in Python: un booleano non deve
            # passare per un intero o un numero dichiarati come tali.
            if expected_type in (int, (int, float)) and isinstance(value, bool):
                errors.append(f"{field}: atteso {
                        spec.get('type')}, trovato boolean")
            elif not isinstance(value, expected_type):
                errors.append(f"{field}: atteso {
                        spec.get('type')}, trovato {
                        type(value).__name__}")
        minimum = spec.get("minimum")
        if (
            minimum is not None
            and isinstance(value, (int, float))
            and not isinstance(value, bool)
        ):
            if value < minimum:
                errors.append(f"{field}: {value} e' sotto il minimo {minimum}")
    return errors


def load_owner_profile(
    source_path: Path | str | None = None,
    dest_path: Path | str = DEFAULT_DEST_PATH,
) -> dict:
    """Il profilo del proprietario, copiandolo dalla fonte al primo avvio.

    Se `dest_path` esiste gia' viene riletto e rivalidato da li', senza
    toccare la fonte: gli avvii successivi non dipendono piu' da un percorso
    esterno che potrebbe non esserci piu'. Se manca sia la copia locale sia la
    fonte, l'errore lo dice chiaramente invece di far partire un default
    inventato (i criteri del proprietario non si indovinano).
    """
    dest = Path(dest_path)
    if dest.exists():
        try:
            data = json.loads(dest.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as error:
            raise ProfileValidationError(
                f"profilo locale illeggibile: {error}"
            ) from None
    else:
        source = Path(source_path) if source_path is not None else None
        if source is None or not source.exists():
            raise ProfileValidationError(
                "profilo del proprietario non trovato: manca sia "
                f"{dest} sia la fonte "
                f"{source or '(non indicata)'}; va scritto secondo "
                f"{SCHEMA_PATH.name} prima che il Local Setter possa usarlo"
            )
        try:
            data = json.loads(source.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as error:
            raise ProfileValidationError(
                f"fonte del profilo illeggibile: {error}"
            ) from None

    errors = validate_profile(data)
    if errors:
        raise ProfileValidationError(f"profilo del proprietario non valido secondo {
                SCHEMA_PATH.name}: " + "; ".join(errors))

    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return data
