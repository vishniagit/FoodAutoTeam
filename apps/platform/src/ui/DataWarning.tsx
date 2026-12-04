import type { ReactNode } from "react";
import { dataNotices } from "../i18n/data-notices";
import "./data-warning.css";

export function DataWarning({ title, impact, action }: {
  title: ReactNode;
  impact: ReactNode;
  action: ReactNode;
}) {
  return (
    <div className="data-warning" role="status">
      <strong>{title}</strong>
      <p>{impact}</p>
      <div>{action}</div>
    </div>
  );
}

export function DryRunBanner({ liveWrites }: { liveWrites: boolean | undefined }) {
  return liveWrites === false
    ? <p className="data-warning" role="status">{dataNotices.dryRun}</p>
    : null;
}
