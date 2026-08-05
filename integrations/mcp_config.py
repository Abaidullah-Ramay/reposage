"""
MCP server configuration for RepoSage's external actions.

Connects to the official GitHub MCP server (for filing tech-debt issues)
and the official Notion MCP server (for publishing onboarding docs), via
`langchain-mcp-adapters`.
"""

import json
import os
import shutil

from langchain_mcp_adapters.client import MultiServerMCPClient

from config import settings

NOTION_VERSION = "2022-06-28"


def build_mcp_client() -> MultiServerMCPClient:
    """
    Configure (but do not yet connect) the MCP client for GitHub + Notion.

    Both official servers run locally over stdio: GitHub's
    (github/github-mcp-server) via Docker, and Notion's
    (@notionhq/notion-mcp-server) via npx.

    Notion also hosts a remote streamable-HTTP endpoint at
    https://mcp.notion.com/mcp, but that one is OAuth-only — it rejects an
    internal integration token with 401, and a local script has no way to
    complete a browser redirect flow. The npx server is the same official
    server, self-hosted, and it authenticates with the integration token in
    `NOTION_API_KEY`.

    :return: A configured MultiServerMCPClient.
    """
    notion_headers = {
        "Authorization": f"Bearer {settings.notion_api_key}",
        "Notion-Version": NOTION_VERSION,
    }

    return MultiServerMCPClient({
        "github": {
            "command": "docker",
            "args": [
                "run", "-i", "--rm",
                "-e", "GITHUB_PERSONAL_ACCESS_TOKEN",
                "ghcr.io/github/github-mcp-server",
            ],
            "env": {"GITHUB_PERSONAL_ACCESS_TOKEN": settings.github_personal_access_token},
            "transport": "stdio",
        },
        "notion": {
            "command": shutil.which("npx") or "npx",
            "args": ["-y", "@notionhq/notion-mcp-server"],
            # `env` replaces the child process environment wholesale rather than
            # extending it, so PATH has to be passed through explicitly or node
            # can't find its own tooling. NOTION_TOKEN covers newer versions of
            # the server, OPENAPI_MCP_HEADERS older ones.
            "env": {
                "PATH": os.environ.get("PATH", ""),
                "NOTION_TOKEN": settings.notion_api_key,
                "OPENAPI_MCP_HEADERS": json.dumps(notion_headers),
            },
            "transport": "stdio",
        },
    })


async def get_mcp_tools() -> list:
    """
    Fetch the full tool list from both configured MCP servers.

    :return: List of LangChain-compatible tool objects (GitHub + Notion
        tools combined), ready to bind onto the agent alongside the local
        tools in agent/tools.py.
    """
    client = build_mcp_client()
    return await client.get_tools()
