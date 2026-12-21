# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""Background status poller with per-device etag long-poll."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Coroutine, Sequence
from functools import partial
from typing import Any
from urllib.parse import urlsplit

from app.bluos.client import BluOSClient
from app.bluos.status import PlayerSnapshot
from app.config import Settings
from app.discovery.service import DiscoveryService
from app.models import PlayerStatus, SyncRole
from app.services.events import EventBus
from app.services.health import HealthLog
from app.services.sync import build_sync_state
from app.validators import sanitize_ip

logger = logging.getLogger(__name__)

# A follower's /Status reports its lead's syncStat, so the follower's own
# /SyncStatus can change (it joins a group) without that value moving. A read
# taken just before the join settles would then be reused indefinitely.
SYNC_RECHECK_SECONDS = 60.0
# A player reports a new syncStat before its /SyncStatus shows the new group.
# When syncStat changes, read the player once more after this pause.
SYNC_SETTLE_SECONDS = 3.0
# The reconcile loop ticks about once a second. A pass that includes a full
# rediscovery also waits for the browse window and the enrich reads, and each
# enrich read may retry (_ENRICH_READ_ATTEMPTS tries, with backoff between them).
_WEDGE_BASE_SECONDS = 15.0
_ENRICH_READ_ATTEMPTS = 3
_ENRICH_BACKOFF_SECONDS = 5.0
# Playback fields a grouped follower shows from its lead. Volume and mute stay
# on the follower; those come from its own /SyncStatus hold.
_LEAD_PLAYBACK_FIELDS = (
    "state",
    "service",
    "service_id",
    "track",
    "artist",
    "album",
    "quality",
    "stream_format",
    "mqa_original_rate",
    "secs",
    "secs_at",
    "totlen",
    "can_seek",
    "live",
    "can_skip",
    "can_back",
    "skip_action",
    "back_action",
    "shuffle",
    "repeat",
    "input_type_index",
)


class PlayerMiss(Exception):
    """A status read did not return a live player. ``kind`` is safe to log."""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


def _image_for_player(image: str, player: PlayerStatus) -> str:
    """Point player-local art at ``player``. Cover-host URLs stay as they are."""
    raw = image.strip()
    if not raw:
        return ""
    if raw.startswith("/"):
        return f"http://{player.ip}:{player.port}{raw}"
    parts = urlsplit(raw)
    host = parts.hostname or ""
    if parts.scheme not in {"http", "https"} or sanitize_ip(host) is None:
        return raw
    path = parts.path or "/"
    query = f"?{parts.query}" if parts.query else ""
    return f"http://{player.ip}:{player.port}{path}{query}"


def _lead_playback(source: PlayerStatus, target: PlayerStatus) -> dict[str, object]:
    patch: dict[str, object] = {name: getattr(source, name) for name in _LEAD_PLAYBACK_FIELDS}
    patch["image"] = _image_for_player(source.image, target)
    return patch


