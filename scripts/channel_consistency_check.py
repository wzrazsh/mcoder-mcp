#!/usr/bin/env python3
"""Channel consistency checker for MCP vs file-bridge events."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple
import json as jsonlib


DEFAULT_STATE_DIR = Path("state")
DEFAULT_FILE_BRIDGE_LOG = DEFAULT_STATE_DIR / "file_bridge_events.jsonl"
DEFAULT_MCP_LOG = DEFAULT_STATE_DIR / "mcp_events.jsonl"


@dataclass
class EventRecord:
    event_id: str
    channel: str
    event_type: str
    content_hash: str
    timestamp: str
    raw: Dict


def _load_events(path: Path, channel_hint: str) -> List[EventRecord]:
    events: List[EventRecord] = []
    if not path.exists():
        return events

    with path.open("r", encoding="utf-8") as fh:
        for idx, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError as err:
                raise ValueError(f"Invalid JSON in {path} at line {idx}: {err}") from err

            event_id = payload.get("event_id")
            if not event_id:
                raise ValueError(f"Missing event_id in {path} line {idx}")

            events.append(
                EventRecord(
                    event_id=event_id,
                    channel=payload.get("channel", channel_hint),
                    event_type=payload.get("event_type", "unknown"),
                    content_hash=payload.get("content_hash") or payload.get("hash", ""),
                    timestamp=payload.get("timestamp", ""),
                    raw=payload,
                )
            )
    return events


def _compare_events(
    bridge_events: List[EventRecord],
    mcp_events: List[EventRecord],
) -> Tuple[List[str], List[str], List[str], Dict[str, EventRecord], Dict[str, EventRecord]]:
    """Return tuples plus lookup maps."""

    bridge_map = {evt.event_id: evt for evt in bridge_events}
    mcp_map = {evt.event_id: evt for evt in mcp_events}

    missing_in_bridge = [event_id for event_id in mcp_map.keys() - bridge_map.keys()]
    missing_in_mcp = [event_id for event_id in bridge_map.keys() - mcp_map.keys()]

    hash_mismatch = []
    for event_id in bridge_map.keys() & mcp_map.keys():
        if bridge_map[event_id].content_hash != mcp_map[event_id].content_hash:
            hash_mismatch.append(event_id)

    return missing_in_bridge, missing_in_mcp, hash_mismatch, bridge_map, mcp_map


def _print_summary(
    bridge_events: List[EventRecord],
    mcp_events: List[EventRecord],
    missing_in_bridge: List[str],
    missing_in_mcp: List[str],
    hash_mismatch: List[str],
    bridge_map: Dict[str, EventRecord],
    mcp_map: Dict[str, EventRecord],
) -> None:
    def latest(events: List[EventRecord]) -> str:
        if not events:
            return "<no events>"
        evt = max(events, key=lambda e: e.timestamp)
        return f"{evt.event_id} ({evt.timestamp or 'n/a'})"

    print("== Channel Consistency Report ==")
    print(f"File bridge events: {len(bridge_events)} | latest: {latest(bridge_events)}")
    print(f"MCP events       : {len(mcp_events)} | latest: {latest(mcp_events)}")
    if missing_in_bridge:
        print("Missing in file bridge:")
        for event_id in sorted(missing_in_bridge):
            evt = mcp_map.get(event_id)
            print(f"  - {event_id}: type={evt.event_type if evt else 'n/a'} ts={evt.timestamp}")
    if missing_in_mcp:
        print("Missing in MCP:")
        for event_id in sorted(missing_in_mcp):
            evt = bridge_map.get(event_id)
            print(f"  - {event_id}: type={evt.event_type if evt else 'n/a'} ts={evt.timestamp}")
    if hash_mismatch:
        print("Hash mismatch events:")
        for event_id in sorted(hash_mismatch):
            b_hash = bridge_map[event_id].content_hash
            m_hash = mcp_map[event_id].content_hash
            print(f"  - {event_id}: file_bridge={b_hash} mcp={m_hash}")
    if not (missing_in_bridge or missing_in_mcp or hash_mismatch):
        print("Channels are consistent ✅")


def main() -> int:
    parser = argparse.ArgumentParser(description="Check MCP vs file bridge consistency")
    parser.add_argument(
        "--file-bridge-log",
        default=str(DEFAULT_FILE_BRIDGE_LOG),
        help="Path to file bridge events JSONL",
    )
    parser.add_argument(
        "--mcp-log",
        default=str(DEFAULT_MCP_LOG),
        help="Path to MCP events JSONL",
    )
    parser.add_argument(
        "--report-json",
        help="Optional path to write detailed JSON report",
    )
    parser.add_argument(
        "--allow-missing",
        choices=["none", "bridge", "mcp", "both"],
        default="none",
        help="Allow missing events on specified channels without failing",
    )
    parser.add_argument(
        "--allow-hash-mismatch",
        action="store_true",
        help="Treat hash mismatches as warnings instead of failures",
    )
    parser.add_argument(
        "--allow-empty",
        action="store_true",
        help="Do not fail when both channels have zero events",
    )
    args = parser.parse_args()

    bridge_events = _load_events(Path(args.file_bridge_log), "file_bridge")
    mcp_events = _load_events(Path(args.mcp_log), "mcp")

    (
        missing_in_bridge,
        missing_in_mcp,
        hash_mismatch,
        bridge_map,
        mcp_map,
    ) = _compare_events(bridge_events, mcp_events)

    _print_summary(
        bridge_events,
        mcp_events,
        missing_in_bridge,
        missing_in_mcp,
        hash_mismatch,
        bridge_map,
        mcp_map,
    )

    report = {
        "file_bridge_count": len(bridge_events),
        "mcp_count": len(mcp_events),
        "missing_in_bridge": missing_in_bridge,
        "missing_in_mcp": missing_in_mcp,
        "hash_mismatch": hash_mismatch,
    }
    if args.report_json:
        Path(args.report_json).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    allow_bridge = args.allow_missing in {"bridge", "both"}
    allow_mcp = args.allow_missing in {"mcp", "both"}
    allow_hash = args.allow_hash_mismatch

    has_missing_bridge = bool(missing_in_bridge)
    has_missing_mcp = bool(missing_in_mcp)
    has_hash = bool(hash_mismatch)

    if not bridge_events and not mcp_events:
        print("No events recorded yet; treat as pending ⏳")
        return 0 if args.allow_empty else 2

    if (has_missing_bridge and not allow_bridge) or (has_missing_mcp and not allow_mcp):
        return 1
    if has_hash and not allow_hash:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
