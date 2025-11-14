from pathlib import Path
import sys
import subprocess
import urllib.request
from urllib.parse import urljoin
import argparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.event_store import EventStore


def _run_cmd(cmd: str) -> bool:
    try:
        r = subprocess.run(cmd, shell=True, cwd=str(ROOT))
        return r.returncode == 0
    except Exception:
        return False


def _http_ok(url: str) -> bool:
    try:
        if not (url.startswith("http://") or url.startswith("https://")):
            return False
        with urllib.request.urlopen(url, timeout=10) as resp:
            return 200 <= resp.getcode() < 300
    except Exception:
        return False


def _http_contains(url: str, substrings: list[str]) -> bool:
    try:
        if not (url.startswith("http://") or url.startswith("https://")):
            return False
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = resp.read().decode("utf-8", errors="ignore")
        for s in substrings:
            if s not in data:
                return False
        return True
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--event-id", default=None)
    ap.add_argument("--timeout", type=int, default=3600)
    args = ap.parse_args()

    store = EventStore()
    started = None
    history = store.history()
    if args.event_id:
        for e in reversed(history):
            if e.get("event_type") == "task_started" and e.get("event_id") == args.event_id:
                started = e
                break
    else:
        for e in reversed(history):
            if e.get("event_type") == "task_started" and e.get("channel") == "codex":
                started = e
                break
        if not started:
            for e in reversed(history):
                if e.get("event_type") == "task_started":
                    started = e
                    break
    if not started:
        started = store.wait_for_event(event_type="task_started", timeout=args.timeout, poll_interval=0.5)
        if not started:
            print("TIMEOUT waiting for task_started")
            return
    eid = started.get("event_id")
    print("LISTENING", eid)
    completed = None
    for e in reversed(store.history()):
        if e.get("event_type") == "task_completed" and e.get("event_id") == eid:
            completed = e
            break
    if not completed:
        completed = store.wait_for_event(event_type="task_completed", event_id=eid, timeout=args.timeout, poll_interval=0.5, start_sequence=started.get("sequence", 0) + 1)
        if not completed:
            print("TIMEOUT", eid)
            return
    p = completed.get("payload", {})
    has_tests = bool(p.get("tests")) or bool(p.get("test_cmd"))
    base_ok = bool(p.get("ok")) and bool(p.get("summary")) and bool(p.get("diff")) and has_tests and bool(p.get("preview") or p.get("preview_url"))

    strict_ok = True
    build_cmd = p.get("build_cmd")
    test_cmd = p.get("test_cmd")
    validate_cmd = p.get("validate_cmd")
    integrity_cmd = p.get("integrity_cmd")
    if build_cmd:
        strict_ok = strict_ok and _run_cmd(build_cmd)
    if test_cmd:
        strict_ok = strict_ok and _run_cmd(test_cmd)
    if validate_cmd:
        strict_ok = strict_ok and _run_cmd(validate_cmd)
    if integrity_cmd:
        strict_ok = strict_ok and _run_cmd(integrity_cmd)

    preview_url = p.get("preview_url") or p.get("preview")
    health_path = p.get("health_path")
    metrics_path = p.get("metrics_path")
    health_checks = p.get("health_checks") or []
    metrics_checks = p.get("metrics_checks") or []

    if preview_url and health_path:
        strict_ok = strict_ok and _http_ok(urljoin(preview_url, health_path))
    if preview_url and metrics_path and metrics_checks:
        strict_ok = strict_ok and _http_contains(urljoin(preview_url, metrics_path), metrics_checks)
    for hp in health_checks:
        if preview_url:
            strict_ok = strict_ok and _http_ok(urljoin(preview_url, hp))

    import json
    print(json.dumps({"base_ok": base_ok, "strict_ok": strict_ok}, ensure_ascii=False))
    ok = base_ok and strict_ok
    print("APPROVED" if ok else "REJECTED", eid, p.get("summary"))


if __name__ == "__main__":
    main()
