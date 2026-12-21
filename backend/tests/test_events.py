# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""The event bus delivers, resyncs a subscriber that falls behind, and stops cleanly."""

from __future__ import annotations

import asyncio
import json

import pytest

from app.services.events import EventBus, EventQueue


async def _subscribe(bus: EventBus) -> EventQueue:
    queue, _initial = await bus.subscribe_with_snapshot("fleet", lambda: {})
    return queue


async def _is_closed(bus: EventBus) -> bool:
    queue, initial = await bus.subscribe_with_snapshot("fleet", lambda: {})
    await bus.unsubscribe(queue)
    return initial is None


@pytest.mark.asyncio
async def test_event_bus_publish_and_subscribe() -> None:
    bus = EventBus(max_queue_size=2)
    queue = await _subscribe(bus)
    await bus.publish("fleet", {"ok": True})
    payload = await asyncio.wait_for(queue.get(), timeout=1)
    assert '"fleet"' in payload
    await bus.unsubscribe(queue)


@pytest.mark.asyncio
async def test_a_full_queue_is_replaced_by_a_fresh_snapshot() -> None:
    """Dropping one event could lose a room change that no later event repeats."""
    bus = EventBus(max_queue_size=2)
    rooms = ["a", "b"]
    slow, _initial = await bus.subscribe_with_snapshot("fleet", lambda: {"rooms": list(rooms)})
    keeping_up = await _subscribe(bus)

    rooms.remove("b")
    await bus.publish("fleet", {"rooms": ["a"]})
    await keeping_up.get()
    await bus.publish("device", {"id": "a", "volume": 1})
    await keeping_up.get()
    await bus.publish("device", {"id": "a", "volume": 2})

    resync = json.loads(slow.get_nowait() or "")
    assert (resync["type"], resync["data"]) == ("fleet", {"rooms": ["a"]})
    assert slow.empty()
    assert bus.dropped_events == 3
    # Later events follow the snapshot as usual, and the other browser saw no resync.
    await bus.publish("device", {"id": "a", "volume": 3})
    assert json.loads(slow.get_nowait() or "")["data"]["volume"] == 3
    assert json.loads(keeping_up.get_nowait() or "")["data"]["volume"] == 2
    await bus.unsubscribe(slow)
    await bus.unsubscribe(keeping_up)


@pytest.mark.asyncio
async def test_subscribe_with_snapshot_sees_only_newer_events() -> None:
    bus = EventBus()
    await bus.publish("before", 1)
    queue, initial = await bus.subscribe_with_snapshot("fleet", lambda: {"n": 1})
    assert initial is not None and '"fleet"' in initial and '"n": 1' in initial
    assert queue.empty()
    await bus.publish("after", 2)
    assert '"after"' in (queue.get_nowait() or "")
    await bus.unsubscribe(queue)


@pytest.mark.asyncio
async def test_failed_snapshot_leaves_no_subscriber_behind() -> None:
    bus = EventBus()

    def broken() -> dict[str, int]:
        raise RuntimeError("snapshot failed")

    with pytest.raises(RuntimeError):
        await bus.subscribe_with_snapshot("fleet", broken)
    assert bus.subscriber_count == 0


@pytest.mark.asyncio
async def test_subscribe_with_snapshot_after_close_has_no_snapshot() -> None:
    bus = EventBus()
    bus.close()
    queue, initial = await bus.subscribe_with_snapshot("fleet", lambda: {})
    assert initial is None
    await bus.unsubscribe(queue)
    assert bus.subscriber_count == 0


@pytest.mark.asyncio
async def test_close_ends_every_subscriber_even_when_full() -> None:
    bus = EventBus(max_queue_size=1)
    idle = await _subscribe(bus)
    full = await _subscribe(bus)
    await bus.publish("a", 1)
    await idle.get()

    bus.close()

    assert await _is_closed(bus)
    assert await asyncio.wait_for(idle.get(), timeout=1) is None
    assert await asyncio.wait_for(full.get(), timeout=1) is None


@pytest.mark.asyncio
async def test_publish_after_close_cannot_evict_the_stop_marker() -> None:
    bus = EventBus(max_queue_size=1)
    queue = await _subscribe(bus)
    bus.close()
    await bus.publish("late", 1)
    assert queue.get_nowait() is None
    assert queue.empty()


@pytest.mark.asyncio
async def test_close_twice_is_safe() -> None:
    bus = EventBus()
    bus.close()
    bus.close()
    assert await _is_closed(bus)


def test_event_bus_subscriber_count() -> None:
    from app.services.events import EventBus

    bus = EventBus()
    assert bus.subscriber_count == 0


@pytest.mark.asyncio
async def test_event_bus_subscriber_count_live() -> None:
    from app.services.events import EventBus

    bus = EventBus()
    q = await _subscribe(bus)
    assert bus.subscriber_count == 1
    await bus.unsubscribe(q)
    assert bus.subscriber_count == 0


@pytest.mark.asyncio
async def test_every_event_carries_the_server_clock() -> None:
    import time

    bus = EventBus()
    queue, initial = await bus.subscribe_with_snapshot("fleet", lambda: {})
    await bus.publish("device", {"id": "p1"})
    before = time.time()
    for raw in (initial, queue.get_nowait()):
        assert raw is not None
        sent_at = json.loads(raw)["sent_at"]
        assert abs(sent_at - before) < 5
    await bus.unsubscribe(queue)
