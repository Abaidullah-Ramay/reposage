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
