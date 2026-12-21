/**
 * Copyright (c) 2026 tbaur
 *
 * Licensed under the Apache License, Version 2.0
 * See LICENSE file for full license text
 *
 * Resets window scroll when the route changes.
 */

import { useEffect, useRef } from 'react';
import { useLocation } from 'react-router';

/**
 * Reset window scroll on route changes (SPA pages don't do this by default).
 * The first route is left alone: a reload keeps its place on the page.
 */
export function ScrollToTop() {
  const { pathname } = useLocation();
  const shown = useRef(pathname);

  useEffect(() => {
    if (shown.current === pathname) return;
    shown.current = pathname;
    window.scrollTo(0, 0);
  }, [pathname]);

  return null;
}
