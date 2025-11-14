import json
import os
import sqlite3
import re
import subprocess
import uuid
import hmac
import hashlib
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from fastmcp import FastMCP
from app.event_store import EventStore
from app.approval.validators import await_completion as v_await_completion, get_task_status as v_get_task_status

from app.event_context import ensure_event_id
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse

REPO_ROOT = Path(__file__).resolve().parent
STATE_DIR = REPO_ROOT / "state"
DOCS_DIR = REPO_ROOT / "docs"
SESSION_SUMMARY_PATH = REPO_ROOT / "session_summary.md"
CHANNEL_REPORT_PATH = STATE_DIR / "channel_report.json"
DEFAULT_ENCODING = "utf-8"
MCP_HTTP_DOC_PATH = DOCS_DIR / "mcp_http_entrypoint.md"
SESSION_STATUS_FILE = STATE_DIR / "session_status.json"
SUBSCRIPTIONS_FILE = STATE_DIR / "subscriptions.json"
WEBHOOKS_FILE = STATE_DIR / "webhooks.json"
WEBHOOK_DELIVERIES_FILE = STATE_DIR / "webhook_deliveries.json"
RATE_LIMIT_FILE = STATE_DIR / "rate_limits.json"
SCHEMA_REGISTRY: dict[str, dict[str, Any]] = {
    "tasks/subscribe": {
        "type": "object",
        "properties": {
            "filters": {
                "type": "object",
                "properties": {
                    "session_id": {"type": "string"},
                    "event_id": {"type": "string"},
                    "types": {"type": "array", "items": {"type": "string"}},
                },
            },
            "session_id": {"type": "string"},
            "event_id": {"type": "string"},
            "types": {"type": "array", "items": {"type": "string"}},
        },
    },
    "tasks/get_updates": {
        "type": "object",
        "required": ["event_id"],
        "properties": {
            "event_id": {"type": "string"},
            "since_sequence": {"type": "integer"},
            "limit": {"type": "integer"},
            "types": {"type": "array", "items": {"type": "string"}},
        },
    },
    "subscriptions/resume": {
        "type": "object",
        "required": ["subscription_id", "new_session_id"],
        "properties": {
            "subscription_id": {"type": "string"},
            "new_session_id": {"type": "string"},
        },
    },
    "webhooks/register": {
        "type": "object",
        "required": ["event_types", "url"],
        "properties": {
            "event_types": {"type": "array", "items": {"type": "string"}},
            "url": {"type": "string", "format": "uri"},
            "secret": {"type": "string"},
            "headers_json": {"type": "string"},
            "idempotency_key": {"type": "string"},
        },
    },
}

mcp = FastMCP(
    "Simple MCP Server",
    instructions="Expose Codex↔Trea workspace context (files, reports, prompts) for local debugging.",
)


def _ensure_repo_path(raw_path: str) -> Path:
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = REPO_ROOT / candidate
    candidate = candidate.resolve()
    try:
        candidate.relative_to(REPO_ROOT)
    except ValueError as exc:
        raise ValueError("只允许访问仓库内的文件/目录") from exc
    return candidate


def _relative_path(path: Path) -> str:
    try:
        return str(path.relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def _file_metadata(path: Path) -> dict:
    stat = path.stat()
    return {
        "path": _relative_path(path),
        "size": stat.st_size,
        "modified": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
    }


def _record_db_event(event_id: str, channel: str, event_type: str, payload: dict) -> None:
    try:
        conn = sqlite3.connect(str(STATE_DIR / "context_store.db"))
        conn.execute(
            "INSERT INTO events(event_id, channel, event_type, timestamp, file_id, payload_json) VALUES(?,?,?,?,?,?)",
            (
                event_id,
                channel,
                event_type,
                datetime.utcnow().isoformat() + "Z",
                None,
                json.dumps(payload, ensure_ascii=False),
            ),
        )
        conn.commit()
    except Exception:
        pass


def _iso_now() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _load_session_status_entries() -> list[dict]:
    try:
        if SESSION_STATUS_FILE.exists():
            data = json.loads(SESSION_STATUS_FILE.read_text(encoding=DEFAULT_ENCODING))
            if isinstance(data, list):
                return data
    except Exception:
        pass
    return []


def _save_session_status_entries(entries: list[dict]) -> None:
    try:
        SESSION_STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
        SESSION_STATUS_FILE.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding=DEFAULT_ENCODING)
    except Exception:
        pass


def _load_json_file(path: Path, default: Any) -> Any:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding=DEFAULT_ENCODING))
    except Exception:
        pass
    return default


def _save_json_file(path: Path, data: Any) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding=DEFAULT_ENCODING)
    except Exception:
        pass


def _upsert_session_status_entry(
    session_id: str,
    peer_id: str,
    *,
    event_id: str = "",
    role: str = "",
    agent: str = "",
    ip: str = "",
    status: str = "",
    round_index: int | None = None,
    phase: str = "",
    info: str = "",
    capabilities: Any = None,
) -> dict:
    sid = session_id or peer_id or event_id or "session"
    pid = peer_id or session_id or event_id or "peer"
    entries = _load_session_status_entries()
    target = None
    for entry in entries:
        if entry.get("session_id") == sid and entry.get("peer_id") == pid:
            target = entry
            break
    if not target:
        target = {"session_id": sid, "peer_id": pid}
        entries.append(target)
    target.update(
        {
            "event_id": event_id or target.get("event_id"),
            "role": role or target.get("role"),
            "agent": agent or target.get("agent"),
            "ip": ip or target.get("ip"),
            "status": status or target.get("status"),
            "round": round_index if round_index is not None else target.get("round"),
            "phase": phase or target.get("phase"),
            "info": info or target.get("info"),
            "capabilities": capabilities if capabilities is not None else target.get("capabilities"),
            "updated_at": _iso_now(),
        }
    )
    _save_session_status_entries(entries)
    return target


def _parse_capabilities_payload(raw: Any) -> Any:
    if raw in (None, "", {}):
        return []
    if isinstance(raw, (list, dict)):
        return raw
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except Exception:
            return raw
    return raw


def _merge_peer_rows_with_status() -> list[dict]:
    try:
        from scripts import context_store as cs

        peer_rows = cs.list_peers(limit=50)
    except Exception:
        peer_rows = []
    statuses = _load_session_status_entries()
    idx = {(entry.get("session_id"), entry.get("peer_id")): entry for entry in statuses}
    combined: list[dict] = []
    seen: set[tuple[str | None, str | None]] = set()

    for row in peer_rows:
        sid = row.get("session_id")
        pid = row.get("client_id")
        entry = idx.get((sid, pid))
        record = {
            "peer_id": pid,
            "client_id": pid,
            "session_id": sid,
            "role": row.get("role"),
            "agent": row.get("agent"),
            "ip": row.get("ip"),
            "capabilities": _parse_capabilities_payload(row.get("capabilities")),
            "last_seen": row.get("last_seen"),
        }
        if entry:
            record.update(
                {
                    "status": entry.get("status"),
                    "round": entry.get("round"),
                    "phase": entry.get("phase"),
                    "event_id": entry.get("event_id"),
                    "info": entry.get("info"),
                    "updated_at": entry.get("updated_at"),
                    "capabilities": entry.get("capabilities") or record.get("capabilities"),
                }
            )
            seen.add((sid, pid))
        combined.append(record)

    for entry in statuses:
        key = (entry.get("session_id"), entry.get("peer_id"))
        if key in seen:
            continue
        combined.append(
            {
                "peer_id": entry.get("peer_id"),
                "client_id": entry.get("peer_id"),
                "session_id": entry.get("session_id"),
                "role": entry.get("role"),
                "agent": entry.get("agent"),
                "ip": entry.get("ip"),
                "capabilities": entry.get("capabilities"),
                "status": entry.get("status"),
                "round": entry.get("round"),
                "phase": entry.get("phase"),
                "event_id": entry.get("event_id"),
                "info": entry.get("info"),
                "updated_at": entry.get("updated_at"),
            }
        )
    return combined


def _load_subscriptions() -> list[dict]:
    data = _load_json_file(SUBSCRIPTIONS_FILE, [])
    return data if isinstance(data, list) else []


def _save_subscriptions(rows: list[dict]) -> None:
    _save_json_file(SUBSCRIPTIONS_FILE, rows)


def _load_webhooks() -> list[dict]:
    data = _load_json_file(WEBHOOKS_FILE, [])
    return data if isinstance(data, list) else []


def _save_webhooks(entries: list[dict]) -> None:
    _save_json_file(WEBHOOKS_FILE, entries)


