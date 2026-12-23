"""Source code import parser for Python (AST) and JS/TS (regex)."""

from __future__ import annotations

import ast
import posixpath
import re
from pathlib import Path

PYTHON_EXTENSIONS: frozenset[str] = frozenset({".py"})
JS_TS_EXTENSIONS: frozenset[str] = frozenset({".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"})
JS_TS_RESOLVE_ORDER: tuple[str, ...] = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
JS_TO_TS_FALLBACKS: dict[str, tuple[str, ...]] = {
    ".js": (".ts", ".tsx"),
    ".jsx": (".tsx", ".ts"),
    ".mjs": (".mts", ".ts"),
    ".cjs": (".cts", ".ts"),
}

# Strip JS/TS comments while preserving string and template literals.
_JS_COMMENT_OR_STRING_RE = re.compile(
    r"""
    (?P<string>
        "(?:\\.|[^"\\])*"
        | '(?:\\.|[^'\\])*'
        | `(?:\\.|[^`\\])*`
    )
    | (?P<comment>
        //[^\n]*
        | /\*[\s\S]*?\*/
    )
    """,
    re.VERBOSE,
)

# ES module import/export ... from '...'
_JS_IMPORT_FROM_RE = re.compile(
    r"""(?:^|[;\n])\s*(?:import|export)\s+(?:type\s+)?[^;'"]*?\bfrom\s*['"]([^'"]+)['"]""",
    re.MULTILINE,
)

# Side-effect ES import: import './styles.js'
_JS_SIDE_EFFECT_IMPORT_RE = re.compile(
    r"""(?:^|[;\n])\s*import\s*['"]([^'"]+)['"]""",
    re.MULTILINE,
)

# CommonJS require('...')
_JS_REQUIRE_RE = re.compile(r"""\brequire\s*\(\s*['"]([^'"]+)['"]\s*\)""")

# Dynamic import('...')
_JS_DYNAMIC_IMPORT_RE = re.compile(r"""\bimport\s*\(\s*['"]([^'"]+)['"]\s*\)""")


def _build_python_module_index(files: list[str]) -> dict[str, str]:
    """Map dotted Python module names to project-relative POSIX file paths."""
    known_py = {f for f in files if Path(f).suffix.lower() in PYTHON_EXTENSIONS}
    index: dict[str, str] = {}

    for rel_path in sorted(known_py):
        pure = Path(rel_path)
        parts = list(pure.parts)
        if parts[-1] == "__init__.py":
            mod_parts = parts[:-1]
        else:
            mod_parts = parts[:-1] + [pure.stem]

        if mod_parts:
            index[".".join(mod_parts)] = rel_path

    # Support PEP 517 src-layout projects where src/ is a source root (no src/__init__.py).
    if "src/__init__.py" not in known_py:
        for rel_path in sorted(known_py):
            if not rel_path.startswith("src/"):
                continue
            sub_path = Path(rel_path[4:])
            parts = list(sub_path.parts)
            if parts[-1] == "__init__.py":
                mod_parts = parts[:-1]
            else:
                mod_parts = parts[:-1] + [sub_path.stem]
            if mod_parts:
                mod_name = ".".join(mod_parts)
                index.setdefault(mod_name, rel_path)

    return index


def _resolve_python_relative_base(file_path: str, level: int, module: str | None) -> str | None:
    """Resolve a relative Python import's base module path."""
    pure = Path(file_path)
    package_parts = list(pure.parent.parts)
    if package_parts == ["."]:
        package_parts = []

    ascend = level - 1
    if ascend > len(package_parts):
        return None

    base_parts = package_parts[: len(package_parts) - ascend] if ascend > 0 else list(package_parts)
    if module:
        base_parts.extend(module.split("."))
    return ".".join(base_parts)


def parse_python_imports(
    source_code: str,
    file_path: str,
    module_index: dict[str, str],
) -> list[str]:
    """Extract internal project file dependencies from Python source using ast."""
    try:
        tree = ast.parse(source_code, filename=file_path)
    except SyntaxError:
        return []

    resolved: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                target = module_index.get(alias.name)
                if target and target != file_path:
                    resolved.add(target)

        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                base_module = _resolve_python_relative_base(file_path, node.level, node.module)
                if base_module is None:
                    continue
            else:
                base_module = node.module or ""

            for alias in node.names:
                if alias.name == "*":
                    target = module_index.get(base_module)
                    if target and target != file_path:
                        resolved.add(target)
                    continue

                candidate = f"{base_module}.{alias.name}" if base_module else alias.name
                target = module_index.get(candidate) or module_index.get(base_module)
                if target and target != file_path:
                    resolved.add(target)

    return sorted(resolved)


