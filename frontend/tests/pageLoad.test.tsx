/**
 * Copyright (c) 2026 tbaur
 *
 * Licensed under the Apache License, Version 2.0
 * See LICENSE file for full license text
 *
 * A reload goes from blank straight to the finished page. No placeholder, and
 * nothing that fills in a moment later.
 */

import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '@/App';
import { useFleetStore } from '@/store/fleetStore';
import { APP_VERSION } from '@/version';

function player(id: string, name: string, ip: string) {
  return {
    id,
    ip,
    port: 11000,
    name,
    status: 'online',
    brand: 'Bluesound',
    model: 'NODE',
    volume: 20,
    muted: false,
    state: 'stop',
    track: '',
    artist: '',
    album: '',
    image: '',
    master: '',
    group: '',
    slaves: [],
    sync_role: 'standalone',
    consecutive_failures: 0,
    input_type_index: '',
    quality: '',
    stream_format: '',
    service: '',
    service_id: '',
    secs: 0,
    totlen: 0,
  };
}

const devices = [
  player('player-1', 'Zone One', '192.0.2.10'),
  player('player-2', 'Zone Two', '192.0.2.11'),
];
const sync = {
  groups: [
    {
      primary_id: 'player-1',
      primary_name: 'Zone One',
      primary_ip: '192.0.2.10',
      group: '',
      slave_ids: ['player-2'],
      slave_names: ['Zone Two'],
    },
  ],
  standalone_ids: [],
};
const health = {
  started_at: 1,
  observed_at: 2,
  window_seconds: 86_400,
  presence_window_seconds: 43_200,
  circuit_failure_threshold: 5,
  first_online: { 'player-1': 1, 'player-2': 1 },
  drops: [],
};

const answers: Record<string, unknown> = {
  '/api/v1/devices': { devices, discovered_at: 9, discovery_method: 'mdns+lsdp' },
  '/api/v1/sync': sync,
  '/api/v1/fleet/health': health,
  '/api/v1/links': { valence_url: 'https://valence.example.com' },
  '/api/v1/version': { version: APP_VERSION, name: 'resonance' },
};

function eventStream() {
  const frame = new TextEncoder().encode(
    `data: ${JSON.stringify({ type: 'fleet', data: { devices, discovered_at: 9, sync, health } })}\n\n`,
  );
  let sent = false;
  return {
    getReader: () => ({
      read: () => {
        if (sent) return new Promise(() => undefined);
        sent = true;
        return Promise.resolve({ done: false, value: frame });
      },
      cancel: () => Promise.resolve(),
    }),
  };
}

function server(down: readonly string[] = []) {
  return vi.fn((url: string) => {
    const ok = !down.includes(url) && (url === '/api/v1/events' || url in answers);
    return Promise.resolve({
      ok,
      status: ok ? 200 : 503,
      statusText: '',
      headers: new Headers(),
      body: url === '/api/v1/events' ? eventStream() : null,
      json: () => Promise.resolve(answers[url] ?? {}),
    });
  });
}

/** Load the app at `path` and return every distinct text the page showed on the way. */
async function statesWhileLoading(path: string, finished: string): Promise<string[]> {
  const seen: string[] = [];
  const observer = new MutationObserver(() => {
    const text = document.body.textContent.replace(/\s+/g, ' ').trim();
    if (text && text !== seen.at(-1)) seen.push(text);
  });
  observer.observe(document.body, { childList: true, subtree: true, characterData: true });
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  await screen.findAllByText(finished);
  // Whatever still arrives late has arrived once the page has been quiet for a few turns.
  for (let turn = 0; turn < 5; turn += 1) await screen.findAllByText(finished);
  observer.disconnect();
  return seen;
}

const PLACEHOLDER = /Discovering|Loading|Scanning|Connecting|not found|No players/;

beforeEach(() => {
  useFleetStore.setState(useFleetStore.getInitialState(), true);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('loading a page', () => {
  it.each([
    ['fleet', '/', 'Rescan network'],
    ['house', '/house', 'House'],
  ])('shows the finished %s page first', async (_name, path, finished) => {
    vi.stubGlobal('fetch', server());
    const states = await statesWhileLoading(path, finished);
    expect(states).toHaveLength(1);
    expect(states[0]).toContain('Zone One');
    expect(states[0]).not.toMatch(PLACEHOLDER);
  });

  it('has the connection, discovery, sort order, and Valence link in the first paint', async () => {
    vi.stubGlobal('fetch', server());
    const [first] = await statesWhileLoading('/', 'Rescan network');
    expect(first).toContain('Live updates');
    expect(first).toContain('2 players / via mDNS + LSDP');
    expect(first).toContain('Valence');
    expect(first).toContain('PlayerSync');
  });

  it('shows the player page without a placeholder or a made-up queue count', async () => {
    vi.stubGlobal('fetch', server());
    const states = await statesWhileLoading('/player/player-1', 'Zone One');
    expect(states[0]).toContain('Zone One');
    for (const state of states) {
      expect(state).not.toMatch(PLACEHOLDER);
      expect(state).not.toContain('queue 0');
    }
  });

  it('still opens when only the extras cannot be read', async () => {
    vi.stubGlobal('fetch', server(['/api/v1/sync', '/api/v1/fleet/health', '/api/v1/links']));
    const states = await statesWhileLoading('/', 'Rescan network');
    expect(states.at(-1)).toContain('Zone One');
    expect(states.at(-1)).not.toMatch(PLACEHOLDER);
  });
});
