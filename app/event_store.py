from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


STATE_DIR = Path(__file__).resolve().parent.parent / "state"
DB_PATH = STATE_DIR / "context_store.db"


def _ensure_db() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS events (
          event_id TEXT,
          channel TEXT,
          event_type TEXT,
          timestamp TEXT,
          file_id INTEGER,
          payload_json TEXT,
          sequence INTEGER,
          content_hash TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_eid ON events(event_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_seq ON events(sequence)")
    _ensure_column(conn, "sequence", "INTEGER")
    _ensure_column(conn, "content_hash", "TEXT")
    _backfill_sequence(conn)
    _backfill_content_hash(conn)
    conn.close()


def _ensure_column(conn: sqlite3.Connection, column: str, col_type: str) -> None:
    cur = conn.execute("PRAGMA table_info(events)")
    columns = [row[1] for row in cur.fetchall()]
    if column not in columns:
        conn.execute(f"ALTER TABLE events ADD COLUMN {column} {col_type}")
        conn.commit()


def _backfill_sequence(conn: sqlite3.Connection) -> None:
    cur = conn.execute("SELECT COUNT(1) FROM events WHERE sequence IS NULL")
    if cur.fetchone()[0]:
        seq = conn.execute("SELECT COALESCE(MAX(sequence), 0) FROM events").fetchone()[0] or 0
        rows = conn.execute("SELECT rowid FROM events WHERE sequence IS NULL ORDER BY rowid ASC").fetchall()
        for (rowid,) in rows:
            seq += 1
            conn.execute("UPDATE events SET sequence=? WHERE rowid=?", (seq, rowid))
        conn.commit()


def _backfill_content_hash(conn: sqlite3.Connection) -> None:
    cur = conn.execute("SELECT rowid, payload_json FROM events WHERE content_hash IS NULL OR content_hash=''")
    rows = cur.fetchall()
    if not rows:
        return
    for rowid, payload_json in rows:
        payload = {}
        if payload_json:
            try:
                payload = json.loads(payload_json)
            except json.JSONDecodeError:
                payload = {}
        conn.execute("UPDATE events SET content_hash=? WHERE rowid=?", (_hash_payload(payload), rowid))
    conn.commit()


def _hash_payload(payload: Dict[str, Any]) -> str:
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


class EventStore:
    def __init__(self, path: Path | str | None = None):
        self.db_path = DB_PATH
        _ensure_db()

    def _next_sequence(self, conn: sqlite3.Connection) -> int:
        cur = conn.execute("SELECT COALESCE(MAX(sequence), 0) FROM events")
        latest = cur.fetchone()[0] or 0
        return latest + 1

    def record(
        self,
        event_type: str,
        payload: Dict[str, Any],
        *,
        channel: Optional[str] = None,
        event_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        entry_payload = dict(payload)
        content_hash = _hash_payload(entry_payload)
        timestamp = datetime.now(timezone.utc).isoformat()
        conn = sqlite3.connect(str(self.db_path))
        conn.execute("BEGIN IMMEDIATE")
        seq = self._next_sequence(conn)
        eid = event_id or f"mcp-{seq:06d}"
        conn.execute(
            "INSERT INTO events(event_id, channel, event_type, timestamp, file_id, payload_json, sequence, content_hash) VALUES(?,?,?,?,?,?,?,?)",
            (
                eid,
                channel or "mcp",
                event_type,
                timestamp,
                None,
                json.dumps(entry_payload, ensure_ascii=False, sort_keys=True),
                seq,
                content_hash,
            ),
        )
        conn.commit()
        conn.close()
        return {
            "event_id": eid,
            "sequence": seq,
            "channel": channel or "mcp",
            "event_type": event_type,
            "timestamp": timestamp,
            "content_hash": content_hash,
            "payload": entry_payload,
        }

    def history(self, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(str(self.db_path))
        query = "SELECT event_id, channel, event_type, timestamp, payload_json, sequence, content_hash FROM events ORDER BY sequence ASC"
        params: tuple[Any, ...] = ()
        if limit is not None:
            query += " LIMIT ?"
            params = (limit,)
        cur = conn.execute(query, params)
        rows = cur.fetchall()
        conn.close()
        entries: List[Dict[str, Any]] = []
        for event_id, channel, event_type, timestamp, payload_json, sequence, content_hash in rows:
            payload = {}
            if payload_json:
                try:
                    payload = json.loads(payload_json)
                except json.JSONDecodeError:
                    payload = {}
            entries.append(
                {
                    "event_id": event_id,
                    "sequence": sequence,
                    "channel": channel,
                    "event_type": event_type,
                    "timestamp": timestamp,
                    "content_hash": content_hash or _hash_payload(payload),
                    "payload": payload,
                }
            )
        return entries

    def wait_for_event(
        self,
        *,
        event_type: Optional[str] = None,
        event_id: Optional[str] = None,
        channel: Optional[str] = None,
        predicate: Optional[Any] = None,
        timeout: Optional[float] = None,
        poll_interval: float = 0.5,
        start_sequence: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        start = time.time()
        next_seq = start_sequence or 1
        while True:
            if timeout is not None and (time.time() - start) > timeout:
                return None
            conn = sqlite3.connect(str(self.db_path))
            cur = conn.execute(
                """
                SELECT event_id, channel, event_type, timestamp, payload_json, sequence, content_hash
                FROM events
                WHERE sequence >= ?
                ORDER BY sequence ASC
                """,
                (next_seq,),
            )
            rows = cur.fetchall()
            conn.close()
            for event_id_value, channel_value, event_type_value, timestamp, payload_json, sequence, content_hash in rows:
                payload = {}
                if payload_json:
                    try:
                        payload = json.loads(payload_json)
                    except json.JSONDecodeError:
                        payload = {}
                entry = {
                    "event_id": event_id_value,
                    "sequence": sequence,
                    "channel": channel_value,
                    "event_type": event_type_value,
                    "timestamp": timestamp,
                    "content_hash": content_hash or _hash_payload(payload),
                    "payload": payload,
                }
                if event_type and entry["event_type"] != event_type:
                    continue
                if event_id and entry["event_id"] != event_id:
                    continue
                if channel and entry["channel"] != channel:
                    continue
                if predicate and not predicate(entry):
                    continue
                return entry
            if rows:
                next_seq = rows[-1][5] + 1  # last sequence + 1
            time.sleep(poll_interval)
