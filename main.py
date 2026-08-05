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
