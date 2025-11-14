from fastapi import FastAPI, HTTPException, Query, Path as FPath
from fastapi.responses import PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime
from pathlib import Path
import sqlite3, json, os
import uuid

app = FastAPI(title="mCoder MCP HTTP API")
# CORS for local SPA preview on 8080 and 3000 variants
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8080",
        "http://127.0.0.1:8080",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

class Health(BaseModel):
    status: str
    ts: int

class Ready(BaseModel):
    status: str

class Metrics(BaseModel):
    files: int
    events: int
    locks: int
    lock_wait_seconds: int

class ChannelReport(BaseModel):
    status: str
    issues: int

class Peer(BaseModel):
    id: str
    role: Optional[str] = None
    last_beat: int

class Task(BaseModel):
    id: str
    title: str
    status: str
    updated_at: str
    description: Optional[str] = None
    priority: Optional[str] = None
    assignee: Optional[str] = None
    tags: Optional[List[str]] = None
    elapsed: Optional[int] = None

class TaskList(BaseModel):
    items: List[Task]

class TaskSummary(BaseModel):
    waiting: int
    completed: int

class ApprovalItem(BaseModel):
    id: str
    subject: str
    status: str
    updated_at: str
    description: Optional[str] = None

class ApprovalList(BaseModel):
    items: List[ApprovalItem]

class SoftLock(BaseModel):
    resource: str
    owner: str
    reason: Optional[str] = None
    expires_at: str

class SoftLockList(BaseModel):
    items: List[SoftLock]

class EventEntry(BaseModel):
    time: str
    type: str
    resource: str
    summary: str

class EventPage(BaseModel):
    items: List[EventEntry]
    next_cursor: Optional[str] = None

class AuditEntry(BaseModel):
    time: str
    type: str
    resource: str
    summary: str

class AuditPage(BaseModel):
    items: List[AuditEntry]
    next_cursor: Optional[str] = None

class DocsIndex(BaseModel):
    items: List[Dict[str, str]]

class FileIndex(BaseModel):
    items: List[str]

class FileChunk(BaseModel):
    content: str

class ToolParam(BaseModel):
    name: str
    type: str
    placeholder: Optional[str] = None
    options: Optional[List[str]] = None

class ToolMeta(BaseModel):
    name: str
    category: str
    params: List[ToolParam] = Field(default_factory=list)

class ToolList(BaseModel):
    tools: List[ToolMeta]

class ExecuteRequest(BaseModel):
    name: str
    params: Dict[str, Any] = Field(default_factory=dict)
    idempotency_key: Optional[str] = None

class ExecuteResponse(BaseModel):
    event_id: str
    ok: bool
    output: Optional[Dict[str, Any]] = None
    error: Optional[Dict[str, Any]] = None

class StartTaskRequest(BaseModel):
    title: str
    description: Optional[str] = None
    priority: Optional[str] = None
    assignee: Optional[str] = None
    tags: Optional[List[str]] = None
    estimate: Optional[int] = None

class AwaitRequest(BaseModel):
    task_id: str

class AwaitResponse(BaseModel):
    completed: bool
    checks: Optional[List[Dict[str, Any]]] = None

class RevalidateRequest(BaseModel):
    task_id: str

class CancelRequest(BaseModel):
    task_id: str

class HandoffRequest(BaseModel):
    task_id: str
    to_role: str
    notes: Optional[str] = None

class ReviewRequest(BaseModel):
    subject: str
    reason: Optional[str] = None
    attachments: Optional[List[str]] = None

class DecisionRequest(BaseModel):
    id: str
    decision: str
    notes: Optional[str] = None

class LockAcquireRequest(BaseModel):
    resource: str
    ttl: int
    reason: Optional[str] = None

class LockRenewRequest(BaseModel):
    resource: str
    ttl: int

class LockReleaseRequest(BaseModel):
    resource: str

class CleanupResponse(BaseModel):
    count: int

class TriggerResponse(BaseModel):
    job_id: str

class JobStatus(BaseModel):
    status: str
    progress: Optional[int] = None
    result: Optional[Dict[str, Any]] = None
    error: Optional[Dict[str, Any]] = None

root_dir = Path(__file__).resolve().parents[1]
mock_dir = root_dir / "mock"
state_dir = root_dir.parent / "state"
db_path = state_dir / "context_store.db"
DEFAULT_WAIT_TIMEOUT_SECONDS = 300

