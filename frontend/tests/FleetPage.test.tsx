/**
 * Copyright (c) 2026 tbaur
 *
 * Licensed under the Apache License, Version 2.0
 * See LICENSE file for full license text
 *
 * The fleet page sorts A to Z until a sync group exists, then offers Sync, and
 * does not show the health log.
 */

import { act, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { PlayerStatus, SyncState } from '@/api/types';
import { FleetPage } from '@/components/FleetPage';
import { useFleetStore } from '@/store/fleetStore';
import { APP_VERSION } from '@/version';

vi.mock('@/components/GlobalVolumeControl', () => ({
  FleetBar: () => <div data-testid="fleet-bar" />,
}));

vi.mock('@/components/SyncPanel', () => ({
  SyncPanel: () => <div data-testid="sync-panel" />,
}));

vi.mock('@/components/PlayerCard', () => ({
  PlayerRow: ({ deviceId }: { deviceId: string }) => <div data-testid="player-row">{deviceId}</div>,
}));

function player(partial: Partial<PlayerStatus> & Pick<PlayerStatus, 'id' | 'name'>): PlayerStatus {
  return {
    ip: partial.ip ?? `10.0.0.${partial.id.length}`,
    model: 'NODE',
    brand: 'Bluesound',
    full_model: 'Bluesound NODE',
    device_class: 'streamer',
    mac: '',
    status: 'online',
    state: 'stop',
    service: '',
    service_id: '',
    volume: 20,
    muted: false,
    db: '',
    fw: '',
    master: '',
    group: '',
    group_volume: null,
    slaves: [],
    sync_role: 'standalone',
    battery: null,
    track: '',
    artist: '',
    album: '',
    quality: '',
    stream_format: '',
    image: '',
    secs: 0,
    totlen: 0,
    can_seek: false,
    input_type_index: '',
    consecutive_failures: 0,
    last_seen: 1,
    ...partial,
  };
}

const emptySync: SyncState = { groups: [], standalone_ids: ['a', 'b'] };

const groupedSync: SyncState = {
  groups: [
    {
      primary_id: 'a',
      primary_name: 'Alpha',
      primary_ip: '10.0.0.1',
      group: 'g1',
      slave_ids: ['b'],
      slave_names: ['Bravo'],
    },
  ],
  standalone_ids: [],
};

function renderFleet() {
  return render(
    <MemoryRouter>
      <FleetPage />
    </MemoryRouter>,
  );
}

describe('FleetPage sort', () => {
  beforeEach(() => {
    useFleetStore.setState({
      devices: [
        player({ id: 'b', name: 'Bravo', ip: '10.0.0.2' }),
        player({ id: 'a', name: 'Alpha', ip: '10.0.0.1' }),
      ],
      sync: emptySync,
      health: null,
      connection: 'live',
      refreshing: false,
      error: null,
      toast: null,
      discoveryMethod: 'mdns',
      refresh: vi.fn().mockResolvedValue(undefined),
      setToast: vi.fn(),
    });
  });

  it('names the server version in the footer when it differs from the page', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        headers: new Headers(),
        json: () => Promise.resolve({ version: '0.0.1-other', name: 'resonance' }),
      }),
    );
    renderFleet();
    expect(await screen.findByText('(server v0.0.1-other)')).toBeInTheDocument();
    expect(screen.getByText(`Resonance v${APP_VERSION}`)).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it('does not show the Health panel on the live fleet page', () => {
    useFleetStore.setState({
      health: {
        started_at: 1_000,
        observed_at: 1_200,
        window_seconds: 86_400,
        presence_window_seconds: 43_200,
        circuit_failure_threshold: 5,
        first_online: { a: 1_000 },
        drops: [
          {
            device_id: 'a',
            name: 'Alpha',
            started_at: 1_100,
            ended_at: 1_160,
            duration_seconds: 60,
            peak_failures: 2,
            slow_poll: false,
          },
        ],
      },
    });
    renderFleet();
    expect(screen.queryByRole('heading', { name: 'Health' })).not.toBeInTheDocument();
  });

  it('defaults to A–Z sort when no runtime groups exist', () => {
    renderFleet();
    expect(screen.getByRole('heading', { name: 'Resonance works with BluOS' })).toBeInTheDocument();
    expect(
      screen.getByText('Live fleet control for every player on the network.'),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('button', {
        name: 'Sort by player, currently A–Z. Click to switch.',
      }),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Resonance v/ })).toHaveAttribute(
      'href',
      'https://github.com/tbaur/resonance',
    );
  });

  it('switches to Sync sort when runtime groups become enabled', () => {
    renderFleet();
    expect(
      screen.getByRole('button', {
        name: 'Sort by player, currently A–Z. Click to switch.',
      }),
    ).toBeInTheDocument();

    act(() => {
      useFleetStore.setState({ sync: groupedSync });
    });

    expect(
      screen.getByRole('button', {
        name: 'Sort by player, currently Sync. Click to switch.',
      }),
    ).toBeInTheDocument();
  });

  it('starts on Sync sort when runtime groups are already present', () => {
    useFleetStore.setState({ sync: groupedSync });
    renderFleet();
    expect(
      screen.getByRole('button', {
        name: 'Sort by player, currently Sync. Click to switch.',
      }),
    ).toBeInTheDocument();
  });

  it('still allows toggling back to A–Z while groups remain', () => {
    useFleetStore.setState({ sync: groupedSync });
    renderFleet();

    fireEvent.click(
      screen.getByRole('button', {
        name: 'Sort by player, currently Sync. Click to switch.',
      }),
    );

    expect(
      screen.getByRole('button', {
        name: 'Sort by player, currently A–Z. Click to switch.',
      }),
    ).toBeInTheDocument();
  });

  it('says it is discovering players only while a rescan runs', () => {
    useFleetStore.setState({ devices: [], sync: null, refreshing: false });
    const { unmount } = renderFleet();
    expect(screen.getByText(/No players found/)).toBeInTheDocument();
    expect(screen.queryByText(/Discovering/)).not.toBeInTheDocument();
    unmount();

    useFleetStore.setState({ refreshing: true });
    renderFleet();
    expect(screen.getByText('Discovering players on the LAN…')).toBeInTheDocument();
    expect(screen.queryByText(/No players found/)).not.toBeInTheDocument();
  });
});
