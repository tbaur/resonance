/**
 * Copyright (c) 2026 tbaur
 *
 * Licensed under the Apache License, Version 2.0
 * See LICENSE file for full license text
 *
 * Carries the page's data across a reload, so the first frame of the new page
 * is the page as it was, not an empty one that fills in.
 *
 * The old page writes to the tab's sessionStorage as it goes away. The new page
 * reads that once, and asks the server as usual. Nothing is kept in between.
 */

import { isRecord } from '@/api/shapes';
import { APP_VERSION } from '@/version';

const STORAGE_KEY = 'resonance.reload';
/** Longer than a reload takes. Anything older may show a house that has moved on. */
const MAX_AGE_MS = 10_000;
/** Start of the name of every cover copy: large, and the first thing to leave out. */
export const COVER_PART = 'art:';

/** What the page can hand over, by name. Each returns undefined when it has nothing. */
const sources = new Map<string, () => unknown>();
let received: Record<string, unknown> = {};
/** The event stream is open, so what the page shows is current. */
let live = false;
/** When the server last stood behind the data, for a page without a live stream. */
let freshAt = 0;

function store(at: number, parts: [string, unknown][]): boolean {
  try {
    window.sessionStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ version: APP_VERSION, at, parts: Object.fromEntries(parts) }),
    );
    return true;
  } catch {
    // Storage is full or turned off.
    return false;
  }
}

function write(): void {
  const at = live ? Date.now() : freshAt;
  if (Date.now() - at > MAX_AGE_MS) return;
  const parts: [string, unknown][] = [];
  for (const [name, read] of sources) {
    try {
      parts.push([name, read()]);
    } catch {
      // The next page loads this part from the server.
    }
  }
  if (store(at, parts)) return;
  store(
    at,
    parts.filter(([name]) => !name.startsWith(COVER_PART)),
  );
}

function readOnce(): unknown {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    window.sessionStorage.removeItem(STORAGE_KEY);
    return raw === null ? null : JSON.parse(raw);
  } catch {
    return null;
  }
}

/** Take what the previous page left, and get ready to do the same. Returns the cleanup. */
export function startHandoff(): () => void {
  const value = readOnce();
  received = {};
  live = false;
  freshAt = 0;
  if (
    isRecord(value) &&
    value.version === APP_VERSION &&
    typeof value.at === 'number' &&
    Math.abs(Date.now() - value.at) <= MAX_AGE_MS &&
    isRecord(value.parts)
  ) {
    received = value.parts;
    // Still the old reading. A run of reloads must not make it look newer.
    freshAt = value.at;
  }
  window.addEventListener('pagehide', write);
  return () => {
    window.removeEventListener('pagehide', write);
  };
}

/** The part called `name` from the previous page, or null. */
export function handedOver<T>(name: string, isShape: (value: unknown) => value is T): T | null {
  const value = received[name];
  return isShape(value) ? value : null;
}

/** Hand `read()` to the next page under `name`. Returns the cleanup. */
export function handOver(name: string, read: () => unknown): () => void {
  sources.set(name, read);
  return () => {
    if (sources.get(name) === read) sources.delete(name);
  };
}

/** The server answered with current data, so the previous page's is no longer needed. */
export function noteFreshRead(): void {
  received = {};
  freshAt = Date.now();
}

/** The event stream opened or closed. */
export function noteStream(open: boolean): void {
  if (live || open) freshAt = Date.now();
  live = open;
}

/** The server refused this browser or is gone. Hand over nothing until it answers again. */
export function dropHandoff(): void {
  received = {};
  live = false;
  freshAt = 0;
}
