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
