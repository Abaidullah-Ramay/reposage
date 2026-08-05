"""
LangGraph state machine for the RepoSage agent.

An `assistant` node bound to tools, a `tools` node that executes them,
and a conditional edge that loops back to `assistant` until no more tool
calls are requested (standard ReAct pattern).
"""

from langchain_anthropic import ChatAnthropic
from langgraph.graph import StateGraph, START
from langgraph.prebuilt import ToolNode, tools_condition

from agent.state import AgentState
from agent.prompts import build_system_prompt
from agent.tools import search_codebase, find_tech_debt, generate_onboarding_doc
from config import settings

LOCAL_TOOLS = [search_codebase, find_tech_debt, generate_onboarding_doc]


def build_assistant_node(tools: list, repo_name: str, repo_local_path: str):
    """
    Build the `assistant` node function, closing over the full tool list
    (local tools + any MCP tools attached at runtime in Phase 4) and a
    system prompt scoped to the current repo.

    :param tools: Tools to bind to the LLM for this session.
    :param repo_name: Name of the repo currently being discussed.
    :param repo_local_path: Local filesystem path to the cloned repo.
    :return: A node function suitable for `StateGraph.add_node`.
    """
    llm = ChatAnthropic(model=settings.anthropic_model, api_key=settings.anthropic_api_key)
    llm_with_tools = llm.bind_tools(tools)
    system_prompt = build_system_prompt(repo_name, repo_local_path)

    def assistant(state: AgentState) -> dict:
        messages = [{"role": "system", "content": system_prompt}] + state["messages"]
        return {"messages": [llm_with_tools.invoke(messages)]}

    return assistant


def build_graph(repo_name: str, repo_local_path: str, extra_tools: list | None = None):
    """
    Compile the RepoSage LangGraph agent for a single chat session.

    :param repo_name: Name of the repo currently being discussed.
    :param repo_local_path: Local filesystem path to the cloned repo.
    :param extra_tools: Additional tools to bind alongside the local tools —
        used in Phase 4 to attach GitHub/Notion MCP tools. Leave as None
        for this phase.
    :return: A compiled LangGraph graph ready for `.invoke()`.
    """
    tools = LOCAL_TOOLS + (extra_tools or [])

    builder = StateGraph(AgentState)
    builder.add_node("assistant", build_assistant_node(tools, repo_name, repo_local_path))
    builder.add_node("tools", ToolNode(tools))

    builder.add_edge(START, "assistant")
    builder.add_conditional_edges("assistant", tools_condition)
    builder.add_edge("tools", "assistant")

    return builder.compile()
