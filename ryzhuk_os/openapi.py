"""OpenAPI: scoprire gli strumenti di un servizio dalla sua specifica.

MCP resta il modo principale di collegare strumenti, ma molti servizi espongono
solo una specifica OpenAPI (JSON). Da li' si ricava l'elenco delle operazioni,
con metodo, percorso e parametri, pronte per essere mostrate come strumenti.
"""

from __future__ import annotations

from . import safe_http

TIMEOUT = 10.0
HTTP_METHODS = ("get", "post", "put", "patch", "delete")


def parse(spec: dict) -> list[dict]:
    """Le operazioni di uno spec OpenAPI come descrittori di strumento."""
    if not isinstance(spec, dict):
        return []
    out: list[dict] = []
    for path, methods in (spec.get("paths") or {}).items():
        if not isinstance(methods, dict):
            continue
        for method, operation in methods.items():
            if method not in HTTP_METHODS or not isinstance(operation, dict):
                continue
            parameters = []
            for p in operation.get("parameters") or []:
                if isinstance(p, dict):
                    parameters.append(
                        {
                            "name": p.get("name"),
                            "in": p.get("in"),
                            "required": bool(p.get("required")),
                        }
                    )
            slug = (
                path.strip("/").replace("/", "_").replace("{", "").replace("}", "")
            ) or "root"
            out.append(
                {
                    "name": operation.get("operationId") or f"{method}_{slug}",
                    "description": (
                        (
                            operation.get("summary")
                            or operation.get("description")
                            or ""
                        ).strip()
                    ),
                    "method": method.upper(),
                    "path": path,
                    "parameters": parameters,
                }
            )
    return out


def fetch(url: str) -> dict:
    """Scarica lo spec OpenAPI da un indirizzo. Alza su errore."""
    response = safe_http.get(url, timeout=TIMEOUT, headers={"Accept": "application/json"})
    response.raise_for_status()
    return response.json()
