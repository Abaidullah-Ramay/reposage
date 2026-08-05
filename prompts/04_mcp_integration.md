# Phase 4 — MCP integration

Read `CLAUDE.md` if you haven't already this session. This is where
RepoSage stops being read-only and starts *acting*: filing GitHub issues
from tech-debt findings, and publishing onboarding docs to Notion.

## Goal

Connect the agent to the official GitHub MCP server and the official
Notion MCP server via `langchain-mcp-adapters`, and rewrite `main.py` to
be async so it can fetch those MCP tools on startup.

## Deliverables

### `integrations/mcp_config.py`

```python
"""
MCP server configuration for RepoSage's external actions.

Connects to the official GitHub MCP server (for filing tech-debt issues)
and the official Notion MCP server (for publishing onboarding docs), via
`langchain-mcp-adapters`.
"""

from langchain_mcp_adapters.client import MultiServerMCPClient

from config import settings


def build_mcp_client() -> MultiServerMCPClient:
    """
    Configure (but do not yet connect) the MCP client for GitHub + Notion.

    GitHub's MCP server (github/github-mcp-server) runs locally via Docker,
    per its official docs. Notion's MCP server is a remote, streamable-HTTP
    endpoint.

    :return: A configured MultiServerMCPClient.
    """
    return MultiServerMCPClient({
        "github": {
            "command": "docker",
            "args": [
                "run", "-i", "--rm",
                "-e", "GITHUB_PERSONAL_ACCESS_TOKEN",
                "ghcr.io/github/github-mcp-server",
            ],
            "env": {"GITHUB_PERSONAL_ACCESS_TOKEN": settings.github_personal_access_token},
            "transport": "stdio",
        },
        "notion": {
            "url": "https://mcp.notion.com/mcp",
            "transport": "streamable_http",
            "headers": {"Authorization": f"Bearer {settings.notion_api_key}"},
        },
    })


async def get_mcp_tools() -> list:
    """
    Fetch the full tool list from both configured MCP servers.

    :return: List of LangChain-compatible tool objects (GitHub + Notion
        tools combined), ready to bind onto the agent alongside the local
        tools in agent/tools.py.
    """
    client = build_mcp_client()
    return await client.get_tools()
```

### `main.py` (project root — replaces the Phase 3 version)

```python
"""
CLI entrypoint for RepoSage.

Ensures the target repo is ingested, connects to the GitHub + Notion MCP
servers, then starts an interactive chat loop against the RepoSage agent.

Usage:
    python main.py --repo https://github.com/owner/repo
"""

import argparse
import asyncio

from langchain_core.messages import HumanMessage

from agent.graph import build_graph
from ingestion.clone import repo_name_from_url, clone_or_pull_repo
from ingestion.indexer import get_qdrant_client, collection_name
from ingest import ingest_repo
from integrations.mcp_config import get_mcp_tools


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


async def chat_loop(repo_name: str, repo_local_path: str) -> None:
    """Run an interactive REPL against the RepoSage agent for one repo."""
    try:
        mcp_tools = await get_mcp_tools()
        print(f"Connected to MCP servers: {len(mcp_tools)} tools available (GitHub + Notion).")
    except Exception as exc:
        print(f"Could not connect to MCP servers ({exc}); continuing without them.")
        mcp_tools = []

    graph = build_graph(repo_name, repo_local_path, extra_tools=mcp_tools)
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
        state = await graph.ainvoke(state)
        print(state["messages"][-1].content, "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True, help="GitHub repo URL to chat with")
    args = parser.parse_args()

    name, local_path = ensure_indexed(args.repo)
    asyncio.run(chat_loop(name, local_path))
```

Note the graceful degradation in `chat_loop`: if either MCP server is
unreachable (Docker not running, bad token, etc.), it logs a warning and
continues with only the local tools rather than crashing. Keep that
behavior — don't make MCP connectivity a hard requirement to run the CLI.

## Validation gate

1. `pytest tests/ -v` — should still all pass (MCP code isn't exercised
   by the unit test suite).
2. Confirm the config loads:
   ```bash
   python -c "from integrations.mcp_config import build_mcp_client; print(type(build_mcp_client()).__name__)"
   ```
   Should print `MultiServerMCPClient` with no errors.
3. Run the CLI and confirm it either connects or degrades gracefully:
   ```bash
   python main.py --repo https://github.com/pypa/sampleproject
   ```
   You should see either "Connected to MCP servers: N tools available"
   or a "Could not connect to MCP servers (...); continuing without
   them." message — either is fine at this stage, but if credentials are
   set up correctly, confirm you see the connected message.
4. If GitHub/Notion credentials are set up, optionally test end-to-end on
   a **throwaway repo/page you don't mind creating real issues/docs in**:
   ask "any tech debt here?" then confirm filing an issue when asked.

## Commit

```bash
git add .
git commit -m "Phase 4: GitHub + Notion MCP integration"
```

## Before starting Phase 5

Tell the user, before they hand you the next prompt:

- Install the eval/test dependencies if not already done:
  ```bash
  uv pip install -r requirements-dev.txt
  ```
- Phase 5's RAGAS evaluation makes **real, billed** Anthropic + OpenAI API
  calls — nothing to set up beyond the keys already in `.env`, but flag
  that running it costs a small amount of money each time.
