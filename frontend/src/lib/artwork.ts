/**
 * Copyright (c) 2026 tbaur
 *
 * Licensed under the Apache License, Version 2.0
 * See LICENSE file for full license text
 *
 * Artwork URL vetting for images supplied by players on the LAN.
 */

const ALLOWED_PROTOCOLS = new Set(['http:', 'https:']);
const INLINE_IMAGE = /^data:image\/(?:png|jpeg|jpg|gif|webp|avif);/i;

/**
 * Album art URLs arrive from BluOS players and the streaming services behind
 * them, so they are untrusted strings. Permit only http(s), same-origin paths,
 * and inline images; anything else (javascript:, file:, blob:) yields '' so the
 * caller renders its empty state instead.
 */
export function safeImageSrc(src: string | null | undefined): string {
  const value = (src ?? '').trim();
  if (!value) return '';
  if (INLINE_IMAGE.test(value)) return value;
  try {
    const url = new URL(value, window.location.origin);
    if (!ALLOWED_PROTOCOLS.has(url.protocol)) return '';
    // Cover art is served by the Resonance server. A player URL would make the
    // browser call a host the viewer did not choose.
    if (url.origin !== window.location.origin) return '';
    return value;
  } catch {
    return '';
  }
}

/** Same-origin art URL for a player. Empty when the player has no image.

The image address is part of the URL. BluOS changes that address when the song
changes, and a single `/art` path would keep showing the first cover.
*/
export function playerArtSrc(deviceId: string, image: string | null | undefined): string {
  const value = (image ?? '').trim();
  if (!value) return '';
  if (INLINE_IMAGE.test(value)) return value;
  const params = new URLSearchParams({ image: value });
  return `/api/v1/devices/${encodeURIComponent(deviceId)}/art?${params.toString()}`;
}

const COPY_PREFIX = 'data:image/jpeg;base64,';

export function isArtworkCopy(value: unknown): value is string {
  return typeof value === 'string' && value.startsWith(COPY_PREFIX);
}

/** The cover on screen as a small data URL, or undefined while none is loaded. */
export function artworkCopy(img: HTMLImageElement | null): string | undefined {
  if (!img?.complete || !img.naturalWidth || !img.naturalHeight || !img.clientWidth)
    return undefined;
  const shownPixels = img.clientWidth * window.devicePixelRatio;
  const scale = Math.min(1, shownPixels / Math.min(img.naturalWidth, img.naturalHeight));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(img.naturalWidth * scale);
  canvas.height = Math.round(img.naturalHeight * scale);
  const context = canvas.getContext('2d');
  if (!context) return undefined;
  context.drawImage(img, 0, 0, canvas.width, canvas.height);
  const copy = canvas.toDataURL('image/jpeg', 0.85);
  return isArtworkCopy(copy) ? copy : undefined;
}
