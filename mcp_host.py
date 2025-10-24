#!/usr/bin/env python3
"""
MCP Host - Manages multiple MCP client connections
The AI application that coordinates and manages one or multiple MCP clients.
Each MCP client maintains a connection to exactly one MCP server.

https://modelcontextprotocol.io/docs/learn/architecture
"""

import json
from contextlib import AsyncExitStack
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class MCPHost:
    """MCP Host that manages multiple MCP client connections.
    Each client maintains a connection to exactly one MCP server.
    """

    def __init__(self):
        self.sessions = {}  # server_name -> session
        self.exit_stack = AsyncExitStack()  # manage connections for proper closure/cleanup
        self.tools = []
        self.tool_to_server = {}  # tool_name -> server_name mapping

    @staticmethod
    def load_config(config_path: str = "mcp_config.json") -> dict:
        """
        Load MCP configuration from JSON file

        Args:
            config_path: Path to the MCP configuration file

        Returns:
            Configuration dictionary, or None if loading failed
        """
        try:
            with open(config_path, 'r') as f:
                return json.load(f)
        except FileNotFoundError:
            print(f"❌ Config file not found: {config_path}")
            return None
        except json.JSONDecodeError as e:
            print(f"❌ Invalid JSON in config file: {e}")
            return None

    async def connect_to_servers(self, config: dict, env_vars: dict = None) -> int:
        """
        Connect to all enabled MCP servers from configuration

        Args:
            config: MCP configuration dictionary with mcpServers section
            env_vars: Base environment variables to merge with server-specific env

        Returns:
            Number of successfully connected servers
        """
        import os

        mcp_servers = config.get("mcpServers", {})
        connected_count = 0
        base_env = env_vars or os.environ

        for server_name, server_config in mcp_servers.items():
            if not server_config.get("enabled", True):
                print(f"⏭️  Skipping disabled server: {server_name}")
                continue

            print(f"🔌 Connecting to '{server_name}'...")
            print(f"   Description: {server_config.get('description', 'N/A')}")

            # Merge environment variables
            server_env = {**base_env, **server_config.get("env", {})}

            success = await self.connect_to_server(
                server_name=server_name,
                command=server_config["command"],
                args=server_config["args"],
                env=server_env
            )

            if success:
                connected_count += 1

        return connected_count

    async def connect_to_server(self, server_name: str, command: str, args: list[str], env: dict = None):
        """Connect to an MCP server via stdio"""
        server_params = StdioServerParameters(
            command=command,
            args=args,
            env=env or {}
        )

        try:
            stdio_transport = await self.exit_stack.enter_async_context(stdio_client(server_params))
            stdio, write = stdio_transport
            session = await self.exit_stack.enter_async_context(ClientSession(stdio, write))

            await session.initialize()
            print(f"✅ Connected to '{server_name}' MCP server")

            # Load available tools
            response = await session.list_tools()
            server_tools = response.tools

            # Store session
            self.sessions[server_name] = session

            # Add tools and track which server they belong to
            for tool in server_tools:
                self.tools.append(tool)
                self.tool_to_server[tool.name] = server_name
                print(f"  • {tool.name}: {tool.description}")

            print()
            return True

        except Exception as e:
            print(f"❌ Failed to connect to '{server_name}': {e}")
            return False

    async def call_tool(self, tool_name: str, arguments: dict):
        """Call an MCP tool and return the result"""
        # Find which server has this tool
        server_name = self.tool_to_server.get(tool_name)
        if not server_name or server_name not in self.sessions:
            return f"Error: Tool '{tool_name}' not found or server not connected"

        session = self.sessions[server_name]
        result = await session.call_tool(tool_name, arguments)

        # Extract text content
        text_results = []
        for content in result.content:
            if hasattr(content, 'text'):
                text_results.append(content.text)

        return "\n".join(text_results)

    def get_tools_for_openai(self):
        """Convert MCP tools to OpenAI function calling format"""
        openai_tools = []
        for tool in self.tools:
            openai_tools.append({
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.inputSchema
                }
            })
        return openai_tools

    async def cleanup(self):
        """Cleanup and close connections"""
        await self.exit_stack.aclose()