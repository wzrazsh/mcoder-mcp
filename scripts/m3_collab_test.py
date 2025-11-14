from pathlib import Path
import threading
import time
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.event_store import EventStore
from app.event_context import ensure_event_id


def main():
    store = EventStore()
    eid = ensure_event_id(prefix="M3")

    def codex_worker():
        store.record("task_started", {"task": "M3协作测试"}, event_id=eid, channel="codex")
        time.sleep(1.0)
        payload = {
            "ok": True,
            "summary": "完成事件驱动协作最小闭环",
            "diff": ["docs/trea-codex-collab.md", "app/event_store.py"],
            "tests": {"passed": 1, "failed": 0},
            "preview": "http://localhost:8000/"
        }
        store.record("task_completed", payload, event_id=eid, channel="codex")

    t = threading.Thread(target=codex_worker)
    t.start()

    res = store.wait_for_event(event_type="task_completed", event_id=eid, timeout=60, poll_interval=0.2)
    if not res:
        print("TIMEOUT", eid)
        return

    p = res.get("payload", {})
    ok = bool(p.get("ok")) and bool(p.get("summary")) and bool(p.get("tests")) and bool(p.get("preview"))
    print("APPROVED" if ok else "REJECTED", eid, p.get("summary"))


if __name__ == "__main__":
    main()