def _record_webhook_delivery(hook_id: str, delivery_id: str) -> None:
    data = _load_json_file(WEBHOOK_DELIVERIES_FILE, {})
    delivered = set(data.get(hook_id, []))
    if delivery_id in delivered:
        return
    delivered.add(delivery_id)
    data[hook_id] = list(delivered)[-200:]
    _save_json_file(WEBHOOK_DELIVERIES_FILE, data)


def _has_webhook_delivery(hook_id: str, delivery_id: str) -> bool:
    data = _load_json_file(WEBHOOK_DELIVERIES_FILE, {})
    delivered = data.get(hook_id, [])
    return delivery_id in delivered


def _check_rate_limit(session_id: str, key: str, limit: int = 30, window_seconds: int = 60) -> bool:
    if not session_id:
        return True
    data = _load_json_file(RATE_LIMIT_FILE, {})
    sess = data.get(session_id) or {}
    now = datetime.utcnow().timestamp()
    bucket = sess.get(key) or {"count": 0, "window_start": now}
    if now - bucket.get("window_start", now) > window_seconds:
        bucket = {"count": 0, "window_start": now}
    bucket["count"] = bucket.get("count", 0) + 1
    sess[key] = bucket
    data[session_id] = sess
    _save_json_file(RATE_LIMIT_FILE, data)
    return bucket["count"] <= limit


def _query_events(
    event_id: str = "",
    *,
    since_sequence: int = 0,
    types: list[str] | None = None,
    limit: int = 100,
) -> list[dict]:
    conn = sqlite3.connect(str(STATE_DIR / "context_store.db"))
    try:
        sql = "SELECT event_id, event_type, timestamp, payload_json, sequence, channel FROM events WHERE 1=1"
        params: list[Any] = []
        if event_id:
            sql += " AND event_id=?"
            params.append(event_id)
        if since_sequence:
            sql += " AND sequence>?"
            params.append(int(since_sequence))
        sql += " ORDER BY sequence ASC LIMIT ?"
        params.append(int(limit))
        cur = conn.execute(sql, tuple(params))
        rows = []
        allowed_types = {t for t in (types or []) if t}
        for eid, etype, timestamp, payload_json, seq, channel in cur.fetchall():
            if allowed_types and etype not in allowed_types:
                continue
            payload = {}
            if payload_json:
                try:
                    payload = json.loads(payload_json)
                except json.JSONDecodeError:
                    payload = {}
            rows.append(
                {
                    "event_id": eid,
                    "event_type": etype,
                    "timestamp": timestamp,
                    "payload": payload,
                    "sequence": seq,
                    "channel": channel,
                }
            )
        return rows
    finally:
        conn.close()


def _dispatch_webhooks(event_type: str, event_id: str, payload: dict, sequence: int | None = None) -> None:
    hooks = _load_webhooks()
    if not hooks:
        return
    body = {
        "event_id": event_id,
        "event_type": event_type,
        "sequence": sequence,
        "timestamp": _iso_now(),
        "payload": payload,
    }
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    for entry in hooks:
        event_types = entry.get("event_types") or []
        if event_types and event_type not in event_types:
            continue
        hook_id = entry.get("id") or entry.get("url")
        delivery_id = f"{hook_id}:{event_id}:{sequence}"
        if hook_id and delivery_id and _has_webhook_delivery(hook_id, delivery_id):
            continue
        secret = entry.get("secret") or ""
        signature = ""
        if secret:
            digest = hmac.new(secret.encode("utf-8"), data, hashlib.sha256).digest()
            signature = "sha256=" + hashlib.sha256(digest).hexdigest()
        headers = {
            "Content-Type": "application/json",
            "X-MCP-Event": event_type,
            "X-MCP-Event-ID": event_id,
        }
        if signature:
            headers["X-MCP-Signature"] = signature
        idempotency_key = entry.get("idempotency_key")
        if idempotency_key:
            headers["X-Idempotency-Key"] = idempotency_key
        custom_headers = entry.get("headers")
        if isinstance(custom_headers, dict):
            headers.update({str(k): str(v) for k, v in custom_headers.items()})
        try:
            req = urllib.request.Request(entry["url"], data=data, headers=headers, method="POST")
            urllib.request.urlopen(req, timeout=5)
            if hook_id:
                _record_webhook_delivery(hook_id, delivery_id)
        except Exception:
            continue


def _read_http_doc_text() -> str:
    try:
        if MCP_HTTP_DOC_PATH.exists():
            return MCP_HTTP_DOC_PATH.read_text(encoding=DEFAULT_ENCODING)
    except Exception:
        pass
    return (
        "Simple MCP Server exposes a single JSON-RPC endpoint at POST /mcp.\n"
        "Ensure the Accept header includes both text/event-stream and application/json.\n"
    )


def _http_entrypoint_summary() -> dict:
    return {
        "service": "Simple MCP Server",
        "entrypoint": "POST /mcp",
        "requires_accept": ["text/event-stream", "application/json"],
        "handshake": "GET /mcp first (same Accept header) to obtain mcp-session-id; reuse it for subsequent POST /mcp calls.",
        "docs": "/docs",
        "tools_call_example": {
            "jsonrpc": "2.0",
            "method": "tools/call",
            "id": 1,
            "params": {
                "name": "register_peer",
                "arguments": {"client_id": "dev-1", "role": "developer"},
            },
        },
    }


@mcp.custom_route("/", methods=["GET"])
async def root_index(_: Request) -> JSONResponse:
    return JSONResponse(_http_entrypoint_summary())


@mcp.custom_route("/docs", methods=["GET"])
async def docs_entry(_: Request) -> PlainTextResponse:
    return PlainTextResponse(_read_http_doc_text(), media_type="text/markdown; charset=utf-8")


@mcp.custom_route("/openapi.json", methods=["GET"])
async def openapi_placeholder(_: Request) -> JSONResponse:
    return JSONResponse(
        {
            "error": "OPENAPI_NOT_AVAILABLE",
            "message": "This MCP server does not expose OpenAPI. Use POST /mcp with JSON-RPC payloads instead.",
            "docs": "/docs",
        },
        status_code=404,
    )


