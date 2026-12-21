/**
 * Copyright (c) 2026 tbaur
 *
 * Licensed under the Apache License, Version 2.0
 * See LICENSE file for full license text
 *
 * Window scroll resets on each navigation. The first route keeps its place, so a
 * reload does not jump.
 */

import { fireEvent, render, screen } from '@testing-library/react';
import { Link, MemoryRouter, Route, Routes } from 'react-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ScrollToTop } from '@/components/ScrollToTop';

describe('ScrollToTop', () => {
  let scrollTo = vi.fn<() => void>();

  beforeEach(() => {
    scrollTo = vi.fn<() => void>();
    vi.spyOn(window, 'scrollTo').mockImplementation(scrollTo);
  });

  it('scrolls to the top when navigating, and leaves the first route alone', () => {
    render(
      <MemoryRouter initialEntries={['/']}>
        <ScrollToTop />
        <Routes>
          <Route
            path="/"
            element={
              <div>
                fleet
                <Link to="/player/abc">Open player</Link>
              </div>
            }
          />
          <Route path="/player/:id" element={<div>player</div>} />
        </Routes>
      </MemoryRouter>,
    );

    expect(scrollTo).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('link', { name: 'Open player' }));
    expect(screen.getByText('player')).toBeInTheDocument();
    expect(scrollTo).toHaveBeenCalledWith(0, 0);
  });
});
