# MCP Webinar Demo

This project demonstrates the **Model Context Protocol (MCP)** architecture with a practical implementation connecting an LLM (GPT) to multiple tool servers.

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

**Example Servers in This Project**:

1. **Filesystem Server** (NPM package: `@modelcontextprotocol/server-filesystem`)
   - Tools: `read_file`, `write_file`, `list_directory`, etc.
   - Allows the AI to read and write files in the configured directory

2. **Task Manager Server** (`task_manager_server.py` - Custom Python implementation)
   - Tools: `add_task`, `list_tasks`, `complete_task`
   - In-memory task management system

3. **Airbnb Server** (NPM package: `@openbnb/mcp-server-airbnb`)
   - Tools: `airbnb_search_listings`
   - Search Airbnb properties and listings

**Key Code** (task_manager_server.py:13-58):
```python
# Create MCP server
app = Server("task-manager")

@app.list_tools()
async def list_tools() -> list[Tool]:
    """Define tools that AI can use"""
    return [
        Tool(
            name="add_task",
            description="Add a new task to the task list",
            inputSchema={
                "type": "object",
                "properties": {
                    "task": {"type": "string", "description": "The task description"},
                    "priority": {"type": "string", "enum": ["low", "medium", "high"]}
                },
                "required": ["task"]
            }
        ),
        # ... list_tasks, complete_task
    ]

@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    """Handle tool calls from AI"""
    if name == "add_task":
        task = {"id": len(tasks) + 1, "task": arguments["task"], ...}
        tasks.append(task)
        return [TextContent(type="text", text=f"✅ Task added successfully!")]
```

**Think of it as**: Specialized workers, each expert in their domain (files, tasks, web search, etc.).

---

## How They Work Together

### Flow Example: User asks "Create a task to buy milk"

```
1. USER types: "Create a task to buy milk"
   �
2. MAIN.PY receives input, forwards to LLM AGENT
   �
3. LLM AGENT sends to OpenAI API with available tools
   �
4. LLM (GPT-4o-mini) analyzes and decides:
   "I should use add_task tool with task='Buy milk', priority='medium'"
   �
5. LLM AGENT receives function call request
   �
6. LLM AGENT calls MCP HOST.call_tool('add_task', {...})
   �
7. MCP HOST identifies which server has 'add_task' (task-manager)
   �
8. MCP CLIENT (ClientSession) sends request to Task Manager MCP SERVER
   �
9. MCP SERVER executes add_task logic, adds to in-memory list
   �
10. MCP SERVER returns result "✅ Task added successfully! ID: 1"
    �
11. MCP HOST returns result to LLM AGENT
    �
12. LLM AGENT sends result back to LLM for final response
    �
13. LLM formulates response: "I've created a task to buy milk"
    �
14. LLM AGENT returns response to MAIN.PY
    �
15. MAIN.PY displays to USER
```

### Code Flow:

**main.py** (main chat loop):
```python
# User input (main.py:81)
user_input = input("You: ")

# Forward to LLM Agent (main.py:93)
response = await agent.chat(user_input)

# Display response (main.py:95)
print(f"AI Agent: {response}")
```

**agent.py** (LLM reasoning and tool orchestration):
```python
# Add user message (agent.py:46)
self.messages.append({"role": "user", "content": user_input})

# Call GPT with tools (agent.py:52-57)
response = self.client.chat.completions.create(
    model=self.model,
    messages=self.messages,
    tools=openai_tools,  # MCP tools converted to OpenAI format
    tool_choice="auto"
)

# Multi-turn orchestration (agent.py:66-99)
while response_message.tool_calls:
    # Execute tool via MCP Host (agent.py:79)
    result = await self.mcp_host.call_tool(function_name, function_args)

    # Get next response (may include more tool calls)
    next_response = self.client.chat.completions.create(...)
```

**mcp_host.py** (routing tool calls to servers):
```python
# call_tool implementation (mcp_host.py:124-140)
async def call_tool(self, tool_name: str, arguments: dict):
    # Find which server has this tool
    server_name = self.tool_to_server.get(tool_name)
    session = self.sessions[server_name]  # MCP Client session

    # Call MCP Server via ClientSession
    result = await session.call_tool(tool_name, arguments)
    return result
```

---

## Key Concepts

### MCP Protocol Design

MCP follows a **layered architecture** with two distinct layers:

**1. Data Layer** (Protocol Level)
- Implements JSON-RPC 2.0 messaging protocol
- Handles lifecycle management (initialization, capability negotiation)
- Manages core primitives (tools, resources, prompts, sampling, elicitation, logging)
- Ensures protocol version compatibility between clients and servers

**2. Transport Layer** (Communication Level)
- Manages communication channels and authentication
- Supports multiple transport mechanisms:
  - **Stdio transport**: Direct process communication via stdin/stdout (used in this demo)
  - **Streamable HTTP transport**: HTTP POST with optional Server-Sent Events for remote servers

This separation allows MCP to work with different communication channels while maintaining a consistent protocol.

---

### MCP Terminology: Host, Client, and Sessions

**In MCP terminology:**

- **MCP Host** = Your application (the `MCPHost` class in `mcp_host.py`)
- **MCP Client** = The client library/package (`mcp`) that handles MCP protocol communication
- **ClientSession** = A session connection to one specific MCP server

**In MCP terminology FE/BE:**

- **MCP Client** = Standardized frontend/interface for requesting tools
- **MCP Server** = Standardized backend for providing tools

**The structure is:**
```
MCP Host (your application)
└── MCP Client (the mcp package/library)
    ├── ClientSession #1 → MCP Server #1 (filesystem)
    ├── ClientSession #2 → MCP Server #2 (task manager)
    └── ClientSession #3 → MCP Server #3 (airbnb)
```

**Key points:**
- **One MCP Host** - Your main application (`MCPHost` class instance)
- **One MCP Client** - The `mcp` package you import (provides `ClientSession`, `stdio_client`, etc.)
- **Multiple ClientSessions** - One session per MCP server (each `ClientSession` in `self.sessions`)

**What is the MCP Client in your code?**

The MCP Client isn't a single class - it's the **entire client-side implementation** from the `mcp` package:

```python
# Imports from the MCP Client library
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
```

The MCP Client includes:
- `ClientSession` - Manages MCP protocol conversation with one server
- `stdio_client` - Creates the stdin/stdout communication channel (transport layer)
- Protocol logic built into these classes

**How it works in your code (mcp_host.py:48-50)**:
```python
# Create transport using MCP Client library
stdio_transport = await stdio_client(server_params)

# Create session using MCP Client library
session = ClientSession(stdio, write)
```

**Code representation (mcp_host.py:34)**:
```python
self.sessions = {}  # server_name -> ClientSession
```

Each `ClientSession` is a **session connection** to a specific server, all managed by your single MCP Client library within your MCP Host application.

---

### Connection Management: Who Manages What?

**Question**: Does MCP Host or MCP Client manage connections?

**Answer**: It depends on which connections!

#### Connection Ownership

| Connection Type | Managed By | Purpose | Code Location |
|----------------|------------|---------|---------------|
| **MCP Server connections** | MCP Client (ClientSession) | Execute tools via MCP protocol | mcp_host.py:48-50 |
| **OpenAI API connection** | MCP Host | Get LLM decisions/responses | mcp_host.py:128 |
| **User I/O** | MCP Host | Chat interface | mcp_host.py:200 |

#### How It Works

```python
class MCPHost:
    def __init__(self):
        # Host owns the exit stack for cleanup
        self.exit_stack = AsyncExitStack()
        # Host stores the client sessions
        self.sessions = {}  # server_name -> ClientSession

    async def connect_to_server(self, ...):
        # Host delegates MCP connection to ClientSession (MCP Client)
        session = await self.exit_stack.enter_async_context(
            ClientSession(...)  # ← MCP Client manages this connection
        )
        self.sessions[server_name] = session

# Meanwhile, MCP Host directly manages OpenAI
client = OpenAI(api_key=api_key)  # ← Host's connection to LLM
```

#### Visual Representation

```
MCP HOST (owns everything)
│
├── OpenAI API Connection (managed directly by Host)
│   └── client.chat.completions.create(...)
│
├── User I/O (managed directly by Host)
│   └── input() / print()
│
└── MCP CLIENT (embedded component)
    └── MCP Server Connections (delegated to Client)
        ├── ClientSession("filesystem")
        ├── ClientSession("todo")
        └── ClientSession("airbnb")
```

**Summary**: MCP Host owns all connections but **delegates** MCP server connection management to its embedded MCP Client component (ClientSession). The Host directly handles OpenAI API and user interactions.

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
   mcp_host.py              # MCP Host + Client implementation
   task_manager_server.py   # Custom MCP Server (todo)
   mcp_config.json          # Server configuration
   README.md                # This file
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