@mcp.custom_route("/mcp/{subpath:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def mcp_subpath_hint(request: Request) -> JSONResponse:
    subpath = request.path_params.get("subpath", "")
    return JSONResponse(
        {
            "error": "MCP_ROUTE_NOT_FOUND",
            "message": "Use POST /mcp with a JSON-RPC body to interact with this server.",
            "details": {
                "attempted": f"/mcp/{subpath}",
                "required_headers": {
                    "Accept": "text/event-stream, application/json",
                    "Content-Type": "application/json",
                },
                "session_flow": "GET /mcp first to obtain mcp-session-id, then reuse it for subsequent POST /mcp calls.",
            },
            "docs": "/docs",
        },
        status_code=404,
    )


def _merge_str_list(existing: list[str], *candidates: Any) -> list[str]:
    merged = list(existing)
    seen = set(existing)
    for candidate in candidates:
        if not candidate:
            continue
        values: list[str] = []
        if isinstance(candidate, list):
            values = [str(item) for item in candidate if item not in (None, "")]
        elif isinstance(candidate, str):
            values = [candidate]
        else:
            continue
        for item in values:
            if item not in seen:
                merged.append(item)
                seen.add(item)
    return merged


def _normalize_attachment_items(data: Any, default_type: str = "document") -> list[dict]:
    items: list[dict] = []
    if not data:
        return items
    if isinstance(data, str):
        stripped = data.strip()
        if stripped.startswith("{") or stripped.startswith("["):
            try:
                decoded = json.loads(stripped)
                return _normalize_attachment_items(decoded, default_type=default_type)
            except Exception:
                pass
        name = Path(stripped).name or stripped
        items.append({"name": name, "uri": stripped, "type": default_type})
        return items
    if isinstance(data, dict):
        uri = str(data.get("uri") or data.get("path") or data.get("resource") or data.get("name") or "")
        name = str(data.get("name") or Path(uri).name or uri or "attachment")
        atype = str(data.get("type") or default_type)
        if uri or name:
            items.append({"name": name or uri, "uri": uri or name, "type": atype})
        return items
    if isinstance(data, list):
        for entry in data:
            items.extend(_normalize_attachment_items(entry, default_type=default_type))
    return items


def _merge_attachments(existing: list[dict], payload: dict) -> list[dict]:
    seen = {(att.get("name"), att.get("uri"), att.get("type")) for att in existing}
    candidates = []
    for key, default_type in (
        ("attachments", "document"),
        ("affected_resources", "resource"),
        ("resources", "resource"),
        ("files", "document"),
    ):
        if key in payload:
            candidates.extend(_normalize_attachment_items(payload.get(key), default_type=default_type))
    for item in candidates:
        name = item.get("name") or item.get("uri")
        uri = item.get("uri") or name or ""
        atype = item.get("type") or "document"
        if not uri:
            continue
        sig = (name, uri, atype)
        if sig in seen:
            continue
        existing.append({"name": name or uri, "uri": uri, "type": atype})
        seen.add(sig)
    return existing


def _history_action(event_type: str) -> str:
    mapping = {
        "task_started": "status_change",
        "task_updated": "status_change",
        "task_completed": "status_change",
        "task_canceled": "status_change",
        "task_failed": "status_change",
        "comment_added": "comment",
        "task_commented": "comment",
        "attachment_added": "attachment",
    }
    return mapping.get(event_type, "status_change")


def _load_task_entries(event_id: str, source: str) -> list[dict]:
    src = (source or "db").lower()
    if src not in {"jsonl", "db"}:
        raise ValueError("source 参数只支�?jsonl �?db")
    db_path = STATE_DIR / "context_store.db"
    if not db_path.exists():
        return []
    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.execute(
            "SELECT event_type, timestamp, payload_json, channel FROM events WHERE event_id=? ORDER BY rowid ASC",
            (event_id,),
        )
        rows = cur.fetchall()
    finally:
        conn.close()
    entries: list[dict] = []
    for etype, timestamp, payload_json, channel in rows:
        payload = {}
        if payload_json:
            try:
                payload = json.loads(payload_json)
            except json.JSONDecodeError:
                payload = {}
        entries.append(
            {
                "event_id": event_id,
                "event_type": etype,
                "timestamp": timestamp,
                "payload": payload,
                "channel": channel,
            }
        )
    return entries

def _select_detail_text(payload: dict) -> str:
    for key in ("summary", "description", "notes", "reason", "message", "text"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    if "diff" in payload:
        try:
            return f"diff: {json.dumps(payload.get('diff'), ensure_ascii=False)}"
        except Exception:
            pass
    if payload:
        try:
            return json.dumps(payload, ensure_ascii=False)
        except Exception:
            return str(payload)
    return ""


def _compose_task_detail(event_id: str, entries: list[dict], include_history: bool) -> dict:
    detail = {
        "event_id": event_id,
        "status": "unknown",
        "title": "",
        "summary": "",
        "description": "",
        "created_at": "",
        "updated_at": "",
        "priority": "",
        "owner": "",
        "assignees": [],
        "watchers": [],
        "tags": [],
        "attachments": [],
    }
    history: list[dict] = []
    seen_start = False
    for entry in entries:
        payload = entry.get("payload") or {}
        if not isinstance(payload, dict):
            payload = {}
        timestamp = entry.get("timestamp") or ""
        if not detail["created_at"]:
            detail["created_at"] = timestamp
        detail["updated_at"] = timestamp or detail["updated_at"]
        etype = (entry.get("event_type") or "").lower()
        if etype == "task_started":
            seen_start = True
            if not detail["title"]:
                detail["title"] = str(payload.get("title") or payload.get("task") or "")
            if not detail["description"]:
                detail["description"] = str(payload.get("description") or "")
            if payload.get("priority"):
                detail["priority"] = str(payload.get("priority"))
            owner_candidate = payload.get("owner") or payload.get("created_by")
            if owner_candidate:
                detail["owner"] = str(owner_candidate)
            detail["assignees"] = _merge_str_list(detail["assignees"], payload.get("assignees"), payload.get("assignee"))
            detail["watchers"] = _merge_str_list(detail["watchers"], payload.get("watchers"), payload.get("watcher"))
            detail["tags"] = _merge_str_list(detail["tags"], payload.get("tags"))
            detail["attachments"] = _merge_attachments(detail["attachments"], payload)
            if payload.get("summary") and not detail["summary"]:
                detail["summary"] = str(payload.get("summary"))
            status_hint = payload.get("status")
            detail["status"] = str(status_hint or detail["status"])
            if detail["status"] in {"unknown", ""}:
                detail["status"] = "running"
        elif etype == "task_updated":
            detail["title"] = detail["title"] or str(payload.get("title") or "")
            if payload.get("description"):
                detail["description"] = str(payload.get("description"))
            if payload.get("priority"):
                detail["priority"] = str(payload.get("priority"))
            detail["assignees"] = _merge_str_list(detail["assignees"], payload.get("assignees"), payload.get("assignee"))
            detail["tags"] = _merge_str_list(detail["tags"], payload.get("tags"))
            detail["watchers"] = _merge_str_list(detail["watchers"], payload.get("watchers"), payload.get("watcher"))
            detail["attachments"] = _merge_attachments(detail["attachments"], payload)
            if payload.get("status"):
                detail["status"] = str(payload.get("status"))
        elif etype == "task_completed":
            detail["summary"] = str(payload.get("summary") or detail["summary"])
            detail["attachments"] = _merge_attachments(detail["attachments"], payload)
            detail["status"] = str(payload.get("status") or "completed")
        elif etype == "task_canceled":
            detail["summary"] = str(payload.get("reason") or payload.get("summary") or detail["summary"])
            detail["status"] = "cancelled"
        elif etype == "task_failed":
            detail["summary"] = str(payload.get("reason") or payload.get("summary") or detail["summary"])
            detail["status"] = "failed"
        else:
            detail["attachments"] = _merge_attachments(detail["attachments"], payload)
            if payload.get("status"):
                detail["status"] = str(payload.get("status"))
        if include_history:
            history.append(
                {
                    "timestamp": timestamp,
                    "actor": str(
                        payload.get("actor")
                        or payload.get("owner")
                        or payload.get("assignee")
                        or payload.get("created_by")
                        or entry.get("channel")
                        or "unknown"
                    ),
                    "action": _history_action(etype),
                    "details": _select_detail_text(payload),
                }
            )
    if not detail["title"]:
        detail["title"] = event_id
    if not detail["summary"]:
        detail["summary"] = detail["description"] or ""
    if not detail["created_at"]:
        detail["created_at"] = datetime.utcnow().isoformat() + "Z"
    if not detail["updated_at"]:
        detail["updated_at"] = detail["created_at"]
    if not detail["owner"]:
        detail["owner"] = ""
    if not detail["priority"]:
        detail["priority"] = ""
    detail["assignees"] = list(dict.fromkeys(detail["assignees"]))
    detail["watchers"] = list(dict.fromkeys(detail["watchers"]))
    detail["tags"] = list(dict.fromkeys(detail["tags"]))
    if detail["status"] in {"", "unknown"}:
        if seen_start:
            detail["status"] = "running"
        elif entries:
            detail["status"] = "waiting"
        else:
            detail["status"] = "unknown"
    if include_history:
        detail["history"] = history
    return detail


TASK_DETAIL_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "TaskDetail",
    "type": "object",
    "required": [
        "event_id",
        "status",
        "title",
        "summary",
        "description",
        "created_at",
        "updated_at",
        "priority",
        "owner",
        "assignees",
        "watchers",
        "tags",
        "attachments",
    ],
    "properties": {
        "event_id": {"type": "string"},
        "status": {"type": "string"},
        "title": {"type": "string"},
        "summary": {"type": "string"},
        "description": {"type": "string"},
        "created_at": {"type": "string", "description": "ISO8601 timestamp"},
        "updated_at": {"type": "string", "description": "ISO8601 timestamp"},
        "priority": {"type": "string"},
        "owner": {"type": "string"},
        "assignees": {"type": "array", "items": {"type": "string"}},
        "watchers": {"type": "array", "items": {"type": "string"}},
        "tags": {"type": "array", "items": {"type": "string"}},
        "attachments": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["name", "uri", "type"],
                "properties": {
                    "name": {"type": "string"},
                    "uri": {"type": "string"},
                    "type": {"type": "string"},
                },
            },
        },
        "history": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["timestamp", "actor", "action", "details"],
                "properties": {
                    "timestamp": {"type": "string"},
                    "actor": {"type": "string"},
                    "action": {"type": "string"},
                    "details": {"type": "string"},
                },
            },
        },
    },
}




@mcp.tool()
def echo(text: str) -> dict:
    """原有占位工具，保留以兼容早期调用。"""

    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "shared"))
    return {"event_id": eid, "text": text}


