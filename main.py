#!/usr/bin/env python3
"""mini-archify CLI — scan source code and generate Mermaid dependency graphs."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

from src.graph import DependencyGraph, build_dependency_graph
from src.mermaid import inject_into_readme, render_mermaid
from src.parser import extract_dependencies
from src.scanner import scan_project

console = Console()
err_console = Console(stderr=True)


def _analyze_project(project_path: Path) -> DependencyGraph:
    """Run scan -> parse -> graph pipeline on a project directory."""
    files = scan_project(project_path)
    dependencies = extract_dependencies(project_path, files)
    return build_dependency_graph(files, dependencies)


def _print_summary(project_path: Path, graph: DependencyGraph) -> None:
    """Render concise project scan statistics using rich."""
    table = Table(show_header=False, box=None, pad_edge=False)
    table.add_column("Metric", style="bold cyan", no_wrap=True)
    table.add_column("Value")

    subgroups = [g for g in graph.groups if g]
    entry_list = ", ".join(sorted(graph.entry_points)) if graph.entry_points else "None"

    table.add_row("Project", str(project_path.resolve()))
    table.add_row("Files", str(graph.node_count))
    table.add_row("Dependencies", str(graph.edge_count))
    table.add_row("Subgraphs", str(len(subgroups)))
    table.add_row("Entry points", entry_list)

    if graph.has_cycles:
        cycle_status = (
            f"[bold red]Detected ({len(graph.cycles)} cycle(s), "
            f"{len(graph.cycle_edges)} edge(s))[/bold red]"
        )
    else:
        cycle_status = "[bold green]None[/bold green]"
    table.add_row("Circular deps", cycle_status)

    console.print(Panel(table, title="[bold]mini-archify[/bold]", border_style="blue"))

    if graph.has_cycles:
        cycle_lines = [f"• {' -> '.join(cycle)}" for cycle in graph.cycles]
        console.print(
            Panel(
                "\n".join(cycle_lines),
                title="[bold red]Circular Dependency Warning[/bold red]",
                border_style="red",
            )
        )


def _find_readme(project_path: Path, readme_override: str | None) -> Path:
    """Locate README.md inside project_path (or use an explicit path)."""
    if readme_override:
        candidate = Path(readme_override)
        return candidate if candidate.is_absolute() else project_path / candidate

    default = project_path / "README.md"
    if default.exists():
        return default

    for entry in sorted(project_path.iterdir()):
        if entry.is_file() and entry.name.lower() == "readme.md":
            return entry

    return default


def _cmd_scan(args: argparse.Namespace) -> int:
    project_path = Path(args.path)
    graph = _analyze_project(project_path)
    _print_summary(project_path, graph)

    if graph.node_count == 0:
        console.print("[yellow]No supported source files (.py, .js, .jsx, .ts, .tsx) found.[/yellow]")
        return 0

    mermaid_code = render_mermaid(graph, direction=args.direction)

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(mermaid_code, encoding="utf-8")
        console.print(f"[bold green]Saved Mermaid diagram to:[/bold green] {output_path}")
    else:
        syntax = Syntax(mermaid_code.rstrip("\n"), "text", theme="monokai", word_wrap=True)
        console.print(
            Panel(
                syntax,
                title=f"[bold]Mermaid Flowchart ({args.direction})[/bold]",
                border_style="green",
            )
        )

    return 0


def _cmd_inject(args: argparse.Namespace) -> int:
    project_path = Path(args.path)
    graph = _analyze_project(project_path)
    _print_summary(project_path, graph)

    if graph.node_count == 0:
        console.print("[yellow]No supported source files found; README.md left unchanged.[/yellow]")
        return 0

    mermaid_code = render_mermaid(graph, direction=args.direction)
    readme_path = _find_readme(project_path, args.readme)
    status = inject_into_readme(readme_path, mermaid_code)

    action_label = {
        "updated": "Updated architecture diagram in",
        "appended": "Appended architecture section to",
        "created": "Created",
    }[status]
    console.print(f"[bold green]{action_label}:[/bold green] {readme_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="mini-archify",
        description="Scan a codebase and generate GitHub-ready Mermaid architecture graphs.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan_parser = subparsers.add_parser(
        "scan",
        help="Scan a project, print stats, and output a Mermaid dependency graph.",
    )
    scan_parser.add_argument("path", help="Path to the project directory to scan.")
    scan_parser.add_argument(
        "--direction",
        choices=("TD", "LR"),
        default="TD",
        help="Mermaid flowchart direction (default: TD).",
    )
    scan_parser.add_argument(
        "--output",
        "-o",
        help="Optional output file path (e.g., arch.mmd).",
    )
    scan_parser.set_defaults(handler=_cmd_scan)

    inject_parser = subparsers.add_parser(
        "inject",
        help="Scan a project and update the Mermaid diagram inside its README.md.",
    )
    inject_parser.add_argument("path", help="Path to the project directory.")
    inject_parser.add_argument(
        "--direction",
        choices=("TD", "LR"),
        default="TD",
        help="Mermaid flowchart direction (default: TD).",
    )
    inject_parser.add_argument(
        "--readme",
        help="Optional custom README file path (defaults to <path>/README.md).",
    )
    inject_parser.set_defaults(handler=_cmd_inject)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (FileNotFoundError, NotADirectoryError, ValueError) as exc:
        err_console.print(f"[bold red]Error:[/bold red] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
