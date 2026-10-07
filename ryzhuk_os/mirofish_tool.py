"""Safe HTTP adapter for an external MiroFish simulation service.

Ryzhuk OS does not vendor MiroFish. MiroFish is AGPL-3.0, so this integration
uses a clean API boundary and keeps the third-party service independently
deployable. The adapter exposes only bounded simulation operations and never
turns a simulation result into an autonomous product decision.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Mapping


class MiroFishError(RuntimeError):
    """MiroFish is unavailable or returned an invalid response."""


@dataclass(frozen=True)
class MiroFishConfig:
    base_url: str = "http://127.0.0.1:5001"
    api_key: str = ""
    timeout_seconds: float = 30.0
    max_rounds: int = 40

    @classmethod
    def from_environment(
        cls, environ: Mapping[str, str] | None = None
    ) -> "MiroFishConfig":
        env = dict(environ if environ is not None else os.environ)
        rounds = int(env.get("RYZHUK_MIROFISH_MAX_ROUNDS", "40"))
        if rounds < 1:
            raise ValueError("RYZHUK_MIROFISH_MAX_ROUNDS must be positive")
        return cls(
            base_url=env.get("MIROFISH_BASE_URL", cls.base_url).rstrip("/"),
            api_key=env.get("MIROFISH_API_KEY", ""),
            timeout_seconds=float(env.get("MIROFISH_TIMEOUT_SECONDS", "30")),
            max_rounds=rounds,
        )


@dataclass(frozen=True)
class MiroFishSimulation:
    simulation_id: str
    project_id: str
    graph_id: str
    status: str
    raw: Mapping[str, Any]


class MiroFishTool:
    """Bounded MiroFish client for agent scenario simulation."""

    tool_id = "mirofish"

    def __init__(
        self,
        config: MiroFishConfig | None = None,
        *,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self.config = config or MiroFishConfig.from_environment(environ)

    def create_simulation(
        self,
        *,
        project_id: str,
        graph_id: str,
        enable_twitter: bool = True,
        enable_reddit: bool = True,
    ) -> MiroFishSimulation:
        data = self._post(
            "/api/simulation/create",
            {
                "project_id": project_id,
                "graph_id": graph_id,
                "enable_twitter": enable_twitter,
                "enable_reddit": enable_reddit,
            },
        )
        return self._simulation(data)

    def start_simulation(
        self,
        *,
        simulation_id: str,
        platform: str = "parallel",
        max_rounds: int | None = None,
        enable_graph_memory_update: bool = False,
    ) -> Mapping[str, Any]:
        rounds = self.config.max_rounds if max_rounds is None else max_rounds
        if rounds < 1 or rounds > self.config.max_rounds:
            raise ValueError(
                f"max_rounds must be between 1 and {self.config.max_rounds}"
            )
        if platform not in {"twitter", "reddit", "parallel"}:
            raise ValueError("platform must be twitter, reddit or parallel")
        return self._post(
            "/api/simulation/start",
            {
                "simulation_id": simulation_id,
                "platform": platform,
                "max_rounds": rounds,
                "enable_graph_memory_update": enable_graph_memory_update,
            },
        )

    def simulation_status(self, simulation_id: str) -> Mapping[str, Any]:
        return self._get(f"/api/simulation/{simulation_id}")

    def list_simulations(self, project_id: str | None = None) -> Mapping[str, Any]:
        suffix = ""
        if project_id:
            suffix = "?project_id=" + urllib.parse.quote(project_id, safe="")
        return self._get("/api/simulation/list" + suffix)

    def generate_report(self, simulation_id: str) -> Mapping[str, Any]:
        return self._post(
            "/api/report/generate",
            {"simulation_id": simulation_id},
        )

    def _simulation(self, response: Mapping[str, Any]) -> MiroFishSimulation:
        if not response.get("success"):
            raise MiroFishError(str(response.get("error", "MiroFish request failed")))
        data = response.get("data")
        if not isinstance(data, Mapping):
            raise MiroFishError("MiroFish response has no data object")
        return MiroFishSimulation(
            simulation_id=str(data.get("simulation_id", "")),
            project_id=str(data.get("project_id", "")),
            graph_id=str(data.get("graph_id", "")),
            status=str(data.get("status", "")),
            raw=data,
        )

    def _get(self, path: str) -> Mapping[str, Any]:
        return self._request("GET", path, None)

    def _post(self, path: str, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        return self._request("POST", path, payload)

    def _request(
        self,
        method: str,
        path: str,
        payload: Mapping[str, Any] | None,
    ) -> Mapping[str, Any]:
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if self.config.api_key:
            headers["Authorization"] = "Bearer " + self.config.api_key
        request = urllib.request.Request(
            self.config.base_url + path,
            data=body,
            headers=headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(  # noqa: S310
                request, timeout=self.config.timeout_seconds
            ) as response:
                raw = response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")[:4000]
            raise MiroFishError(
                f"MiroFish HTTP {error.code}: {detail}"
            ) from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise MiroFishError(
                "MiroFish connection failed: " + str(error)
            ) from error
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as error:
            raise MiroFishError("MiroFish returned invalid JSON") from error
        if not isinstance(parsed, Mapping):
            raise MiroFishError("MiroFish response must be an object")
        return parsed


__all__ = ["MiroFishConfig", "MiroFishError", "MiroFishSimulation", "MiroFishTool"]