@mcp.tool()
def list_files(
    directory: str = ".",
    pattern: str = "*",
    max_items: int = 50,
    recursive: bool = False,
    include_hidden: bool = False,
) -> dict:
    """
    列出指定目录下的文件，便于快速定位上下文文件。
    """

    if max_items <= 0:
        raise ValueError("max_items 必须大于 0")

    target_dir = _ensure_repo_path(directory)
    if not target_dir.exists() or not target_dir.is_dir():
        raise FileNotFoundError(f"目录不存在: {directory}")

    files = []
    db_path = STATE_DIR / "context_store.db"
    used_db = False
    if db_path.exists():
        try:
            conn = sqlite3.connect(str(db_path))
            raw = (pattern or "*").strip()
            if raw == "" or raw == "*":
                like = "%"
            elif "*" in raw:
                like = raw.replace("*", "%")
            else:
                like = f"%{raw}%"
            dir_prefix = str(target_dir.resolve())
            cur = conn.execute(
                "SELECT path,size,mtime FROM files WHERE path LIKE ? AND path LIKE ? ORDER BY updated_at DESC LIMIT ?",
                (dir_prefix + "%", like, max_items),
            )
            rows = cur.fetchall()
            for p, sz, mt in rows:
                rp = Path(p)
                if not rp.exists():
                    continue
                rel = _relative_path(rp)
                if not include_hidden and any(part.startswith(".") for part in Path(rel).parts):
                    continue
                files.append({
                    "path": rel,
                    "size": int(sz),
                    "modified": datetime.fromtimestamp(float(mt), timezone.utc).isoformat(),
                })
            used_db = len(files) > 0
        except Exception:
            used_db = False

    if not used_db:
        iterator: Iterable[Path]
        iterator = target_dir.rglob(pattern) if recursive else target_dir.glob(pattern)
        for candidate in iterator:
            if candidate.is_dir():
                continue
            rel = _relative_path(candidate)
            if not include_hidden and any(part.startswith(".") for part in Path(rel).parts):
                continue
            files.append(_file_metadata(candidate))
            if len(files) >= max_items:
                break

    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "shared"))
    return {
        "event_id": eid,
        "directory": _relative_path(target_dir),
        "pattern": pattern,
        "recursive": recursive,
        "count": len(files),
        "files": files,
    }


@mcp.tool()
def read_context(path: str, max_chars: int = 20000) -> dict:
    """
    读取指定文件内容（自动限制长度），用于生成调试上下文。
    """

    target = _ensure_repo_path(path)
    if not target.exists() or not target.is_file():
        raise FileNotFoundError(f"文件不存在: {path}")

    text = None
    truncated = False
    db_path = STATE_DIR / "context_store.db"
    if db_path.exists():
        try:
            conn = sqlite3.connect(str(db_path))
            cur = conn.execute("SELECT id FROM files WHERE path=?", (str(target.resolve()),))
            row = cur.fetchone()
            if row:
                fid = row[0]
                cur = conn.execute("SELECT content FROM file_chunks WHERE file_id=? AND chunk_index=0", (fid,))
                r2 = cur.fetchone()
                if r2 and r2[0] is not None:
                    text = r2[0]
                    truncated = len(text) >= max_chars
        except Exception:
            text = None

    if text is None:
        raw = target.read_text(encoding=DEFAULT_ENCODING)
        truncated = False
        if len(raw) > max_chars:
            text = raw[:max_chars]
            truncated = True
        else:
            text = raw

    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "shared"))
    return {
        "event_id": eid,
        "path": _relative_path(target),
        "encoding": DEFAULT_ENCODING,
        "truncated": truncated,
        "content": text,
        "line_count": text.count("\n") + (1 if text else 0),
    }


@mcp.resource(
    "codex://session-summary",
    title="Session Summary",
    description="最新会话上下文，供LLM引用。",
    mime_type="text/markdown",
)
def session_summary_resource() -> str:
    if not SESSION_SUMMARY_PATH.exists():
        return "session_summary.md 尚未创建。"
    return SESSION_SUMMARY_PATH.read_text(encoding=DEFAULT_ENCODING)


@mcp.resource(
    "mcoder://session-summary",
    title="Session Summary",
    description="最新会话上下文，供LLM引用。",
    mime_type="text/markdown",
)
def session_summary_resource_mcoder() -> str:
    return session_summary_resource()


@mcp.resource(
    "codex://channel-report",
    title="Channel Consistency Report",
    description="state/channel_report.json 最新输出，帮助快速确认M2一致性结果。",
    mime_type="application/json",
)
def channel_report_resource() -> str:
    if not CHANNEL_REPORT_PATH.exists():
        return json.dumps({"error": "state/channel_report.json 未生成"}, ensure_ascii=False, indent=2)
    return CHANNEL_REPORT_PATH.read_text(encoding=DEFAULT_ENCODING)


@mcp.resource(
    "mcoder://channel-report",
    title="Channel Consistency Report",
    description="state/channel_report.json 最新输出，帮助快速确认M2一致性结果。",
    mime_type="application/json",
)
def channel_report_resource_mcoder() -> str:
    return channel_report_resource()


@mcp.resource(
    "codex://healthz",
    title="Health",
    description="服务运行状态。",
    mime_type="application/json",
)
def health_resource() -> str:
    return json.dumps({"status": "ok"}, ensure_ascii=False)


@mcp.resource(
    "mcoder://healthz",
    title="Health",
    description="服务运行状态。",
    mime_type="application/json",
)
def health_resource_mcoder() -> str:
    return health_resource()


@mcp.resource(
    "codex://readyz",
    title="Ready",
    description="服务就绪状态。",
    mime_type="application/json",
)
def ready_resource() -> str:
    return json.dumps({"status": "ready"}, ensure_ascii=False)


@mcp.resource(
    "mcoder://readyz",
    title="Ready",
    description="服务就绪状态。",
    mime_type="application/json",
)
def ready_resource_mcoder() -> str:
    return ready_resource()


@mcp.resource(
    "mcoder://tasks/summary",
    title="Tasks Summary",
    description="waiting/completed 任务汇总（优先 DB，回退 JSONL）",
    mime_type="application/json",
)
def tasks_summary_resource_mcoder() -> str:
    try:
        conn = sqlite3.connect(str(STATE_DIR / "context_store.db"))
        cur = conn.execute(
            "SELECT event_id, event_type FROM events WHERE event_type IN ('task_started','task_completed')"
        )
        started = set()
        completed = set()
        for eid, et in cur.fetchall():
            if et == "task_started":
                started.add(eid)
            elif et == "task_completed":
                completed.add(eid)
        waiting = sum(1 for eid in started if eid not in completed)
        done = sum(1 for eid in started if eid in completed)
        return json.dumps({"waiting": int(waiting), "completed": int(done)}, ensure_ascii=False)
    except Exception:
        entries = EventStore().history()
        started = set()
        completed = set()
        for e in entries:
            if e.get("event_type") == "task_started":
                started.add(e.get("event_id"))
            if e.get("event_type") == "task_completed":
                completed.add(e.get("event_id"))
        waiting = sum(1 for eid in started if eid not in completed)
        done = sum(1 for eid in started if eid in completed)
        return json.dumps({"waiting": int(waiting), "completed": int(done)}, ensure_ascii=False)


@mcp.prompt(
    name="sync-recorder",
    title="Codex↔Trea 联调记录模板",
    description="快速总结当前事件、问题与下一步行动的提示模板。",
)
def sync_recorder_prompt(
    latest_event_id: str = "",
    focus_area: str = "M2",
    blockers: str = "",
) -> list[dict]:
    system_msg = (
        "你正在协助Codex与Trea记录联调进展。"
        "输出应包含当前焦点、对应事件ID及下一步建议。"
    )
    user_msg = (
        f"当前焦点: {focus_area}\n"
        f"最新事件: {latest_event_id or '未提供'}\n"
        f"阻塞/备注: {blockers or '无'}\n"
        "请写出两段式总结：1) 状态；2) 建议行动。"
    )
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


@mcp.tool()
def request_review(resource_path: str, notes: str = "", request_id: str = "") -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "shared"))
    try:
        from scripts import context_store as cs
        rid = request_id or __import__("hashlib").sha256(f"request_review:{resource_path}".encode("utf-8")).hexdigest()[:16]
        if cs.is_request_handled(rid):
            cs.write_audit("request_review", "error", "ALREADY_HANDLED", "cli", "local", eid, resource_path, notes, request_id=rid)
            return {"event_id": eid, "status": "error", "error_code": "ALREADY_HANDLED", "request_id": rid}
        cs.record_request(rid, "request_review", resource_path, client_id="cli", session_id="local", notes=notes)
        cs.write_audit("request_review", "ok", "", "cli", "local", eid, resource_path, notes, request_id=rid)
    except Exception:
        pass
    payload = {"resource": resource_path, "notes": notes, "request_id": request_id or rid}
    entry = EventStore().record("review_requested", payload, event_id=eid, channel="codex")
    _dispatch_webhooks("review_requested", eid, payload, entry.get("sequence"))
    return {"event_id": eid, "status": "ok", "next_action": "review", "affected_resources": [resource_path], "notes": notes}


