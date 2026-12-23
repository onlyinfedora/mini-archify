# mini-archify

A lightweight Python CLI tool that statically scans a codebase and generates GitHub-ready **Mermaid** dependency graphs directly from source imports.

## Features

- **`.gitignore`-aware scanning** (`pathspec`): Automatically respects root & nested `.gitignore` rules while always ignoring `.git`, `node_modules`, `.venv`, `__pycache__`, `dist`, and `build`.
- **Accurate multi-language import analysis**:
  - **Python**: Uses the standard library `ast` module to resolve absolute and relative internal imports.
  - **JavaScript / TypeScript**: Uses comment-safe regex parsing for `import ... from`, side-effect `import`, `export ... from`, `require()`, and dynamic `import()`.
  - Automatically filters out standard library and third-party packages.
- **Directory grouping & cycle detection**: Groups files into Mermaid `subgraph` blocks by folder and detects circular dependencies via Tarjan's strongly connected components (SCC) algorithm.
- **Styled GitHub-ready Mermaid output**: Highlights entry points (`main.py`, `index.ts`, etc.) and marks circular dependency arrows in red.
- **Zero-friction README sync**: Automatically updates the diagram between `<!-- ARCHIFY:START -->` and `<!-- ARCHIFY:END -->` markers.

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Usage

### Scan a project

```bash
python main.py scan <project_path> [--direction TD|LR] [--output arch.mmd]
```

Examples:

```bash
# Print stats and Mermaid flowchart (top-down) to terminal
python main.py scan .

# Left-to-right layout saved to a file
python main.py scan /path/to/repo --direction LR --output arch.mmd
```

### Auto-inject into `README.md`

Place markers anywhere in your `README.md` (or let `mini-archify` append a new `## Architecture` section automatically):

```markdown
<!-- ARCHIFY:START -->
<!-- ARCHIFY:END -->
```

Then run:

```bash
python main.py inject <project_path> [--direction TD|LR]
```

## Architecture

> Generated automatically by running `python main.py inject .` on this repository:

<!-- ARCHIFY:START -->
```mermaid
flowchart TD
    n_main_py["main.py"]
    subgraph sg_src["src/"]
        n_src___init___py["__init__.py"]
        n_src_graph_py["graph.py"]
        n_src_mermaid_py["mermaid.py"]
        n_src_parser_py["parser.py"]
        n_src_scanner_py["scanner.py"]
    end

    n_main_py --> n_src_graph_py
    n_main_py --> n_src_mermaid_py
    n_main_py --> n_src_parser_py
    n_main_py --> n_src_scanner_py
    n_src___init___py --> n_src_graph_py
    n_src___init___py --> n_src_mermaid_py
    n_src___init___py --> n_src_parser_py
    n_src___init___py --> n_src_scanner_py
    n_src_mermaid_py --> n_src_graph_py

    classDef entryPoint fill:#2563eb,stroke:#1d4ed8,stroke-width:2px,color:#ffffff,font-weight:bold
    class n_main_py entryPoint
    classDef module fill:#f8fafc,stroke:#64748b,stroke-width:1.5px,color:#0f172a
    class n_src___init___py,n_src_graph_py,n_src_mermaid_py,n_src_parser_py,n_src_scanner_py module
```
<!-- ARCHIFY:END -->

## Project Structure

```text
mini-archify/
├── main.py           # CLI entry point (argparse + rich)
├── requirements.txt  # Python dependencies
└── src/
    ├── __init__.py   # Package exports
    ├── scanner.py    # Directory walker & .gitignore filtering
    ├── parser.py     # Python AST & JS/TS regex import parser
    ├── graph.py      # Directed graph, grouping & cycle detection
    └── mermaid.py    # Mermaid renderer & README.md injector
```
