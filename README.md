# RepoSage

[![Tests](https://github.com/Abaidullah-Ramay/reposage/actions/workflows/tests.yml/badge.svg)](https://github.com/Abaidullah-Ramay/reposage/actions/workflows/tests.yml)

RepoSage is an agentic RAG assistant that ingests a GitHub repository and lets a
developer chat with it. Ask "where/how/why" questions about the code and get
answers grounded in the actual source, with file citations. Ask for a tech-debt
report and get a deterministic scan for TODO/FIXME comments and undocumented
functions and classes. Ask for an onboarding doc and get a structured
architecture overview synthesized from the indexed repo.

Then it *acts* on what it finds: RepoSage files GitHub issues for tech debt and
publishes onboarding docs to Notion through the Model Context Protocol (MCP),
using the official GitHub and Notion MCP servers rather than bespoke API
wrappers. It confirms with you before writing anything.

Two interfaces, both thin shells around the same LangGraph agent — there is one
agent implementation, not two:

- **CLI chat REPL** — `main.py`, for working in the terminal.
- **Streamlit browser chat UI** — `ui/app.py`, for demos and walkthroughs.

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

Python files are chunked at function and class boundaries using the `ast`
module, so every retrieved chunk is a semantically complete unit rather than an
arbitrary slice of text. Markdown and text docs are split by header-delimited
section. Each repo gets its own Qdrant collection, named `reposage_<repo_name>`.

## Tech stack

| Concern | Choice | Why |
|---|---|---|
| Language / env | Python 3.12, managed with `uv` | modern, fast, reproducible |
| Reasoning LLM | Claude API (`langchain-anthropic`), primary | strong tool-calling; swappable to OpenAI via one config value |
| Embeddings | OpenAI `text-embedding-3-small` | cheap, solid quality |
| Vector store | Qdrant (Docker for local dev) | production-grade |
| Orchestration | LangGraph, ReAct-style (`assistant` ⇄ `tools` loop) | standard agentic pattern |
| Code chunking | AST-based (Python `ast` module), split at function/class boundaries | far better retrieval than fixed-size windows |
| External actions | Official GitHub MCP server + official Notion MCP server, via `langchain-mcp-adapters` | genuine MCP protocol usage, not bespoke API wrappers |
| UI | Streamlit chat interface | fastest path to a demoable browser UI |
| Testing | pytest (deterministic tools) + RAGAS (RAG quality) | different tools test different things |
| CI | GitHub Actions running pytest on push | |

## Setup

**Prerequisites**: Docker (for Qdrant and the GitHub MCP server) and Node.js
(the Notion MCP server runs via `npx`).

```bash
git clone https://github.com/Abaidullah-Ramay/reposage.git
cd reposage
uv venv reposage --python 3.12
source reposage/bin/activate
uv pip install -r requirements.txt
cp .env.example .env   # then fill in your API keys and tokens
docker run -p 6333:6333 qdrant/qdrant   # in a separate terminal
```

`ANTHROPIC_API_KEY` and `OPENAI_API_KEY` are required. The MCP credentials
(`GITHUB_PERSONAL_ACCESS_TOKEN`, `NOTION_API_KEY`, `NOTION_PARENT_PAGE_ID`) are
optional — without them, search, tech-debt scanning, and doc generation all
still work, and only issue filing and Notion publishing are unavailable. Both
entrypoints degrade gracefully rather than refusing to start.

To enable MCP actions:

- **GitHub** — a personal access token with `repo` scope.
- **Notion** — an internal integration token from
  [notion.so/my-integrations](https://www.notion.so/my-integrations). Share the
  page you want docs published under with that integration (page **⋯ →
  Connections**), then put that page's ID in `NOTION_PARENT_PAGE_ID`. RepoSage
  runs the official Notion MCP server locally over stdio, because Notion's
  hosted MCP endpoint is OAuth-only and rejects integration tokens.

## Usage

```bash
# One-time ingestion (both entrypoints also ingest on demand)
python ingest.py https://github.com/<owner>/<repo>

# CLI
python main.py --repo https://github.com/<owner>/<repo>

# Browser UI
streamlit run ui/app.py
```

In the Streamlit UI, paste a repo URL in the sidebar and click **Load repo**.

## Testing & evaluation

Two different things need testing here, and they use different tools on purpose.

```bash
uv pip install -r requirements-dev.txt
pytest tests/ -v                 # deterministic tools, no API keys needed
python -m eval.run_ragas_eval    # RAG quality, real API calls, has a cost
```

`pytest` covers the deterministic logic — AST chunking, tech-debt scanning, URL
parsing — and runs with no network access and no API keys. That's what CI
executes on every push.

RAGAS covers what pytest can't: whether retrieval and generation are actually
any good. It scores faithfulness, answer relevancy, and context precision
against a hand-curated Q&A set in `eval/qa_dataset.py`, and writes per-question
results to `eval/results.csv`. It makes real, billed Anthropic and OpenAI calls.
Most recent run:

| Metric | Score |
|---|---|
| Faithfulness | 0.94 |
| Answer relevancy | 0.86 |
| Context precision | 0.85 |

### Version pins worth keeping

Two pins in the requirements files are deliberate, and upgrading them breaks the
build:

- **`ragas==0.2.15` with `langchain-community<0.4`** — newer
  `langchain-community` releases dropped a legacy VertexAI shim that this ragas
  version imports at startup, which breaks the import entirely.
- **`mcp<2`** — `langchain-mcp-adapters` declares `mcp>=1.24.0` with no upper
  bound, but `mcp` 2.0.0 removed `RequestContext` from `mcp.shared.context`,
  which the adapter imports at module load.

## Demo

```
$ python main.py --repo https://github.com/pypa/sampleproject
'sampleproject' is already indexed.
Connected to MCP servers: 66 tools available (GitHub + Notion).

RepoSage is ready for 'sampleproject'. Ask a question (Ctrl+C to quit).

> What does the add_one function do, and where is it defined?

The add_one function is defined in src/sample/simple.py:

    def add_one(number):
        return number + 1

It takes a numeric argument and returns it incremented by 1. It's covered by a
unit test in tests/test_simple.py (TestSimple.test_add_one), which asserts
add_one(5) == 6.

> Any tech debt I should know about?

No TODO/FIXME comments, but 6 missing docstrings:

  noxfile.py:24            function lint
  noxfile.py:33            function build_and_check_dists
  noxfile.py:44            function tests
  tests/test_simple.py:10  class TestSimple
  tests/test_simple.py:12  function test_add_one
  src/sample/simple.py:1   function add_one

Want me to file GitHub issues for these? I could file one issue per file, or a
single consolidated issue. Let me know which repo (owner/name) to file against.

> File one consolidated issue in <owner>/<repo>, titled "Add missing docstrings"

Done — created issue #1: "Add missing docstrings" in <owner>/<repo>, listing
all 6 findings with file and line references.

> Now generate an onboarding doc and publish it to Notion

Done. Published "sampleproject onboarding" as a child page under your
configured parent page, with Overview, Architecture, Key Modules, and Setup
sections generated from the indexed repo.
```

Note that RepoSage asked *which* repo to file against and waited for
confirmation before writing anything. That's enforced at the prompt level, so it
never files or publishes unprompted.

## License

MIT — see [LICENSE](LICENSE).