@mcp.tool()
def handoff_task(resource_path: str, to_role: str, notes: str = "", request_id: str = "") -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "shared"))
    try:
        from scripts import context_store as cs
        rid = request_id or __import__("hashlib").sha256(f"handoff_task:{resource_path}:{to_role}".encode("utf-8")).hexdigest()[:16]
        if cs.is_request_handled(rid):
            cs.write_audit("handoff_task", "error", "ALREADY_HANDLED", "cli", "local", eid, resource_path, notes, request_id=rid)
            return {"event_id": eid, "status": "error", "error_code": "ALREADY_HANDLED", "request_id": rid}
        cs.record_request(rid, "handoff_task", resource_path, client_id="cli", session_id="local", notes=notes)
        cs.write_audit("handoff_task", "ok", "", "cli", "local", eid, resource_path, notes, request_id=rid)
    except Exception:
        pass
    payload = {"resource": resource_path, "to_role": to_role, "notes": notes, "request_id": request_id or rid}
    entry = EventStore().record("handoff_task", payload, event_id=eid, channel="codex")
    _dispatch_webhooks("handoff_task", eid, payload, entry.get("sequence"))
    return {"event_id": eid, "status": "ok", "next_action": "handoff", "affected_resources": [resource_path], "notes": notes}


@mcp.tool()
def publish_decision(resource_path: str, decision: str, notes: str = "", request_id: str = "") -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "shared"))
    try:
        from scripts import context_store as cs
        rid = request_id or __import__("hashlib").sha256(f"publish_decision:{resource_path}:{decision}".encode("utf-8")).hexdigest()[:16]
        if cs.is_request_handled(rid):
            cs.write_audit("publish_decision", "error", "ALREADY_HANDLED", "cli", "local", eid, resource_path, notes, request_id=rid)
            return {"event_id": eid, "status": "error", "error_code": "ALREADY_HANDLED", "request_id": rid}
        cs.record_request(rid, "publish_decision", resource_path, client_id="cli", session_id="local", notes=notes)
        cs.write_audit("publish_decision", "ok", "", "cli", "local", eid, resource_path, notes, request_id=rid)
    except Exception:
        pass
    payload = {"resource": resource_path, "decision": decision, "notes": notes, "request_id": request_id or rid}
    entry = EventStore().record("decision_published", payload, event_id=eid, channel="codex")
    _dispatch_webhooks("decision_published", eid, payload, entry.get("sequence"))
    return {"event_id": eid, "status": "ok", "next_action": "publish", "affected_resources": [resource_path], "notes": notes}


@mcp.tool()
def lock_resource(path: str, owner: str, lease_seconds: int = 60, notes: str = "", force: bool = False) -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "shared"))
    target = _ensure_repo_path(path)
    ok = False
    try:
        from scripts import context_store as cs
        ok = cs.lock_resource(str(target.resolve()), owner, lease_seconds, notes, force=force)
        if ok:
            cs.write_audit("lock_resource", "ok", "", "cli", "local", eid, str(target.resolve()), notes)
        else:
            cs.write_audit("lock_resource", "error", "LOCK_UNAVAILABLE", "cli", "local", eid, str(target.resolve()), notes)
    except Exception:
        ok = False
    if not ok:
        return {"event_id": eid, "status": "error", "error_code": "LOCK_UNAVAILABLE"}
    return {"event_id": eid, "status": "ok"}


@mcp.tool()
def renew_lock(path: str, owner: str, lease_seconds: int = 60) -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "shared"))
    target = _ensure_repo_path(path)
    ok = False
    try:
        from scripts import context_store as cs
        ok = cs.renew_lock(str(target.resolve()), owner, lease_seconds)
        cs.write_audit("renew_lock", "ok" if ok else "error", "", "cli", "local", eid, str(target.resolve()), "")
    except Exception:
        ok = False
    return {"event_id": eid, "status": "ok" if ok else "error"}


@mcp.tool()
def release_lock(path: str, owner: str) -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "shared"))
    target = _ensure_repo_path(path)
    ok = False
    try:
        from scripts import context_store as cs
        ok = cs.release_lock(str(target.resolve()), owner)
        cs.write_audit("release_lock", "ok" if ok else "error", "", "cli", "local", eid, str(target.resolve()), "")
    except Exception:
        ok = False
    return {"event_id": eid, "status": "ok" if ok else "error"}


@mcp.tool()
def cleanup_locks() -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "shared"))
    cleaned = 0
    try:
        from scripts import context_store as cs
        cleaned = cs.cleanup_expired_locks()
        cs.write_audit("cleanup_locks", "ok", "", "cli", "local", eid, "", f"cleaned={cleaned}")
    except Exception:
        pass
    return {"event_id": eid, "status": "ok", "cleaned": int(cleaned)}


# Simple event-based tools for M3 tests
@mcp.tool()
def lock_acquire(name: str, event_id: str | None = None) -> dict:
    eid = event_id or ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "M3"))
    entry = EventStore().record("lock_acquired", {"name": name}, event_id=eid, channel="codex")
    return {"event": entry}


@mcp.tool()
def lock_renew(name: str, event_id: str | None = None) -> dict:
    eid = event_id or ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "M3"))
    entry = EventStore().record("lock_renewed", {"name": name}, event_id=eid, channel="codex")
    return {"event": entry}


@mcp.tool()
def lock_release_event(name: str, event_id: str | None = None) -> dict:
    eid = event_id or ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "M3"))
    entry = EventStore().record("lock_released", {"name": name}, event_id=eid, channel="codex")
    return {"event": entry}


@mcp.tool()
def negotiate(status: str = "ALREADY_HANDLED", note: str = "", event_id: str | None = None) -> dict:
    eid = event_id or ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "M3"))
    entry = EventStore().record("negotiation", {"status": status, "note": note}, event_id=eid, channel="codex")
    return {"event": entry}


@mcp.tool()
def heartbeat(info: str = "", event_id: str | None = None) -> dict:
    eid = event_id or ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "M3"))
    entry = EventStore().record("heartbeat", {"info": info}, event_id=eid, channel="codex")
    return {"event": entry}


@mcp.resource(
    "codex://dev-profile",
    title="Developer Profile",
    description="开发者身份与能力清单。",
    mime_type="application/json",
)
def dev_profile_resource() -> str:
    path = STATE_DIR / "dev_profile.json"
    try:
        if path.exists():
            return json.dumps(json.loads(path.read_text(encoding="utf-8")), ensure_ascii=False)
    except Exception:
        pass
    data = {
        "name": os.environ.get("DEV_NAME", "developer"),
        "role": os.environ.get("DEV_ROLE", "owner"),
        "skills": ["backend", "integration", "validation", "orchestration"],
        "capabilities": [
            "implement",
            "verify",
            "retrieve",
            "validate",
            "orchestrate",
        ],
        "contact": os.environ.get("DEV_CONTACT", ""),
    }
    return json.dumps(data, ensure_ascii=False)


@mcp.resource(
    "mcoder://dev-profile",
    title="Developer Profile",
    description="开发者身份与能力清单。",
    mime_type="application/json",
)
def dev_profile_resource_mcoder() -> str:
    return dev_profile_resource()


@mcp.tool()
def set_dev_profile(
    name: str = "",
    role: str = "",
    skills_json: str | None = None,
    capabilities_json: str | None = None,
    contact: str = "",
) -> dict:
    skills = []
    caps = []
    try:
        if skills_json:
            v = json.loads(skills_json)
            if isinstance(v, list):
                skills = v
    except Exception:
        skills = []
    try:
        if capabilities_json:
            v = json.loads(capabilities_json)
            if isinstance(v, list):
                caps = v
    except Exception:
        caps = []
    payload = {}
    if name:
        payload["name"] = name
    if role:
        payload["role"] = role
    if contact:
        payload["contact"] = contact
    if skills:
        payload["skills"] = skills
    if caps:
        payload["capabilities"] = caps
    fp = STATE_DIR / "dev_profile.json"
    try:
        fp.parent.mkdir(parents=True, exist_ok=True)
        base = {}
        if fp.exists():
            try:
                base = json.loads(fp.read_text(encoding="utf-8"))
                if not isinstance(base, dict):
                    base = {}
            except Exception:
                base = {}
        base.update(payload)
        fp.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
        eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "M3"))
        EventStore().record("dev_profile_updated", base, event_id=eid, channel="codex")
        return {"ok": True, "event_id": eid, "profile": base}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.resource(
    "codex://capabilities",
    title="Capabilities",
    description="可用能力与映射的工具/资源。",
    mime_type="application/json",
)
def capabilities_resource() -> str:
    data = {
        "implementation": {
            "tools": [
                "start_task",
                "cancel_task",
                "revalidate",
            ]
        },
        "verification": {
            "tools": [
                "await_completion",
                "get_task_status",
                "heartbeat",
            ],
            "resources": [
                "codex://metrics",
                "mcoder://metrics",
            ],
        },
        "retrieval": {
            "tools": [
                "list_files",
                "read_context",
            ]
        },
        "validation": {
            "tools": [
                "negotiate",
                "lock_acquire",
                "lock_renew",
                "lock_release",
            ]
        },
        "orchestration": {
            "tools": [
                "list_pending_tasks",
                "set_policy",
            ],
            "resources": [
                "codex://peers",
                "mcoder://peers",
                "codex://policy",
            ]
        },
        "identity": {
            "tools": ["set_dev_profile"],
            "resources": ["codex://dev-profile", "mcoder://dev-profile"],
        },
    }
    return json.dumps(data, ensure_ascii=False)


