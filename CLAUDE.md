# CLAUDE.md — RepoSage Project Bible

This is the single source of truth for building RepoSage. Read this in
full before starting any phase. Each phase has a corresponding prompt in
`prompts/0X_*.md` — paste one prompt per Claude Code session, in order,
and do not skip a phase's validation gate before moving to the next.

## What RepoSage is

RepoSage is an agentic RAG assistant that ingests a GitHub repository and
lets a developer chat with it: ask "where/how/why" questions about the
code, get a list of tech debt (TODOs, undocumented functions/classes), and
generate an onboarding doc — then *act* on what it finds by filing GitHub
issues and publishing docs to Notion via the Model Context Protocol (MCP).

It's the "developer productivity" sibling project to a security-scanning
tool — same audience, complementary angle: instead of finding
vulnerabilities, it helps new engineers get oriented and keeps docs honest.

**How the user interacts with it**: two ways, built in parallel —
1. A CLI chat REPL (`main.py`) — type questions in the terminal.
2. A Streamlit browser chat UI (`ui/app.py`) — same agent, chat bubbles,
   a sidebar field to paste a repo URL. This is the one to use for demos,
   screenshots, and a portfolio walkthrough.

Both are thin shells around the same LangGraph agent — there is exactly
one agent implementation (`agent/graph.py`), not two.

## Tech stack (locked decisions — do not deviate without a good reason)

| Concern | Choice | Why |
|---|---|---|
| Language / env | Python 3.12, managed with `uv` | modern, fast, reproducible |
| Reasoning LLM | Claude API (`langchain-anthropic`), primary | strong tool-calling; swappable to OpenAI via one config value |
| Embeddings | OpenAI `text-embedding-3-small` | cheap, solid quality |
| Vector store | Qdrant (Docker for local dev) | production-grade, already familiar |
| Orchestration | LangGraph, ReAct-style (`assistant` ⇄ `tools` loop) | same pattern as most agentic work in this space |
| Code chunking | AST-based (Python `ast` module), split at function/class boundaries | far better retrieval than fixed-size windows |
| External actions | Official GitHub MCP server + official Notion MCP server, via `langchain-mcp-adapters` | genuine MCP protocol usage, not bespoke API wrappers |
| UI | Streamlit chat interface | fastest path to a demoable browser UI |
| Testing | pytest (deterministic tools) + RAGAS (RAG quality: faithfulness, answer relevancy, context precision) | different tools test different things — don't conflate them |
| CI | GitHub Actions running pytest on push | shows engineering rigor |

## Environment setup (macOS + VS Code)

```bash
mkdir reposage && cd reposage
uv venv reposage --python 3.12
source reposage/bin/activate
```

All dependency installs from here on use `uv pip install ...` (not plain
`pip`) while this venv is active. Phase 1 creates `requirements.txt` and
`requirements-dev.txt`; install both once they exist:

```bash
uv pip install -r requirements.txt
uv pip install -r requirements-dev.txt   # adds pytest, ragas, langchain-community<0.4, datasets
```

## Project structure (target, by end of Phase 7)

```
reposage/
├── reposage/                 # the uv venv itself — do not commit
├── agent/
│   ├── state.py              # AgentState TypedDict
│   ├── prompts.py            # system prompt, templated per repo
│   ├── tools.py              # search_codebase, find_tech_debt, generate_onboarding_doc
│   └── graph.py               # LangGraph assistant/tools loop
├── ingestion/
│   ├── clone.py               # clone/pull a repo
│   ├── chunker.py              # AST-based chunking
│   └── indexer.py              # embed + upsert into Qdrant
├── integrations/
│   └── mcp_config.py          # GitHub MCP + Notion MCP client config
├── ui/
│   └── app.py                  # Streamlit chat UI
├── tests/                      # pytest, no API keys required
├── eval/
│   ├── qa_dataset.py           # hand-curated Q&A ground truth
│   └── run_ragas_eval.py       # RAGAS scoring harness
├── .github/workflows/tests.yml
├── config.py                   # pydantic-settings, all env vars
├── ingest.py                    # offline ingestion entrypoint (CLI)
├── main.py                       # CLI chat entrypoint
├── requirements.txt
├── requirements-dev.txt
├── .env.example
├── .gitignore
├── LICENSE
└── README.md
```

## Coding conventions

- Every public function/class gets a docstring in this style (Sphinx-style
  `:param:`/`:return:`), matching the reference implementations given in
  each phase's prompt:

  ```python
  def repo_name_from_url(repo_url: str) -> str:
      """
      Extract a filesystem-safe repo name from a GitHub URL.

      :param repo_url: HTTPS URL of the GitHub repo.
      :return: The repo name with any trailing ".git" removed.
      """
  ```
- Type hints everywhere.
- All configuration lives in `config.py` via `pydantic-settings` — never
  hardcode an API key or URL anywhere else.
- Deterministic logic (chunking, tech-debt scanning, URL parsing) must
  have pytest coverage that runs with **no** network access and **no**
  API keys. LLM/embedding-dependent logic (search, doc generation, RAGAS)
  is validated manually / with real credentials, not in the pytest suite.
- One Qdrant collection per repo, named `reposage_<repo_name>`.
- Git: commit at the end of every phase, only after that phase's
  validation gate passes, using the commit message given in that phase's
  prompt file.

## Architecture

```mermaid
flowchart TD
    A[GitHub repo URL] --> B[Clone + chunk<br/>split by function/class]
    B --> C[Embed + index<br/>one Qdrant collection per repo]
    C --> D[RepoSage agent<br/>search, tech debt, docs]
    D --> E[MCP actions<br/>GitHub issues, Notion docs]
    D --> F[CLI chat]
    D --> G[Streamlit chat UI]
```

## Phase roadmap

1. **Scaffold & environment** — folder structure, `config.py`, dependency files, git init
2. **Ingestion pipeline** — clone, AST chunker, Qdrant indexer, unit tests
3. **Agent design** — LangGraph tools + graph, CLI entrypoint (no MCP yet)
4. **MCP integration** — GitHub + Notion MCP wiring into the CLI
5. **Evaluation** — pytest suite finalized, RAGAS harness
6. **Streamlit UI** — browser chat interface, same agent
7. **Polish & demo** — README, diagram, CI, license, demo script

Each phase's prompt file ends with a note telling you what to set up
before starting the next one (API keys, Docker, tokens, etc.) — follow
those instructions from Claude Code as you go rather than referencing
this list.

## Environment variables (`.env`, created from `.env.example` in Phase 1)

```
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

## Non-goals for v1 (don't build these unless explicitly asked)

- Multiple repos loaded/chatted with simultaneously
- Chunking for languages other than Python (other files are still
  ingested as doc chunks if they're markdown/text, but not AST-parsed)
- Authentication or multi-user support in the Streamlit UI
- A hard graph-level interrupt before MCP actions — confirmation is
  enforced at the prompt level (the agent is instructed to ask first),
  not as a hard pause in the LangGraph state machine
