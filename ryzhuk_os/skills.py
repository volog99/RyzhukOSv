"""Le skill: procedure riusabili che un agente carica quando servono.

Una skill e' una cartella con un `SKILL.md`: frontespizio (`name`, `description`)
e un corpo con le istruzioni. L'agente vede sempre l'elenco (nome + descrizione,
costa poco) e riceve il corpo intero solo quando la skill c'entra con il lavoro
in corso. E' la conoscenza procedurale che trasforma un agente generico in uno
specialista.

Le skill vivono come file sotto `data/skills/`: si scrivono a mano o con
l'editor dei file, niente database, niente rete.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "data" / "skills"

FRONT = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.S)


def parse_skill(text: str) -> dict | None:
    """Uno SKILL.md ridotto a nome, descrizione, dipendenze e corpo."""
    match = FRONT.match((text or "").lstrip("\ufeff"))
    if not match:
        return None
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    if not meta.get("name"):
        return None
    return {
        "name": meta["name"],
        "description": meta.get("description", ""),
        "requires": _split_requires(meta.get("requires", "")),
        "body": match.group(2).strip(),
    }


def _split_requires(value: str) -> list[str]:
    """La lista di skill richieste, separate da virgole."""
    return [word.strip() for word in (value or "").split(",") if word.strip()]


def missing_dependencies(skill: dict, root: Path = ROOT) -> list[str]:
    """Le skill richieste che non sono installate: vuoto significa installabile."""
    installed = {installed["name"] for installed in list_skills(root)}
    return [
        required for required in skill.get("requires", []) if required not in installed
    ]


def list_skills(root: Path = ROOT) -> list[dict]:
    """Le skill installate, in ordine alfabetico."""
    out: list[dict] = []
    if not root.exists():
        return out
    for folder in sorted(root.iterdir()):
        file = folder / "SKILL.md"
        if not file.is_file():
            continue
        try:
            skill = parse_skill(file.read_text(encoding="utf-8"))
        except OSError:
            continue
        if skill:
            skill["path"] = str(file)
            out.append(skill)
    return out


def brief(root: Path = ROOT) -> str:
    """L'elenco leggero: solo nome e descrizione, sempre nel contesto."""
    found = list_skills(root)
    if not found:
        return ""
    lines = ["SKILL DISPONIBILI (procedure riusabili):"]
    for skill in found:
        lines.append(f"- {skill['name']}: {skill['description'][:160]}")
    return "\n".join(lines)


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2}


def context_for(query: str, k: int = 3, root: Path = ROOT) -> str:
    """I corpi delle skill che c'entrano con la domanda, o stringa vuota."""
    found = list_skills(root)
    if not found:
        return ""
    wanted = _words(query)
    scored: list[tuple[int, dict]] = []
    for skill in found:
        haystack = f"{skill['name']} {skill['description']}".lower()
        score = sum(1 for w in wanted if w in haystack)
        if score:
            scored.append((score, skill))
    scored.sort(key=lambda pair: -pair[0])
    if not scored:
        return ""
    lines = ["SKILL (istruzioni da seguire per questo lavoro):"]
    for _score, skill in scored[:k]:
        lines.append(f"--- {skill['name']} ---\n{skill['body'][:2000]}")
    return "\n\n".join(lines)


def _safe(name: str) -> str:
    return re.sub(r"[^\w\-]+", "-", (name or "").strip()).strip("-")


def save_skill(
    name: str, description: str, body: str, root: Path = ROOT, requires=()
) -> dict:
    """Scrive (o sostituisce) una skill. Il nome diventa la cartella."""
    name = _safe(name)
    if not name:
        raise ValueError("nome della skill mancante")
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    requires_line = f"requires: {', '.join(requires)}\n" if requires else ""
    text = (
        f"---\nname: {name}\ndescription: {description.strip()}\n"
        f"{requires_line}---\n\n{body.strip()}\n"
    )
    (folder / "SKILL.md").write_text(text, encoding="utf-8")
    return {"name": name, "description": description.strip()}


def delete_skill(name: str, root: Path = ROOT) -> bool:
    folder = root / _safe(name)
    if not (folder / "SKILL.md").is_file():
        return False
    shutil.rmtree(folder, ignore_errors=True)
    return True
