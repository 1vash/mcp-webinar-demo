# MCP Webinar Demo

This project demonstrates the **Model Context Protocol (MCP)** architecture with a practical implementation connecting an LLM (GPT) to multiple tool servers.

## Table of Contents

- [Architecture Overview](#architecture-overview)
- [Core Components Explained](#core-components-explained)
  - [Main Entry Point](#0-main-entry-point-mainpy)
  - [LLM Agent](#1-llm-agent-agentpy)
  - [MCP Host](#2-mcp-host-mcp_hostpy)
  - [MCP Client](#3-mcp-client-inside-mcp-host)
  - [MCP Server](#4-mcp-server-eg-task_manager_serverpy)
- [How They Work Together](#how-they-work-together)
- [Key Concepts](#key-concepts)
- [Running the Demo](#running-the-demo)
- [Project Structure](#project-structure)

---

## Architecture Overview

```
                         [USER]
                            |
                            | (1. chat input/output)
                            |
              +-------------v-------------+
              |   MAIN.PY (Entry Point)   |
              +-----------+---------------+
                          |
                          | (2. orchestrates)
                          |
         +----------------+----------------+
         |                                 |
         v                                 v
  +-------------+                  +---------------+
  |  LLM AGENT  |  (3. OpenAI) -> |   OPENAI API  |
  | (agent.py)  |  <----------- <- |   (GPT-4o)    |
  +------+------+                  +---------------+
         |
         | (4. uses MCP tools via)
         |
  +------v--------+
  |   MCP HOST    |
  | (mcp_host.py) |
  |               |
  | +----------+  |
  | |MCP CLIENT|  |  (5. MCP Protocol via stdio)
  | |Sessions  |  |
  | +----+-----+  |
  +------+--------+
         |
         +---------------+---------------+
         |               |               |
    +----v----+    +-----v-----+   +-----v-----+
    |FileSystem|    |Task Manager|   | Airbnb   |
    | (NPM)    |    | (Python)   |   | (NPM)    |
    +----------+    +------------+   +----------+
         MCP SERVERS (stdio)
```

**What MCP Client Does:**
- Lives inside the MCP Host application
- Creates a separate `ClientSession` for each MCP server
- Spawns server processes via stdio (stdin/stdout)
- Translates tool requests into MCP protocol messages
- Routes tool calls to the correct server

## Core Components Explained

### 0. Main Entry Point (`main.py`)

**What it is**: The application entry point that initializes and coordinates all components.

**Responsibilities**:
- Loads environment variables (OpenAI API key)
- Initializes the MCP Host and connects to all configured servers
- Creates the LLM Agent instance
- Manages the user interaction loop (chat interface)
- Handles errors and graceful shutdown

**Key Code**:
```python
async def main():
    # Initialize MCP Host
    host = MCPHost()

    # Load config and connect to servers
    config = MCPHost.load_config()
    await host.connect_to_servers(config, os.environ)

    # Initialize LLM Agent
    agent = LLMAgent(mcp_host=host, api_key=api_key, model="gpt-4o-mini")

    # Chat loop
    while True:
        user_input = input("You: ")
        response = await agent.chat(user_input)
        print(f"AI Agent: {response}")
```

**Think of it as**: The main controller that brings everything together.

---

### 1. LLM Agent (`agent.py`)

**What it is**: The AI reasoning component that uses OpenAI GPT to interact with MCP tools intelligently.

**Responsibilities**:
- Maintains conversation history with the LLM
- Converts MCP tools to OpenAI function calling format
- Decides which tools to call based on user requests
- Orchestrates multi-turn tool execution (can chain multiple tool calls)
- Returns natural language responses to the user

**Key Code** (agent.py:34-102):
```python
class LLMAgent:
    async def chat(self, user_input: str) -> str:
        # Add user message to history
        self.messages.append({"role": "user", "content": user_input})

        # Call GPT with available tools
        response = self.client.chat.completions.create(
            model=self.model,
            messages=self.messages,
            tools=openai_tools,  # MCP tools in OpenAI format
            tool_choice="auto"
        )

        # Multi-turn orchestration (up to 10 iterations)
        while response_message.tool_calls:
            # Execute each tool call via MCP Host
            result = await self.mcp_host.call_tool(function_name, function_args)

            # Add result and get next response
            next_response = self.client.chat.completions.create(...)
```

**Key Features**:
- **Multi-turn orchestration**: Automatically chains tool calls across multiple iterations
- **Conversation memory**: Maintains full context of the conversation
- **Smart tool selection**: GPT decides which tools to use based on user intent

**Think of it as**: The brain that reasons about what needs to be done and orchestrates the execution.

---

### 2. MCP Host (`mcp_host.py`)

**What it is**: The connection manager that bridges the LLM Agent with MCP servers.

**Responsibilities**:
- Manages connections to multiple MCP servers via `ClientSession`
- Loads configuration from `mcp_config.json`
- Spawns MCP server processes (stdio transport)
- Discovers and aggregates tools from all connected servers
- Routes tool execution requests to the appropriate server
- Converts MCP tools to OpenAI function calling format

**Key Code** (mcp_host.py:16-26):
```python
class MCPHost:
    def __init__(self):
        self.sessions = {}           # server_name -> ClientSession
        self.exit_stack = AsyncExitStack()  # manage connections for proper closure/cleanup
        self.tools = []              # All available tools
        self.tool_to_server = {}     # Maps tools to their servers
```

**Key Methods**:
- `connect_to_servers()`: Connects to all enabled servers from config
- `call_tool()`: Routes tool calls to the correct server
- `get_tools_for_openai()`: Converts MCP tools to OpenAI format

**Think of it as**: The connection hub that manages all MCP server connections and routes requests.

---

### 3. MCP Client (Inside MCP Host)

**What it is**: The component that connects **TO** MCP servers (not a separate service).

**Where it lives**: Inside `mcp_host.py` as `ClientSession` objects.

**Responsibilities**:
- Creates a session for each MCP server
- Spawns server processes using `command` + `args` from `mcp_config.json`
- Manages stdin/stdout communication channels
- Sends tool execution requests
- Receives and returns tool results

**Key Code** (mcp_host.py:88-102):
```python
async def connect_to_server(self, server_name: str, command: str, args: list[str], env: dict = None):
    # Create transport connection to server
    stdio_transport = await self.exit_stack.enter_async_context(
        stdio_client(server_params)
    )

    # Create client session for this server
    stdio, write = stdio_transport
    session = await self.exit_stack.enter_async_context(
        ClientSession(stdio, write)
    )

    await session.initialize()  # Handshake with server
```

**Configuration** (from `mcp_config.json`):
```json
{
  "mcpServers": {
    "filesystem": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/path/to/directory"],
      "env": {},
      "description": "Access files on your local system",
      "enabled": true
    },
    "task-manager": {
      "command": "python",
      "args": ["./task_manager_server.py"],
      "env": {},
      "description": "Our custom task manager - built by us!",
      "enabled": true
    }
  }
}
```

**Think of it as**: Individual phone lines to each tool provider, managing the connection and communication.

In this project, all servers use **stdio transport** (stdin/stdout), but MCP supports different transport mechanisms like HTTP for remote servers.

---

### 4. MCP Server (e.g., `task_manager_server.py`)

**What it is**: A standalone service that provides specific tools, resources, and capabilities.

**Responsibilities**:
- Implements the MCP protocol (standardized communication)
- Exposes tools, resources, and prompts with defined schemas
- Executes tool logic when requested by the client
- Provides contextual data through resources
- Returns results in MCP format

**Key Code** (task_manager_server.py:31-71):
```python
@server.list_tools()
async def list_tools() -> list[types.Tool]:
    """List available tools"""
    return [
        types.Tool(
            name="create_task",
            description="Create a new task with a description and priority",
            inputSchema={
                "type": "object",
                "properties": {
                    "description": {"type": "string"},
                    "priority": {"type": "string", "enum": ["low", "medium", "high"]}
                },
                "required": ["description", "priority"]
            }
        ),
        types.Tool(
            name="list_tasks",
            description="List all tasks"
        )
    ]

@server.call_tool()
async def call_tool(name: str, arguments: dict | None = None) -> list[types.TextContent]:
    """Execute a tool"""
    if name == "create_task":
        task = Task(
            description=arguments["description"],
            priority=arguments["priority"]
        )
        tasks.append(task)
        return [types.TextContent(type="text", text=f"Task created: {task}")]
```

**Key Features**:
- **Schema definition**: Tools have well-defined input/output schemas
- **Type safety**: MCP enforces structured communication
- **Isolation**: Each server runs independently

**Think of it as**: A specialized worker that provides specific capabilities and follows the MCP communication protocol.

---

## How They Work Together

**1. Initialization** (`main.py`):
```python
# Load config, connect to servers, initialize agent
host = MCPHost()
await host.connect_to_servers(config, os.environ)
agent = LLMAgent(mcp_host=host, api_key=api_key)
```

**2. User Input** (`main.py` → `agent.py`):
```python
user_input = input("You: ")
response = await agent.chat(user_input)
```

**3. Tool Discovery** (`agent.py` ← `mcp_host.py`):
```python
# Agent gets all available tools from MCP Host
openai_tools = self.mcp_host.get_tools_for_openai()

# Calls GPT with tools as function calling options
response = self.client.chat.completions.create(
    model=self.model,
    messages=self.messages,
    tools=openai_tools,
    tool_choice="auto"
)
```

**4. Tool Execution** (`agent.py` → `mcp_host.py` → MCP Server):
```python
# Agent executes tool via MCP Host
result = await self.mcp_host.call_tool(function_name, function_args)

# MCP Host routes to correct server
session = self.sessions[server_name]
result = await session.call_tool(tool_name, arguments)
```

**5. Multi-turn Orchestration** (`agent.py`):
```python
# Continue until no more tool calls needed
for iteration in range(max_iterations):
    if not response_message.tool_calls:
        break
    # Execute tools and get next response
```

**Example Flow**:
```
User: "Create a task to buy groceries with high priority"
  ↓
LLM Agent: Analyzes input, decides to use "create_task" tool
  ↓
MCP Host: Routes to task-manager server
  ↓
Task Manager Server: Creates task, returns confirmation
  ↓
LLM Agent: Formats response for user
  ↓
Output: "I've created a high priority task: 'buy groceries'"
```

---

## Key Concepts

### Transport Layers

MCP supports two main transport mechanisms:

1. **stdio (Standard Input/Output)**:
   - Used for local servers (like our Python task manager)
   - Communicates via stdin/stdout streams
   - Perfect for spawning local processes

2. **HTTP**:
   - Used for remote servers
   - Standard HTTP requests/responses
   - Can include Server-Sent Events for streaming

Example stdio configuration:
```json
{
  "command": "python",
  "args": ["./task_manager_server.py"]
}
```

**Transport vs Protocol**:
- **Transport**: How data is moved (stdio, HTTP)
- **Protocol**: What data format is used (MCP messages)

Think of it like mail delivery:
- **Transport**: Truck, plane, bicycle (how the letter travels)
- **Protocol**: Envelope format, addressing standards (what the letter looks like)

MCP can use different transports but always uses the same protocol format:
- **stdio transport**: JSON-RPC over stdin/stdout for local servers
- **HTTP transport**: JSON-RPC over HTTP for remote servers
- **SSE (Server-Sent Events)**: JSON-RPC over HTTP with streaming capability
- **Streamable HTTP transport**: HTTP POST with optional Server-Sent Events for remote servers

This separation allows MCP to work with different communication channels while maintaining a consistent protocol.

---

### MCP Terminology: Host, Client, and Sessions

**Core Definitions:**

- **MCP Host**: Your application (the `MCPHost` class in `mcp_host.py`)
- **MCP Client**: The client library/package (`mcp`) that handles MCP protocol communication
- **ClientSession**: A session connection to one specific MCP server

**Architecture:**

```
MCP Host (your application)
└── MCP Client (the mcp package/library)
    ├── ClientSession #1 → MCP Server #1 (filesystem)
    ├── ClientSession #2 → MCP Server #2 (task manager)
    └── ClientSession #3 → MCP Server #3 (airbnb)
```

**In Practice:**

The MCP Client is the `mcp` package you import:

```python
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# Create transport and session for each server
stdio_transport = await stdio_client(server_params)
session = ClientSession(stdio, write)

# Store in your host
self.sessions = {}  # server_name -> ClientSession
```

Each `ClientSession` connects to one specific MCP server.

---

### Connection Management

The MCP Host manages all connections but delegates responsibilities:

**MCP Host manages:**
- OpenAI API connection (for LLM decisions)
- User I/O (chat interface)
- Cleanup lifecycle via `AsyncExitStack`

**MCP Client (ClientSession) manages:**
- Individual server connections via stdio
- Tool execution requests to servers

```python
class MCPHost:
    def __init__(self):
        self.exit_stack = AsyncExitStack()  # Manages cleanup
        self.sessions = {}                   # Stores ClientSessions
```

---

### AsyncExitStack: Connection Lifecycle Management

**What it is**: `AsyncExitStack()` manages the **lifecycle and cleanup** of async connections.

**What it does**:
1. **Opening connections** - Registers async context managers when they're created
2. **Closing connections** - Ensures proper cleanup when done

**Code example (mcp_host.py:48-50, 109)**:
```python
self.exit_stack = AsyncExitStack()

# Register the transport for cleanup
stdio_transport = await self.exit_stack.enter_async_context(
    stdio_client(server_params)
)

# Register the session for cleanup
session = await self.exit_stack.enter_async_context(
    ClientSession(stdio, write)
)

# Later: Close ALL registered resources at once
async def cleanup(self):
    await self.exit_stack.aclose()  # ← Closes everything
```

**Why needed**:
- Without it, you'd manually close each `stdio_client` transport AND each `ClientSession`
- Guarantees cleanup even if exceptions occur
- Prevents resource leaks (zombie processes, open file descriptors)

**Important distinction**:
- `exit_stack` manages connections **in terms of cleanup/closure**
- `self.sessions` manages connections **in terms of routing and usage**

---

### MCP Client-Server Communication Model

**One MCP Client ↔ One MCP Server (Direct 1:1 Communication)**

Each MCP client establishes a **direct, dedicated connection** with a single MCP server. This creates a straightforward communication channel between paired components.

**In this project:**
```python
# Each ClientSession connects to exactly ONE server
self.sessions = {
    "filesystem": ClientSession(...),  # 1:1 with filesystem server
    "todo": ClientSession(...),        # 1:1 with task manager server
    "airbnb": ClientSession(...)       # 1:1 with airbnb server
}
```

**Key points:**
- Each `ClientSession` manages communication with exactly one MCP server
- The MCP Host coordinates multiple 1:1 client-server pairs
- Servers cannot directly communicate with each other
- All coordination happens through the host

**MCP Protocol Primitives:**

MCP defines two categories of primitives:

**Server-exposed primitives** (what servers provide to clients):
1. **Tools** - Executable functions that AI applications can invoke to perform actions
2. **Resources** - Data sources providing contextual information (e.g., file contents, API data)
3. **Prompts** - Reusable interaction templates for common tasks

**Client-exposed primitives** (what clients provide to servers):
1. **Sampling** - Servers can request LLM completions through their connected client (with user approval)
2. **Elicitation** - Servers can request specific information from users on-demand through their client
3. **Logging** - Servers can send diagnostic messages to clients for debugging and monitoring

All features maintain human oversight and security controls.

---

### MCP vs OpenAI Client

| Aspect | MCP Client | OpenAI Client |
|--------|-----------|---------------|
| **Purpose** | Connect to tool servers | Connect to LLM API |
| **Protocol** | MCP (Model Context Protocol) | OpenAI API |
| **Role** | "The hands" - executes tools | "The brain" - makes decisions |
| **Import** | `from mcp import ClientSession` | `from openai import OpenAI` |
| **Example** | `session.call_tool("read_file", {...})` | `client.chat.completions.create(...)` |

---

## Running the Demo

### Prerequisites

1. Install dependencies:
```bash
pip install mcp openai python-dotenv
npm install -g @modelcontextprotocol/server-filesystem @openbnb/mcp-server-airbnb
```

2. Set OpenAI API key:
```bash
export OPENAI_API_KEY='your-key-here'
```

3. Configure servers in `mcp_config.json`:
```json
{
  "mcpServers": {
    "filesystem": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/path/to/your/directory"],
      "env": {},
      "description": "Access files on your local system",
      "enabled": true
    },
    "task-manager": {
      "command": "python",
      "args": ["./task_manager_server.py"],
      "env": {},
      "description": "Our custom task manager - built by us!",
      "enabled": true
    },
    "airbnb": {
      "command": "npx",
      "args": ["-y", "@openbnb/mcp-server-airbnb@latest", "--ignore-robots-txt"],
      "env": {},
      "description": "Search Airbnb listings and properties",
      "enabled": true
    }
  }
}
```

### Run

```bash
python main.py
```

### Demo Queries

```
You: Give me the best hotels in Paris on airbnb
You: Create a text file and ingest the summary inside with the hotels sorted by rating
You: Create a task with high priority to visit the best place
You: Show me the list of tasks available
```

---

## Project Structure

```
.
├── main.py                  # Entry point and orchestration
├── agent.py                 # LLM Agent implementation
├── mcp_host.py              # MCP Host + Client implementation
├── task_manager_server.py   # Custom MCP Server (todo)
├── mcp_config.json          # Server configuration
└── README.md                # This file
```

---

## Summary

This demo showcases a complete MCP implementation with multiple layers:

- **main.py**: Entry point that orchestrates the entire application
- **LLM Agent (agent.py)**: AI reasoning component that uses GPT-4o-mini to make decisions and orchestrate multi-turn tool execution
- **MCP Host (mcp_host.py)**: Connection manager that bridges the LLM Agent with MCP servers
- **MCP Client (ClientSession)**: Protocol handler inside the host that communicates with servers via stdio
- **MCP Servers**: Tool providers (filesystem, task-manager, airbnb) that expose capabilities

**Key Architecture Points**:
- The **LLM Agent** is the brain that decides which tools to use
- The **MCP Host** manages connections to tool servers
- The **MCP Client** (ClientSession) handles the protocol communication
- Each server runs as a separate process communicating via stdin/stdout
- Multi-turn orchestration allows the AI to chain multiple tool calls automatically

---

## Additional Learning Resources

To learn more about the Model Context Protocol and explore community implementations:

- **Official MCP Documentation**: [https://modelcontextprotocol.io/docs/getting-started/intro](https://modelcontextprotocol.io/docs/getting-started/intro) - Comprehensive guide to understanding and implementing MCP
- **Anthropic's MCP GitHub Organization**: [https://github.com/modelcontextprotocol](https://github.com/modelcontextprotocol) - Official MCP repositories, reference implementations, and community servers
