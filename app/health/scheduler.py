import os
import socket
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from app.core.config import get_settings
from app.core.database import get_session_factory
from app.core.time import utc_now
from app.health.service import cleanup_old_history, due_profile_ids, execute_profile_probe
from app.schemas.health_common import ProbeMode


class HealthScheduler:
    def __init__(self) -> None:
        settings = get_settings()
        self.concurrency = settings.health_monitor_concurrency
        self.poll_seconds = settings.health_monitor_poll_seconds
        self.owner = f"{socket.gethostname()}-{os.getpid()}"
        self.executor = ThreadPoolExecutor(
            max_workers=self.concurrency, thread_name_prefix="health"
        )
        self.slots = threading.BoundedSemaphore(self.concurrency * 5)
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._loop, name="health-scheduler", daemon=True)
        self.last_cleanup = 0.0

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        if self.thread.is_alive():
            self.thread.join(timeout=5)
        self.executor.shutdown(wait=False, cancel_futures=True)

    def _loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                self.run_due_once()
                if time.monotonic() - self.last_cleanup > 86400:
                    cleanup_old_history()
                    self.last_cleanup = time.monotonic()
            except Exception as exc:
                print(f"Health scheduler cycle failed: {type(exc).__name__}", flush=True)
            self.stop_event.wait(self.poll_seconds)

    def _finished(self, future: Future[Any]) -> None:
        self.slots.release()
        try:
            future.result()
        except Exception as exc:
            print(f"Health probe task failed: {type(exc).__name__}", flush=True)

    def run_due_once(self) -> int:
        factory = get_session_factory()
        with factory() as session:
            profile_ids = due_profile_ids(session, utc_now(), self.concurrency * 5)
        submitted = 0
        for profile_id in profile_ids:
            if not self.slots.acquire(blocking=False):
                break
            future = self.executor.submit(
                execute_profile_probe,
                profile_id,
                "scheduled",
                ProbeMode.MODEL,
                owner=self.owner,
                raise_if_busy=False,
            )
            future.add_done_callback(self._finished)
            submitted += 1
        return submitted
