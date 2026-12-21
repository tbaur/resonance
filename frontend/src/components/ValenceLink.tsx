/**
 * Copyright (c) 2026 tbaur
 *
 * Licensed under the Apache License, Version 2.0
 * See LICENSE file for full license text
 *
 * A pill that opens Valence. It shows only when the
 * server has Valence's address.
 */

import { useFleetStore } from '@/store/fleetStore';

const WEB_ADDRESS = /^https?:\/\//i;

/** A pill that opens Valence. It shows only when the server has Valence's address. */
export function ValenceLink() {
  const url = useFleetStore((s) => s.valenceUrl);
  if (!WEB_ADDRESS.test(url)) return null;
  return (
    <a className="pill pill-link" href={url} target="_blank" rel="noopener noreferrer">
      Valence
    </a>
  );
}
