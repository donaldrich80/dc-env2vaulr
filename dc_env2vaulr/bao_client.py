"""OpenBao / HashiCorp Vault KV client."""

from __future__ import annotations

import hvac


class BaoClient:
    """
    Thin wrapper around :mod:`hvac` for writing secrets to an OpenBao
    (or Vault-compatible) KV engine.

    Parameters
    ----------
    url:
        Base URL of the OpenBao server (e.g. ``http://127.0.0.1:8200``).
    token:
        Authentication token.
    kv_mount:
        Mount point of the KV secrets engine (e.g. ``"secret"``).
    kv_version:
        KV engine version – ``1`` or ``2``.  Defaults to ``2``.
    root_path:
        Path template written beneath the mount.  The ``{service_name}``
        placeholder is substituted at write time.
        Example: ``"containers/{service_name}"``
    """

    def __init__(
        self,
        url: str,
        token: str,
        kv_mount: str = "secret",
        kv_version: int = 2,
        root_path: str = "containers/{service_name}",
    ) -> None:
        self.url = url
        self.token = token
        self.kv_mount = kv_mount
        self.kv_version = kv_version
        self.root_path = root_path
        self._client: hvac.Client | None = None

    # ── Connection ───────────────────────────────────────────────────────────

    def connect(self) -> None:
        """Create the hvac client and verify the token is valid."""
        self._client = hvac.Client(url=self.url, token=self.token)
        if not self._client.is_authenticated():
            raise ConnectionError(
                f"OpenBao authentication failed for URL {self.url!r}. "
                "Check OPENBAO_TOKEN in your .env file."
            )

    # ── Public API ───────────────────────────────────────────────────────────

    def resolve_path(self, service_name: str) -> str:
        """Return the KV path for *service_name* (without the mount prefix)."""
        return self.root_path.format(service_name=service_name)

    def full_path(self, service_name: str) -> str:
        """Human-readable full path including the mount point."""
        return f"{self.kv_mount}/{self.resolve_path(service_name)}"

    def export_vars(self, service_name: str, env_vars: dict[str, str]) -> str:
        """
        Write *env_vars* to OpenBao at the path derived from *service_name*.

        Returns the full path (mount + resolved path) that was written.

        Raises
        ------
        RuntimeError
            If the client is not connected.
        hvac.exceptions.VaultError
            On any server-side error.
        """
        if self._client is None:
            raise RuntimeError("Not connected – call connect() first")

        path = self.resolve_path(service_name)

        if self.kv_version == 2:
            self._client.secrets.kv.v2.create_or_update_secret(
                path=path,
                secret=env_vars,
                mount_point=self.kv_mount,
            )
        else:
            self._client.secrets.kv.v1.create_or_update_secret(
                path=path,
                secret=env_vars,
                mount_point=self.kv_mount,
            )

        return self.full_path(service_name)

    def read_vars(self, service_name: str) -> dict[str, str]:
        """Read back variables stored at *service_name*'s path (useful for dry-run preview)."""
        if self._client is None:
            raise RuntimeError("Not connected")

        path = self.resolve_path(service_name)

        try:
            if self.kv_version == 2:
                resp = self._client.secrets.kv.v2.read_secret_version(
                    path=path,
                    mount_point=self.kv_mount,
                    raise_on_deleted_version=True,
                )
                return resp["data"]["data"] or {}
            else:
                resp = self._client.secrets.kv.v1.read_secret(
                    path=path,
                    mount_point=self.kv_mount,
                )
                return resp["data"] or {}
        except hvac.exceptions.InvalidPath:
            return {}