state: Dict[str, Any] = {
    "peers": [
        {"id": "dev-1", "role": "developer", "last_beat": 1731480000},
        {"id": "qa-1", "role": "qa", "last_beat": 1731480100},
    ],
    "tasks": [
        {"id": "T1001", "title": "实现仪表盘卡片", "status": "waiting", "updated_at": "2025-11-13T02:00:00Z"},
        {"id": "T1002", "title": "接入工具目录与执行", "status": "waiting", "updated_at": "2025-11-13T02:10:00Z"},
        {"id": "T0999", "title": "修复文件片段预览", "status": "completed", "updated_at": "2025-11-12T22:00:00Z", "description": "完成基础加载与容错"},
    ],
    "approvals": [
        {"id": "A101", "subject": "合并配置调整", "status": "waiting", "updated_at": "2025-11-13T02:20:00Z"},
        {"id": "A102", "subject": "发布决策：工具目录", "status": "waiting", "updated_at": "2025-11-13T02:22:00Z"},
    ],
    "locks": [
        {"resource": "/docs/spec.md", "owner": "dev-1", "reason": "编辑", "expires_at": "2025-11-13T03:00:00Z"},
        {"resource": "/app/simple_mcp_server.py", "owner": "dev-1", "reason": "重构", "expires_at": "2025-11-13T03:10:00Z"},
    ],
    "events": [
        {"time": "2025-11-13T02:00:00Z", "type": "tool", "resource": "list_files", "summary": "列出 src 下文件"},
        {"time": "2025-11-13T02:05:00Z", "type": "lock", "resource": "/docs/spec.md", "summary": "获取软锁"},
    ],
    "audit": [
        {"time": "2025-11-13T02:00:00Z", "type": "exec", "resource": "tool:list_files", "summary": "ok"},
        {"time": "2025-11-13T02:05:10Z", "type": "lock", "resource": "/docs/spec.md", "summary": "acquired"},
    ],
    "tools": [
        {"name": "list_files", "category": "文件", "params": [{"name": "path_prefix", "type": "text", "placeholder": "src/"}]},
        {"name": "read_context", "category": "文件", "params": [{"name": "path", "type": "text", "placeholder": "README.md"}]},
    ],
    "jobs": {},
}

# Helpers to read from SQLite/JSON files when available
def _db():
    if not db_path.exists():
        return None
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn

def _count_table(conn, table):
    try:
        cur = conn.execute(f"SELECT COUNT(*) AS c FROM {table}")
        return int(cur.fetchone()["c"]) if cur else 0
    except Exception:
        return 0

def _fetch_all(conn, sql, args=()):
    try:
        cur = conn.execute(sql, args)
        return [dict(r) for r in cur.fetchall()]
    except Exception:
        return []

def _read_json(path: Path):
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return None

def _read_jsonl_tail(path: Path, limit: int = 50):
    items = []
    if not path.exists():
        return items
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    items.append(json.loads(line))
                except Exception:
                    continue
        return items[-limit:]
    except Exception:
        return []

@app.get("/healthz", response_model=Health)
def healthz():
    return {"status": "ok", "ts": int(datetime.utcnow().timestamp())}

@app.get("/readyz", response_model=Ready)
def readyz():
    return {"status": "ok"}

@app.get("/metrics", response_model=Metrics)
def metrics():
    conn = _db()
    if conn:
        files = _count_table(conn, "files")
        events = _count_table(conn, "events")
        locks = _count_table(conn, "soft_locks")
        return {"files": files, "events": events, "locks": locks, "lock_wait_seconds": 0}
    return {"files": 128, "events": len(state["events"]), "locks": len(state["locks"]), "lock_wait_seconds": 0}

@app.get("/channel-report", response_model=ChannelReport)
def channel_report():
    report = _read_json(state_dir / "channel_report.json")
    if report and isinstance(report, dict):
        return {"status": str(report.get("status", "ok")), "issues": int(report.get("issues", 0))}
    return {"status": "ok", "issues": 0}

