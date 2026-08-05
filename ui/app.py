"""
Streamlit chat UI for RepoSage.

Wraps the same LangGraph agent used by main.py, but as a browser-based
chat interface instead of a terminal REPL. MCP tools are fetched once per
server process (cached) since Streamlit's execution model reruns the
whole script on every interaction.
"""

import asyncio
import sys
from pathlib import Path

# `streamlit run ui/app.py` puts ui/ on sys.path, not the project root, so the
# root-level imports below (agent, ingestion, config, ...) need the root added
# explicitly. Must happen before those imports.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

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


def message_text(message: BaseMessage) -> str:
    """
    Extract the displayable text from a message.

    Claude replies arrive as a list of content blocks (`thinking`, `text`,
    `tool_use`) rather than a plain string, so handing `.content` straight to
    `st.markdown` would dump raw dicts — including base64 thinking
    signatures — into the chat. Only `text` blocks are user-facing.

    :param message: Any LangChain message.
    :return: The message's text content, or "" if it carries none.
    """
    content = message.content
    if isinstance(content, str):
        return content
    return "\n\n".join(
        block.get("text", "")
        for block in content
        if isinstance(block, dict) and block.get("type") == "text"
    ).strip()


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

# Replay the conversation, skipping internal plumbing: ToolMessages hold raw
# JSON tool results, and an AIMessage that only requested a tool call has no
# text of its own. Neither belongs in the chat transcript.
for msg in st.session_state.messages:
    if isinstance(msg, HumanMessage):
        with st.chat_message("user"):
            st.markdown(message_text(msg))
    elif isinstance(msg, AIMessage) and (text := message_text(msg)):
        with st.chat_message("assistant"):
            st.markdown(text)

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
        st.markdown(message_text(result["messages"][-1]))
