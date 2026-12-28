"""
What this file does: Entry point exporting separated read-only and write-only ClearClaim MCP servers (`12.1` & `12.2`).
Where data comes from: `mcp_server/read_tools.py` and `mcp_server/write_tools.py`.
What we do: Keeps read tools (`create_read_mcp_server`) completely separate from payout tools (`create_write_mcp_server`).
What we pass next: Serves the read-only MCP server by default when run standalone.
"""

from mcp.server.mcpserver import MCPServer

from mcp_server.read_tools import create_read_mcp_server
from mcp_server.write_tools import create_write_mcp_server


def create_clearclaim_mcp_server() -> MCPServer:
    """Return the default read-only MCP server (least privilege)."""
    return create_read_mcp_server()


mcp_server = create_clearclaim_mcp_server()

__all__ = [
    "create_clearclaim_mcp_server",
    "create_read_mcp_server",
    "create_write_mcp_server",
    "mcp_server",
]

if __name__ == "__main__":  # pragma: no cover
    mcp_server.run()