@app.get("/peers", response_model=List[Peer])
def list_peers():
    conn = _db()
    if conn:
        rows = _fetch_all(conn, "SELECT client_id, role, last_seen FROM peers ORDER BY last_seen DESC LIMIT 100")
        out = []
        for r in rows:
            last_seen = r.get("last_seen") or ""
            try:
                dt = datetime.fromisoformat(last_seen.replace("Z",""))
                last_beat = int(dt.timestamp())
            except Exception:
                last_beat = int(datetime.utcnow().timestamp())
            out.append({
                "id": r.get("client_id",""),
                "role": r.get("role"),
                "last_beat": last_beat
            })
        if out:
            return out
    return state["peers"]

@app.get("/tasks", response_model=TaskList)
def list_tasks():
    conn = _db()
    if conn:
        try:
            rows = _fetch_all(conn, "SELECT event_id, event_type, timestamp, payload_json FROM events WHERE event_type IN ('task_started','task_completed') ORDER BY timestamp ASC")
            started: Dict[str, Dict[str, Any]] = {}
            started_ts: Dict[str, str] = {}
            completed_ts: Dict[str, str] = {}
            for r in rows:
                eid = r.get("event_id") or ""
                et = r.get("event_type") or ""
                ts = r.get("timestamp") or datetime.utcnow().isoformat()+"Z"
                if et == 'task_started':
                    title = eid
                    desc = ""
                    try:
                        pj = json.loads(r.get("payload_json") or "{}")
                        title = pj.get("task") or pj.get("title") or eid
                        desc = pj.get("description") or ""
                    except Exception:
                        pass
                    started[eid] = {"id": eid, "title": title, "description": desc}
                    started_ts[eid] = ts
                elif et == 'task_completed':
                    completed_ts[eid] = ts
            items = []
            for eid, meta in started.items():
                st = 'completed' if eid in completed_ts else 'waiting'
                upd = completed_ts.get(eid) or started_ts.get(eid) or datetime.utcnow().isoformat()+"Z"
                items.append({"id": eid, "title": meta.get("title", eid), "status": st, "updated_at": upd, "description": meta.get("description", "")})
            # 最新更新时间优先
            items.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
            return {"items": items}
        except Exception:
            pass
    return {"items": state["tasks"]}

@app.get("/tasks/summary", response_model=TaskSummary)
def tasks_summary():
    conn = _db()
    if conn:
        try:
            rows = _fetch_all(conn, "SELECT event_id, event_type FROM events WHERE event_type IN ('task_started','task_completed')")
            started = set()
            completed = set()
            for r in rows:
                eid = r.get("event_id") or ""
                et = r.get("event_type") or ""
                if et == "task_started":
                    started.add(eid)
                elif et == "task_completed":
                    completed.add(eid)
            waiting = sum(1 for eid in started if eid not in completed)
            done = sum(1 for eid in started if eid in completed)
            return {"waiting": int(waiting), "completed": int(done)}
        except Exception:
            pass
    w = sum(1 for t in state["tasks"] if t["status"] == "waiting")
    c = sum(1 for t in state["tasks"] if t["status"] == "completed")
    return {"waiting": w, "completed": c}

@app.get("/approvals/pending", response_model=ApprovalList)
def approvals_pending():
    # Approvals pending currently not stored in SQLite; fallback
    return {"items": state["approvals"]}

@app.get("/soft-locks", response_model=SoftLockList)
def soft_locks():
    conn = _db()
    if conn:
        rows = _fetch_all(conn, "SELECT resource_path, owner, expires_at, status, notes FROM soft_locks ORDER BY expires_at DESC")
        if rows:
            out = []
            for r in rows:
                out.append({
                    "resource": r.get("resource_path",""),
                    "owner": r.get("owner",""),
                    "reason": r.get("notes",""),
                    "expires_at": r.get("expires_at",""),
                })
            return {"items": out}
    return {"items": state["locks"]}

@app.get("/events/recent", response_model=EventPage)
def events_recent(cursor: Optional[str] = None):
    conn = _db()
    if conn:
        rows = _fetch_all(conn, "SELECT event_id, timestamp, event_type, file_id, payload_json FROM events ORDER BY timestamp DESC LIMIT 50")
        items = []
        for r in rows:
            payload = {}
            try:
                if r.get("payload_json"): payload = json.loads(r["payload_json"]) or {}
            except Exception:
                payload = {}
            items.append({
                "time": r.get("timestamp") or datetime.utcnow().isoformat()+"Z",
                "type": r.get("event_type") or "event",
                "resource": payload.get("path") or ("file_id:"+str(r.get("file_id")) if r.get("file_id") is not None else ""),
                "summary": payload.get("summary") or payload.get("content_preview") or payload.get("action") or "",
            })
        if items:
            return {"items": items, "next_cursor": None}
    items = state["events"]
    return {"items": items, "next_cursor": None}

