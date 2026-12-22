// Catches a crash while drawing a page (e.g. a data file with an unexpected
// shape) so the top bar and sidebar stay usable and the page says what broke,
// instead of the whole dashboard going blank. App keys it by page, so moving
// to another page starts fresh.

import { Component, type ReactNode } from "react";
import { ErrorState } from "./ui";

interface Props {
  children: ReactNode;
}

interface State {
  error: Error | null;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error) {
    console.error("SkyTrust page crashed:", error);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <ErrorState
        what="this page"
        message={this.state.error.message || String(this.state.error)}
        hint="Something in the data didn't look as this page expects. Other pages may still work; reloading may help."
        onRetry={() => this.setState({ error: null })}
      />
    );
  }
}
