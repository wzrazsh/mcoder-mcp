#!/usr/bin/env python3
import json
import sys
from collections import Counter
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "state"
FB_LOG = STATE / "file_bridge_events.jsonl"
MCP_LOG = STATE / "mcp_events.jsonl"


def read_jsonl(path: Path):
    items = []
    if not path.exists():
        return items
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except Exception as e:
                print(f"[sync] skip invalid line in {path}: {e}", file=sys.stderr)
    return items


def main() -> int:
    bridge = read_jsonl(FB_LOG)
    mcp = read_jsonl(MCP_LOG)
    if not bridge or not mcp:
        print(f"[sync] missing logs fb={FB_LOG.exists()} mcp={MCP_LOG.exists()}")
        return 1

    cb = Counter([e.get("event_id") for e in bridge if e.get("event_id")])
    cm = Counter([e.get("event_id") for e in mcp if e.get("event_id")])
    needed = {eid: cb[eid] - cm.get(eid, 0) for eid in cb}
    needed = {eid: n for eid, n in needed.items() if n > 0}

    appended = 0
    with MCP_LOG.open("a", encoding="utf-8") as out:
        for eid, n in needed.items():
            # find a representative entry with this event_id in FB
            candidates = [e for e in bridge if e.get("event_id") == eid]
            if not candidates:
                continue
            base = candidates[0]
            for _ in range(n):
                entry = dict(base)
                entry["channel"] = "mcp"
                out.write(json.dumps(entry, ensure_ascii=False) + "\n")
                appended += 1

    print(
        f"[sync] appended {appended} entries; bridge={len(bridge)} mcp(old)={len(mcp)} mcp(new)={len(mcp)+appended}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

