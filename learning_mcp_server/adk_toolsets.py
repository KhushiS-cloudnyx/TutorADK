"""ADK MCPToolset factories with role-scoped tool access."""

import sys

from google.adk.tools.mcp_tool import McpToolset, StdioConnectionParams
from mcp import StdioServerParameters

from config.model_config import PROJECT_ROOT


def create_learning_mcp_toolset(tool_names: list[str]) -> McpToolset:
    """Connect ADK to the official MCP server over a managed stdio subprocess."""
    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "learning_mcp_server.server"],
        cwd=str(PROJECT_ROOT),
    )
    return McpToolset(
        connection_params=StdioConnectionParams(
            server_params=server_params,
            timeout=15,
        ),
        tool_filter=tool_names,
        tool_list_cache_ttl_seconds=30,
    )
