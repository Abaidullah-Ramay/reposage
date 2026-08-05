# Phase 1 — Scaffold & environment setup

Read `CLAUDE.md` in the project root before doing anything else — it's the
project bible and everything below assumes its context.

## Goal

Set up the RepoSage project skeleton, environment, and configuration
layer. No agent logic yet — just the foundation everything else builds on.

## Environment (macOS, VS Code)

Run these first, in the project root:

```bash
uv venv reposage --python 3.12
source reposage/bin/activate
```

Confirm it worked: `python --version` should print `Python 3.12.x`.

## Deliverables

Create this folder structure:

```
agent/
ingestion/
integrations/
tests/
eval/
ui/
.github/workflows/
```

Add an empty `__init__.py` to `agent/`, `ingestion/`, `integrations/`,
`tests/`, and `eval/` (not `ui/` — that's a Streamlit app, not a package).

### `requirements.txt`

```
langgraph>=0.2.0
langchain>=0.3.0
langchain-anthropic>=0.3.0
langchain-openai>=0.2.0
langchain-qdrant>=0.2.0
qdrant-client>=1.11.0
langchain-mcp-adapters>=0.1.0
gitpython>=3.1.43
pydantic-settings>=2.5.0
python-dotenv>=1.0.1
tiktoken>=0.8.0
```

### `requirements-dev.txt`

```
-r requirements.txt
pytest>=8.3.0
ragas==0.2.15
langchain-community<0.4
datasets>=3.0.0
```

`ragas==0.2.15` is pinned deliberately alongside `langchain-community<0.4`:
newer `langchain-community` releases dropped a legacy VertexAI shim that
this ragas version imports at startup, which breaks the import entirely
if left unpinned. Keep this pin — don't "helpfully" upgrade it later.

### `config.py`

```python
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
```

### `.env.example`

```
# Choose "anthropic" or "openai" for the reasoning LLM
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=
ANTHROPIC_MODEL=claude-sonnet-4-6
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o

EMBEDDING_PROVIDER=openai
EMBEDDING_MODEL=text-embedding-3-small

QDRANT_URL=http://localhost:6333
QDRANT_API_KEY=
QDRANT_COLLECTION_PREFIX=reposage

GITHUB_PERSONAL_ACCESS_TOKEN=
NOTION_API_KEY=
NOTION_PARENT_PAGE_ID=
```

### `.gitignore`

```
__pycache__/
*.pyc
.env
reposage/
*.egg-info/
.qdrant_storage/
repos_cache/
.DS_Store
.pytest_cache/
```

(Note: `reposage/` here refers to the uv venv folder created above, not
the project root — since the venv lives *inside* the project root as a
subfolder of the same name, this line keeps it out of git.)

### `README.md`

Create a starter README with:
- Project title and one-paragraph description (agentic RAG assistant for
  codebase onboarding — see `CLAUDE.md` "What RepoSage is" for the exact
  framing)
- A "Status" section with a checklist of all 7 phases, all unchecked
  except Phase 1
- A placeholder "Setup" section (fill in properly in Phase 7)

## Validation gate (must pass before continuing)

```bash
python -c "from config import settings; print(settings.anthropic_model)"
```

Should print `claude-sonnet-4-6` with no errors.

## Commit

```bash
git init
git add .
git commit -m "Phase 1: project scaffold, config, environment"
```

## Before starting Phase 2

Tell the user, in your own words, before they hand you the next prompt:

- Docker Desktop should be installed and running on their Mac — Phase 2's
  smoke test doesn't strictly need it, but Phase 2's *validation* (real
  embedding + indexing) and everything from Phase 3 onward assumes a
  Qdrant instance is reachable. They can start it anytime before Phase 3
  with: `docker run -p 6333:6333 qdrant/qdrant`
- No API keys are needed yet for Phase 2 itself (chunking and cloning are
  local-only), but they'll need real `ANTHROPIC_API_KEY` and
  `OPENAI_API_KEY` values in `.env` before Phase 3.
