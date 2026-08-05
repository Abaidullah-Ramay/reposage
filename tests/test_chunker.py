"""Unit tests for ingestion/chunker.py."""

from pathlib import Path

from ingestion.chunker import chunk_repo


def _write(root: Path, rel_path: str, content: str) -> None:
    path = root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def test_chunk_repo_splits_functions_and_classes(tmp_path):
    _write(tmp_path, "pkg/module.py", '''
import os

CONSTANT = 42

def foo(x):
    """Add one."""
    return x + 1

class Bar:
    """A bar."""
    def method(self):
        return 1
''')

    chunks = chunk_repo(tmp_path)
    types = {c.chunk_type for c in chunks}

    assert "function" in types
    assert "class" in types
    assert "module" in types

    foo_chunk = next(c for c in chunks if c.name == "foo")
    assert "def foo(x):" in foo_chunk.content
    assert foo_chunk.file_path == "pkg/module.py"


def test_chunk_repo_skips_unparseable_python(tmp_path):
    _write(tmp_path, "broken.py", "def broken(:\n    pass")
    chunks = chunk_repo(tmp_path)
    assert chunks == []


def test_chunk_repo_splits_markdown_by_header(tmp_path):
    _write(tmp_path, "README.md", "# Title\nintro text\n## Section\nmore text\n")
    chunks = chunk_repo(tmp_path)
    doc_chunks = [c for c in chunks if c.chunk_type == "doc"]
    assert len(doc_chunks) == 2
    assert doc_chunks[0].content.startswith("# Title")
    assert doc_chunks[1].content.startswith("## Section")


def test_chunk_repo_skips_ignored_dirs(tmp_path):
    _write(tmp_path, "__pycache__/junk.py", "def junk(): pass")
    chunks = chunk_repo(tmp_path)
    assert chunks == []
