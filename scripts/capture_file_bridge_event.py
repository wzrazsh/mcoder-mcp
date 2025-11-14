#!/usr/bin/env python3
"""Capture file-bridge events into state/file_bridge_events.jsonl."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Iterable


REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.event_context import EventIDAllocator
from app.event_store import EventStore


STATE_DIR = REPO_ROOT / "state"
STATE_DIR.mkdir(parents=True, exist_ok=True)
FILE_BRIDGE_LOG = STATE_DIR / "file_bridge_events.jsonl"
MCP_LOG = STATE_DIR / "mcp_events.jsonl"
ALLOCATOR = EventIDAllocator()


def _read_file(path: Path) -> dict:
    stat = path.stat()
    encoding = "utf-8"
    data: dict = {
        "path": str(path),
        "size": stat.st_size,
        "mtime": stat.st_mtime,
        "encoding": encoding,
    }
    if stat.st_size == 0:
        data["content_preview"] = ""
        data["line_count"] = 0
        return data

    with path.open("r", encoding=encoding, errors="replace") as handle:
        content = handle.read()

    data["line_count"] = content.count("\n") + 1
    data["content_preview"] = content[:200]
    return data


def capture(
    paths: Iterable[Path],
    *,
    event_id: str | None,
    mirror_to_mcp: bool,
    event_type: str,
    prefix: str,
    retries: int,
) -> None:
    fb_store = EventStore(FILE_BRIDGE_LOG)
    mcp_store = EventStore(MCP_LOG) if mirror_to_mcp else None

    base_id = event_id or ALLOCATOR.next_id(prefix)
    for idx, file_path in enumerate(paths):
        payload = _read_file(file_path)
        override_id = base_id
        if len(paths) > 1:
            override_id = f"{base_id}-{idx+1:02d}"
        attempt = 0
        while True:
            try:
                entry = fb_store.record(event_type, payload, channel="fb", event_id=override_id)
                print(json.dumps({"event_id": entry["event_id"], "path": payload["path"]}))
                if mirror_to_mcp and mcp_store is not None:
                    mcp_store.record(event_type, payload, channel="mcp", event_id=entry["event_id"])
                break
            except Exception as err:  # pragma: no cover
                attempt += 1
                if attempt > retries:
                    print(f"[capture] ERROR writing event {override_id}: {err}", file=sys.stderr)
                    raise
                print(f"[capture] warn attempt {attempt}: {err}", file=sys.stderr)
                time.sleep(0.5)


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture file bridge events")
    parser.add_argument("files", nargs="+", help="Absolute or relative file paths to ingest")
    parser.add_argument(
        "--event-id",
        help="Override generated event ID; when多文件时将自动追加序号",
    )
    parser.add_argument(
        "--event-type",
        default="file_snapshot",
        help="Event type label to store (default: file_snapshot)",
    )
    parser.add_argument(
        "--id-prefix",
        default=os.environ.get("EVENT_ID_PREFIX", "shared"),
        help="Prefix namespace for自动生成的事件ID (default: env EVENT_ID_PREFIX or shared)",
    )
    parser.add_argument(
        "--mirror-to-mcp",
        action="store_true",
        help="Also record the event into state/mcp_events.jsonl using相同payload",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=1,
        help="Retry times when persisting events fails (default: 1)",
    )
    args = parser.parse_args()

    paths = []
    for item in args.files:
        path = Path(item).expanduser()
        if not path.is_absolute():
            path = (Path.cwd() / path).resolve()
        if not path.exists():
            raise FileNotFoundError(f"File not found: {path}")
        if not path.is_file():
            raise ValueError(f"Not a file: {path}")
        paths.append(path)

    capture(
        paths,
        event_id=args.event_id,
        mirror_to_mcp=args.mirror_to_mcp,
        event_type=args.event_type,
        prefix=args.id_prefix,
        retries=max(0, args.retries),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
