# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""In-process event bus for SSE fan-out. A subscriber that falls behind is resynced."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)

# A ``None`` item means the bus has closed and the subscriber should stop.
EventQueue = asyncio.Queue[str | None]


class EventBus:
    def __init__(self, max_queue_size: int = 32) -> None:
        # Each queue with the snapshot that replaces its backlog when it overflows.
        self._subscribers: dict[EventQueue, Callable[[], str]] = {}
        self._lock = asyncio.Lock()
        self._max_queue_size = max_queue_size
        self._closed = False
        self.dropped_events = 0

    async def subscribe_with_snapshot(
        self, event_type: str, snapshot: Callable[[], Any]
    ) -> tuple[EventQueue, str | None]:
        """Subscribe and encode ``snapshot()`` as one step under the publish lock.

        No event can land between the two, so a stream never replays an update
        that is older than its snapshot. The payload is ``None`` once the bus has
        closed. Call ``unsubscribe`` with the queue either way.
        """
        queue: EventQueue = asyncio.Queue(maxsize=self._max_queue_size)
        async with self._lock:
            if self._closed:
                return queue, None

            def resync() -> str:
                return _encode(event_type, snapshot())

            # Encode first: if the snapshot raises, no queue is left subscribed.
            payload = resync()
            self._subscribers[queue] = resync
            return queue, payload

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    async def unsubscribe(self, queue: EventQueue) -> None:
        async with self._lock:
            self._subscribers.pop(queue, None)

    def close(self) -> None:
        """End every subscriber stream so the server can stop. Safe to call twice."""
        self._closed = True
        for queue in self._subscribers:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(None)

    async def publish(self, event_type: str, data: Any) -> None:
        # Hold the lock across encode and enqueue so a subscriber cannot copy a
        # newer snapshot and then apply this older payload.
        async with self._lock:
            # After close, a drop-oldest could evict the stop marker.
            if self._closed:
                return
            payload = _encode(event_type, data)
            for queue, resync in self._subscribers.items():
                self._deliver(queue, payload, resync)

    def _deliver(self, queue: EventQueue, payload: str, resync: Callable[[], str]) -> None:
        """Enqueue without blocking the poller.

        Events are changes, and a browser cannot tell that one is missing: a
        dropped room change would stay wrong until something repeated it. So a
        full queue is emptied and gets the current state instead. Publishers store
        a change before they publish it, so that state includes ``payload``.
        """
        try:
            queue.put_nowait(payload)
            return
        except asyncio.QueueFull:
            pass
        self.dropped_events += _drain(queue) + 1
        queue.put_nowait(resync())
        logger.warning(
            "sse_resync_subscriber subscribers=%s dropped_total=%s",
            len(self._subscribers),
            self.dropped_events,
        )


def _encode(event_type: str, data: Any) -> str:
    # ``sent_at`` is this server's clock, so a browser with a wrong clock can
    # still place ``secs_at`` readings correctly.
    return json.dumps({"type": event_type, "data": data, "sent_at": time.time()}, default=str)


def _drain(queue: EventQueue) -> int:
    """Empty the queue and return how many items it held."""
    dropped = 0
    while not queue.empty():
        queue.get_nowait()
        dropped += 1
    return dropped
