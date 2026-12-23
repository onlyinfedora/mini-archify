"""Directed dependency graph construction, grouping, and cycle detection."""

from __future__ import annotations

import posixpath
from dataclasses import dataclass, field

ENTRY_POINT_FILENAMES: frozenset[str] = frozenset(
    {
        "main.py",
        "__main__.py",
        "app.py",
        "cli.py",
        "manage.py",
        "wsgi.py",
        "asgi.py",
        "index.ts",
        "index.tsx",
        "index.js",
        "index.jsx",
        "main.ts",
        "main.tsx",
        "main.js",
        "main.jsx",
        "server.ts",
        "server.js",
        "app.ts",
        "app.js",
    }
)


def is_entry_point(file_path: str) -> bool:
    """Return True if the file path looks like an application entry point."""
    return posixpath.basename(file_path).lower() in ENTRY_POINT_FILENAMES


@dataclass(slots=True)
class DependencyGraph:
    """Directed file dependency graph with directory groups and cycle metadata."""

    nodes: list[str]
    edges: list[tuple[str, str]]
    adjacency: dict[str, list[str]]
    groups: dict[str, list[str]]
    entry_points: set[str] = field(default_factory=set)
    cycles: list[list[str]] = field(default_factory=list)
    cycle_edges: set[tuple[str, str]] = field(default_factory=set)

    @property
    def node_count(self) -> int:
        return len(self.nodes)

    @property
    def edge_count(self) -> int:
        return len(self.edges)

    @property
    def has_cycles(self) -> bool:
        return bool(self.cycle_edges)


def _find_strongly_connected_components(
    nodes: list[str],
    adjacency: dict[str, list[str]],
) -> list[list[str]]:
    """Iterative Tarjan's algorithm to find all strongly connected components."""
    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    sccs: list[list[str]] = []

    for start in nodes:
        if start in indices:
            continue

        call_stack: list[tuple[str, int]] = [(start, 0)]
        indices[start] = lowlink[start] = index_counter
        index_counter += 1
        stack.append(start)
        on_stack.add(start)

        while call_stack:
            node, neighbor_idx = call_stack[-1]
            neighbors = adjacency.get(node, [])

            if neighbor_idx < len(neighbors):
                call_stack[-1] = (node, neighbor_idx + 1)
                neighbor = neighbors[neighbor_idx]
                if neighbor not in indices:
                    indices[neighbor] = lowlink[neighbor] = index_counter
                    index_counter += 1
                    stack.append(neighbor)
                    on_stack.add(neighbor)
                    call_stack.append((neighbor, 0))
                elif neighbor in on_stack:
                    lowlink[node] = min(lowlink[node], indices[neighbor])
            else:
                call_stack.pop()
                if call_stack:
                    parent = call_stack[-1][0]
                    lowlink[parent] = min(lowlink[parent], lowlink[node])

                if lowlink[node] == indices[node]:
                    component: list[str] = []
                    while True:
                        member = stack.pop()
                        on_stack.remove(member)
                        component.append(member)
                        if member == node:
                            break
                    sccs.append(sorted(component))

    return sccs


def _extract_simple_cycles(
    sccs: list[list[str]],
    adjacency: dict[str, list[str]],
    max_cycles: int = 50,
) -> list[list[str]]:
    """Extract canonical simple cycles from nontrivial strongly connected components."""
    cycles: list[list[str]] = []
    seen: set[tuple[str, ...]] = set()

    for component in sccs:
        if len(component) < 2:
            continue
        comp_set = set(component)

        for start in component:
            if len(cycles) >= max_cycles:
                return cycles

            # Only explore nodes >= start to guarantee each cycle is visited once in canonical form.
            stack: list[tuple[str, list[str]]] = [(start, [start])]
            while stack and len(cycles) < max_cycles:
                current, path = stack.pop()
                for neighbor in reversed(adjacency.get(current, [])):
                    if neighbor not in comp_set or neighbor < start:
                        continue
                    if neighbor == start:
                        canonical = tuple(path)
                        if canonical not in seen:
                            seen.add(canonical)
                            cycles.append([*path, start])
                    elif neighbor not in path:
                        stack.append((neighbor, [*path, neighbor]))

    return cycles


def build_dependency_graph(
    files: list[str],
    dependencies: dict[str, list[str]],
) -> DependencyGraph:
    """Construct a DependencyGraph from scanned files and their internal imports."""
    node_set = set(files)
    for src, targets in dependencies.items():
        node_set.add(src)
        node_set.update(targets)

    nodes = sorted(node_set)
    adjacency: dict[str, list[str]] = {
        node: sorted(set(dependencies.get(node, [])) - {node}) for node in nodes
    }
    edges: list[tuple[str, str]] = [
        (src, dst) for src in nodes for dst in adjacency[src]
    ]

    groups: dict[str, list[str]] = {}
    for node in nodes:
        directory = posixpath.dirname(node)
        groups.setdefault(directory, []).append(node)
    sorted_groups = {directory: sorted(members) for directory, members in sorted(groups.items())}

    entry_points = {node for node in nodes if is_entry_point(node)}

    sccs = _find_strongly_connected_components(nodes, adjacency)
    cycle_edges: set[tuple[str, str]] = set()
    for component in sccs:
        if len(component) < 2:
            continue
        comp_set = set(component)
        for src in component:
            for dst in adjacency[src]:
                if dst in comp_set:
                    cycle_edges.add((src, dst))

    cycles = _extract_simple_cycles(sccs, adjacency)

    return DependencyGraph(
        nodes=nodes,
        edges=edges,
        adjacency=adjacency,
        groups=sorted_groups,
        entry_points=entry_points,
        cycles=cycles,
        cycle_edges=cycle_edges,
    )
