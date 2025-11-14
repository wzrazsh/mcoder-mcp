from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional


ROOT = Path(__file__).resolve().parents[2]
STATE_DIR = ROOT / "state"


def _ensure_dir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)


def _write_text(path: Path, text: str) -> None:
    _ensure_dir(path.parent)
    path.write_text(text, encoding="utf-8", errors="ignore")


def run_cmd(cmd: str, logs_dir: Path, name: str) -> bool:
    log_path = logs_dir / f"{name}.log"
    try:
        p = subprocess.run(cmd, shell=True, cwd=str(ROOT), capture_output=True, text=True)
        out = (p.stdout or "") + ("\n" if p.stdout else "") + (p.stderr or "")
        _write_text(log_path, out)
        return p.returncode == 0
    except Exception as e:
        _write_text(log_path, str(e))
        return False


def http_ok(url: str) -> bool:
    try:
        if not (url.startswith("http://") or url.startswith("https://")):
            return False
        with urllib.request.urlopen(url, timeout=10) as resp:
            return 200 <= resp.getcode() < 300
    except Exception:
        return False


def http_contains(url: str, substrings: list[str]) -> bool:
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


def base_fields_ok(payload: Dict[str, Any]) -> bool:
    tests_ok = bool(payload.get("tests")) or bool(payload.get("test_cmd"))
    preview_ok = bool(payload.get("preview")) or bool(payload.get("preview_url"))
    return bool(payload.get("ok")) and bool(payload.get("summary")) and bool(payload.get("diff")) and tests_ok and preview_ok


def strict_validate(payload: Dict[str, Any], logs_dir: Path) -> bool:
    ok = True
    build_cmd = payload.get("build_cmd")
    test_cmd = payload.get("test_cmd")
    validate_cmd = payload.get("validate_cmd")
    integrity_cmd = payload.get("integrity_cmd")
    if build_cmd:
        ok = ok and run_cmd(build_cmd, logs_dir, "build")
    if test_cmd:
        ok = ok and run_cmd(test_cmd, logs_dir, "test")
    if validate_cmd:
        ok = ok and run_cmd(validate_cmd, logs_dir, "validate")
    if integrity_cmd:
        ok = ok and run_cmd(integrity_cmd, logs_dir, "integrity")
    preview_url = payload.get("preview_url") or payload.get("preview")
    health_path = payload.get("health_path")
    metrics_path = payload.get("metrics_path")
    health_checks = payload.get("health_checks") or []
    metrics_checks = payload.get("metrics_checks") or []
    if preview_url and health_path:
        ok = ok and http_ok(_join(preview_url, health_path))
    if preview_url and metrics_path and metrics_checks:
        ok = ok and http_contains(_join(preview_url, metrics_path), metrics_checks)
    for hp in health_checks:
        if preview_url:
            ok = ok and http_ok(_join(preview_url, hp))
    return ok


def _join(base: str, path: str) -> str:
    if base.endswith("/") and path.startswith("/"):
        return base[:-1] + path
    if (not base.endswith("/")) and (not path.startswith("/")):
        return base + "/" + path
    return base + path


def _latest_completed(eid: str) -> Optional[Dict[str, Any]]:
    db = STATE_DIR / "context_store.db"
    if not db.exists():
        return None
    try:
        conn = sqlite3.connect(str(db))
        cur = conn.execute(
            "SELECT timestamp,payload_json FROM events WHERE event_id=? AND event_type='task_completed' ORDER BY rowid DESC LIMIT 1",
            (eid,),
        )
        row = cur.fetchone()
        if not row:
            return None
        payload = json.loads(row[1]) if row[1] else {}
        conn.close()
        return {"event_id": eid, "event_type": "task_completed", "timestamp": row[0], "payload": payload}
    except Exception:
        return None


def await_completion(event_id: str, timeout: int = 3600, source: str = "db") -> Dict[str, Any]:
    logs_dir = STATE_DIR / "logs" / "approvals" / event_id
    _ensure_dir(logs_dir)
    start = time.time()
    while True:
        entry = _latest_completed(event_id)
        if entry:
            payload = entry.get("payload", {})
            base_ok = base_fields_ok(payload)
            strict_ok = strict_validate(payload, logs_dir)
            approved = base_ok and strict_ok
            return {
                "approved": approved,
                "base_ok": base_ok,
                "strict_ok": strict_ok,
                "summary": payload.get("summary"),
                "logs_dir": str(logs_dir),
            }
        if timeout is not None and (time.time() - start) > timeout:
            return {"approved": False, "errors": ["TIMEOUT"], "logs_dir": str(logs_dir)}
        time.sleep(0.5)


def get_task_status(event_id: str, source: str = "db") -> Dict[str, Any]:
    entry = _latest_completed(event_id)
    if not entry:
        return {"status": "waiting"}
    return {"status": "completed", "summary": entry.get("payload", {}).get("summary")}
