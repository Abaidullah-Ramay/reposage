"""
Chunking logic for the ingestion pipeline.

Python source files are chunked at function/class boundaries using the
`ast` module, so each retrieved chunk is a semantically complete unit
rather than an arbitrary slice of text. Markdown/text docs are chunked by
header-delimited section.
"""

import ast
from dataclasses import dataclass
from pathlib import Path

CODE_EXTENSIONS = {".py"}
DOC_EXTENSIONS = {".md", ".rst", ".txt"}
SKIP_DIRS = {".git", "__pycache__", "node_modules", "venv", ".venv", "dist", "build"}


@dataclass
class Chunk:
    content: str
    file_path: str
    chunk_type: str          # "function" | "class" | "module" | "doc"
    name: str = ""
    start_line: int = 0
    end_line: int = 0


def _chunk_python_file(path: Path, repo_root: Path) -> list[Chunk]:
    """
    Split a Python file into function/class-level chunks via AST.

    :param path: Path to the Python file to chunk.
    :param repo_root: Root of the repo, used to compute a relative file path.
    :return: One chunk per top-level function/class, plus a module-level
        chunk for anything not covered by those (imports, constants, etc.).
    """
    try:
        source = path.read_text(encoding="utf-8", errors="ignore")
        tree = ast.parse(source)
    except (SyntaxError, UnicodeDecodeError):
        return []

    lines = source.splitlines()
    rel_path = str(path.relative_to(repo_root))
    chunks: list[Chunk] = []
    covered_lines: set[int] = set()

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start, end = node.lineno, getattr(node, "end_lineno", node.lineno)
            snippet = "\n".join(lines[start - 1:end])
            chunk_type = "class" if isinstance(node, ast.ClassDef) else "function"
            chunks.append(Chunk(
                content=snippet,
                file_path=rel_path,
                chunk_type=chunk_type,
                name=node.name,
                start_line=start,
                end_line=end,
            ))
            covered_lines.update(range(start, end + 1))

    # Capture module-level code (imports, constants, top-level statements)
    # that isn't part of any function/class, so nothing gets lost.
    module_level_lines = [
        line for i, line in enumerate(lines, start=1)
        if i not in covered_lines and line.strip()
    ]
    if module_level_lines:
        chunks.append(Chunk(
            content="\n".join(module_level_lines),
            file_path=rel_path,
            chunk_type="module",
            name=path.stem,
            start_line=1,
            end_line=len(lines),
        ))

    return chunks


def _chunk_doc_file(path: Path, repo_root: Path) -> list[Chunk]:
    """
    Split a markdown/text file into header-delimited sections.

    :param path: Path to the doc file to chunk.
    :param repo_root: Root of the repo, used to compute a relative file path.
    :return: One chunk per header-delimited section of the file.
    """
    text = path.read_text(encoding="utf-8", errors="ignore")
    rel_path = str(path.relative_to(repo_root))

    sections: list[str] = []
    current: list[str] = []
    for line in text.splitlines():
        if line.startswith("#") and current:
            sections.append("\n".join(current))
            current = [line]
        else:
            current.append(line)
    if current:
        sections.append("\n".join(current))

    return [
        Chunk(content=section, file_path=rel_path, chunk_type="doc", name=f"section_{i}")
        for i, section in enumerate(sections) if section.strip()
    ]


def chunk_repo(repo_path: Path) -> list[Chunk]:
    """
    Walk a cloned repo and produce a list of chunks ready for embedding.

    :param repo_path: Local filesystem path to the cloned repo.
    :return: List of `Chunk` objects covering code and docs in the repo.
    """
    chunks: list[Chunk] = []

    for path in repo_path.rglob("*"):
        if not path.is_file() or any(part in SKIP_DIRS for part in path.parts):
            continue

        if path.suffix in CODE_EXTENSIONS:
            chunks.extend(_chunk_python_file(path, repo_path))
        elif path.suffix in DOC_EXTENSIONS:
            chunks.extend(_chunk_doc_file(path, repo_path))

    return chunks
