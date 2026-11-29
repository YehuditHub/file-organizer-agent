"""Entry point for PyInstaller (agent.exe). Dev: python -m agent.cli

`agent.exe --mcp-server` runs the local MCP server instead of the CLI,
so the exe needs no separate Python to host its own tools.
"""
import os
import sys

if __name__ == "__main__":
    if "--mcp-server" in sys.argv:
        from agent.mcp_server import main
        main()
        # The MCP SDK closes stdout on exit; in the frozen exe the normal interpreter
        # shutdown then fails flushing it. The server has nothing left to clean up.
        sys.stderr.flush()
        os._exit(0)
    else:
        from agent.cli import main
        main()
