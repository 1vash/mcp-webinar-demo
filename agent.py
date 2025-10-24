#!/usr/bin/env python3
"""
LLM Agent - Uses OpenAI GPT to interact with MCP tools intelligently
Orchestrates multi-turn conversations and tool calls through the MCP Host
"""

import json
from openai import OpenAI


class LLMAgent:
    """AI Agent that uses GPT to reason and interact with MCP tools"""

    def __init__(self, mcp_host, api_key: str, model: str = "gpt-4o-mini"):
        """
        Initialize the LLM Agent

        Args:
            mcp_host: MCPHost instance that manages MCP server connections
            api_key: OpenAI API key
            model: OpenAI model to use (default: gpt-4o-mini)
        """
        self.mcp_host = mcp_host
        self.client = OpenAI(api_key=api_key)
        self.model = model
        # Cache tools in OpenAI format (initialized once, not on every chat call)
        self.openai_tools = mcp_host.get_tools_for_openai()
        self.messages = [
            {
                "role": "system",
                "content": "You are a helpful AI assistant with access to multiple MCP tools. "
                           "Use the available tools to help users accomplish their tasks effectively."
            }
        ]

    async def chat(self, user_input: str) -> str:
        """
        Process user input and return agent's response
        Handles multi-turn tool orchestration automatically

        Args:
            user_input: User's message

        Returns:
            Agent's final response
        """
        # Add user message
        self.messages.append({"role": "user", "content": user_input})

        # Call GPT (using cached tools)
        response = self.client.chat.completions.create(
            model=self.model,
            messages=self.messages,
            tools=self.openai_tools,
            tool_choice="auto"
        )

        response_message = response.choices[0].message
        self.messages.append(response_message)

        # Multi-turn tool orchestration
        max_iterations = 10  # Prevent infinite loops
        iteration = 0

        while response_message.tool_calls and iteration < max_iterations:
            iteration += 1
            print(f"  (using tools... round {iteration})")

            # Execute each tool call
            for tool_call in response_message.tool_calls:
                function_name = tool_call.function.name
                function_args = json.loads(tool_call.function.arguments)

                print(f"  🔧 Calling: {function_name}")
                print(f"     Args: {json.dumps(function_args, indent=6)}")

                # Call the MCP tool through the host
                result = await self.mcp_host.call_tool(function_name, function_args)

                print(f"     Result: {result}\n")

                # Add tool result to messages
                self.messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": result
                })

            # Get next response - may include more tool calls
            next_response = self.client.chat.completions.create(
                model=self.model,
                messages=self.messages,
                tools=self.openai_tools,
                tool_choice="auto"
            )

            response_message = next_response.choices[0].message
            self.messages.append(response_message)

        # Return final response
        return response_message.content or "Task completed."

    def refresh_tools(self):
        """Refresh the cached tools from MCP host (call if servers are added/removed)"""
        self.openai_tools = self.mcp_host.get_tools_for_openai()

    def reset_conversation(self):
        """Reset the conversation history"""
        self.messages = [
            {
                "role": "system",
                "content": "You are a helpful AI assistant with access to multiple MCP tools. "
                           "Use the available tools to help users accomplish their tasks effectively."
            }
        ]
