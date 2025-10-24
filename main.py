#!/usr/bin/env python3
"""
MCP Demo - Main Entry Point
Connects to MCP servers and runs an LLM agent that can use MCP tools

DEMO QUERIES:
- Give me the best hotels in Paris on airbnb
- Create a text file paris_hotels_top.txt and ingest the summary inside with the hotels sorted by rating
- Create a task with high priority to visit the best place
- Show me the list of tasks available
"""

import asyncio
import os
from dotenv import load_dotenv

from mcp_host import MCPHost
from agent import LLMAgent


async def main():
    """Main entry point"""
    # Load environment variables
    load_dotenv()

    # Add NVM Node.js path to PATH for subprocess compatibility (needed for PyCharm)
    nvm_node_path = os.path.expanduser("~/.nvm/versions/node/v20.19.2/bin")
    if os.path.exists(nvm_node_path):
        os.environ['PATH'] = f"{nvm_node_path}:{os.environ.get('PATH', '')}"

    print("🤖 MCP Demo - LLM Agent with MCP Tools\n")
    print("=" * 60)

    # Check for OpenAI API key
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        print("❌ Error: OPENAI_API_KEY environment variable not set")
        print("   Set it with: export OPENAI_API_KEY='your-key-here'")
        return

    # Initialize MCP Host
    host = MCPHost()

    try:
        # Load configuration
        print(f"📄 Loading MCP configuration...\n")
        config = MCPHost.load_config()
        if not config:
            return

        # Connect to MCP servers
        connected_count = await host.connect_to_servers(config, os.environ)

        if connected_count == 0:
            print("❌ No MCP servers connected. Exiting.")
            return

        print(f"✅ Successfully connected to {connected_count} MCP server(s)\n")
        print(f"📋 Total tools available: {len(host.tools)}\n")
        print("=" * 60)

        # Initialize LLM Agent
        agent = LLMAgent(
            mcp_host=host,
            api_key=api_key,
            model="gpt-4o-mini"  # Using gpt-4o-mini as gpt-5-nano doesn't exist yet
        )

        # Display available tools
        print("\n💬 Chat with AI Agent (type 'quit' or 'q' to exit)\n")
        print("Available tools from connected MCP servers:")
        for tool in host.tools:
            print(f"  • {tool.name}")
        print("\n" + "=" * 60)
        print()

        # Chat loop
        while True:
            try:
                # Get user input
                user_input = input("You: ").strip()

                if not user_input:
                    continue

                if user_input.lower() in ['q', 'quit', 'exit']:
                    break

                # Get agent response
                print("\n🤖 AI Agent: ...", end="", flush=True)
                print()  # New line for tool output

                response = await agent.chat(user_input)

                print(f"🤖 AI Agent: {response}\n")

            except KeyboardInterrupt:
                print("\n\nUse 'q' to quit")
            except Exception as e:
                print(f"\n❌ Error: {e}")
                import traceback
                traceback.print_exc()

        print("\n👋 Goodbye!")

    finally:
        await host.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
