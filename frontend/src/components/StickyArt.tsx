/**
 * Copyright (c) 2026 tbaur
 *
 * Licensed under the Apache License, Version 2.0
 * See LICENSE file for full license text
 *
 * Holds the last album image when the URL blips empty, and
 * swaps immediately for a new URL. After a reload, a copy of the cover fills in
 * until the cover itself has loaded again.
 */

import { useEffect, useRef, useState, type ReactNode } from 'react';
import { artworkCopy, isArtworkCopy, safeImageSrc } from '@/lib/artwork';
import { COVER_PART, handedOver, handOver } from '@/lib/reloadHandoff';

type StickyArtProps = {
  src: string;
  className?: string;
  empty: ReactNode;
};

const ART_RETRY_LIMIT = 1;

/** Keep the last image when src blips empty (skip/back). Swap immediately for a new URL. */
export function StickyArt({ src, className, empty }: StickyArtProps) {
  const vetted = safeImageSrc(src);
  const [shown, setShown] = useState(vetted);
  const [attempt, setAttempt] = useState(0);
  const [failed, setFailed] = useState(false);
  const imgRef = useRef<HTMLImageElement>(null);
  const [copy, setCopy] = useState(() => handedOver(COVER_PART + vetted, isArtworkCopy));

  useEffect(
    () => handOver(COVER_PART + shown, () => artworkCopy(imgRef.current) ?? copy ?? undefined),
    [shown, copy],
  );

  if (vetted && vetted !== shown) {
    setShown(vetted);
    setAttempt(0);
    setFailed(false);
    setCopy(null);
  }

  if (!shown || failed) return empty;

  // A named cover can 404, for example on a synced follower. Retry once, then show the empty state.
  const imageSrc =
    attempt > 0 ? `${shown}${shown.includes('?') ? '&' : '?'}retry=${attempt}` : shown;

  return (
    <img
      ref={imgRef}
      src={imageSrc}
      alt=""
      className={className}
      style={copy ? { background: `center / cover url(${copy})` } : undefined}
      onLoad={() => {
        setCopy(null);
      }}
      onError={() => {
        if (attempt < ART_RETRY_LIMIT) {
          setAttempt(attempt + 1);
          return;
        }
        setFailed(true);
      }}
    />
  );
}
