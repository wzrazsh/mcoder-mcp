#!/usr/bin/env python3
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

REPO_ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = REPO_ROOT / "state"
DB_PATH = STATE_DIR / "context_store.db"
REPO_ROOT_ABS = REPO_ROOT.resolve()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_db() -> sqlite3.Connection:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    init = not DB_PATH.exists()
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.executescript(
        """
            CREATE TABLE IF NOT EXISTS files (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              path TEXT UNIQUE,
              size INTEGER,
              mtime REAL,
              hash_sha256 TEXT,
              last_event_id TEXT,
              updated_at TEXT
            );
            CREATE TABLE IF NOT EXISTS file_chunks (
              file_id INTEGER,
              chunk_index INTEGER,
              content TEXT,
              content_hash TEXT,
              PRIMARY KEY (file_id, chunk_index)
            );
            CREATE TABLE IF NOT EXISTS events (
              event_id TEXT,
              channel TEXT,
              event_type TEXT,
              timestamp TEXT,
              file_id INTEGER,
              payload_json TEXT
            );
            CREATE TABLE IF NOT EXISTS peers (
              client_id TEXT,
              session_id TEXT,
              ip TEXT,
              agent TEXT,
              role TEXT,
              capabilities TEXT,
              last_seen TEXT,
              PRIMARY KEY (client_id, session_id)
            );
            CREATE TABLE IF NOT EXISTS soft_locks (
              resource_path TEXT PRIMARY KEY,
              owner TEXT,
              expires_at TEXT,
              status TEXT,
              notes TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_files_path ON files(path);
            CREATE INDEX IF NOT EXISTS idx_files_updated ON files(updated_at);
            CREATE INDEX IF NOT EXISTS idx_events_eid ON events(event_id);
        """
    )
    return conn


def _read_text(path: Path, max_chars: int = 20000) -> tuple[str, str, bool]:
    full = path.read_text(encoding="utf-8", errors="replace")
    if len(full) > max_chars:
        return full, full[:max_chars], True
    return full, full, False


