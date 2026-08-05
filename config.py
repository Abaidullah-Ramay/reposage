"""
Central configuration for RepoSage, loaded from environment variables.
Copy `.env.example` to `.env` and fill in your own values.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # --- LLM provider (cloud-only per project decision) ---
    llm_provider: str = "anthropic"          # "anthropic" or "openai" — swappable
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-6"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o"

    # --- Embeddings ---
    embedding_provider: str = "openai"
    embedding_model: str = "text-embedding-3-small"

    # --- Vector store ---
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""
    qdrant_collection_prefix: str = "reposage"

    # --- GitHub MCP ---
    github_personal_access_token: str = ""

    # --- Notion MCP ---
    notion_api_key: str = ""
    notion_parent_page_id: str = ""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = Settings()
