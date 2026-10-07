"""I collector tipizzati e il gateway di redazione (Task D4).

I contenuti passano dal gateway prima della persistenza: segreti, PII e
contenuti vietati producono un evento solo-metadati (nessun contenuto durevole).
L'audio grezzo è disattivato per default.
"""

from __future__ import annotations

from ryzhuk_os.guardrails import blocked, leaked_secrets, redact

COLLECTOR_KINDS = (
    "voice",
    "chat",
    "model",
    "memory",
    "tool",
    "file",
    "git",
    "terminal",
    "browser",
    "network",
    "system",
    "office",
    "governor",
    "gpu",
    "experiment",
    "ui",
)


class RedactionGateway:
    def __init__(self, secrets: dict | None = None) -> None:
        self.secrets = secrets or {}

    def classify(self, text: str) -> dict:
        scrubbed = redact(text)
        blocked_items = blocked(text)
        leaked = leaked_secrets({"text": text}, self.secrets)
        return {
            "scrubbed": scrubbed,
            "blocked": blocked_items,
            "leaked": list(leaked),
            "metadata_only": bool(blocked_items) or bool(leaked),
        }


class Collector:
    def __init__(
        self,
        kind: str,
        gateway: RedactionGateway | None = None,
        raw_audio: bool = False,
    ) -> None:
        if kind not in COLLECTOR_KINDS:
            raise ValueError("unknown collector kind: " + kind)
        self.kind = kind
        self.gateway = gateway or RedactionGateway()
        self.raw_audio = raw_audio

    def collect(self, text: str, **links) -> dict:
        result = self.gateway.classify(text)
        metadata_only = result["metadata_only"] or (
            self.kind == "voice" and not self.raw_audio
        )
        return {
            "kind": self.kind,
            "metadata_only": metadata_only,
            "content": "" if metadata_only else result["scrubbed"],
            "blocked": result["blocked"],
            **links,
        }
