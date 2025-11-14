#!/usr/bin/env python3
"""Benchmark channel_consistency_check.py with synthetic logs."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = REPO_ROOT / "state"
STATE_DIR.mkdir(exist_ok=True)
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _generate_logs(path: Path, count: int, channel: str) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for idx in range(1, count + 1):
            fh.write(
                json.dumps(
                    {
                        "event_id": f"bench-{idx:06d}",
                        "channel": channel,
                        "event_type": "benchmark",
                        "content_hash": f"hash-{idx}",
                        "timestamp": "2025-01-01T00:00:00Z",
                    }
                )
            )
            fh.write("\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark channel consistency check")
    parser.add_argument("--events", type=int, default=1000, help="Number of synthetic events")
    parser.add_argument(
        "--output",
        default=str(STATE_DIR / "benchmark_channel_report.json"),
        help="Report output path",
    )
    args = parser.parse_args()

    fb_log = STATE_DIR / "benchmark_file_bridge.jsonl"
    mcp_log = STATE_DIR / "benchmark_mcp.jsonl"
    _generate_logs(fb_log, args.events, "file_bridge")
    _generate_logs(mcp_log, args.events, "mcp")

    start = time.perf_counter()
    from scripts import channel_consistency_check as checker

    bridge_events = checker._load_events(fb_log, "file_bridge")
    mcp_events = checker._load_events(mcp_log, "mcp")
    (
        missing_bridge,
        missing_mcp,
        hash_mismatch,
        bridge_map,
        mcp_map,
    ) = checker._compare_events(bridge_events, mcp_events)
    checker._print_summary(
        bridge_events, mcp_events, missing_bridge, missing_mcp, hash_mismatch, bridge_map, mcp_map
    )
    duration = time.perf_counter() - start

    report = {
        "events": args.events,
        "duration_sec": duration,
        "file_size_fb": fb_log.stat().st_size,
        "file_size_mcp": mcp_log.stat().st_size,
    }
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[benchmark] processed {args.events} events in {duration:.3f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
