# Phase 6 — Streamlit UI

Read `CLAUDE.md` if you haven't already this session. This phase adds a
browser-based chat interface on top of the exact same LangGraph agent
used by `main.py` — no second implementation, just a different shell
around `build_graph`.

## Goal

A Streamlit page with a sidebar field to paste a GitHub repo URL, a "Load
repo" button, and a chat interface below it — the thing you'll actually
screen-record for your portfolio demo.

## Add to `requirements.txt`

```
streamlit>=1.38.0
```

Then: `uv pip install -r requirements.txt`

## Deliverable: `ui/app.py`

```python
"""
Streamlit chat UI for RepoSage.

Wraps the same LangGraph agent used by main.py, but as a browser-based
chat interface instead of a terminal REPL. MCP tools are fetched once per
server process (cached) since Streamlit's execution model reruns the
whole script on every interaction.
"""

import asyncio

import streamlit as st
from langchain_core.messages import HumanMessage

from agent.graph import build_graph
from ingestion.clone import repo_name_from_url, clone_or_pull_repo
from ingestion.indexer import get_qdrant_client, collection_name
from ingest import ingest_repo
from integrations.mcp_config import get_mcp_tools

st.set_page_config(page_title="RepoSage", page_icon=":books:")
st.title("RepoSage")
st.caption("Chat with any GitHub repo — ask questions, find tech debt, generate onboarding docs.")


@st.cache_resource(show_spinner=False)
def load_mcp_tools() -> list:
    """
    Fetch MCP tools once per Streamlit server process and cache them —
    avoids reconnecting to GitHub/Notion MCP servers on every rerun.

    :return: List of LangChain-compatible MCP tools, or an empty list if
        the MCP servers couldn't be reached.
    """
    try:
        return asyncio.run(get_mcp_tools())
    except Exception:
        return []


def ensure_indexed(repo_url: str) -> tuple[str, str]:
    """
    Ingest the repo if it hasn't been indexed yet.

    :param repo_url: HTTPS URL of the GitHub repo to chat with.
    :return: Tuple of (repo_name, local filesystem path to the cloned repo).
    """
    repo_name = repo_name_from_url(repo_url)
    client = get_qdrant_client()
    if client.collection_exists(collection_name(repo_name)):
        local_path = clone_or_pull_repo(repo_url)
    else:
        _, local_path = ingest_repo(repo_url)
    return repo_name, str(local_path)


with st.sidebar:
    st.header("Repository")
    repo_url = st.text_input("GitHub repo URL", placeholder="https://github.com/owner/repo")
    load_clicked = st.button("Load repo", use_container_width=True)

if load_clicked and repo_url:
    with st.spinner(f"Indexing {repo_url} ..."):
        repo_name, repo_local_path = ensure_indexed(repo_url)
        mcp_tools = load_mcp_tools()
    st.session_state.repo_name = repo_name
    st.session_state.repo_local_path = repo_local_path
    st.session_state.messages = []
    st.session_state.graph = build_graph(repo_name, repo_local_path, extra_tools=mcp_tools)
    st.success(f"Ready — chatting with '{repo_name}'")

if "graph" not in st.session_state:
    st.info("Enter a GitHub repo URL in the sidebar and click 'Load repo' to get started.")
    st.stop()

for msg in st.session_state.messages:
    role = "user" if isinstance(msg, HumanMessage) else "assistant"
    with st.chat_message(role):
        st.markdown(msg.content)

if question := st.chat_input("Ask about the repo..."):
    st.session_state.messages.append(HumanMessage(content=question))
    with st.chat_message("user"):
        st.markdown(question)

    state = {
        "messages": st.session_state.messages,
        "repo_url": None,
        "repo_local_path": st.session_state.repo_local_path,
        "collection_name": st.session_state.repo_name,
        "indexed": True,
    }
    with st.spinner("Thinking..."):
        result = st.session_state.graph.invoke(state)

    st.session_state.messages = result["messages"]
    with st.chat_message("assistant"):
        st.markdown(result["messages"][-1].content)
```

**Why this design, in case you need to adapt it**: `build_graph` returns a
graph that supports both `.invoke()` and `.ainvoke()` — the UI uses the
synchronous `.invoke()` to avoid dealing with async inside Streamlit's
rerun-the-whole-script execution model. The one genuinely async thing
(fetching MCP tools) is wrapped in `asyncio.run(...)` inside a function
decorated with `@st.cache_resource`, so it only runs once per server
process rather than on every chat message.

## Validation gate

1. Confirm Qdrant is running.
2. Launch the app:
   ```bash
   streamlit run ui/app.py
   ```
3. In the browser: paste `https://github.com/pypa/sampleproject` in the
   sidebar, click "Load repo", wait for the success message, then ask the
   same two questions you tested in Phase 3's CLI ("What does add_one
   do?", "Any tech debt here?") — confirm the answers appear as chat
   bubbles and match what the CLI gave you.
4. Confirm re-asking a follow-up question keeps prior context (the chat
   history should persist across turns within the same loaded repo).

## Commit

```bash
git add .
git commit -m "Phase 6: Streamlit chat UI"
```

## Before starting Phase 7

Nothing new to install. Just have your GitHub username ready — Phase 7
adds a CI badge and license file that need it filled in.
