"""Project file scanner with .gitignore support."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable

import pathspec

DEFAULT_IGNORE_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "__pycache__",
        "dist",
        "build",
    }
)

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".py",
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".mjs",
        ".cjs",
    }
)


def _load_gitignore(gitignore_path: Path) -> pathspec.PathSpec | None:
    """Load a .gitignore file into a PathSpec matcher if it exists."""
    if not gitignore_path.is_file():
        return None
    try:
        lines = gitignore_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    return pathspec.PathSpec.from_lines("gitwildmatch", lines)


def _is_ignored(
    rel_posix: str,
    is_dir: bool,
    specs: list[tuple[str, pathspec.PathSpec]],
) -> bool:
    """Check whether a relative POSIX path matches any active .gitignore spec."""
    for base_dir, spec in specs:
        if not base_dir:
            candidate = rel_posix
        elif rel_posix == base_dir:
            continue
        elif rel_posix.startswith(base_dir + "/"):
            candidate = rel_posix[len(base_dir) + 1 :]
        else:
            continue

        if is_dir:
            if spec.match_file(candidate) or spec.match_file(candidate + "/"):
                return True
        elif spec.match_file(candidate):
            return True
    return False


def scan_project(
    project_root: Path | str,
    extensions: Iterable[str] | None = None,
    extra_ignore_dirs: Iterable[str] | None = None,
) -> list[str]:
    """Scan a project directory and return sorted POSIX paths of source files.

    Respects root and nested .gitignore files (via pathspec) and always skips
    DEFAULT_IGNORE_DIRS (.git, node_modules, .venv, __pycache__, dist, build).
    """
    root = Path(project_root).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Project path does not exist: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Project path is not a directory: {root}")

    allowed_exts = (
        frozenset(ext.lower() for ext in extensions)
        if extensions is not None
        else SUPPORTED_EXTENSIONS
    )
    ignore_dirs = (
        DEFAULT_IGNORE_DIRS | frozenset(extra_ignore_dirs)
        if extra_ignore_dirs is not None
        else DEFAULT_IGNORE_DIRS
    )

    specs: list[tuple[str, pathspec.PathSpec]] = []
    loaded_dirs: set[str] = set()

    def ensure_gitignore_loaded(dir_path: Path, rel_dir: str) -> None:
        if rel_dir in loaded_dirs:
            return
        loaded_dirs.add(rel_dir)
        spec = _load_gitignore(dir_path / ".gitignore")
        if spec is not None:
            specs.append((rel_dir, spec))

    discovered: list[str] = []

    for current_dir, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current_dir)
        rel_dir_path = current_path.relative_to(root)
        rel_dir = "" if rel_dir_path == Path(".") else rel_dir_path.as_posix()

        ensure_gitignore_loaded(current_path, rel_dir)

        # Prune ignored directories in-place so os.walk does not descend into them.
        kept_dirs: list[str] = []
        for dirname in sorted(dirnames):
            if dirname in ignore_dirs:
                continue
            child_rel = f"{rel_dir}/{dirname}" if rel_dir else dirname
            if _is_ignored(child_rel, is_dir=True, specs=specs):
                continue
            kept_dirs.append(dirname)
        dirnames[:] = kept_dirs

        for filename in sorted(filenames):
            if Path(filename).suffix.lower() not in allowed_exts:
                continue
            file_rel = f"{rel_dir}/{filename}" if rel_dir else filename
            if _is_ignored(file_rel, is_dir=False, specs=specs):
                continue
            discovered.append(file_rel)

    return sorted(discovered)
