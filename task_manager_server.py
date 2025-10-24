import asyncio
from mcp.server import Server
from mcp.types import Tool, TextContent
from mcp.server.stdio import stdio_server

# Simple in-memory task storage
tasks = []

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
                    "task": {
                        "type": "string",
                        "description": "The task description"
                    },
                    "priority": {
                        "type": "string",
                        "enum": ["low", "medium", "high"],
                        "description": "Task priority level"
                    }
                },
                "required": ["task"]
            }
        ),
        Tool(
            name="list_tasks",
            description="Get all tasks from the task list",
            inputSchema={
                "type": "object",
                "properties": {}
            }
        ),
        Tool(
            name="complete_task",
            description="Mark a task as completed by its ID",
            inputSchema={
                "type": "object",
                "properties": {
                    "task_id": {
                        "type": "number",
                        "description": "The ID of the task to complete"
                    }
                },
                "required": ["task_id"]
            }
        )
    ]


@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    """Handle tool calls from AI.
    A Single decorator handler (demo version) to handle multiple tools is
    the simple one of the patterns to invoke tools"""

    if name == "add_task":
        task = {
            "id": len(tasks) + 1,
            "task": arguments["task"],
            "priority": arguments.get("priority", "medium"),
            "completed": False
        }
        tasks.append(task)
        return [TextContent(
            type="text",
            text=f"✅ Task added successfully! ID: {task['id']}"
        )]

    elif name == "list_tasks":
        if not tasks:
            return [TextContent(
                type="text",
                text="📝 No tasks found. The list is empty!"
            )]

        task_list = "\n".join([
            f"{'✅' if t['completed'] else '⬜'} [{t['id']}] {t['task']} (Priority: {t['priority']})"
            for t in tasks
        ])
        return [TextContent(
            type="text",
            text=f"📋 Current Tasks:\n{task_list}"
        )]

    elif name == "complete_task":
        task_id = int(arguments["task_id"])
        for task in tasks:
            if task["id"] == task_id:
                task["completed"] = True
                return [TextContent(
                    type="text",
                    text=f"🎉 Task {task_id} marked as completed!"
                )]

        return [TextContent(
            type="text",
            text=f"❌ Task {task_id} not found!"
        )]

    return [TextContent(
        type="text",
        text=f"Unknown tool: {name}"
    )]


async def main():
    """Run the MCP server"""
    async with stdio_server() as (read_stream, write_stream):
        await app.run(
            read_stream,
            write_stream,
            app.create_initialization_options()
        )


if __name__ == "__main__":
    asyncio.run(main())