class StatusPoller:
    def __init__(
        self,
        settings: Settings,
        discovery: DiscoveryService,
        client: BluOSClient,
        events: EventBus,
    ) -> None:
        self.settings = settings
        self.discovery = discovery
        self.client = client
        self.events = events
        self.health = HealthLog(circuit_threshold=settings.circuit_failure_threshold)
        self._task: asyncio.Task[None] | None = None
        self._watchers: dict[str, asyncio.Task[None]] = {}
        self._in_flight: dict[str, asyncio.Task[PlayerSnapshot]] = {}
        self._refreshes: dict[str, asyncio.Task[PlayerStatus | None]] = {}
        self._confirms: dict[str, asyncio.Task[PlayerStatus | None]] = {}
        self._confirm_due: dict[str, float] = {}
        self._control_holdoff_until: dict[str, float] = {}
        self._stop = asyncio.Event()
        self._failures: dict[str, int] = {}
        self._next_due: dict[str, float] = {}
        self._status_etags: dict[str, str] = {}
        self._sync_etags: dict[str, str] = {}
        self._sync_stats: dict[str, str] = {}
        self._sync_read_at: dict[str, float] = {}
        self._last_status_at: dict[str, float] = {}
        self.running = False
        # Any player's read, for /readyz. It says nothing about the reconcile loop.
        self.last_poll_at: float | None = None
        # Monotonic time of the last completed reconcile pass, or of the start.
        self.last_pass_at: float | None = None
        # Full text stays process-local (logs only); `last_error_kind` is the
        # exception class name, safe to expose on the unauthenticated /readyz.
        self.last_error: str | None = None
        self.last_error_kind: str | None = None
        self.last_control_failure_kind: str | None = None

    def wedge_seconds(self) -> float:
        """How long the reconcile loop may go without a full pass before it counts as stuck.

        A healthy pass can wait for a Rescan that is already running and then do
        its own rediscovery, so the limit covers two of them: each is the browse
        window plus the slowest enrich read.
        """
        enrich = _ENRICH_READ_ATTEMPTS * self.settings.device_http_timeout + _ENRICH_BACKOFF_SECONDS
        return _WEDGE_BASE_SECONDS + 2 * (self.settings.discovery_timeout + enrich)

    def is_wedged(self) -> bool:
        """True when the reconcile task has died or stopped completing passes.

        Players keep answering while the loop is stuck, because each has its own
        watcher. Only the loop itself can show that it is alive.
        """
        task = self._task
        if task is not None and task.done() and not self._stop.is_set():
            return True
        if self.last_pass_at is None:
            return False
        return time.monotonic() - self.last_pass_at > self.wedge_seconds()

    def presence_counts(self) -> tuple[int, int]:
        devices = self.discovery.snapshot.devices
        stale = sum(1 for device in devices if device.stale)
        slow = sum(
            1
            for device in devices
            if self._failures.get(device.id, 0) >= self.settings.circuit_failure_threshold
        )
        return stale, slow

    def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._stop.clear()
        self.last_pass_at = time.monotonic()
        self._task = asyncio.create_task(self._run(), name="status-poller")
        self.running = True

    async def stop(self) -> None:
        self._stop.set()
        await self._cancel_watchers()
        await self._cancel_refreshes()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        self.running = False

    async def _publish_update(
        self,
        device_id: str,
        stored: PlayerStatus,
        *,
        fleet_before: tuple[object, ...] | None = None,
    ) -> None:
        """Publish one player, or the fleet when membership or health changed."""
        before = self._fleet_signature() if fleet_before is None else fleet_before
        if self._fleet_signature() == before:
            await self.events.publish("device", stored.model_dump())
        else:
            await self.events.publish("fleet", self.fleet_payload())

    def fleet_payload(self) -> dict[str, Any]:
        snapshot = self.discovery.snapshot
        return {
            "devices": [d.model_dump() for d in snapshot.devices],
            "discovered_at": snapshot.discovered_at,
            "sync": build_sync_state(snapshot.devices).model_dump(),
            "health": self.health.snapshot().model_dump(),
        }

    async def refresh_one(self, device_id: str, *, record_miss: bool = True) -> PlayerStatus | None:
        """Read one player now and store the result.

        A failed read normally counts as a miss: the room goes stale, its failure
        count rises, and the health log opens a drop. With ``record_miss=False`` a
        failed read changes nothing, for second looks such as the sync confirm;
        the player's own status cycle still notices a real outage.
        """
        endpoint = self.discovery.resolve_endpoint(device_id)
        if not endpoint:
            return None
        existing = self.discovery.get_device(device_id)
        if existing is not None and existing.status == "online":
            self.health.note_seen_online(existing.id, time.time())
        revision = self.discovery.state_revision(device_id)
        snap = await self.client.load_player(endpoint, device_id=device_id)
        # Discovery moved this id while the read was in flight. Keep the new address.
        moved = self.discovery.resolve_endpoint(device_id)
        if moved is not None and not self.discovery.same_endpoint(moved, endpoint):
            return self.discovery.get_device(device_id)
        if snap.player.status != "online":
            if not record_miss:
                return existing
            # A missed /Status is an empty shell. Do not replace the room with it.
            self._forget_tags(device_id)
            if existing is None:
                return None
            # Before the miss is recorded: opening a drop changes the health log.
            fleet_before = self._fleet_signature()
            player = self._mark_unreachable(existing, _miss(snap))
            wrote = await self.discovery.update_device(player, expect_revision=revision)
            if not wrote:
                return self.discovery.get_device(device_id)
            stored = self.discovery.get_device(device_id) or player
            await self._publish_update(device_id, stored, fleet_before=fleet_before)
            return stored
        player = snap.player
        if player.stale:
            player = player.model_copy(update={"stale": False})
        if device_id not in self.discovery.snapshot.endpoints_by_id:
            # Not in the fleet (a grace-period read, or a rescan removed it).
            # Answer the caller, but keep it out of the tags, the health log,
            # and the published fleet, which hold only fleet members.
            return player
        self._remember_tags(device_id, snap)
        # Before the result is recorded: closing a drop changes the health log.
        fleet_before = self._fleet_signature()
        self._record_result(player)
        if not await self.discovery.update_device(player):
            # A rescan removed it while this read was in flight.
            return player
        stored = self.discovery.get_device(device_id) or player
        await self._publish_update(device_id, stored, fleet_before=fleet_before)
        return stored

    def schedule_refresh(self, device_id: str) -> None:
        """Refresh one player in the background, at most one refresh per player at a time."""
        self._start_once(self._refreshes, device_id, self.refresh_one(device_id), "refresh")

    def _confirm_sync_later(self, device_id: str) -> None:
        """Read a player again once its latest sync change has settled.

        Each change pushes the read back, so it follows the last change rather
        than the first. One task per player does the waiting and the read.
        """
        self._confirm_due[device_id] = time.monotonic() + SYNC_SETTLE_SECONDS
        self._start_once(
            self._confirms, device_id, self._confirm_when_settled(device_id), "sync-confirm"
        )

    async def _confirm_when_settled(self, device_id: str) -> PlayerStatus | None:
        result: PlayerStatus | None = None
        # A change seen by the read itself sets a new due time, so loop until none is left.
        while (due := self._confirm_due.get(device_id)) is not None:
            remaining = due - time.monotonic()
            if remaining > 0:
                await self._sleep(remaining)
                if self._stop.is_set():
                    return result
                continue
            del self._confirm_due[device_id]
            # Same as a control: free the held long-poll before reading the player.
            await self.interrupt([device_id])
            result = await self.refresh_one(device_id, record_miss=False)
        return result

    def _start_once(
        self,
        tasks: dict[str, asyncio.Task[PlayerStatus | None]],
        device_id: str,
        work: Coroutine[Any, Any, PlayerStatus | None],
        kind: str,
    ) -> None:
        existing = tasks.get(device_id)
        if existing is not None and not existing.done():
            work.close()
            return
        task = asyncio.create_task(work, name=f"{kind}-{device_id}")
        tasks[device_id] = task
        task.add_done_callback(partial(self._task_done, tasks, device_id))

    @staticmethod
    def _task_done(
        tasks: dict[str, asyncio.Task[PlayerStatus | None]],
        device_id: str,
        task: asyncio.Task[PlayerStatus | None],
    ) -> None:
        if tasks.get(device_id) is task:
            tasks.pop(device_id, None)
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logger.warning("refresh_one_failed", extra={"device_id": device_id}, exc_info=exc)

    async def interrupt(self, device_ids: Sequence[str]) -> None:
        """Drop held Status long-polls so a control request can use the player.

        Cancelling the in-flight read closes that socket. The player can then
        accept ``/Volume`` or ``/Skip`` instead of queueing behind a 100s hold.
        Interrupt is not a poll failure — the room stays online.
        """
        now = time.monotonic()
        hold_until = now + self.settings.long_poll_gap_seconds
        tasks: list[asyncio.Task[PlayerSnapshot]] = []
        for device_id in device_ids:
            # Stamp the Status gap from *this* cancel. The previous cycle
            # set _last_status_at at hold start, so the watcher would otherwise
            # open a new 100s poll before /Volume runs.
            self._last_status_at[device_id] = now
            self._control_holdoff_until[device_id] = hold_until
            task = self._in_flight.get(device_id)
            if task is not None and not task.done():
                tasks.append(task)
        for task in tasks:
            task.cancel()
        wait = self.settings.control_interrupt_wait_seconds
        if not tasks or wait <= 0:
            return
        try:
            await asyncio.wait_for(
                asyncio.gather(*tasks, return_exceptions=True),
                timeout=wait,
            )
        except TimeoutError:
            logger.debug("control_interrupt_wait_timeout count=%s", len(tasks))

    async def _run(self) -> None:
        while not self._stop.is_set():
            try:
                await self._reconcile()
                self.last_poll_at = time.time()
                self.last_pass_at = time.monotonic()
                self.last_error = None
                self.last_error_kind = None
            except Exception as exc:  # noqa: BLE001
                self.last_error = str(exc)
                self.last_error_kind = type(exc).__name__
                logger.exception("poller_cycle_failed")
            wait = max(0.5, self.settings.long_poll_gap_seconds)
            await self._sleep(wait)

    async def _reconcile(self) -> None:
        await self._maybe_rediscover()
        live_ids = {device.id for device in self.discovery.snapshot.devices}
        for device_id, task in list(self._watchers.items()):
            if device_id not in live_ids or task.done():
                task.cancel()
                self._watchers.pop(device_id, None)
                if device_id not in live_ids:
                    self._forget_device(device_id)
        for device in self.discovery.snapshot.devices:
            existing = self._watchers.get(device.id)
            if existing is None or existing.done():
                self._watchers[device.id] = asyncio.create_task(
                    self._watch_device(device.id),
                    name=f"watch-{device.id}",
                )

    async def _maybe_rediscover(self) -> None:
        """Browse the LAN on the poller clock, never on a mute or volume key."""
        if self.discovery.cache_fresh():
            return
        now = time.monotonic()
        if any(until > now for until in self._control_holdoff_until.values()):
            return
        await self.discovery.refresh()
        await self.events.publish("fleet", self.fleet_payload())

    async def _watch_device(self, device_id: str) -> None:
        while not self._stop.is_set():
            device = self.discovery.get_device(device_id)
            if device is None:
                return
            try:
                await self._cycle_device(device)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("device_watch_failed id=%s", device_id)
                await self._sleep(self.settings.poll_interval)

    async def _cycle_device(self, device: PlayerStatus) -> None:
        await self._wait_until_due(device.id)
        if self._stop.is_set():
            return
        await self._wait_gap(device.id)
        if self._stop.is_set():
            return
        current = self.discovery.get_device(device.id)
        if current is None:
            return
        device = current
        if device.status == "online":
            self.health.note_seen_online(device.id, time.time())
        self._last_status_at[device.id] = time.monotonic()
        revision = self.discovery.state_revision(device.id)
        fleet_before = self._fleet_signature()
        failed = False
        try:
            snap = await self._fetch_snapshot(device)
        except asyncio.CancelledError:
            # interrupt() cancels only the inner read, and the cycle just ends.
            # A cancel aimed at this watcher (stop, reconcile) must keep going.
            this_task = asyncio.current_task()
            if self._stop.is_set() or (this_task is not None and this_task.cancelling()):
                raise
            return
        except Exception as exc:
            player = self._mark_unreachable(device, exc)
            failed = True
        else:
            if snap.player.status == "online":
                self._remember_tags(device.id, snap)
                player = snap.player
                if player.stale:
                    player = player.model_copy(update={"stale": False})
                player = self._with_lead_playback(player)
                self._record_result(player)
            else:
                player = self._mark_unreachable(device, _miss(snap))
                failed = True
        # The read used the address we started with. If discovery moved the id,
        # writing this reply would point commands back at the old host.
        moved = self.discovery.resolve_endpoint(device.id)
        if moved is not None and not self.discovery.same_endpoint(moved, device.endpoint):
            return
        # Drop the etag on a miss so the next read is a short Status, not another
        # 100s hold. A dead player then fails in the connect timeout.
        if player.stale or player.status == "offline":
            self._forget_tags(device.id)
        wrote = await self.discovery.update_device(
            player,
            expect_revision=revision if failed else None,
        )
        if not wrote:
            return
        stored = self.discovery.get_device(device.id) or player
        self.last_poll_at = time.time()
        if stored.status == "online" and not failed:
            await self._copy_playback_to_followers(stored)
        await self._publish_update(device.id, stored, fleet_before=fleet_before)

    def _fleet_signature(self) -> tuple[object, ...]:
        """Fields that change the fleet-level payload (sync graph + health)."""
        return (
            self.health.revision,
            tuple(
                (d.id, d.name, d.endpoint, d.sync_role, tuple(d.slaves), d.master, d.status)
                for d in self.discovery.snapshot.devices
            ),
        )

    async def _fetch_snapshot(self, device: PlayerStatus) -> PlayerSnapshot:
        task = asyncio.create_task(
            self._load_player(device),
            name=f"status-{device.id}",
        )
        self._in_flight[device.id] = task
        try:
            return await task
        except asyncio.CancelledError:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            raise
        finally:
            if self._in_flight.get(device.id) is task:
                self._in_flight.pop(device.id, None)

    async def _load_player(self, device: PlayerStatus) -> PlayerSnapshot:
        etag = self._status_etags.get(device.id)
        wait = self.settings.status_long_poll_seconds if etag else None
        sync_stat = self._sync_stats.get(device.id)
        read_at = self._sync_read_at.get(device.id, 0.0)
        if time.monotonic() - read_at >= SYNC_RECHECK_SECONDS:
            sync_stat = None  # no matching tag, so /SyncStatus is read again
        return await self.client.load_player(
            device.endpoint,
            device_id=device.id,
            status_etag=etag,
            sync_stat=sync_stat,
            previous=device if etag else None,
            long_poll_seconds=wait,
            sync_etag=self._sync_etags.get(device.id) if etag else None,
            read_retries=1,
        )

    def _with_lead_playback(self, player: PlayerStatus) -> PlayerStatus:
        """A grouped follower does not hold /Status. Its track comes from the lead."""
        if player.sync_role != SyncRole.SYNCED or not player.master:
            return player
        lead = self._player_at(player.master)
        if lead is None or lead.status != "online":
            return player
        return player.model_copy(update=_lead_playback(lead, player))

    def _player_at(self, endpoint: str) -> PlayerStatus | None:
        for device in self.discovery.snapshot.devices:
            if device.endpoint == endpoint:
                return device
        return None

    async def _copy_playback_to_followers(self, lead: PlayerStatus) -> None:
        if lead.sync_role != SyncRole.PRIMARY:
            return
        for device in list(self.discovery.snapshot.devices):
            if device.sync_role != SyncRole.SYNCED or device.master != lead.endpoint:
                continue
            if device.status != "online":
                continue
            patch = _lead_playback(lead, device)
            if all(getattr(device, name) == value for name, value in patch.items()):
                continue
            merged = device.model_copy(update=patch)
            if not await self.discovery.update_device(merged):
                continue
            stored = self.discovery.get_device(device.id) or merged
            await self.events.publish("device", stored.model_dump())

    def _mark_unreachable(self, device: PlayerStatus, exc: BaseException) -> PlayerStatus:
        """Keep the last good snapshot until the circuit threshold, then go offline.

        The health log still opens a drop on the first miss. The room row stays
        up, marked stale, so one blip does not look like the player left.
        """
        kind = exc.kind if isinstance(exc, PlayerMiss) else type(exc).__name__
        logger.debug("poll_device_error id=%s kind=%s", device.id, kind)
        # A status that landed while this read was failing is newer than `device`.
        device = self.discovery.get_device(device.id) or device
        prev_failures = self._failures.get(device.id, 0)
        failures = prev_failures + 1
        self._failures[device.id] = failures
        offline = failures >= self.settings.circuit_failure_threshold
        delay = self.settings.circuit_slow_poll_seconds if offline else self.settings.poll_interval
        self._next_due[device.id] = time.monotonic() + delay
        player = device.model_copy(
            update={
                "status": "offline" if offline else "online",
                "stale": not offline,
                "consecutive_failures": failures,
            }
        )
        if failures == 1:
            logger.info(
                "player_stale",
                extra={
                    "device_id": device.id,
                    "device_ip": device.endpoint,
                    "failure_kind": kind,
                },
            )
        if offline:
            logger.info(
                "player_offline",
                extra={
                    "device_id": device.id,
                    "device_ip": device.endpoint,
                    "failure_kind": kind,
                },
            )
        self.health.observe(
            player.model_copy(update={"status": "offline"}),
            previous_failures=prev_failures,
            now=time.time(),
        )
        return player

    def _record_result(self, player: PlayerStatus) -> None:
        now = time.monotonic()
        prev_failures = self._failures.get(player.id, 0)
        if player.status == "online":
            self._failures[player.id] = 0
            player.consecutive_failures = 0
            self._next_due[player.id] = now
        else:
            failures = prev_failures + 1
            self._failures[player.id] = failures
            player.consecutive_failures = failures
            delay = (
                self.settings.circuit_slow_poll_seconds
                if failures >= self.settings.circuit_failure_threshold
                else self.settings.poll_interval
            )
            self._next_due[player.id] = now + delay
        self.health.observe(player, previous_failures=prev_failures, now=time.time())

    def _remember_tags(self, device_id: str, snap: PlayerSnapshot) -> None:
        if snap.player.status != "online":
            self._forget_tags(device_id)
            return
        if snap.status_etag:
            self._status_etags[device_id] = snap.status_etag
        if snap.sync_etag:
            self._sync_etags[device_id] = snap.sync_etag
        previous_sync = self._sync_stats.get(device_id)
        if snap.sync_stat:
            self._sync_stats[device_id] = snap.sync_stat
        if snap.sync_read:
            self._sync_read_at[device_id] = time.monotonic()
        if previous_sync and snap.sync_stat and snap.sync_stat != previous_sync:
            self._confirm_sync_later(device_id)

    def _forget_tags(self, device_id: str) -> None:
        self._status_etags.pop(device_id, None)
        self._sync_etags.pop(device_id, None)
        self._sync_stats.pop(device_id, None)
        self._sync_read_at.pop(device_id, None)

    def _forget_device(self, device_id: str) -> None:
        inflight = self._in_flight.pop(device_id, None)
        if inflight is not None and not inflight.done():
            inflight.cancel()
        self._forget_tags(device_id)
        self._confirm_due.pop(device_id, None)
        self._last_status_at.pop(device_id, None)
        self._control_holdoff_until.pop(device_id, None)
        self._failures.pop(device_id, None)
        self._next_due.pop(device_id, None)
        # Keep the drop history: it ages out of the 24 h window on its own, and
        # a room that comes back should still show the drop that removed it.
        self.health.forget_presence(device_id)

    async def _cancel_watchers(self) -> None:
        tasks = list(self._watchers.values())
        self._watchers.clear()
        await _cancel_all(tasks)

    async def _cancel_refreshes(self) -> None:
        tasks = [*self._refreshes.values(), *self._confirms.values()]
        self._refreshes.clear()
        self._confirms.clear()
        self._confirm_due.clear()
        await _cancel_all(tasks)

    async def _wait_until_due(self, device_id: str) -> None:
        due = self._next_due.get(device_id, 0.0)
        await self._sleep(due - time.monotonic())

    async def _wait_gap(self, device_id: str) -> None:
        now = time.monotonic()
        last = self._last_status_at.get(device_id)
        gap_until = last + self.settings.long_poll_gap_seconds if last is not None else 0.0
        hold_until = self._control_holdoff_until.get(device_id, 0.0)
        await self._sleep(max(gap_until, hold_until) - now)

    async def _sleep(self, seconds: float) -> None:
        if seconds <= 0 or self._stop.is_set():
            return
        try:
            await asyncio.wait_for(self._stop.wait(), timeout=seconds)
        except TimeoutError:
            return


def _miss(snap: PlayerSnapshot) -> PlayerMiss:
    return PlayerMiss(snap.failure_kind or snap.player.status or "unreachable")


async def _cancel_all(tasks: Sequence[asyncio.Task[Any]]) -> None:
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
