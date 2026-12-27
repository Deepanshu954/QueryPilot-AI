"""Waiting, but not for ever."""

from queue import Empty, SimpleQueue
from threading import Thread
from typing import Callable, Optional, TypeVar

T = TypeVar("T")


def within(seconds: float, work: Callable[[], T]) -> Optional[T]:
    """The result of the work, or None when it takes longer or fails.

    Python cannot stop a thread. The work goes on until it ends by itself, and nobody looks at it any more.
    """
    done: SimpleQueue[T] = SimpleQueue()
    Thread(target=lambda: done.put(work()), daemon=True).start()
    try:
        return done.get(timeout=seconds)
    except Empty:
        return None