@app.get("/audit-log", response_model=AuditPage)
def audit_log(cursor: Optional[str] = None):
    # Prefer JSONL source
    items = _read_jsonl_tail(state_dir / "audit_events.jsonl", limit=50)
    if items:
        # Normalize fields
        norm = []
        for it in items:
            norm.append({
                "time": it.get("time") or it.get("ts") or datetime.utcnow().isoformat() + "Z",
                "type": it.get("type") or it.get("event_type") or "log",
                "resource": it.get("resource") or it.get("path") or "-",
                "summary": it.get("summary") or it.get("message") or ""
            })
        items = norm
    else:
        items = state["audit"]
    return {"items": items, "next_cursor": None}

@app.get("/docs/index", response_model=DocsIndex)
def docs_index():
    items = []
    docs_dir = mock_dir / "docs"
    if docs_dir.exists():
        for p in docs_dir.glob("*.md"):
            items.append({"title": p.stem, "path": p.name})
    return {"items": items}

@app.get("/docs/{path}")
def doc_content(path: str):
    p = mock_dir / "docs" / path
    if not p.exists() or not p.is_file():
        raise HTTPException(404, "doc not found")
    return PlainTextResponse(p.read_text(encoding="utf-8"))

@app.get("/files/index", response_model=FileIndex)
def files_index():
    conn = _db()
    if conn:
        rows = _fetch_all(conn, "SELECT path FROM files ORDER BY path LIMIT 1000")
        if rows:
            return {"items": [r["path"] for r in rows]}
    items = ["README.md", "docs/mcp_service_technical_blueprint.md", "app/simple_mcp_server.py", "scripts/context_store.py"]
    return {"items": items}

@app.get("/files/chunks", response_model=FileChunk)
def file_chunks(path: str = Query(...)):
    conn = _db()
    if conn:
        frow = _fetch_all(conn, "SELECT id FROM files WHERE path = ?", (path,))
        if frow:
            file_id = frow[0]["id"]
            rows = _fetch_all(conn, "SELECT content FROM file_chunks WHERE file_id = ? AND chunk_index = 0", (file_id,))
            if rows:
                return {"content": rows[0].get("content", "")}
    p = root_dir.parent / path if path else None
    if not p or not p.exists() or not p.is_file():
        f = mock_dir / "fileChunks.json"
        return {"content": f.read_text(encoding="utf-8") if f.exists() else ""}
    text = p.read_text(encoding="utf-8", errors="ignore")
    return {"content": text[:2000]}

@app.get("/config")
def config():
    cfg_file = (root_dir / "app-config.json")
    if cfg_file.exists():
        try:
            cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
            if isinstance(cfg, dict):
                cfg.setdefault("WAIT_TIMEOUT_SECONDS", DEFAULT_WAIT_TIMEOUT_SECONDS)
                return cfg
        except Exception:
            pass
    return {"FASTMCP_STREAMABLE_HTTP_PATH": "/mcp", "WAIT_TIMEOUT_SECONDS": DEFAULT_WAIT_TIMEOUT_SECONDS, "apiMode": "real", "realApiBase": "http://127.0.0.1:5173"}

@app.post("/trigger_consistency", response_model=TriggerResponse)
def trigger_consistency():
    job_id = "job-" + uuid.uuid4().hex[:8]
    state["jobs"][job_id] = {"status": "completed"}
    return {"job_id": job_id}

