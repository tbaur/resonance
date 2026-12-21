/**
 * Copyright (c) 2026 tbaur
 *
 * Licensed under the Apache License, Version 2.0
 * See LICENSE file for full license text
 *
 * A reload shows the page as it was in the first frame. The data is used once,
 * only for a few seconds, and never after the server refused this browser.
 */

import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import { flushSync } from 'react-dom';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '@/App';
import { reportSessionLost } from '@/api/auth';
import type { PlayerStatus } from '@/api/types';
import { ErrorBoundary } from '@/components/ErrorBoundary';
import { COVER_PART, dropHandoff, handOver, noteFreshRead, noteStream } from '@/lib/reloadHandoff';
import { useFleetStore } from '@/store/fleetStore';
import { resumeFleet } from '@/store/resumeFleet';

const KEY = 'resonance.reload';
const player = {
  id: 'player-1',
  ip: '192.0.2.10',
  port: 11000,
  name: 'Zone One',
  status: 'online',
  brand: 'Bluesound',
  model: 'NODE',
  volume: 20,
  muted: false,
  state: 'play',
  track: 'Song',
  artist: 'Artist',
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
  secs: 30,
  totlen: 200,
} as unknown as PlayerStatus;

const NOW = 1_700_000_000_000;
const cleanups: (() => void)[] = [];

/** The page goes away, and its tab loads a new one. Returns what `resumeFleet` says there. */
function reload(afterMs = 100): boolean {
  window.dispatchEvent(new Event('pagehide'));
  cleanup();
  useFleetStore.setState(useFleetStore.getInitialState(), true);
  vi.setSystemTime(Date.now() + afterMs);
  return resumeFleet();
}

function openPage(): void {
  resumeFleet();
  useFleetStore.setState({
    devices: [{ ...player, secs_at: Date.now() / 1000 }],
    discoveredAt: 9,
    discoveryMethod: 'mdns+lsdp',
    sync: { groups: [], standalone_ids: ['player-1'] },
    valenceUrl: 'https://valence.example.com',
    connection: 'live',
  });
  noteFreshRead();
  noteStream(true);
}

function renderApp(resumed: boolean, path = '/') {
  // As main.tsx does: what is on screen when this returns is the first frame.
  const view = render(<div />);
  flushSync(() => {
    view.rerender(
      <MemoryRouter initialEntries={[path]}>
        <App resumed={resumed} />
      </MemoryRouter>,
    );
  });
  return view;
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: NOW });
  window.sessionStorage.clear();
  dropHandoff();
  useFleetStore.setState(useFleetStore.getInitialState(), true);
  // The server has not answered yet.
  vi.stubGlobal('fetch', vi.fn().mockReturnValue(new Promise(() => undefined)));
});

