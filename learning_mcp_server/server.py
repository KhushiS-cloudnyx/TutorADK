"""Official MCP stdio server for the learning database."""

from mcp.server.fastmcp import FastMCP

from database.database import initialize_database
from learning_mcp_server import tools

mcp_server = FastMCP(
    name="personalized-learning-database",
    instructions=(
        "Provides validated access to student profiles, learning plans, "
        "progress, assessment history, and teacher escalations."
    ),
)

for tool in tools.MCP_TOOL_FUNCTIONS:
    mcp_server.tool(description=tool.__doc__ or tool.__name__)(tool)


def main() -> None:
    initialize_database()
    mcp_server.run(transport="stdio")


if __name__ == "__main__":
    main()
