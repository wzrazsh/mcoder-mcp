import argparse
import hashlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path


def sha256_payload(payload: dict) -> str:
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def check_db(path: Path) -> dict:
    report = {
        "db": str(path),
        "total": 0,
        "decoded": 0,
        "hash_mismatch": 0,
        "bad_timestamp": 0,
        "sequence_non_monotonic": 0,
        "event_ids": {},
        "ok": True,
    }
    if not path.exists():
        report["ok"] = False
        return report
    conn = sqlite3.connect(str(path))
    seq_by_id: dict[str, int] = {}
    try:
        cur = conn.execute(
            "SELECT event_id, event_type, timestamp, payload_json, sequence, content_hash FROM events ORDER BY sequence ASC"
        )
        rows = cur.fetchall()
    finally:
        conn.close()
    report["total"] = len(rows)
    report["decoded"] = len(rows)
    for event_id, event_type, timestamp, payload_json, sequence, content_hash in rows:
        payload = {}
        if payload_json:
            try:
                payload = json.loads(payload_json)
            except json.JSONDecodeError:
                report["decoded"] -= 1
                continue
        expected_hash = sha256_payload(payload)
        if (content_hash or expected_hash) != expected_hash:
            report["hash_mismatch"] += 1
        try:
            datetime.fromisoformat((timestamp or "").replace("Z", "+00:00"))
        except Exception:
            report["bad_timestamp"] += 1
        eid = event_id or ""
        seq = sequence or 0
        last = seq_by_id.get(eid)
        if last is not None and seq <= last:
            report["sequence_non_monotonic"] += 1
        seq_by_id[eid] = seq
    report["event_ids"] = {k: v for k, v in seq_by_id.items()}
    report["ok"] = (
        report["ok"]
        and report["hash_mismatch"] == 0
        and report["bad_timestamp"] == 0
        and report["sequence_non_monotonic"] == 0
    )
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="state/context_store.db")
    ap.add_argument("--report-json", default="-")
    args = ap.parse_args()
    report = check_db(Path(args.db))
    data = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report_json == "-":
        print(data)
    else:
        Path(args.report_json).write_text(data, encoding="utf-8")
    exit(0 if report.get("ok") else 1)


if __name__ == "__main__":
    main()
