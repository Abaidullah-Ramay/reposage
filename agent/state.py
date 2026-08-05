"""
Shared state schema for the RepoSage LangGraph agent.
"""

from typing import TypedDict, Annotated, Optional
from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    repo_url: Optional[str]
    repo_local_path: Optional[str]
    collection_name: Optional[str]
    indexed: bool
