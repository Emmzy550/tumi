"""Live updates: a per-company fan-out to connected WebSocket clients.

`publish` is safe to call from request threads; delivery happens on the
event loop. A company only ever receives its own events.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any


class Hub:
    def __init__(self) -> None:
        self._subs: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self, company_id: str) -> asyncio.Queue:
        if self._loop is None:
            self._loop = asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._subs[company_id].add(q)
        return q

    def unsubscribe(self, company_id: str, q: asyncio.Queue) -> None:
        self._subs[company_id].discard(q)

    def subscriber_count(self, company_id: str) -> int:
        return len(self._subs.get(company_id, ()))

    def publish(self, company_id: str, event: dict[str, Any]) -> None:
        queues = list(self._subs.get(company_id, ()))
        if not queues or self._loop is None:
            return
        for q in queues:
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if running is self._loop:
                _put(q, event)
            else:
                self._loop.call_soon_threadsafe(_put, q, event)


def _put(q: asyncio.Queue, event: dict[str, Any]) -> None:
    try:
        q.put_nowait(event)
    except asyncio.QueueFull:  # a stalled client misses updates; it refetches on reconnect
        pass
