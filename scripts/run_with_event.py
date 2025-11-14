#!/usr/bin/env python3
"""Run commands/files capture within a shared event scope."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import List

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.event_context import event_scope

CAPTURE_SCRIPT = REPO_ROOT / "scripts" / "capture_file_bridge_event.py"


def _log(msg: str) -> None:
    print(f"[event] {msg}")


def _log_error(msg: str) -> None:
    print(f"[event] ERROR: {msg}", file=sys.stderr)


def _capture(
    event_id: str,
    files: List[str],
    mirror: bool,
    event_type: str,
    prefix: str,
    retries: int,
) -> bool:
    if not files:
        return True
    cmd = [
        sys.executable,
        str(CAPTURE_SCRIPT),
        "--event-id",
        event_id,
        "--event-type",
        event_type,
        "--id-prefix",
        prefix,
    ]
    if mirror:
        cmd.append("--mirror-to-mcp")
    cmd.extend(["--retries", str(max(0, retries))])
    cmd.extend(files)
    attempt = 0
    while True:
        try:
            subprocess.run(cmd, check=True)
            try:
                from scripts import context_store as cs
                cs.ingest(files, event_id, channel="fb", event_type=event_type)
                if mirror:
                    cs.ingest(files, event_id, channel="mcp", event_type=event_type)
            except Exception:
                pass
            return True
        except subprocess.CalledProcessError as err:
            attempt += 1
            if attempt > retries:
                _log_error(f"capture failed for {event_id}: {err}")
                return False
            _log(f"capture retry {attempt}/{retries} for {event_id}")
            time.sleep(0.5)


def main() -> int:
    parser = argparse.ArgumentParser(description="Allocate shared event ID and run commands/captures")
    parser.add_argument("--event-id", help="Use an explicit event ID, otherwise auto allocate")
    parser.add_argument(
        "--allow-reuse",
        action="store_true",
        help="Allow explicit --event-id to reuse an existing ID",
    )
    parser.add_argument("--force-lock", action="store_true", help="Force bypass soft lock check")
    parser.add_argument("--wait-lock", type=int, default=0, help="Wait seconds for lock release before proceeding")
    parser.add_argument(
        "--id-prefix",
        default=os.environ.get("EVENT_ID_PREFIX", "shared"),
        help="Prefix namespace for auto IDs (default: env EVENT_ID_PREFIX or shared)",
    )
    parser.add_argument(
        "--files",
        nargs="*",
        default=[],
        help="Files to snapshot via capture_file_bridge_event.py",
    )
    parser.add_argument(
        "--capture-timing",
        choices=["before", "after", "both"],
        default="after",
        help="Whether to capture files before/after command (default: after)",
    )
    parser.add_argument(
        "--mirror-to-mcp",
        action="store_true",
        help="Also record captures into state/mcp_events.jsonl",
    )
    parser.add_argument(
        "--event-type",
        default="file_snapshot",
        help="Event type label when capturing files",
    )
    parser.add_argument(
        "--capture-retries",
        type=int,
        default=1,
        help="Retry times for capture failures (default: 1)",
    )
    parser.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help="Command to run within the event scope (prefix with -- to stop option parsing)",
    )
    args = parser.parse_args()

    files = [str(Path(path).expanduser()) for path in args.files]
    command = [c for c in args.command if c]
    if command and command[0] == "--":
        command = command[1:]

    with event_scope(event_id=args.event_id, prefix=args.id_prefix) as event_id:
        if args.event_id and not args.allow_reuse:
            # check existing logs
            fb_log = REPO_ROOT / "state" / "file_bridge_events.jsonl"
            mcp_log = REPO_ROOT / "state" / "mcp_events.jsonl"
            def _has_eid(path: Path, eid: str) -> bool:
                if not path.exists():
                    return False
                try:
                    with path.open("r", encoding="utf-8") as fh:
                        for line in fh:
                            try:
                                obj = json.loads(line)
                                if obj.get("event_id") == eid:
                                    return True
                            except Exception:
                                continue
                except Exception:
                    return False
                return False
            if _has_eid(fb_log, event_id) or _has_eid(mcp_log, event_id):
                _log_error(f"event-id {event_id} already exists; use --allow-reuse to override")
                return 1
        _log(f"Using event ID: {event_id}")
        owner = os.environ.get("LOCK_OWNER", "cli")
        if not args.force_lock:
            try:
                from scripts import context_store as cs
                for f in files:
                    target = Path(f).resolve()
                    try:
                        target.relative_to(REPO_ROOT)
                    except Exception:
                        continue
                    info = cs.check_lock(str(target))
                    if info.get("locked"):
                        if args.wait_lock > 0:
                            start_ms = int(time.time() * 1000)
                            deadline = time.time() + args.wait_lock
                            while time.time() < deadline:
                                info = cs.check_lock(str(target))
                                if not info.get("locked"):
                                    break
                                time.sleep(0.5)
                            duration_ms = int(time.time() * 1000) - start_ms
                            try:
                                cs.write_audit(
                                    "lock_wait",
                                    "ok",
                                    reason="LOCKED" if info.get("locked") else "RELEASED",
                                    client_id=owner,
                                    session_id="local",
                                    event_id=event_id,
                                    resource_path=str(target),
                                    notes="wait_lock",
                                    duration_ms=duration_ms,
                                )
                            except Exception:
                                pass
                        info = cs.check_lock(str(target))
                        if info.get("locked"):
                            _log_error(f"LOCK_UNAVAILABLE for {target}")
                            return 1
            except Exception:
                pass
        env = os.environ.copy()
        env["CODEX_EVENT_ID"] = event_id
        env["MCP_EVENT_ID"] = event_id

        if args.capture_timing in {"before", "both"}:
            if not _capture(event_id, files, args.mirror_to_mcp, args.event_type, args.id_prefix, args.capture_retries):
                return 1

        return_code = 0
        if command:
            _log(f"Running command: {' '.join(command)}")
            result = subprocess.run(command, env=env)
            return_code = result.returncode
            if return_code != 0:
                _log_error(f"command exited with {return_code}")

        if args.capture_timing in {"after", "both"}:
            if not _capture(event_id, files, args.mirror_to_mcp, args.event_type, args.id_prefix, args.capture_retries):
                return 1 if return_code == 0 else return_code

    return return_code


if __name__ == "__main__":
    raise SystemExit(main())
