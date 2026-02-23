"""Configuration loaded from .env via pydantic-settings."""

from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── SSH ──────────────────────────────────────────────────────────────────
    ssh_host: str
    ssh_port: int = 22
    ssh_user: str
    # Provide either a key path or a password (key preferred)
    ssh_key_path: Optional[str] = None
    ssh_password: Optional[str] = None
    # Remote directory to start scanning from
    ssh_scan_path: str = "/"
    ssh_timeout: int = 30

    # ── OpenBao ──────────────────────────────────────────────────────────────
    openbao_url: str = "http://127.0.0.1:8200"
    openbao_token: str
    # KV secrets engine mount point (e.g. "secret")
    openbao_kv_mount: str = "secret"
    # Path template for each service; {service_name} is substituted at runtime
    # e.g. "containers/{service_name}" → secret/containers/myapp
    openbao_root_path: str = "containers/{service_name}"
    # KV engine version: 1 or 2
    openbao_kv_version: int = 2

    # ── Scanning ─────────────────────────────────────────────────────────────
    # Comma-separated glob patterns for compose files
    compose_patterns: str = "docker-compose.yml,docker-compose.yaml"
    # Maximum directory recursion depth
    max_depth: int = 10
