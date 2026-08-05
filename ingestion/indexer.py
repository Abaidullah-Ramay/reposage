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
