"""L'Artifact Store: blob content-addressed con checksum e verifica (Task D5).

Ogni artefatto è indirizzato dal suo hash; una lettura verifica l'integrità e un
blob corrotto viene rilevato e rifiutato.
"""

from __future__ import annotations

import hashlib


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ArtifactStore:
    def __init__(self) -> None:
        self._blobs: dict[str, bytes] = {}

    def put(self, data: bytes) -> str:
        digest = content_hash(data)
        self._blobs[digest] = data
        return digest

    def get(self, digest: str) -> bytes:
        blob = self._blobs.get(digest)
        if blob is None:
            raise KeyError(digest)
        if content_hash(blob) != digest:
            raise ValueError("corrupted blob")
        return blob

    def verify(self, data: bytes, digest: str) -> bool:
        return content_hash(data) == digest

    def has(self, digest: str) -> bool:
        return digest in self._blobs