def _strip_js_comments(source_code: str) -> str:
    """Remove // and /* */ comments from JS/TS source without altering strings."""

    def _replacer(match: re.Match[str]) -> str:
        if match.group("string") is not None:
            return match.group("string")
        # Preserve newlines so line-based regex anchors stay intact.
        return "\n" * match.group(0).count("\n")

    return _JS_COMMENT_OR_STRING_RE.sub(_replacer, source_code)


def _resolve_js_ts_specifier(
    specifier: str,
    file_path: str,
    known_files: set[str],
) -> str | None:
    """Resolve a JS/TS import specifier to an internal project file if possible."""
    specifier = specifier.strip()
    if not specifier or "?" in specifier or "#" in specifier:
        specifier = specifier.split("?", 1)[0].split("#", 1)[0]
        if not specifier:
            return None

    candidate_bases: list[str] = []

    if specifier.startswith("./") or specifier.startswith("../"):
        parent_dir = posixpath.dirname(file_path)
        joined = posixpath.normpath(posixpath.join(parent_dir, specifier))
        if not joined.startswith(".."):
            candidate_bases.append(joined)
    elif specifier.startswith("/"):
        joined = posixpath.normpath(specifier.lstrip("/"))
        if not joined.startswith(".."):
            candidate_bases.append(joined)
    elif specifier.startswith("@/") or specifier.startswith("~/"):
        trimmed = specifier[2:]
        for prefix in ("src", ""):
            joined = posixpath.normpath(posixpath.join(prefix, trimmed))
            if not joined.startswith(".."):
                candidate_bases.append(joined)
    else:
        # Handle root-relative internal imports (e.g., tsconfig baseUrl: ".")
        joined = posixpath.normpath(specifier)
        if not joined.startswith(".."):
            candidate_bases.append(joined)

    for base in candidate_bases:
        if base in known_files:
            return base

        # TypeScript ESM convention: import './foo.js' referring to './foo.ts'
        suffix = Path(base).suffix.lower()
        if suffix in JS_TO_TS_FALLBACKS:
            stem = base[: -len(suffix)]
            for ts_ext in JS_TO_TS_FALLBACKS[suffix]:
                alt = f"{stem}{ts_ext}"
                if alt in known_files:
                    return alt

        # Extensionless file imports
        for ext in JS_TS_RESOLVE_ORDER:
            alt = f"{base}{ext}"
            if alt in known_files:
                return alt

        # Directory index imports
        for ext in JS_TS_RESOLVE_ORDER:
            alt = f"{base}/index{ext}"
            if alt in known_files:
                return alt

    return None


def parse_js_ts_imports(
    source_code: str,
    file_path: str,
    known_files: set[str],
) -> list[str]:
    """Extract internal project file dependencies from JS/TS source using regex."""
    cleaned = _strip_js_comments(source_code)
    specifiers: set[str] = set()

    for pattern in (
        _JS_IMPORT_FROM_RE,
        _JS_SIDE_EFFECT_IMPORT_RE,
        _JS_REQUIRE_RE,
        _JS_DYNAMIC_IMPORT_RE,
    ):
        for match in pattern.finditer(cleaned):
            specifiers.add(match.group(1))

    resolved: set[str] = set()
    for spec in specifiers:
        target = _resolve_js_ts_specifier(spec, file_path, known_files)
        if target and target != file_path:
            resolved.add(target)

    return sorted(resolved)


def extract_dependencies(
    project_root: Path | str,
    files: list[str],
) -> dict[str, list[str]]:
    """Parse internal dependencies for all scanned files in a project."""
    root = Path(project_root).resolve()
    known_files = set(files)
    py_index = _build_python_module_index(files)

    dependencies: dict[str, list[str]] = {}

    for rel_path in files:
        full_path = root / rel_path
        ext = full_path.suffix.lower()
        try:
            source_code = full_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            dependencies[rel_path] = []
            continue

        if ext in PYTHON_EXTENSIONS:
            deps = parse_python_imports(source_code, rel_path, py_index)
        elif ext in JS_TS_EXTENSIONS:
            deps = parse_js_ts_imports(source_code, rel_path, known_files)
        else:
            deps = []

        dependencies[rel_path] = deps

    return dependencies