afterEach(() => {
  cleanup();
  for (const remove of cleanups.splice(0)) remove();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('reloading a page', () => {
  it('shows the whole page in the first frame, before the server answers', () => {
    openPage();
    const resumed = reload();
    expect(resumed).toBe(true);
    renderApp(resumed);
    const text = document.body.textContent;
    expect(text).toContain('Zone One');
    expect(text).toContain('Live updates');
    expect(text).toContain('1 player / via mDNS + LSDP');
    expect(text).toContain('Valence');
    expect(text).not.toMatch(/Discovering|Scanning|Connecting|No players/);
  });

  it('keeps the queue and diagnostics of a player page', async () => {
    const answers: Record<string, unknown> = {
      '/api/v1/devices/player-1/queue': { count: 7, items: [{ title: 'Song' }] },
      '/api/v1/devices/player-1/diagnose': {
        device_id: 'player-1',
        ip: '192.0.2.10',
        name: 'Zone One',
        network_name: 'example',
      },
    };
    const fetchMock = vi.fn((url: string) =>
      url in answers
        ? Promise.resolve({
            ok: true,
            status: 200,
            headers: new Headers(),
            json: () => Promise.resolve(answers[url]),
          })
        : new Promise(() => undefined),
    );
    vi.stubGlobal('fetch', fetchMock);
    openPage();
    renderApp(true, '/player/player-1');
    await screen.findByText('queue 7');
    await screen.findByText(/example/);

    fetchMock.mockReturnValue(new Promise(() => undefined));
    window.dispatchEvent(new Event('pagehide'));
    cleanup();
    vi.stubGlobal('fetch', vi.fn().mockReturnValue(new Promise(() => undefined)));
    useFleetStore.setState(useFleetStore.getInitialState(), true);
    renderApp(resumeFleet(), '/player/player-1');
    expect(screen.getByText('queue 7')).toBeInTheDocument();
    expect(screen.getByText(/example/)).toBeInTheDocument();
  });

  it('moves the playhead on by the time that passed', () => {
    openPage();
    reload(5000);
    expect(useFleetStore.getState().devices[0]?.secs).toBe(35);
  });
});

describe('what a reload may not reuse', () => {
  it('leaves nothing behind once it is read', () => {
    openPage();
    reload();
    expect(window.sessionStorage.getItem(KEY)).toBeNull();
  });

  it('refuses data from a tab that came back later', () => {
    openPage();
    expect(reload(10_001)).toBe(false);
    expect(useFleetStore.getState().devices).toEqual([]);
  });

  it('does not let a run of reloads keep old data alive', () => {
    openPage();
    // None of these pages lives long enough to hear from the server.
    expect(reload(4000)).toBe(true);
    expect(reload(4000)).toBe(true);
    expect(reload(4000)).toBe(false);
  });

  it('hands over nothing once the stream has been gone for a while', () => {
    openPage();
    noteStream(false);
    vi.setSystemTime(Date.now() + 10_001);
    window.dispatchEvent(new Event('pagehide'));
    expect(window.sessionStorage.getItem(KEY)).toBeNull();
  });

  it('hands over nothing after the server refused this browser', async () => {
    openPage();
    renderApp(true);
    act(() => {
      reportSessionLost();
    });
    expect(await screen.findByLabelText('API token')).toBeInTheDocument();
    expect(reload()).toBe(false);
  });

  it('asks for the token when the reloaded page turns out to be refused', async () => {
    openPage();
    const resumed = reload();
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
        statusText: '',
        headers: new Headers(),
        json: () => Promise.resolve({ code: 'unauthorized' }),
      }),
    );
    renderApp(resumed);
    expect(await screen.findByLabelText('API token')).toBeInTheDocument();
    expect(screen.queryByText('Zone One')).not.toBeInTheDocument();
    expect(reload()).toBe(false);
  });

  it.each([
    ['another version of the page', { version: '0.0.0' }],
    ['a time in the future', { at: NOW + 60_000 }],
    ['no time', { at: 'now' }],
    ['a fleet of another shape', { parts: { fleet: { fleet: { devices: [{}] } } } }],
    ['no parts', { parts: null }],
  ])('ignores %s', (_name, change) => {
    openPage();
    window.dispatchEvent(new Event('pagehide'));
    const saved = JSON.parse(window.sessionStorage.getItem(KEY) ?? '{}') as object;
    window.sessionStorage.setItem(KEY, JSON.stringify({ ...saved, ...change }));
    useFleetStore.setState(useFleetStore.getInitialState(), true);
    expect(resumeFleet()).toBe(false);
  });

  it('loads from the server when storage is broken or turned off', () => {
    window.sessionStorage.setItem(KEY, '{not json');
    expect(resumeFleet()).toBe(false);

    openPage();
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError');
    });
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('denied', 'SecurityError');
    });
    expect(() => window.dispatchEvent(new Event('pagehide'))).not.toThrow();
    expect(resumeFleet()).toBe(false);
  });
});

describe('when a reload cannot hand everything over', () => {
  it('still hands over the fleet when another part cannot be read', () => {
    openPage();
    cleanups.push(
      handOver('art:broken', () => {
        throw new DOMException('broken', 'InvalidStateError');
      }),
    );
    expect(reload()).toBe(true);
  });

  it('leaves the covers out when everything together does not fit', () => {
    openPage();
    cleanups.push(handOver(`${COVER_PART}big`, () => 'x'.repeat(1000)));
    const setItem = window.sessionStorage.setItem.bind(window.sessionStorage);
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation((key, value) => {
      if (value.includes('xxx')) throw new DOMException('full', 'QuotaExceededError');
      setItem(key, value);
    });
    expect(reload()).toBe(true);
  });

  it('starts from the server after a page failed to render', () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    openPage();
    const Broken = () => {
      throw new Error('bad data');
    };
    render(
      <ErrorBoundary>
        <Broken />
      </ErrorBoundary>,
    );
    expect(reload()).toBe(false);
  });
});

describe('the cover after a reload', () => {
  it('shows a copy until the cover itself has loaded', async () => {
    vi.spyOn(HTMLImageElement.prototype, 'complete', 'get').mockReturnValue(true);
    vi.spyOn(HTMLImageElement.prototype, 'naturalWidth', 'get').mockReturnValue(640);
    vi.spyOn(HTMLImageElement.prototype, 'naturalHeight', 'get').mockReturnValue(640);
    vi.spyOn(HTMLImageElement.prototype, 'clientWidth', 'get').mockReturnValue(180);
    const drawImage = vi.fn();
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
      drawImage,
    } as unknown as RenderingContext);
    vi.spyOn(HTMLCanvasElement.prototype, 'toDataURL').mockReturnValue(
      'data:image/jpeg;base64,AAAA',
    );
    openPage();
    useFleetStore.setState((state) => ({
      devices: state.devices.map((d) => ({ ...d, image: '/Artwork?id=1' })),
    }));
    renderApp(true, '/player/player-1');
    const cover = () => document.querySelector<HTMLImageElement>('.dossier-art img');
    expect(cover()?.style.background).toBe('');

    renderApp(reload(), '/player/player-1');
    expect(drawImage).toHaveBeenCalledWith(expect.anything(), 0, 0, 180, 180);
    expect(cover()?.style.background).toContain('data:image/jpeg;base64,AAAA');

    act(() => {
      cover()?.dispatchEvent(new Event('load'));
    });
    await waitFor(() => {
      expect(cover()?.style.background).toBe('');
    });
  });
});