@mcp.resource(
    "mcoder://capabilities",
    title="Capabilities",
    description="可用能力与映射的工具/资源。",
    mime_type="application/json",
)
def capabilities_resource_mcoder() -> str:
    return capabilities_resource()


@mcp.tool()
def publish_status(
    status: str,
    info: str = "",
    event_id: str | None = None,
    session_id: str = "",
    peer_id: str = "",
    role: str = "",
    agent: str = "",
    round_index: int = 0,
    phase: str = "",
    capabilities_json: str = "",
) -> dict:
    eid = event_id or ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "M3"))
    caps = _parse_capabilities_payload(capabilities_json)
    if session_id and not _check_rate_limit(session_id, "publish_status"):
        raise ValueError("RATE_LIMITED")
    session_entry = _upsert_session_status_entry(
        session_id,
        peer_id or session_id or eid,
        event_id=eid,
        role=role,
        agent=agent,
        status=status,
        round_index=round_index,
        phase=phase,
        info=info,
        capabilities=caps if caps else None,
    )
    payload = {
        "status": status,
        "info": info,
        "session_id": session_entry.get("session_id"),
        "peer_id": session_entry.get("peer_id"),
        "role": session_entry.get("role"),
        "agent": session_entry.get("agent"),
        "round": session_entry.get("round"),
        "phase": session_entry.get("phase"),
        "capabilities": session_entry.get("capabilities"),
    }
    entry = EventStore().record("status", payload, event_id=eid, channel="codex")
    _dispatch_webhooks("status", eid, payload, entry.get("sequence"))
    return {"event": entry, "session": session_entry}


@mcp.tool()
def search_code(query: str, glob_pattern: str = "**/*.{py,ts,tsx,md,js,jsx,json}", limit: int = 50, ignore_hidden: bool = True, case_insensitive: bool = True) -> dict:
    if not query:
        raise ValueError("query 不能为空")
    if limit <= 0:
        limit = 50
    flags = re.IGNORECASE if case_insensitive else 0
    pattern = re.compile(query, flags)
    root = REPO_ROOT
    found = []
    parts = []
    if "{" in glob_pattern and "}" in glob_pattern:
        head, tail = glob_pattern.split("{", 1)
        mids, end = tail.split("}", 1)
        for ext in mids.split(","):
            parts.append((head + ext + end).strip())
    else:
        parts.append(glob_pattern)
    visited = set()
    for gp in parts:
        for p in root.rglob(gp):
            if p.is_dir():
                continue
            rel = _relative_path(p)
            if ignore_hidden and any(seg.startswith(".") for seg in Path(rel).parts):
                continue
            if str(p) in visited:
                continue
            visited.add(str(p))
            try:
                text = p.read_text(encoding=DEFAULT_ENCODING, errors="ignore")
            except Exception:
                continue
            for idx, line in enumerate(text.splitlines(), 1):
                if pattern.search(line):
                    found.append({
                        "path": rel,
                        "line": idx,
                        "preview": line[:400],
                    })
                    if len(found) >= limit:
                        eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "shared"))
                        return {"event_id": eid, "count": len(found), "matches": found}
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "shared"))
    return {"event_id": eid, "count": len(found), "matches": found}


@mcp.tool()
def trigger_consistency(mode: str = "fast") -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "M3"))
    script = REPO_ROOT / "scripts" / "channel_consistency_check.py"
    report = STATE_DIR / "channel_report.json"
    ok = False
    code = -1
    if script.exists():
        args = ["python", str(script), "--report-json", str(report)]
        if mode == "full":
            pass
        try:
            res = subprocess.run(args, cwd=str(REPO_ROOT), capture_output=True, text=True)
            code = int(res.returncode)
            ok = code == 0
        except Exception:
            ok = False
    else:
        try:
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text(json.dumps({"error": "script_missing"}, ensure_ascii=False), encoding="utf-8")
            ok = True
            code = 0
        except Exception:
            ok = False
    EventStore().record("trigger_consistency", {"mode": mode, "exit_code": code}, event_id=eid, channel="codex")
    return {"event_id": eid, "ok": bool(ok), "report_path": _relative_path(report)}


@mcp.tool()
def register_peer(
    client_id: str,
    role: str = "coordinator",
    meta_json: str = "",
    session_id: str = "",
    agent: str = "mcp-client",
    ip: str = "127.0.0.1",
    capabilities_json: str = "",
    round_index: int = 0,
    phase: str = "",
    status_text: str = "registered",
) -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "shared"))
    try:
        from scripts import context_store as cs

        caps_raw = capabilities_json.strip() if capabilities_json else ""
        if not caps_raw and meta_json:
            caps_raw = meta_json
        caps_str = caps_raw or "{}"
        sid = session_id or eid
        if not _check_rate_limit(sid, "register_peer"):
            raise ValueError("RATE_LIMITED")
        cs.upsert_peer(client_id, sid, ip, agent, role, caps_str)
        parsed_caps = _parse_capabilities_payload(caps_raw)
        payload = {
            "client_id": client_id,
            "session_id": sid,
            "role": role,
            "agent": agent,
            "ip": ip,
            "status": status_text,
            "round": round_index,
            "phase": phase,
            "capabilities": parsed_caps,
        }
        entry = EventStore().record("peer_registered", payload, event_id=eid, channel="codex")
        _dispatch_webhooks("peer_registered", eid, payload, entry.get("sequence"))
        session_entry = _upsert_session_status_entry(
            sid,
            client_id,
            event_id=eid,
            role=role,
            agent=agent,
            ip=ip,
            status=status_text,
            round_index=round_index,
            phase=phase,
            capabilities=parsed_caps,
        )
        return {"event_id": eid, "ok": True, "session": session_entry}
    except Exception as e:
        return {"event_id": eid, "ok": False, "error": str(e)}


@mcp.tool()
def status_get(session_id: str = "", peer_id: str = "", event_id: str = "") -> dict:
    matches = []
    entries = _load_session_status_entries()
    for entry in entries:
        if session_id and entry.get("session_id") != session_id:
            continue
        if peer_id and entry.get("peer_id") != peer_id:
            continue
        if event_id and entry.get("event_id") != event_id:
            continue
        matches.append(entry)
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "status"))
    return {"event_id": eid, "count": len(matches), "items": matches}


@mcp.tool(name="tasks/subscribe")
def tasks_subscribe(
    filters: dict | None = None,
    session_id: str = "",
    event_id: str = "",
    types: list[str] | None = None,
) -> dict:
    payload = filters.copy() if isinstance(filters, dict) else {}
    session = session_id or payload.get("session_id", "")
    eid = event_id or payload.get("event_id", "")
    type_list = types or payload.get("types") or []
    if not isinstance(type_list, list):
        raise ValueError("types 必须为字符串数组")
    if session and not _check_rate_limit(session, "tasks_subscribe"):
        raise ValueError("RATE_LIMITED")
    subscription_id = payload.get("subscription_id") or f"sub-{uuid.uuid4().hex[:12]}"
    entry = {
        "subscription_id": subscription_id,
        "session_id": session,
        "event_id": eid,
        "types": [str(t) for t in type_list if t],
        "created_at": _iso_now(),
        "last_sequence": int(payload.get("last_sequence") or 0),
    }
    rows = _load_subscriptions()
    rows = [row for row in rows if row.get("subscription_id") != subscription_id]
    rows.append(entry)
    _save_subscriptions(rows)
    return {"event_id": ensure_event_id(), "subscription_id": subscription_id, "filters": entry}


@mcp.tool(name="tasks/get_updates")
def tasks_get_updates(
    event_id: str,
    since_sequence: int = 0,
    limit: int = 100,
    types: list[str] | None = None,
) -> dict:
    if not event_id:
        raise ValueError("event_id 必填")
    items = _query_events(event_id, since_sequence=since_sequence, types=types, limit=limit)
    return {
        "event_id": ensure_event_id(),
        "items": items,
        "next_sequence": items[-1]["sequence"] if items else since_sequence,
    }


@mcp.tool(name="subscriptions/resume")
def subscriptions_resume(subscription_id: str, new_session_id: str) -> dict:
    rows = _load_subscriptions()
    updated = False
    for row in rows:
        if row.get("subscription_id") == subscription_id:
            row["session_id"] = new_session_id
            row["updated_at"] = _iso_now()
            updated = True
            break
    if not updated:
        raise ValueError("subscription_id 不存在")
    _save_subscriptions(rows)
    return {"event_id": ensure_event_id(), "subscription_id": subscription_id, "session_id": new_session_id}


