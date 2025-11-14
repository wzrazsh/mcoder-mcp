import asyncio
import json
import fastmcp


async def main():
    c = fastmcp.Client("http://localhost:8000/mcp")
    async with c:
        tools = await c.list_tools()
        print("TOOLS", [t.name for t in tools])
        r = await c.call_tool("echo", {"text": "hello from m1"})
        print("STRUCTURED", json.dumps(r.structured_content, ensure_ascii=False))
        print("IS_ERROR", r.is_error)
        print("CONTENT", [getattr(b, "text", None) for b in r.content])


asyncio.run(main())
