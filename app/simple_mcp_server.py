import os
from pathlib import Path
from fastmcp import FastMCP
from app.event_context import ensure_event_id
from app.event_store import EventStore

mcp = FastMCP("Simple MCP Server")


@mcp.tool
def echo(text: str) -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "codex"))
    return {"event_id": eid, "text": text}


@mcp.tool
def list_files(root: str = ".", pattern: str | None = None, limit: int = 100) -> dict:
    base = Path(root).resolve()
    files: list[str] = []
    if pattern:
        for p in base.glob(pattern):
            if p.is_file():
                files.append(str(p))
                if len(files) >= limit:
                    break
    else:
        for p in base.rglob("*"):
            if p.is_file():
                files.append(str(p))
                if len(files) >= limit:
                    break
    return {"count": len(files), "files": files}


@mcp.tool
def peers() -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "codex"))
    return {"event_id": eid, "peers": ["codex", "trea"]}


def _record(event_type: str, payload: dict, store_file: str | None = None) -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "codex"))
    entry = EventStore().record(event_type, payload, event_id=eid, channel="codex")
    return {"event": entry}


@mcp.tool
def lock_acquire(name: str, store_file: str | None = None) -> dict:
    return _record("lock_acquired", {"name": name}, store_file)


@mcp.tool
def lock_renew(name: str, store_file: str | None = None) -> dict:
    return _record("lock_renewed", {"name": name}, store_file)


@mcp.tool
def lock_release(name: str, store_file: str | None = None) -> dict:
    return _record("lock_released", {"name": name}, store_file)


@mcp.tool
def negotiate(status: str = "ALREADY_HANDLED", note: str | None = None, store_file: str | None = None) -> dict:
    payload = {"status": status}
    if note:
        payload["note"] = note
    return _record("negotiation", payload, store_file)


@mcp.tool
def heartbeat(info: str | None = None, store_file: str | None = None) -> dict:
    payload = {}
    if info:
        payload["info"] = info
    return _record("heartbeat", payload, store_file)


# Backward-compatible aliases for older clients
@mcp.tool
def lock_resource(name: str, store_file: str | None = None) -> dict:
    return lock_acquire(name=name, store_file=store_file)


@mcp.tool
def renew_lock(name: str, store_file: str | None = None) -> dict:
    return lock_renew(name=name, store_file=store_file)


@mcp.tool
def release_lock(name: str, store_file: str | None = None) -> dict:
    return lock_release(name=name, store_file=store_file)


if __name__ == "__main__":
    host = os.environ.get("FASTMCP_HOST", "0.0.0.0")
    port = int(os.environ.get("FASTMCP_PORT", "8000"))
    path = os.environ.get("FASTMCP_STREAMABLE_HTTP_PATH", "/mcp")
    mcp.run(transport="http", host=host, port=port, path=path)
