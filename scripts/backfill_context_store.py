#!/usr/bin/env python3
import argparse
from pathlib import Path

from scripts import context_store as cs
from app.event_context import EventIDAllocator


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill files into SQLite context store")
    parser.add_argument("files", nargs="+", help="Files or directories to ingest (recursively for dirs)")
    parser.add_argument("--id-prefix", default="backfill", help="Event ID prefix (default: backfill)")
    parser.add_argument("--event-id", help="Explicit event ID to use; otherwise auto allocate")
    parser.add_argument("--pattern", default="*", help="Glob pattern when target is a directory")
    args = parser.parse_args()

    allocator = EventIDAllocator()
    eid = args.event_id or allocator.next_id(prefix=args.id_prefix)

    paths: list[Path] = []
    for item in args.files:
        p = Path(item).expanduser().resolve()
        if p.is_dir():
            paths.extend(p.rglob(args.pattern))
        elif p.is_file():
            paths.append(p)
    paths = [p for p in paths if p.is_file()]

    inserted = cs.ingest(paths, event_id=eid, channel="fb", event_type="backfill")
    print(f"[backfill] event={eid} inserted={inserted}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

