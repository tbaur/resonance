/**
 * Copyright (c) 2026 tbaur
 *
 * Licensed under the Apache License, Version 2.0
 * See LICENSE file for full license text
 *
 * The Valence pill renders when the server has Valence's address.
 */

import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ValenceLink } from '@/components/ValenceLink';
import { useFleetStore } from '@/store/fleetStore';

describe('ValenceLink', () => {
  it('links to Valence when the server has its address', () => {
    useFleetStore.setState({ valenceUrl: 'https://valence.example.com' });
    render(<ValenceLink />);
    const link = screen.getByRole('link', { name: 'Valence' });
    expect(link).toHaveAttribute('href', 'https://valence.example.com');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it.each([
    ['no address', ''],
    ['an address that is not a web page', 'javascript:x'],
  ])('shows nothing for %s', (_case, valenceUrl) => {
    useFleetStore.setState({ valenceUrl });
    const { container } = render(<ValenceLink />);
    expect(container).toBeEmptyDOMElement();
  });
});
