"""Work that goes on while a page is loading, reloading or briefly offline.

A job writes down everything it reports. A page that lost its connection asks again with the same request
number and gets all reports from the start, so the AI is not paid twice. When nobody listens any more, the
job stops.
"""

import asyncio
import logging
import threading
import time
from collections import OrderedDict
from typing import AsyncIterator, Callable, Optional

from .agent_graph import Abandoned

log = logging.getLogger(__name__)

SECONDS_ALONE = 20.0  # how long a job goes on when nobody listens
SECONDS_KEPT = 300.0  # how long a finished answer can be fetched again
MOST_KEPT = 100

Work = Callable[[Callable[[dict], None], Callable[[], bool]], dict]


class Job:
    def __init__(self, work: Work):
        self._work = work
        self._lock = threading.Lock()
        self._listeners: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = set()
        self._alone_since = time.monotonic()
        self.events: list[dict] = []
        self.ended: Optional[float] = None
        self.failed = False
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> "Job":
        self.thread.start()
        return self

    def _report(self, event: Optional[dict]) -> None:
        with self._lock:
            if event is None:
                self.ended = time.monotonic()
            else:
                self.events.append(event)
            for loop, queue in self._listeners:
                try:
                    loop.call_soon_threadsafe(queue.put_nowait, event)
                except RuntimeError:  # the server is shutting down
                    pass

    def _nobody_waits(self) -> bool:
        with self._lock:
            return not self._listeners and time.monotonic() - self._alone_since > SECONDS_ALONE

    def _run(self) -> None:
        try:
            self._report({"type": "complete", "data": self._work(self._report, self._nobody_waits)})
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
                    event = await asyncio.wait_for(queue.get(), timeout=10)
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
    def __init__(self) -> None:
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
                old = time.monotonic() - SECONDS_KEPT
                for key in [k for k, j in self._jobs.items() if j.ended and j.ended < old] + list(self._jobs)[: max(0, len(self._jobs) - MOST_KEPT)]:
                    self._jobs.pop(key, None)
                self._jobs[(visitor, request_id)] = job
        return job.start()

    def clear(self) -> None:
        self._jobs.clear()
