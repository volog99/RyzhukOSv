"""Telemetria: le tracce di Ryzhuk OS nel formato OTLP delle semantic GenAI.

Le tracce vivono gia' nella tabella `spans`, con l'albero modello → strumenti
che si vede nel pannello. Qui si traducono nel formato che capiscono i
collettori standard (Jaeger, Grafana Tempo, Langfuse via OTLP): un JSON
conforme a OTLP/JSON, con gli attributi `gen_ai.*` delle semantic conventions
OpenTelemetry. Niente SDK, niente protobuf: un dizionario e una POST.

    GET  /api/otel/traces          la conversione, per guardarla o scaricarla
    POST /api/otel/export          la invia a un endpoint (es. http://host:4318)
"""

from __future__ import annotations

import time

import httpx

SERVICE_NAME = "ryzhuk_os"

# OTLP span kind: 1 = interno, 3 = client.
KIND_INTERNAL = 1
KIND_CLIENT = 3

# OTLP status code: 1 = ok, 2 = errore.
STATUS_OK = 1
STATUS_ERROR = 2


def _hex(value: str, length: int) -> str:
    """Gli id del database sono esadecimali corti; OTLP li vuole a lunghezza fissa."""
    return (value or "").rjust(length, "0")[:length]


def _nanos(seconds: float) -> str:
    return str(int(seconds * 1_000_000_000))


def _attr(key: str, value) -> dict:
    """Un attributo OTLP col tipo giusto secondo il valore Python."""
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    return {"key": key, "value": {"stringValue": str(value)}}


def gen_ai_attributes(span: dict) -> list[dict]:
    """Gli attributi `gen_ai.*` che descrivono uno span di Ryzhuk OS.

    La radice di una traccia e' un agente che lavora; gli span `modello` sono
    le chiamate al modello; gli altri (`strumenti`, `comandi`, `codice`,
    `desktop`) sono strumenti eseguiti.
    """
    kind = span.get("kind")
    attrs: list[dict] = []
    # RFC-009 SS3.6 (T-018c1): ogni riga esportata porta un `rz.event.kind`
    # esplicito e valido (model_call|tool_call|memory_retrieval|policy_decision|
    # other), separato dal `gen_ai.operation.name` sotto — quello descrive
    # l'operazione OTLP, questo la categoria uniforme del modulo Observability.
    attrs.append(_attr("rz.event.kind", span.get("eventKind") or "other"))
    if span.get("riskLevel"):
        attrs.append(_attr("rz.event.risk_level", span["riskLevel"]))
    if kind == "traccia":
        attrs.append(_attr("gen_ai.operation.name", "invoke_agent"))
        if span.get("agentName"):
            attrs.append(_attr("gen_ai.agent.name", span["agentName"]))
        if span.get("agentId"):
            attrs.append(_attr("gen_ai.agent.id", span["agentId"]))
    elif kind == "modello":
        attrs.append(_attr("gen_ai.operation.name", "chat"))
        if span.get("model"):
            attrs.append(_attr("gen_ai.request.model", span["model"]))
        if span.get("tokensIn"):
            attrs.append(_attr("gen_ai.usage.input_tokens", span["tokensIn"]))
        if span.get("tokensOut"):
            attrs.append(_attr("gen_ai.usage.output_tokens", span["tokensOut"]))
        if span.get("costUsd"):
            attrs.append(_attr("gen_ai.usage.cost", span["costUsd"]))
        if span.get("ms"):
            attrs.append(_attr("gen_ai.latency_ms", span["ms"]))
        if span.get("error"):
            attrs.append(_attr("gen_ai.response.error", span["error"]))
    else:
        attrs.append(_attr("gen_ai.operation.name", "execute_tool"))
        if span.get("name"):
            attrs.append(_attr("tool.name", span["name"]))
        if span.get("error"):
            attrs.append(_attr("error.message", span["error"]))
    return attrs


def span_to_otlp(span: dict) -> dict:
    """Uno span interno nel dizionario OTLP/JSON corrispondente."""
    start = span.get("at") or time.time()
    end = start + (span.get("ms") or 0) / 1000.0
    has_parent = bool(span.get("parentId"))
    return {
        "traceId": _hex(span.get("traceId", ""), 32),
        "spanId": _hex(span.get("id", ""), 16),
        **({"parentSpanId": _hex(span["parentId"], 16)} if has_parent else {}),
        "name": span.get("name") or span.get("kind") or "span",
        "kind": KIND_CLIENT if span.get("kind") == "modello" else KIND_INTERNAL,
        "startTimeUnixNano": _nanos(start),
        "endTimeUnixNano": _nanos(end),
        "attributes": gen_ai_attributes(span),
        "status": {"code": STATUS_ERROR if span.get("error") else STATUS_OK},
    }


def build_otlp(store, limit: int = 50) -> dict:
    """L'intero storico recente come un payload OTLP/JSON (ResourceSpans)."""
    spans = []
    for trace in store.traces(limit):
        for span in store.spans_for_trace(trace["id"]):
            spans.append(span_to_otlp(span))
    return {
        "resourceSpans": [
            {
                "resource": {"attributes": [_attr("service.name", SERVICE_NAME)]},
                "scopeSpans": [
                    {
                        "scope": {"name": SERVICE_NAME},
                        "spans": spans,
                    }
                ],
            }
        ],
    }


def export(store, endpoint: str, limit: int = 50) -> dict:
    """Invia le tracce a un collettore OTLP/HTTP e riporta quante sono partite."""
    payload = build_otlp(store, limit)
    spans = payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
    url = endpoint.rstrip("/") + "/v1/traces"
    response = httpx.post(url, json=payload, timeout=30)
    response.raise_for_status()
    return {"sent": len(spans), "status": response.status_code, "endpoint": url}
