# RepoSage

RepoSage is an agentic RAG assistant that ingests a GitHub repository and lets a
developer chat with it: ask "where/how/why" questions about the code, get a list of
tech debt (TODOs, undocumented functions and classes), and generate an onboarding
doc — then *act* on what it finds by filing GitHub issues and publishing docs to
Notion via the Model Context Protocol (MCP). Instead of hunting for
vulnerabilities, it helps new engineers get oriented in an unfamiliar codebase and
keeps documentation honest.

There are two ways to talk to it, both thin shells around the same LangGraph
agent: a CLI chat REPL (`main.py`) and a Streamlit browser chat UI (`ui/app.py`).

## Status

- [x] Phase 1 — Scaffold & environment
- [x] Phase 2 — Ingestion pipeline (clone, AST chunker, Qdrant indexer)
- [x] Phase 3 — Agent design (LangGraph tools + graph, CLI entrypoint)
- [x] Phase 4 — MCP integration (GitHub + Notion)
- [ ] Phase 5 — Evaluation (pytest suite, RAGAS harness)
- [ ] Phase 6 — Streamlit UI
- [ ] Phase 7 — Polish & demo

## Setup

> Placeholder — full setup instructions land in Phase 7.

```bash
uv venv reposage --python 3.12
source reposage/bin/activate
uv pip install -r requirements.txt
uv pip install -r requirements-dev.txt
cp .env.example .env   # then fill in your API keys
```

## Tech stack

Python 3.12 (`uv`) · LangGraph · Claude API (swappable to OpenAI) · OpenAI
`text-embedding-3-small` · Qdrant · MCP (GitHub + Notion servers) · Streamlit ·
pytest + RAGAS.

See [CLAUDE.md](CLAUDE.md) for the full project bible.

## License

See [LICENSE](LICENSE) — added in Phase 7.
