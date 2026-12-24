"""Work that goes on while a page is loading, reloading or briefly offline.

A job writes down everything it reports. A page that lost its connection asks again with the same request
number and gets all reports from the start, so the AI is not paid twice. When nobody listens any more, the
job stops.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections import OrderedDict
from typing import AsyncIterator, Callable, Optional

from ..core.problems import Abandoned

log = logging.getLogger(__name__)

Notify = Callable[[dict], None]
Work = Callable[[Notify, Callable[[], bool]], None]


class Job:
    """One question on its way. Everybody who listens hears the whole story from the beginning."""

    SILENCE = 10.0  # seconds without news, after which a listener is told that the work goes on

    def __init__(self, work: Work, seconds_alone: float = 20.0):
        """After `seconds_alone` without a listener, the work is told to stop."""
        self._work, self._seconds_alone = work, seconds_alone
        self._lock = threading.Lock()
        self._listeners: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = set()
        self._started = self._alone_since = time.monotonic()
        self.events: list[dict] = []
        self.ended: Optional[float] = None
        self.failed = False
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> Job:
        self.thread.start()
        return self

    def _report(self, event: Optional[dict]) -> None:
        with self._lock:
            if event is None:
                self.ended = time.monotonic()
            else:
                event = {**event, "at": round(time.monotonic() - self._started, 2)}
                self.events.append(event)
            for loop, queue in self._listeners:
                try:
                    loop.call_soon_threadsafe(queue.put_nowait, event)
                except RuntimeError:  # the server is shutting down
                    pass

    def _nobody_waits(self) -> bool:
        with self._lock:
            return not self._listeners and time.monotonic() - self._alone_since > self._seconds_alone

    def _run(self) -> None:
        try:
            self._work(self._report, self._nobody_waits)
            self._report({"type": "done"})
        except Abandoned:
            self.failed = True
            log.info("Nobody waits for this answer any more.")
        except Exception:
            self.failed = True
            log.exception("A question failed")
            self._report({"type": "error", "message": "Something went wrong on the server. Please try again."})
        finally:
            self._report(None)

    async def listen(self) -> AsyncIterator[Optional[dict]]:
        """All events from the beginning, then the new ones. None means: still working."""
        queue: asyncio.Queue = asyncio.Queue()
        listener = (asyncio.get_running_loop(), queue)
        with self._lock:
            past, ended = list(self.events), self.ended is not None
            self._listeners.add(listener)
        try:
            for event in past:
                yield event
            while not ended:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=self.SILENCE)
                except TimeoutError:
                    yield None
                    continue
                if event is None:
                    return
                yield event
        finally:
            with self._lock:
                self._listeners.discard(listener)
                self._alone_since = time.monotonic()


class Jobs:
    """Finds a job again by its visitor and its request number."""

    def __init__(self, most: int = 100, seconds_kept: float = 300.0):
        self._most, self._seconds_kept = most, seconds_kept
        self._jobs: OrderedDict[tuple[str, str], Job] = OrderedDict()
        self._lock = threading.Lock()

    def find(self, visitor: str, request_id: Optional[str]) -> Optional[Job]:
        """A running or finished job of this visitor. One that failed may be tried again."""
        job = self._jobs.get((visitor, request_id or ""))
        return job if job and not job.failed else None

    def start(self, visitor: str, request_id: Optional[str], work: Work) -> Job:
        job = Job(work)
        if request_id:
            with self._lock:
                old = time.monotonic() - self._seconds_kept
                expired = [key for key, j in self._jobs.items() if j.ended and j.ended < old]
                too_many = list(self._jobs)[: max(0, len(self._jobs) + 1 - self._most)]
                for key in {*expired, *too_many}:
                    self._jobs.pop(key, None)
                self._jobs[(visitor, request_id)] = job
        return job.start()
