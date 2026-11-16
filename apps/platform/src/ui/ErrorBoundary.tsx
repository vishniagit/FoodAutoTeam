import { Component, type ReactNode } from "react";
import { Button, EmptyState } from "./primitives";
import { resilience as t } from "../i18n/resilience";

export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed ? (
      <><h1 className="sr-only">{t.heading}</h1>
      <EmptyState title={t.failed} reason={t.hint}
        action={<Button onClick={() => location.reload()}>{t.reload}</Button>} /></>
    ) : this.props.children;
  }
}
