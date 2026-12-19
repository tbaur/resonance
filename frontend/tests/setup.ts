/**
 * Copyright (c) 2026 tbaur
 *
 * Licensed under the Apache License, Version 2.0
 * See LICENSE file for full license text
 *
 * jsdom stand-ins for scroll, dialog, and pointer capture, which the
 * test browser does not implement.
 */

import '@testing-library/jest-dom/vitest';

// jsdom has no layout engine; without this, route changes print "Not implemented".
Object.defineProperty(window, 'scrollTo', {
  value: () => undefined,
  writable: true,
});

// jsdom does not implement the dialog top layer.
if (!('showModal' in HTMLDialogElement.prototype)) {
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', {
    value: function showModal(this: HTMLDialogElement) {
      this.open = true;
    },
    writable: true,
  });
}
if (!('close' in HTMLDialogElement.prototype)) {
  Object.defineProperty(HTMLDialogElement.prototype, 'close', {
    value: function close(this: HTMLDialogElement) {
      this.open = false;
      this.dispatchEvent(new Event('close'));
    },
    writable: true,
  });
}

// The press-and-hold buttons capture the pointer on press. jsdom 31.3 added
// pointer capture, but it throws NotFoundError for any pointer it did not see
// go down, and the pointers that fireEvent creates are never active. Replace it
// whether or not jsdom has it, so a press in a test works as it does in a browser.
for (const name of ['setPointerCapture', 'releasePointerCapture'] as const) {
  Object.defineProperty(Element.prototype, name, {
    value: () => undefined,
    writable: true,
    configurable: true,
  });
}
Object.defineProperty(Element.prototype, 'hasPointerCapture', {
  value: () => false,
  writable: true,
  configurable: true,
});