@mcp.tool()
def unregister_peer(client_id: str, session_id: str = "") -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "shared"))
    try:
        db = sqlite3.connect(str(STATE_DIR / "context_store.db"))
        if session_id:
            db.execute("DELETE FROM peers WHERE client_id=? AND session_id=?", (client_id, session_id))
        else:
            db.execute("DELETE FROM peers WHERE client_id=?", (client_id,))
        db.commit()
        EventStore().record("peer_unregistered", {"client_id": client_id}, event_id=eid, channel="codex")
        return {"event_id": eid, "ok": True}
    except Exception as e:
        return {"event_id": eid, "ok": False, "error": str(e)}


@mcp.tool(name="webhooks/register")
def webhooks_register(
    event_types: list[str],
    url: str,
    secret: str = "",
    headers_json: str = "",
    idempotency_key: str = "",
) -> dict:
    if not url:
        raise ValueError("url 必填")
    if not isinstance(event_types, list) or not event_types:
        raise ValueError("event_types 必须为非空数组")
    headers = {}
    if headers_json:
        try:
            headers = json.loads(headers_json)
        except json.JSONDecodeError as exc:
            raise ValueError("headers_json 非法") from exc
    entry = {
        "id": f"wh-{uuid.uuid4().hex[:12]}",
        "url": url,
        "event_types": [str(t) for t in event_types],
        "secret": secret,
        "headers": headers,
        "idempotency_key": idempotency_key,
        "created_at": _iso_now(),
    }
    hooks = _load_webhooks()
    hooks.append(entry)
    _save_webhooks(hooks)
    return {"event_id": ensure_event_id(), "webhook": entry}


@mcp.tool(name="webhooks/unregister")
def webhooks_unregister(webhook_id: str) -> dict:
    hooks = _load_webhooks()
    hooks = [hook for hook in hooks if hook.get("id") != webhook_id and hook.get("url") != webhook_id]
    _save_webhooks(hooks)
    return {"event_id": ensure_event_id(), "ok": True}


@mcp.tool()
def write_file(path: str, content: str, owner: str, require_lock: bool = True, append: bool = False, max_chars: int = 20000) -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "M3"))
    target = _ensure_repo_path(path)
    if require_lock:
        try:
            from scripts import context_store as cs
            st = cs.check_lock(str(target.resolve()))
            if not st.get("locked") or st.get("owner") != owner:
                return {"event_id": eid, "ok": False, "error": "LOCK_REQUIRED"}
        except Exception:
            return {"event_id": eid, "ok": False, "error": "LOCK_CHECK_FAILED"}
    data = content or ""
    if len(data) > max_chars:
        return {"event_id": eid, "ok": False, "error": "CONTENT_TOO_LARGE"}
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        if append and target.exists():
            with target.open("a", encoding=DEFAULT_ENCODING) as fh:
                fh.write(data)
        else:
            target.write_text(data, encoding=DEFAULT_ENCODING)
        EventStore().record("write_file", {"path": _relative_path(target), "owner": owner, "append": append}, event_id=eid, channel="codex")
        return {"event_id": eid, "ok": True, "path": _relative_path(target)}
    except Exception as e:
        return {"event_id": eid, "ok": False, "error": str(e)}


@mcp.tool()
def start_discussion(doc_path: str = "todolist/订餐网站需求.md", rounds: int = 3, owner: str = "dev-1") -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "M3"))
    target = _ensure_repo_path(doc_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        content = "\n".join([
            "# 订餐网站需求",
            "",
            "## 项目目标与范围",
            "",
            "## 角色与用户故事",
            "",
            "## 关键流程",
            "",
            "## 页面清单",
            "",
            "## 数据模型",
            "",
            "## 接口草案",
            "",
            "## 非功能",
            "",
            "## 验收标准",
            "",
            "## 里程碑与风险",
            "",
            "## 讨论记录与变更摘要",
            "",
        ])
        target.write_text(content, encoding=DEFAULT_ENCODING)
    state_path = STATE_DIR / "discussion_state.json"
    try:
        base = {}
        if state_path.exists():
            base = json.loads(state_path.read_text(encoding=DEFAULT_ENCODING)) or {}
        base[str(target)] = {"total": int(max(1, rounds)), "current": 1}
        state_path.write_text(json.dumps(base, ensure_ascii=False), encoding=DEFAULT_ENCODING)
    except Exception:
        pass
    EventStore().record("round_started", {"doc": _relative_path(target), "current": 1, "total": int(max(1, rounds))}, event_id=eid, channel="codex")
    return {"event_id": eid, "ok": True, "doc": _relative_path(target), "round": 1, "total": int(max(1, rounds))}


@mcp.tool()
def request_round_review(doc_path: str, round_index: int, notes: str = "") -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "M3"))
    target = _ensure_repo_path(doc_path)
    r = request_review(_relative_path(target), notes or f"R{int(round_index)} 审阅")
    EventStore().record("round_review_requested", {"doc": _relative_path(target), "round": int(round_index)}, event_id=eid, channel="codex")
    return {"event_id": eid, "ok": True, "review": r}


@mcp.tool()
def assistant_feedback(doc_path: str, round_index: int, summary: str) -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "M3"))
    target = _ensure_repo_path(doc_path)
    text = target.read_text(encoding=DEFAULT_ENCODING)
    block = f"\n### R{int(round_index)} 协助者反馈\n\n{summary}\n"
    target.write_text(text + block, encoding=DEFAULT_ENCODING)
    EventStore().record("round_feedback", {"doc": _relative_path(target), "round": int(round_index), "summary": summary[:2000]}, event_id=eid, channel="mcp")
    return {"event_id": eid, "ok": True}


@mcp.tool()
def merge_round(doc_path: str, round_index: int, owner: str, content_patch: str = "", require_lock: bool = True) -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "M3"))
    target = _ensure_repo_path(doc_path)
    if require_lock:
        try:
            from scripts import context_store as cs
            st = cs.check_lock(str(target.resolve()))
            if not st.get("locked") or st.get("owner") != owner:
                return {"event_id": eid, "ok": False, "error": "LOCK_REQUIRED"}
        except Exception:
            return {"event_id": eid, "ok": False, "error": "LOCK_CHECK_FAILED"}
    if content_patch:
        text = target.read_text(encoding=DEFAULT_ENCODING)
        target.write_text(text + ("\n" if not text.endswith("\n") else "") + content_patch, encoding=DEFAULT_ENCODING)
    state_path = STATE_DIR / "discussion_state.json"
    cur = 0
    total = 0
    try:
        base = {}
        if state_path.exists():
            base = json.loads(state_path.read_text(encoding=DEFAULT_ENCODING)) or {}
        rec = base.get(str(target)) or {"total": 3, "current": int(round_index)}
        cur = int(round_index)
        total = int(rec.get("total", 3))
        EventStore().record("round_merged", {"doc": _relative_path(target), "round": cur}, event_id=eid, channel="codex")
        if cur < total:
            base[str(target)] = {"total": total, "current": cur + 1}
            state_path.write_text(json.dumps(base, ensure_ascii=False), encoding=DEFAULT_ENCODING)
            EventStore().record("round_completed", {"doc": _relative_path(target), "round": cur}, event_id=eid, channel="codex")
            return {"event_id": eid, "ok": True, "next_round": cur + 1, "total": total}
        else:
            base[str(target)] = {"total": total, "current": total}
            state_path.write_text(json.dumps(base, ensure_ascii=False), encoding=DEFAULT_ENCODING)
            EventStore().record("discussion_completed", {"doc": _relative_path(target), "round": cur}, event_id=eid, channel="codex")
            return {"event_id": eid, "ok": True, "completed": True}
    except Exception as e:
        return {"event_id": eid, "ok": False, "error": str(e)}


@mcp.tool()
def get_discussion_status(doc_path: str) -> dict:
    target = _ensure_repo_path(doc_path)
    state_path = STATE_DIR / "discussion_state.json"
    cur = 0
    total = 0
    try:
        if state_path.exists():
            base = json.loads(state_path.read_text(encoding=DEFAULT_ENCODING)) or {}
            rec = base.get(str(target)) or {}
            cur = int(rec.get("current", 0))
            total = int(rec.get("total", 0))
    except Exception:
        pass
    return {"doc": _relative_path(target), "current": cur, "total": total}

 
