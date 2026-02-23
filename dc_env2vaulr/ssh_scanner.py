"""SSH/SFTP-based remote filesystem scanner."""

from __future__ import annotations

import fnmatch
import stat
from typing import Generator, Iterator, Optional

import paramiko


class SSHScanner:
    """Connect to a remote host via SSH and walk directories for compose files."""

    def __init__(
        self,
        host: str,
        port: int = 22,
        user: str = "root",
        key_path: Optional[str] = None,
        password: Optional[str] = None,
        timeout: int = 30,
    ) -> None:
        self.host = host
        self.port = port
        self.user = user
        self.key_path = key_path
        self.password = password
        self.timeout = timeout
        self._client: Optional[paramiko.SSHClient] = None
        self._sftp: Optional[paramiko.SFTPClient] = None

    # ── Connection lifecycle ─────────────────────────────────────────────────

    def connect(self) -> None:
        """Open SSH + SFTP connections."""
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        connect_kwargs: dict = {
            "hostname": self.host,
            "port": self.port,
            "username": self.user,
            "timeout": self.timeout,
        }

        if self.key_path:
            connect_kwargs["key_filename"] = self.key_path
        elif self.password:
            connect_kwargs["password"] = self.password

        client.connect(**connect_kwargs)
        self._client = client
        self._sftp = client.open_sftp()

    def disconnect(self) -> None:
        """Close open connections."""
        if self._sftp:
            try:
                self._sftp.close()
            except Exception:
                pass
        if self._client:
            try:
                self._client.close()
            except Exception:
                pass

    def __enter__(self) -> "SSHScanner":
        self.connect()
        return self

    def __exit__(self, *_: object) -> None:
        self.disconnect()

    # ── Public API ───────────────────────────────────────────────────────────

    def find_compose_files(
        self,
        root_path: str,
        patterns: list[str],
        max_depth: int = 10,
    ) -> Generator[tuple[str, str], None, None]:
        """
        Walk *root_path* recursively on the remote host.

        Yields ``(remote_path, file_content)`` tuples for every file whose
        name matches one of the given glob *patterns*.
        """
        assert self._sftp is not None, "Not connected – call connect() first"
        yield from self._walk(root_path, patterns, max_depth, 0)

    def read_file(self, remote_path: str) -> Optional[str]:
        """Return the UTF-8 contents of a remote file, or ``None`` on error."""
        assert self._sftp is not None, "Not connected"
        try:
            with self._sftp.open(remote_path) as fh:
                return fh.read().decode("utf-8", errors="replace")
        except Exception:
            return None

    # ── Private helpers ──────────────────────────────────────────────────────

    def _walk(
        self,
        path: str,
        patterns: list[str],
        max_depth: int,
        depth: int,
    ) -> Iterator[tuple[str, str]]:
        if depth > max_depth:
            return

        assert self._sftp is not None
        try:
            entries = self._sftp.listdir_attr(path)
        except (PermissionError, IOError, OSError):
            return

        for entry in sorted(entries, key=lambda e: e.filename):
            if entry.filename.startswith("."):
                # Skip hidden directories (e.g. .git) to speed up scan
                continue

            entry_path = f"{path.rstrip('/')}/{entry.filename}"

            if entry.st_mode is not None and stat.S_ISDIR(entry.st_mode):
                yield from self._walk(entry_path, patterns, max_depth, depth + 1)

            elif entry.st_mode is not None and stat.S_ISREG(entry.st_mode):
                for pattern in patterns:
                    if fnmatch.fnmatch(entry.filename, pattern):
                        content = self.read_file(entry_path)
                        if content is not None:
                            yield (entry_path, content)
                        break  # don't match the same file twice
