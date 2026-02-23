"""Parse docker-compose files and extract per-service environment variables."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Callable, Optional

import yaml


@dataclass
class ServiceEnvData:
    """Environment variables belonging to a single docker-compose service."""

    compose_path: str
    service_name: str
    env_vars: dict[str, str] = field(default_factory=dict)

    def __repr__(self) -> str:
        return (
            f"ServiceEnvData(service={self.service_name!r}, "
            f"vars={len(self.env_vars)}, file={self.compose_path!r})"
        )


class ComposeParser:
    """
    Parse one or more docker-compose YAML files and return
    :class:`ServiceEnvData` objects for every service that has env vars.

    Parameters
    ----------
    file_reader:
        Optional callable ``(remote_path: str) -> str | None`` used to read
        ``env_file`` references.  When *None*, ``env_file`` entries are skipped.
    """

    def __init__(
        self,
        file_reader: Optional[Callable[[str], Optional[str]]] = None,
    ) -> None:
        self.file_reader = file_reader

    # ── Public API ───────────────────────────────────────────────────────────

    def parse(self, compose_path: str, content: str) -> list[ServiceEnvData]:
        """
        Parse *content* (the text of a docker-compose file at *compose_path*)
        and return one :class:`ServiceEnvData` per service that has at least
        one environment variable.
        """
        try:
            data = yaml.safe_load(content)
        except yaml.YAMLError:
            return []

        if not isinstance(data, dict):
            return []

        services = data.get("services")
        if not isinstance(services, dict):
            return []

        compose_dir = str(PurePosixPath(compose_path).parent)
        results: list[ServiceEnvData] = []

        for service_name, service_cfg in services.items():
            if not isinstance(service_cfg, dict):
                continue

            env_vars = self._extract_env(service_cfg, compose_dir)
            if env_vars:
                results.append(
                    ServiceEnvData(
                        compose_path=compose_path,
                        service_name=str(service_name),
                        env_vars=env_vars,
                    )
                )

        return results

    # ── Private helpers ──────────────────────────────────────────────────────

    def _extract_env(
        self, service_cfg: dict, compose_dir: str
    ) -> dict[str, str]:
        """Merge env_file and environment sections for a single service."""
        env_vars: dict[str, str] = {}

        # 1. env_file entries (lower precedence)
        env_file_section = service_cfg.get("env_file")
        if env_file_section and self.file_reader:
            for ef_path in self._normalise_str_or_list(env_file_section):
                # Resolve relative paths against the compose file's directory
                if not ef_path.startswith("/"):
                    ef_path = f"{compose_dir}/{ef_path}"
                content = self.file_reader(ef_path)
                if content:
                    env_vars.update(self._parse_dotenv(content))

        # 2. environment section (higher precedence)
        environment = service_cfg.get("environment")
        if isinstance(environment, dict):
            for k, v in environment.items():
                env_vars[str(k)] = str(v) if v is not None else ""
        elif isinstance(environment, list):
            for item in environment:
                item = str(item).strip()
                if "=" in item:
                    k, v = item.split("=", 1)
                    env_vars[k.strip()] = v.strip()
                else:
                    # Bare variable name – value comes from the host at runtime
                    env_vars[item] = ""

        return env_vars

    @staticmethod
    def _normalise_str_or_list(value: object) -> list[str]:
        if isinstance(value, str):
            return [value]
        if isinstance(value, list):
            return [str(v) for v in value]
        return []

    @staticmethod
    def _parse_dotenv(content: str) -> dict[str, str]:
        """Parse a .env file into a ``{key: value}`` dict."""
        result: dict[str, str] = {}
        for raw_line in content.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            # Strip optional "export " prefix
            if line.startswith("export "):
                line = line[7:].lstrip()
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            # Strip surrounding quotes
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                value = value[1:-1]
            if key:
                result[key] = value
        return result
