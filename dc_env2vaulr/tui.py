"""Textual TUI for selecting environment variables to export to OpenBao."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Footer, Header, Label, Static, Tree
from textual.widgets.tree import TreeNode

from .compose_parser import ServiceEnvData

# ── Node metadata ────────────────────────────────────────────────────────────


@dataclass
class NodeMeta:
    """Attached to every TreeNode as its ``data`` attribute."""

    kind: str  # "compose" | "service" | "var"
    compose_path: str = ""
    service_name: str = ""
    var_name: str = ""
    var_value: str = ""


# ── Selection helpers ─────────────────────────────────────────────────────────

_CHECK = "☑"  # fully selected
_PART = "◐"   # partially selected (service / compose level)
_EMPTY = "☐"  # not selected


def _icon(state: str) -> str:
    return {
        "all": _CHECK,
        "partial": _PART,
        "none": _EMPTY,
    }.get(state, _EMPTY)


# ── Textual App ───────────────────────────────────────────────────────────────


class EnvSelectorApp(App[Optional[dict[tuple[str, str], dict[str, str]]]]):
    """
    Interactive TUI for selecting which env vars to export.

    Returns
    -------
    None
        When the user quits without exporting.
    dict[tuple[compose_path, service_name], dict[var_name, var_value]]
        When the user confirms the export.
    """

    TITLE = "Docker Compose → OpenBao Exporter"
    SUB_TITLE = "Select variables to export, then press Export"

    CSS = """
    Screen {
        background: $surface;
    }

    #tree-container {
        height: 1fr;
        border: solid $accent;
        padding: 0 1;
    }

    Tree {
        height: 1fr;
    }

    #status-bar {
        height: 1;
        padding: 0 1;
        color: $text-muted;
        background: $panel;
    }

    #controls {
        height: 3;
        align: center middle;
        background: $panel;
    }

    Button {
        margin: 0 1;
    }

    #btn-export {
        min-width: 18;
    }
    """

    BINDINGS = [
        Binding("space", "toggle_node", "Toggle", show=True),
        Binding("a", "select_all", "Select All", show=True),
        Binding("d", "deselect_all", "Deselect All", show=True),
        Binding("e", "do_export", "Export", show=True),
        Binding("q", "quit_app", "Quit", show=True, priority=True),
    ]

    def __init__(self, env_data: list[ServiceEnvData]) -> None:
        super().__init__()
        self.env_data = env_data

        # Canonical key: (compose_path, service_name, var_name)
        self.selected: set[tuple[str, str, str]] = {
            (svc.compose_path, svc.service_name, var_name)
            for svc in env_data
            for var_name in svc.env_vars
        }

        # Fast lookup: node key → TreeNode (populated in on_mount)
        self._nodes: dict[tuple, TreeNode] = {}

    # ── Layout ───────────────────────────────────────────────────────────────

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="tree-container"):
            yield Tree("Compose Files", id="env-tree")
        yield Static(self._status_text(), id="status-bar")
        with Horizontal(id="controls"):
            yield Button("Select All [a]", id="btn-select-all")
            yield Button("Deselect All [d]", id="btn-deselect-all")
            yield Button("Export Selected [e]", id="btn-export", variant="success")
            yield Button("Quit [q]", id="btn-quit", variant="error")
        yield Footer()

    def on_mount(self) -> None:
        tree: Tree = self.query_one("#env-tree", Tree)
        tree.root.expand()
        self._build_tree(tree)

    # ── Tree construction ─────────────────────────────────────────────────────

    def _build_tree(self, tree: Tree) -> None:
        # Group services by compose file path (preserving order)
        by_compose: dict[str, list[ServiceEnvData]] = {}
        for svc in self.env_data:
            by_compose.setdefault(svc.compose_path, []).append(svc)

        for compose_path, services in by_compose.items():
            compose_node = tree.root.add(
                self._compose_label(compose_path),
                data=NodeMeta(kind="compose", compose_path=compose_path),
            )
            compose_node.expand()
            self._nodes[("compose", compose_path)] = compose_node

            for svc in services:
                svc_node = compose_node.add(
                    self._service_label(svc.compose_path, svc.service_name),
                    data=NodeMeta(
                        kind="service",
                        compose_path=svc.compose_path,
                        service_name=svc.service_name,
                    ),
                )
                svc_node.expand()
                self._nodes[("service", svc.compose_path, svc.service_name)] = svc_node

                for var_name, var_value in svc.env_vars.items():
                    leaf = svc_node.add_leaf(
                        self._var_label(
                            svc.compose_path, svc.service_name, var_name, var_value
                        ),
                        data=NodeMeta(
                            kind="var",
                            compose_path=svc.compose_path,
                            service_name=svc.service_name,
                            var_name=var_name,
                            var_value=var_value,
                        ),
                    )
                    self._nodes[
                        ("var", svc.compose_path, svc.service_name, var_name)
                    ] = leaf

    # ── Label builders ────────────────────────────────────────────────────────

    def _var_label(
        self,
        compose_path: str,
        service_name: str,
        var_name: str,
        var_value: str,
    ) -> str:
        icon = _CHECK if (compose_path, service_name, var_name) in self.selected else _EMPTY
        display = f"{var_name}={var_value[:60]}{'…' if len(var_value) > 60 else ''}"
        return f"{icon} {display}"

    def _service_label(self, compose_path: str, service_name: str) -> str:
        state = self._service_state(compose_path, service_name)
        return f"{_icon(state)} {service_name}"

    def _compose_label(self, compose_path: str) -> str:
        state = self._compose_state(compose_path)
        return f"{_icon(state)} {compose_path}"

    # ── State queries ─────────────────────────────────────────────────────────

    def _service_state(self, compose_path: str, service_name: str) -> str:
        svc = next(
            (s for s in self.env_data
             if s.compose_path == compose_path and s.service_name == service_name),
            None,
        )
        if not svc or not svc.env_vars:
            return "none"
        keys = [(compose_path, service_name, k) for k in svc.env_vars]
        n = sum(1 for k in keys if k in self.selected)
        if n == len(keys):
            return "all"
        if n == 0:
            return "none"
        return "partial"

    def _compose_state(self, compose_path: str) -> str:
        keys = [
            (svc.compose_path, svc.service_name, var_name)
            for svc in self.env_data
            if svc.compose_path == compose_path
            for var_name in svc.env_vars
        ]
        if not keys:
            return "none"
        n = sum(1 for k in keys if k in self.selected)
        if n == len(keys):
            return "all"
        if n == 0:
            return "none"
        return "partial"

    # ── Label refresh ─────────────────────────────────────────────────────────

    def _refresh_labels(self) -> None:
        """Rebuild all node labels to reflect the current selection."""
        for svc in self.env_data:
            for var_name, var_value in svc.env_vars.items():
                node = self._nodes.get(
                    ("var", svc.compose_path, svc.service_name, var_name)
                )
                if node:
                    node.label = self._var_label(
                        svc.compose_path, svc.service_name, var_name, var_value
                    )

            svc_node = self._nodes.get(
                ("service", svc.compose_path, svc.service_name)
            )
            if svc_node:
                svc_node.label = self._service_label(
                    svc.compose_path, svc.service_name
                )

        for compose_path in {svc.compose_path for svc in self.env_data}:
            node = self._nodes.get(("compose", compose_path))
            if node:
                node.label = self._compose_label(compose_path)

        self.query_one("#status-bar", Static).update(self._status_text())

    # ── Toggle logic ──────────────────────────────────────────────────────────

    def _toggle_node(self, node: TreeNode) -> None:
        meta: Optional[NodeMeta] = node.data
        if meta is None:
            return

        if meta.kind == "var":
            key = (meta.compose_path, meta.service_name, meta.var_name)
            if key in self.selected:
                self.selected.discard(key)
            else:
                self.selected.add(key)

        elif meta.kind == "service":
            state = self._service_state(meta.compose_path, meta.service_name)
            svc = next(
                (s for s in self.env_data
                 if s.compose_path == meta.compose_path
                 and s.service_name == meta.service_name),
                None,
            )
            if svc:
                for var_name in svc.env_vars:
                    key = (meta.compose_path, meta.service_name, var_name)
                    if state == "all":
                        self.selected.discard(key)
                    else:
                        self.selected.add(key)

        elif meta.kind == "compose":
            state = self._compose_state(meta.compose_path)
            for svc in self.env_data:
                if svc.compose_path == meta.compose_path:
                    for var_name in svc.env_vars:
                        key = (svc.compose_path, svc.service_name, var_name)
                        if state == "all":
                            self.selected.discard(key)
                        else:
                            self.selected.add(key)

        self._refresh_labels()

    # ── Event handlers ────────────────────────────────────────────────────────

    def on_tree_node_selected(self, event: Tree.NodeSelected) -> None:
        """Fired on mouse click or Enter key on a tree node."""
        self._toggle_node(event.node)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn = event.button.id
        if btn == "btn-select-all":
            self.action_select_all()
        elif btn == "btn-deselect-all":
            self.action_deselect_all()
        elif btn == "btn-export":
            self.action_do_export()
        elif btn == "btn-quit":
            self.action_quit_app()

    # ── Actions ───────────────────────────────────────────────────────────────

    def action_toggle_node(self) -> None:
        """Toggle the currently focused tree node (Space key)."""
        tree: Tree = self.query_one("#env-tree", Tree)
        if tree.cursor_node:
            self._toggle_node(tree.cursor_node)

    def action_select_all(self) -> None:
        for svc in self.env_data:
            for var_name in svc.env_vars:
                self.selected.add((svc.compose_path, svc.service_name, var_name))
        self._refresh_labels()

    def action_deselect_all(self) -> None:
        self.selected.clear()
        self._refresh_labels()

    def action_do_export(self) -> None:
        if not self.selected:
            self.query_one("#status-bar", Static).update(
                "No variables selected – select at least one before exporting."
            )
            return
        self.exit(self._build_export_dict())

    def action_quit_app(self) -> None:
        self.exit(None)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _status_text(self) -> str:
        total = sum(len(svc.env_vars) for svc in self.env_data)
        return f"Selected: {len(self.selected)} / {total} variables  |  Space: toggle  a: all  d: none  e: export  q: quit"

    def _build_export_dict(
        self,
    ) -> dict[tuple[str, str], dict[str, str]]:
        """Return selected vars grouped by (compose_path, service_name)."""
        result: dict[tuple[str, str], dict[str, str]] = {}
        for svc in self.env_data:
            for var_name, var_value in svc.env_vars.items():
                if (svc.compose_path, svc.service_name, var_name) in self.selected:
                    key = (svc.compose_path, svc.service_name)
                    result.setdefault(key, {})[var_name] = var_value
        return result
