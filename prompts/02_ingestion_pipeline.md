# Phase 2 — Ingestion pipeline

Read `CLAUDE.md` if you haven't already this session. This phase builds
the "preprocessing" half of RepoSage: clone a repo, chunk it, embed it,
store it — completely separate from the chat agent, which comes in
Phase 3.

## Goal

Given a GitHub repo URL, clone it, split it into semantically meaningful
chunks (functions/classes via AST, doc sections via markdown headers),
embed those chunks, and upsert them into a Qdrant collection.

## Deliverables

### `ingestion/clone.py`

```python
"""
Repo cloning/pulling logic for the ingestion pipeline.

Clones a GitHub repo into a local cache directory, or pulls the latest
changes if it's already been cloned before.
"""

from pathlib import Path

from git import Repo, GitCommandError

CACHE_DIR = Path("repos_cache")


def repo_name_from_url(repo_url: str) -> str:
    """
    Extract a filesystem-safe repo name from a GitHub URL.

    :param repo_url: HTTPS URL of the GitHub repo, e.g.
        "https://github.com/owner/my-repo" or "...my-repo.git".
    :return: The repo name with any trailing ".git" removed.
    """
    name = repo_url.rstrip("/").split("/")[-1]
    return name.removesuffix(".git")


def clone_or_pull_repo(repo_url: str, cache_dir: Path = CACHE_DIR) -> Path:
    """
    Clone a repo into `cache_dir` if it doesn't exist yet, otherwise pull
    the latest changes. Returns the local path to the repo.

    :param repo_url: HTTPS URL of the GitHub repo to clone.
    :param cache_dir: Directory under which repos are cached.
    :return: Local filesystem path to the cloned repo.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    local_path = cache_dir / repo_name_from_url(repo_url)

    if local_path.exists():
        try:
            Repo(local_path).remotes.origin.pull()
        except GitCommandError:
            # Local copy may have diverged or be dirty — fall back to
            # whatever is already on disk rather than failing the whole run.
            pass
    else:
        Repo.clone_from(repo_url, local_path, depth=100)

    return local_path


def get_recent_commit_messages(local_path: Path, n: int = 50) -> list[dict]:
    """
    Retrieve the `n` most recent commit messages from a local repo.

    :param local_path: Local filesystem path to the cloned repo.
    :param n: Number of recent commits to retrieve.
    :return: List of dicts with `hexsha`, `message`, and `author` keys.
    """
    repo = Repo(local_path)
    commits = list(repo.iter_commits(max_count=n))
    return [
        {"hexsha": c.hexsha[:8], "message": c.message.strip(), "author": str(c.author)}
        for c in commits
    ]
```

### `ingestion/chunker.py`

```python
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
```

### `ingestion/indexer.py`

```python
"""
Embedding + Qdrant indexing logic for the ingestion pipeline.

Takes the chunks produced by `chunker.py`, embeds them, and upserts them
into a Qdrant collection named after the repo so the agent's
`search_codebase` tool can retrieve them at query time.
"""

import hashlib

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct
from langchain_openai import OpenAIEmbeddings

from config import settings
from ingestion.chunker import Chunk

EMBEDDING_DIM = 1536  # text-embedding-3-small


def collection_name(repo_name: str) -> str:
    return f"{settings.qdrant_collection_prefix}_{repo_name}"


def _stable_id(chunk: Chunk) -> int:
    """Deterministic point ID so re-indexing the same chunk overwrites it."""
    key = f"{chunk.file_path}:{chunk.name}:{chunk.start_line}"
    return int(hashlib.sha256(key.encode()).hexdigest(), 16) % (2**63)


def get_qdrant_client() -> QdrantClient:
    return QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key or None)


def index_chunks(chunks: list[Chunk], repo_name: str) -> str:
    """
    Embed a list of chunks and upsert them into a Qdrant collection.

    :param chunks: Chunks produced by `chunk_repo`.
    :param repo_name: Name used to derive the Qdrant collection name.
    :return: The name of the collection the chunks were written to.
    """
    client = get_qdrant_client()
    collection = collection_name(repo_name)

    if not client.collection_exists(collection):
        client.create_collection(
            collection_name=collection,
            vectors_config=VectorParams(size=EMBEDDING_DIM, distance=Distance.COSINE),
        )

    embedder = OpenAIEmbeddings(model=settings.embedding_model, api_key=settings.openai_api_key)
    vectors = embedder.embed_documents([c.content for c in chunks])

    points = [
        PointStruct(
            id=_stable_id(chunk),
            vector=vector,
            payload={
                "content": chunk.content,
                "file_path": chunk.file_path,
                "chunk_type": chunk.chunk_type,
                "name": chunk.name,
                "start_line": chunk.start_line,
                "end_line": chunk.end_line,
            },
        )
        for chunk, vector in zip(chunks, vectors)
    ]

    client.upsert(collection_name=collection, points=points)
    return collection
```

