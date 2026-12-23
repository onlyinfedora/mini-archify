"""mini-archify: Automatic architecture dependency graph generator."""

from src.graph import DependencyGraph, build_dependency_graph
from src.mermaid import inject_into_readme, render_mermaid
from src.parser import extract_dependencies
from src.scanner import scan_project

__version__ = "0.1.0"

__all__ = [
    "DependencyGraph",
    "__version__",
    "build_dependency_graph",
    "extract_dependencies",
    "inject_into_readme",
    "render_mermaid",
    "scan_project",
]
