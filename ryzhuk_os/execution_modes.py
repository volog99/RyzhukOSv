"""Execution profiles for running RyzhukOS in multiple environments.

Profiles are additive: existing local/cloud components remain available. The profile
only declares where work is allowed to happen and which infrastructure may be used.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum


class ExecutionMode(str, Enum):
    LOCAL_API = "local_api"
    STAGING = "staging"
    PRODUCTION = "production"
    HYBRID = "hybrid"
    CLOUD = "cloud"


class ExecutionModeError(ValueError):
    pass


@dataclass(frozen=True)
class ExecutionProfile:
    mode: ExecutionMode
    allow_code_mutation: bool
    allow_code_execution: bool
    allow_production_deploy: bool
    cloud_enabled: bool
    api_agents: bool
    production_read_only: bool

    @classmethod
    def for_mode(cls, mode: ExecutionMode) -> "ExecutionProfile":
        if mode is ExecutionMode.LOCAL_API:
            return cls(mode, True, True, False, False, True, False)
        if mode is ExecutionMode.STAGING:
            return cls(mode, True, True, False, False, True, False)
        if mode is ExecutionMode.PRODUCTION:
            return cls(mode, False, False, False, False, True, True)
        if mode is ExecutionMode.HYBRID:
            return cls(mode, True, True, False, True, True, False)
        if mode is ExecutionMode.CLOUD:
            return cls(mode, True, True, False, True, True, False)
        raise ExecutionModeError(f"unsupported execution mode: {mode}")

    @classmethod
    def from_env(cls) -> "ExecutionProfile":
        raw = (
            os.getenv("RYZHUKOS_EXECUTION_MODE", ExecutionMode.LOCAL_API.value)
            .strip()
            .lower()
        )
        try:
            mode = ExecutionMode(raw)
        except ValueError as exc:
            raise ExecutionModeError(
                f"invalid RYZHUKOS_EXECUTION_MODE={raw!r}; "
                f"expected one of {[item.value for item in ExecutionMode]}"
            ) from exc
        return cls.for_mode(mode)

    def require_mutation(self) -> None:
        if not self.allow_code_mutation:
            raise ExecutionModeError(f"code mutation is disabled in {
                    self.mode.value} mode")

    def require_execution(self) -> None:
        if not self.allow_code_execution:
            raise ExecutionModeError(f"code execution is disabled in {
                    self.mode.value} mode")

    def require_production_deploy(self) -> None:
        if not self.allow_production_deploy:
            raise ExecutionModeError(
                "production deployment is never implicit; use the existing release gate "
                "and explicit deployment authorization"
            )

    @property
    def target(self) -> str:
        if self.mode is ExecutionMode.STAGING:
            return "staging"
        if self.mode is ExecutionMode.PRODUCTION:
            return "production"
        return "local_or_cloud"


def resolve_profile(mode: str | ExecutionMode | None = None) -> ExecutionProfile:
    if mode is None:
        return ExecutionProfile.from_env()
    if isinstance(mode, ExecutionMode):
        return ExecutionProfile.for_mode(mode)
    try:
        return ExecutionProfile.for_mode(ExecutionMode(mode.strip().lower()))
    except ValueError as exc:
        raise ExecutionModeError(f"unsupported execution mode: {
                mode!r}") from exc
