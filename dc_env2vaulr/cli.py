"""CLI entry point for dc-env2vaulr."""

from __future__ import annotations

import sys
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from .bao_client import BaoClient
from .compose_parser import ComposeParser, ServiceEnvData
from .config import Settings
from .ssh_scanner import SSHScanner
from .tui import EnvSelectorApp

console = Console()


# ── CLI definition ────────────────────────────────────────────────────────────


@click.command(context_settings={"help_option_names": ["-h", "--help"]})
@click.option(
    "--env-file",
    default=".env",
    show_default=True,
    type=click.Path(dir_okay=False),
    help="Path to the .env configuration file.",
)
@click.option(
    "--dry-run",
    is_flag=True,
    default=False,
    help="Show what would be exported without writing to OpenBao.",
)
@click.option(
    "--all",
    "select_all",
    is_flag=True,
    default=False,
    help="Skip the interactive TUI and export all discovered variables.",
)
@click.option(
    "--scan-path",
    default=None,
    help="Override SSH_SCAN_PATH from the .env file.",
)
def main(
    env_file: str,
    dry_run: bool,
    select_all: bool,
    scan_path: str | None,
) -> None:
    """Scan docker-compose files via SSH and export env vars to OpenBao.

    \b
    Workflow:
      1. Read config from .env (or --env-file)
      2. SSH into the remote host and locate docker-compose files
      3. Parse environment variables from each service
      4. Show an interactive TUI to choose which vars to export
      5. Write selected vars to OpenBao at the configured KV path
    """

    # ── Load configuration ────────────────────────────────────────────────

    env_path = Path(env_file)
    if not env_path.exists():
        console.print(
            f"[red]Config file not found:[/red] {env_file}\n"
            "Copy [bold].env.example[/bold] to [bold].env[/bold] and fill in your values."
        )
        sys.exit(1)

    try:
        settings = Settings(_env_file=str(env_path))
    except Exception as exc:
        console.print(f"[red]Configuration error:[/red] {exc}")
        sys.exit(1)

    effective_scan_path = scan_path or settings.ssh_scan_path

    # ── SSH scan ──────────────────────────────────────────────────────────

    patterns = [p.strip() for p in settings.compose_patterns.split(",") if p.strip()]

    scanner = SSHScanner(
        host=settings.ssh_host,
        port=settings.ssh_port,
        user=settings.ssh_user,
        key_path=settings.ssh_key_path,
        password=settings.ssh_password,
        timeout=settings.ssh_timeout,
    )

    console.print(
        f"Connecting to [bold]{settings.ssh_user}@{settings.ssh_host}:{settings.ssh_port}[/bold] …"
    )
    try:
        scanner.connect()
    except Exception as exc:
        console.print(f"[red]SSH connection failed:[/red] {exc}")
        sys.exit(1)

    all_services: list[ServiceEnvData] = []

    with scanner:
        parser = ComposeParser(file_reader=scanner.read_file)

        console.print(
            f"Scanning [bold]{effective_scan_path}[/bold] "
            f"(depth ≤ {settings.max_depth}, patterns: {', '.join(patterns)}) …"
        )

        compose_files = list(
            scanner.find_compose_files(effective_scan_path, patterns, settings.max_depth)
        )

        if not compose_files:
            console.print("[yellow]No docker-compose files found.[/yellow]")
            sys.exit(0)

        console.print(f"Found [green]{len(compose_files)}[/green] compose file(s)")

        for compose_path, content in compose_files:
            services = parser.parse(compose_path, content)
            all_services.extend(services)

    if not all_services:
        console.print(
            "[yellow]No services with environment variables found.[/yellow]"
        )
        sys.exit(0)

    total_vars = sum(len(s.env_vars) for s in all_services)
    console.print(
        f"Found [green]{len(all_services)}[/green] service(s) with "
        f"[green]{total_vars}[/green] environment variable(s)\n"
    )

    # ── Variable selection ────────────────────────────────────────────────

    if select_all:
        selected: dict[tuple[str, str], dict[str, str]] = {}
        for svc in all_services:
            key = (svc.compose_path, svc.service_name)
            selected.setdefault(key, {}).update(svc.env_vars)
    else:
        app = EnvSelectorApp(all_services)
        selected = app.run()  # type: ignore[assignment]

        if selected is None:
            console.print("Export cancelled.")
            sys.exit(0)

    if not selected:
        console.print("[yellow]No variables selected.[/yellow]")
        sys.exit(0)

    # ── Build per-service export batches ──────────────────────────────────
    # Services with the same name across different compose files are merged
    # into a single OpenBao path (the path template is based on service_name).

    by_service: dict[str, dict[str, str]] = {}
    for (_, service_name), vars_dict in selected.items():
        by_service.setdefault(service_name, {}).update(vars_dict)

    # ── Preview table ─────────────────────────────────────────────────────

    bao = BaoClient(
        url=settings.openbao_url,
        token=settings.openbao_token,
        kv_mount=settings.openbao_kv_mount,
        kv_version=settings.openbao_kv_version,
        root_path=settings.openbao_root_path,
    )

    table = Table(
        title="Variables to export",
        show_lines=True,
        header_style="bold cyan",
    )
    table.add_column("Service", style="cyan", no_wrap=True)
    table.add_column("Variable", style="green", no_wrap=True)
    table.add_column("OpenBao path", style="yellow")

    for service_name, vars_dict in by_service.items():
        path = bao.full_path(service_name)
        first = True
        for var_name in vars_dict:
            table.add_row(
                service_name if first else "",
                var_name,
                path if first else "",
            )
            first = False

    console.print(table)

    if dry_run:
        console.print("\n[yellow]Dry run – nothing written to OpenBao.[/yellow]")
        sys.exit(0)

    # ── Connect to OpenBao ────────────────────────────────────────────────

    console.print(f"\nConnecting to OpenBao at [bold]{settings.openbao_url}[/bold] …")
    try:
        bao.connect()
    except ConnectionError as exc:
        console.print(f"[red]OpenBao connection error:[/red] {exc}")
        sys.exit(1)
    except Exception as exc:
        console.print(f"[red]Unexpected error connecting to OpenBao:[/red] {exc}")
        sys.exit(1)

    # ── Export ────────────────────────────────────────────────────────────

    errors: list[tuple[str, str]] = []

    for service_name, vars_dict in by_service.items():
        try:
            exported_path = bao.export_vars(service_name, vars_dict)
            console.print(
                f"  [green]✓[/green] [cyan]{service_name}[/cyan] → [yellow]{exported_path}[/yellow] "
                f"({len(vars_dict)} var{'s' if len(vars_dict) != 1 else ''})"
            )
        except Exception as exc:
            errors.append((service_name, str(exc)))
            console.print(f"  [red]✗[/red] [cyan]{service_name}[/cyan]: {exc}")

    if errors:
        console.print(
            f"\n[red]Export completed with {len(errors)} error(s).[/red]"
        )
        sys.exit(1)
    else:
        console.print(
            f"\n[green]All {sum(len(v) for v in by_service.values())} variable(s) "
            f"exported successfully![/green]"
        )
