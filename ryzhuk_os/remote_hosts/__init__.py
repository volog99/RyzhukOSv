"""Host SSH governati: identità, quarantine e config lossless."""

from __future__ import annotations

from dataclasses import dataclass, replace

from ryzhuk_os.contracts.common import ContractValidationError, require_text


@dataclass(frozen=True)
class RemoteHostProfile:
    id: str
    hostname: str
    host_key: str = ""
    state: str = "new"
    group: str = ""

    def __post_init__(self) -> None:
        require_text("host id", self.id)
        require_text("hostname", self.hostname)
        if self.state not in {"new", "trusted", "quarantined"}:
            raise ContractValidationError("unknown host state")


class RemoteHostRegistry:
    def __init__(self) -> None:
        self._profiles: dict[str, RemoteHostProfile] = {}

    def trust(self, profile: RemoteHostProfile, host_key: str) -> RemoteHostProfile:
        existing = self._profiles.get(profile.id)
        if existing and existing.host_key and existing.host_key != host_key:
            quarantined = replace(existing, state="quarantined")
            self._profiles[profile.id] = quarantined
            return quarantined
        trusted = replace(profile, host_key=host_key, state="trusted")
        self._profiles[profile.id] = trusted
        return trusted

    def profiles(self) -> tuple[RemoteHostProfile, ...]:
        return tuple(self._profiles.values())


class SshConfig:
    """Parser minimo che conserva righe/commenti sconosciuti byte per byte."""

    def __init__(self, text: str) -> None:
        self.lines = text.splitlines(keepends=True)

    def render(self) -> str:
        return "".join(self.lines)

    def preview_option(self, host: str, key: str, value: str) -> str:
        if not host or not key or "\n" in value or "\r" in value:
            raise ContractValidationError("unsafe SSH configuration patch")
        output, in_host, patched = [], False, False
        for line in self.lines:
            stripped = line.strip()
            if stripped.lower().startswith("host "):
                if in_host and not patched:
                    output.append(f"    {key} {value}\n")
                    patched = True
                in_host = host in stripped.split()[1:]
            if (
                in_host
                and stripped
                and not stripped.startswith("#")
                and stripped.split(maxsplit=1)[0].lower() == key.lower()
            ):
                output.append(f"    {key} {value}\n")
                patched = True
            else:
                output.append(line)
        if in_host and not patched:
            output.append(f"    {key} {value}\n")
        if not any(
            line.strip().lower().startswith("host ") and host in line.split()[1:]
            for line in self.lines
        ):
            output.extend([f"Host {host}\n", f"    {key} {value}\n"])
        return "".join(output)
