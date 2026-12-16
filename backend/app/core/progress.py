"""Thread-safe in-memory progress tracker for long-running DAASTER operations."""

import threading
import time
from typing import Any

_LOCK = threading.Lock()
_TASKS: dict[str, dict[str, Any]] = {}


def set_progress(
    task_id: str | None,
    step: str,
    percent: int,
    detail: str = "",
    status: str = "running",
) -> None:
    if not task_id:
        return
    with _LOCK:
        _TASKS[task_id] = {
            "task_id": task_id,
            "step": step,
            "percent": max(0, min(100, int(percent))),
            "detail": detail,
            "status": status,
            "updated_at": time.time(),
        }


def get_progress(task_id: str) -> dict[str, Any]:
    with _LOCK:
        return _TASKS.get(
            task_id,
            {
                "task_id": task_id,
                "step": "Starting...",
                "percent": 5,
                "detail": "Initializing task",
                "status": "running",
            },
        )
