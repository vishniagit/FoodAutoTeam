import type { ReactNode } from "react";
import { MoreHorizontal } from "lucide-react";
import { IconButton } from "./primitives";
import { Popover } from "./overlays";
import { system } from "../i18n/system";
export function OverflowActions({ children }: { children: ReactNode }) {
  return (
    <Popover
      title={system.actions}
      trigger={
        <IconButton label={system.actions}>
          <MoreHorizontal size={18} />
        </IconButton>
      }
    >
      <div className="stack">{children}</div>
    </Popover>
  );
}
