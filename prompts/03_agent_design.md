# Phase 3 — Agent design

Read `CLAUDE.md` if you haven't already this session. This phase builds
the actual chat agent: a LangGraph ReAct loop with three tools, plus a
CLI so you can talk to it. MCP (GitHub issues, Notion docs) is **not**
wired in yet — that's Phase 4. For now the agent only reads/analyzes; it
doesn't take external actions.

## Goal

A working terminal chat loop where a developer can ask questions about an
indexed repo, ask for a tech-debt report, and ask for an onboarding doc.

## Deliverables

### `agent/state.py`

```python
"""
Shared state schema for the RepoSage LangGraph agent.
"""

from typing import TypedDict, Annotated, Optional
from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    repo_url: Optional[str]
    repo_local_path: Optional[str]
    collection_name: Optional[str]
    indexed: bool
```

### `agent/prompts.py`

```python
"""System prompt for the RepoSage agent."""

SYSTEM_PROMPT_TEMPLATE = """
You are RepoSage, an AI assistant that helps developers understand and
maintain a codebase that has already been indexed for retrieval.

You are currently working with the repo:
- repo_name: "{repo_name}"         (pass this to search_codebase and generate_onboarding_doc)
- repo_local_path: "{repo_local_path}"   (pass this to find_tech_debt)

You have access to these tools:

- search_codebase(repo_name, query, k): semantic search over the indexed
  repo. Use this whenever the user asks a "where/how/why" question about
  the code.
- find_tech_debt(repo_local_path): scans the repo for TODO/FIXME comments
  and functions or classes with no docstring. Use this when asked about
  tech debt, cleanup, or code quality — and offer to file GitHub issues
  for what it finds.
- generate_onboarding_doc(repo_name): produces a structured onboarding
  document (architecture overview, key modules, setup) from the indexed
  repo. Use this when asked for onboarding docs, an architecture summary,
  or a README-style overview — and offer to publish it to Notion.

Rules:
1. Always ground answers about the code in what search_codebase actually
   returns — never invent file paths, function names, or behaviour.
2. Cite the file path (and function/class name where relevant) for any
   claim about the code.
3. Before filing issues or publishing docs (once those tools are
   available), confirm with the user what will be created and where.
"""


def build_system_prompt(repo_name: str, repo_local_path: str) -> str:
    """
    Fill in the system prompt template for a specific chat session.

    :param repo_name: Name of the repo currently being discussed.
    :param repo_local_path: Local filesystem path to the cloned repo.
    :return: The formatted system prompt string.
    """
    return SYSTEM_PROMPT_TEMPLATE.format(repo_name=repo_name, repo_local_path=repo_local_path)
```

### `agent/tools.py`

```python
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
```

### `agent/graph.py`

```python
"""
LangGraph state machine for the RepoSage agent.

An `assistant` node bound to tools, a `tools` node that executes them,
and a conditional edge that loops back to `assistant` until no more tool
calls are requested (standard ReAct pattern).
"""

from langchain_anthropic import ChatAnthropic
from langgraph.graph import StateGraph, START
from langgraph.prebuilt import ToolNode, tools_condition

from agent.state import AgentState
from agent.prompts import build_system_prompt
from agent.tools import search_codebase, find_tech_debt, generate_onboarding_doc
from config import settings

LOCAL_TOOLS = [search_codebase, find_tech_debt, generate_onboarding_doc]


def build_assistant_node(tools: list, repo_name: str, repo_local_path: str):
    """
    Build the `assistant` node function, closing over the full tool list
    (local tools + any MCP tools attached at runtime in Phase 4) and a
    system prompt scoped to the current repo.

    :param tools: Tools to bind to the LLM for this session.
    :param repo_name: Name of the repo currently being discussed.
    :param repo_local_path: Local filesystem path to the cloned repo.
    :return: A node function suitable for `StateGraph.add_node`.
    """
    llm = ChatAnthropic(model=settings.anthropic_model, api_key=settings.anthropic_api_key)
    llm_with_tools = llm.bind_tools(tools)
    system_prompt = build_system_prompt(repo_name, repo_local_path)

    def assistant(state: AgentState) -> dict:
        messages = [{"role": "system", "content": system_prompt}] + state["messages"]
        return {"messages": [llm_with_tools.invoke(messages)]}

    return assistant


def build_graph(repo_name: str, repo_local_path: str, extra_tools: list | None = None):
    """
    Compile the RepoSage LangGraph agent for a single chat session.

    :param repo_name: Name of the repo currently being discussed.
    :param repo_local_path: Local filesystem path to the cloned repo.
    :param extra_tools: Additional tools to bind alongside the local tools —
        used in Phase 4 to attach GitHub/Notion MCP tools. Leave as None
        for this phase.
    :return: A compiled LangGraph graph ready for `.invoke()`.
    """
    tools = LOCAL_TOOLS + (extra_tools or [])

    builder = StateGraph(AgentState)
    builder.add_node("assistant", build_assistant_node(tools, repo_name, repo_local_path))
    builder.add_node("tools", ToolNode(tools))

    builder.add_edge(START, "assistant")
    builder.add_conditional_edges("assistant", tools_condition)
    builder.add_edge("tools", "assistant")

    return builder.compile()
```

