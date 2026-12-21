/**
 * Copyright (c) 2026 tbaur
 *
 * Licensed under the Apache License, Version 2.0
 * See LICENSE file for full license text
 *
 * Fills the fleet store from the page that this one replaced on a reload.
 */

import type { DevicesResponse, FleetHealthResponse, SyncState } from '@/api/types';
import { isDevicesResponse, isFleetHealth, isRecord, isSyncState } from '@/api/shapes';
import { currentSecs } from '@/lib/playbackClock';
import { handedOver, handOver, startHandoff } from '@/lib/reloadHandoff';
import { useFleetStore } from '@/store/fleetStore';

interface FleetPart {
  fleet: DevicesResponse;
  sync: SyncState | null;
  health: FleetHealthResponse | null;
  valenceUrl: string;
}

function isFleetPart(value: unknown): value is FleetPart {
  return (
    isRecord(value) &&
    isDevicesResponse(value.fleet) &&
    (value.sync === null || isSyncState(value.sync)) &&
    (value.health === null || isFleetHealth(value.health)) &&
    typeof value.valenceUrl === 'string'
  );
}

function readFleet(): FleetPart {
  const state = useFleetStore.getState();
  return {
    fleet: {
      devices: state.devices,
      discovered_at: state.discoveredAt,
      discovery_method: state.discoveryMethod,
    },
    sync: state.sync,
    health: state.health,
    valenceUrl: state.valenceUrl,
  };
}

/**
 * Call once, before the first render. True when the store now holds the fleet
 * as the previous page showed it, so the page can render at once.
 */
export function resumeFleet(): boolean {
  startHandoff();
  handOver('fleet', readFleet);
  const part = handedOver('fleet', isFleetPart);
  if (!part) return false;
  const now = Date.now();
  useFleetStore.setState({
    // Move each playhead on by the time that passed since it was read.
    devices: part.fleet.devices.map((device) => ({
      ...device,
      secs: currentSecs(device, now),
      secs_at: now / 1000,
    })),
    discoveredAt: part.fleet.discovered_at,
    discoveryMethod: part.fleet.discovery_method,
    sync: part.sync,
    health: part.health,
    valenceUrl: part.valenceUrl,
    // As it was. The stream says so again, or says otherwise, in a moment.
    connection: 'live',
  });
  return true;
}
