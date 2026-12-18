import type { ReactNode } from "react";
import { IconButton, NavIcon } from "./primitives";
import { Popover } from "./overlays";
import { system } from "../i18n/system";
export function OverflowActions({ children }: { children: ReactNode }) {
  return (
    <Popover
      title={system.actions}
      trigger={
        <IconButton label={system.actions}>
          <NavIcon id="more" size={18} />
        </IconButton>
      }
    >
      <div className="stack">{children}</div>
    </Popover>
  );
}