def ingest(paths: Iterable[str | Path], event_id: str, channel: str, event_type: str = "file_snapshot", max_chars: int = 20000) -> int:
    conn = _ensure_db()
    inserted = 0
    for p in paths:
        file_path = Path(p).resolve()
        # ensure path is inside repository
        try:
            file_path.relative_to(REPO_ROOT_ABS)
        except Exception:
            continue
        if not file_path.exists() or not file_path.is_file():
            continue
        stat = file_path.stat()
        full_text, chunk_text, truncated = _read_text(file_path, max_chars=max_chars)
        full_hash = hashlib.sha256(full_text.encode("utf-8")).hexdigest()
        now = _utc_now_iso()
        conn.execute(
            """
            INSERT INTO files(path, size, mtime, hash_sha256, last_event_id, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(path) DO UPDATE SET
              size=excluded.size,
              mtime=excluded.mtime,
              hash_sha256=excluded.hash_sha256,
              last_event_id=excluded.last_event_id,
              updated_at=excluded.updated_at
            """,
            (str(file_path), stat.st_size, stat.st_mtime, full_hash, event_id, now),
        )
        cur = conn.execute("SELECT id FROM files WHERE path=?", (str(file_path),))
        row = cur.fetchone()
        if row:
            file_id = row[0]
            conn.execute(
                """
                INSERT INTO file_chunks(file_id, chunk_index, content, content_hash)
                VALUES (?, 0, ?, ?)
                ON CONFLICT(file_id, chunk_index) DO UPDATE SET
                  content=excluded.content,
                  content_hash=excluded.content_hash
                """,
                (file_id, chunk_text, hashlib.sha256(chunk_text.encode("utf-8")).hexdigest()),
            )
            payload = {
                "path": str(file_path),
                "size": stat.st_size,
                "mtime": stat.st_mtime,
                "encoding": "utf-8",
                "line_count": full_text.count("\n") + (1 if full_text else 0),
                "content_preview": full_text[:200],
                "truncated": truncated,
            }
            conn.execute(
                """
                INSERT INTO events(event_id, channel, event_type, timestamp, file_id, payload_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (event_id, channel, event_type, now, file_id, json.dumps(payload, ensure_ascii=False)),
            )
            inserted += 1
    conn.commit()
    return inserted


def list_cached_files(pattern: str = "%", limit: int = 50, directory: str | None = None) -> list[tuple[str, int, float]]:
    conn = _ensure_db()
    if directory:
        dir_abs = str(Path(directory).resolve())
        cur = conn.execute(
            "SELECT path,size,mtime FROM files WHERE path LIKE ? AND path LIKE ? ORDER BY updated_at DESC LIMIT ?",
            (dir_abs + "%", pattern, limit),
        )
    else:
        cur = conn.execute(
            "SELECT path,size,mtime FROM files WHERE path LIKE ? ORDER BY updated_at DESC LIMIT ?",
            (pattern, limit),
        )
    return cur.fetchall()


def read_cached_chunk(path: str) -> tuple[str | None, bool]:
    conn = _ensure_db()
    cur = conn.execute("SELECT id FROM files WHERE path=?", (path,))
    row = cur.fetchone()
    if not row:
        return None, False
    file_id = row[0]
    cur = conn.execute("SELECT content FROM file_chunks WHERE file_id=? AND chunk_index=0", (file_id,))
    r2 = cur.fetchone()
    if not r2:
        return None, False
    return r2[0], True


def _append_jsonl(path: Path, obj: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False) + "\n")


def write_audit(action: str, status: str, reason: str = "", client_id: str = "", session_id: str = "", event_id: str = "", resource_path: str = "", notes: str = "", duration_ms: int | None = None, request_id: str | None = None) -> None:
    conn = _ensure_db()
    payload = {
        "action": action,
        "status": status,
        "reason": reason,
        "client_id": client_id,
        "session_id": session_id,
        "event_id": event_id,
        "resource_path": resource_path,
        "notes": notes,
    }
    if duration_ms is not None:
        payload["duration_ms"] = int(duration_ms)
    if request_id:
        payload["request_id"] = request_id
    conn.execute(
        "INSERT INTO events(event_id, channel, event_type, timestamp, file_id, payload_json) VALUES(?,?,?,?,?,?)",
        (event_id or "", "audit", "audit", _utc_now_iso(), None, json.dumps(payload, ensure_ascii=False)),
    )
    conn.commit()
    _append_jsonl(STATE_DIR / "audit_events.jsonl", {"timestamp": _utc_now_iso(), **payload})


def upsert_peer(client_id: str, session_id: str, ip: str, agent: str, role: str, capabilities: str) -> None:
    conn = _ensure_db()
    conn.execute(
        """
        INSERT INTO peers(client_id, session_id, ip, agent, role, capabilities, last_seen)
        VALUES(?,?,?,?,?,?,?)
        ON CONFLICT(client_id, session_id) DO UPDATE SET
          ip=excluded.ip,
          agent=excluded.agent,
          role=excluded.role,
          capabilities=excluded.capabilities,
          last_seen=excluded.last_seen
        """,
        (client_id, session_id, ip, agent, role, capabilities, _utc_now_iso()),
    )
    conn.commit()


def list_peers(limit: int = 50) -> list[dict]:
    conn = _ensure_db()
    cur = conn.execute(
        "SELECT client_id, session_id, ip, agent, role, capabilities, last_seen FROM peers ORDER BY last_seen DESC LIMIT ?",
        (limit,),
    )
    rows = []
    for c, s, ip, agent, role, caps, seen in cur.fetchall():
        rows.append({
            "client_id": c,
            "session_id": s,
            "ip": ip,
            "agent": agent,
            "role": role,
            "capabilities": caps,
            "last_seen": seen,
        })
    return rows


def _now_ts() -> float:
    return datetime.now(timezone.utc).timestamp()


def lock_resource(resource_path: str, owner: str, lease_seconds: int = 60, notes: str = "", force: bool = False) -> bool:
    conn = _ensure_db()
    rp = str(Path(resource_path).resolve())
    expires = datetime.fromtimestamp(_now_ts() + lease_seconds, timezone.utc).isoformat()
    cur = conn.execute("SELECT owner, expires_at, status FROM soft_locks WHERE resource_path=?", (rp,))
    row = cur.fetchone()
    if row:
        cur_owner, cur_exp, cur_status = row
        try:
            exp_ts = datetime.fromisoformat(cur_exp).timestamp()
        except Exception:
            try:
                exp_ts = float(cur_exp)
            except Exception:
                exp_ts = _now_ts() + 1
        if exp_ts < _now_ts() or force:
            conn.execute(
                "UPDATE soft_locks SET owner=?, expires_at=?, status='active', notes=? WHERE resource_path=?",
                (owner, expires, notes, rp),
            )
            conn.commit()
            return True
        return False
    conn.execute(
        "INSERT INTO soft_locks(resource_path, owner, expires_at, status, notes) VALUES(?,?,?,?,?)",
        (rp, owner, expires, "active", notes),
    )
    conn.commit()
    return True


def renew_lock(resource_path: str, owner: str, lease_seconds: int = 60) -> bool:
    conn = _ensure_db()
    rp = str(Path(resource_path).resolve())
    expires = datetime.fromtimestamp(_now_ts() + lease_seconds, timezone.utc).isoformat()
    cur = conn.execute("SELECT owner, status FROM soft_locks WHERE resource_path=?", (rp,))
    row = cur.fetchone()
    if not row:
        return False
    if row[0] != owner:
        return False
    conn.execute("UPDATE soft_locks SET expires_at=?, status='active' WHERE resource_path=?", (expires, rp))
    conn.commit()
    return True


def release_lock(resource_path: str, owner: str) -> bool:
    conn = _ensure_db()
    rp = str(Path(resource_path).resolve())
    cur = conn.execute("SELECT owner FROM soft_locks WHERE resource_path=?", (rp,))
    row = cur.fetchone()
    if not row:
        return False
    if row[0] != owner:
        return False
    conn.execute("DELETE FROM soft_locks WHERE resource_path=?", (rp,))
    conn.commit()
    return True


def check_lock(resource_path: str) -> dict:
    conn = _ensure_db()
    rp = str(Path(resource_path).resolve())
    cur = conn.execute("SELECT owner, expires_at, status, notes FROM soft_locks WHERE resource_path=?", (rp,))
    row = cur.fetchone()
    if not row:
        return {"locked": False}
    owner, exp, st, notes = row
    return {"locked": True, "owner": owner, "expires_at": exp, "status": st, "notes": notes}


def cleanup_expired_locks() -> int:
    conn = _ensure_db()
    now_iso = _utc_now_iso()
    cur = conn.execute("SELECT COUNT(*) FROM soft_locks WHERE datetime(expires_at) < datetime(?)", (now_iso,))
    count = cur.fetchone()[0]
    conn.execute("DELETE FROM soft_locks WHERE datetime(expires_at) < datetime(?)", (now_iso,))
    conn.commit()
    return int(count)


def is_request_handled(request_id: str) -> bool:
    conn = _ensure_db()
    # tolerate optional whitespace after colon in JSON dumps
    like_key = '%"request_id"%'
    like_val = f'%"{request_id}"%'
    cur = conn.execute(
        "SELECT COUNT(*) FROM events WHERE event_type='request' AND payload_json LIKE ? AND payload_json LIKE ?",
        (like_key, like_val),
    )
    return cur.fetchone()[0] > 0


def record_request(request_id: str, action: str, resource_path: str, client_id: str = "", session_id: str = "", notes: str = "") -> None:
    conn = _ensure_db()
    payload = {
        "request_id": request_id,
        "action": action,
        "resource_path": resource_path,
        "client_id": client_id,
        "session_id": session_id,
        "notes": notes,
    }
    conn.execute(
        "INSERT INTO events(event_id, channel, event_type, timestamp, file_id, payload_json) VALUES(?,?,?,?,?,?)",
        ("", "collab", "request", _utc_now_iso(), None, json.dumps(payload, ensure_ascii=False)),
    )
    conn.commit()
