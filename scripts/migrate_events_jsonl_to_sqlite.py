import argparse
import json
import sqlite3
from pathlib import Path


def ensure_db(db: Path) -> sqlite3.Connection:
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS events (
          event_id TEXT,
          channel TEXT,
          event_type TEXT,
          timestamp TEXT,
          file_id INTEGER,
          payload_json TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_eid ON events(event_id)")
    return conn


def migrate(src: Path, db: Path) -> int:
    if not src.exists():
        return 0
    conn = ensure_db(db)
    inserted = 0
    with src.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            payload = dict(e.get("payload", {}))
            payload.setdefault("sequence", e.get("sequence"))
            payload.setdefault("content_hash", e.get("content_hash"))
            conn.execute(
                "INSERT INTO events(event_id, channel, event_type, timestamp, file_id, payload_json) VALUES(?,?,?,?,?,?)",
                (
                    e.get("event_id"),
                    e.get("channel"),
                    e.get("event_type"),
                    e.get("timestamp"),
                    None,
                    json.dumps(payload, ensure_ascii=False, sort_keys=True),
                ),
            )
            inserted += 1
    conn.commit()
    conn.close()
    return inserted


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jsonl", required=True, help="需要迁移的原始事件 JSONL 文件")
    ap.add_argument("--db", default="state/context_store.db")
    args = ap.parse_args()
    count = migrate(Path(args.jsonl), Path(args.db))
    print(f"migrated={count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
