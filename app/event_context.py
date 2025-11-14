"""Event ID allocator and context helpers for Codex↔Trea sync."""

from __future__ import annotations

import contextlib
from contextvars import ContextVar
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Optional


REPO_ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = REPO_ROOT / "state"
STATE_DIR.mkdir(parents=True, exist_ok=True)
DEFAULT_STATE_FILE = STATE_DIR / "event_id_sequence.json"


_current_event_id: ContextVar[Optional[str]] = ContextVar("current_event_id", default=None)


class EventIDAllocator:
    """Persistent event ID allocator with date-based prefixes."""

    def __init__(self, state_file: Path | None = None, clock: Callable[[], datetime] | None = None):
        self.state_file = state_file or DEFAULT_STATE_FILE
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self._state = self._load_state()

    def _load_state(self) -> Dict:
        if not self.state_file.exists():
            return {}
        try:
            return json.loads(self.state_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}

    def _save_state(self) -> None:
        self.state_file.write_text(json.dumps(self._state, ensure_ascii=False, indent=2), encoding="utf-8")

    def next_id(self, prefix: str = "shared") -> str:
        now = self.clock()
        date_str = now.strftime("%Y%m%d")
        slot = self._state.get(prefix, {"date": date_str, "counter": 0})
        if slot.get("date") != date_str:
            slot = {"date": date_str, "counter": 0}
        slot["counter"] = slot.get("counter", 0) + 1
        self._state[prefix] = slot
        self._save_state()
        return f"{prefix}-{date_str}-{slot['counter']:04d}"


default_allocator = EventIDAllocator()


def bind_event_id(event_id: str) -> contextlib.AbstractContextManager[str]:
    token = _current_event_id.set(event_id)

    @contextlib.contextmanager
    def _ctx():
        try:
            yield event_id
        finally:
            _current_event_id.reset(token)

    return _ctx()


@contextlib.contextmanager
def event_scope(event_id: str | None = None, prefix: str = "shared", allocator: EventIDAllocator | None = None):
    """Context manager that sets current event id, allocating if missing."""

    target_allocator = allocator or default_allocator
    eid = event_id or target_allocator.next_id(prefix=prefix)
    token = _current_event_id.set(eid)
    try:
        yield eid
    finally:
        _current_event_id.reset(token)


def get_current_event_id(default: Optional[str] = None) -> Optional[str]:
    return _current_event_id.get(default)


def ensure_event_id(event_id: Optional[str] = None, prefix: str = "shared", allocator: EventIDAllocator | None = None) -> str:
    if event_id:
        return event_id
    current = get_current_event_id()
    if current:
        return current
    alloc = allocator or default_allocator
    return alloc.next_id(prefix=prefix)
