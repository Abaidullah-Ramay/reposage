"""
Agent tools for RepoSage.

search_codebase and find_tech_debt operate on an already-indexed repo
(see ingest.py). generate_onboarding_doc additionally calls the reasoning
LLM to synthesize a structured document from retrieved context.

GitHub issue filing and Notion publishing are provided separately as MCP
tools (see integrations/mcp_config.py, wired up in Phase 4) rather than
defined here, since they're served by external MCP servers rather than
local Python.
"""

import ast
import re
from pathlib import Path

from langchain_core.tools import tool
from langchain_core.messages import HumanMessage
from langchain_openai import OpenAIEmbeddings
from langchain_anthropic import ChatAnthropic

from config import settings
from ingestion.indexer import get_qdrant_client, collection_name

TODO_PATTERN = re.compile(r"#\s*(TODO|FIXME)[:\s](.+)", re.IGNORECASE)
SKIP_DIRS = {".git", "__pycache__", "venv", ".venv"}


def _embed_query(query: str) -> list[float]:
    embedder = OpenAIEmbeddings(model=settings.embedding_model, api_key=settings.openai_api_key)
    return embedder.embed_query(query)


@tool
def search_codebase(repo_name: str, query: str, k: int = 5) -> list[dict]:
    """
    Semantically search an indexed repo for chunks relevant to a query.

    :param repo_name: Name of the repo as passed to ingest.py (e.g. "sampleproject").
    :param query: Natural-language question about the codebase.
    :param k: Number of chunks to retrieve.
    :return: List of dicts with file_path, chunk_type, name, and content for
        each of the top-k matching chunks.
    """
    client = get_qdrant_client()
    collection = collection_name(repo_name)
    vector = _embed_query(query)

    results = client.query_points(collection_name=collection, query=vector, limit=k).points

    return [
        {
            "file_path": r.payload["file_path"],
            "chunk_type": r.payload["chunk_type"],
            "name": r.payload["name"],
            "content": r.payload["content"],
        }
        for r in results
    ]


@tool
def find_tech_debt(repo_local_path: str) -> list[dict]:
    """
    Scan a cloned repo for TODO/FIXME comments and functions/classes missing
    docstrings. This is a deterministic scan, not an LLM call, so results
    are reproducible.

    :param repo_local_path: Local filesystem path to the cloned repo
        (e.g. "repos_cache/sampleproject").
    :return: List of dicts with file_path, line, kind ("todo" or
        "missing_docstring"), and a short detail string for each finding.
    """
    findings: list[dict] = []
    root = Path(repo_local_path)

    for path in root.rglob("*.py"):
        if any(part in SKIP_DIRS for part in path.parts):
            continue

        text = path.read_text(encoding="utf-8", errors="ignore")
        rel_path = str(path.relative_to(root))

        for i, line in enumerate(text.splitlines(), start=1):
            match = TODO_PATTERN.search(line)
            if match:
                findings.append({
                    "file_path": rel_path,
                    "line": i,
                    "kind": "todo",
                    "detail": match.group(2).strip(),
                })

        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if ast.get_docstring(node) is None and not node.name.startswith("_"):
                    findings.append({
                        "file_path": rel_path,
                        "line": node.lineno,
                        "kind": "missing_docstring",
                        "detail": f"{type(node).__name__} '{node.name}' has no docstring",
                    })

    return findings


@tool
def generate_onboarding_doc(repo_name: str) -> str:
    """
    Generate a structured onboarding document for a repo by retrieving a
    broad sample of its indexed chunks and asking the reasoning LLM to
    synthesize an architecture overview, key modules summary, and setup
    guide from them.

    :param repo_name: Name of the repo as passed to ingest.py.
    :return: Markdown-formatted onboarding document.
    """
    client = get_qdrant_client()
    collection = collection_name(repo_name)

    # Pull a broad sample: module-level chunks + doc chunks give the best
    # overview signal without needing a specific query to search against.
    sample, _ = client.scroll(collection_name=collection, limit=40, with_payload=True)
    context = "\n\n---\n\n".join(
        f"[{p.payload['file_path']} :: {p.payload['chunk_type']} {p.payload['name']}]\n{p.payload['content']}"
        for p in sample
    )

    llm = ChatAnthropic(model=settings.anthropic_model, api_key=settings.anthropic_api_key)
    prompt = (
        "You are writing an onboarding document for a new engineer joining "
        "this codebase. Using only the context below, write a Markdown doc "
        "with sections: Overview, Architecture, Key Modules, Setup. Do not "
        "invent details not supported by the context.\n\n"
        f"CONTEXT:\n{context}"
    )
    response = llm.invoke([HumanMessage(content=prompt)])
    return getattr(response, "content", str(response))
