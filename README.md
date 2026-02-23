# dc-env2vaulr

Scan a remote server for `docker-compose` files via SSH, inspect every
service's environment variables, let you choose which ones to export through an
interactive TUI, and write the selected variables to an
[OpenBao](https://openbao.org/) (or Vault-compatible) KV secrets engine.

---

## Features

- **SSH scanning** – recursively walks a remote directory tree (configurable
  depth) and finds all compose files matching configurable glob patterns.
- **Full env resolution** – handles both `environment:` (dict and list forms)
  and `env_file:` references.
- **Interactive TUI** – hierarchical checkbox tree (compose file → service →
  variable) built with [Textual](https://textual.textualize.io/).  Toggle
  individual variables, entire services, or whole compose files.
- **OpenBao / Vault export** – writes to KV v1 or v2 with a configurable path
  template (e.g. `containers/{service_name}`).
- **Dry-run mode** – preview what _would_ be exported without touching OpenBao.
- **`--all` flag** – skip the TUI and export everything in one command.

---

## Requirements

- Python 3.11+
- SSH access to the remote host (key-based auth recommended)
- A running OpenBao / Vault instance with an enabled KV engine

---

## Installation

```bash
# Clone the repo and create a virtual environment
git clone https://github.com/donaldrich80/dc-env2vaulr.git
cd dc-env2vaulr
python -m venv .venv && source .venv/bin/activate

# Install the package (editable install for development)
pip install -e .
```

---

## Configuration

All settings are read from a `.env` file (defaults to `.env` in the current
directory).  Copy the example and fill in your values:

```bash
cp .env.example .env
$EDITOR .env
```

### Variables

| Variable | Default | Description |
|---|---|---|
| `SSH_HOST` | _(required)_ | Hostname or IP to connect to |
| `SSH_PORT` | `22` | SSH port |
| `SSH_USER` | _(required)_ | SSH username |
| `SSH_KEY_PATH` | — | Path to private key (preferred) |
| `SSH_PASSWORD` | — | Password (fallback if no key) |
| `SSH_SCAN_PATH` | `/` | Remote directory to start scanning |
| `SSH_TIMEOUT` | `30` | Connection timeout (seconds) |
| `COMPOSE_PATTERNS` | `docker-compose.yml,docker-compose.yaml` | Glob patterns (comma-separated) |
| `MAX_DEPTH` | `10` | Max recursion depth |
| `OPENBAO_URL` | `http://127.0.0.1:8200` | OpenBao server URL |
| `OPENBAO_TOKEN` | _(required)_ | Auth token |
| `OPENBAO_KV_MOUNT` | `secret` | KV engine mount point |
| `OPENBAO_ROOT_PATH` | `containers/{service_name}` | Path template (`{service_name}` substituted) |
| `OPENBAO_KV_VERSION` | `2` | KV engine version (1 or 2) |

---

## Usage

```
dc-env2vaulr [OPTIONS]

Options:
  --env-file PATH    Path to the .env configuration file.  [default: .env]
  --dry-run          Show what would be exported without writing to OpenBao.
  --all              Skip the interactive TUI and export all variables.
  --scan-path TEXT   Override SSH_SCAN_PATH from the .env file.
  -h, --help         Show this message and exit.
```

### Interactive TUI

```
dc-env2vaulr
```

Opens the selector after scanning.  Keyboard shortcuts:

| Key | Action |
|---|---|
| `↑` / `↓` | Move cursor |
| `Space` | Toggle selected node (and all children) |
| `a` | Select all |
| `d` | Deselect all |
| `e` | Export selected and exit |
| `q` | Quit without exporting |

Click any node in the tree to toggle it.

### Export everything (no TUI)

```bash
dc-env2vaulr --all
```

### Preview without writing

```bash
dc-env2vaulr --dry-run
```

### Use a different config file

```bash
dc-env2vaulr --env-file /etc/dc-env2vaulr/prod.env
```

### Scan a specific path

```bash
dc-env2vaulr --scan-path /home/deploy/apps
```

---

## Path template

The `OPENBAO_ROOT_PATH` setting controls where secrets land in OpenBao.
`{service_name}` is replaced with the docker-compose service name.

| Template | Service | Resulting path |
|---|---|---|
| `containers/{service_name}` | `web` | `secret/containers/web` |
| `docker/{service_name}/env` | `redis` | `secret/docker/redis/env` |
| `{service_name}` | `db` | `secret/db` |

If two compose files define a service with the same name, their variables are
**merged** into a single OpenBao path (later file wins on conflicts).

---

## Development

```bash
pip install -e ".[dev]"   # if dev extras are defined
```

Project layout:

```
dc_env2vaulr/
├── cli.py           # Click CLI entry point
├── config.py        # Pydantic-settings config (loaded from .env)
├── ssh_scanner.py   # Paramiko SSH/SFTP scanner
├── compose_parser.py# Docker-compose YAML parser
├── bao_client.py    # OpenBao/Vault hvac client
└── tui.py           # Textual interactive TUI
```
