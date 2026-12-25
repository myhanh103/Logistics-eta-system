from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Any, Callable, Optional

logger = logging.getLogger("logistics.queue")


class BackgroundQueue:
    def __init__(self, delay_s: float = 0.0):
        self._q: "queue.Queue[tuple]" = queue.Queue()
        self._delay_s = delay_s
        self._stop = threading.Event()
        self._worker = threading.Thread(target=self._run, daemon=True, name="logistics-ext-queue-worker")
        self._worker.start()

    def enqueue(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        self._q.put((fn, args, kwargs))

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                fn, args, kwargs = self._q.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                if self._delay_s:
                    time.sleep(self._delay_s)
                fn(*args, **kwargs)
            except Exception:
                logger.exception("Lỗi khi xử lý job nền trong hàng đợi")
            finally:
                self._q.task_done()

    def wait_until_empty(self, timeout: Optional[float] = 5.0) -> bool:
        deadline = None if timeout is None else time.monotonic() + timeout
        while self._q.unfinished_tasks > 0:
            if deadline is not None and time.monotonic() >= deadline:
                return False
            time.sleep(0.01)
        return True

    def size(self) -> int:
        return self._q.qsize()