@app.get("/jobs/{job_id}", response_model=JobStatus)
def job_status(job_id: str = FPath(...)):
    job = state["jobs"].get(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    return job

@app.post("/tasks/start", response_model=Task)
def start_task(req: StartTaskRequest):
    eid = "WEB-" + uuid.uuid4().hex[:8]
    ts = datetime.utcnow().isoformat() + "Z"
    t = {"id": eid, "title": req.title, "status": "waiting", "updated_at": ts, "description": req.description or ""}
    try:
        conn = _db()
        if conn:
            payload = {"title": req.title, "description": req.description or ""}
            conn.execute(
                "INSERT INTO events(event_id, channel, event_type, timestamp, file_id, payload_json) VALUES(?,?,?,?,?,?)",
                (eid, "web", "task_started", ts, None, json.dumps(payload, ensure_ascii=False)),
            )
            conn.commit()
    except Exception:
        pass
    state["tasks"].insert(0, t)
    return t

@app.post("/tasks/await_completion", response_model=AwaitResponse)
def await_completion(req: AwaitRequest):
    timeout = DEFAULT_WAIT_TIMEOUT_SECONDS
    try:
        cfg = config()
        if isinstance(cfg, dict):
            timeout = int(cfg.get("WAIT_TIMEOUT_SECONDS", DEFAULT_WAIT_TIMEOUT_SECONDS))
    except Exception:
        pass
    task_id = req.task_id
    deadline = datetime.utcnow().timestamp() + timeout
    conn = _db()
    if not conn:
        return {"completed": False}
    while True:
        rows = _fetch_all(
            conn,
            "SELECT channel, event_type, timestamp, payload_json FROM events WHERE event_id = ? AND event_type = 'task_completed' ORDER BY timestamp DESC LIMIT 1",
            (task_id,),
        )
        if rows:
            # 页面提示也可结束会话；严格MCP策略应由调用方在发起时控制
            r = rows[0]
            summary = ""
            try:
                if r.get("payload_json"):
                    pj = json.loads(r["payload_json"]) or {}
                    summary = pj.get("summary", "")
            except Exception:
                summary = ""
            return {"completed": True, "summary": summary}
        if datetime.utcnow().timestamp() >= deadline:
            return {"completed": False}
        import time as _t
        _t.sleep(0.5)

@app.post("/tasks/revalidate")
def revalidate(req: RevalidateRequest):
    return {"ok": True, "checks": [{"name": "health", "status": "ok"}]}

@app.post("/tasks/cancel")
def cancel_task(req: CancelRequest):
    found = False
    for t in state["tasks"]:
        if t["id"] == req.task_id:
            t["status"] = "completed"
            t["updated_at"] = datetime.utcnow().isoformat() + "Z"
            found = True
            break
    try:
        conn = _db()
        if conn:
            conn.execute(
                "INSERT INTO events(event_id, channel, event_type, timestamp, file_id, payload_json) VALUES(?,?,?,?,?,?)",
                (req.task_id, "web", "task_completed", datetime.utcnow().isoformat()+"Z", None, json.dumps({"summary": "canceled"}, ensure_ascii=False)),
            )
            conn.commit()
            found = True or found
    except Exception:
        pass
    if found:
        return {"ok": True}
    raise HTTPException(404, "task not found")

@app.get("/tasks/{task_id}", response_model=Task)
def get_task(task_id: str = FPath(...)):
    for t in state["tasks"]:
        if t["id"] == task_id:
            return t
    raise HTTPException(404, "task not found")

@app.post("/tasks/handoff")
def handoff(req: HandoffRequest):
    return {"ok": True}

@app.post("/approvals/request_review")
def request_review(req: ReviewRequest):
    a = {"id": "A" + uuid.uuid4().hex[:6]}
    return a

@app.post("/approvals/publish_decision")
def publish_decision(req: DecisionRequest):
    return {"ok": True}

@app.post("/locks/acquire")
def lock_acquire(req: LockAcquireRequest):
    state["locks"].append({"resource": req.resource, "owner": "dev-1", "reason": req.reason or "", "expires_at": datetime.utcnow().isoformat() + "Z"})
    return {"ok": True}

@app.post("/locks/renew")
def lock_renew(req: LockRenewRequest):
    return {"ok": True}

@app.post("/locks/release")
def lock_release(req: LockReleaseRequest):
    state["locks"] = [l for l in state["locks"] if l["resource"] != req.resource]
    return {"ok": True}

@app.post("/locks/cleanup", response_model=CleanupResponse)
def locks_cleanup():
    return {"count": 0}

@app.get("/tools", response_model=ToolList)
def tools():
    return {"tools": state["tools"]}

@app.post("/tools/execute", response_model=ExecuteResponse)
def tools_execute(req: ExecuteRequest):
    eid = "evt-" + uuid.uuid4().hex
    return {"event_id": eid, "ok": True, "output": {"name": req.name, "params": req.params}}