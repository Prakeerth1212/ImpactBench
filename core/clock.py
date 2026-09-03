from __future__ import annotations
import heapq
import itertools
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, List, Optional, Tuple

@dataclass(order=True)
class _Event:
    time: datetime
    seq: int
    callback: Callable[[], None] = field(compare=False)
    label: str = field(compare=False, default="")

class SimulationClock:
    def __init__(self, start_time: datetime):
        self._now = start_time
        self._queue: List[_Event] = []
        self._seq_counter = itertools.count()

    @property
    def now(self) -> datetime:
        return self._now

    def schedule(self, when: datetime, callback: Callable[[], None], label: str = "") -> None:
        if when < self._now:
            raise ValueError(f"Cannot schedule event at {when}, which is before current clock time {self._now}")
        heapq.heappush(self._queue, _Event(time=when, seq=next(self._seq_counter), callback=callback, label=label))

    def has_pending_events(self) -> bool:
        return len(self._queue) > 0

    def peek_next_time(self) -> Optional[datetime]:
        return self._queue[0].time if self._queue else None

    def step(self) -> bool:
        if not self._queue:
            return False
        event = heapq.heappop(self._queue)
        self._now = event.time
        event.callback()
        return True

    def run_until(self, end_time: datetime) -> None:
        while self._queue and self._queue[0].time < end_time:
            self.step()
        self._now = max(self._now, end_time)