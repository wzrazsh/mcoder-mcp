import argparse
import json
import sqlite3
from pathlib import Path


def _load_events(db_path: Path, event_id: str | None) -> list[dict]:
    events: list[dict] = []
    if not db_path.exists():
        return events
    conn = sqlite3.connect(str(db_path))
    try:
        if event_id:
            cur = conn.execute(
                "SELECT event_id, event_type, timestamp, payload_json, channel, sequence FROM events WHERE event_id=? ORDER BY sequence ASC",
                (event_id,),
            )
        else:
            cur = conn.execute(
                "SELECT event_id, event_type, timestamp, payload_json, channel, sequence FROM events ORDER BY sequence ASC"
            )
        rows = cur.fetchall()
    finally:
        conn.close()
    for eid, event_type, timestamp, payload_json, channel, sequence in rows:
        payload = {}
        if payload_json:
            try:
                payload = json.loads(payload_json)
            except json.JSONDecodeError:
                payload = {}
        events.append(
            {
                "event_id": eid,
                "event_type": event_type,
                "timestamp": timestamp,
                "payload": payload,
                "channel": channel,
                "sequence": sequence or 0,
            }
        )
    return events


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="state/context_store.db")
    ap.add_argument("--event-id", required=False)
    ap.add_argument("--require-already-handled", type=int, default=0)
    ap.add_argument("--allow-missing", type=int, default=0)
    args = ap.parse_args()

    db_path = Path(args.db)
    events = _load_events(db_path, args.event_id)

    target_id = args.event_id
    if not target_id:
        for e in reversed(events):
            if e.get("event_type") == "task_started" and e.get("channel") == "codex":
                target_id = e.get("event_id")
                break

    filtered = [e for e in events if e.get("event_id") == target_id and e.get("channel") == "codex"]

    types = [e.get("event_type") for e in filtered]
    have_acquire = "lock_acquired" in types
    have_release = "lock_released" in types or "lock_preempted" in types
    renews = [e for e in filtered if e.get("event_type") == "lock_renewed"]
    orphan_clean = "orphan_lock_cleaned" in types
    negotiation = [e for e in filtered if e.get("event_type") == "negotiation"]
    nh_ok = True
    if args.require_already_handled and negotiation:
        nh_ok = negotiation[-1].get("payload", {}).get("status") == "ALREADY_HANDLED"

    order_ok = True
    seqs = {e.get("event_type"): e.get("sequence", 0) for e in filtered}
    if have_acquire and ("lock_renewed" in seqs) and seqs["lock_renewed"] < seqs["lock_acquired"]:
        order_ok = False
    release_seq = seqs.get("lock_released", seqs.get("lock_preempted", 0))
    if have_release and have_acquire and release_seq < seqs.get("lock_acquired", 0):
        order_ok = False

    ok = have_acquire and have_release and order_ok and nh_ok
    report = {
        "db": str(db_path),
        "event_id": target_id,
        "have_acquire": have_acquire,
        "have_release": have_release,
        "renew_count": len(renews),
        "orphan_clean": orphan_clean,
        "negotiation_count": len(negotiation),
        "already_handled_ok": nh_ok,
        "order_ok": order_ok,
        "ok": ok,
    }
    print(json.dumps(report, ensure_ascii=False))
    if ok or args.allow_missing:
        exit(0)
    exit(1)


if __name__ == "__main__":
    main()
