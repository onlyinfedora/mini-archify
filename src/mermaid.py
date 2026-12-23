"""Mermaid diagram renderer and README.md auto-injector."""

from __future__ import annotations

import posixpath
import re
from pathlib import Path

from src.graph import DependencyGraph

MARKER_START = "<!-- ARCHIFY:START -->"
MARKER_END = "<!-- ARCHIFY:END -->"
VALID_DIRECTIONS: frozenset[str] = frozenset({"TD", "LR"})

_NON_ALNUM_RE = re.compile(r"[^0-9A-Za-z_]+")


def _make_unique_id(prefix: str, raw: str, used: set[str]) -> str:
    """Create a safe, deterministic Mermaid identifier."""
    sanitized = _NON_ALNUM_RE.sub("_", raw).strip("_") or "root"
    candidate = f"{prefix}_{sanitized}"
    if candidate not in used:
        used.add(candidate)
        return candidate

    counter = 2
    while f"{candidate}_{counter}" in used:
        counter += 1
    unique = f"{candidate}_{counter}"
    used.add(unique)
    return unique


def _escape_label(label: str) -> str:
    """Escape characters that could break Mermaid quoted node labels."""
    return label.replace("\\", "\\\\").replace('"', '\\"')


def render_mermaid(graph: DependencyGraph, direction: str = "TD") -> str:
    """Render a DependencyGraph as a styled Mermaid flowchart string."""
    dir_upper = direction.upper()
    if dir_upper not in VALID_DIRECTIONS:
        raise ValueError(f"Unsupported direction '{direction}'. Choose one of: TD, LR.")

    used_ids: set[str] = set()
    node_ids: dict[str, str] = {
        node: _make_unique_id("n", node, used_ids) for node in graph.nodes
    }

    lines: list[str] = [f"flowchart {dir_upper}"]

    # Render root-level files directly at top level.
    root_nodes = graph.groups.get("", [])
    for node in root_nodes:
        nid = node_ids[node]
        label = _escape_label(node)
        lines.append(f'    {nid}["{label}"]')

    # Render subdirectory groups as Mermaid subgraphs.
    for directory, members in graph.groups.items():
        if not directory:
            continue
        sg_id = _make_unique_id("sg", directory, used_ids)
        sg_label = _escape_label(f"{directory}/")
        lines.append(f'    subgraph {sg_id}["{sg_label}"]')
        for node in members:
            nid = node_ids[node]
            label = _escape_label(posixpath.basename(node))
            lines.append(f'        {nid}["{label}"]')
        lines.append("    end")

    if graph.edges:
        lines.append("")

    # Render edges and track indices of circular edges for linkStyle coloring.
    cycle_edge_indices: list[int] = []
    for idx, (src, dst) in enumerate(graph.edges):
        src_id = node_ids[src]
        dst_id = node_ids[dst]
        if (src, dst) in graph.cycle_edges:
            lines.append(f"    {src_id} -->|cycle| {dst_id}")
            cycle_edge_indices.append(idx)
        else:
            lines.append(f"    {src_id} --> {dst_id}")

    # Styling definitions for entry points, regular modules, and circular edges.
    entry_ids = [node_ids[n] for n in graph.nodes if n in graph.entry_points]
    module_ids = [node_ids[n] for n in graph.nodes if n not in graph.entry_points]

    if entry_ids or module_ids or cycle_edge_indices:
        lines.append("")

    if entry_ids:
        lines.append(
            "    classDef entryPoint fill:#2563eb,stroke:#1d4ed8,stroke-width:2px,color:#ffffff,font-weight:bold"
        )
        lines.append(f"    class {','.join(entry_ids)} entryPoint")

    if module_ids:
        lines.append(
            "    classDef module fill:#f8fafc,stroke:#64748b,stroke-width:1.5px,color:#0f172a"
        )
        lines.append(f"    class {','.join(module_ids)} module")

    for edge_idx in cycle_edge_indices:
        lines.append(
            f"    linkStyle {edge_idx} stroke:#ef4444,stroke-width:2.5px,color:#ef4444"
        )

    return "\n".join(lines) + "\n"


def build_readme_block(mermaid_code: str) -> str:
    """Wrap Mermaid diagram code in ARCHIFY HTML comment markers."""
    code = mermaid_code.rstrip("\n")
    return f"{MARKER_START}\n```mermaid\n{code}\n```\n{MARKER_END}"


_FENCE_RE = re.compile(r"^\s*(?P<fence>`{3,}|~{3,})")


def _find_standalone_markers(content: str) -> tuple[tuple[int, int] | None, tuple[int, int] | None]:
    """Find character spans of standalone ARCHIFY markers outside fenced code blocks."""
    start_span: tuple[int, int] | None = None
    end_span: tuple[int, int] | None = None

    in_fence = False
    fence_char = ""
    fence_len = 0
    offset = 0

    for line in content.splitlines(keepends=True):
        line_start = offset
        line_end = offset + len(line)
        offset = line_end
        stripped = line.strip()

        fence_match = _FENCE_RE.match(line)
        if fence_match:
            token = fence_match.group("fence")
            if not in_fence:
                in_fence = True
                fence_char = token[0]
                fence_len = len(token)
            elif token[0] == fence_char and len(token) >= fence_len and stripped == token:
                in_fence = False
            continue

        if in_fence:
            continue

        if stripped == MARKER_START and start_span is None:
            start_span = (line_start, line_end)
        elif stripped == MARKER_END and end_span is None:
            end_span = (line_start, line_end)

    return start_span, end_span


def inject_into_readme(readme_path: Path | str, mermaid_code: str) -> str:
    """Insert or update the Mermaid block inside README.md between ARCHIFY markers.

    Ignores inline mentions and markers inside Markdown fenced code blocks.
    Returns one of: 'updated', 'appended', or 'created'.
    """
    path = Path(readme_path)
    block = build_readme_block(mermaid_code)

    if not path.exists():
        path.write_text(f"# Architecture\n\n{block}\n", encoding="utf-8")
        return "created"

    content = path.read_text(encoding="utf-8")
    start_span, end_span = _find_standalone_markers(content)

    if start_span is not None and end_span is not None:
        if end_span[0] < start_span[0]:
            raise ValueError(
                f"Malformed markers in {path}: {MARKER_END} appears before {MARKER_START}."
            )
        has_trailing_nl = content[end_span[0] : end_span[1]].endswith("\n")
        replacement = f"{block}\n" if has_trailing_nl else block
        new_content = content[: start_span[0]] + replacement + content[end_span[1] :]
        path.write_text(new_content, encoding="utf-8")
        return "updated"

    if start_span is not None or end_span is not None:
        raise ValueError(
            f"Incomplete ARCHIFY markers in {path}: both {MARKER_START} and {MARKER_END} are required."
        )

    separator = "\n\n" if content.strip() else ""
    new_content = content.rstrip() + f"{separator}## Architecture\n\n{block}\n"
    path.write_text(new_content, encoding="utf-8")
    return "appended"