### `main.py` (project root — sync version for this phase; Phase 4 will replace it)

```python
"""
CLI entrypoint for RepoSage.

Ensures the target repo is ingested, then starts an interactive chat loop
against the RepoSage agent. MCP tools (GitHub issues, Notion docs) are
NOT wired in yet — this version runs with only the local tools:
search_codebase, find_tech_debt, generate_onboarding_doc. Phase 4 replaces
this file with an async version that also connects to MCP servers.

Usage:
    python main.py --repo https://github.com/owner/repo
"""

import argparse

from langchain_core.messages import HumanMessage

from agent.graph import build_graph
from ingestion.clone import repo_name_from_url, clone_or_pull_repo
from ingestion.indexer import get_qdrant_client, collection_name
from ingest import ingest_repo


def ensure_indexed(repo_url: str) -> tuple[str, str]:
    """
    Ingest the repo if it hasn't been indexed yet.

    :param repo_url: HTTPS URL of the GitHub repo to chat with.
    :return: Tuple of (repo_name, local filesystem path to the cloned repo).
    """
    repo_name = repo_name_from_url(repo_url)
    client = get_qdrant_client()

    if client.collection_exists(collection_name(repo_name)):
        print(f"'{repo_name}' is already indexed.")
        local_path = clone_or_pull_repo(repo_url)
    else:
        print(f"'{repo_name}' hasn't been indexed yet — ingesting now...")
        _, local_path = ingest_repo(repo_url)

    return repo_name, str(local_path)


def chat_loop(repo_name: str, repo_local_path: str) -> None:
    """Run an interactive REPL against the RepoSage agent for one repo."""
    graph = build_graph(repo_name, repo_local_path)
    state = {
        "messages": [],
        "repo_url": None,
        "repo_local_path": repo_local_path,
        "collection_name": repo_name,
        "indexed": True,
    }

    print(f"\nRepoSage is ready for '{repo_name}'. Ask a question (Ctrl+C to quit).\n")
    while True:
        try:
            user_input = input("> ")
        except (KeyboardInterrupt, EOFError):
            break

        state["messages"].append(HumanMessage(content=user_input))
        state = graph.invoke(state)
        print(state["messages"][-1].content, "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True, help="GitHub repo URL to chat with")
    args = parser.parse_args()

    name, local_path = ensure_indexed(args.repo)
    chat_loop(name, local_path)
```

### `tests/test_find_tech_debt.py`

```python
"""Unit tests for agent/tools.py::find_tech_debt (deterministic, no LLM calls)."""

from agent.tools import find_tech_debt


def test_find_tech_debt_flags_todo_and_missing_docstrings(tmp_path):
    (tmp_path / "sample.py").write_text('''
def documented():
    """Has a docstring."""
    return 1

def undocumented():
    return 2

# TODO: refactor this before release
class Widget:
    def render(self):
        pass
''')

    findings = find_tech_debt.invoke({"repo_local_path": str(tmp_path)})

    assert any(f["kind"] == "todo" for f in findings)
    assert any(f["kind"] == "missing_docstring" and "undocumented" in f["detail"] for f in findings)
    assert any(f["kind"] == "missing_docstring" and "Widget" in f["detail"] for f in findings)
    # documented() should NOT be flagged
    assert not any("'documented'" in f["detail"] for f in findings)


def test_find_tech_debt_empty_repo_returns_no_findings(tmp_path):
    findings = find_tech_debt.invoke({"repo_local_path": str(tmp_path)})
    assert findings == []
```

## Validation gate

1. `pytest tests/ -v` — all tests (from Phase 2 and this phase) should pass.
2. Confirm Qdrant is running and `python ingest.py https://github.com/pypa/sampleproject`
   has been run (per the note at the end of Phase 2) so there's real data
   to query.
3. Manual chat test:
   ```bash
   python main.py --repo https://github.com/pypa/sampleproject
   ```
   Ask it: "What does the add_one function do?" — it should call
   `search_codebase` and answer with a grounded, cited response. Then ask:
   "Any tech debt I should know about?" — it should call `find_tech_debt`
   and list real findings (undocumented functions/classes).

## Commit

```bash
git add .
git commit -m "Phase 3: LangGraph agent (search, tech debt, onboarding docs) + CLI"
```

## Before starting Phase 4

Tell the user, before they hand you the next prompt:

- Docker Desktop needs to stay running — Phase 4's GitHub MCP server runs
  as a Docker container (`ghcr.io/github/github-mcp-server`), pulled and
  started automatically by `langchain-mcp-adapters`, but Docker itself
  must already be running.
- They need a **GitHub personal access token** with `repo` scope, set as
  `GITHUB_PERSONAL_ACCESS_TOKEN` in `.env`. Create one at
  github.com → Settings → Developer settings → Personal access tokens.
- They need a **Notion internal integration token**, set as
  `NOTION_API_KEY` in `.env`, created at notion.so/my-integrations —
  and they must share the specific Notion page they want docs published
  under with that integration, then put that page's ID in
  `NOTION_PARENT_PAGE_ID`.
- If they'd rather skip GitHub/Notion setup for now, that's fine —
  `main.py` in Phase 4 is written to degrade gracefully (search + doc
  generation still work; issue filing and publishing just won't be
  available until those credentials are added later).