### `ingest.py` (project root)

```python
"""
Offline ingestion entrypoint: clone a repo, chunk it, and index it into Qdrant.

This is the "preprocessing" step, run once (or re-run to refresh) before
the agent (Phase 3+) can answer questions about a repo.

Usage:
    python ingest.py https://github.com/owner/repo
"""

import sys

from ingestion.clone import clone_or_pull_repo, repo_name_from_url
from ingestion.chunker import chunk_repo
from ingestion.indexer import index_chunks


def ingest_repo(repo_url: str) -> tuple[str, str]:
    """
    Run the full ingestion pipeline for a single repo.

    :param repo_url: HTTPS URL of the GitHub repo to ingest.
    :return: Tuple of (Qdrant collection name, local filesystem path to the
        cloned repo).
    """
    print(f"Cloning/pulling {repo_url} ...")
    local_path = clone_or_pull_repo(repo_url)

    print("Chunking repo ...")
    chunks = chunk_repo(local_path)
    print(f"  -> {len(chunks)} chunks")

    repo_name = repo_name_from_url(repo_url)
    print(f"Embedding + indexing into Qdrant (repo: {repo_name}) ...")
    collection = index_chunks(chunks, repo_name)
    print(f"Done. Indexed into collection '{collection}'.")
    return collection, str(local_path)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python ingest.py <github-repo-url>")
        sys.exit(1)
    ingest_repo(sys.argv[1])
```

### `tests/test_clone.py`

```python
"""Unit tests for ingestion/clone.py (pure functions only — no network)."""

from ingestion.clone import repo_name_from_url


def test_repo_name_from_url_strips_git_suffix():
    assert repo_name_from_url("https://github.com/owner/my-repo.git") == "my-repo"


def test_repo_name_from_url_without_git_suffix():
    assert repo_name_from_url("https://github.com/owner/my-repo") == "my-repo"


def test_repo_name_from_url_trailing_slash():
    assert repo_name_from_url("https://github.com/owner/my-repo/") == "my-repo"
```

### `tests/test_chunker.py`

```python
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
```

## Validation gate

1. Install dependencies if not already: `uv pip install -r requirements.txt`
2. Unit tests (no network/API needed):
   ```bash
   pytest tests/test_clone.py tests/test_chunker.py -v
   ```
   All 7 tests should pass.
3. Live smoke test of clone + chunk only (still no API key needed —
   embedding/indexing isn't exercised here):
   ```bash
   python -c "
   from ingestion.clone import clone_or_pull_repo
   from ingestion.chunker import chunk_repo
   path = clone_or_pull_repo('https://github.com/pypa/sampleproject')
   chunks = chunk_repo(path)
   print(f'{len(chunks)} chunks')
   "
   ```
   Should print a small positive number of chunks (around 12) with no errors.

## Commit

```bash
git add .
git commit -m "Phase 2: ingestion pipeline (clone, AST chunker, Qdrant indexer)"
```

## Before starting Phase 3

Tell the user, before they hand you the next prompt:

- **Start Qdrant**: `docker run -p 6333:6333 qdrant/qdrant` (leave it
  running in a separate terminal tab).
- **Add real API keys to `.env`**: `ANTHROPIC_API_KEY` and
  `OPENAI_API_KEY` — Phase 3's agent tools call both of these for real.
- **Index a test repo** so there's something to chat with once the agent
  exists:
  ```bash
  python ingest.py https://github.com/pypa/sampleproject
  ```
  This should print chunk counts and a final "Done. Indexed into
  collection 'reposage_sampleproject'." message.
