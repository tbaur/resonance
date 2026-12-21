/**
 * Copyright (c) 2026 tbaur
 *
 * Licensed under the Apache License, Version 2.0
 * See LICENSE file for full license text
 *
 * Catches a render error and shows a generic
 * message instead of the thrown text.
 */

import { Component, type ErrorInfo, type ReactNode } from 'react';
import { dropHandoff } from '@/lib/reloadHandoff';

interface Props {
  children: ReactNode;
}

interface State {
  hasError: boolean;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false };

  static getDerivedStateFromError(): State {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('ui_error', error, info);
    // The data may be what broke the page, so a reload must not bring it back.
    dropHandoff();
  }

  private retry = (): void => {
    this.setState({ hasError: false });
  };

  render() {
    if (this.state.hasError) {
      return (
        <div className="app-shell">
          <div className="error-banner" role="alert">
            Something went wrong rendering this page.
          </div>
          <div className="fleet-actions" style={{ marginTop: 12 }}>
            <button type="button" className="btn btn-primary" onClick={this.retry}>
              Try again
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => {
                window.location.reload();
              }}
            >
              Reload page
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