@mcp.resource(
        "codex://peers",
        title="Peers",
        description="当前在线协作者清单",
        mime_type="application/json",
)
def peers_resource() -> str:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "shared"))
    rows = _merge_peer_rows_with_status()
    ds_path = STATE_DIR / "discussion_state.json"
    doc_state: dict[str, dict] = {}
    try:
        if ds_path.exists():
            doc_state = json.loads(ds_path.read_text(encoding=DEFAULT_ENCODING)) or {}
    except Exception:
        doc_state = {}
    doc_metadata = [
        {
            "doc_path": _relative_path(Path(key)),
            "current_round": value.get("current"),
            "total_rounds": value.get("total"),
        }
        for key, value in doc_state.items()
    ]
    return json.dumps({"event_id": eid, "peers": rows, "documents": doc_metadata}, ensure_ascii=False)


@mcp.resource(
    "mcoder://peers",
    title="Peers",
    description="当前在线协作者清单。",
    mime_type="application/json",
)
def peers_resource_mcoder() -> str:
    return peers_resource()


@mcp.resource(
    "codex://metrics",
    title="Metrics",
    description="本地最小指标集合。",
    mime_type="application/json",
)
def metrics_resource() -> str:
    try:
        conn = sqlite3.connect(str(STATE_DIR / "context_store.db"))
        files_count = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        events_total = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        peers_count = conn.execute("SELECT COUNT(*) FROM peers").fetchone()[0]
        locks_active = conn.execute("SELECT COUNT(*) FROM soft_locks").fetchone()[0]
        mcp_events_total = conn.execute("SELECT COUNT(*) FROM events WHERE channel='mcp'").fetchone()[0]
        fb_events_total = conn.execute("SELECT COUNT(*) FROM events WHERE channel='fb'").fetchone()[0]
        audit_events_total = conn.execute("SELECT COUNT(*) FROM events WHERE channel='audit'").fetchone()[0]
        cur = conn.execute("SELECT payload_json FROM events WHERE event_type='audit'")
        wait_ms = 0
        for (pjson,) in cur.fetchall():
            try:
                pj = json.loads(pjson)
                if pj.get("action") == "lock_wait":
                    wait_ms += int(pj.get("duration_ms", 0))
            except Exception:
                pass
        soft_lock_wait_seconds_total = wait_ms / 1000.0
    except Exception:
        files_count = events_total = peers_count = locks_active = mcp_events_total = fb_events_total = audit_events_total = 0
        soft_lock_wait_seconds_total = 0.0
    return json.dumps({
        "files": int(files_count),
        "events_total": int(events_total),
        "peers": int(peers_count),
        "soft_locks_active": int(locks_active),
        "mcp_events_total": int(mcp_events_total),
        "fb_events_total": int(fb_events_total),
        "audit_events_total": int(audit_events_total),
        "soft_lock_wait_seconds_total": soft_lock_wait_seconds_total,
    }, ensure_ascii=False)


@mcp.resource(
    "codex://policy",
    title="Policy",
    description="等待与完成策略配置。",
    mime_type="application/json",
)
def policy_resource() -> str:
    fp = STATE_DIR / "policy.json"
    if fp.exists():
        try:
            return fp.read_text(encoding=DEFAULT_ENCODING)
        except Exception:
            pass
    return json.dumps({"strict_mcp_await": True}, ensure_ascii=False)


@mcp.tool()
def set_policy(strict_mcp_await: bool = True) -> dict:
    fp = STATE_DIR / "policy.json"
    try:
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(json.dumps({"strict_mcp_await": bool(strict_mcp_await)}, ensure_ascii=False), encoding=DEFAULT_ENCODING)
        eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "policy"))
        EventStore().record("policy_updated", {"strict_mcp_await": bool(strict_mcp_await)}, event_id=eid, channel="codex")
        return {"ok": True, "event_id": eid}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.resource(
    "mcoder://metrics",
    title="Metrics",
    description="本地最小指标集合。",
    mime_type="application/json",
)
def metrics_resource_mcoder() -> str:
    return metrics_resource()


@mcp.tool(name="schema/get")
def schema_get(name: str = "") -> dict:
    if name:
        schema = SCHEMA_REGISTRY.get(name)
        if not schema:
            raise ValueError(f"schema 不存在: {name}")
        return {"event_id": ensure_event_id(), "schemas": {name: schema}}
    return {"event_id": ensure_event_id(), "schemas": SCHEMA_REGISTRY}


@mcp.tool()
def start_task(task: str, payload_json: str = "") -> dict:
    eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "M3"))
    base = {"task": task}
    if payload_json:
        try:
            extra = json.loads(payload_json)
            if isinstance(extra, dict):
                base.update(extra)
        except Exception:
            pass
    EventStore().record("task_started", base, event_id=eid, channel="trea")
    _record_db_event(eid, "trea", "task_started", base)
    return {"event_id": eid}


@mcp.tool()
def get_task_detail(event_id: str, include_history: bool = False, source: str = "db") -> dict:
    """
    根据 event_id 返回任务的结构化信息，可选返回历史记录。
    """

    entries = _load_task_entries(event_id, source)
    if not entries:
        raise ValueError("未找到对应的任务记录，或当前数据源不可用")
    detail = _compose_task_detail(event_id, entries, include_history)
    result = dict(detail)
    result["schema"] = TASK_DETAIL_SCHEMA
    return result


@mcp.tool()
def await_completion(event_id: str, timeout: int = 3600, source: str = "db") -> dict:
    res = v_await_completion(event_id, timeout=timeout, source=source)
    return res


@mcp.tool()
def get_task_status(event_id: str, source: str = "db") -> dict:
    return v_get_task_status(event_id, source=source)


@mcp.tool()
def cancel_task(event_id: str, reason: str = "") -> dict:
    EventStore().record("task_canceled", {"reason": reason}, event_id=event_id, channel="trea")
    _record_db_event(event_id, "trea", "task_canceled", {"reason": reason})
    return {"ok": True}


@mcp.tool()
def revalidate(event_id: str, timeout: int = 3600, source: str = "db") -> dict:
    res = v_await_completion(event_id, timeout=timeout, source=source)
    return res


@mcp.tool()
def list_pending_tasks(channel: str = "", status: str = "waiting", source: str = "db") -> dict:
    if source == "db":
        try:
            conn = sqlite3.connect(str(STATE_DIR / "context_store.db"))
            cur = conn.execute(
                "SELECT event_id, channel, event_type, timestamp FROM events WHERE event_type IN ('task_started','task_completed') ORDER BY timestamp ASC"
            )
            started = {}
            completed = set()
            for eid, ch, et, ts in cur.fetchall():
                if channel and ch != channel:
                    continue
                if et == "task_started":
                    started[eid] = {"event_id": eid, "channel": ch, "timestamp": ts}
                elif et == "task_completed":
                    completed.add(eid)
            items = []
            for eid, ev in started.items():
                st = "waiting" if eid not in completed else "completed"
                if status and st != status:
                    continue
                items.append({"event_id": eid, "channel": ev.get("channel"), "timestamp": ev.get("timestamp"), "status": st})
            return {"items": items}
        except Exception:
            pass
    store = EventStore()
    entries = store.history()
    started = {}
    completed = set()
    for e in entries:
        if channel and e.get("channel") != channel:
            continue
        if e.get("event_type") == "task_started":
            started[e.get("event_id")] = e
        if e.get("event_type") == "task_completed":
            completed.add(e.get("event_id"))
    items = []
    for eid, ev in started.items():
        st = "waiting" if eid not in completed else "completed"
        if status and st != status:
            continue
        items.append({"event_id": eid, "channel": ev.get("channel"), "timestamp": ev.get("timestamp"), "status": st})
    return {"items": items}

@mcp.tool()
def mark_task_completed(event_id: str, summary: str = "", actor: str = "developer", force: bool = False) -> dict:
    policy_path = STATE_DIR / "policy.json"
    strict = True
    try:
        if policy_path.exists():
            p = json.loads(policy_path.read_text(encoding=DEFAULT_ENCODING))
            if isinstance(p, dict):
                strict = bool(p.get("strict_mcp_await", True))
    except Exception:
        strict = True
    if strict and actor != "assistant" and not force:
        eid = ensure_event_id(prefix=os.environ.get("EVENT_ID_PREFIX", "policy"))
        EventStore().record("strict_mcp_violation", {"event_id": event_id, "actor": actor}, event_id=eid, channel="codex")
        return {"ok": False, "error": "STRICT_MCP_ACTIVE"}
    payload = {"summary": summary, "actor": actor} if summary else {"actor": actor}
    EventStore().record("task_completed", payload, event_id=event_id, channel="trea")
    _record_db_event(event_id, "trea", "task_completed", payload)
    return {"ok": True}
 
if __name__ == "__main__":
    path = os.environ.get("FASTMCP_STREAMABLE_HTTP_PATH", "/mcp")
    mcp.run(transport="streamable-http", mount_path=path)
